# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Assistant wiring over the inference amplification stack and tier escalation.

Connects the pure ``ai/inference`` modules (prompt scaffolding, answer
extraction, self-consistency voting, best-of-N verification) and
``ai.gateway.escalation.cascade`` to the assistant path behind explicit,
fail-closed runtime toggles:

* ``CHAT_INFERENCE_MODE``: ``off`` (default) | ``scaffold`` |
  ``self_consistency`` | ``best_of_n``.
* ``CHAT_INFERENCE_SAMPLES``: integer clamped to ``[2, 8]`` (default ``3``).
* ``CHAT_INFERENCE_TEMPERATURE``: float clamped to ``[0.0, 1.0]`` (default ``0.4``).
* ``CHAT_INFERENCE_EARLY_STOP``: boolean (default ``true``).
* ``TIER_ESCALATION_ENABLED``: exact ``"true"`` to allow S -> M -> L cascade.
* ``CHAT_HOSTED_ESCALATION_ENABLED``: exact ``"true"`` (D3 opt-in) AND
  ``egress_policy_state()["hosted_allowed"] is True`` to admit hosted L/XL tiers.
"""

from __future__ import annotations

import dataclasses
import inspect
import logging
import math
import os
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from ai.gateway import chain as gateway_chain
from ai.gateway.escalation import (
    ENV_FLAG as ESCALATION_ENV_FLAG,
    EscalationConfig,
    EscalationResult,
    Sampler as TierSampler,
    Verifier as TierVerifier,
    cascade,
)
from ai.gateway.hardware import HostReport
from ai.gateway.sampling import derive_seed
from ai.gateway.tier_router import TaskBar
from ai.gateway.tiers import ModelState, TierModel, TierRegistry
from ai.inference.extract import extract, text_of
from ai.inference.formats import FINAL_MARKER, hcb_domain_of, scaffold_prompt, with_scaffold_sampler
from ai.inference.verify import ACCEPT, REJECT, CitationVerifier, best_of_n, default_verifiers, run_verifier
from ai.inference.vote import Candidate, plurality, self_consistency
from ai.swarm.consensus import weighted_majority

logger = logging.getLogger(__name__)

VALID_MODES: tuple[str, ...] = ("off", "scaffold", "self_consistency", "best_of_n")
HOSTED_ESCALATION_ENV_FLAG = "CHAT_HOSTED_ESCALATION_ENABLED"
_DEFAULT_SAMPLES = 3
_MIN_SAMPLES = 2
_MAX_SAMPLES = 8
_DEFAULT_TEMPERATURE = 0.4

_GENERAL_MARKER = re.compile(
    rf"^\s*[*_#>\s]*{re.escape(FINAL_MARKER)}\s*[*_]*\s*[:\uff1a]\s*(?P<value>.+?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass(frozen=True)
class EnhancedInferenceConfig:
    """Resolved runtime configuration for assistant inference amplification."""

    mode: str = "off"
    samples: int = _DEFAULT_SAMPLES
    temperature: float = _DEFAULT_TEMPERATURE
    early_stop: bool = True
    tier_escalation_enabled: bool = False
    hosted_escalation_enabled: bool = False


@dataclass(frozen=True)
class EnhancedResult:
    """Structured output of one enhanced inference execution."""

    text: str
    mode: str
    samples_drawn: int
    selected_by: str
    agreement: float | None = None
    verifier_verdict: str | None = None
    domain: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def inference_config(env: Mapping[str, str] | None = None) -> EnhancedInferenceConfig:
    """Read inference amplification flags from env; fail safe to ``off`` on bad mode."""
    environ = os.environ if env is None else env
    raw_mode = (environ.get("CHAT_INFERENCE_MODE") or "off").strip().lower()
    if raw_mode not in VALID_MODES:
        logger.warning("invalid CHAT_INFERENCE_MODE=%r; defaulting to 'off'", raw_mode)
        raw_mode = "off"

    samples = _DEFAULT_SAMPLES
    raw_samples = (environ.get("CHAT_INFERENCE_SAMPLES") or "").strip()
    if raw_samples:
        try:
            samples = max(_MIN_SAMPLES, min(_MAX_SAMPLES, int(raw_samples)))
        except ValueError:
            logger.warning("invalid CHAT_INFERENCE_SAMPLES=%r; defaulting to %d", raw_samples, _DEFAULT_SAMPLES)

    temperature = _DEFAULT_TEMPERATURE
    raw_temp = (environ.get("CHAT_INFERENCE_TEMPERATURE") or "").strip()
    if raw_temp:
        try:
            parsed = float(raw_temp)
            if math.isfinite(parsed):
                temperature = max(0.0, min(1.0, parsed))
        except ValueError:
            logger.warning("invalid CHAT_INFERENCE_TEMPERATURE=%r; defaulting to %.2f", raw_temp, _DEFAULT_TEMPERATURE)

    raw_early = (environ.get("CHAT_INFERENCE_EARLY_STOP") or "true").strip().lower()
    early_stop = raw_early not in {"0", "false", "no", "off"}
    tier_enabled = environ.get(ESCALATION_ENV_FLAG) == "true"
    hosted_enabled = environ.get(HOSTED_ESCALATION_ENV_FLAG) == "true"

    return EnhancedInferenceConfig(
        mode=raw_mode,
        samples=samples,
        temperature=temperature,
        early_stop=early_stop,
        tier_escalation_enabled=tier_enabled,
        hosted_escalation_enabled=hosted_enabled,
    )


def status_dict(
    egress_state: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Non-sensitive status summary for `/api/chat/status`."""
    cfg = inference_config(env)
    try:
        egress = egress_state if egress_state is not None else gateway_chain.egress_policy_state()
    except Exception:
        egress = {}
    hosted_egress = isinstance(egress, Mapping) and egress.get("hosted_allowed") is True
    return {
        "mode": cfg.mode,
        "samples": cfg.samples,
        "temperature": cfg.temperature,
        "early_stop": cfg.early_stop,
        "tier_escalation_enabled": cfg.tier_escalation_enabled,
        "hosted_escalation_opt_in": cfg.hosted_escalation_enabled,
        "hosted_escalation_ready": bool(
            cfg.tier_escalation_enabled and cfg.hosted_escalation_enabled and hosted_egress
        ),
    }


