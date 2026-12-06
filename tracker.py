"""Ticket tracker stored in a local Excel file (sprint_tracker.xlsx).

Sheets:
  Tickets    - one row per ticket
  Comments   - every comment, newest last
  WorkLog    - every hours entry
  Dashboard  - sprint summary, rebuilt after every change

The file lives in the current project's folder (see project.py).
To move to Google Sheets later, replace only this file and keep the same
function names.
"""

import threading
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

import project

SPRINT = "Sprint 1"

TICKET_COLUMNS = [
    "ID", "Type", "Title", "Description", "Parent", "Assignee", "Reporter",
    "Status", "Priority", "Estimate_h", "Logged_h", "Sprint", "Created", "Updated",
]
COMMENT_COLUMNS = ["Ticket", "Author", "Time", "Comment"]
WORKLOG_COLUMNS = ["Ticket", "Author", "Hours", "Note", "Time"]

STATUSES = ["Pending Approval", "Triage", "To Do", "In Progress", "In Review", "Done", "Rejected"]

_lock = threading.Lock()  # agents can call tools in parallel
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")


def _file():
    return project.current.tracker_file


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _style_header(ws):
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL


def reset():
    """Create a fresh, empty tracker file."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Tickets"
    ws.append(TICKET_COLUMNS)
    wb.create_sheet("Comments").append(COMMENT_COLUMNS)
    wb.create_sheet("WorkLog").append(WORKLOG_COLUMNS)
    wb.create_sheet("Dashboard")
    for name in ("Tickets", "Comments", "WorkLog"):
        _style_header(wb[name])
    _rebuild_dashboard(wb)
    wb.save(_file())


def _rows(ws):
    header = [c.value for c in ws[1]]
    return [dict(zip(header, r)) for r in ws.iter_rows(min_row=2, values_only=True)]


def _find_row(ws, ticket_id):
    for row in ws.iter_rows(min_row=2):
        if row[0].value == ticket_id:
            return row
    raise ValueError(f"Ticket {ticket_id} not found")


def _set(row, column, value):
    row[TICKET_COLUMNS.index(column)].value = value
    row[TICKET_COLUMNS.index("Updated")].value = _now()


# ---------- public API ----------

def create_ticket(ticket_type, title, description, reporter, assignee="", priority="Medium",
                  estimate_h=0, parent="", status="To Do"):
    with _lock:
        wb = load_workbook(_file())
        ws = wb["Tickets"]
        ticket_id = f"TKT-{ws.max_row:03d}"  # header is row 1, so first ticket is TKT-001
        sprint = SPRINT if status not in ("Pending Approval", "Triage") else ""
        ws.append([ticket_id, ticket_type, title, description, parent, assignee, reporter,
                   status, priority, estimate_h, 0, sprint, _now(), _now()])
        _rebuild_dashboard(wb)
        wb.save(_file())
        return ticket_id


def get_ticket(ticket_id):
    with _lock:
        wb = load_workbook(_file())
        row = _find_row(wb["Tickets"], ticket_id)
        ticket = dict(zip(TICKET_COLUMNS, [c.value for c in row]))
        ticket["comments"] = [c for c in _rows(wb["Comments"]) if c["Ticket"] == ticket_id]
        return ticket


def list_tickets(status="", assignee="", ticket_type=""):
    with _lock:
        wb = load_workbook(_file())
        tickets = _rows(wb["Tickets"])
    return [
        t for t in tickets
        if (not status or t["Status"] == status)
        and (not assignee or t["Assignee"] == assignee)
        and (not ticket_type or t["Type"] == ticket_type)
    ]


def update_ticket(ticket_id, **fields):
    """Set any ticket columns, e.g. update_ticket('TKT-001', Status='Done')."""
    with _lock:
        wb = load_workbook(_file())
        row = _find_row(wb["Tickets"], ticket_id)
        for column, value in fields.items():
            _set(row, column, value)
        _rebuild_dashboard(wb)
        wb.save(_file())


def add_comment(ticket_id, author, text):
    with _lock:
        wb = load_workbook(_file())
        _find_row(wb["Tickets"], ticket_id)  # fails if the ticket does not exist
        wb["Comments"].append([ticket_id, author, _now(), text])
        wb.save(_file())


def log_hours(ticket_id, author, hours, note):
    with _lock:
        wb = load_workbook(_file())
        row = _find_row(wb["Tickets"], ticket_id)
        logged = row[TICKET_COLUMNS.index("Logged_h")].value or 0
        _set(row, "Logged_h", round(logged + hours, 2))
        wb["WorkLog"].append([ticket_id, author, hours, note, _now()])
        _rebuild_dashboard(wb)
        wb.save(_file())


def dashboard_text():
    """Plain-text sprint summary for the agents."""
    tickets = list_tickets()
    lines = [f"{SPRINT} dashboard ({len(tickets)} tickets)"]
    for status in STATUSES:
        ids = [t["ID"] for t in tickets if t["Status"] == status]
        if ids:
            lines.append(f"  {status}: {len(ids)} -> {', '.join(ids)}")
    for person, stats in _by_assignee(tickets).items():
        lines.append(f"  {person}: {stats['done']}/{stats['total']} done, "
                     f"{stats['logged']}h logged of {stats['estimate']}h estimated")
    return "\n".join(lines)


# ---------- dashboard sheet ----------

def _by_assignee(tickets):
    stats = {}
    for t in tickets:
        s = stats.setdefault(t["Assignee"] or "Unassigned",
                             {"total": 0, "done": 0, "estimate": 0, "logged": 0})
        s["total"] += 1
        s["done"] += t["Status"] == "Done"
        s["estimate"] += t["Estimate_h"] or 0
        s["logged"] = round(s["logged"] + (t["Logged_h"] or 0), 2)
    return stats


def _rebuild_dashboard(wb):
    ws = wb["Dashboard"]
    ws.delete_rows(1, ws.max_row)
    tickets = _rows(wb["Tickets"])

    ws.append([f"{SPRINT} Dashboard", f"Updated {_now()}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])

    ws.append(["Status", "Tickets"])
    _style_row(ws)
    for status in STATUSES:
        ws.append([status, sum(t["Status"] == status for t in tickets)])
    ws.append([])

    ws.append(["Assignee", "Tickets", "Done", "Estimate (h)", "Logged (h)"])
    _style_row(ws)
    for person, s in _by_assignee(tickets).items():
        ws.append([person, s["total"], s["done"], s["estimate"], s["logged"]])
    ws.append([])

    ws.append(["Type", "Tickets"])
    _style_row(ws)
    for ticket_type in ("Story", "Task", "FR", "Bug"):
        ws.append([ticket_type, sum(t["Type"] == ticket_type for t in tickets)])

    ws.column_dimensions["A"].width = 24
    for col in "BCDE":
        ws.column_dimensions[col].width = 14


def _style_row(ws):
    for cell in ws[ws.max_row]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL


def read_board(path):
    """Tickets from any tracker file (used to show old projects)."""
    wb = load_workbook(path, read_only=True)
    return [{k: t[k] for k in ("ID", "Type", "Title", "Assignee", "Status")} for t in _rows(wb["Tickets"])]
