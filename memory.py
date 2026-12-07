"""Agent memory and project data: one shared SQLite file, memory.sqlite.

Tables:
  LangGraph checkpoints  every step of every agent, so stopped runs resume where they left off
  projects               one row per project: status, report, cost, plan approvals
  tickets, comments, worklog, sprints, test_runs   the team's work (Excel/Sheets are exports)
  events                 everything the office view shows, for replay

Project status: running, stopped (Stop button, Ctrl+C or crash), failed, finished.
"""

import json
import sqlite3
import threading
import time
from datetime import datetime

from langgraph.checkpoint.sqlite import SqliteSaver

from config import DATA

DB_FILE = DATA / "memory.sqlite"

DATA.mkdir(parents=True, exist_ok=True)
_lock = threading.RLock()
lock = _lock  # hold it to read-then-write atomically (e.g. pick the next ticket id)
_db = sqlite3.connect(DB_FILE, check_same_thread=False)
_db.row_factory = sqlite3.Row
_db.executescript("""
    PRAGMA journal_mode = WAL;
    CREATE TABLE IF NOT EXISTS projects (
        name TEXT PRIMARY KEY, brd_name TEXT, status TEXT, report TEXT DEFAULT '',
        created TEXT, updated TEXT,
        cost_usd REAL DEFAULT 0, tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0,
        plan_approved_by TEXT DEFAULT '', sprint INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS tickets (
        project TEXT, id TEXT, type TEXT, title TEXT, description TEXT, parent TEXT,
        assignee TEXT, reporter TEXT, status TEXT, priority TEXT,
        estimate_min REAL DEFAULT 0, logged_min REAL DEFAULT 0, clock_started REAL DEFAULT 0,
        sprint INTEGER DEFAULT 0,
        branch TEXT DEFAULT '', pr_url TEXT DEFAULT '', created TEXT, updated TEXT,
        PRIMARY KEY (project, id)
    );
    CREATE TABLE IF NOT EXISTS comments (project TEXT, ticket TEXT, author TEXT, time TEXT, text TEXT);
    CREATE TABLE IF NOT EXISTS worklog (project TEXT, ticket TEXT, author TEXT, minutes REAL, note TEXT, time TEXT);
    CREATE TABLE IF NOT EXISTS sprints (
        project TEXT, number INTEGER, goal TEXT, status TEXT, started TEXT, closed TEXT,
        PRIMARY KEY (project, number)
    );
    CREATE TABLE IF NOT EXISTS test_runs (
        project TEXT, ticket TEXT, author TEXT, passed INTEGER, summary TEXT, time TEXT
    );
    CREATE TABLE IF NOT EXISTS agent_time (
        project TEXT, member TEXT, seconds REAL DEFAULT 0, PRIMARY KEY (project, member)
    );
    CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, event TEXT);
    CREATE INDEX IF NOT EXISTS events_by_project ON events (project, id);
""")

# Upgrade a memory.sqlite made by an older version: add columns it does not have yet.
_NEW_COLUMNS = {"projects": {"cost_usd": "REAL DEFAULT 0", "tokens_in": "INTEGER DEFAULT 0",
                             "tokens_out": "INTEGER DEFAULT 0", "plan_approved_by": "TEXT DEFAULT ''",
                             "sprint": "INTEGER DEFAULT 0", "report": "TEXT DEFAULT ''"},
                "tickets": {"sprint": "INTEGER DEFAULT 0", "branch": "TEXT DEFAULT ''", "pr_url": "TEXT DEFAULT ''",
                            "estimate_min": "REAL DEFAULT 0", "logged_min": "REAL DEFAULT 0",
                            "clock_started": "REAL DEFAULT 0"},
                "worklog": {"minutes": "REAL DEFAULT 0"}}
for _table, _columns in _NEW_COLUMNS.items():
    _have = {r["name"] for r in _db.execute(f"PRAGMA table_info({_table})")}
    for _name, _type in _columns.items():
        if _name not in _have:
            _db.execute(f"ALTER TABLE {_table} ADD COLUMN {_name} {_type}")
