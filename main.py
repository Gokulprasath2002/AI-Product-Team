"""Run the AI product team: a new project, a resumed one, or a change request.

Web UI:        python server.py   then open http://localhost:8000
Command line:  python main.py [path/to/brd.md]               new project (default: brd/sample_brd.md)
               python main.py --resume <project>              continue a stopped project
               python main.py --change <project> <file.md>    add work to a finished project
               python main.py --list                          show all projects
"""

import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # finds the nearest .env; must run before importing the team

import config  # noqa: E402
import events  # noqa: E402
import exporters  # noqa: E402
import gitops  # noqa: E402
import memory  # noqa: E402
import project  # noqa: E402
from agents import build_team, default_model  # noqa: E402

RESUME_MESSAGE = """The run was interrupted (stopped or crashed) and is now resumed.
Any delegation that was in progress was cancelled before it finished.
First check the sprint dashboard, the tickets and the files in /docs/ to see what is done.
Then continue the project from where it stopped. Team members remember their own work.
Do not redo finished work and do not create tickets that already exist."""


def run_project(brd_text, brd_name="brd.md", model_for=default_model):
    """Create a new project folder for the BRD and run it."""
    proj = project.new_project(brd_name)
    memory.add_project(proj.name, brd_name)
    events.emit("run_started", brd=brd_name, folder=str(proj.folder), started=time.time(),
                team=[{"name": m.name, "short": m.short, "kind": m.kind} for m in config.TEAM],
                text=f"Received BRD {brd_name}")
    try:
        docs = proj.workspace / "docs"
        docs.mkdir(parents=True)
        (docs / "brd.md").write_text(brd_text)  # agents read it from /docs/brd.md
        gitops.init_project_repo([m for m in config.TEAM if m.builds_code])
    except Exception as e:
        memory.set_status(proj.name, "failed")
        events.emit("error", text=f"Setup failed: {e}")
        raise
    events.emit("board", tickets=[])
    request = {"messages": [{"role": "user", "content":
               "The BRD is saved at /docs/brd.md. Run the project end to end.\n\n"
               f"BRD text:\n{brd_text}"}]}
    return _run(proj, request, model_for)


def resume_project(name, model_for=default_model):
    """Continue a stopped, crashed or failed project from its last saved step."""
    info = memory.get_project(name)
    if not info:
        raise ValueError(f"Unknown project {name}")
    if info["status"] not in ("stopped", "failed") or not memory.has_checkpoint(name):
        raise ValueError(f"Project {name} is {info['status']} and cannot be resumed.")
    proj = project.open_project(name)
    memory.set_status(name, "running")
    events.emit("run_resumed", started=time.time(), text=f"Resuming project {name}")
    return _run(proj, {"messages": [{"role": "user", "content": RESUME_MESSAGE}]}, model_for)


def change_project(name, change_text, model_for=default_model):
    """Give a finished project new work. The team continues with everything it remembers."""
    info = memory.get_project(name)
    if not info or info["status"] != "finished":
        raise ValueError("Only finished projects take change requests. Resume a stopped one first.")
    proj = project.open_project(name)
    path = proj.workspace / "docs" / "change_requests.md"
    number = path.read_text().count("\n## Change request") + 1 if path.exists() else 1
    with path.open("a") as f:
        f.write(f"\n## Change request {number} ({memory.now()})\n\n{change_text}\n")
    memory.update_project(name, plan_approved_by="")  # the new plan needs approval again
    memory.set_status(name, "running")
    events.emit("change_request", started=time.time(), text=f"Change request {number}: {change_text[:300]}")
    request = {"messages": [{"role": "user", "content":
               f"Change request {number} for this finished project (saved in /docs/change_requests.md):\n\n"
               f"{change_text}\n\nPlan it as new FRs and tasks, get the plan approved again, "
               "run the sprint(s), review, then report."}]}
    return _run(proj, request, model_for)


def _run(proj, request, model_for):
    """Run the manager on the project's saved conversation (thread = project name)."""
    started = time.time()
    project.stop_event.clear()
    team = build_team(proj, model_for)
    cfg = {"configurable": {"thread_id": proj.name}, "recursion_limit": config.RECURSION_LIMIT}
    try:
        result = team.invoke(request, cfg)
    except project.StopRequested as stop:
        memory.set_status(proj.name, "stopped")
        reason = "Budget reached" if isinstance(stop, project.BudgetExceeded) else "Stopped"
        events.emit("run_stopped", text=f"{reason}. Click Resume to continue from the last saved step.")
        return None
    except Exception as e:
        events.logger.exception("Run failed")
        memory.set_status(proj.name, "failed")
        events.emit("error", text=f"{type(e).__name__}: {e}")
        raise
    finally:
        exporters.flush()
    report = result["messages"][-1].text
    memory.set_status(proj.name, "finished", report)
    events.emit("run_finished", report=report, minutes=round((time.time() - started) / 60, 1),
                cost_usd=round(memory.get_project(proj.name)["cost_usd"], 4))
    return report


def _cli():
    events.echo = True
    memory.startup()
    args = sys.argv[1:]
    if args[:1] == ["--list"]:
        for p in memory.list_projects():
            print(f"{p['name']:50} {p['status']:9} ${p['cost_usd']:.2f}  {p['created']}")
        return
    try:
        if args[:1] == ["--resume"] and len(args) == 2:
            report = resume_project(args[1])
        elif args[:1] == ["--change"] and len(args) == 3:
            report = change_project(args[1], Path(args[2]).read_text())
        else:
            path = Path(args[0] if args else config.ROOT / "brd" / "sample_brd.md")
            report = run_project(path.read_text(), path.name)
    except KeyboardInterrupt:  # Ctrl+C: the last saved step is kept in memory.sqlite
        memory.set_status(project.current.name, "stopped")
        print(f"\nStopped. Resume with: python main.py --resume {project.current.name}")
        sys.exit(1)
    if report:
        print("\n" + "=" * 70 + "\nENGINEERING MANAGER REPORT\n" + "=" * 70 + "\n" + report)
    print(f"\nProject folder: {project.current.folder}")


if __name__ == "__main__":
    _cli()
