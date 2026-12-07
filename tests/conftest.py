"""Test setup: a throwaway data folder, no GitHub, no real model calls."""

import os
import sys
import tempfile
from pathlib import Path

# Must happen before any app module is imported.
os.environ["AI_TEAM_DATA"] = tempfile.mkdtemp(prefix="ai-team-test-")
# Set to empty, never just removed: main.py calls load_dotenv(), which fills in any variable
# that is missing from .env, and would put the real GitHub token back.
for var in ("GITHUB_TOKEN", "GITHUB_REPO_URL", "MODEL", "GOOGLE_SERVICE_ACCOUNT_FILE", "GOOGLE_SHEET_ID"):
    os.environ[var] = ""
os.environ["TRACKER_EXPORT"] = "excel"
os.environ["LANGSMITH_TRACING"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

import config  # noqa: E402
import gitops  # noqa: E402
import project  # noqa: E402
from tools import make_tools  # noqa: E402


@pytest.fixture
def proj():
    """A fresh project with its git repo and worktrees, set as the current project."""
    import memory

    p = project.new_project("test-brd.md")
    memory.add_project(p.name, "test-brd.md")
    (p.workspace / "docs").mkdir(parents=True)
    (p.workspace / "docs" / "brd.md").write_text("# Test BRD\n")
    gitops.init_project_repo([m for m in config.TEAM if m.builds_code])
    yield p
    project.current = None


@pytest.fixture
def tools_of():
    """tools_of("Tech Lead")["approve_plan"].invoke({...})"""
    def get(name):
        return {t.name: t for t in make_tools(config.BY_NAME[name])}
    return get


def pytest_collection_modifyitems(config, items):
    import sandbox

    if not sandbox.docker_available():
        skip = pytest.mark.skip(reason="Docker is not available")
        for item in items:
            if "docker" in item.keywords:
                item.add_marker(skip)
