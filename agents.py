"""Builds the team from config.yaml.

The Engineering Manager is the main agent. Every other member is its own Deep Agent with:
  - its own model (config.yaml), prompt (prompts.py) and tools (tools.py),
  - its own files: builders (engineers, QA) work in their own git worktree; others in the main checkout,
  - its own memory: a saved conversation per project (thread "<project>::<member>"), so it remembers
    earlier briefs, and continues exactly where it stopped after a Stop or a crash.

The ActivityMiddleware on every agent reports each step to the office view, tracks cost and
busy time (model calls + tool calls, not time spent waiting on a delegated member),
blocks repeated tool calls (loop guard) and checks the Stop button.
"""

import collections
import json
import threading
import time

from deepagents import GeneralPurposeSubagentProfile, HarnessProfile, create_deep_agent, register_harness_profile
from deepagents.backends import FilesystemBackend
from langchain.agents.middleware import AgentMiddleware
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableLambda

import config
import events
import memory
import project
import prompts
from tools import make_tools

# Team members delegate only to each other, never to Deep Agents' built-in general-purpose helper.
for _provider in {m.model.split(":", 1)[0] for m in config.TEAM}:
    register_harness_profile(_provider, HarnessProfile(
        general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)))

FILE_TOOLS = {"read_file", "write_file", "edit_file", "ls", "glob", "grep"}
DESCRIPTIONS = {
    "product": "Researches the BRD, writes requirements and FR tickets, approves new FRs, triages bugs.",
    "tech_lead": "Writes the design and task breakdown, approves the plan, reviews and merges code, triages bugs.",
    "engineer": "Builds one assigned ticket at a time: code, tests, pull request.",
    "qa": "Writes integration tests for merged features and reports bugs, through pull requests.",
}


def cost_usd(model, usage):
    price = config.PRICING.get(model)
    if not price or not usage:
        return 0.0
    tokens_in, tokens_out = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
    cached = (usage.get("input_token_details") or {}).get("cache_read", 0) or 0
    return ((tokens_in - cached) * price["input"] + cached * price.get("cached_input", price["input"])
            + tokens_out * price["output"]) / 1_000_000


