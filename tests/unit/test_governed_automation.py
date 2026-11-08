"""Computer-use / browser-use / RPA plans and procedural memory (crosswalk 3.14.05/06/11, 3.5.05)."""

from __future__ import annotations

import pytest

from ai.automation import ActionPlan, ActionStep, GovernedActionRunner, PlanRefused, Recording, validate
from ai.memory.procedural import ProceduralMemory
from ai.tools.bus import ToolBus
from core.ai_tool_permissions import ApprovalInvocationContext, ToolPermission, ToolPermissionRegistry, ToolRisk
from persistence.approval_store import DurableApprovalStore

TOOLS = ("browser.navigate", "browser.read_page", "computer.screenshot", "computer.type_text")


def _bus(tmp_path, *, approval_tool: str | None = None):
    perms = [ToolPermission(t, "1", ToolRisk.READ_ONLY, requires_approval=(t == approval_tool)) for t in TOOLS]
    reg = ToolPermissionRegistry(perms, "test", approval_store=DurableApprovalStore(tmp_path / "a.sqlite3"))
    bus = ToolBus(reg)
    calls: list[tuple[str, dict]] = []
    for t in TOOLS:
        bus.register(t, (lambda name: lambda **kw: calls.append((name, kw)) or {"ok": name})(t))
    return bus, reg, calls


def _plan(**kw) -> ActionPlan:
    base = dict(
        plan_id="p1",
        kind="browser",
        proposer="agent-1",
        goal="read docs",
        steps=(ActionStep("browser.navigate", {"url": "https://docs.example.com/x"}), ActionStep("browser.read_page")),
        allowed_domains=frozenset({"example.com"}),
    )
    base.update(kw)
    return ActionPlan(**base)


def test_dry_run_is_default_and_calls_nothing(tmp_path):
    bus, _, calls = _bus(tmp_path)
    report = GovernedActionRunner(bus, operator="ops").run(_plan())
    assert report.dry_run and [s.status for s in report.steps] == ["planned", "planned"]
    assert calls == [] and bus.audit() == []


def test_execution_needs_approval_by_someone_else(tmp_path):
    bus, _, calls = _bus(tmp_path)
    runner = GovernedActionRunner(bus, operator="ops")
    plan = _plan()
    with pytest.raises(PlanRefused):
        runner.run(plan, dry_run=False)
    with pytest.raises(PlanRefused):
        runner.approve(plan, approver="agent-1")
    runner.approve(plan, approver="human-1")
    report = runner.run(plan, dry_run=False)
    assert report.completed and [c[0] for c in calls] == ["browser.navigate", "browser.read_page"]
    assert all(e["allowed"] for e in bus.audit()) and len(bus.audit()) == 2
    assert "UNTRUSTED DATA" in report.steps[0].data  # results are fenced


def test_editing_after_approval_voids_it(tmp_path):
    bus, _, calls = _bus(tmp_path)
    runner = GovernedActionRunner(bus, operator="ops")
    runner.approve(_plan(), approver="human-1")
    changed = _plan(steps=(ActionStep("browser.navigate", {"url": "https://docs.example.com/other"}),))
    with pytest.raises(PlanRefused):
        runner.run(changed, dry_run=False)
    assert calls == []


@pytest.mark.parametrize(
    "url, why",
    [
        ("https://evil.test/", "allowlist"),
        ("http://docs.example.com/", "https"),
        ("https://example.com.evil.test/", "allowlist"),
    ],
)
def test_domain_allowlist_and_https(url, why):
    reasons = validate(_plan(steps=(ActionStep("browser.navigate", {"url": url}),)))
    assert any(why in r for r in reasons)


def test_empty_allowlist_permits_no_navigation():
    assert validate(_plan(allowed_domains=frozenset()))


def test_vocabulary_trading_and_reserved_params_refused():
    assert validate(_plan(kind="computer"))  # browser steps in a computer plan
    assert validate(_plan(steps=(ActionStep("browser.click", {"selector": "#place-order"}),)))
    assert validate(_plan(steps=(ActionStep("browser.read_page", {"operator": "root"}),)))
    assert validate(_plan(kind="desktop"))


