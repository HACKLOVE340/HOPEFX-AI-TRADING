# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Baseline against each technique on HCB, registered first (technique 5).

`run_technique_comparison` follows HCB's own rules and adds one:

1. every (baseline, technique) pair is pre-registered with
   `ai.evals.hcb.preregister` BEFORE any run starts;
2. the baseline runs once, then each technique, over the same items;
3. each pair is compared with `ai.evals.hcb.compare` (paired exact McNemar,
   paired bootstrap, Holm across the registered domains of that pair);
4. and Holm is applied again across the WHOLE family -- every technique times
   every registered domain in this run -- because testing five techniques and
   reporting the best is five chances at a false positive (`family_holm`).

Calls per item are counted at the model, so a technique that spends N calls
is compared with what N calls could buy, not with one.

The result carries `evidence`, a sentence the caller must supply saying what
answered. A run whose answerer is a fake (as in the tests) proves the plumbing
and measures no gain; only a run against a real model, with both arms under
the same sampling settings, is a measurement.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ai.evals.hcb import ComparisonRefused, compare, preregister, run_benchmark
from ai.evals.hcb.runner import ALPHA
from ai.evals.hcb.stats import holm

from .extract import with_extraction
from .formats import _Wrapper, with_scaffold, with_scaffold_sampler
from .verify import best_of_n, default_verifiers, verifier_confusion
from .vote import Sampler, prompt_digest, self_consistency

BASELINE = "baseline"


class CallCounter(_Wrapper):
    """Counts calls to a model callable (answerer or sampler), forwarding `off_host`."""

    def __init__(self, inner: Callable[..., Any]) -> None:
        super().__init__(inner)
        self.calls = 0

    def __call__(self, *args: Any) -> Any:
        self.calls += 1
        return self._inner(*args)


@dataclass
class Technique:
    answer: Callable[[str], Any]
    counter: CallCounter | None = None
    #: Per-item `ItemRecord`s of a multi-sample technique.
    log: list | None = field(default=None)
    #: `(prompt_sha256, Extraction)` pairs of a single-call extracting technique.
    extractions: list | None = field(default=None)


def standard_techniques(model: Callable[[str], Any], sampler: Sampler, *, n: int) -> dict[str, Technique]:
    """The five techniques, each over its own call counter.

    `model` answers one prompt; `sampler(prompt, index)` draws sample `index`.
    For a real model, give both the SAME sampling settings, and let the
    baseline be `model` itself.
    """
    out: dict[str, Technique] = {}
    counter = CallCounter(model)
    out["scaffold"] = Technique(with_scaffold(counter), counter)
    for name, scaffolded in (("extract", False), ("scaffold+extract", True)):
        counter = CallCounter(model)
        extractions: list = []
        inner = with_scaffold(counter) if scaffolded else counter
        out[name] = Technique(with_extraction(inner, log=extractions), counter, extractions=extractions)
    for name, make in (
        (f"self_consistency@{n}", lambda s, log: self_consistency(with_scaffold_sampler(s), n, log=log)),
        (
            f"best_of_n@{n}",
            lambda s, log: best_of_n(with_scaffold_sampler(s), n, verifiers=default_verifiers(), log=log),
        ),
    ):
        counter = CallCounter(sampler)
        log: list = []
        out[name] = Technique(make(counter, log), counter, log)
    return out


def _as_technique(value: Technique | Callable[[str], Any]) -> Technique:
    if isinstance(value, Technique):
        return value
    counter = CallCounter(value)
    return Technique(counter, counter)


def _calls_per_item(technique: Technique, n_items: int) -> float | None:
    return technique.counter.calls / n_items if technique.counter is not None else None


def extraction_tally(technique: Technique, items: Sequence[Any]) -> dict[str, dict[str, int]]:
    """Per domain, how many replies (or samples) were marked, whole, unmarked, ambiguous, invalid.

    This is what splits a FORMAT_MISS under an extracting technique into "the
    model never marked an answer" and "it marked one the format refuses".
    """
    domain_of = {prompt_digest(i.prompt): i.domain for i in items}
    out: dict[str, dict[str, int]] = {}

    def add(sha: str, status: str) -> None:
        domain = domain_of.get(sha)
        if domain is not None:
            row = out.setdefault(domain, {})
            row[status] = row.get(status, 0) + 1

    for sha, got in technique.extractions or ():
        add(sha, got.status)
    for record in technique.log or ():
        for candidate in record.candidates:
            add(record.prompt_sha256, candidate.status)
    return out


