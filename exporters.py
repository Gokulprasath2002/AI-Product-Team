"""Export a project's tickets to Excel or Google Sheets.

The database is the source of truth; these are copies for people to read.
Exports run in the background, at most once every few seconds per project,
so a burst of ticket changes causes one export, not dozens.

Excel:  projects/<project>/sprint_tracker.xlsx (written to a temp file, then swapped in)
Sheets: set tracker_export: sheets in config.yaml, plus in .env:
          GOOGLE_SERVICE_ACCOUNT_FILE=/path/to/service-account.json
          GOOGLE_SHEET_ID=<the id in the sheet's URL>
        Share the sheet with the service account's email (Editor).
"""

import logging
import os
import threading
import time

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

import memory
from config import DATA, TRACKER_EXPORT

log = logging.getLogger("ai_product")
DELAY_SECONDS = 3

_pending = set()
_lock = threading.Lock()
_wake = threading.Event()


def schedule(project_name):
    with _lock:
        _pending.add(project_name)
    _wake.set()


def flush():
    """Export everything pending now (used at the end of a run and in tests)."""
    with _lock:
        names = list(_pending)
        _pending.clear()
    for name in names:
        export(name)


def _worker():
    while True:
        _wake.wait()
        time.sleep(DELAY_SECONDS)
        _wake.clear()
        try:
            flush()
        except Exception:
            log.exception("Ticket export failed")


threading.Thread(target=_worker, daemon=True, name="tracker-export").start()


# ---------------------------------------------------------------- data

def _sheets_data(name):
    tickets = memory.query("SELECT id, type, title, description, parent, assignee, reporter, status, priority, "
                           "estimate_min, logged_min, sprint, branch, pr_url, created, updated "
                           "FROM tickets WHERE project = ? ORDER BY id", (name,))
    comments = memory.query("SELECT ticket, author, time, text FROM comments WHERE project = ?", (name,))
    worklog = memory.query("SELECT ticket, author, minutes, note, time FROM worklog WHERE project = ?", (name,))
    dashboard = [["Status", "Tickets"]]
    for status in ("Pending Approval", "Triage", "To Do", "In Progress", "In Review", "Done", "Rejected"):
        dashboard.append([status, sum(t["status"] == status for t in tickets)])
    dashboard += [[], ["Assignee", "Tickets", "Done", "Estimate (min)", "Measured (min)"]]
    people = {}
    for t in tickets:
        p = people.setdefault(t["assignee"] or "Unassigned", [0, 0, 0, 0])
        p[0] += 1
        p[1] += t["status"] == "Done"
        p[2] += t["estimate_min"] or 0
        p[3] = round(p[3] + (t["logged_min"] or 0), 1)
    dashboard += [[k, *v] for k, v in people.items()]

    def table(rows):
        if not rows:
            return [[]]
        return [list(rows[0].keys())] + [list(r.values()) for r in rows]

    return {"Tickets": table(tickets), "Comments": table(comments), "WorkLog": table(worklog), "Dashboard": dashboard}


def export(name):
    data = _sheets_data(name)
    if TRACKER_EXPORT == "sheets":
        _to_sheets(name, data)
    else:
        _to_excel(name, data)


# ---------------------------------------------------------------- Excel

def _to_excel(name, data):
    folder = DATA / "projects" / name
    if not folder.exists():
        return
    wb = Workbook()
    wb.remove(wb.active)
    header = (Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="334155"))
    for title, rows in data.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
        for cell in ws[1]:
            cell.font, cell.fill = header
    tmp = folder / "sprint_tracker.xlsx.tmp"
    wb.save(tmp)
    os.replace(tmp, folder / "sprint_tracker.xlsx")  # atomic: readers never see a half-written file


# ---------------------------------------------------------------- Google Sheets

_client = None


def _to_sheets(name, data):
    global _client
    import gspread  # only needed when Sheets export is on

    key_file, sheet_id = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE"), os.getenv("GOOGLE_SHEET_ID")
    if not key_file or not sheet_id:
        raise RuntimeError("Sheets export needs GOOGLE_SERVICE_ACCOUNT_FILE and GOOGLE_SHEET_ID in .env")
    _client = _client or gspread.service_account(filename=key_file)
    book = _client.open_by_key(sheet_id)
    existing = {ws.title: ws for ws in book.worksheets()}
    for title, rows in data.items():
        tab = f"{name[:80]} · {title}"  # one tab per project and sheet
        ws = existing.get(tab) or book.add_worksheet(tab, rows=max(len(rows), 10), cols=20)
        ws.clear()
        ws.update([[("" if v is None else v) for v in row] for row in rows], "A1")
