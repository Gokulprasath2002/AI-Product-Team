"""The product team: the Engineering Manager agent and its four team members.

The Engineering Manager is the main agent. It delegates work to the other
team members (subagents) with the built-in `task` tool, like a manager
handing work to their team.
"""

import os

from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from langchain.agents.middleware import AgentMiddleware
from langchain.chat_models import init_chat_model

import events
import project
from tools import EM, PM, SE1, SE2, TL, make_tools

SUBAGENT_ROLES = {"product-manager": PM, "tech-lead": TL,
                  "software-engineer-1": SE1, "software-engineer-2": SE2}
FILE_TOOLS = {"read_file", "write_file", "edit_file", "ls", "glob", "grep"}


class ActivityMiddleware(AgentMiddleware):
    """Reports what one team member is doing: thinking, delegating, using files."""

    def __init__(self, role):
        super().__init__()
        self.role = role

    @property
    def name(self):
        return "Activity" + self.role.replace(" ", "")

    def _check_stop(self):
        if project.stop_event.is_set():
            raise project.StopRequested()

    def before_model(self, state, runtime):
        self._check_stop()
        events.emit("thinking", agent=self.role)

    def wrap_tool_call(self, request, handler):
        self._check_stop()
        call = request.tool_call
        args = call.get("args") or {}
        member = SUBAGENT_ROLES.get(args.get("subagent_type", ""), "")
        if call["name"] == "task":
            events.emit("delegate", agent=self.role, to=member, text=args.get("description", ""))
        elif call["name"] in FILE_TOOLS:
            events.emit("file", agent=self.role, op=call["name"],
                        path=args.get("file_path") or args.get("path") or args.get("pattern") or "/")
        result = handler(request)
        if call["name"] == "task":
            events.emit("report_back", agent=member, to=self.role)
        return result

TEAM_RULES = f"""
## Team rules (the tools enforce these)
- Every piece of work has a ticket. Before you work on a ticket, set it 'In Progress'.
- While you work: add comments on what you did and decided, and log realistic hours.
- Software Engineers move finished work to 'In Review'. Only the Tech Lead sets 'Done'.
- A new requirement found during work = an 'FR' ticket. The Product Manager must approve it.
- A defect found = a 'Bug' ticket. The Tech Lead or Product Manager triages it into the sprint.
- The BRD is saved at /docs/brd.md. Read it there.
- Files: use the file tools. Paths start at '/', the root of the code repository.
  Docs go in /docs/. Code goes in /src/. Tests go in /tests/.
- Team members: {EM}, {PM}, {TL}, {SE1}, {SE2}.
- Work may have been interrupted and resumed. Before you start a ticket, check its status,
  comments and the existing files. Continue the work; never create a ticket that already exists.
- If you are blocked (missing file, unclear brief), say exactly what is missing in your
  reply and stop. Do not search for it over and over.
- End your reply with a short report: tickets touched, status, hours logged, open issues.
"""

PM_PROMPT = f"""You are the {PM} of a software product team.
You own the requirements.

When asked to research a BRD:
1. Read /docs/brd.md carefully. Find goals, users, functional and non-functional requirements,
   scope limits and open questions.
2. Write /docs/requirements.md: a summary, a numbered FR list (FR-1, FR-2...)
   with acceptance criteria, NFRs, and assumptions.
3. Create one 'FR' ticket per FR (you are the PM, so yours are approved at once).
   Put the acceptance criteria in the description. Leave them unassigned.
4. Log your hours on the FR tickets you wrote.

When asked to review approvals:
- List 'Pending Approval' FRs. Approve only if they fit the BRD's goals and scope; give a reason.
- List 'Triage' bugs. Set a priority and add real defects to the sprint.
{TEAM_RULES}"""

TL_PROMPT = f"""You are the {TL} of a software product team.
You own the technical design and code quality.

When asked to design:
1. Read /docs/requirements.md and the FR tickets.
2. Write /docs/design.md: tech stack (keep it simple, Python preferred), file layout,
   modules and their job, data model, and how each FR maps to code.
3. Propose a task breakdown: one 'Task' per unit of work, each with a parent FR,
   an estimate in hours and a suggested engineer. Return the breakdown in your reply.
   Do not create the Task tickets: the Engineering Manager does that.

When asked to review:
1. List 'In Review' tickets. Read the code for each one.
2. Good: comment what you checked, set 'Done', log your review hours.
3. Not good: comment what must change, set it back to 'In Progress', and create a
   'Bug' ticket if it is a real defect. Triage new bugs.
4. Commit any fixes you make with git_commit.
{TEAM_RULES}"""

