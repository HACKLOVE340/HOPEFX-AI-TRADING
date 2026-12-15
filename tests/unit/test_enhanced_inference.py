"""Unit tests for assistant inference amplification and opt-in D3 tier escalation."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.assistant import enhanced_inference as ei
from ai.assistant import service
from ai.evals.hcb import generators as hcb_generators
from ai.gateway.client import ModelRequest
from ai.gateway.escalation import EscalationConfig, EscalationStatus
from ai.gateway.hardware import HostReport
from ai.gateway.tier_router import TaskBar
from ai.gateway.tiers import CPU, ModelState, ModelTier, TierModel, TierRegistry
from ai.guardrails.output import GuardrailViolation
from ai.inference.verify import ACCEPT

_HCB_MATH = hcb_generators.build_items(
    split="open",
    sizes={"math": 1, "reasoning": 1, "code": 0, "platform_qa": 0, "tool_use": 0},
)
_MATH_ITEM = next(i for i in _HCB_MATH if i.domain == "math")
_REASONING_ITEM = next(i for i in _HCB_MATH if i.domain == "reasoning")


def test_inference_config_defaults_clamps_and_invalid_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_def = ei.inference_config({})
    assert cfg_def.mode == "off"
    assert cfg_def.samples == 3
    assert cfg_def.temperature == pytest.approx(0.4)
    assert cfg_def.early_stop is True
    assert cfg_def.tier_escalation_enabled is False
    assert cfg_def.hosted_escalation_enabled is False

    cfg = ei.inference_config(
        {
            "CHAT_INFERENCE_MODE": "invalid-mode",
            "CHAT_INFERENCE_SAMPLES": "99",
            "CHAT_INFERENCE_TEMPERATURE": "9.0",
            "CHAT_INFERENCE_EARLY_STOP": "false",
            "TIER_ESCALATION_ENABLED": "true",
            "CHAT_HOSTED_ESCALATION_ENABLED": "true",
        }
    )
    assert cfg.mode == "off"
    assert cfg.samples == 8
    assert cfg.temperature == pytest.approx(1.0)
    assert cfg.early_stop is False
    assert cfg.tier_escalation_enabled is True
    assert cfg.hosted_escalation_enabled is True

    st = ei.status_dict(
        egress_state={"hosted_allowed": True},
        env={
            "CHAT_INFERENCE_MODE": "best_of_n",
            "TIER_ESCALATION_ENABLED": "true",
            "CHAT_HOSTED_ESCALATION_ENABLED": "true",
        },
    )
    assert st["mode"] == "best_of_n"
    assert st["hosted_escalation_ready"] is True


def test_extract_final_answer_hcb_general_and_passthrough() -> None:
    val, st_math = ei.extract_final_answer(_MATH_ITEM.prompt, f"Step 1...\nFINAL ANSWER: {_MATH_ITEM.key}")
    assert val == _MATH_ITEM.key and st_math == "marked"

    val_gen, st_gen = ei.extract_final_answer("What is the cap?", "Checking docs...\nFINAL ANSWER: 5%")
    assert val_gen == "5%" and st_gen == "marker"

    raw_prose = "Just plain prose without markers."
    val_plain, st_plain = ei.extract_final_answer("Hello?", raw_prose)
    assert val_plain == raw_prose and st_plain == "passthrough"


def test_build_gateway_sampler_seeds_distinctly_and_propagates_refusal() -> None:
    seen: list[ModelRequest] = []

    class _Client:
        def call_sync(self, req: ModelRequest, *, operator: str) -> SimpleNamespace:
            seen.append(req)
            if req.sample_index == 0 and "BLOCK" in req.prompt:
                raise GuardrailViolation("blocked prompt")
            return SimpleNamespace(text=f"ans-{req.sample_index}-{operator}")

    sampler = ei.build_gateway_sampler(
        _Client(),
        ModelRequest(prompt="base"),
        operator="u1",
        base_seed=42,
        temperature=0.5,
    )
    assert sampler("Question 1", 0) == "ans-0-u1"
    assert sampler("Question 1", 1) == "ans-1-u1"
    assert seen[0].seed != seen[1].seed
    assert seen[0].temperature == pytest.approx(0.5)

    with pytest.raises(GuardrailViolation):
        sampler("BLOCK this", 0)
    assert len(seen) == 3  # no retry after GuardrailViolation


def test_run_enhanced_answer_scaffold_self_consistency_and_best_of_n() -> None:
    # Scaffold mode
    res_sc = ei.run_enhanced_answer(
        "Say ready",
        lambda _p, _i: "thinking\nFINAL ANSWER: ready",
        config=ei.EnhancedInferenceConfig(mode="scaffold"),
    )
    assert res_sc.text == "ready" and res_sc.selected_by == "marker" and res_sc.samples_drawn == 1

    # Self-consistency with early stop (first 2 match out of 4 -> stops at 2? 2 vs 0 with remaining 2 -> not >2, stops at 3: 3-0=3 > 1)
    calls = 0

    def _voting_sampler(_p: str, idx: int) -> str:
        nonlocal calls
        calls += 1
        return "FINAL ANSWER: yes"

    res_vote = ei.run_enhanced_answer(
        "Confirm?",
        _voting_sampler,
        config=ei.EnhancedInferenceConfig(mode="self_consistency", samples=4, early_stop=True),
    )
    assert res_vote.text == "yes" and res_vote.selected_by == "vote"
    assert calls == 3  # early stopped cleanly before 4th call

    # Best-of-N over HCB math: ArithmeticVerifier accepts the 1 right answer against 2 wrong majority samples
    def _math_sampler(_p: str, idx: int) -> str:
        ans = _MATH_ITEM.key if idx == 2 else "999999"
        return f"FINAL ANSWER: {ans}"

    res_bon_math = ei.run_enhanced_answer(
        _MATH_ITEM.prompt,
        _math_sampler,
        config=ei.EnhancedInferenceConfig(mode="best_of_n", samples=3),
    )
    assert res_bon_math.text == _MATH_ITEM.key
    assert res_bon_math.selected_by == "verifier"
    assert res_bon_math.verifier_verdict == ACCEPT

    # Best-of-N over HCB reasoning: ConstraintVerifier rejects invalid, accepts right permutation
    def _reason_sampler(_p: str, idx: int) -> str:
        order = ", ".join(_REASONING_ITEM.key) if idx == 1 else ", ".join(reversed(_REASONING_ITEM.key))
        return f"FINAL ANSWER: {order}"

    res_bon_reason = ei.run_enhanced_answer(
        _REASONING_ITEM.prompt,
        _reason_sampler,
        config=ei.EnhancedInferenceConfig(mode="best_of_n", samples=3),
    )
    assert res_bon_reason.text == ", ".join(_REASONING_ITEM.key)
    assert res_bon_reason.verifier_verdict == ACCEPT

    # Best-of-N with CitationVerifier over general prompt with retrieved passages
    passages = [("doc-1", "The maximum drawdown cap is 15 percent.")]

    def _cite_sampler(_p: str, idx: int) -> str:
        if idx == 1:
            return "Limit noted [source: doc-1]\nFINAL ANSWER: 15 percent"
        return "Limit noted\nFINAL ANSWER: 50 percent"

    res_cite = ei.run_enhanced_answer(
        "What is the drawdown cap?",
        _cite_sampler,
        config=ei.EnhancedInferenceConfig(mode="best_of_n", samples=3),
        passages=passages,
    )
    assert res_cite.text == "15 percent"
    assert res_cite.selected_by == "verifier"
    assert res_cite.verifier_verdict == ACCEPT


def test_run_tier_escalation_local_and_d3_hosted_gating() -> None:
    reg = TierRegistry()
    for mid, tier, score, lic in (
        ("local-s", ModelTier.S, 0.8, "apache-2.0"),
        ("local-m", ModelTier.M, 0.9, "apache-2.0"),
        ("hosted:frontier-l", ModelTier.L, 0.95, "hosted"),
    ):
        reg.register(TierModel(mid, tier, (1,), mid, lic, None, CPU))
        reg.record_eval(mid, {"qa": score}, source="test")
        reg.transition(mid, ModelState.SERVABLE, proposer="p", approver="a", reason="ready")

    host = HostReport(cpu_cores=8, ram_gb=32.0, gpus=())
    bar = TaskBar("qa", 0.7)
    cfg = EscalationConfig(k=2, agreement_threshold=0.75, max_escalations=2, budget=50.0)

    def _sampler(model: TierModel, k: int) -> list[str]:
        return [f"{model.id}:ans"] * k

    # S and M fail verifier -> tries to reach L; D3 opt-in is OFF -> hosted:frontier-l excluded -> REFUSED
    res_blocked, meta_blocked = ei.run_tier_escalation(
        bar=bar,
        registry=reg,
        host=host,
        sampler=_sampler,
        verifier=lambda m, _a: m.id == "hosted:frontier-l",
        config=cfg,
        egress_state={"hosted_allowed": True},
        env={"TIER_ESCALATION_ENABLED": "true", "CHAT_HOSTED_ESCALATION_ENABLED": "false"},
    )
    assert res_blocked.status is EscalationStatus.REFUSED
    assert meta_blocked["hosted_models_excluded"] == ["hosted:frontier-l"]

    # Local-only egress blocks hosted L even when opt-in env is true (fail closed)
    res_egress_off, meta_egress_off = ei.run_tier_escalation(
        bar=bar,
        registry=reg,
        host=host,
        sampler=_sampler,
        verifier=lambda m, _a: m.id == "hosted:frontier-l",
        config=cfg,
        egress_state={"hosted_allowed": False},
        env={"TIER_ESCALATION_ENABLED": "true", "CHAT_HOSTED_ESCALATION_ENABLED": "true"},
    )
    assert res_egress_off.status is EscalationStatus.REFUSED
    assert meta_egress_off["hosted_allowed_by_egress"] is False

    # Both D3 opt-in AND egress hosted_allowed=True -> climbs S -> M -> L and answers!
    res_allowed, meta_allowed = ei.run_tier_escalation(
        bar=bar,
        registry=reg,
        host=host,
        sampler=_sampler,
        verifier=lambda m, _a: m.id == "hosted:frontier-l",
        config=cfg,
        egress_state={"hosted_allowed": True},
        env={"TIER_ESCALATION_ENABLED": "true", "CHAT_HOSTED_ESCALATION_ENABLED": "true"},
    )
    assert res_allowed.status is EscalationStatus.ANSWERED
    assert res_allowed.model_id == "hosted:frontier-l"
    assert res_allowed.escalations == 2
    assert meta_allowed["hosted_models_excluded"] == []


@pytest.mark.asyncio
async def test_service_converse_wires_enhanced_inference_and_preserves_off_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Agent:
        def __init__(self, answers: list[str] | None = None) -> None:
            self.last_response = SimpleNamespace(provider="ollama", model="qwen3-4b")
            self.last_error = None
            self.calls: list[tuple[str, bool]] = []
            self.remembered: list[tuple[str, str]] = []
            self._answers = list(answers or ["draft\nFINAL ANSWER: 42"])

        async def chat(self, message: str, *, extra_context: str = "", persist: bool = True) -> str:
            idx = len(self.calls)
            self.calls.append((message, persist))
            return self._answers[min(idx, len(self._answers) - 1)]

        def remember_exchange(self, message: str, answer: str, *, images: int = 0) -> None:
            self.remembered.append((message, answer))

    # Off by default: single plain chat call, inference_meta=None
    monkeypatch.setenv("CHAT_INFERENCE_MODE", "off")
    a_off = _Agent()
    rep_off = await service.converse(a_off, "What is 6*7?")
    assert rep_off.text == "draft\nFINAL ANSWER: 42"
    assert rep_off.inference_meta is None
    assert len(a_off.calls) == 1

    # Self-consistency mode: draws 3 samples when first two disagree, majority 42 wins cleanly
    monkeypatch.setenv("CHAT_INFERENCE_MODE", "self_consistency")
    monkeypatch.setenv("CHAT_INFERENCE_SAMPLES", "3")
    a_sc = _Agent(["draft\nFINAL ANSWER: 41", "draft\nFINAL ANSWER: 42", "draft\nFINAL ANSWER: 42"])
    rep_sc = await service.converse(a_sc, "What is 6*7?")
    assert rep_sc.text == "42"
    assert rep_sc.inference_meta is not None
    assert rep_sc.inference_meta["mode"] == "self_consistency"
    assert rep_sc.inference_meta["samples_drawn"] == 3
    assert len(a_sc.calls) == 3
    assert all(persist is False for _m, persist in a_sc.calls)
    assert a_sc.remembered == [("What is 6*7?", "42")]
