"""The tools each team member uses. Team rules are enforced here, not just in prompts.

make_tools(member) returns the tools for one person, signed with their name.

Rules enforced:
  - Only a ticket's assignee moves it. The Tech Lead moves tickets in review.
  - Building starts only after the Engineering Manager AND the Tech Lead approve the plan.
  - A ticket must be in the active sprint to start; a sprint cannot exceed each person's capacity.
  - Submitting for review needs: commits on the ticket branch and passing tests.
  - Time is measured, not logged by hand: a ticket's clock runs while it is In Progress and under review.
  - Only the Tech Lead approves (merges) or sends back work. Approval re-runs the tests.
  - New FRs from anyone but the PM wait for PM approval; new bugs wait for triage.
  - An FR closes itself when all its tasks are done.
"""

from langchain.tools import tool

import config
import events
import gitops
import memory
import project
import sandbox
import tracker

MANAGER = config.MANAGER.name
TECH_LEAD = next((m.name for m in config.of_kind("tech_lead")), "")
PRODUCT = next((m.name for m in config.of_kind("product")), "")
NAMES = [m.name for m in config.TEAM]


def log(who, message):
    """Send a ticket action to the log, the database and the office view, plus the latest board."""
    events.emit("ticket", agent=who, text=message)
    events.emit("board", tickets=tracker.board())


def plan_approvers():
    row = memory.get_project(project.current.name)
    return set(filter(None, (row or {}).get("plan_approved_by", "").split(",")))


def plan_approved():
    return {MANAGER, TECH_LEAD} <= plan_approvers()


def close_finished_frs(ticket, closer):
    """Mark the parent FR Done once every task under it is Done or Rejected."""
    parent = ticket.get("parent")
    if not parent:
        return
    try:
        fr = tracker.get_ticket(parent, with_history=False)
    except ValueError:
        return
    if fr["type"] != "FR" or fr["status"] == "Done":
        return
    children = tracker.list_tickets(parent=parent)
    if children and all(c["status"] in ("Done", "Rejected") for c in children):
        tracker.update_ticket(parent, status="Done")
        tracker.add_comment(parent, PRODUCT or closer, "All tasks for this requirement are done. Closing the FR.")
        log(PRODUCT or closer, f"{parent}: FR closed, all tasks done")