def run_technique_comparison(
    items: Sequence[Any],
    baseline: Technique | Callable[[str], Any],
    techniques: Mapping[str, Technique | Callable[[str], Any]],
    *,
    domains: Sequence[str],
    min_effect: float,
    evidence: str,
    label_prefix: str = "inference",
) -> dict[str, Any]:
    """Register every pair, run baseline then techniques, compare, adjust across the family."""
    if not evidence.strip():
        raise ValueError("say what answered: a fake proves plumbing, only a real model measures a gain")
    base = _as_technique(baseline)
    treatments = {name: _as_technique(t) for name, t in techniques.items()}
    base_label = f"{label_prefix}:{BASELINE}"
    registrations = {
        name: preregister(
            hypothesis=f"{name} raises HCB accuracy over the unmodified answerer by at least {min_effect:.2f}",
            metric="accuracy",
            domains=domains,
            min_effect=min_effect,
            baseline_label=base_label,
            treatment_label=f"{label_prefix}:{name}",
            items=items,
        )
        for name in treatments
    }

    base_report = run_benchmark(base.answer, items, label=base_label)
    result: dict[str, Any] = {
        "evidence": evidence,
        "item_set_digest": base_report.item_set_digest,
        "n_items": len(items),
        "baseline": {
            "label": base_label,
            "started_at": base_report.started_at,
            "complete": base_report.complete,
            "summary": base_report.domain_summary(),
            "calls_per_item": _calls_per_item(base, len(items)),
        },
        "techniques": {},
        "reports": {BASELINE: base_report.as_dict()},
    }
    p_family: dict[str, float] = {}
    for name, technique in treatments.items():
        report = run_benchmark(technique.answer, items, label=f"{label_prefix}:{name}")
        row: dict[str, Any] = {
            "registration_digest": registrations[name].digest,
            "summary": report.domain_summary(),
            "calls_per_item": _calls_per_item(technique, len(items)),
        }
        try:
            row["comparison"] = compare(base_report, report, registrations[name])
        except ComparisonRefused as exc:
            row["comparison"] = None
            row["refused"] = str(exc)
        for domain in registrations[name].domains:
            # A refused pair stays in the family at p = 1: dropping it would
            # shrink the family and loosen every other technique's correction.
            stats = (row["comparison"] or {}).get("domains", {}).get(domain)
            p_family[f"{name}/{domain}"] = stats["p_mcnemar"] if stats else 1.0
        if technique.log:
            row["verifier"] = verifier_confusion(technique.log, items)
            row["vote_margins"] = [r.margin for r in technique.log]
        if technique.extractions or technique.log:
            row["extraction"] = extraction_tally(technique, items)
        result["techniques"][name] = row
        result["reports"][name] = report.as_dict()
    family = holm(p_family) if p_family else {}
    for name, row in result["techniques"].items():
        row["family"] = {}
        for domain in registrations[name].domains:
            stats = (row["comparison"] or {}).get("domains", {}).get(domain)
            p = family[f"{name}/{domain}"]
            row["family"][domain] = {
                "p_holm_family": p,
                "significant_family": bool(stats) and p < ALPHA and stats["ci95"][0] > 0,
            }
    result["family_holm"] = family
    result["family"] = "every (technique, registered domain) pair registered in this run; a refused pair counts as p=1"
    result["significance"] = (
        "comparison.domains[*].significant is Holm WITHIN one pair (from ai.evals.hcb.compare); "
        "family[*].significant_family is Holm ACROSS the whole family and is the verdict to report"
    )
    return result


__all__ = [
    "BASELINE",
    "CallCounter",
    "Technique",
    "extraction_tally",
    "run_technique_comparison",
    "standard_techniques",
]
