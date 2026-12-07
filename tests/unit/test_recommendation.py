"""Domain 30: page recommendation. Synthetic seeded events only."""

from __future__ import annotations

import dataclasses
import math
from datetime import UTC, datetime, timedelta

import pytest

from ai.recommend import (
    Interaction,
    Recommender,
    coverage,
    evaluate,
    hit_rate_at_k,
    load_catalogue,
    ndcg_at_k,
    synthetic_events,
    temporal_split,
)

T0 = datetime(2026, 1, 1, tzinfo=UTC)
CAT = load_catalogue()


def _ev(tenant, user, item, day, w=1.0):
    return Interaction(tenant, user, item, T0 + timedelta(days=day), w)


def _tiny_events(tenant="A", pages=("/journal", "/risk-calculator", "/backtest", "/news")):
    """u0..u5 all use journal+risk-calculator; u6 only journal."""
    ev = []
    for i in range(6):
        ev += [_ev(tenant, f"u{i}", pages[0], 1), _ev(tenant, f"u{i}", pages[1], 2)]
    ev.append(_ev(tenant, "u6", pages[0], 3))
    ev.append(_ev(tenant, "u0", pages[2], 4))
    return ev


def _consent(tenant, n=7):
    return {(tenant, f"u{i}") for i in range(n)}


def test_catalogue_is_the_platform_page_catalogue():
    # 65: ai/assistant/platform_pages.json is generated from navConfig. It was 62, then 63;
    # 2026-12-07 added /assistant and /admin/assistant (one assistant page per role,
    # docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md). The count is a snapshot; a page
    # vanishing still fails here.
    assert len(CAT) == 65
    assert "/journal" in CAT and all(k.startswith("/") for k in CAT)
    fields = {f.name for f in dataclasses.fields(next(iter(CAT.values())))}
    assert fields == {"item_id", "label", "group", "access", "description"}
    assert not fields & {"symbol", "instrument", "price", "size", "side", "quantity"}


def test_reasons_and_scores_present():
    rec = Recommender(CAT).fit(_tiny_events(), _consent("A"), train_ranker=False)
    out = rec.recommend("A", "u6", k=3)
    assert out and out[0].item_id == "/risk-calculator"
    for r in out:
        assert r.reason and isinstance(r.score, float) and r.score > 0
        assert r.source in {"cooccurrence", "group_affinity", "popularity"}
    assert out[0].reason == "people who used Trade Journal also used Risk Calculator"
    # a user already holding the item is never offered it back
    assert "/journal" not in {r.item_id for r in out}


def test_every_recommendation_comes_with_a_reason_on_synthetic_data():
    ev, consent = synthetic_events(seed=3, users_per_tenant=40)
    rec = Recommender(CAT).fit(ev, consent)
    for tenant, user in sorted(consent)[:25]:
        for r in rec.recommend(tenant, user, 5):
            assert r.reason and math.isfinite(r.score) and r.item_id in CAT


def test_tenant_isolation_no_cross_tenant_cooccurrence():
    a = _tiny_events("A", pages=("/journal", "/risk-calculator", "/backtest", "/news"))
    b = _tiny_events("B", pages=("/watchlist", "/alerts", "/calendar", "/news"))
    rec = Recommender(CAT).fit(a + b, _consent("A") | _consent("B"), train_ranker=False)
    a_pages = {"/journal", "/risk-calculator", "/backtest"}
    b_pages = {"/watchlist", "/alerts", "/calendar"}
    for r in rec.recommend("A", "u6", 10) + rec.recommend("A", "u1", 10):
        assert r.item_id in a_pages
        assert "Watchlist" not in r.reason and "Alerts" not in r.reason
    for r in rec.recommend("B", "u6", 10) + rec.recommend("B", "u1", 10):
        assert r.item_id in b_pages
        assert "Journal" not in r.reason and "Risk Calculator" not in r.reason
    assert rec.recommend("C", "u1", 5) == []


def test_same_user_id_in_two_tenants_is_two_people():
    ev = _tiny_events("A") + [_ev("B", "u6", "/news", 1)]
    consent = _consent("A") | {("B", "u6")}
    rec = Recommender(CAT).fit(ev, consent, train_ranker=False)
    assert all(r.item_id != "/risk-calculator" for r in rec.recommend("B", "u6", 10))


def test_consent_fallback_is_popularity_only_and_unused_for_learning():
    ev = _tiny_events("A")
    # u6 has history but has NOT consented
    consent = _consent("A", n=6)
    rec = Recommender(CAT).fit(ev, consent, train_ranker=False)
    out = rec.recommend("A", "u6", 5)
    assert out and {r.source for r in out} == {"popularity"}
    assert all("popular" in r.reason for r in out)
    assert rec.dropped_no_consent == 1  # u6's single event

    # the non-consenting user's events leave no trace in what others see
    with_u6 = Recommender(CAT).fit(ev, consent, train_ranker=False)
    without_u6 = Recommender(CAT).fit([e for e in ev if e.user_id != "u6"], consent, train_ranker=False)
    assert with_u6.recommend("A", "u1", 5) == without_u6.recommend("A", "u1", 5)
    # an unknown user and a non-consenting user get the same popularity list
    assert [r.item_id for r in out] == [r.item_id for r in rec.recommend("A", "nobody", 5)]


