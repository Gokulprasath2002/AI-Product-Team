"""Tools the team members use: tickets, approvals, git.

Each role gets its own copy of the tools (make_tools), so every comment,
hours entry and status change is signed with the right name. Team rules
are enforced here in code, not only in the prompts.
"""

import os
import subprocess

from langchain.tools import tool

import events
import project
import tracker

EM = "Engineering Manager"
PM = "Product Manager"
TL = "Tech Lead"
SE1 = "Software Engineer 1"
SE2 = "Software Engineer 2"
TEAM = [EM, PM, TL, SE1, SE2]
ENGINEERS = [SE1, SE2]


def log(role, message):
    """Send a ticket action to the log file and the office view, plus the latest board."""
    events.emit("ticket", agent=role, text=message)
    board = [{k: t[k] for k in ("ID", "Type", "Title", "Assignee", "Status")}
             for t in tracker.list_tickets()]
    events.emit("board", tickets=board)


# ---------- git helpers ----------

def _git(*args, author=None):
    env = dict(os.environ, GIT_COMMITTER_NAME="AI Product Team",
               GIT_COMMITTER_EMAIL="ai-team@example.com")
    if author:
        env["GIT_AUTHOR_NAME"] = author
        env["GIT_AUTHOR_EMAIL"] = author.lower().replace(" ", ".") + "@example.com"
    result = subprocess.run(["git", *args], cwd=project.current.workspace, env=env,
                            capture_output=True, text=True)
    output = (result.stdout + result.stderr).strip()
    token = os.getenv("GITHUB_TOKEN")
    if token:
        output = output.replace(token, "***")  # never leak the token
    return result.returncode, output


def _auth_url():
    """GitHub URL with the token in it, or None if GitHub is not set up."""
    repo, token = os.getenv("GITHUB_REPO_URL"), os.getenv("GITHUB_TOKEN")
    if not repo or not token:
        return None
    return repo.replace("https://", f"https://x-access-token:{token}@")


def init_workspace():
    """Create the project's code repository, starting from GitHub's main branch if set up."""
    workspace = project.current.workspace
    workspace.mkdir(exist_ok=True)
    _git("init", "-b", project.current.branch)
    url = _auth_url()
    if url:  # start from main (e.g. the repo's README) so the branch shares history with it
        code, out = _git("pull", "--no-rebase", url, "main", author="AI Product Team")
        if code != 0 and "couldn't find remote ref" not in out:
            print(f"Warning: could not pull from GitHub: {out}")


# ---------- tools ----------

