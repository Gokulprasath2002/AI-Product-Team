"""The whole team end to end with a scripted fake model: no API calls, no cost.

Checks delegation, tools, events, cost tracking, the loop guard, stop and resume.
"""

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

import agents
import config
import main
import memory
import project
import tracker

USAGE = {"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100}


class ScriptedModel(FakeMessagesListChatModel):
    """Replies with a fixed list of messages, in order. Tools are accepted and ignored."""

    def bind_tools(self, tools, **kwargs):
        return self


def call(name, args, i=0):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{name}_{i}"}],
                     usage_metadata=USAGE)


def say(text):
    return AIMessage(content=text, usage_metadata=USAGE)


def scripted(scripts):
    """model_for(member) -> a model that plays that member's script."""
    def model_for(member):
        return ScriptedModel(responses=scripts.get(member.slug, [say("Nothing to do.")]))
    return model_for


def test_manager_delegates_and_pm_creates_fr():
    scripts = {
        config.MANAGER.slug: [
            call("task", {"subagent_type": "product-manager", "description": "Research /docs/brd.md"}),
            say("Report: requirements done."),
        ],
        "product-manager": [
            call("create_ticket", {"ticket_type": "FR", "title": "Greet by name", "description": "AC: prints Hello"}),
            say("Created the FR."),
        ],
    }
    report = main.run_project("# BRD\nGreet people.", "greet.md", model_for=scripted(scripts))
    name = project.current.name
    assert report == "Report: requirements done."
    assert memory.get_project(name)["status"] == "finished"
    assert [t["title"] for t in tracker.list_tickets()] == ["Greet by name"]
    kinds = {e["kind"] for e in memory.get_events(name)}
    assert {"run_started", "delegate", "report_back", "ticket", "cost", "run_finished"} <= kinds
    assert memory.get_project(name)["cost_usd"] > 0
    # busy time is measured for every member who worked, and shown on the dashboard
    assert {"Engineering Manager", "Product Manager"} <= set(memory.agent_minutes(name))
    assert "Busy time" in tracker.dashboard_text()
    # the PM has its own saved conversation for this project
    assert memory.checkpointer.get_tuple({"configurable": {"thread_id": f"{name}::product-manager"}})


def test_loop_guard_blocks_repeated_calls():
    same = {"status": "To Do"}
    scripts = {config.MANAGER.slug: [call("list_tickets", same, i) for i in range(config.REPEAT_LIMIT)]
               + [say("Gave up.")]}
    main.run_project("# BRD", "loop.md", model_for=scripted(scripts))
    kinds = [e["kind"] for e in memory.get_events(project.current.name)]
    assert "loop_blocked" in kinds


def test_stop_then_resume():
    class StopAfterFirstCall(ScriptedModel):
        def _generate(self, *a, **k):
            result = super()._generate(*a, **k)
            project.stop_event.set()  # like pressing Stop while the model answers
            return result

    def model_for(member):
        if member.kind == "manager":
            return StopAfterFirstCall(responses=[call("list_tickets", {}), say("Resumed and finished.")])
        return ScriptedModel(responses=[say("ok")])

    assert main.run_project("# BRD", "stop.md", model_for=model_for) is None
    name = project.current.name
    assert memory.get_project(name)["status"] == "stopped"
    assert memory.has_checkpoint(name)

    report = main.resume_project(name, model_for=scripted({config.MANAGER.slug: [say("Resumed and finished.")]}))
    assert report == "Resumed and finished."
    assert memory.get_project(name)["status"] == "finished"


def test_cost_uses_pricing_table():
    model = next(iter(config.PRICING))
    price = config.PRICING[model]
    expected = (1000 * price["input"] + 100 * price["output"]) / 1_000_000
    assert abs(agents.cost_usd(model, USAGE) - expected) < 1e-12
    assert agents.cost_usd("unknown:model", USAGE) == 0


def test_failing_tool_is_reported_not_fatal(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(tracker, "list_tickets", boom)
    scripts = {config.MANAGER.slug: [call("list_tickets", {}), say("Carried on.")]}
    assert main.run_project("# BRD", "boom.md", model_for=scripted(scripts)) == "Carried on."
    assert "tool_error" in [e["kind"] for e in memory.get_events(project.current.name)]
