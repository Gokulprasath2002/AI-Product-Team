"""SQLite storage, Excel export, project folders."""

import openpyxl

import exporters
import memory
import project
import tracker


def test_tickets_live_in_sqlite_and_export_to_excel(proj):
    tid = tracker.create_ticket("Task", "Title", "Desc", "Engineering Manager", "Tech Lead", estimate_min=10)
    tracker.add_comment(tid, "Tech Lead", "looks fine")
    exporters.flush()
    wb = openpyxl.load_workbook(proj.tracker_file)
    assert set(wb.sheetnames) == {"Tickets", "Comments", "WorkLog", "Dashboard"}
    assert wb["Tickets"]["A2"].value == tid


def test_ticket_ids_are_per_project(proj):
    first = tracker.create_ticket("Task", "a", "", "x")
    other = project.new_project("other.md")
    memory.add_project(other.name, "other.md")
    assert tracker.create_ticket("Task", "b", "", "x") == first == "TKT-001"


def test_project_names_are_unique():
    a, b = project.new_project("same.md"), project.new_project("same.md")
    assert a.name != b.name


def test_cost_is_accumulated(proj):
    memory.add_cost(proj.name, 0.5, 100, 10)
    totals = memory.add_cost(proj.name, 0.25, 50, 5)
    assert round(totals["cost_usd"], 2) == 0.75 and totals["tokens_in"] == 150


def test_startup_marks_cut_off_runs_stopped(proj):
    memory.set_status(proj.name, "running")
    memory.startup()
    assert memory.get_project(proj.name)["status"] == "stopped"


def test_delete_project_removes_rows(proj):
    tracker.create_ticket("Task", "a", "", "x")
    memory.delete_project(proj.name)
    assert memory.get_project(proj.name) is None
    assert memory.query("SELECT * FROM tickets WHERE project = ?", (proj.name,)) == []


def test_parallel_ticket_creation_gets_unique_ids(proj):
    """Agents call create_ticket in parallel: ids must never collide."""
    import threading

    def make(i):
        project.current = proj
        tracker.create_ticket("Task", f"t{i}", "d", "Tech Lead")
    threads = [threading.Thread(target=make, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ids = [t["id"] for t in tracker.list_tickets()]
    assert len(ids) == len(set(ids)) == 20


def test_old_database_is_upgraded(tmp_path):
    """A memory.sqlite from an older version gets the new columns on startup."""
    import os
    import sqlite3
    import subprocess
    import sys

    old = sqlite3.connect(tmp_path / "memory.sqlite")
    old.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, brd_name TEXT, status TEXT, report TEXT, "
                "created TEXT, updated TEXT)")
    old.execute("INSERT INTO projects VALUES ('p', 'b.md', 'finished', '', 'now', 'now')")
    old.commit()
    old.close()
    code = "import memory; print(memory.list_projects()[0]['cost_usd'])"
    env = dict(os.environ, AI_TEAM_DATA=str(tmp_path))
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                         cwd=memory.__file__.rsplit("/", 1)[0])
    assert float(out.stdout.strip()) == 0, out.stderr


def test_time_is_measured_while_working_and_reviewing(proj, monkeypatch):
    """The clock runs In Progress (assignee) and in review (from review start); waiting is not counted."""
    import time as clock

    now = [1000.0]
    monkeypatch.setattr(clock, "time", lambda: now[0])
    tid = tracker.create_ticket("Task", "T", "d", "Engineering Manager", "Software Engineer 1", estimate_min=10)
    tracker.update_ticket(tid, by="Software Engineer 1", status="In Progress")
    now[0] += 6 * 60                                    # 6 minutes of work
    tracker.update_ticket(tid, by="Software Engineer 1", status="In Review")
    now[0] += 30 * 60                                   # 30 minutes waiting for a reviewer: not counted
    tracker.start_clock(tid)
    now[0] += 2 * 60                                    # 2 minutes of review
    tracker.update_ticket(tid, by="Tech Lead", status="In Progress")   # sent back
    now[0] += 10 * 60                                   # waiting for the builder: not counted
    t = tracker.get_ticket(tid)
    assert t["logged_min"] == 8.0
    assert [(w["author"], w["minutes"]) for w in t["worklog"]] == [("Software Engineer 1", 6.0), ("Tech Lead", 2.0)]


def test_agent_busy_time_adds_up(proj):
    memory.add_agent_time(proj.name, "Tech Lead", 90)
    assert memory.add_agent_time(proj.name, "Tech Lead", 30) == 2.0
    assert memory.agent_minutes(proj.name) == {"Tech Lead": 2.0}
