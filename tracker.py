"""Tickets, comments, hours, sprints and test results, stored in memory.sqlite.

Every function works on the current project (project.current).

Time is agent time, measured, not guessed: a ticket's clock runs while it is In Progress
(the assignee working) and while the Tech Lead reviews it. Estimates are in agent-minutes. After each change the
tickets are exported to Excel or Google Sheets (see exporters.py), so a crash can
never corrupt the real data: the database is the source of truth.
"""

import time

import exporters
import memory
import project

STATUSES = ["Pending Approval", "Triage", "To Do", "In Progress", "In Review", "Done", "Rejected"]
TYPES = ("Story", "Task", "FR", "Bug")


def _p():
    return project.current.name


def _changed():
    exporters.schedule(_p())


# ---------------------------------------------------------------- tickets

def create_ticket(ticket_type, title, description, reporter, assignee="", priority="Medium",
                  estimate_min=0, parent="", status="To Do"):
    sprint = current_sprint() if status not in ("Pending Approval", "Triage") else 0
    with memory.lock:  # agents create tickets in parallel: pick the id and insert as one step
        count = memory.query_one("SELECT COUNT(*) AS n FROM tickets WHERE project = ?", (_p(),))["n"]
        ticket_id = f"TKT-{count + 1:03d}"
        memory.execute(
            "INSERT INTO tickets (project, id, type, title, description, parent, assignee, reporter, status, "
            "priority, estimate_min, sprint, created, updated) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (_p(), ticket_id, ticket_type, title, description, parent or "", assignee or "", reporter, status,
             priority, estimate_min or 0, sprint, memory.now(), memory.now()))
    _changed()
    return ticket_id


def get_ticket(ticket_id, with_history=True):
    t = memory.query_one("SELECT * FROM tickets WHERE project = ? AND id = ?", (_p(), ticket_id))
    if not t:
        raise ValueError(f"Ticket {ticket_id} not found")
    if with_history:
        t["comments"] = memory.query("SELECT author, time, text FROM comments WHERE project = ? AND ticket = ?",
                                     (_p(), ticket_id))
        t["worklog"] = memory.query("SELECT author, minutes, note, time FROM worklog "
                                    "WHERE project = ? AND ticket = ?", (_p(), ticket_id))
        t["tests"] = memory.query("SELECT author, passed, summary, time FROM test_runs "
                                  "WHERE project = ? AND ticket = ?", (_p(), ticket_id))
    return t


def list_tickets(status="", assignee="", ticket_type="", sprint=None, parent=""):
    sql, args = "SELECT * FROM tickets WHERE project = ?", [_p()]
    for column, value in (("status", status), ("assignee", assignee), ("type", ticket_type), ("parent", parent)):
        if value:
            sql += f" AND {column} = ?"
            args.append(value)
    if sprint is not None:
        sql += " AND sprint = ?"
        args.append(sprint)
    return memory.query(sql + " ORDER BY id", args)


def update_ticket(ticket_id, by="", **fields):
    """Change ticket fields. A status change also runs the ticket's clock (see top of file)."""
    t = get_ticket(ticket_id, with_history=False)  # fails if missing
    new = fields.get("status")
    if new and new != t["status"]:
        _stop_clock(t, by)
        # The clock starts when the assignee picks the ticket up, not when a reviewer sends it back.
        fields["clock_started"] = time.time() if new == "In Progress" and by == t["assignee"] else 0
    sets = ", ".join(f"{k} = ?" for k in fields)
    memory.execute(f"UPDATE tickets SET {sets}, updated = ? WHERE project = ? AND id = ?",
                   (*fields.values(), memory.now(), _p(), ticket_id))
    _changed()


def start_clock(ticket_id):
    """Start the clock if it is not running: a review starts, or a builder resumes rework."""
    memory.execute("UPDATE tickets SET clock_started = ? WHERE project = ? AND id = ? AND clock_started = 0",
                   (time.time(), _p(), ticket_id))


def _stop_clock(t, by):
    """Add the time since the clock started to the ticket's log."""
    if not t["clock_started"]:
        return
    minutes = round((time.time() - t["clock_started"]) / 60, 1)
    who = t["assignee"] if t["status"] == "In Progress" else (by or t["assignee"])
    what = "working" if t["status"] == "In Progress" else "reviewing"
    _log_minutes(t, who, minutes, f"measured: {what} ({t['status']})")