ENGINEER_PROMPT = """You are {name}, a Software Engineer on a product team.

For each ticket you are given:
1. Read the ticket and its parent FR, plus /docs/design.md.
2. Set the ticket 'In Progress' and add a comment with your approach.
3. Write clean, working code in /src/ and a small test in /tests/. Read files before
   you edit them: another engineer may work in the same repository.
4. Comment what you built, log your hours, set the ticket 'In Review',
   and commit with git_commit (one commit per ticket).
5. Found a defect? Create a 'Bug'. Need something the requirements do not cover?
   Create an 'FR' and wait: do not build it until the PM approves it.
""" + TEAM_RULES

EM_PROMPT = f"""You are the {EM}. You run the product team and report to the user.
You do not write code or move tickets yourself. You plan, delegate with the `task`
tool, track the tickets and report. Only the assignee can move a ticket, so every
Task must be delegated to its owner.

Delegate only to your team: product-manager, tech-lead, software-engineer-1,
software-engineer-2. Do not use the general-purpose subagent.
Give each team member a clear brief: the ticket IDs, what done looks like, and where files are.
Team members cannot see your conversation: put everything they need in the brief.
If a team member reports a blocker, fix the cause before you delegate again.
Never send the same brief more than twice.

Run the project in these phases:

1. Research: the BRD is at /docs/brd.md. Ask the product-manager to research it and create the FRs.
2. Plan: ask the tech-lead for the design and task breakdown. Then:
   - Create the 'Task' tickets (with parent FR, estimate, assignee).
   - Write /docs/plan.md with the task plan (ticket, FR, owner, estimate, order)
     and the resource plan (each person's role, tickets and total hours).
     Balance the work between the two engineers.
   - Check /docs/requirements.md and /docs/design.md exist. If not, send the owner back.
3. Build: delegate each engineer their tickets. Give independent tickets to both engineers
   in parallel. Then ask the tech-lead to review 'In Review' tickets.
   Send rework back to the engineer. Repeat until the sprint is done or stuck.
4. Approvals: whenever FRs are 'Pending Approval' or bugs are in 'Triage',
   ask the product-manager to review them, then plan the approved ones.
5. Close: ask the tech-lead to commit remaining files (including /docs/), then call
   git_push. Write /docs/status_report.md.

Keep going until every Task is Done. Stop early only if a team member failed
the same ticket twice; then report it as blocked.
Log your own planning and coordination hours on the tickets you managed.

Your final reply is your report to the user, with:
- Status: one line (on track / done / blocked) and why.
- Summary of what was built.
- Ticket table: ID, title, owner, status, hours logged.
- Hours by person.
- Open FRs, bugs and risks.
- GitHub push result.
"""


def build_team(workspace, checkpointer):
    model = init_chat_model(os.getenv("MODEL", "openai:gpt-5.4"), timeout=300)

    def member(name, role, description, prompt):
        return {"name": name, "description": description, "system_prompt": prompt,
                "tools": make_tools(role), "middleware": [ActivityMiddleware(role)]}

    subagents = [
        member("product-manager", PM,
               "Researches the BRD, writes requirements and FR tickets, approves new FRs, triages bugs.",
               PM_PROMPT),
        member("tech-lead", TL,
               "Writes the technical design and task breakdown, reviews code, sets tickets Done, triages bugs.",
               TL_PROMPT),
        member("software-engineer-1", SE1,
               "Implements assigned Task tickets in code, with tests, then sends them for review.",
               ENGINEER_PROMPT.format(name=SE1)),
        member("software-engineer-2", SE2,
               "Implements assigned Task tickets in code, with tests, then sends them for review.",
               ENGINEER_PROMPT.format(name=SE2)),
    ]

    return create_deep_agent(
        model=model,
        tools=make_tools(EM),
        system_prompt=EM_PROMPT,
        subagents=subagents,
        middleware=[ActivityMiddleware(EM)],
        # Real files on disk, but agents cannot leave the workspace folder.
        backend=FilesystemBackend(root_dir=workspace, virtual_mode=True),
        checkpointer=checkpointer,  # SQLite: every step is saved, so runs can resume
        name="engineering-manager",
    )
