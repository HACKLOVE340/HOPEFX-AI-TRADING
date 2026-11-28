# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""``scripts/learning_cycle.py`` must schedule the ``rl_policy`` trainer too.

Before this fix the cycle's trainer loop hard-coded ``consumer != "ml_direction"``
and skipped every other discovered trainer with a "not scheduled" note — so
``ml.trainers.loop.NumpyRewardCriticTrainer`` (consumer ``rl_policy``) was
discovered but never fit, never evaluated and never proposed. This mirrors
``ml_direction``: it only PROPOSES a candidate through
``ml.loop.promotion.PromotionDesk`` and never approves or promotes anything.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

import pytest

from ai.learning.outcomes import Bar, OutcomeLedger, OutcomeResolver, StoredDecision, bars_from_series, resolve_all
from ml.trainers.loop import NumpyRewardCriticTrainer, SklearnDirectionTrainer

from scripts import learning_cycle

pytestmark = pytest.mark.unit

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _ledger(n: int = 40, horizon: int = 3) -> OutcomeLedger:
    series = [Bar(T0 + timedelta(days=i), 100 + (i % 7) - (i % 3) * 2) for i in range(n + horizon + 2)]
    decisions = [
        StoredDecision(
            "platform",
            f"direction-{i}",
            "direction",
            "direction",
            "model",
            "XAUUSD",
            T0 + timedelta(days=i),
            timedelta(days=horizon),
            1,
            0.6 if i % 2 == 0 else 0.4,
            {"f": float(i % 5)},
        )
        for i in range(n)
    ]
    ledger = OutcomeLedger()
    resolve_all(
        OutcomeResolver(verifier="v", bars=bars_from_series(series), clock=lambda: T0 + timedelta(days=999)),
        ledger,
        decisions,
    )
    return ledger


def _args(tmp_path, monkeypatch) -> argparse.Namespace:
    monkeypatch.chdir(tmp_path)
    return argparse.Namespace(
        tenant="platform",
        decisions=None,
        bars=None,
        from_capture=False,
        capture_db=str(tmp_path / "capture.sqlite"),
        stages="train",
        component="direction",
        verifier="outcome-resolver",
        proposer="learning-cycle",
        outcomes=str(tmp_path / "outcomes.jsonl"),
        tracker=str(tmp_path / "runs.jsonl"),
        decision_log=str(tmp_path / "decisions.jsonl"),
        workdir=str(tmp_path / "candidates"),
        margin=0.01,
        seed=7,
    )


def _patch_ledger(monkeypatch, ledger: OutcomeLedger) -> None:
    monkeypatch.setattr(learning_cycle, "OutcomeLedger", lambda *a, **k: ledger)


def test_rl_policy_trainer_is_scheduled_and_proposes(tmp_path, monkeypatch):
    ledger = _ledger()
    _patch_ledger(monkeypatch, ledger)
    monkeypatch.setattr(
        learning_cycle,
        "discover_trainers",
        lambda: [SklearnDirectionTrainer("logistic"), NumpyRewardCriticTrainer()],
    )
    summary = learning_cycle.run_cycle(_args(tmp_path, monkeypatch))

    skipped = [n for n in summary["notes"] if "rl_policy" in n and "not scheduled" in n]
    assert skipped == [], f"rl_policy trainer was skipped: {summary['notes']}"
    assert len(summary["proposals"]) == 2, summary
    assert summary["notes"][-1] == "nothing was approved or promoted: a human approver must act"


def test_rl_policy_candidate_is_recorded_like_ml_direction(tmp_path, monkeypatch):
    """Both consumers' candidates land in the same experiment-tracker store."""
    ledger = _ledger()
    _patch_ledger(monkeypatch, ledger)
    monkeypatch.setattr(learning_cycle, "discover_trainers", lambda: [NumpyRewardCriticTrainer()])
    args = _args(tmp_path, monkeypatch)
    summary = learning_cycle.run_cycle(args)

    assert len(summary["proposals"]) == 1, summary
    from ml.experiment_tracker import ExperimentStore

    store = ExperimentStore(args.tracker)
    run = store.get(summary["proposals"][0]["proposal_id"])
    assert run.entrypoint or run.author  # a real recorded run, not a stub
