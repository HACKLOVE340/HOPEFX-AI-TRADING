# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Score any `answer(question) -> str`, and compare two runs honestly.

* `run_benchmark` scores a callable on a list of items. A raise from the
  answerer is ANSWERER_ERROR, not a wrong answer: it is excluded from accuracy
  and marks the run incomplete, so an unreachable model cannot pose as a weak
  one. Cost per item is reported only when a meter supplies it (otherwise
  `None`, read as UNMEASURED), never as 0.0.
* `preregister` writes the hypothesis, metric, domains and minimum effect
  BEFORE a run; `compare` refuses a registration made after either run, and
  refuses two reports that are not over the same items.
* `gateway_answerer` asks the deployment's model chain through the gateway, as
  the eval runner, inside the eval budget lane. It is marked off-host when any
  leg of the chain is a hosted vendor, and `run_benchmark` refuses to send
  sealed items to an off-host answerer.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from .items import HCB_VERSION, SEALED, Item, canary_leaked, item_set_digest
from .scorers import ANSWERER_ERROR, CORRECT, OUTCOMES, Outcome, score
from .stats import holm, mcnemar_exact, min_items_for_effect, paired_bootstrap

_REPO = pathlib.Path(__file__).resolve().parents[3]
REGISTRATION_ENV = "HCB_REGISTRATION_FILE"
_DEFAULT_REGISTRATION_FILE = _REPO / "data" / "lineage" / "evals" / "hcb_registrations.jsonl"

UNMEASURED = "UNMEASURED"

#: Family-wise significance level after Holm adjustment.
ALPHA = 0.05


class ComparisonRefused(ValueError):
    """Two reports cannot be compared, and the reason says why."""


class SealedItemsRefused(PermissionError):
    """Sealed items may not be sent to an answerer that leaves the host."""


@dataclass(frozen=True)
class ItemResult:
    id: str
    domain: str
    outcome: str
    detail: str
    latency_s: float
    cost_usd: float | None
    canary_leaked: bool

    @property
    def correct(self) -> bool:
        return self.outcome == CORRECT


@dataclass(frozen=True)
class BenchmarkReport:
    version: str
    split: str
    item_set_digest: str
    label: str
    started_at: str
    finished_at: str
    results: tuple[ItemResult, ...]
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        return not any(r.outcome == ANSWERER_ERROR for r in self.results)

    def domain_summary(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for domain in sorted({r.domain for r in self.results}):
            rows = [r for r in self.results if r.domain == domain]
            scored = [r for r in rows if r.outcome != ANSWERER_ERROR]
            counts = {o: sum(1 for r in rows if r.outcome == o) for o in OUTCOMES}
            costs = [r.cost_usd for r in rows]
            out[domain] = {
                "n": len(rows),
                "scored": len(scored),
                "correct": counts[CORRECT],
                "accuracy": (counts[CORRECT] / len(scored)) if scored else None,
                "outcomes": counts,
                "cost_per_item_usd": (sum(costs) / len(costs)) if costs and None not in costs else UNMEASURED,
                "mean_latency_s": sum(r.latency_s for r in rows) / len(rows),
                "canary_leaks": sum(1 for r in rows if r.canary_leaked),
            }
        return out

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "split": self.split,
            "item_set_digest": self.item_set_digest,
            "label": self.label,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "complete": self.complete,
            "domains": self.domain_summary(),
            "meta": self.meta,
            "results": [asdict(r) for r in self.results],
        }


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _text_and_cost(response: Any) -> tuple[str, float | None]:
    if isinstance(response, str):
        return response, None
    text = str(getattr(response, "text", "") or "")
    cost = getattr(response, "cost_usd", None)
    return text, (float(cost) if isinstance(cost, int | float) else None)


def run_benchmark(
    answer: Callable[[str], Any],
    items: Sequence[Item],
    *,
    label: str,
    meter: Callable[[], float] | None = None,
) -> BenchmarkReport:
    """Score `answer` on `items`, sequentially (the eval lane is per-context).

    `answer` may return a `str` or an object with `.text` (and optionally
    `.cost_usd`). `meter`, when given, is read before and after each call and
    its difference is that item's cost.
    """
    if not items:
        raise ValueError("no items to run")
    splits = {i.split for i in items}
    if len(splits) != 1:
        raise ValueError("a run covers exactly one split")
    split = splits.pop()
    if split == SEALED and getattr(answer, "off_host", True) is not False:
        raise SealedItemsRefused("sealed items run only on an answerer that declares off_host=False (local inference)")
    started = _now()
    results: list[ItemResult] = []
    for item in items:
        before = meter() if meter is not None else None
        t0 = time.perf_counter()
        try:
            response = answer(item.prompt)
        except Exception as exc:  # an answerer failure is not a wrong answer
            results.append(
                ItemResult(
                    item.id, item.domain, ANSWERER_ERROR, type(exc).__name__, time.perf_counter() - t0, None, False
                )
            )
            continue
        latency = time.perf_counter() - t0
        text, cost = _text_and_cost(response)
        if meter is not None and before is not None:
            cost = float(meter() - before)
        outcome: Outcome = score(item, text)
        results.append(
            ItemResult(item.id, item.domain, outcome.status, outcome.detail, latency, cost, canary_leaked(text))
        )
    return BenchmarkReport(
        version=HCB_VERSION,
        split=split,
        item_set_digest=item_set_digest(items),
        label=label,
        started_at=started,
        finished_at=_now(),
        results=tuple(results),
        meta={"off_host": getattr(answer, "off_host", None)},
    )


# ── pre-registration ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Registration:
    hypothesis: str
    metric: str
    domains: tuple[str, ...]
    min_effect: float
    baseline_label: str
    treatment_label: str
    item_set_digest: str
    registered_at: str

    @property
    def digest(self) -> str:
        blob = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode()).hexdigest()


