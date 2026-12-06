"""One folder per BRD.

    projects/
      20261207-101500-expense-tracker/
        workspace/            the code repository the team writes (docs/brd.md is the BRD)
        sprint_tracker.xlsx   tickets, comments, hours, dashboard

Each project is pushed to its own GitHub branch: project/<folder name>.
"""

import re
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

PROJECTS_DIR = Path(__file__).parent / "projects"


@dataclass
class Project:
    name: str
    folder: Path

    @property
    def workspace(self):
        return self.folder / "workspace"

    @property
    def tracker_file(self):
        return self.folder / "sprint_tracker.xlsx"

    @property
    def branch(self):
        return f"project/{self.name}"


current = None  # the project being run (only one runs at a time)


class StopRequested(BaseException):
    """Raised inside the agents when you press Stop. BaseException, so no tool swallows it."""


stop_event = threading.Event()  # set by the Stop button; checked before every agent step


def open_project(name):
    """Make an existing project the current one (used to resume it)."""
    global current
    folder = PROJECTS_DIR / name
    if not folder.is_dir():
        raise FileNotFoundError(f"No project folder {folder}")
    current = Project(name, folder)
    return current


def new_project(brd_name):
    """Create a fresh project folder for a BRD and make it the current project."""
    global current
    slug = re.sub(r"[^a-z0-9]+", "-", Path(brd_name).stem.lower()).strip("-")[:40] or "project"
    name = f"{datetime.now():%Y%m%d-%H%M%S}-{slug}"
    folder = PROJECTS_DIR / name
    folder.mkdir(parents=True)
    current = Project(name, folder)
    return current
