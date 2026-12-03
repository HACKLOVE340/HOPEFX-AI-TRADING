"""Small-to-big escalation and the speculative-decoding plan object.

Toy models, fake hosts, injected sampler/verifier. Nothing loads or runs a model.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from ai.gateway.escalation import (
    ENV_FLAG,
    EscalationConfig,
    EscalationStatus,
    TokenizerFingerprint,
    cascade,
    consistency,
    plan_speculative,
)
from ai.gateway.hardware import GpuInfo, HostReport
from ai.gateway.tier_router import TaskBar
from ai.gateway.tiers import CPU, ModelState, ModelTier, TierModel, TierRegistry, gpu

CPU_HOST = HostReport(8, 32.0, ())
GPU_80 = HostReport(32, 256.0, (GpuInfo("fake", 80.0),))
ON = {ENV_FLAG: "true"}
BAR = TaskBar("qa", 0.5)


def _model(mid, tier, need=CPU):
    return TierModel(mid, tier, (1,), "toy", "MIT", None, need)


def _fleet(host_gpu=False):
    r = TierRegistry()
    for m in (_model("s", ModelTier.S), _model("m", ModelTier.M), _model("l", ModelTier.L, gpu(40))):
        r.register(m)
        r.record_eval(m.id, {"qa": 0.9}, source="toy")
        r.transition(m.id, ModelState.SERVABLE, proposer="a", approver="b", reason="ok")
    return r


def _sampler(answers):
    """answers: model_id -> list of samples (cycled)."""
    calls = []

    def sample(model, k):
        calls.append((model.id, k))
        seq = answers[model.id]
        return [seq[i % len(seq)] for i in range(k)]

    sample.calls = calls
    return sample


def _verifier(ok_for):
    def verify(model, answer):
        return model.id in ok_for

    return verify


CFG = EscalationConfig(k=3, agreement_threshold=0.66, max_escalations=2, budget=100.0)


# ---- consistency ----------------------------------------------------------
def test_consistency_is_modal_fraction_normalised():
    assert consistency(["Yes", " yes ", "no"]) == (pytest.approx(2 / 3), "yes")
    assert consistency(["a", "b", "c"])[0] == pytest.approx(1 / 3)
    assert consistency([]) == (0.0, "")
    consistency([None, 3])  # non-strings are tolerated, never raise


def test_consistency_ties_are_deterministic():
    assert consistency(["b", "a"])[1] == consistency(["a", "b"])[1]


# ---- flag -----------------------------------------------------------------
@pytest.mark.parametrize("env", [{}, {ENV_FLAG: "True"}, {ENV_FLAG: "1"}, {ENV_FLAG: " true"}, {ENV_FLAG: "false"}])
def test_flag_must_be_exactly_true(env):
    s = _sampler({"s": ["a"]})
    res = cascade(BAR, _fleet(), CPU_HOST, s, _verifier({"s"}), CFG, env=env)
    assert res.status is EscalationStatus.DISABLED and res.answer is None
    assert s.calls == []  # nothing sampled when off


# ---- happy path / escalation --------------------------------------------------
def test_smallest_tier_answers_when_consistent_and_verified():
    s = _sampler({"s": ["x"]})
    res = cascade(BAR, _fleet(), CPU_HOST, s, _verifier({"s"}), CFG, env=ON)
    assert res.status is EscalationStatus.ANSWERED
    assert res.model_id == "s" and res.answer == "x"
    assert [c[0] for c in s.calls] == ["s"]
    assert len(res.steps) == 1 and res.steps[0].passed


def test_inconsistent_small_escalates_and_records_reason():
    s = _sampler({"s": ["a", "b", "c"], "m": ["x"]})
    res = cascade(BAR, _fleet(), CPU_HOST, s, _verifier({"s", "m"}), CFG, env=ON)
    assert res.status is EscalationStatus.ANSWERED and res.model_id == "m"
    assert [st.model_id for st in res.steps] == ["s", "m"]
    assert not res.steps[0].passed and "consistency" in res.steps[0].reason
    assert res.escalations == 1


def test_verifier_failure_escalates_even_when_consistent():
    s = _sampler({"s": ["x"], "m": ["x"]})
    res = cascade(BAR, _fleet(), CPU_HOST, s, _verifier({"m"}), CFG, env=ON)
    assert res.model_id == "m"
    assert "verifier" in res.steps[0].reason


def test_l_tier_never_reached_on_cpu_host_and_refuses_instead_of_weaker_answer():
    s = _sampler({"s": ["a", "b", "c"], "m": ["a", "b", "c"], "l": ["x"]})
    res = cascade(BAR, _fleet(), CPU_HOST, s, _verifier({"s", "m", "l"}), CFG, env=ON)
    assert res.status is EscalationStatus.REFUSED and res.answer is None
    assert "l" not in [c[0] for c in s.calls]
    assert any("no higher eligible tier" in r or "no model" in r for r in res.reasons)


def test_gpu_host_reaches_l():
    s = _sampler({"s": ["a", "b", "c"], "m": ["a", "b", "c"], "l": ["x"]})
    res = cascade(BAR, _fleet(), GPU_80, s, _verifier({"l"}), CFG, env=ON)
    assert res.model_id == "l" and res.escalations == 2


def test_max_escalations_bounds_the_cascade():
    s = _sampler({"s": ["a", "b", "c"], "m": ["a", "b", "c"], "l": ["x"]})
    cfg = EscalationConfig(k=3, agreement_threshold=0.66, max_escalations=1, budget=100.0)
    res = cascade(BAR, _fleet(), GPU_80, s, _verifier({"l"}), cfg, env=ON)
    assert res.status is EscalationStatus.REFUSED
    assert "l" not in [c[0] for c in s.calls]
    assert any("max_escalations" in r for r in res.reasons)


def test_budget_bounds_the_cascade_before_calling():
    s = _sampler({"s": ["a", "b", "c"], "m": ["x"]})
    cfg = EscalationConfig(k=3, agreement_threshold=0.66, max_escalations=2, budget=4.0)
    res = cascade(BAR, _fleet(), CPU_HOST, s, _verifier({"m"}), cfg, env=ON)
    assert res.status is EscalationStatus.REFUSED
    assert [c[0] for c in s.calls] == ["s"]  # m never sampled: it would exceed the budget
    assert any("budget" in r for r in res.reasons)


def test_refuses_when_nothing_eligible_at_the_start():
    r = TierRegistry()
    r.register(_model("s", ModelTier.S))  # registered, unmeasured, not servable
    res = cascade(BAR, r, CPU_HOST, _sampler({}), _verifier(set()), CFG, env=ON)
    assert res.status is EscalationStatus.REFUSED and res.steps == ()


def test_sampler_exception_counts_as_failure_and_escalates():
    def sample(model, k):
        if model.id == "s":
            raise RuntimeError("boom")
        return ["x"] * k

    res = cascade(BAR, _fleet(), CPU_HOST, sample, _verifier({"m"}), CFG, env=ON)
    assert res.model_id == "m" and "sampler error" in res.steps[0].reason


def test_wrong_sample_count_or_verifier_error_fails_the_tier():
    def short(model, k):
        return ["x"]  # fewer than k

    res = cascade(BAR, _fleet(), CPU_HOST, short, _verifier({"s", "m"}), CFG, env=ON)
    assert res.status is EscalationStatus.REFUSED

    def bad_verifier(model, answer):
        raise ValueError("x")

    res = cascade(BAR, _fleet(), CPU_HOST, _sampler({"s": ["x"], "m": ["x"]}), bad_verifier, CFG, env=ON)
    assert res.status is EscalationStatus.REFUSED
    assert "verifier error" in res.steps[0].reason


def test_last_tier_failure_refuses_never_returns_the_unverified_answer():
    res = cascade(
        BAR,
        _fleet(),
        CPU_HOST,
        _sampler({"s": ["x"], "m": ["x"]}),
        _verifier(set()),
        CFG,
        env=ON,
    )
    assert res.status is EscalationStatus.REFUSED and res.answer is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"k": 1},
        {"k": 0},
        {"agreement_threshold": 0.0},
        {"agreement_threshold": 1.5},
        {"agreement_threshold": float("nan")},
        {"max_escalations": -1},
        {"budget": 0.0},
        {"budget": float("inf")},
    ],
)
def test_config_validation(kwargs):
    base = dict(k=3, agreement_threshold=0.66, max_escalations=2, budget=10.0)
    base.update(kwargs)
    with pytest.raises(ValueError):
        EscalationConfig(**base)


def test_escalation_uses_tier_router_escalate(monkeypatch):
    import ai.gateway.escalation as esc

    seen = []
    real = esc.escalate

    def spy(current, **kw):
        seen.append((current.id, kw["confidence"]))
        return real(current, **kw)

    monkeypatch.setattr(esc, "escalate", spy)
    s = _sampler({"s": ["a", "b", "c"], "m": ["x"]})
    cascade(BAR, _fleet(), CPU_HOST, s, _verifier({"m"}), CFG, env=ON)
    assert seen and seen[0][0] == "s"


# ---- speculative decoding plan (design only) ----------------------------------
def _fp(mid, name="qwen", vocab="abc123"):
    return TokenizerFingerprint(mid, name, vocab)


def test_speculative_plan_for_matching_tokenizers():
    reg = _fleet()
    res = plan_speculative(reg.get("s"), reg.get("l"), {"s": _fp("s"), "l": _fp("l")}, draft_tokens=4)
    assert res.plan is not None and not res.refused
    assert res.plan.draft_model_id == "s" and res.plan.verifier_model_id == "l"
    assert res.plan.executed is False
    assert not hasattr(res.plan, "execute") and not hasattr(res.plan, "run")


def test_speculative_refuses_vocab_mismatch():
    reg = _fleet()
    res = plan_speculative(reg.get("s"), reg.get("l"), {"s": _fp("s"), "l": _fp("l", vocab="zzz")})
    assert res.refused and any("vocab" in r for r in res.reasons)


@pytest.mark.parametrize(
    "tokenizers",
    [{}, {"s": _fp("s")}, {"s": _fp("s", vocab=""), "l": _fp("l", vocab="")}],
)
def test_speculative_refuses_missing_or_empty_fingerprints(tokenizers):
    reg = _fleet()
    assert plan_speculative(reg.get("s"), reg.get("l"), tokenizers).refused


def test_speculative_refuses_verifier_not_above_draft_and_bad_k():
    reg = _fleet()
    tk = {"s": _fp("s"), "l": _fp("l")}
    assert plan_speculative(reg.get("l"), reg.get("s"), tk).refused
    assert plan_speculative(reg.get("s"), reg.get("s"), tk).refused
    assert plan_speculative(reg.get("s"), reg.get("l"), tk, draft_tokens=0).refused


# ---- structural -----------------------------------------------------------------
def test_module_has_no_network_process_or_chain_imports():
    path = pathlib.Path(__file__).resolve().parents[2] / "ai" / "gateway" / "escalation.py"
    tree = ast.parse(path.read_text())
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            mods.add(n.module or "")
    banned = ("ai.gateway.chain", "ai.tools", "socket", "http", "urllib", "requests", "httpx", "subprocess")
    assert not [m for m in mods if any(m == b or m.startswith(b + ".") for b in banned)], mods
