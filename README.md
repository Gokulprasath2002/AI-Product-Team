# AI Product Team

Drop in a Business Requirement Document (BRD). A team of six AI agents researches it, plans the work in sprints, gets the plan approved, builds the code through pull requests, tests it in a sandbox, reviews it, and reports back. You watch them work in a live 2D office.

```
BRD → Engineering Manager → Product Manager · Tech Lead · 2 Software Engineers · QA Engineer → code + tickets + report
```

Built with [LangChain Deep Agents](https://github.com/langchain-ai/deepagents), LangGraph, FastAPI and OpenAI models.

---

## Contents

1. [Quick start](#1-quick-start)
2. [What happens in a run](#2-what-happens-in-a-run)
3. [The team](#3-the-team)
4. [Team rules (enforced in code)](#4-team-rules-enforced-in-code)
5. [Code, pull requests and tests](#5-code-pull-requests-and-tests)
6. [The web app](#6-the-web-app)
7. [Projects, memory, stop, resume and change requests](#7-projects-memory-stop-resume-and-change-requests)
8. [Tickets, sprints and the tracker](#8-tickets-sprints-and-the-tracker)
9. [Cost and safety nets](#9-cost-and-safety-nets)
10. [Logs and tracing](#10-logs-and-tracing)
11. [Configuration](#11-configuration)
12. [Command line](#12-command-line)
13. [Docker](#13-docker)
14. [Tests and CI](#14-tests-and-ci)
15. [File structure](#15-file-structure)
16. [How the code works, step by step](#16-how-the-code-works-step-by-step)
17. [Troubleshooting](#17-troubleshooting)
18. [Known limits](#18-known-limits)

---

## 1. Quick start

You need Python 3.11+, git, Docker (for running the team's tests) and an OpenAI API key.

```bash
# 1. Get the code
git clone https://github.com/Gokulprasath2002/AI-Product-Team.git
cd AI-Product-Team

# 2. Create a virtual environment and install the packages
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt

# 3. Add your keys
cp .env.example .env
#    then open .env and set at least OPENAI_API_KEY

# 4. Start the web app
venv/bin/python server.py

# 5. Open http://localhost:8000 and drop brd/sample_brd.md into the box
```

A full run takes about 15 to 45 minutes, depending on the BRD and the models. Without Docker everything works except running tests, so tickets cannot pass review.

> Moved the folder? A venv stores its own path. If `venv/bin/pip` fails with "bad interpreter", delete `venv/` and repeat step 2.

---

## 2. What happens in a run

```mermaid
flowchart LR
    U[You drop a BRD] --> EM[Engineering Manager]
    EM -->|1 Research| PM[Product Manager]
    EM -->|2 Design| TL[Tech Lead]
    EM -->|3 Plan| EM
    TL -->|4 Approve plan| EM
    EM -->|5 Sprint: one ticket per brief| SE[Engineers + QA]
    SE -->|pull request| TL
    TL -->|merge or rework| EM
    EM -->|6 Close: tests, report, push| U
```

| Phase | Who | Output |
|---|---|---|
| 1. Research | Product Manager | `docs/requirements.md`, one **FR** ticket per requirement |
| 2. Design | Tech Lead | `docs/design.md`, a task breakdown with estimates and owners |
| 3. Plan | Engineering Manager | **Task** tickets, `docs/plan.md` (task plan + resource plan), sized to sprint capacity |
| 4. Plan approval | Tech Lead, then Engineering Manager | Both must call `approve_plan`. No code starts before that. |
| 5. Sprint (default 1) | Everyone | Sprint goal, stand-ups, tickets built on branches, tested, reviewed, merged |
| 6. Close | Tech Lead, Engineering Manager | Tests on the merged code, `docs/status_report.md`, push, final report |

Along the way every agent comments on tickets, and the time each agent spends is measured automatically (see [Time](#time-is-agent-time)). New FRs go to the PM for approval. New bugs go to triage and, if accepted, into the sprint.

---

## 3. The team

The team is defined in `config.yaml`. Add a third engineer by copying a line.

| Member | Model | Job | Own tools (besides the shared ones) |
|---|---|---|---|
| Engineering Manager | gpt-5.4-mini | Plans, delegates, runs sprints, reports. Never writes code or moves tickets. | `assign_ticket`, `plan_sprint`, `close_sprint`, `standup`, `approve_plan`, `commit_docs`, `git_push` |
| Product Manager | gpt-5.4-mini | Requirements. Approves FRs, triages bugs. | `update_status`, `approve_fr`, `triage_bug`, `commit_docs` |
| Tech Lead | gpt-5.4-mini | Design, plan approval, code review, merges. | `update_status`, `assign_ticket`, `approve_plan`, `triage_bug`, `commit_docs`, `run_tests`, `review_ticket`, `read_ticket_file`, `approve_ticket`, `request_changes` |
| Software Engineer 1, 2 | gpt-5.4-mini | Build one ticket at a time with tests. | `start_ticket`, `commit_files`, `sync_with_base`, `run_tests`, `submit_for_review`, `read_ticket_file` |
| QA Engineer | gpt-5.4-mini | Integration tests, bug reports. | Same as engineers |

**Shared tools:** `create_ticket`, `list_tickets`, `get_ticket`, `add_comment`, `sprint_dashboard`.

**File tools** (from Deep Agents): `read_file`, `write_file`, `edit_file`, `ls`, `glob`, `grep`. Engineers and QA work in their **own git worktree**. Everyone else works in the project's main checkout. Nobody can reach files outside the project.

**Own memory.** Each member keeps its own saved conversation per project (thread `<project>::<member>`). A member remembers earlier briefs, and continues exactly where it stopped after a Stop or a crash.

---

## 4. Team rules (enforced in code)

The prompts describe the rules. `tools.py` **enforces** them, so an agent cannot skip a step.

| Rule | If broken |
|---|---|
| No building before both the EM and the TL approve the plan | `Blocked: the plan is not approved yet` |
| A ticket must be in the active sprint to start | `Blocked: ... not in the active sprint` |
| A sprint cannot exceed each person's capacity (60 agent-minutes) | `plan_sprint` refuses: `over capacity` |
| Only the assignee starts a ticket | `Blocked: ... assigned to X, not you` |
| Submit for review needs commits and passing tests | `Blocked: no commits; tests have not passed` |
| Engineers cannot set **Done** | Only the Tech Lead's `approve_ticket` does, after tests pass and the merge works |
| An FR from anyone but the PM waits for approval | Status `Pending Approval` |
| A new Bug waits for triage | Status `Triage`; the TL or PM adds it to the sprint or rejects it |
| A parent FR closes when all its tasks are Done | Automatic |

Statuses: `Pending Approval` · `Triage` · `To Do` · `In Progress` · `In Review` · `Done` · `Rejected`.

---

## 5. Code, pull requests and tests

**Git layout per project**

| Branch | Holds |
|---|---|
| `project/<name>` | The merged project. This is what you get. |
| `ticket/TKT-00N` | One ticket's work, in the builder's worktree |

**The flow for one ticket**

1. `start_ticket` checks out `ticket/TKT-00N` in the builder's worktree.
2. The builder writes code in `src/` and pytest tests in `tests/`.
3. `run_tests` runs the tests in the Docker sandbox and records the result on the ticket.
4. `commit_files` commits **only the listed files**.
5. `submit_for_review` checks the rules, sets **In Review**, and with GitHub on, pushes the branch and opens a pull request.
6. The Tech Lead reads the diff (`review_ticket`), then either `request_changes` (back to In Progress) or `approve_ticket`: runs the tests again, merges (the PR on GitHub, or a local merge), sets **Done**.

**The test sandbox** (`sandbox.py`). Code goes into a fresh container as a tar stream. Nothing on your disk is mounted. The container has no network, 512 MB memory, 1 CPU, a read-only root, a 120 s limit, and is deleted afterwards. The image (`python:3.12-slim` + pytest) is built on first use.

**GitHub.** With `GITHUB_REPO_URL` and `GITHUB_TOKEN` in `.env`, each project gets its own branch `project/<name>` on the repo, each ticket a pull request into it, and the manager pushes at the end. This repo's `main` holds the app's own code. Without GitHub, the same flow runs with local merges.

The token is only used inside git and API calls. It is never written to git config and is masked in all output. Use a fine-grained token with **Contents** and **Pull requests: read and write** on that one repo.

---

## 6. The web app

Open `http://localhost:8000`. Three tabs on the left, controls on the right.

**Office tab.** A floor plan: manager's office, meeting room, lounge, and one desk per team member (laid out from `config.yaml`).

| You see | It means |
|---|---|
| Everyone walks to the meeting room | Kickoff, sprint start or close, stand-up, wrap-up, change request |
| A worker walks to another's desk and talks | Delegating a brief |
| A worker walks to the manager | Reporting back |
| Dots above a head | Thinking (waiting on the model) |
| Lit monitor, moving hands | Working: files, tickets, tests |
| Speech bubble | What the agent just said or did |
| The Tech Lead walks to an engineer | Review result: merged or rework |

Click a worker (on the floor or in the Team list) to see their model, cost, current activity, last message and recent steps.

**Code tab.** Pick a branch, browse its files, read any file. Click a commit to see its diff.

**Download code (ZIP).** One click gets the merged project: code, tests, docs and a `README.md` the Tech Lead writes at close, explaining how to install, run and test it. Mid-run, the ZIP holds what is merged so far. No git history is included.

**Burndown tab.** Remaining estimated agent-minutes and measured agent-minutes over time, with a hover readout and a table view.

**Right panel**

- **Start a project:** drop a `.md` or `.txt` BRD, or click to browse.
- **Projects:** every project with status and cost. Buttons: **Download code (ZIP)**, **Stop**, **Resume from last step**, **Manager's report**, **Request a change**, **Delete project**.
- **Team:** what each member is doing now.
- **Sprint board:** counts by status, measured vs estimated minutes, and every ticket. Click an ID for its description, comments, measured time, test runs and PR link.
- **Activity:** a live feed of every action.

**Replay.** For a finished or stopped project, pick a speed (1× to 40×) and press **Play** to watch the whole run again, animated, at the real pace scaled.

The header shows the run's live **cost** and **status**. The app accepts requests only from `localhost` (this also blocks DNS-rebinding attacks).

---

## 7. Projects, memory, stop, resume and change requests

**One folder per BRD**

```
projects/
  20261207-101500-expense-tracker/      ← <date>-<time>-<BRD file name>
    workspace/                          ← git repo, branch project/<name>
      docs/brd.md, requirements.md, design.md, plan.md, status_report.md
      src/  tests/
    worktrees/<member>/                 ← each builder's own checkout
    sprint_tracker.xlsx                 ← the tracker export
```

**Memory: `memory.sqlite`**

| Holds | Why |
|---|---|
| LangGraph checkpoints, one thread per project and per member | Resume exactly where a run stopped |
| `projects` | Status, report, cost, tokens, plan approvals, sprint |
| `tickets`, `comments`, `worklog`, `sprints`, `test_runs` | The tracker's source of truth |
| `events` | Every event the office shows, for history and replay |

**Stop and resume**

| How it stopped | Then |
|---|---|
| **Stop** button | Agents stop before their next step. Status `stopped`. |
| Ctrl+C or a crash | On the next start, a `running` project becomes `stopped`. |
| An error | Status `failed`. It can also be resumed. |

**Resume from last step** continues the saved conversations. Nothing resumes on its own. One project runs at a time.

**Change requests.** On a finished project, **Request a change** and describe it. The team plans it as new FRs and tasks, the plan needs approval again, then they build it, with full memory of the project. Requests are saved in `docs/change_requests.md`.

---

## 8. Tickets, sprints and the tracker

Tickets live in `memory.sqlite`. After each change they are exported (3 s debounce):

| `tracker_export` | Where |
|---|---|
| `excel` (default) | `projects/<name>/sprint_tracker.xlsx` |
| `sheets` | Google Sheets, one tab per project and sheet |

Sheets: **Tickets**, **Comments**, **WorkLog**, **Dashboard**.

**Google Sheets setup:** create a service account in Google Cloud, download its JSON key, share your sheet with the service account's email as Editor, then set `GOOGLE_SERVICE_ACCOUNT_FILE`, `GOOGLE_SHEET_ID` and `TRACKER_EXPORT=sheets` in `.env`.

### Time is agent time

All time is the agents' real time, not human hours.

| | How |
|---|---|
| Estimates | In agent-minutes: how long an AI agent takes. A small ticket is about 5–15 minutes. |
| Measured time | Automatic. A ticket's clock runs while its owner works on it (In Progress) and while the Tech Lead reviews it. Waiting for someone is not counted. |
| Live clock | A running ticket shows ⏱ and its time ticks on the board every few seconds. |
| Busy time per member | Every agent's own model calls and tool calls, measured. Covers all work, including research, design and planning that is not on a ticket. Waiting on a delegated member is not counted. Shown in the Team list, the worker pop-up and `sprint_dashboard`. |
| Sprint capacity | 60 agent-minutes of estimated work per person (`capacity_minutes`). |

**Sprints.** The manager starts a sprint with a goal and tickets (`plan_sprint`), runs stand-ups (`standup`), and closes it (`close_sprint`). Unfinished tickets carry over to the next sprint. At most `max_sprints` per run (default 1, so the plan is scoped to fit one sprint).

---

## 9. Cost and safety nets

| Net | What it does | Setting |
|---|---|---|
| Cost tracking | Tokens × price after every model call; shown live in the header, per worker, per project | `pricing` in `config.yaml` |
| Budget | Stops the run (resumable) when spent | `budget_usd` (default `null` = no limit) |
| Loop guard | The same tool call with the same arguments 3 times in a row is blocked; the agent is told to change approach | `loop_guard.repeat_limit` |
| Step limit | Max steps per agent call | `recursion_limit` |
| Model timeout | A model call taking over 300 s fails | `agents.py` |

The gpt-5.4 price in `config.yaml` (used only if you switch a member to gpt-5.4) comes from a third-party listing. Check OpenAI's pricing page and update it.

---

## 10. Logs and tracing

- **Local log:** `logs/ai_product.log.<YYYY-MM-DD>`. One line per event. A new file each day; files older than 14 days are deleted.
- **LangSmith:** with `LANGSMITH_TRACING=true`, every model call and tool call is traced.

---

## 11. Configuration

**`config.yaml`:** team, models (default: gpt-5.4-mini for everyone; set the Engineering Manager and Tech Lead to `openai:gpt-5.4` for stronger planning and review), sprint capacity, max sprints, pricing, budget, loop guard, sandbox limits, tracker export, pull requests on/off, host and port.

**`.env`** (start from `.env.example`):

| Variable | Required | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | Yes | Model access |
| `MODEL` | No | One model for every member (overrides `config.yaml`) |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | No | Tracing |
| `REQUESTS_CA_BUNDLE`, `SSL_CERT_FILE` | Behind a TLS-inspecting proxy | Trust the system certificates |
| `GITHUB_REPO_URL`, `GITHUB_TOKEN` | No | Pull requests and push |
| `GOOGLE_SERVICE_ACCOUNT_FILE`, `GOOGLE_SHEET_ID`, `TRACKER_EXPORT` | For Sheets | Google Sheets export |
| `AI_TEAM_DATA` | No | Folder for `memory.sqlite`, `projects/`, `logs/` (default: app folder) |
| `HOST`, `PORT` | No | Override the web address |

---

## 12. Command line

```bash
venv/bin/python main.py                          # new project from brd/sample_brd.md
venv/bin/python main.py path/to/my_brd.md        # new project from your BRD
venv/bin/python main.py --list                   # projects, status and cost
venv/bin/python main.py --resume <name>          # continue a stopped project
venv/bin/python main.py --change <name> cr.md     # change request (from a file) on a finished project
```

Ctrl+C stops the run. It can be resumed later.

---

## 13. Docker

```bash
cp .env.example .env              # add your keys
docker compose up --build         # then open http://localhost:8000
```

- The port is bound to `127.0.0.1` only.
- Data lives in the `ai-team-data` volume.
- The host's Docker socket is mounted so the app can start test sandboxes. That gives the container control of the host's Docker: run it only on your own machine.
- Behind a TLS-inspecting proxy, copy its root certificate (or `/etc/ssl/certs/ca-certificates.crt`) to `extra-ca.crt` in this folder before building.

---

## 14. Tests and CI

```bash
venv/bin/python -m pytest -q      # no model calls, no cost
venv/bin/ruff check .
```

| File | Covers |
|---|---|
| `tests/test_rules.py` | Every team rule, and the full ticket flow: start → test → commit → review → merge |
| `tests/test_memory_and_tracker.py` | SQLite memory, tickets, sprints, exports |
| `tests/test_agents.py` | Delegation, own memory, loop guard, stop and resume, cost, using a scripted fake model |
| `tests/test_server.py` | API endpoints and localhost-only access |
| `tests/test_sandbox.py` | The Docker sandbox (skipped without Docker) |

Tests use a temporary data folder and never touch GitHub. GitHub Actions (`.github/workflows/ci.yml`) runs lint and tests on every push and pull request.

---

## 15. File structure

```
ai_product_team/
├── config.yaml          Team, models, sprints, pricing, limits: all settings
├── config.py            Reads config.yaml and .env
├── server.py            Web app: pages, API, live WebSocket feed
├── main.py              Runs a project: new, resume, change request. Also the CLI.
├── agents.py            Builds the team; ActivityMiddleware (events, cost, loop guard, Stop)
├── prompts.py           One system prompt per kind of member
├── tools.py             Ticket, sprint, approval, git and test tools, with the team rules
├── tracker.py           Tickets, comments, measured time, sprints, test runs (SQLite)
├── exporters.py         Export to Excel or Google Sheets
├── gitops.py            Git repo, worktrees, branches, pull requests, merges, push
├── sandbox.py           Runs tests in a locked-down Docker container
├── memory.py            SQLite: checkpoints, projects, tickets, events, cost
├── project.py           One folder per BRD, Stop signal
├── events.py            Every action → log file + database + browser
├── static/index.html    The web app (one file: HTML, CSS, JavaScript)
├── tests/               Pytest suite
├── brd/sample_brd.md    A sample BRD
├── Dockerfile, docker-compose.yml, .dockerignore
├── .github/workflows/ci.yml
├── requirements.txt, pyproject.toml, .env.example
│
├── .env, venv/, memory.sqlite, projects/, logs/      (not in git)
```

---

## 16. How the code works, step by step

**1. You drop a file.** `index.html` posts it to `POST /api/run`. `server.py` checks it and starts `main.run_project()` in a background thread.

**2. A project is created.** `project.new_project()` makes the folder. `memory.add_project()` records it. The BRD is saved to `workspace/docs/brd.md`. `gitops.init_project_repo()` creates the repo on `project/<name>` and one worktree per builder.

**3. The team is built.** `agents.build_team()` creates each member with `create_deep_agent()`: its model, prompt (`prompts.py`), tools (`tools.make_tools`), `ActivityMiddleware`, a `FilesystemBackend` (worktree or main checkout) and the SQLite checkpointer. Each non-manager is wrapped so it runs on its own saved thread, and handed to the manager as a subagent.

**4. The run starts.** `main._run()` calls `team.invoke()` with `thread_id = <project name>`.

**5. Every step is reported and guarded.** `ActivityMiddleware`:
- `before_model`: checks Stop, emits `thinking`.
- `after_model`: adds cost, emits `cost` and `said`, checks the budget.
- `wrap_tool_call`: loop guard, then `delegate`, `file` and `report_back` events.

Tools emit `ticket`, `board`, `sprint`, `standup`, `plan` and `tests` events.

**6. Events go three places.** `events.emit()` writes the log file, saves to `memory.sqlite`, and pushes to every browser over `/ws`.

**7. The office animates.** `index.html` turns each event into movement, bubbles, the board, the feed, the cost and the burndown.

**8. Rules hold.** A tool that would break a rule returns `Blocked: ...`. The agent reads it and corrects course.

**9. The run ends.** The manager runs the final tests, writes the report, pushes. `main._run()` marks the project `finished` and emits `run_finished` with the cost.

**Stop and resume.** **Stop** sets `project.stop_event`. The next middleware check raises `StopRequested`, which ends `team.invoke()`; the last checkpoint is already saved. **Resume** calls `team.invoke()` again on the same threads.

---

## 17. Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `SSL: CERTIFICATE_VERIFY_FAILED` | A corporate proxy re-signs HTTPS | Set `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` to `/etc/ssl/certs/ca-certificates.crt` |
| `Docker is not available` in test results | Docker not installed or not running | Start Docker. Check with `docker info`. |
| The office stops moving for minutes | Slow model, or a stuck agent | Check the feed and today's log. Press Stop, then Resume. |
| `Blocked by the loop guard` in the feed | An agent repeated the same call | It is told to change approach. If it persists, Stop and Resume. |
| `A project is already running` | One run at a time | Wait, or Stop |
| `GitHub could not merge the PR` | Conflict or branch protection | The Tech Lead sends it back for rework; check the PR on GitHub |
| `Push failed` | Token expired or lacks access | Fine-grained token: Contents + Pull requests read/write |
| `venv/bin/pip: bad interpreter` | The folder was moved | Delete `venv/`, recreate it |
| Port 8000 in use | Another app | Set `PORT` in `.env` |

---

## 18. Known limits

- **One run at a time.**
- **Python projects.** The sandbox runs pytest only.
- **Resume granularity.** A brief cut off mid-way continues from the member's last saved step.
- **Cost.** A full run makes many model calls. Set a `budget_usd` in `config.yaml` to cap it.
