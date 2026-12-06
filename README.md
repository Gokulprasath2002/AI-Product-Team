# AI Product Team

Drop in a Business Requirement Document (BRD). A team of five AI agents plans the work, writes tickets, builds the code, reviews it, and reports back to you. You watch them work in a live 2D office.

```
BRD  →  Engineering Manager  →  Product Manager · Tech Lead · 2 Software Engineers  →  code + tickets + report
```

Built with [LangChain Deep Agents](https://github.com/langchain-ai/deepagents), LangGraph, FastAPI and OpenAI models.

---

## Contents

1. [Quick start](#1-quick-start)
2. [What happens in a run](#2-what-happens-in-a-run)
3. [The team](#3-the-team)
4. [Team rules (enforced in code)](#4-team-rules-enforced-in-code)
5. [The office view](#5-the-office-view)
6. [Projects, memory, stop and resume](#6-projects-memory-stop-and-resume)
7. [Tickets and the sprint dashboard](#7-tickets-and-the-sprint-dashboard)
8. [Logs and tracing](#8-logs-and-tracing)
9. [GitHub](#9-github)
10. [Configuration](#10-configuration)
11. [Command line](#11-command-line)
12. [File structure](#12-file-structure)
13. [How the code works, step by step](#13-how-the-code-works-step-by-step)
14. [Troubleshooting](#14-troubleshooting)
15. [Known limits](#15-known-limits)

---

## 1. Quick start

You need Python 3.11+, git, and an OpenAI API key.

```bash
# 1. Get the code
git clone https://github.com/Gokulprasath2002/AI-Product-Team.git
cd AI-Product-Team

# 2. Create a virtual environment and install the packages
python3 -m venv venv
venv/bin/pip install -r requirements.txt

# 3. Add your keys
cp .env.example .env
#    then open .env and set at least OPENAI_API_KEY

# 4. Start the web app
venv/bin/python server.py

# 5. Open http://localhost:8000 and drop brd/sample_brd.md into the box
```

A full run takes about 10 to 30 minutes, depending on the BRD and the model.

---

## 2. What happens in a run

```mermaid
flowchart LR
    U[You drop a BRD] --> EM[Engineering Manager]
    EM -->|1 Research| PM[Product Manager]
    PM -->|requirements.md + FR tickets| EM
    EM -->|2 Design| TL[Tech Lead]
    TL -->|design.md + task breakdown| EM
    EM -->|3 Plan: Task tickets + plan.md| EM
    EM -->|4 Build| SE1[Software Engineer 1]
    EM -->|4 Build| SE2[Software Engineer 2]
    SE1 -->|code + tests, In Review| TL
    SE2 -->|code + tests, In Review| TL
    TL -->|Done or rework| EM
    EM -->|5 Close: push + status report| U
```

| Phase | Who | Output |
|---|---|---|
| 1. Research | Product Manager | `docs/requirements.md`, one **FR** ticket per requirement |
| 2. Design | Tech Lead | `docs/design.md`, a task breakdown with estimates |
| 3. Plan | Engineering Manager | **Task** tickets with owners, `docs/plan.md` (task plan + resource plan) |
| 4. Build | Software Engineers | Code in `src/`, tests in `tests/`, one git commit per ticket |
| 4. Review | Tech Lead | Each ticket set to **Done** or sent back for rework |
| 4. Approvals | Product Manager | New FRs approved or rejected, new bugs triaged into the sprint |
| 5. Close | Engineering Manager | Push to GitHub, `docs/status_report.md`, final report to you |

Along the way, every agent comments on tickets and logs hours, like a real team.

---

## 3. The team

The **Engineering Manager** is the main agent. The other four are **subagents**: the manager hands them work with Deep Agents' built-in `task` tool. A subagent only sees the brief the manager gives it, not the manager's conversation.

| Role | Job | Its own tools (besides the shared ones) |
|---|---|---|
| Engineering Manager | Plans, delegates, tracks, reports. Never writes code or moves tickets. | `assign_ticket`, `git_push` |
| Product Manager | Owns requirements. Approves new FRs, triages bugs. | `update_status`, `approve_fr`, `triage_bug` |
| Tech Lead | Owns design and code quality. Reviews work, sets Done. | `update_status`, `assign_ticket`, `triage_bug`, `git_commit` |
| Software Engineer 1 and 2 | Build tickets with tests, then send them for review. | `update_status`, `git_commit` |

**Shared tools** (everyone): `create_ticket`, `list_tickets`, `get_ticket`, `add_comment`, `log_hours`, `sprint_dashboard`.

**File tools** (everyone, from Deep Agents): `read_file`, `write_file`, `edit_file`, `ls`, `glob`, `grep`. They work only inside the project's `workspace/` folder. An agent cannot read or write anything outside it.

---

## 4. Team rules (enforced in code)

The prompts describe the rules, and `tools.py` **enforces** them, so an agent cannot skip a step even if it tries.

| Rule | What happens if broken |
|---|---|
| Only a ticket's assignee can move it | `Blocked: only the assignee ... can move TKT-005` |
| The Tech Lead may move a ticket out of review | (the reviewer exception) |
| Engineers cannot set **Done** | They must set **In Review**. The Tech Lead sets Done. |
| No **In Review** / **Done** without logged hours | `Blocked: log your hours first` |
| No **In Review** without a commit for that ticket | `Blocked: no commit for TKT-005 yet` |
| An FR raised by anyone but the PM waits for approval | Status `Pending Approval`. Nobody can start it until the PM approves. |
| A new Bug waits for triage | Status `Triage`. The Tech Lead or PM adds it to the sprint or rejects it. |

Ticket statuses: `Pending Approval` → `Triage` → `To Do` → `In Progress` → `In Review` → `Done` (or `Rejected`).

---

## 5. The office view

Open `http://localhost:8000`.

**Left: the office floor**

| Place | Who |
|---|---|
| Manager's office | Engineering Manager's desk |
| Team floor | Four desks: PM, Tech Lead, SE1, SE2 |
| Meeting room | Kickoff at the start, wrap-up at the end |
| Lounge | Coffee bar and sofa (for looks) |

What the workers do:

| You see | It means |
|---|---|
| Everyone walks to the meeting room | A run started (kickoff) or finished (wrap-up) |
| The manager walks to a desk and talks | The manager is delegating work (`task` tool) |
| A worker walks to the manager's office | The worker finished and is reporting back |
| Animated dots above a head | The agent is thinking (waiting on the model) |
| Lit monitor, moving hands | The agent is working: writing files, updating tickets |
| Speech bubble | The latest action, e.g. `writing /src/cli.py`, `TKT-004: In Progress -> In Review` |
| The Tech Lead walks to an engineer | A code review: approved or sent back for rework |

**Right: the side panel**

- **Start a project:** drop a `.md` or `.txt` BRD, or click to browse.
- **Projects:** every project with its status. Click one to see it. **Stop** and **Resume from last step** appear here.
- **Team:** what each person is doing right now.
- **Sprint board:** ticket counts by status and the ticket list.
- **Activity:** a live feed of every action, newest first.
- **Read the manager's report:** appears when a run finishes.

---

## 6. Projects, memory, stop and resume

### One folder per BRD

Every upload creates a new project:

```
projects/
  20261207-101500-expense-tracker/      ← <date>-<time>-<BRD file name>
    workspace/                          ← the code repository the team writes
      docs/brd.md                       ← your BRD
      docs/requirements.md, design.md, plan.md, status_report.md
      src/  tests/
    sprint_tracker.xlsx                 ← this project's tickets
```

### Agent memory: `memory.sqlite`

One shared SQLite file holds three things:

| Table | What it stores | Why |
|---|---|---|
| LangGraph checkpoints | Every step of every run (messages, tool calls, results), keyed by project name | Resume exactly where a run stopped |
| `projects` | Name, BRD, status, final report, dates | The project list in the sidebar |
| `events` | Every event the office shows | Replay any project's history |

Project status: `running` · `stopped` · `failed` · `finished`.

### Stop and resume

| How it stopped | What happens |
|---|---|
| **Stop** button | The agents stop before their next step. Status becomes `stopped`. |
| **Ctrl+C** or a crash | On the next start, a project still marked `running` becomes `stopped`. |
| An error | Status becomes `failed`. It can also be resumed. |

Click **Resume from last step** (or run `python main.py --resume <name>`). The manager continues from the last saved step. Any delegation that was cut off mid-way runs again, but the agents are told to check the existing tickets and files first and never recreate what exists.

Nothing resumes on its own. Only one project runs at a time.

---

## 7. Tickets and the sprint dashboard

Each project has its own `sprint_tracker.xlsx` with four sheets:

| Sheet | Contents |
|---|---|
| Tickets | ID, Type (Story/Task/FR/Bug), Title, Description, Parent, Assignee, Reporter, Status, Priority, Estimate, Logged hours, Sprint, dates |
| Comments | Every comment: ticket, author, time, text |
| WorkLog | Every hours entry: ticket, author, hours, note |
| Dashboard | Rebuilt after each change: tickets by status, work by person (done, estimated, logged), tickets by type |

`tracker.py` is the only file that touches Excel. To move to Google Sheets later, replace that one file and keep its function names.

---

## 8. Logs and tracing

- **Local log:** `logs/ai_product.log.<YYYY-MM-DD>`. One line per event: time, project, event, agent, details. A new file starts each day. Files older than 14 days are deleted.
- **LangSmith:** with `LANGSMITH_TRACING=true`, every model call and tool call is traced. Use it to see exactly what an agent was told and what it replied.

---

## 9. GitHub

- This repository's `main` branch holds the **app's code**.
- Each **project the team builds** is pushed to its own branch: `project/<project folder name>`. Projects never overwrite each other or `main`.
- The manager pushes at the end of a run (`git_push`). Without `GITHUB_REPO_URL` and `GITHUB_TOKEN` in `.env`, the push is skipped and the code stays local.
- The token is used only inside the push command. It is never written into git's config and is masked in any output.

---

## 10. Configuration

All settings live in `.env`. Start from `.env.example`.

| Variable | Required | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | Yes | Model access |
| `MODEL` | No | Model for all agents. Default `openai:gpt-5.4`. Any LangChain `provider:model` string works. |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | No | LangSmith tracing |
| `REQUESTS_CA_BUNDLE`, `SSL_CERT_FILE` | Only behind a TLS-inspecting proxy | Trust the system certificates (see Troubleshooting) |
| `GITHUB_REPO_URL`, `GITHUB_TOKEN` | No | Push each project to GitHub |

Choosing a model: stronger models follow the team process far better. `gpt-4o` skipped steps in testing. `gpt-4.1-mini` is fine for quick, cheap tests.

---

## 11. Command line

The web app is the main way in. The command line does the same work:

```bash
venv/bin/python main.py                      # new project from brd/sample_brd.md
venv/bin/python main.py path/to/my_brd.md    # new project from your BRD
venv/bin/python main.py --list               # all projects and their status
venv/bin/python main.py --resume <name>      # continue a stopped project
```

Press Ctrl+C to stop. The command prints how to resume.

---

## 12. File structure

```
ai_product_team/
├── server.py            Web app: pages, upload, stop/resume, live WebSocket feed
├── main.py              Runs a project: new (run_project) or resumed (resume_project). Also the CLI.
├── agents.py            The five agents: prompts, tools, activity reporting
├── tools.py             Ticket, approval and git tools, with the team rules
├── tracker.py           Tickets in Excel (sprint_tracker.xlsx)
├── memory.py            SQLite memory: checkpoints, projects, events
├── project.py           One folder per BRD, and the Stop signal
├── events.py            Every action → log file + database + browser
├── static/index.html    The office view (one file: HTML, CSS, JavaScript)
├── brd/sample_brd.md    A sample BRD to try
├── requirements.txt     Python packages
├── .env.example         Settings template
│
├── .env                 Your secrets            (not in git)
├── venv/                Python environment      (not in git)
├── memory.sqlite        Agent memory            (not in git)
├── projects/            Built projects          (not in git)
└── logs/                Daily log files         (not in git)
```

---

## 13. How the code works, step by step

Follow one BRD from upload to report.

**1. You drop a file.** `index.html` sends it to `POST /api/run` in `server.py`. The server checks it is a non-empty `.md` or `.txt`, refuses if another project runs, and starts `main.run_project()` in a background thread.

**2. A project is created.** `project.new_project()` makes `projects/<date>-<name>/`. `memory.add_project()` records it as `running`. `tracker.reset()` creates its Excel file. `tools.init_workspace()` creates its git repository on branch `project/<name>` and, if GitHub is set up, pulls `main` so the branch shares history with the repo. The BRD is saved to `workspace/docs/brd.md`.

**3. The team is built.** `agents.build_team()` creates the Engineering Manager with `create_deep_agent()`, passing:
- the manager's prompt and tools (`tools.make_tools("Engineering Manager")`),
- the four subagents, each with its own prompt, tools and middleware,
- a `FilesystemBackend` rooted at the project's `workspace/`,
- the SQLite checkpointer from `memory.py`.

**4. The run starts.** `main._run()` calls `team.invoke()` with `thread_id = <project name>`. That id is how LangGraph finds the project's saved steps later.

**5. Every step is reported.** Each agent carries an `ActivityMiddleware` (in `agents.py`):
- `before_model` → a `thinking` event, and checks the Stop signal,
- `wrap_tool_call` → a `delegate` event for `task`, a `file` event for file tools, and a `report_back` event when a subagent returns.

Ticket tools call `tools.log()`, which emits `ticket` and `board` events.

**6. Events go three places.** `events.emit()` writes a line to the daily log file, saves the event in `memory.sqlite`, and pushes it to every open browser through the WebSocket at `/ws`.

**7. The office animates.** `index.html` receives each event and turns it into movement, bubbles, the board and the feed (`handle()`). Each worker has a queue of walks, waits and actions, played in order. If a worker falls far behind, it skips ahead.

**8. Rules hold.** When an agent calls a tool such as `update_status`, the tool checks the rules from section 4 and returns `Blocked: ...` if one is broken. The agent reads that and corrects course.

**9. The run ends.** The manager pushes the branch, writes `status_report.md`, and returns its report. `main._run()` marks the project `finished`, saves the report, and emits `run_finished`. The browser shows **Read the manager's report**.

**Stop and resume.** **Stop** calls `POST /api/stop`, which sets `project.stop_event`. The next `ActivityMiddleware` check raises `StopRequested`, which ends `team.invoke()`. The last checkpoint is already saved. **Resume** calls `main.resume_project()`, which reopens the folder and calls `team.invoke()` again with the same `thread_id` and a message telling the manager to check what is done and continue.

---

## 14. Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `SSL: CERTIFICATE_VERIFY_FAILED` for LangSmith or OpenAI | A corporate proxy (e.g. Zscaler) re-signs HTTPS traffic, and Python does not trust its certificate | Set `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` to `/etc/ssl/certs/ca-certificates.crt` in `.env` |
| The office stops moving for minutes | The model is slow, or an agent is stuck | Check the activity feed and today's log file. In LangSmith, look for the same tool call repeating. Press Stop, then Resume. |
| `A project is already running` | Only one run at a time | Wait, or press Stop |
| Resume button missing | The project finished, or never saved a step | Start a new project with the same BRD |
| `Push skipped` in the report | GitHub not set up | Add `GITHUB_REPO_URL` and `GITHUB_TOKEN` to `.env` |
| `Push failed` | Token expired, or it lacks write access | Create a fine-grained token with "Contents: read and write" on the repo |
| Port 8000 in use | Another app uses it | Change the port at the bottom of `server.py` |

---

## 15. Known limits

- **One run at a time.** Parallel runs are not supported.
- **Shared commits.** `git_commit` commits every changed file in the workspace, so one engineer's commit can include files the other engineer is still writing.
- **FR tickets stay open.** FR tickets are not closed automatically when all their tasks are Done.
- **Resume granularity.** Resume restarts from the manager's last saved step, so a subagent's half-finished delegation runs again (it checks existing tickets and files first).
- **Code is not executed.** Agents write tests but cannot run them.
- **Hours are estimates.** Agents log realistic hours for the work, not real time.
- **Cost.** A full run makes many model calls. Use a cheaper model while experimenting.