_db.commit()

# LangGraph keeps its checkpoint tables in the same file, on its own connection.
checkpointer = SqliteSaver(sqlite3.connect(DB_FILE, check_same_thread=False))


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def execute(sql, args=()):
    with _lock:
        cur = _db.execute(sql, args)
        _db.commit()
        return cur


def query(sql, args=()):
    with _lock:
        return [dict(r) for r in _db.execute(sql, args).fetchall()]


def query_one(sql, args=()):
    rows = query(sql, args)
    return rows[0] if rows else None


# ---------------------------------------------------------------- projects

def add_project(name, brd_name):
    execute("INSERT OR IGNORE INTO projects (name, brd_name, status, created, updated) VALUES (?, ?, 'running', ?, ?)",
            (name, brd_name, now(), now()))


def set_status(name, status, report=None):
    if report is None:
        execute("UPDATE projects SET status = ?, updated = ? WHERE name = ?", (status, now(), name))
    else:
        execute("UPDATE projects SET status = ?, report = ?, updated = ? WHERE name = ?", (status, report, now(), name))


def update_project(name, **fields):
    sets = ", ".join(f"{k} = ?" for k in fields)
    execute(f"UPDATE projects SET {sets}, updated = ? WHERE name = ?", (*fields.values(), now(), name))


def get_project(name):
    return query_one("SELECT * FROM projects WHERE name = ?", (name,))


def list_projects():
    return query("SELECT name, brd_name, status, created, updated, cost_usd FROM projects ORDER BY created DESC")


def add_cost(name, usd, tokens_in, tokens_out):
    execute("UPDATE projects SET cost_usd = cost_usd + ?, tokens_in = tokens_in + ?, tokens_out = tokens_out + ? "
            "WHERE name = ?", (usd, tokens_in, tokens_out, name))
    return query_one("SELECT cost_usd, tokens_in, tokens_out FROM projects WHERE name = ?", (name,))


def add_agent_time(name, member, seconds):
    """Add a member's busy time (model calls and tool calls). Returns their total, in minutes."""
    execute("INSERT INTO agent_time (project, member, seconds) VALUES (?, ?, ?) "
            "ON CONFLICT (project, member) DO UPDATE SET seconds = seconds + excluded.seconds",
            (name, member, seconds))
    return round(query_one("SELECT seconds FROM agent_time WHERE project = ? AND member = ?",
                           (name, member))["seconds"] / 60, 1)


def agent_minutes(name):
    """Busy minutes per member for a project."""
    return {r["member"]: round(r["seconds"] / 60, 1)
            for r in query("SELECT member, seconds FROM agent_time WHERE project = ?", (name,))}


def has_checkpoint(name):
    return checkpointer.get_tuple({"configurable": {"thread_id": name}}) is not None


def delete_project(name):
    """Remove a project's rows and saved agent steps (its folder is removed by the caller)."""
    for table in ("tickets", "comments", "worklog", "sprints", "test_runs", "events", "agent_time"):
        execute(f"DELETE FROM {table} WHERE project = ?", (name,))
    execute("DELETE FROM projects WHERE name = ?", (name,))
    checkpointer.setup()  # makes sure the checkpoint tables exist
    for thread in query("SELECT DISTINCT thread_id FROM checkpoints WHERE thread_id = ? OR thread_id LIKE ?",
                        (name, f"{name}::%")):
        checkpointer.delete_thread(thread["thread_id"])


# ---------------------------------------------------------------- events

def save_event(project_name, event):
    execute("INSERT INTO events (project, event) VALUES (?, ?)", (project_name, json.dumps(event, default=str)))


def get_events(project_name):
    rows = query("SELECT event FROM events WHERE project = ? ORDER BY id", (project_name,))
    return [json.loads(r["event"]) for r in rows]


def startup():
    """Run once when the app starts: a project still marked 'running' was cut off, so mark it stopped."""
    execute("UPDATE projects SET status = 'stopped', updated = ? WHERE status = 'running'", (now(),))


def timestamp():
    return time.time()
