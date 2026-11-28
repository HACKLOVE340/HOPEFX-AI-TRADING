# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Run the eval suite and file the report the promotion gate reads.

This is the seam that had no filler. `api/safe_agent_platform.set_eval_report`
had zero callers, so `_EVAL_REPORT` was always None and the gate always refused
`no_eval_report`. Fail-closed is the right direction, and it meant canary
promotion was not gated but impossible — a gate that can only say no is a wall.

**Nothing calls this automatically.** Every case is a paid model call through
the gateway, so an eval run is triggered explicitly by an operator and bounded
by the same budget ceiling and velocity brake as any other call. A startup that
quietly spends money is hard to notice and harder to stop.

Answers are compared case-insensitively after trimming. Exact-match scoring is
what makes the cases unambiguous, but punishing a model for replying " Gold\\n"
would measure whitespace.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from .cases import DEFAULT_CASES, REQUIRED_CASE_IDS
from .suite import EvalCase, SuiteReport, case_set_hash, run_suite

logger = logging.getLogger(__name__)

#: Eval prompts are short and the answers are one word.
EVAL_ROLE = "fast"
EVAL_OPERATOR = "eval-runner"


def _build_client() -> Any:
    """One gateway client, wired to whatever vendors this deployment can reach.

    `GatewayClient()` with no arguments has an EMPTY provider map — it does not
    discover anything — so it can reach no vendor at all. The endpoint that
    submits a generation builds providers explicitly, and so must this.
    """
    from ai.gateway.adapters import build_providers
    from ai.gateway.client import GatewayClient

    return GatewayClient(build_providers())


def _gateway_ask(case: EvalCase, *, client: Any = None, observed: dict[str, Any] | None = None) -> str:
    """Ask the model chain, through the gateway like every other model call.

    This function had never been executed. Every test in `test_eval_runner.py`
    injects `ask=`, so the production path was covered by nothing, and it did
    not work: it called `GatewayClient.complete`, which does not exist — the
    class exposes `call_sync` — and passed `operator=` to `ModelRequest`, which
    has no such field. `run_suite` marks a raising case FAILED rather than
    aborting, which is right, and which meant six exceptions presented
    themselves as a 0.00 score about the MODEL. The promotion gate then refused
    `score_below_bar` for a reason that had nothing to do with any model.

    A budget refusal or an unreachable vendor still raises here, and is still
    scored as a failed case. That is deliberate: a model this deployment cannot
    afford to ask is not a model it can promote on.
    """
    from ai.gateway import budget
    from ai.gateway.client import ModelRequest

    gateway = client if client is not None else _build_client()
    # The eval call-budget lane (ADR 0064 item 4): used only when the owner
    # configured it; otherwise the session changes nothing and the ordinary
    # per-operator limits meter these calls exactly as before.
    with budget.eval_lane_session():
        response = gateway.call_sync(
            ModelRequest(prompt=case.prompt, role=EVAL_ROLE),
            # Eval spend is a system cost with its own line in the audit trail, not
            # a charge against whichever operator happened to click Run.
            operator=EVAL_OPERATOR,
        )
    if observed is not None:
        # The report names the model that actually answered and every leg the
        # gateway tried, in order. Without this a score says nothing about which
        # vendor produced it, so a run against A could promote B.
        observed["served_model"] = getattr(response, "model", None) or observed.get("served_model")
        attempts = getattr(response, "attempts", None) or ()
        chain: list[str] = []
        for attempt in attempts:
            if isinstance(attempt, dict):
                chain.append(str(attempt.get("provider") or attempt.get("model") or "unknown"))
            else:
                chain.append(str(attempt))
        if chain:
            observed["provider_chain"] = tuple(chain)
    return str(getattr(response, "text", "") or "")


def _normalise(answer: str) -> str:
    return str(answer).strip().strip(".").lower()


def _default_cases() -> list[EvalCase]:
    """The committed suite exactly as `run_default_suite` runs it.

    One function, because the case-set hash a promotion gate compares against has
    to be computed from the same list that produced the score. Two builders would
    diverge the first time a case was reworded, and the gate would then refuse
    every report as `case_set_mismatch` while the suite looked unchanged.
    """
    return [EvalCase(id=c.id, prompt=c.prompt, expect=_normalise(c.expect), required=c.required) for c in DEFAULT_CASES]


def default_case_set_hash() -> str:
    """Identity of the committed suite, for a gate that must compare one."""
    return case_set_hash(_default_cases())


def default_case_count() -> int:
    """How many samples a complete run of the committed suite produces."""
    return len(_default_cases())


def run_default_suite(
    *,
    ask: Callable[[EvalCase], str] | None = None,
    candidate: str | None = None,
    artifact_digest: str | None = None,
) -> SuiteReport:
    """Run the committed suite. Returns the report; files nothing.

    `candidate` names what the score is evidence about. Passing it is what makes
    the report promotable: the gate refuses an expected candidate against a
    report that names nobody, and no caller can name one on the caller's behalf.
    """
    observed: dict[str, Any] = {"served_model": None, "provider_chain": ()}
    if ask is not None:
        asker = ask
    else:
        # One client for the whole suite rather than one per case: building it
        # reads the environment for every vendor, and six identical rebuilds
        # per run is work for nothing.
        gateway = _build_client()

        def asker(case: EvalCase) -> str:
            return _gateway_ask(case, client=gateway, observed=observed)

    def runner(case: EvalCase) -> str:
        # Normalise both sides here rather than in the suite: `run_suite`
        # compares exactly, which is what makes it usable for suites where
        # case matters. This suite's answers are single words.
        return _normalise(asker(case))

    report = run_suite(_default_cases(), runner=runner)
    if report.provenance is not None:
        report = report.with_provenance(
            replace(
                report.provenance,
                served_model=observed["served_model"],
                provider_chain=tuple(observed["provider_chain"]),
                candidate=candidate,
                artifact_digest=artifact_digest,
            )
        )
    logger.info(
        "ai.evals: suite scored %.2f (%d/%d), failed=%s",
        report.score,
        report.passed,
        report.total,
        list(report.failed_case_ids) or "none",
    )
    return report


def run_and_publish(
    *,
    ask: Callable[[EvalCase], str] | None = None,
    candidate: str | None = None,
    artifact_digest: str | None = None,
) -> SuiteReport:
    """Run the suite and file the report for the promotion gate.

    A failing report is published too. Withholding a bad score would leave the
    gate reading a stale passing one, which is fail-OPEN wearing fail-closed's
    clothes — the gate is meant to see the evidence, not only the good news.
    """
    report = run_default_suite(ask=ask, candidate=candidate, artifact_digest=artifact_digest)
    from api.safe_agent_platform import set_eval_report

    set_eval_report(report)
    return report


def required_case_ids() -> tuple[str, ...]:
    return REQUIRED_CASE_IDS


__all__ = ["EVAL_OPERATOR", "EVAL_ROLE", "required_case_ids", "run_and_publish", "run_default_suite"]
