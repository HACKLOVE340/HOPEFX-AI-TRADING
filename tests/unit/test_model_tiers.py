"""Hardware-gated model tiers: registry, hardware probe, router, launcher.

All hardware is fake and every model is a toy stand-in. Nothing here loads,
downloads or runs a model.
"""

from __future__ import annotations

import dataclasses
import math

import pytest

from ai.gateway.gpu_launcher import ApprovedJob, GpuLauncher
from ai.gateway.hardware import GpuInfo, HostReport, detect_host, host_satisfies
from ai.gateway.tier_router import TaskBar, choose_tier, escalate
from ai.gateway.tiers import (
    CPU,
    ModelTier,
    ModelState,
    TierModel,
    TierRegistry,
    TierTransitionRefused,
    gpu,
)

CPU_HOST = HostReport(cpu_cores=8, ram_gb=32.0, gpus=())
GPU_24 = HostReport(cpu_cores=16, ram_gb=64.0, gpus=(GpuInfo("fake-a", 24.0),))
GPU_80 = HostReport(cpu_cores=32, ram_gb=256.0, gpus=(GpuInfo("fake-b", 80.0),))


def _m(mid, tier, version=(1,), need=CPU, **kw):
    return TierModel(
        id=mid,
        tier=tier,
        version=version,
        base_model="toy",
        licence="MIT",
        sha256=None,
        hardware_need=need,
        **kw,
    )


def _reg():
    r = TierRegistry()
    r.register(_m("s1", ModelTier.S))
    r.register(_m("m1", ModelTier.M))
    r.register(_m("l1", ModelTier.L, need=gpu(40)))
    r.register(_m("xl1", ModelTier.XL, need=gpu(80)))
    return r


def _serve(r, mid):
    r.transition(mid, ModelState.SERVABLE, proposer="a", approver="b", reason="ok")


# ---- tiers ---------------------------------------------------------------
def test_tier_ordering():
    assert ModelTier.S < ModelTier.M < ModelTier.L < ModelTier.XL


def test_measured_is_empty_and_cannot_be_typed_in():
    assert _m("x", ModelTier.S).measured == {}
    r = TierRegistry()
    with pytest.raises(ValueError):
        r.register(_m("x", ModelTier.S, measured={"qa": 0.9}))


def test_duplicate_register_refused_and_new_model_is_registered():
    r = _reg()
    assert r.get("l1").state is ModelState.REGISTERED
    with pytest.raises(ValueError):
        r.register(_m("l1", ModelTier.L))


def test_ranking_tier_then_version():
    r = TierRegistry()
    r.register(_m("a", ModelTier.M, (1, 0)))
    r.register(_m("b", ModelTier.M, (1, 2)))
    r.register(_m("c", ModelTier.S, (9,)))
    assert [m.id for m in r.ranked()] == ["b", "a", "c"]
    assert r.outranks("b", "a") and r.outranks("a", "c") and not r.outranks("c", "a")


def test_transition_needs_reason_and_distinct_approver():
    r = _reg()
    for kw in (
        dict(proposer="a", approver="a", reason="x"),
        dict(proposer="a", approver="", reason="x"),
        dict(proposer="a", approver="b", reason="  "),
    ):
        with pytest.raises(TierTransitionRefused):
            r.transition("l1", ModelState.SERVABLE, **kw)
    assert r.get("l1").state is ModelState.REGISTERED
    assert r.audit == []


def test_transitions_are_audited_and_active_needs_servable_first():
    r = _reg()
    with pytest.raises(TierTransitionRefused):
        r.transition("m1", ModelState.ACTIVE, proposer="a", approver="b", reason="x")
    _serve(r, "m1")
    r.transition("m1", ModelState.ACTIVE, proposer="a", approver="b", reason="go")
    assert [(e.model_id, e.old, e.new) for e in r.audit] == [
        ("m1", ModelState.REGISTERED, ModelState.SERVABLE),
        ("m1", ModelState.SERVABLE, ModelState.ACTIVE),
    ]
    assert r.audit[0].reason == "ok" and r.audit[0].approver == "b"


def test_retired_is_terminal_and_nothing_is_deleted():
    r = _reg()
    r.transition("s1", ModelState.RETIRED, proposer="a", approver="b", reason="old")
    with pytest.raises(TierTransitionRefused):
        r.transition("s1", ModelState.SERVABLE, proposer="a", approver="b", reason="x")
    assert r.get("s1").state is ModelState.RETIRED
    assert "s1" in [m.id for m in r.list(include_retired=True)]
    assert not hasattr(r, "delete") and not hasattr(r, "remove")


