"""Web app: the live office view, project list, code browser and controls.

    python server.py      then open http://localhost:8000

Localhost only: the server listens on 127.0.0.1 and refuses requests whose Host is not
localhost (this also blocks DNS-rebinding attacks from web pages you visit).
"""

import asyncio
import re
import shutil
import subprocess
import threading

import uvicorn
from fastapi import FastAPI, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
import events
import gitops
import memory
import project
from main import change_project, resume_project, run_project

STATIC = config.ROOT / "static"
app = FastAPI(title="AI Product Team")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_run = {"thread": None}
NAME = re.compile(r"^[A-Za-z0-9._-]+$")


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


def _project_or_404(name):
    info = memory.get_project(name) if NAME.match(name) else None
    if not info:
        raise HTTPException(404, "Unknown project.")
    return info


def _repo(name):
    return project.PROJECTS_DIR / name / "workspace"


# ---------------------------------------------------------------- pages and data

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/team")
def team():
    return [{"name": m.name, "short": m.short, "kind": m.kind, "model": m.model} for m in config.TEAM]


@app.get("/api/projects")
def projects():
    current = project.current.name if project.current and _running() else None
    return {"projects": memory.list_projects(), "running": current}


@app.get("/api/projects/{name}")
def project_detail(name: str):
    info = _project_or_404(name)
    info["can_resume"] = info["status"] in ("stopped", "failed") and memory.has_checkpoint(name)
    info["can_change"] = info["status"] == "finished"
    info["agent_minutes"] = memory.agent_minutes(name)
    return {"project": info, "events": memory.get_events(name)}


@app.get("/api/projects/{name}/tickets/{ticket_id}")
def ticket_detail(name: str, ticket_id: str):
    _project_or_404(name)
    t = memory.query_one("SELECT * FROM tickets WHERE project = ? AND id = ?", (name, ticket_id))
    if not t:
        raise HTTPException(404, "Unknown ticket.")
    for table, cols in (("comments", "author, time, text"), ("worklog", "author, minutes, note, time"),
                        ("test_runs", "author, passed, summary, time")):
        t[table] = memory.query(f"SELECT {cols} FROM {table} WHERE project = ? AND ticket = ?", (name, ticket_id))
    return t


# ---------------------------------------------------------------- code browser

@app.get("/api/projects/{name}/code")
def code_overview(name: str):
    _project_or_404(name)
    repo = _repo(name)
    if not (repo / ".git").exists():
        return {"branches": [], "commits": []}
    _, branches = gitops.git(repo, "branch", "--format=%(refname:short)")
    _, out = gitops.git(repo, "log", "--all", "-300", "--date=format:%m-%d %H:%M",
                        "--format=%h\x1f%an\x1f%ad\x1f%s\x1f%D")
    commits = [dict(zip(("sha", "author", "time", "subject", "refs"), line.split("\x1f"), strict=True))
               for line in out.splitlines() if line.count("\x1f") == 4]
    return {"branches": branches.split(), "commits": commits}


@app.get("/api/projects/{name}/code/files")
def code_files(name: str, ref: str):
    _project_or_404(name)
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", ref):
        raise HTTPException(400, "Bad branch name.")
    code, out = gitops.git(_repo(name), "ls-tree", "-r", "--name-only", ref)
    return {"files": out.splitlines() if code == 0 else []}


@app.get("/api/projects/{name}/code/file")
def code_file(name: str, ref: str, path: str):
    _project_or_404(name)
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", ref) or ".." in path:
        raise HTTPException(400, "Bad path.")
    code, out = gitops.git(_repo(name), "show", f"{ref}:{path}")
    if code != 0:
        raise HTTPException(404, "File not found.")
    return {"text": out[:200_000]}


@app.get("/api/projects/{name}/code/commit/{sha}")
def code_commit(name: str, sha: str):
    _project_or_404(name)
    if not re.fullmatch(r"[0-9a-f]{4,40}", sha):
        raise HTTPException(400, "Bad commit id.")
    _, out = gitops.git(_repo(name), "show", "--stat", "--patch", sha)
    return {"text": out[:200_000]}


@app.get("/api/projects/{name}/download")
def download(name: str):
    """The project's merged code, tests and docs as a ZIP (the project branch, without git history)."""
    _project_or_404(name)
    repo, branch = _repo(name), f"project/{name}"
    out = subprocess.run(["git", "archive", "--format=zip", f"--prefix={name}/", branch],
                         cwd=repo, capture_output=True) if (repo / ".git").exists() else None
    if not out or out.returncode != 0:
        raise HTTPException(404, "No code to download yet.")
    return Response(out.stdout, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})


# ---------------------------------------------------------------- actions

class ChangeRequest(BaseModel):
    text: str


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
    info = _project_or_404(name)
    if info["status"] not in ("stopped", "failed") or not memory.has_checkpoint(name):
        raise HTTPException(400, "This project cannot be resumed.")
    _start(resume_project, name)
    return {"resumed": True}


@app.post("/api/projects/{name}/change")
def change(name: str, body: ChangeRequest):
    info = _project_or_404(name)
    if info["status"] != "finished":
        raise HTTPException(400, "Only finished projects take change requests.")
    if not body.text.strip():
        raise HTTPException(400, "Describe the change.")
    _start(change_project, name, body.text.strip())
    return {"started": True}


@app.delete("/api/projects/{name}")
def delete(name: str):
    _project_or_404(name)
    if _running() and project.current and project.current.name == name:
        raise HTTPException(409, "Stop the project before deleting it.")
    memory.delete_project(name)
    shutil.rmtree(project.PROJECTS_DIR / name, ignore_errors=True)
    events.emit("projects_changed")
    return {"deleted": True}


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
    print(f"Open http://localhost:{config.PORT}")
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning",
                timeout_graceful_shutdown=2)  # do not hang on open browser tabs