def _registration_path() -> pathlib.Path:
    configured = os.getenv(REGISTRATION_ENV, "").strip()
    return pathlib.Path(configured) if configured else _DEFAULT_REGISTRATION_FILE


def preregister(
    *,
    hypothesis: str,
    metric: str,
    domains: Sequence[str],
    min_effect: float,
    baseline_label: str,
    treatment_label: str,
    items: Sequence[Item],
) -> Registration:
    """Record the comparison before running it (append-only JSONL)."""
    if metric != "accuracy":
        raise ValueError(f"{HCB_VERSION} pre-registers accuracy only")
    if not hypothesis.strip() or not 0 < min_effect < 1:
        raise ValueError("a registration needs a hypothesis and 0 < min_effect < 1")
    registration = Registration(
        hypothesis=hypothesis.strip(),
        metric=metric,
        domains=tuple(sorted(domains)),
        min_effect=float(min_effect),
        baseline_label=baseline_label,
        treatment_label=treatment_label,
        item_set_digest=item_set_digest(items),
        registered_at=_now(),
    )
    path = _registration_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({**asdict(registration), "digest": registration.digest}) + "\n")
    return registration


# ── comparison ───────────────────────────────────────────────────────────────


def compare(baseline: BenchmarkReport, treatment: BenchmarkReport, registration: Registration) -> dict[str, Any]:
    """Paired comparison per registered domain, Holm-adjusted across them."""
    for name in ("version", "split", "item_set_digest"):
        if getattr(baseline, name) != getattr(treatment, name):
            raise ComparisonRefused(f"reports differ in {name}")
    if registration.item_set_digest != baseline.item_set_digest:
        raise ComparisonRefused("registration is for a different item set")
    if (baseline.label, treatment.label) != (registration.baseline_label, registration.treatment_label):
        raise ComparisonRefused("report labels do not match the registration")
    if registration.registered_at >= min(baseline.started_at, treatment.started_at):
        raise ComparisonRefused("registered after a run started; a metric chosen afterwards is not evidence")
    if not (baseline.complete and treatment.complete):
        raise ComparisonRefused("a run is incomplete (answerer errors); its score is not a measurement")
    by_id_a = {r.id: r for r in baseline.results}
    by_id_b = {r.id: r for r in treatment.results}
    if set(by_id_a) != set(by_id_b):
        raise ComparisonRefused("reports cover different item ids")

    domains: dict[str, dict[str, Any]] = {}
    p_values: dict[str, float] = {}
    for domain in registration.domains:
        ids = sorted(i for i, r in by_id_a.items() if r.domain == domain)
        if not ids:
            raise ComparisonRefused(f"no items in registered domain {domain!r}")
        a = [by_id_a[i].correct for i in ids]
        b = [by_id_b[i].correct for i in ids]
        only_a = sum(1 for x, y in zip(a, b, strict=True) if x and not y)
        only_b = sum(1 for x, y in zip(a, b, strict=True) if y and not x)
        mean, low, high = paired_bootstrap(a, b)
        p = mcnemar_exact(only_a, only_b)
        p_values[domain] = p
        domains[domain] = {
            "n": len(ids),
            "baseline_accuracy": sum(a) / len(a),
            "treatment_accuracy": sum(b) / len(b),
            "delta": mean,
            "ci95": (low, high),
            "discordant": {"baseline_only": only_a, "treatment_only": only_b},
            "p_mcnemar": p,
        }
    adjusted = holm(p_values)
    for domain, row in domains.items():
        row["p_holm"] = adjusted[domain]
        row["significant"] = adjusted[domain] < ALPHA and row["ci95"][0] > 0
        row["meets_min_effect"] = row["delta"] >= registration.min_effect
        # What this sample can detect at all, at 20% discordance.
        row["detectable_effect_n"] = _detectable(row["n"])
    return {"registration_digest": registration.digest, "domains": domains}


def _detectable(n: int) -> float | None:
    """Smallest 5-point-step effect whose required n (at 20% discordance) fits in `n`."""
    for effect in (0.05, 0.10, 0.15):
        if min_items_for_effect(effect, 0.20) <= n:
            return effect
    return None


# ── the gateway answerer ────────────────────────────────────────────────────


def gateway_answerer(role: str = "fast", *, client: Any = None) -> Callable[[str], Any]:
    """Ask the deployment's chain, as the eval runner, inside the eval lane."""
    from ai.evals.runner import EVAL_OPERATOR, _build_client
    from ai.gateway import budget
    from ai.gateway.adapters import FREE_PROVIDERS
    from ai.gateway.chain import _sovereign_local_endpoint, resolve_chain
    from ai.gateway.client import ModelRequest

    gateway = client if client is not None else _build_client()
    legs = resolve_chain(role)

    def ask(prompt: str) -> Any:
        with budget.eval_lane_session():
            return gateway.call_sync(ModelRequest(prompt=prompt, role=role), operator=EVAL_OPERATOR)

    # Off-host unless every leg is local AND the local endpoint is loopback or
    # an operator-approved deployment host (an arbitrary OLLAMA_BASE_URL can
    # point at someone else's server).
    ask.off_host = (  # type: ignore[attr-defined]
        not legs or any(leg.provider not in FREE_PROVIDERS for leg in legs) or not _sovereign_local_endpoint()
    )
    return ask


__all__ = [
    "UNMEASURED",
    "BenchmarkReport",
    "ComparisonRefused",
    "ItemResult",
    "Registration",
    "SealedItemsRefused",
    "compare",
    "gateway_answerer",
    "preregister",
    "run_benchmark",
]