class ActivityMiddleware(AgentMiddleware):
    """Reports, prices and guards every step of one team member."""

    def __init__(self, member):
        super().__init__()
        self.member = member
        self.recent_calls = collections.deque(maxlen=config.REPEAT_LIMIT)
        self.model_started = None

    @property
    def name(self):
        return "Activity" + self.member.slug.replace("-", "")

    def _check_stop(self):
        if project.stop_event.is_set():
            raise project.StopRequested()

    def before_model(self, state, runtime):
        self._check_stop()
        self.model_started = time.time()
        events.emit("thinking", agent=self.member.name)

    def after_model(self, state, runtime):
        msg = state["messages"][-1]
        if not isinstance(msg, AIMessage):
            return None
        usage = msg.usage_metadata or {}
        usd = cost_usd(self.member.model, usage)
        totals = memory.add_cost(project.current.name, usd, usage.get("input_tokens", 0), usage.get("output_tokens", 0))
        busy = self._add_busy(time.time() - (self.model_started or time.time()))
        events.emit("cost", agent=self.member.name, usd=round(usd, 5), total_usd=round(totals["cost_usd"], 4),
                    tokens_in=totals["tokens_in"], tokens_out=totals["tokens_out"], busy_min=busy)
        if msg.text and msg.text.strip():
            events.emit("said", agent=self.member.name, text=msg.text.strip()[:1500])
        if config.BUDGET_USD is not None and totals["cost_usd"] > config.BUDGET_USD:
            events.emit("budget", text=f"Budget of ${config.BUDGET_USD} reached (${totals['cost_usd']:.2f}).")
            raise project.BudgetExceeded()
        return None

    def _add_busy(self, seconds):
        return memory.add_agent_time(project.current.name, self.member.name, max(0.0, seconds))

    def wrap_tool_call(self, request, handler):
        self._check_stop()
        call = request.tool_call
        args = call.get("args") or {}

        # Loop guard: the same call with the same arguments too many times in a row is blocked.
        key = (call["name"], json.dumps(args, sort_keys=True, default=str))
        self.recent_calls.append(key)
        if len(self.recent_calls) == config.REPEAT_LIMIT and len(set(self.recent_calls)) == 1:
            events.emit("loop_blocked", agent=self.member.name, text=f"blocked repeated call: {call['name']}")
            self.recent_calls.clear()
            return ToolMessage(tool_call_id=call["id"], content=(
                f"Blocked by the loop guard: you called {call['name']} with the same arguments "
                f"{config.REPEAT_LIMIT} times in a row. Change your approach, or report what blocks you and stop."))

        target = config.BY_SLUG.get(args.get("subagent_type", ""))
        if call["name"] == "task":
            events.emit("delegate", agent=self.member.name, to=target.name if target else "",
                        text=args.get("description", ""))
        elif call["name"] in FILE_TOOLS:
            events.emit("file", agent=self.member.name, op=call["name"],
                        path=args.get("file_path") or args.get("path") or args.get("pattern") or "/")
        started = time.time()
        try:
            result = handler(request)
        except Exception as e:  # a failing tool must not end the whole run: tell the agent instead
            events.logger.exception("Tool %s failed", call["name"])
            problem = f"{call['name']} failed: {type(e).__name__}: {e}"
            events.emit("tool_error", agent=self.member.name, text=problem[:500])
            return ToolMessage(tool_call_id=call["id"], status="error",
                               content=f"Error: {problem}. Fix the input or report it.")
        finally:
            if call["name"] != "task":  # delegating is waiting, not working: the member's own time counts
                self._add_busy(time.time() - started)
        if call["name"] == "task" and target:
            events.emit("report_back", agent=target.name, to=self.member.name)
        return result


_member_locks = collections.defaultdict(threading.Lock)


def _with_own_memory(member, graph):
    """Run a member on its own saved conversation for this project, one brief at a time."""
    limit = config.RECURSION_LIMIT

    def run(state, config):  # LangChain passes the run config only to a parameter named "config"
        thread = f"{project.current.name}::{member.slug}"
        with _member_locks[thread]:
            result = graph.invoke({"messages": [state["messages"][-1]]}, {
                "configurable": {"thread_id": thread},
                "recursion_limit": limit,
                "callbacks": config.get("callbacks"),
            })
        return {"messages": [result["messages"][-1]]}
    return RunnableLambda(run, name=member.slug)


def default_model(member):
    return init_chat_model(member.model, timeout=300)


def build_team(proj, model_for=default_model):
    """Build the whole team for one project. model_for(member) lets tests use a fake model."""
    subagents = []
    for member in config.TEAM:
        if member.kind == "manager":
            continue
        root = proj.worktree(member) if member.builds_code else proj.workspace
        graph = create_deep_agent(
            model=model_for(member),
            tools=make_tools(member),
            system_prompt=prompts.for_member(member),
            middleware=[ActivityMiddleware(member)],
            backend=FilesystemBackend(root_dir=root, virtual_mode=True),
            checkpointer=memory.checkpointer,
            name=member.slug,
        )
        subagents.append({"name": member.slug, "description": DESCRIPTIONS[member.kind],
                          "runnable": _with_own_memory(member, graph)})

    manager = config.MANAGER
    return create_deep_agent(
        model=model_for(manager),
        tools=make_tools(manager),
        system_prompt=prompts.for_member(manager),
        subagents=subagents,
        middleware=[ActivityMiddleware(manager)],
        backend=FilesystemBackend(root_dir=proj.workspace, virtual_mode=True),
        checkpointer=memory.checkpointer,  # every step saved: runs resume where they stopped
        name=manager.slug,
    )
