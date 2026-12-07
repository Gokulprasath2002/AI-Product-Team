"""The team rules in tools.py: every 'Blocked' path, without any model."""

import sandbox
import tracker

EM, PM, TL = "Engineering Manager", "Product Manager", "Tech Lead"
SE1, SE2 = "Software Engineer 1", "Software Engineer 2"


def make_task(tools_of, assignee=SE1, estimate=10):
    out = tools_of(EM)["create_ticket"].invoke({"ticket_type": "Task", "title": "Build it", "description": "d",
                                                "assignee": assignee, "estimate_min": estimate})
    return out.split()[1]


def approve_plan(tools_of):
    tools_of(TL)["approve_plan"].invoke({"approve": True, "comment": "ok"})
    tools_of(EM)["approve_plan"].invoke({"approve": True, "comment": "ok"})


def test_fr_from_non_pm_waits_for_approval(proj, tools_of):
    out = tools_of(SE1)["create_ticket"].invoke({"ticket_type": "FR", "title": "Export", "description": "d"})
    assert "Pending Approval" in out
    out = tools_of(PM)["create_ticket"].invoke({"ticket_type": "FR", "title": "Core", "description": "d"})
    assert "'To Do'" in out


def test_bug_waits_for_triage_then_joins_sprint(proj, tools_of):
    t = make_task(tools_of)
    tools_of(EM)["plan_sprint"].invoke({"goal": "g", "ticket_ids": [t]})
    out = tools_of(SE2)["create_ticket"].invoke({"ticket_type": "Bug", "title": "Crash", "description": "d"})
    bug = out.split()[1]
    assert tracker.get_ticket(bug)["status"] == "Triage"
    tools_of(TL)["triage_bug"].invoke({"ticket_id": bug, "priority": "High", "add_to_sprint": True, "reason": "real"})
    assert tracker.get_ticket(bug)["sprint"] == 1


def test_building_needs_both_plan_approvals(proj, tools_of):
    t = make_task(tools_of)
    tools_of(EM)["plan_sprint"].invoke({"goal": "g", "ticket_ids": [t]})
    assert "not approved" in tools_of(SE1)["start_ticket"].invoke({"ticket_id": t})
    tools_of(TL)["approve_plan"].invoke({"approve": True, "comment": "ok"})
    assert "not approved" in tools_of(SE1)["start_ticket"].invoke({"ticket_id": t})
    tools_of(EM)["approve_plan"].invoke({"approve": True, "comment": "ok"})
    assert "On branch" in tools_of(SE1)["start_ticket"].invoke({"ticket_id": t})


def test_rejecting_the_plan_clears_approvals(proj, tools_of):
    approve_plan(tools_of)
    out = tools_of(TL)["approve_plan"].invoke({"approve": False, "comment": "fix estimates"})
    assert "nobody" in out


def test_ticket_must_be_in_active_sprint(proj, tools_of):
    approve_plan(tools_of)
    t = make_task(tools_of)
    assert "not in the active sprint" in tools_of(SE1)["start_ticket"].invoke({"ticket_id": t})


def test_sprint_capacity_is_enforced(proj, tools_of):
    a, b = make_task(tools_of, estimate=40), make_task(tools_of, estimate=40)
    out = tools_of(EM)["plan_sprint"].invoke({"goal": "g", "ticket_ids": [a, b]})
    assert "over capacity" in out


def test_close_sprint_carries_unfinished_work(proj, tools_of):
    t = make_task(tools_of)
    tools_of(EM)["plan_sprint"].invoke({"goal": "g", "ticket_ids": [t]})
    out = tools_of(EM)["close_sprint"].invoke({})
    assert t in out and tracker.get_ticket(t)["sprint"] == 0


def test_only_assignee_starts_ticket(proj, tools_of):
    approve_plan(tools_of)
    t = make_task(tools_of, assignee=SE1)
    tools_of(EM)["plan_sprint"].invoke({"goal": "g", "ticket_ids": [t]})
    assert "not you" in tools_of(SE2)["start_ticket"].invoke({"ticket_id": t})


