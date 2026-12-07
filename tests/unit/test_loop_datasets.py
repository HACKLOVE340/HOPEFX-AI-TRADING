"""WP-3: per-consumer datasets — purged chronological split, hashes, peers as features."""

from datetime import datetime, timedelta, timezone

import pytest

from ai.learning.outcomes import Bar, OutcomeLedger, OutcomeResolver, StoredDecision, bars_from_series, resolve_all
from ml.loop.datasets import (
    AssistantFeedback,
    DatasetError,
    build_assistant_pairs,
    build_direction_dataset,
    build_ensemble_dataset,
    build_rl_dataset,
)

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def outcomes(n=40, horizon=3):
    series = [Bar(T0 + timedelta(days=i), 100 + (i % 7) - (i % 3)) for i in range(n + horizon + 2)]
    decisions = []
    for i in range(n):
        at = T0 + timedelta(days=i)
        for name, p in (("ml", 0.6), ("rl", 0.4)):
            decisions.append(
                StoredDecision(
                    "t1",
                    f"{name}-{i}",
                    name,
                    name,
                    "model",
                    "XAUUSD",
                    at,
                    timedelta(days=horizon),
                    1,
                    p,
                    {"f": float(i % 5)},
                )
            )
    ledger = OutcomeLedger()
    resolve_all(
        OutcomeResolver(verifier="v", bars=bars_from_series(series), clock=lambda: T0 + timedelta(days=999)),
        ledger,
        decisions,
    )
    return ledger.labelled("t1")


def test_direction_split_is_purged_and_hash_bound():
    ds = build_direction_dataset(outcomes(), tenant_id="t1", component="ml", embargo=timedelta(days=1))
    assert ds.overlap() == [] and ds.purged > 0
    first = min(r.decided_at for r in ds.holdout)
    assert all(r.available_at < first - timedelta(days=1) for r in ds.train)
    assert len(ds.train_sha256) == 64 and ds.manifest()["sha256"] == ds.sha256


def test_peer_outputs_are_features():
    ds = build_direction_dataset(outcomes(), tenant_id="t1", component="ml")
    assert "peer:rl" in ds.feature_names and "peer:ml" not in ds.feature_names


def test_tampering_with_a_split_is_detected():
    ds = build_direction_dataset(outcomes(), tenant_id="t1", component="ml")
    leaked = type(ds)(**{**ds.__dict__, "train": ds.train + ds.holdout[:1]})
    assert leaked.overlap()


def test_rl_and_ensemble_and_tenant_scope():
    rl = build_rl_dataset(outcomes(), tenant_id="t1", component="rl", cost=0.001)
    assert rl.consumer == "rl_policy" and rl.overlap() == []
    ens = build_ensemble_dataset(outcomes(), tenant_id="t1")
    assert set(ens.feature_names) == {"ml", "rl"}
    with pytest.raises(DatasetError):
        build_direction_dataset(outcomes(), tenant_id="other", component="ml")


def test_assistant_pairs_refuse_self_judged_feedback():
    fb = [AssistantFeedback("t1", f"q{i}", "a", "b", "assistant", "human", T0 + timedelta(hours=i)) for i in range(6)]
    assert build_assistant_pairs(fb, tenant_id="t1").overlap() == []
    with pytest.raises(DatasetError, match="own producer"):
        build_assistant_pairs(
            fb + [AssistantFeedback("t1", "x", "a", "b", "assistant", "assistant", T0)], tenant_id="t1"
        )