def make_tools(role):
    """Return the tools for one team member."""

    @tool
    def create_ticket(ticket_type: str, title: str, description: str, assignee: str = "",
                      priority: str = "Medium", estimate_h: float = 0, parent: str = "") -> str:
        """Create a ticket.

        ticket_type: Story, Task, FR (new functional requirement) or Bug.
        assignee: one of Engineering Manager, Product Manager, Tech Lead,
            Software Engineer 1, Software Engineer 2 (or empty).
        priority: Low, Medium, High or Critical.
        parent: ID of the related Story/FR ticket, if any.
        New FRs from anyone but the Product Manager wait for PM approval.
        New Bugs wait for triage before they join the sprint.
        """
        if ticket_type not in ("Story", "Task", "FR", "Bug"):
            return "Error: ticket_type must be Story, Task, FR or Bug."
        if assignee and assignee not in TEAM:
            return f"Error: assignee must be one of {TEAM}."
        status = "To Do"
        if ticket_type == "FR" and role != PM:
            status = "Pending Approval"
        elif ticket_type == "Bug":
            status = "Triage"
        ticket_id = tracker.create_ticket(ticket_type, title, description, role, assignee,
                                          priority, estimate_h, parent, status)
        log(role, f"created {ticket_id} [{ticket_type}] {title} -> {status}")
        return f"Created {ticket_id} with status '{status}'."

    @tool
    def list_tickets(status: str = "", assignee: str = "", ticket_type: str = "") -> str:
        """List tickets. All filters are optional."""
        tickets = tracker.list_tickets(status, assignee, ticket_type)
        if not tickets:
            return "No tickets match."
        return "\n".join(
            f"{t['ID']} | {t['Type']} | {t['Status']} | {t['Priority']} | "
            f"{t['Assignee'] or 'Unassigned'} | est {t['Estimate_h']}h, logged {t['Logged_h']}h | {t['Title']}"
            for t in tickets
        )

    @tool
    def get_ticket(ticket_id: str) -> str:
        """Show one ticket with its description and comments."""
        try:
            t = tracker.get_ticket(ticket_id)
        except ValueError as e:
            return str(e)
        comments = "\n".join(f"  - {c['Author']} ({c['Time']}): {c['Comment']}"
                             for c in t.pop("comments")) or "  (none)"
        fields = "\n".join(f"{k}: {v}" for k, v in t.items())
        return f"{fields}\nComments:\n{comments}"

    @tool
    def add_comment(ticket_id: str, comment: str) -> str:
        """Add a comment to a ticket (progress notes, review feedback, questions)."""
        try:
            tracker.add_comment(ticket_id, role, comment)
        except ValueError as e:
            return str(e)
        log(role, f"commented on {ticket_id}")
        return "Comment added."

    @tool
    def log_hours(ticket_id: str, hours: float, note: str) -> str:
        """Log hours you spent on a ticket, with a short note on what you did."""
        if hours <= 0:
            return "Error: hours must be greater than 0."
        try:
            tracker.log_hours(ticket_id, role, hours, note)
        except ValueError as e:
            return str(e)
        log(role, f"logged {hours}h on {ticket_id}")
        return "Hours logged."

    @tool
    def update_status(ticket_id: str, status: str) -> str:
        """Move a ticket to: To Do, In Progress, In Review or Done.

        Software Engineers cannot set Done: they move work to In Review and
        the Tech Lead reviews it and sets Done.
        """
        if status not in ("To Do", "In Progress", "In Review", "Done"):
            return "Error: status must be To Do, In Progress, In Review or Done."
        try:
            t = tracker.get_ticket(ticket_id)
        except ValueError as e:
            return str(e)
        if t["Status"] in ("Pending Approval", "Triage", "Rejected"):
            return f"Blocked: {ticket_id} is '{t['Status']}'. It must be approved or triaged first."
        reviewing = role == TL and t["Status"] in ("In Review", "Done")
        if role != t["Assignee"] and not reviewing:
            return (f"Blocked: only the assignee ({t['Assignee'] or 'nobody yet'}) can move {ticket_id}. "
                    "Delegate the work to them instead.")
        if status == "Done" and role in ENGINEERS:
            return "Blocked: move it to 'In Review'. The Tech Lead marks it Done after review."
        if status in ("In Review", "Done") and t["Type"] != "FR":
            if not (t["Logged_h"] or 0) > 0:
                return f"Blocked: log your hours on {ticket_id} first."
            if role in ENGINEERS and ticket_id not in _git("log", "--format=%s")[1]:
                return f"Blocked: no commit for {ticket_id} yet. Write the code and call git_commit first."
        tracker.update_ticket(ticket_id, Status=status)
        log(role, f"{ticket_id}: {t['Status']} -> {status}")
        return f"{ticket_id} is now '{status}'."

    @tool
    def assign_ticket(ticket_id: str, assignee: str, estimate_h: float = 0) -> str:
        """Assign a ticket to a team member, optionally setting the estimate in hours."""
        if assignee not in TEAM:
            return f"Error: assignee must be one of {TEAM}."
        fields = {"Assignee": assignee}
        if estimate_h:
            fields["Estimate_h"] = estimate_h
        try:
            tracker.update_ticket(ticket_id, **fields)
        except ValueError as e:
            return str(e)
        log(role, f"assigned {ticket_id} to {assignee}")
        return f"{ticket_id} assigned to {assignee}."

    @tool
    def approve_fr(ticket_id: str, approve: bool, reason: str) -> str:
        """Approve or reject a new FR ticket that is 'Pending Approval'."""
        t = tracker.get_ticket(ticket_id)
        if t["Type"] != "FR" or t["Status"] != "Pending Approval":
            return f"{ticket_id} is not an FR pending approval."
        if approve:
            tracker.update_ticket(ticket_id, Status="To Do", Sprint=tracker.SPRINT)
        else:
            tracker.update_ticket(ticket_id, Status="Rejected")
        tracker.add_comment(ticket_id, role, ("Approved: " if approve else "Rejected: ") + reason)
        log(role, f"{'approved' if approve else 'rejected'} FR {ticket_id}")
        return f"{ticket_id} {'approved and added to the sprint' if approve else 'rejected'}."

    @tool
    def triage_bug(ticket_id: str, priority: str, add_to_sprint: bool, reason: str) -> str:
        """Review a Bug in 'Triage': set priority and add it to the sprint or reject it."""
        t = tracker.get_ticket(ticket_id)
        if t["Type"] != "Bug" or t["Status"] != "Triage":
            return f"{ticket_id} is not a bug in Triage."
        if add_to_sprint:
            tracker.update_ticket(ticket_id, Status="To Do", Priority=priority, Sprint=tracker.SPRINT)
        else:
            tracker.update_ticket(ticket_id, Status="Rejected", Priority=priority)
        tracker.add_comment(ticket_id, role, f"Triage ({priority}): {reason}")
        log(role, f"triaged bug {ticket_id} -> {'sprint' if add_to_sprint else 'rejected'}")
        return f"{ticket_id} {'added to the sprint' if add_to_sprint else 'rejected'} as {priority}."

    @tool
    def sprint_dashboard() -> str:
        """Show the sprint dashboard: tickets by status and work by person."""
        return tracker.dashboard_text()

    @tool
    def git_commit(ticket_id: str, message: str) -> str:
        """Commit all changed files in the code workspace. Commit after finishing a ticket."""
        _git("add", "-A")
        code, out = _git("commit", "-m", f"{ticket_id}: {message}", author=role)
        if code != 0:
            return f"Nothing committed: {out}"
        log(role, f"committed {ticket_id}: {message}")
        return f"Committed.\n{out}"

    @tool
    def git_push() -> str:
        """Push the project's code to its own GitHub branch (GITHUB_REPO_URL in .env)."""
        url = _auth_url()
        if not url:
            return "Push skipped: GITHUB_REPO_URL or GITHUB_TOKEN is not set in .env."
        # The token goes only into this one command, never into the git config.
        branch = project.current.branch
        code, out = _git("push", url, f"HEAD:refs/heads/{branch}")
        log(role, "pushed to GitHub" if code == 0 else "push FAILED")
        repo = os.getenv("GITHUB_REPO_URL")
        return f"{f'Pushed to {repo} on branch {branch}' if code == 0 else 'Push failed'}.\n{out}"

    common = [create_ticket, list_tickets, get_ticket, add_comment, log_hours, sprint_dashboard]
    extra = {
        EM: [assign_ticket, git_push],  # the manager delegates; it does not move tickets
        PM: [update_status, approve_fr, triage_bug],
        TL: [update_status, assign_ticket, triage_bug, git_commit],
        SE1: [update_status, git_commit],
        SE2: [update_status, git_commit],
    }
    return common + extra[role]
