"""Agent memory: one shared SQLite file, memory.sqlite.

It holds:
  - LangGraph checkpoints: every step of every run, keyed by project name.
    This is what lets a stopped or crashed run resume where it left off.
  - projects: one row per project, with its status and final report.
  - events: everything that happened, so the office view can replay any project.

Project status: running, stopped (Stop button, Ctrl+C or crash), failed, finished,
legacy (made before memory existed, view only).
"""

import json
import sqlite3
import threading
from datetime import datetime

from langgraph.checkpoint.sqlite import SqliteSaver

import project

DB_FILE = project.PROJECTS_DIR.parent / "memory.sqlite"

_lock = threading.Lock()
_db = sqlite3.connect(DB_FILE, check_same_thread=False)
_db.row_factory = sqlite3.Row
_db.executescript("""
    PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS projects (
        name     TEXT PRIMARY KEY,
        brd_name TEXT,
        status   TEXT,
        report   TEXT,
        created  TEXT,
        updated  TEXT
    );
    CREATE TABLE IF NOT EXISTS events (
        id      INTEGER PRIMARY KEY AUTOINCREMENT,
        project TEXT,
        event   TEXT
    );
    CREATE INDEX IF NOT EXISTS events_by_project ON events (project, id);
""")

# LangGraph keeps its checkpoint tables in the same file, on its own connection.
checkpointer = SqliteSaver(sqlite3.connect(DB_FILE, check_same_thread=False))


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _write(sql, args=()):
    with _lock:
        _db.execute(sql, args)
        _db.commit()


def add_project(name, brd_name, status="running"):
    _write("INSERT OR IGNORE INTO projects VALUES (?, ?, ?, '', ?, ?)",
           (name, brd_name, status, _now(), _now()))


def set_status(name, status, report=None):
    if report is None:
        _write("UPDATE projects SET status = ?, updated = ? WHERE name = ?", (status, _now(), name))
    else:
        _write("UPDATE projects SET status = ?, report = ?, updated = ? WHERE name = ?",
               (status, report, _now(), name))


def get_project(name):
    with _lock:
        row = _db.execute("SELECT * FROM projects WHERE name = ?", (name,)).fetchone()
    return dict(row) if row else None


def list_projects():
    with _lock:
        rows = _db.execute("SELECT name, brd_name, status, created, updated FROM projects "
                           "ORDER BY created DESC").fetchall()
    return [dict(r) for r in rows]


def save_event(project_name, event):
    _write("INSERT INTO events (project, event) VALUES (?, ?)", (project_name, json.dumps(event, default=str)))


def get_events(project_name):
    with _lock:
        rows = _db.execute("SELECT event FROM events WHERE project = ? ORDER BY id", (project_name,)).fetchall()
    return [json.loads(r["event"]) for r in rows]


def has_checkpoint(name):
    return checkpointer.get_tuple({"configurable": {"thread_id": name}}) is not None


def startup():
    """Run once when the server starts.

    - A project still marked 'running' was cut off (Ctrl+C or crash): mark it stopped.
    - Project folders made before memory existed are listed as 'legacy' (view only).
    """
    _write("UPDATE projects SET status = 'stopped', updated = ? WHERE status = 'running'", (_now(),))
    if project.PROJECTS_DIR.exists():
        for folder in project.PROJECTS_DIR.iterdir():
            if folder.is_dir() and not get_project(folder.name):
                add_project(folder.name, "", status="legacy")
