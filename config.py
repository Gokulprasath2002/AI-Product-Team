"""Loads config.yaml once. Everything else reads settings from here."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).parent                       # the app's code
DATA = Path(os.getenv("AI_TEAM_DATA") or ROOT)     # memory.sqlite, projects/, logs/ (tests use a temp folder)
_raw = yaml.safe_load((ROOT / "config.yaml").read_text())

KINDS = ("manager", "product", "tech_lead", "engineer", "qa")


@dataclass(frozen=True)
class Member:
    name: str       # "Software Engineer 1": shown everywhere, signs tickets and commits
    kind: str       # manager, product, tech_lead, engineer, qa
    short: str      # badge, e.g. SE1
    model: str

    @property
    def slug(self):  # "software-engineer-1": the subagent name the manager delegates to
        return re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")

    @property
    def builds_code(self):  # engineers and QA work in their own git worktree, through pull requests
        return self.kind in ("engineer", "qa")


def _team():
    members = []
    for m in _raw["team"]:
        if m["kind"] not in KINDS:
            raise ValueError(f"config.yaml: unknown kind {m['kind']!r} for {m['name']}")
        members.append(Member(m["name"], m["kind"], m["short"], os.getenv("MODEL") or m["model"]))
    if [m.kind for m in members].count("manager") != 1:
        raise ValueError("config.yaml: the team needs exactly one manager")
    return members


TEAM = _team()
BY_NAME = {m.name: m for m in TEAM}
BY_SLUG = {m.slug: m for m in TEAM}
MANAGER = next(m for m in TEAM if m.kind == "manager")


def of_kind(*kinds):
    return [m for m in TEAM if m.kind in kinds]


SPRINT_CAPACITY = _raw["sprint"]["capacity_minutes"]  # agent-minutes per person per sprint
MAX_SPRINTS = _raw["sprint"]["max_sprints"]
PRICING = _raw.get("pricing", {})
BUDGET_USD = _raw.get("budget_usd")
REPEAT_LIMIT = _raw["loop_guard"]["repeat_limit"]
RECURSION_LIMIT = _raw["recursion_limit"]
SANDBOX = _raw["sandbox"]
TRACKER_EXPORT = os.getenv("TRACKER_EXPORT") or _raw["tracker_export"]
PULL_REQUESTS = _raw["github"]["pull_requests"]
HOST = os.getenv("HOST") or _raw["server"]["host"]
PORT = int(os.getenv("PORT") or _raw["server"]["port"])