def extract_final_answer(prompt: str, raw: str) -> tuple[str, str]:
    """Extract a canonical answer on HCB prompts or general ``FINAL ANSWER:`` lines."""
    domain = hcb_domain_of(prompt)
    if domain is not None:
        got = extract(prompt, raw, domain=domain)
        return (got.answer if got.answer is not None else raw), got.status
    matches = list(_GENERAL_MARKER.finditer(raw or ""))
    if matches:
        return matches[-1].group("value").strip(), "marker"
    return raw, "passthrough"


class _GatewaySampler:
    """Sampler drawing indexed, seeded completions through ``GatewayClient.call_sync``."""

    off_host = False

    def __init__(
        self,
        client: Any,
        base_request: Any,
        *,
        operator: str,
        base_seed: int = 0,
        temperature: float | None = None,
    ) -> None:
        self._client = client
        self._base_request = base_request
        self._operator = operator
        self._base_seed = base_seed
        self._temperature = temperature

    def __call__(self, prompt: str, index: int = 0) -> str:
        req = dataclasses.replace(
            self._base_request,
            prompt=prompt,
            seed=derive_seed(self._base_seed, index),
            sample_index=index,
            temperature=self._temperature,
        )
        resp = self._client.call_sync(req, operator=self._operator)
        return text_of(resp)


def build_gateway_sampler(
    client: Any,
    base_request: Any,
    *,
    operator: str,
    base_seed: int = 0,
    temperature: float | None = None,
) -> Callable[[str, int], str]:
    """Build a synchronous gateway sampler with derived per-sample seeds."""
    return _GatewaySampler(client, base_request, operator=operator, base_seed=base_seed, temperature=temperature)


def _as_retriever(
    passages: Callable[[str], Sequence[tuple[str, str]]] | Sequence[tuple[str, str]] | Mapping[str, str] | None,
) -> Callable[[str], Sequence[tuple[str, str]]] | None:
    if passages is None:
        return None
    if callable(passages):
        return passages
    if isinstance(passages, Mapping):
        frozen = [(str(k), str(v)) for k, v in passages.items()]
        return lambda _q: frozen
    frozen_list = [(str(k), str(v)) for k, v in passages]
    return lambda _q: frozen_list