def test_record_eval_needs_source_and_fills_measured():
    r = _reg()
    with pytest.raises(ValueError):
        r.record_eval("m1", {"qa": 0.8}, source="")
    with pytest.raises(ValueError):
        r.record_eval("m1", {"qa": 1.5}, source="eval-1")
    r.record_eval("m1", {"qa": 0.8}, source="eval-1")
    assert r.get("m1").measured == {"qa": 0.8}


def test_tiermodel_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        _m("x", ModelTier.S).state = ModelState.ACTIVE  # type: ignore[misc]


# ---- hardware ------------------------------------------------------------
def test_host_satisfies():
    assert host_satisfies(CPU, CPU_HOST)
    assert not host_satisfies(gpu(24), CPU_HOST)
    assert host_satisfies(gpu(24), GPU_24)
    assert not host_satisfies(gpu(40), GPU_24)
    assert host_satisfies(gpu(40), GPU_80)


def test_detect_uses_injected_probe_and_never_raises():
    assert detect_host(probe=lambda: GPU_24) == GPU_24

    def boom():
        raise RuntimeError("nope")

    assert detect_host(probe=boom).gpus == ()


def test_real_probe_absent_nvidia_smi_means_no_gpu(monkeypatch):
    monkeypatch.setattr("ai.gateway.hardware.shutil.which", lambda _n: None)
    assert detect_host().gpus == ()


# ---- router --------------------------------------------------------------
def test_unmeasured_models_are_never_chosen_and_reason_says_so():
    res = choose_tier(TaskBar("qa", 0.5), _reg(), CPU_HOST)
    assert res.chosen is None and res.refused
    assert any("unmeasured" in r for r in res.reasons)


def test_cheapest_clearing_tier_is_chosen():
    r = _reg()
    _serve(r, "s1")
    _serve(r, "m1")
    r.record_eval("s1", {"qa": 0.6}, source="e")
    r.record_eval("m1", {"qa": 0.9}, source="e")
    assert choose_tier(TaskBar("qa", 0.5), r, CPU_HOST).chosen.id == "s1"
    assert choose_tier(TaskBar("qa", 0.8), r, CPU_HOST).chosen.id == "m1"


def test_no_silent_fallback_to_lesser_model_and_cpu_skip_of_l_recorded():
    r = _reg()
    for mid in ("s1", "l1"):
        _serve(r, mid)
    r.record_eval("s1", {"qa": 0.6}, source="e")
    r.record_eval("l1", {"qa": 0.95}, source="e")
    res = choose_tier(TaskBar("qa", 0.9), r, CPU_HOST)
    assert res.chosen is None and res.refused
    skipped = dict(res.skipped)
    assert "hardware" in skipped["l1"] and "gpu" in skipped["l1"].lower()
    assert "below bar" in skipped["s1"]
    assert choose_tier(TaskBar("qa", 0.9), r, GPU_80).chosen.id == "l1"


def test_registered_model_is_not_servable_even_if_measured_and_hardware_ok():
    r = _reg()
    r.record_eval("l1", {"qa": 0.99}, source="e")
    res = choose_tier(TaskBar("qa", 0.5), r, GPU_80)
    assert res.chosen is None
    assert "not servable" in dict(res.skipped)["l1"]


def test_retired_never_chosen():
    r = _reg()
    _serve(r, "s1")
    r.record_eval("s1", {"qa": 0.9}, source="e")
    r.transition("s1", ModelState.RETIRED, proposer="a", approver="b", reason="x")
    assert choose_tier(TaskBar("qa", 0.5), r, CPU_HOST).chosen is None


def test_higher_version_preferred_within_tier():
    r = TierRegistry()
    for mid, v in (("a", (1,)), ("b", (2,))):
        r.register(_m(mid, ModelTier.S, v))
        _serve(r, mid)
        r.record_eval(mid, {"qa": 0.9}, source="e")
    assert choose_tier(TaskBar("qa", 0.5), r, CPU_HOST).chosen.id == "b"


