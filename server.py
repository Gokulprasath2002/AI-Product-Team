"""Web UI: an office view of the team, updated live, with a list of all projects.

    python server.py      then open http://localhost:8000
"""

import asyncio
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import events
import memory
import project
import tracker
from main import resume_project, run_project

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="AI Product Team")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_run = {"thread": None}


def _running():
    return _run["thread"] is not None and _run["thread"].is_alive()


def _start(target, *args):
    """Run a project in the background. Errors are already logged and sent to the browser."""
    def safe():
        try:
            target(*args)
        except Exception:
            pass
        finally:
            events.emit("projects_changed")
    if _running():
        raise HTTPException(409, "A project is already running. Stop it first.")
    _run["thread"] = threading.Thread(target=safe, daemon=True)
    _run["thread"].start()


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/projects")
def projects():
    current = project.current.name if project.current and _running() else None
    return {"projects": memory.list_projects(), "running": current}


@app.get("/api/projects/{name}")
def project_detail(name: str):
    info = memory.get_project(name)
    if not info:
        raise HTTPException(404, "Unknown project.")
    history = memory.get_events(name)
    if not history:  # legacy project: no saved events, so show its tickets from the Excel file
        file = project.PROJECTS_DIR / name / "sprint_tracker.xlsx"
        if file.exists():
            history = [{"kind": "board", "agent": "", "project": name, "time": "",
                        "tickets": tracker.read_board(file)}]
    info["can_resume"] = info["status"] in ("stopped", "failed") and memory.has_checkpoint(name)
    return {"project": info, "events": history}


@app.post("/api/run")
async def start_run(file: UploadFile):
    if not file.filename.lower().endswith((".md", ".txt")):
        raise HTTPException(400, "Upload the BRD as a .md or .txt file.")
    text = (await file.read()).decode("utf-8", errors="replace")
    if not text.strip():
        raise HTTPException(400, "The BRD file is empty.")
    _start(run_project, text, file.filename)
    return {"started": True}


@app.post("/api/projects/{name}/resume")
def resume(name: str):
    info = memory.get_project(name)
    if not info or info["status"] not in ("stopped", "failed") or not memory.has_checkpoint(name):
        raise HTTPException(400, "This project cannot be resumed.")
    _start(resume_project, name)
    return {"resumed": True}


@app.post("/api/stop")
def stop():
    if not _running():
        raise HTTPException(400, "Nothing is running.")
    project.stop_event.set()  # the agents stop before their next step
    events.emit("stopping", text="Stop requested. Finishing the current step…")
    return {"stopping": True}


@app.websocket("/ws")
async def live(ws: WebSocket):
    await ws.accept()
    queue = events.subscribe(asyncio.get_running_loop())
    try:
        while True:
            await ws.send_json(await queue.get())
    except WebSocketDisconnect:
        pass
    finally:
        events.unsubscribe(queue)


if __name__ == "__main__":
    memory.startup()  # projects cut off by Ctrl+C or a crash become 'stopped'
    print("Open http://localhost:8000")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning",
                timeout_graceful_shutdown=2)  # do not hang on open browser tabs