def test_no_trade_or_instrument_items_can_be_recommended():
    junk = [
        _ev("A", "u0", "XAUUSD", 1),
        _ev("A", "u0", "BUY XAUUSD 0.5", 2),
        _ev("A", "u1", "/api/orders", 2),
    ]
    rec = Recommender(CAT).fit(_tiny_events() + junk, _consent("A"), train_ranker=False)
    assert rec.dropped_unknown_item == 3
    allowed = {k for k, it in CAT.items() if it.access == "user"}
    for u in range(7):
        for r in rec.recommend("A", f"u{u}", 20):
            assert r.item_id in allowed  # a catalogue page, and not an admin/superadmin one
            assert r.item_id in CAT


def test_admin_pages_not_recommended_by_default():
    admin = next(k for k, it in CAT.items() if it.access == "admin")
    ev = _tiny_events() + [_ev("A", f"u{i}", admin, 5) for i in range(6)]
    rec = Recommender(CAT).fit(ev, _consent("A"), train_ranker=False)
    assert all(r.item_id != admin for u in range(7) for r in rec.recommend("A", f"u{u}", 30))
    adm = Recommender(CAT, allowed_access=("user", "admin")).fit(ev, _consent("A"), train_ranker=False)
    assert any(r.item_id == admin for r in adm.recommend("A", "u6", 30))


def test_bad_weight_is_rejected():
    with pytest.raises(ValueError):
        Recommender(CAT).fit([_ev("A", "u0", "/journal", 1, w=float("nan"))], _consent("A"))
    with pytest.raises(ValueError):
        Recommender(CAT).fit([_ev("A", "u0", "/journal", 1, w=-1.0)], _consent("A"))


def test_time_decay_prefers_recent_cooccurrence():
    old = [_ev("A", f"o{i}", p, 0) for i in range(5) for p in ("/journal", "/news")]
    new = [_ev("A", f"n{i}", p, 100) for i in range(5) for p in ("/journal", "/alerts")]
    seeker = [_ev("A", "s", "/journal", 100)]
    consent = {("A", f"o{i}") for i in range(5)} | {("A", f"n{i}") for i in range(5)} | {("A", "s")}
    rec = Recommender(CAT, half_life_days=7).fit(old + new + seeker, consent, train_ranker=False)
    top = rec.recommend("A", "s", 1)[0]
    assert top.item_id == "/alerts"


# ---- offline evaluation ----------------------------------------------------


def test_metrics_hand_checked_on_tiny_case():
    ranked = [["a", "b", "c"], ["x", "y", "z"]]
    rel = [{"b"}, {"q"}]
    assert hit_rate_at_k(ranked, rel, 2) == pytest.approx(0.5)
    assert hit_rate_at_k(ranked, rel, 1) == pytest.approx(0.0)
    # user 1: relevant at rank 2 -> 1/log2(3); ideal DCG = 1; user 2: 0
    assert ndcg_at_k(ranked, rel, 2) == pytest.approx(0.5 / math.log2(3))
    # two relevant, ranks 1 and 3, k=3: DCG = 1 + 1/log2(4) = 1.5; IDCG = 1 + 1/log2(3)
    assert ndcg_at_k([["a", "b", "c"]], [{"a", "c"}], 3) == pytest.approx(1.5 / (1 + 1 / math.log2(3)))
    assert ndcg_at_k([["a", "b"]], [{"a"}], 2) == pytest.approx(1.0)  # perfect
    assert coverage([["a", "b"], ["b", "c"]], 4, 2) == pytest.approx(0.75)
    assert coverage([["a", "b", "c"]], 4, 1) == pytest.approx(0.25)  # only top-k counts
    assert hit_rate_at_k([], [], 3) == 0.0


def test_temporal_split_has_no_leakage():
    ev, _ = synthetic_events(seed=2, users_per_tenant=20)
    t = T0 + timedelta(days=40)
    train, test = temporal_split(ev, t)
    assert len(train) + len(test) == len(ev) and train and test
    assert max(e.ts for e in train) < t.timestamp() <= min(e.ts for e in test)


def test_fit_refuses_future_events_and_ignores_test_period():
    ev, consent = synthetic_events(seed=2, users_per_tenant=30)
    t = T0 + timedelta(days=40)
    train, test = temporal_split(ev, t)
    with pytest.raises(ValueError):
        Recommender(CAT).fit(ev, consent, as_of=t)  # includes future events
    base = Recommender(CAT, seed=1).fit(train, consent, as_of=t)
    # Scrambling the test period cannot change anything the model learned.
    shuffled = [dataclasses.replace(e, item_id="/journal") for e in test]
    again = Recommender(CAT, seed=1).fit(temporal_split(train + shuffled, t)[0], consent, as_of=t)
    for tenant, user in sorted(consent)[:15]:
        assert base.recommend(tenant, user, 5) == again.recommend(tenant, user, 5)


def test_evaluation_is_deterministic_and_reports_both_arms():
    ev, consent = synthetic_events(seed=0)
    t = T0 + timedelta(days=45)
    r1 = evaluate(ev, consent, t, k=5)
    r2 = evaluate(ev, consent, t, k=5)
    assert r1 == r2
    assert r1.n_users > 50 and r1.ranker_trained
    for v in (
        r1.model_hit_rate,
        r1.model_ndcg,
        r1.model_coverage,
        r1.baseline_hit_rate,
        r1.baseline_ndcg,
        r1.baseline_coverage,
    ):
        assert 0.0 <= v <= 1.0
    # The synthetic users are built around page clusters, so cluster-aware
    # co-occurrence should beat a global-popularity list. This checks the
    # machinery works; it is NOT evidence about real users.
    assert r1.model_hit_rate > r1.baseline_hit_rate
    assert r1.model_ndcg > r1.baseline_ndcg
    assert r1.model_coverage > r1.baseline_coverage