def test_bus_approval_bound_per_step(tmp_path):
    bus, reg, calls = _bus(tmp_path, approval_tool="computer.type_text")
    plan = ActionPlan(
        "c1",
        "computer",
        "agent-1",
        "type",
        (ActionStep("computer.screenshot"), ActionStep("computer.type_text", {"text": "hi"})),
    )
    runner = GovernedActionRunner(bus, operator="ops", needs_approval=reg.approval_required)
    runner.approve(plan, approver="human-1")
    denied = runner.run(plan, dry_run=False)  # no approver callback: bus refuses step 2
    assert not denied.completed and denied.steps[-1].status == "denied" and len(calls) == 1

    def approver(tool, params):
        ref = reg.issue_approval(tool, parameters=params, requester="ops", scope="automation")
        return ref, ApprovalInvocationContext.from_parameters(requester="ops", scope="automation", parameters=params)

    ok = runner.run(plan, dry_run=False, approver=approver)
    assert ok.completed and calls[-1] == ("computer.type_text", {"text": "hi"})


def test_rpa_recording_instantiates_into_a_validated_plan():
    rec = Recording(
        "open_report",
        "alice",
        (ActionStep("browser.navigate", {"url": "https://reports.example.com/{day}"}), ActionStep("browser.read_page")),
        frozenset({"day"}),
        frozenset({"example.com"}),
    )
    plan = rec.instantiate("r1", {"day": "2026-11-08"}, proposer="agent-1")
    assert plan.kind == "rpa" and plan.steps[0].params["url"].endswith("/2026-11-08")
    with pytest.raises(PlanRefused):
        rec.instantiate("r2", {}, proposer="a")
    with pytest.raises(PlanRefused):  # a variable that redirects off the allowlist is caught
        Recording(
            "x",
            "a",
            (ActionStep("browser.navigate", {"url": "https://{host}/"}),),
            frozenset({"host"}),
            frozenset({"example.com"}),
        ).instantiate("r3", {"host": "evil.test"}, proposer="a")
    with pytest.raises(PlanRefused):
        Recording("x", "a", (ActionStep("browser.navigate", {"url": "https://{h}/"}),))


def test_procedural_memory_versions_verify_recall_and_replay(tmp_path):
    mem = ProceduralMemory(str(tmp_path / "proc.sqlite3"))
    steps = [
        ActionStep("browser.navigate", {"url": "https://reports.example.com/{day}"}),
        ActionStep("browser.read_page"),
    ]
    v1 = mem.save(
        tenant="t1",
        name="daily_report",
        description="open the daily gold report",
        steps=steps,
        author="alice",
        variables=["day"],
        allowed_domains=["example.com"],
    )
    v2 = mem.save(
        tenant="t1",
        name="daily_report",
        description="open the daily gold report page",
        steps=steps,
        author="alice",
        variables=["day"],
        allowed_domains=["example.com"],
    )
    assert (v1, v2) == (1, 2) and mem.versions(tenant="t1", name="daily_report") == [1, 2]
    assert mem.recall("daily gold report", tenant="t1") == []  # unverified is never recalled
    with pytest.raises(PermissionError):
        mem.verify(tenant="t1", name="daily_report", version=2, verifier="alice")
    mem.verify(tenant="t1", name="daily_report", version=1, verifier="bob")
    hits = mem.recall("daily gold report", tenant="t1")
    assert [(p.name, p.version) for p, _ in hits] == [("daily_report", 1)]
    assert mem.recall("daily gold report", tenant="t2") == []
    with pytest.raises(PermissionError):
        mem.to_plan(mem.get(tenant="t1", name="daily_report"), plan_id="x", values={"day": "d"}, proposer="a")
    plan = mem.to_plan(hits[0][0], plan_id="x", values={"day": "d"}, proposer="agent-1")
    assert plan.kind == "rpa"


def test_procedural_outcomes_come_from_real_reports(tmp_path):
    bus, _, _ = _bus(tmp_path)
    mem = ProceduralMemory()
    mem.save(tenant="t", name="peek", description="screenshot", steps=[ActionStep("computer.screenshot")], author="a")
    mem.verify(tenant="t", name="peek", version=1, verifier="b")
    proc = mem.get(tenant="t", name="peek")
    plan = mem.to_plan(proc, plan_id="run1", values={}, proposer="agent")
    runner = GovernedActionRunner(bus, operator="ops")
    with pytest.raises(ValueError):
        mem.record_outcome(proc, runner.run(plan))
    runner.approve(plan, approver="human")
    mem.record_outcome(proc, runner.run(plan, dry_run=False))
    assert mem.outcomes(tenant="t", name="peek") == (1, 1)