def make_tools(member):  # noqa: C901 (one place for all tools keeps the rules easy to read)
    me = member.name

    # ------------------------------------------------------------ everyone

    @tool
    def create_ticket(ticket_type: str, title: str, description: str, assignee: str = "",
                      priority: str = "Medium", estimate_min: float = 0, parent: str = "") -> str:
        """Create a ticket.

        ticket_type: Story, Task, FR (new functional requirement) or Bug.
        assignee: a team member's name, or empty.
        priority: Low, Medium, High or Critical.
        estimate_min: estimated agent-minutes (how long an AI agent takes, not a human).
        parent: the related FR/Story ticket ID.
        New tickets go to the backlog; the manager plans them into a sprint.
        FRs from anyone but the Product Manager wait for PM approval. Bugs wait for triage.
        """
        if ticket_type not in tracker.TYPES:
            return "Error: ticket_type must be Story, Task, FR or Bug."
        if assignee and assignee not in NAMES:
            return f"Error: assignee must be one of {NAMES}."
        status = "To Do"
        if ticket_type == "FR" and member.kind != "product":
            status = "Pending Approval"
        elif ticket_type == "Bug":
            status = "Triage"
        ticket_id = tracker.create_ticket(ticket_type, title, description, me, assignee, priority,
                                          estimate_min, parent, status)
        if ticket_type in ("Task", "Story", "Bug"):
            tracker.update_ticket(ticket_id, sprint=0)  # backlog until planned into a sprint
        log(me, f"created {ticket_id} [{ticket_type}] {title} -> {status}")
        return f"Created {ticket_id} with status '{status}'."

    @tool
    def list_tickets(status: str = "", assignee: str = "", ticket_type: str = "") -> str:
        """List tickets. All filters are optional."""
        rows = tracker.list_tickets(status, assignee, ticket_type)
        if not rows:
            return "No tickets match."
        return "\n".join(
            f"{t['id']} | {t['type']} | {t['status']} | {t['priority']} | {t['assignee'] or 'Unassigned'} | "
            f"sprint {t['sprint'] or 'backlog'} | est {t['estimate_min']} min, measured {t['logged_min']} min | "
            f"parent {t['parent'] or '-'} | {t['title']}" for t in rows)

    @tool
    def get_ticket(ticket_id: str) -> str:
        """Show one ticket with its description, comments, measured time and test results."""
        try:
            t = tracker.get_ticket(ticket_id)
        except ValueError as e:
            return str(e)
        comments = "\n".join(f"  - {c['author']} ({c['time']}): {c['text']}" for c in t.pop("comments")) or "  (none)"
        tests = t.pop("tests")
        t.pop("worklog")
        last = f"{'PASSED' if tests[-1]['passed'] else 'FAILED'} ({tests[-1]['author']})" if tests else "never run"
        fields = "\n".join(f"{k}: {v}" for k, v in t.items() if k != "project")
        return f"{fields}\nlast test run: {last}\nComments:\n{comments}"

    @tool
    def add_comment(ticket_id: str, comment: str) -> str:
        """Add a comment to a ticket: progress, decisions, review feedback, questions."""
        try:
            tracker.add_comment(ticket_id, me, comment)
        except ValueError as e:
            return str(e)
        log(me, f"commented on {ticket_id}")
        return "Comment added."

    @tool
    def sprint_dashboard() -> str:
        """The sprint dashboard: tickets by status, work and load by person, plan approval."""
        approvers = ", ".join(sorted(plan_approvers())) or "nobody yet"
        return (f"{tracker.dashboard_text()}\nPlan approved by: {approvers} "
                f"({'APPROVED' if plan_approved() else 'needs Engineering Manager and Tech Lead'})\n"
                f"Sprint capacity: {config.SPRINT_CAPACITY} agent-minutes per person. "
                f"Max sprints: {config.MAX_SPRINTS}.")

    @tool
    def update_status(ticket_id: str, status: str) -> str:
        """Move one of your own tickets to To Do, In Progress or Done.

        Code tickets (assigned to engineers or QA) use start_ticket and submit_for_review instead,
        and only the Tech Lead can approve them.
        """
        if status not in ("To Do", "In Progress", "Done"):
            return "Error: status must be To Do, In Progress or Done."
        try:
            t = tracker.get_ticket(ticket_id, with_history=False)
        except ValueError as e:
            return str(e)
        if t["status"] in ("Pending Approval", "Triage", "Rejected"):
            return f"Blocked: {ticket_id} is '{t['status']}'. It must be approved or triaged first."
        if t["assignee"] != me:
            return f"Blocked: only the assignee ({t['assignee'] or 'nobody yet'}) can move {ticket_id}."
        owner = config.BY_NAME.get(t["assignee"])
        if owner and owner.builds_code and status == "Done":
            return "Blocked: code tickets go through submit_for_review, and the Tech Lead approves them."
        tracker.update_ticket(ticket_id, by=me, status=status)
        log(me, f"{ticket_id}: {t['status']} -> {status}")
        if status == "Done":
            close_finished_frs(t, me)
        return f"{ticket_id} is now '{status}'."

    # ------------------------------------------------------------ docs in the main checkout

    @tool
    def commit_docs(message: str) -> str:
        """Commit the documents you wrote in /docs/ and the project's /README.md to the project branch."""
        ws = project.current.workspace
        gitops.git(ws, "add", "docs")
        if (ws / "README.md").exists():
            gitops.git(ws, "add", "README.md")
        code, out = gitops.git(ws, "commit", "-m", f"docs: {message}", author=me)
        if code != 0:
            return f"Nothing committed: {out[-300:]}"
        log(me, f"committed docs: {message}")
        return "Committed."

    # ------------------------------------------------------------ manager

    @tool
    def assign_ticket(ticket_id: str, assignee: str, estimate_min: float = 0) -> str:
        """Assign a ticket to a team member, optionally setting the estimate in agent-minutes."""
        if assignee not in NAMES:
            return f"Error: assignee must be one of {NAMES}."
        fields = {"assignee": assignee}
        if estimate_min:
            fields["estimate_min"] = estimate_min
        try:
            tracker.update_ticket(ticket_id, **fields)
        except ValueError as e:
            return str(e)
        log(me, f"assigned {ticket_id} to {assignee}")
        return f"{ticket_id} assigned to {assignee}."

    @tool
    def plan_sprint(goal: str, ticket_ids: list[str]) -> str:
        """Start the next sprint with a goal and the tickets in it.

        Every ticket needs an assignee and an estimate. Each person's total estimate must fit
        the sprint capacity. Close the current sprint first with close_sprint.
        """
        active = tracker.current_sprint()
        if active:
            return f"Blocked: sprint {active} is still active. Close it with close_sprint first."
        if len(tracker.list_sprints()) >= config.MAX_SPRINTS:
            return f"Blocked: the project allows at most {config.MAX_SPRINTS} sprints. Wrap up instead."
        load, problems = {}, []
        for tid in ticket_ids:
            try:
                t = tracker.get_ticket(tid, with_history=False)
            except ValueError as e:
                problems.append(str(e))
                continue
            if t["status"] in ("Pending Approval", "Triage", "Rejected", "Done"):
                problems.append(f"{tid} is {t['status']}")
            if not t["assignee"] or not t["estimate_min"]:
                problems.append(f"{tid} needs an assignee and an estimate")
            load[t["assignee"]] = load.get(t["assignee"], 0) + (t["estimate_min"] or 0)
        over = [f"{who} {m} min" for who, m in load.items() if m > config.SPRINT_CAPACITY]
        if over:
            problems.append(f"over capacity ({config.SPRINT_CAPACITY} min each): {', '.join(over)}")
        if not ticket_ids:
            problems.append("no tickets given")
        if problems:
            return "Blocked: " + "; ".join(problems)
        number = tracker.start_sprint(goal)
        for tid in ticket_ids:
            tracker.update_ticket(tid, sprint=number)
        log(me, f"started sprint {number}: {goal} ({len(ticket_ids)} tickets)")
        events.emit("sprint", agent=me, number=number, goal=goal, text=f"Sprint {number} started: {goal}")
        return f"Sprint {number} started with {len(ticket_ids)} tickets. Load: {load}"

    @tool
    def close_sprint() -> str:
        """Close the active sprint. Unfinished tickets go back to the backlog for the next sprint."""
        number = tracker.current_sprint()
        if not number:
            return "No active sprint."
        carried = []
        for t in tracker.list_tickets(sprint=number):
            if t["status"] not in ("Done", "Rejected"):
                tracker.update_ticket(t["id"], sprint=0)
                tracker.add_comment(t["id"], me, f"Carried over from sprint {number}.")
                carried.append(t["id"])
        tracker.close_sprint(number)
        done = [t["id"] for t in tracker.list_tickets(sprint=number) if t["status"] == "Done"]
        log(me, f"closed sprint {number}: {len(done)} done, {len(carried)} carried over")
        events.emit("sprint", agent=me, number=number, text=f"Sprint {number} closed")
        return f"Sprint {number} closed. Done: {done}. Carried over to the backlog: {carried or 'none'}."

    @tool
    def standup() -> str:
        """Run a daily standup: what each person did, is doing, and what blocks them.

        Saves the notes to /docs/standups.md and returns them.
        """
        lines = [f"## Standup, sprint {tracker.current_sprint() or '-'} ({memory.now()})"]
        for m in config.TEAM:
            if m.kind == "manager":
                continue
            did = memory.query("SELECT ticket, note FROM worklog WHERE project = ? AND author = ? "
                               "ORDER BY rowid DESC LIMIT 3", (project.current.name, m.name))
            mine = tracker.list_tickets(assignee=m.name)
            doing = [t["id"] for t in mine if t["status"] in ("In Progress", "In Review")]
            failing = [t["id"] for t in mine if t["status"] == "In Progress"
                       and tracker.get_ticket(t["id"])["tests"] and not tracker.last_test_passed(t["id"])]
            did_text = ", ".join(f"{d['ticket']} ({d['note'][:60]})" for d in did) or "nothing logged yet"
            lines.append(f"- **{m.name}**: did {did_text}; doing {', '.join(doing) or 'nothing'}; "
                         f"blocked by failing tests: {', '.join(failing) or 'no'}")
        note = "\n".join(lines) + "\n\n"
        path = project.current.workspace / "docs" / "standups.md"
        path.parent.mkdir(exist_ok=True)
        with path.open("a") as f:
            f.write(note)
        events.emit("standup", agent=me, text=note)
        return note

    @tool
    def git_push() -> str:
        """Push the project branch (docs and merged code) to GitHub."""
        ok, msg = gitops.push_project()
        log(me, "pushed to GitHub" if ok else msg)
        return msg

    # ------------------------------------------------------------ manager + tech lead

    @tool
    def approve_plan(approve: bool, comment: str) -> str:
        """Approve or reject the plan (/docs/plan.md and the tickets). Building starts only
        after both the Engineering Manager and the Tech Lead approve. Rejecting clears all approvals."""
        approvers = plan_approvers()
        if approve:
            approvers.add(me)
        else:
            approvers.clear()
        memory.update_project(project.current.name, plan_approved_by=",".join(sorted(approvers)))
        events.emit("plan", agent=me, approved=approve,
                    text=f"{'approved' if approve else 'rejected'} the plan: {comment}")
        state = ("APPROVED, building can start" if plan_approved()
                 else f"approved by: {', '.join(sorted(approvers)) or 'nobody'}")
        return f"Recorded. Plan {state}."

    # ------------------------------------------------------------ product manager

    @tool
    def approve_fr(ticket_id: str, approve: bool, reason: str) -> str:
        """Approve or reject a new FR ticket that is 'Pending Approval'."""
        t = tracker.get_ticket(ticket_id, with_history=False)
        if t["type"] != "FR" or t["status"] != "Pending Approval":
            return f"{ticket_id} is not an FR pending approval."
        tracker.update_ticket(ticket_id, status="To Do" if approve else "Rejected")
        tracker.add_comment(ticket_id, me, ("Approved: " if approve else "Rejected: ") + reason)
        log(me, f"{'approved' if approve else 'rejected'} FR {ticket_id}")
        return f"{ticket_id} {'approved; the manager plans its tasks' if approve else 'rejected'}."

    @tool
    def triage_bug(ticket_id: str, priority: str, add_to_sprint: bool, reason: str) -> str:
        """Review a Bug in 'Triage': set priority, then add it to the active sprint or reject it."""
        t = tracker.get_ticket(ticket_id, with_history=False)
        if t["type"] != "Bug" or t["status"] != "Triage":
            return f"{ticket_id} is not a bug in Triage."
        if add_to_sprint:
            tracker.update_ticket(ticket_id, status="To Do", priority=priority, sprint=tracker.current_sprint())
        else:
            tracker.update_ticket(ticket_id, status="Rejected", priority=priority)
        tracker.add_comment(ticket_id, me, f"Triage ({priority}): {reason}")
        log(me, f"triaged bug {ticket_id} -> {'sprint' if add_to_sprint else 'rejected'}")
        return f"{ticket_id} {'added to the sprint' if add_to_sprint else 'rejected'} as {priority}."

    # ------------------------------------------------------------ builders (engineers, QA)

    @tool
    def start_ticket(ticket_id: str) -> str:
        """Start (or continue) one of your tickets: checks it out on its own branch in your worktree."""
        if not plan_approved():
            return "Blocked: the plan is not approved yet by both the Engineering Manager and the Tech Lead."
        try:
            t = tracker.get_ticket(ticket_id, with_history=False)
        except ValueError as e:
            return str(e)
        if t["assignee"] != me:
            return f"Blocked: {ticket_id} is assigned to {t['assignee'] or 'nobody'}, not you."
        if t["status"] in ("Pending Approval", "Triage", "Rejected", "Done"):
            return f"Blocked: {ticket_id} is {t['status']}."
        if not t["sprint"] or t["sprint"] != tracker.current_sprint():
            return f"Blocked: {ticket_id} is not in the active sprint. Ask the manager to plan it."
        ok, out = gitops.start_ticket(member, ticket_id)
        if not ok:
            return f"Could not start: {out}"
        if t["status"] != "In Progress":
            tracker.update_ticket(ticket_id, by=me, status="In Progress", branch=f"ticket/{ticket_id}")
            log(me, f"{ticket_id}: {t['status']} -> In Progress")
        else:
            tracker.start_clock(ticket_id)  # rework: the clock runs again from now
        return (f"On branch ticket/{ticket_id}. Your files are at / (your own worktree). "
                "Write code in /src/ and pytest tests in /tests/.")

    @tool
    def commit_files(ticket_id: str, message: str, files: list[str]) -> str:
        """Commit only the files you list (e.g. ["/src/cli.py", "/tests/test_cli.py"]) to your ticket branch."""
        ok, out = gitops.commit_files(member, ticket_id, message, files)
        if ok:
            log(me, f"committed {ticket_id}: {message}")
        return ("Committed.\n" if ok else "Not committed: ") + out[-600:]

    @tool
    def sync_with_base() -> str:
        """Merge the latest project branch (other people's merged work) into your ticket branch."""
        ok, out = gitops.sync_with_base(member)
        return ("Synced.\n" if ok else "") + out[-800:]

    @tool
    def submit_for_review(ticket_id: str, summary: str) -> str:
        """Send your ticket to the Tech Lead: needs commits and passing tests.
        On GitHub this pushes your branch and opens a pull request."""
        t = tracker.get_ticket(ticket_id, with_history=False)
        if t["assignee"] != me or t["status"] != "In Progress":
            return f"Blocked: {ticket_id} must be yours and In Progress (it is {t['status']}, {t['assignee']})."
        problems = []
        if not gitops.commits_ahead(ticket_id):
            problems.append("no commits on the ticket branch (use commit_files)")
        if gitops.dirty_files(project.current.worktree(member)):
            problems.append("uncommitted changes in your worktree")
        if not tracker.last_test_passed(ticket_id):
            problems.append("tests have not passed (use run_tests)")
        if problems:
            return "Blocked: " + "; ".join(problems) + "."
        pr = ""
        if gitops.use_pull_requests():
            try:
                pr = gitops.open_pull_request(t)
            except RuntimeError as e:
                return f"Could not open the pull request: {e}"
            tracker.update_ticket(ticket_id, pr_url=pr)
            gitops.comment_on_pr(pr, me, summary)
        tracker.update_ticket(ticket_id, by=me, status="In Review")
        tracker.add_comment(ticket_id, me, f"Ready for review: {summary}")
        log(me, f"{ticket_id}: In Progress -> In Review")
        return f"{ticket_id} is In Review." + (f" PR: {pr}" if pr else "")

    @tool
    def run_tests(ticket_id: str) -> str:
        """Run the pytest tests in a locked-down Docker container and record the result on the ticket.

        Builders: tests your current worktree (including uncommitted changes) for your own ticket.
        Tech Lead / QA on someone else's ticket: tests that ticket's committed branch.
        ticket_id "main" tests the project branch (all merged work).
        """
        try:
            if ticket_id == "main":
                data = sandbox.tar_git_ref(project.current.workspace, project.current.branch)
            else:
                t = tracker.get_ticket(ticket_id, with_history=False)
                mine = member.builds_code and t["assignee"] == me
                if mine and gitops.current_branch(project.current.worktree(member)) == f"ticket/{ticket_id}":
                    data = sandbox.tar_directory(project.current.worktree(member))
                else:
                    data = sandbox.tar_git_ref(project.current.workspace, f"ticket/{ticket_id}")
        except (ValueError, RuntimeError) as e:
            return f"Could not run tests: {e}"
        events.emit("tests", agent=me, text=f"running tests for {ticket_id}")
        passed, output = sandbox.run_tests(data)
        if ticket_id != "main":
            tracker.record_test(ticket_id, me, passed, output)
        events.emit("tests", agent=me, passed=passed, text=f"tests {'passed' if passed else 'FAILED'} for {ticket_id}")
        return output[-3000:]

    # ------------------------------------------------------------ tech lead review

    @tool
    def review_ticket(ticket_id: str) -> str:
        """Show what a ticket changes: the diff against the project branch and the last test result."""
        try:
            t = tracker.get_ticket(ticket_id)
        except ValueError as e:
            return str(e)
        if t["status"] == "In Review":
            tracker.start_clock(ticket_id)  # review time counts from here
        stat, diff = gitops.diff_for_review(ticket_id)
        tests = t["tests"]
        last = f"{'PASSED' if tests[-1]['passed'] else 'FAILED'} by {tests[-1]['author']}" if tests else "never run"
        return (f"{ticket_id}: {t['title']} ({t['status']}, {t['assignee']})\nPR: {t['pr_url'] or 'local'}\n"
                f"Last test run: {last}\n\nFiles changed:\n{stat}\n\nDiff:\n{diff}")

    @tool
    def read_ticket_file(ticket_id: str, path: str) -> str:
        """Read a whole file as it is on a ticket's branch (ticket_id "" = the project branch)."""
        return gitops.show_file(ticket_id, path)[:20000]

    @tool
    def approve_ticket(ticket_id: str, comment: str) -> str:
        """Approve a ticket in review: runs its tests, merges it (the PR on GitHub), sets it Done."""
        t = tracker.get_ticket(ticket_id, with_history=False)
        if t["status"] != "In Review":
            return f"{ticket_id} is {t['status']}, not In Review."
        passed, output = sandbox.run_tests(sandbox.tar_git_ref(project.current.workspace, f"ticket/{ticket_id}"))
        tracker.record_test(ticket_id, me, passed, output)
        if not passed:
            return f"Not approved: the tests fail on the branch. Use request_changes.\n{output[-1500:]}"
        ok, out = gitops.merge_ticket(t)
        if not ok:
            return (f"Could not merge: {out[-800:]}\nUse request_changes and ask the engineer "
                    "to run sync_with_base, fix conflicts and resubmit.")
        gitops.comment_on_pr(t["pr_url"], me, f"Approved: {comment}")
        tracker.update_ticket(ticket_id, by=me, status="Done")
        tracker.add_comment(ticket_id, me, f"Approved and merged: {comment}")
        log(me, f"{ticket_id}: In Review -> Done")
        close_finished_frs(t, me)
        return f"{ticket_id} approved, merged and Done."

    @tool
    def request_changes(ticket_id: str, comment: str) -> str:
        """Send a ticket in review back to its owner with what must change."""
        t = tracker.get_ticket(ticket_id, with_history=False)
        if t["status"] != "In Review":
            return f"{ticket_id} is {t['status']}, not In Review."
        tracker.update_ticket(ticket_id, by=me, status="In Progress")
        tracker.add_comment(ticket_id, me, f"Changes requested: {comment}")
        gitops.comment_on_pr(t["pr_url"], me, f"Changes requested: {comment}")
        log(me, f"{ticket_id}: In Review -> In Progress")
        return f"{ticket_id} sent back to {t['assignee']}."

    # ------------------------------------------------------------ who gets what

    common = [create_ticket, list_tickets, get_ticket, add_comment, sprint_dashboard]
    by_kind = {
        "manager": [assign_ticket, plan_sprint, close_sprint, standup, approve_plan, commit_docs, git_push],
        "product": [update_status, approve_fr, triage_bug, commit_docs],
        "tech_lead": [update_status, assign_ticket, approve_plan, triage_bug, commit_docs, run_tests,
                      review_ticket, read_ticket_file, approve_ticket, request_changes],
        "engineer": [start_ticket, commit_files, sync_with_base, run_tests, submit_for_review, read_ticket_file],
        "qa": [start_ticket, commit_files, sync_with_base, run_tests, submit_for_review, read_ticket_file],
    }
    return common + by_kind[member.kind]