def _log_minutes(t, author, minutes, note):
    memory.execute("INSERT INTO worklog (project, ticket, author, minutes, note, time) VALUES (?, ?, ?, ?, ?, ?)",
                   (_p(), t["id"], author, minutes, note, memory.now()))
    memory.execute("UPDATE tickets SET logged_min = ? WHERE project = ? AND id = ?",
                   (round((t["logged_min"] or 0) + minutes, 1), _p(), t["id"]))


def add_comment(ticket_id, author, text):
    get_ticket(ticket_id, with_history=False)
    memory.execute("INSERT INTO comments VALUES (?, ?, ?, ?, ?)", (_p(), ticket_id, author, memory.now(), text))
    _changed()


# ---------------------------------------------------------------- tests

def record_test(ticket_id, author, passed, summary):
    memory.execute("INSERT INTO test_runs VALUES (?, ?, ?, ?, ?, ?)",
                   (_p(), ticket_id, author, int(passed), summary[:4000], memory.now()))


def last_test_passed(ticket_id):
    row = memory.query_one("SELECT passed FROM test_runs WHERE project = ? AND ticket = ? ORDER BY rowid DESC LIMIT 1",
                           (_p(), ticket_id))
    return bool(row and row["passed"])


# ---------------------------------------------------------------- sprints

def current_sprint():
    row = memory.query_one("SELECT number FROM sprints WHERE project = ? AND status = 'active' "
                           "ORDER BY number DESC LIMIT 1", (_p(),))
    return row["number"] if row else 0


def list_sprints():
    return memory.query("SELECT * FROM sprints WHERE project = ? ORDER BY number", (_p(),))


def start_sprint(goal):
    with memory.lock:
        number = len(list_sprints()) + 1
        memory.execute("INSERT INTO sprints VALUES (?, ?, ?, 'active', ?, '')", (_p(), number, goal, memory.now()))
    memory.update_project(_p(), sprint=number)
    _changed()
    return number


def close_sprint(number):
    memory.execute("UPDATE sprints SET status = 'closed', closed = ? WHERE project = ? AND number = ?",
                   (memory.now(), _p(), number))
    _changed()


def sprint_load(number):
    """Estimated agent-minutes per assignee in a sprint."""
    rows = memory.query("SELECT assignee, SUM(estimate_min) AS minutes FROM tickets WHERE project = ? AND sprint = ? "
                        "AND status NOT IN ('Rejected') GROUP BY assignee", (_p(), number))
    return {r["assignee"]: r["minutes"] or 0 for r in rows}


# ---------------------------------------------------------------- views

BOARD_FIELDS = ("id", "type", "title", "assignee", "status", "estimate_min", "logged_min", "clock_started",
                "sprint", "pr_url")


def board():
    return [{k: t[k] for k in BOARD_FIELDS} for t in list_tickets()]


def dashboard_text():
    tickets = list_tickets()
    sprint = current_sprint()
    lines = [f"Sprint {sprint or '-'} dashboard ({len(tickets)} tickets)"]
    for status in STATUSES:
        ids = [t["id"] for t in tickets if t["status"] == status]
        if ids:
            lines.append(f"  {status}: {len(ids)} -> {', '.join(ids)}")
    people = {}
    for t in tickets:
        s = people.setdefault(t["assignee"] or "Unassigned", {"total": 0, "done": 0, "est": 0, "logged": 0})
        s["total"] += 1
        s["done"] += t["status"] == "Done"
        s["est"] += t["estimate_min"] or 0
        s["logged"] += t["logged_min"] or 0
    for person, s in people.items():
        lines.append(f"  {person}: {s['done']}/{s['total']} done, {round(s['logged'], 1)} min measured "
                     f"of {s['est']} min estimated")
    busy = memory.agent_minutes(_p())
    if busy:
        lines.append("  Busy time (all work, measured): " + ", ".join(f"{k} {v} min" for k, v in busy.items()))
    if sprint:
        load = sprint_load(sprint)
        lines.append(f"  Sprint {sprint} load: " + ", ".join(f"{k or 'Unassigned'} {v} min" for k, v in load.items()))
    return "\n".join(lines)
