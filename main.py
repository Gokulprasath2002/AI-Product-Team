"""Run the AI product team on a BRD, or resume a stopped project.

Web UI:        python server.py   then open http://localhost:8000
Command line:  python main.py [path/to/brd.md]          new project (default: brd/sample_brd.md)
               python main.py --resume <project name>   continue a stopped project
               python main.py --list                    show all projects
"""

import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # finds the nearest .env; must run before importing the team

import events  # noqa: E402
import memory  # noqa: E402
import project  # noqa: E402
import tracker  # noqa: E402
from agents import build_team  # noqa: E402
from tools import init_workspace  # noqa: E402

RESUME_MESSAGE = """The run was interrupted (stopped or crashed) and is now resumed.
Any delegation that was in progress was cancelled before it finished.
First check the sprint dashboard, the tickets and the files in /docs/, /src/ and /tests/
to see what is already done. Then continue the project from where it stopped.
Do not redo finished work and do not create tickets that already exist."""


def run_project(brd_text, brd_name="brd.md"):
    """Create a new project folder for the BRD and run it."""
    proj = project.new_project(brd_name)
    memory.add_project(proj.name, brd_name)
    events.emit("run_started", brd=brd_name, project=proj.name, folder=str(proj.folder),
                started=time.time(), text=f"Received BRD {brd_name}")
    tracker.reset()
    init_workspace()
    docs = proj.workspace / "docs"
    docs.mkdir(exist_ok=True)
    (docs / "brd.md").write_text(brd_text)  # agents read it from /docs/brd.md
    events.emit("board", tickets=[])
    request = {"messages": [{"role": "user", "content":
               "The BRD is saved at /docs/brd.md. Run the project end to end.\n\n"
               f"BRD text:\n{brd_text}"}]}
    return _run(proj, request)


def resume_project(name):
    """Continue a stopped, crashed or failed project from its last saved step."""
    info = memory.get_project(name)
    if not info:
        raise ValueError(f"Unknown project {name}")
    if info["status"] in ("legacy", "finished") or not memory.has_checkpoint(name):
        raise ValueError(f"Project {name} is {info['status']} and cannot be resumed.")
    proj = project.open_project(name)
    memory.set_status(name, "running")
    events.emit("run_resumed", project=name, started=time.time(), text=f"Resuming project {name}")
    return _run(proj, {"messages": [{"role": "user", "content": RESUME_MESSAGE}]})


def _run(proj, request):
    """Run the team on the project's saved conversation (thread = project name)."""
    started = time.time()
    project.stop_event.clear()
    team = build_team(proj.workspace, memory.checkpointer)
    config = {"configurable": {"thread_id": proj.name}, "recursion_limit": 500}
    try:
        result = team.invoke(request, config)
    except project.StopRequested:
        memory.set_status(proj.name, "stopped")
        events.emit("run_stopped", text="Stopped. Click Resume to continue from the last saved step.")
        return None
    except Exception as e:
        events.logger.exception("Run failed")
        memory.set_status(proj.name, "failed")
        events.emit("error", text=f"{type(e).__name__}: {e}")
        raise
    report = result["messages"][-1].text
    memory.set_status(proj.name, "finished", report)
    events.emit("run_finished", report=report, minutes=round((time.time() - started) / 60, 1))
    return report


if __name__ == "__main__":
    events.echo = True
    memory.startup()
    args = sys.argv[1:]
    if args[:1] == ["--list"]:
        for p in memory.list_projects():
            print(f"{p['name']:50} {p['status']:9} {p['created']}")
        sys.exit()
    try:
        if args[:1] == ["--resume"] and len(args) == 2:
            report = resume_project(args[1])
        else:
            path = Path(args[0] if args else Path(__file__).parent / "brd" / "sample_brd.md")
            report = run_project(path.read_text(), path.name)
    except KeyboardInterrupt:  # Ctrl+C: the last saved step is kept in memory.sqlite
        memory.set_status(project.current.name, "stopped")
        print(f"\nStopped. Resume with: python main.py --resume {project.current.name}")
        sys.exit(1)
    if report:
        print("\n" + "=" * 70 + "\nENGINEERING MANAGER REPORT\n" + "=" * 70 + "\n" + report)
    print(f"\nProject folder: {project.current.folder}")
