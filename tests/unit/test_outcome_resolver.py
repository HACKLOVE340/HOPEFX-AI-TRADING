"""WP-2: outcome resolver — no look-ahead, verifier != producer, idempotent, tenant-scoped."""

from datetime import datetime, timedelta, timezone

import pytest

from ai.learning.outcomes import (
    Bar,
    OutcomeError,
    OutcomeLedger,
    OutcomeResolver,
    Pending,
    StoredDecision,
    bars_from_series,
    resolve_all,
)

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def bars(closes, start=T0):
    return [Bar(start + timedelta(days=i), c) for i, c in enumerate(closes)]


def dec(tenant="t1", did="d1", at=T0, producer="model-a", direction=1, horizon=3):
    return StoredDecision(
        tenant, did, producer, "model-a", "model", "XAUUSD", at, timedelta(days=horizon), direction, 0.6
    )


def resolver(series, now, verifier="verifier"):
    return OutcomeResolver(verifier=verifier, bars=bars_from_series(series), clock=lambda: now)


def test_no_label_before_horizon():
    r = resolver(bars([100, 101, 102, 103, 104]), T0 + timedelta(days=2))
    assert isinstance(r.resolve(dec()), Pending)


def test_labels_after_horizon_using_only_bars_after_decision():
    out = resolver(bars([100, 101, 102, 103, 104]), T0 + timedelta(days=10)).resolve(dec())
    assert out.entry_ts > out.decided_at and out.exit_ts <= out.horizon_end
    assert (out.entry_price, out.exit_price, out.label, out.correct) == (101, 103, "up", True)


def test_future_bar_beyond_horizon_cannot_change_label():
    base = bars([100, 101, 102, 103])
    a = resolver(base + [Bar(T0 + timedelta(days=4), 1.0)], T0 + timedelta(days=10)).resolve(dec())
    b = resolver(base + [Bar(T0 + timedelta(days=4), 9999.0)], T0 + timedelta(days=10)).resolve(dec())
    assert a.record_sha256 == b.record_sha256 and a.label == "up"


def test_bar_at_or_before_decision_is_never_used():
    leaky = lambda s, a, b: bars([1.0, 101, 102, 103, 5000.0])  # noqa: E731 - source ignores the window
    r = OutcomeResolver(verifier="v", bars=leaky, clock=lambda: T0 + timedelta(days=9))
    out = r.resolve(dec())
    assert out.entry_price == 101  # the 1.0 bar at decided_at was ignored
    assert out.exit_price == 103  # the 5000 bar after the horizon was ignored


def test_verifier_must_differ_from_producer():
    with pytest.raises(OutcomeError, match="verifier"):
        resolver(bars([100, 101, 102, 103]), T0 + timedelta(days=9), verifier="Model-A").resolve(dec())


def test_idempotent_and_refuses_relabel():
    ledger = OutcomeLedger()
    out = resolver(bars([100, 101, 102, 103]), T0 + timedelta(days=9)).resolve(dec())
    assert ledger.record(out) is ledger.record(out)
    other = resolver(bars([100, 101, 102, 90]), T0 + timedelta(days=9)).resolve(dec())
    with pytest.raises(OutcomeError, match="relabel"):
        ledger.record(other)


def test_tenant_scoped(tmp_path):
    ledger = OutcomeLedger(tmp_path / "o.jsonl")
    r = resolver(bars([100, 101, 102, 103]), T0 + timedelta(days=9))
    rep = resolve_all(r, ledger, [dec("t1", "a"), dec("t2", "b"), dec("t1", "c", producer="verifier")])
    assert len(rep.resolved) == 2 and len(rep.refused) == 1
    assert [o.decision_id for o in ledger.labelled("t1")] == ["a"]
    assert [o.decision_id for o in OutcomeLedger(tmp_path / "o.jsonl").labelled("t2")] == ["b"]