def _general_early_decided(extracted: Sequence[str], remaining: int) -> bool:
    counts: dict[str, int] = {}
    for val in extracted:
        norm = " ".join(val.split()).casefold()
        counts[norm] = counts.get(norm, 0) + 1
    ordered = sorted(counts.values(), reverse=True) + [0, 0]
    return ordered[0] - ordered[1] > remaining


def _general_self_consistency(
    prompt: str,
    sampler: Callable[[str, int], Any],
    *,
    samples: int,
    early_stop: bool,
) -> EnhancedResult:
    sent = scaffold_prompt(prompt)
    raws: list[str] = []
    extracted: list[str] = []
    norms: list[str] = []
    for index in range(samples):
        raw = text_of(sampler(sent, index))
        ans, _status = extract_final_answer(prompt, raw)
        raws.append(raw)
        extracted.append(ans)
        norms.append(" ".join(ans.split()).casefold())
        if early_stop and _general_early_decided(extracted, samples - index - 1):
            break

    vote = weighted_majority(norms)
    winner = extracted[norms.index(vote.winner)] if vote.winner is not None else raws[0]
    return EnhancedResult(
        text=winner,
        mode="self_consistency",
        samples_drawn=len(raws),
        selected_by="vote" if vote.winner is not None else "none",
        agreement=vote.agreement,
        verifier_verdict=None,
        domain=None,
        meta={"tied": vote.tied},
    )


def _general_best_of_n(
    prompt: str,
    sampler: Callable[[str, int], Any],
    *,
    samples: int,
    retriever: Callable[[str], Sequence[tuple[str, str]]] | None,
) -> EnhancedResult:
    sent = scaffold_prompt(prompt)
    verifier = CitationVerifier(retriever) if retriever is not None else None
    candidates: list[Candidate] = []
    for index in range(samples):
        raw = text_of(sampler(sent, index))
        ans, status = extract_final_answer(prompt, raw)
        cand = Candidate(index=index, raw=raw, answer=ans, status=status)
        if verifier is not None:
            res = run_verifier(verifier, prompt, raw, ans)
            cand.verdict, cand.detail = res.verdict, res.detail
        candidates.append(cand)

    accepted = [c for c in candidates if c.verdict == ACCEPT and c.answer is not None]
    if accepted:
        chosen = accepted[0]
        selected_by = "verifier"
        _w, _tally, margin, tied = plurality(candidates, None)
        verdict_label: str | None = ACCEPT
    else:
        pool = [c for c in candidates if c.verdict != REJECT] or candidates
        winner, _tally, margin, tied = plurality(pool, None)
        if winner is None:
            winner, _tally, margin, tied = plurality(candidates, None)
        chosen = winner if winner is not None else candidates[0]
        selected_by = "vote" if winner is not None else "none"
        verdict_label = chosen.verdict

    text = chosen.answer if chosen.answer is not None else chosen.raw
    return EnhancedResult(
        text=text,
        mode="best_of_n",
        samples_drawn=len(candidates),
        selected_by=selected_by,
        agreement=margin,
        verifier_verdict=verdict_label,
        domain=None,
        meta={"tied": tied, "accepted_count": len(accepted)},
    )