def test_manager_cannot_move_tickets(tools_of, proj):
    assert "update_status" not in tools_of(EM)
    assert "start_ticket" not in tools_of(EM)


def test_commit_only_named_files(proj, tools_of):
    approve_plan(tools_of)
    t = make_task(tools_of)
    tools_of(EM)["plan_sprint"].invoke({"goal": "g", "ticket_ids": [t]})
    tools_of(SE1)["start_ticket"].invoke({"ticket_id": t})
    wt = proj.worktree(__import__("config").BY_NAME[SE1])
    (wt / "src").mkdir()
    (wt / "src" / "mine.py").write_text("x = 1\n")
    (wt / "src" / "other.py").write_text("y = 2\n")
    out = tools_of(SE1)["commit_files"].invoke({"ticket_id": t, "message": "m", "files": ["/src/mine.py"]})
    assert out.startswith("Committed")
    import gitops

    assert "src/other.py" in gitops.dirty_files(wt)  # not swept into the commit


def test_submit_needs_commits_and_passing_tests(proj, tools_of):
    approve_plan(tools_of)
    t = make_task(tools_of)
    tools_of(EM)["plan_sprint"].invoke({"goal": "g", "ticket_ids": [t]})
    tools_of(SE1)["start_ticket"].invoke({"ticket_id": t})
    out = tools_of(SE1)["submit_for_review"].invoke({"ticket_id": t, "summary": "s"})
    assert "no commits" in out and "tests have not passed" in out


def test_engineer_cannot_set_done(proj, tools_of):
    """Engineers have no way to set Done: only submit_for_review, then the Tech Lead's approve_ticket."""
    assert "update_status" not in tools_of(SE1) and "approve_ticket" not in tools_of(SE1)
    t = make_task(tools_of)
    out = tools_of(TL)["update_status"].invoke({"ticket_id": t, "status": "Done"})
    assert "only the assignee" in out  # even the Tech Lead cannot close someone else's ticket directly


def test_fr_closes_when_all_tasks_done(proj, tools_of, monkeypatch):
    fr = tools_of(PM)["create_ticket"].invoke({"ticket_type": "FR", "title": "Core", "description": "d"}).split()[1]
    task = tools_of(EM)["create_ticket"].invoke({"ticket_type": "Task", "title": "T", "description": "d",
                                                 "assignee": TL, "estimate_min": 5, "parent": fr}).split()[1]
    tools_of(TL)["update_status"].invoke({"ticket_id": task, "status": "Done"})
    assert tracker.get_ticket(fr)["status"] == "Done"


def test_full_ticket_flow_with_review(proj, tools_of, monkeypatch):
    """Start -> code -> test -> commit -> submit -> approve -> merged into the project branch."""
    monkeypatch.setattr(sandbox, "run_tests", lambda data: (True, "PASSED (stubbed)"))
    approve_plan(tools_of)
    t = make_task(tools_of)
    tools_of(EM)["plan_sprint"].invoke({"goal": "g", "ticket_ids": [t]})
    se = tools_of(SE1)
    se["start_ticket"].invoke({"ticket_id": t})
    wt = proj.worktree(__import__("config").BY_NAME[SE1])
    (wt / "src").mkdir()
    (wt / "src" / "app.py").write_text("def add(a, b):\n    return a + b\n")
    assert "PASSED" in se["run_tests"].invoke({"ticket_id": t})
    se["commit_files"].invoke({"ticket_id": t, "message": "add", "files": ["/src/app.py"]})
    assert "In Review" in se["submit_for_review"].invoke({"ticket_id": t, "summary": "adds add()"})
    assert "approved, merged" in tools_of(TL)["approve_ticket"].invoke({"ticket_id": t, "comment": "good"})
    assert tracker.get_ticket(t)["status"] == "Done"
    assert len(tracker.get_ticket(t)["worklog"]) == 1   # the builder's working time was measured
    assert (proj.workspace / "src" / "app.py").exists()  # merged into the main checkout