def test_escalation():
    r = _reg()
    for mid in ("s1", "m1", "l1"):
        _serve(r, mid)
        r.record_eval(mid, {"qa": 0.9}, source="e")
    s1 = r.get("s1")
    bar = TaskBar("qa", 0.5)
    ok = escalate(s1, confidence=0.9, threshold=0.7, bar=bar, registry=r, host=CPU_HOST)
    assert ok.chosen is s1 or ok.chosen.id == "s1"
    up = escalate(s1, confidence=0.2, threshold=0.7, bar=bar, registry=r, host=CPU_HOST)
    assert up.chosen.id == "m1"
    nan = escalate(s1, confidence=math.nan, threshold=0.7, bar=bar, registry=r, host=CPU_HOST)
    assert nan.chosen.id == "m1"
    m1 = r.get("m1")
    top = escalate(m1, confidence=0.1, threshold=0.7, bar=bar, registry=r, host=CPU_HOST)
    assert top.chosen is None and top.refused
    assert "hardware" in dict(top.skipped)["l1"]


# ---- launcher ------------------------------------------------------------
def _job(**kw):
    base = dict(
        job_id="j1",
        model_id="l1",
        kind="serve",
        plan_digest="abc123",
        proposer="a",
        approver="b",
        budget_cap=10.0,
    )
    base.update(kw)
    return ApprovedJob(**base)


def _launcher(r=None, enabled="true"):
    r = r or _reg()
    env = {} if enabled is None else {"TIER_LAUNCHER_ENABLED": enabled}
    return GpuLauncher(r, env=env), r


def test_gpu_host_launches_approved_l_job_intent_only():
    la, _ = _launcher()
    la.submit(_job())
    out = la.tick(GPU_80)
    assert [i.job_id for i in out] == ["j1"]
    assert out[0].model_id == "l1" and out[0].plan_digest == "abc123"
    assert la.intents == out
    assert la.tick(GPU_80) == []  # not relaunched


def test_cpu_host_and_low_vram_launch_nothing_and_record_reason():
    la, _ = _launcher()
    la.submit(_job())
    assert la.tick(CPU_HOST) == []
    assert la.tick(GPU_24) == []
    assert any("hardware" in s.reason for s in la.skips)
    assert len(la.tick(GPU_80)) == 1  # job stayed queued


@pytest.mark.parametrize(
    "kw",
    [
        dict(approver=""),
        dict(approver="a"),
        dict(budget_cap=0),
        dict(budget_cap=-1),
        dict(budget_cap=math.nan),
        dict(budget_cap=math.inf),
        dict(plan_digest=""),
        dict(model_id="nope"),
    ],
)
def test_unapproved_budgetless_or_unknown_never_start(kw):
    la, _ = _launcher()
    la.submit(_job(**kw))
    assert la.tick(GPU_80) == []
    assert la.skips


@pytest.mark.parametrize("val", [None, "", "false", "TRUE", "True", "1", "yes", " true"])
def test_kill_switch_must_be_exactly_true(val):
    la, _ = _launcher(enabled=val)
    la.submit(_job())
    assert la.tick(GPU_80) == []
    assert any("disabled" in s.reason for s in la.skips)


def test_retired_model_job_does_not_start():
    la, r = _launcher()
    r.transition("l1", ModelState.RETIRED, proposer="a", approver="b", reason="x")
    la.submit(_job())
    assert la.tick(GPU_80) == []


def test_servable_model_job_starts():
    la, r = _launcher()
    _serve(r, "l1")
    la.submit(_job())
    assert len(la.tick(GPU_80)) == 1


class _Done:
    def __init__(self, rc, out):
        self.returncode, self.stdout = rc, out


def _fake_smi(monkeypatch, rc=0, out="", raises=None):
    monkeypatch.setattr("ai.gateway.hardware.shutil.which", lambda _n: "/fake/nvidia-smi")

    def run(*_a, **_k):
        if raises:
            raise raises
        return _Done(rc, out)

    monkeypatch.setattr("ai.gateway.hardware.subprocess.run", run)


def test_real_probe_parses_fake_nvidia_smi(monkeypatch):
    _fake_smi(monkeypatch, out="Fake GPU, 81920\nbroken line\nOther, 24576\n")
    gpus = detect_host().gpus
    assert [(g.name, g.vram_gb) for g in gpus] == [("Fake GPU", 80.0), ("Other", 24.0)]


def test_real_probe_failures_mean_no_gpu(monkeypatch):
    _fake_smi(monkeypatch, rc=9, out="Fake, 81920")
    assert detect_host().gpus == ()
    _fake_smi(monkeypatch, raises=OSError("boom"))
    assert detect_host().gpus == ()


def test_unknown_hardware_kind_fails_closed():
    from ai.gateway.tiers import HardwareNeed

    assert not host_satisfies(HardwareNeed("tpu"), GPU_80)