def run_enhanced_answer(
    prompt: str,
    sampler: Callable[[str, int], Any],
    *,
    config: EnhancedInferenceConfig | None = None,
    passages: Callable[[str], Sequence[tuple[str, str]]] | Sequence[tuple[str, str]] | Mapping[str, str] | None = None,
) -> EnhancedResult:
    """Execute one prompt under ``config.mode`` using a synchronous indexed sampler."""
    cfg = config or inference_config()
    domain = hcb_domain_of(prompt)
    retriever = _as_retriever(passages)

    if cfg.mode == "off":
        raw = text_of(sampler(prompt, 0))
        return EnhancedResult(
            text=raw,
            mode="off",
            samples_drawn=1,
            selected_by="direct",
            domain=domain,
        )

    if cfg.mode == "scaffold":
        raw = text_of(sampler(scaffold_prompt(prompt), 0))
        answer, status = extract_final_answer(prompt, raw)
        return EnhancedResult(
            text=answer,
            mode="scaffold",
            samples_drawn=1,
            selected_by=status,
            domain=domain,
        )

    if cfg.mode == "self_consistency":
        if domain is None:
            return _general_self_consistency(prompt, sampler, samples=cfg.samples, early_stop=cfg.early_stop)
        log: list[Any] = []
        answer = self_consistency(
            with_scaffold_sampler(sampler),
            cfg.samples,
            early_stop=cfg.early_stop,
            log=log,
        )(prompt)
        rec = log[0]
        return EnhancedResult(
            text=answer,
            mode="self_consistency",
            samples_drawn=rec.samples,
            selected_by=rec.selected_by,
            agreement=rec.margin,
            verifier_verdict=None,
            domain=rec.domain,
            meta={"abstained": rec.abstained, "tied": rec.tied},
        )

    # cfg.mode == "best_of_n"
    if domain is None:
        return _general_best_of_n(prompt, sampler, samples=cfg.samples, retriever=retriever)

    verifiers = dict(default_verifiers())
    if retriever is not None and "platform_qa" not in verifiers:
        verifiers["platform_qa"] = CitationVerifier(retriever)
    log = []
    answer = best_of_n(
        with_scaffold_sampler(sampler),
        cfg.samples,
        verifiers=verifiers,
        log=log,
    )(prompt)
    rec = log[0]
    winning_verdict = (
        ACCEPT
        if rec.selected_by == "verifier"
        else next(
            (c.verdict for c in rec.candidates if (c.answer or c.raw) == answer),
            None,
        )
    )
    return EnhancedResult(
        text=answer,
        mode="best_of_n",
        samples_drawn=rec.samples,
        selected_by=rec.selected_by,
        agreement=rec.margin,
        verifier_verdict=winning_verdict,
        domain=rec.domain,
        meta={"abstained": rec.abstained, "tied": rec.tied},
    )


async def run_enhanced_chat(
    agent: Any,
    message: str,
    *,
    extra_context: str = "",
    config: EnhancedInferenceConfig | None = None,
    passages: Callable[[str], Sequence[tuple[str, str]]] | Sequence[tuple[str, str]] | Mapping[str, str] | None = None,
) -> EnhancedResult:
    """Async chat bridge over ``agent.chat`` preserving refusal & history semantics."""
    cfg = config or inference_config()
    params = inspect.signature(agent.chat).parameters
    supports_persist = "persist" in params
    supports_temperature = "temperature" in params

    async def _call(sent: str, *, use_temperature: bool = False) -> tuple[str, Any, Any]:
        kwargs: dict[str, Any] = {"extra_context": extra_context}
        if supports_persist:
            kwargs["persist"] = False
        if use_temperature and supports_temperature:
            kwargs["temperature"] = cfg.temperature
        reply = await agent.chat(sent, **kwargs)
        err = getattr(agent, "last_error", None)
        resp = getattr(agent, "last_response", None)
        return str(reply), err, resp

    if cfg.mode == "off":
        raw, err, _resp = await _call(message)
        if err:
            return EnhancedResult(text=raw, mode="off", samples_drawn=1, selected_by="error")
        if supports_persist and hasattr(agent, "remember_exchange"):
            agent.remember_exchange(message, raw)
        return EnhancedResult(text=raw, mode="off", samples_drawn=1, selected_by="direct")

    n_to_draw = 1 if cfg.mode == "scaffold" else cfg.samples
    sent_prompt = scaffold_prompt(message)
    drawn: list[str] = []
    responses: list[Any] = []
    vote_counts: dict[str, int] = {}
    majority = (n_to_draw // 2) + 1
    for _ in range(n_to_draw):
        raw, err, resp = await _call(sent_prompt, use_temperature=(cfg.mode != "scaffold"))
        if err:
            return EnhancedResult(
                text=raw,
                mode=cfg.mode,
                samples_drawn=len(drawn) + 1,
                selected_by="error",
                domain=hcb_domain_of(message),
            )
        drawn.append(raw)
        responses.append(resp)
        if cfg.mode == "self_consistency":
            key = " ".join(raw.strip().lower().split())
            vote_counts[key] = vote_counts.get(key, 0) + 1
            if vote_counts[key] >= majority:
                break

    def _replay(_prompt: str, index: int = 0) -> str:
        return drawn[min(index, len(drawn) - 1)]

    effective_cfg = (
        EnhancedInferenceConfig(
            mode=cfg.mode,
            samples=len(drawn),
            temperature=cfg.temperature,
            early_stop=cfg.early_stop,
        )
        if len(drawn) < n_to_draw
        else cfg
    )
    result = run_enhanced_answer(message, _replay, config=effective_cfg, passages=passages)
    for idx, sample_text in enumerate(drawn):
        if sample_text == result.text and responses[idx] is not None:
            agent.last_response = responses[idx]
            break
    if supports_persist and hasattr(agent, "remember_exchange"):
        agent.remember_exchange(message, result.text)
    return result


def _is_hosted_model(
    model: TierModel,
    hosted_ids: Collection[str],
    predicate: Callable[[TierModel], bool] | None,
) -> bool:
    if model.id in hosted_ids:
        return True
    if predicate is not None and predicate(model):
        return True
    if model.id.startswith("hosted:") or model.licence.strip().lower() == "hosted":
        return True
    return getattr(model, "hosted", False) is True


def _clone_registry(models: Sequence[TierModel]) -> TierRegistry:
    reg = TierRegistry()
    for m in models:
        base = dataclasses.replace(m, state=ModelState.REGISTERED, measured={})
        reg.register(base)
        if m.measured:
            reg.record_eval(m.id, m.measured, source="escalation:filter")
        if m.state in (ModelState.SERVABLE, ModelState.ACTIVE):
            reg.transition(
                m.id,
                ModelState.SERVABLE,
                proposer="enhanced_inference",
                approver="egress_filter",
                reason="eligible for tier escalation",
            )
        if m.state is ModelState.ACTIVE:
            reg.transition(
                m.id,
                ModelState.ACTIVE,
                proposer="enhanced_inference",
                approver="egress_filter",
                reason="active for tier escalation",
            )
    return reg


def run_tier_escalation(
    *,
    bar: TaskBar,
    registry: TierRegistry,
    host: HostReport,
    sampler: TierSampler,
    verifier: TierVerifier,
    config: EscalationConfig,
    egress_state: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    hosted_model_ids: Collection[str] = (),
    is_hosted: Callable[[TierModel], bool] | None = None,
) -> tuple[EscalationResult, dict[str, Any]]:
    """Run ``ai.gateway.escalation.cascade`` with D3 opt-in gating for hosted tiers."""
    environ = os.environ if env is None else env
    try:
        egress = egress_state if egress_state is not None else gateway_chain.egress_policy_state()
    except Exception:
        egress = {}

    hosted_opt_in = environ.get(HOSTED_ESCALATION_ENV_FLAG) == "true"
    hosted_allowed_by_egress = isinstance(egress, Mapping) and egress.get("hosted_allowed") is True
    allow_hosted = hosted_opt_in and hosted_allowed_by_egress

    hosted_set = set(hosted_model_ids)
    kept: list[TierModel] = []
    excluded: list[str] = []
    for model in registry.list():
        hosted = _is_hosted_model(model, hosted_set, is_hosted)
        if hosted and not allow_hosted:
            excluded.append(model.id)
        else:
            kept.append(model)

    filtered = _clone_registry(kept)
    result = cascade(bar, filtered, host, sampler, verifier, config, env=environ)
    meta = {
        "hosted_opt_in": hosted_opt_in,
        "hosted_allowed_by_egress": hosted_allowed_by_egress,
        "hosted_models_excluded": excluded,
        "escalations": result.escalations,
    }
    return result, meta


__all__ = [
    "HOSTED_ESCALATION_ENV_FLAG",
    "VALID_MODES",
    "EnhancedInferenceConfig",
    "EnhancedResult",
    "build_gateway_sampler",
    "extract_final_answer",
    "inference_config",
    "run_enhanced_answer",
    "run_enhanced_chat",
    "run_tier_escalation",
    "status_dict",
]
