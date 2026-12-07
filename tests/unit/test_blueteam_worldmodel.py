"""§IX–X — Blue-team defence and world model tests."""

from __future__ import annotations

import time

import pytest

from ai.core.world_model import BeliefKind, Freshness, WorldModel
from ai.security.blueteam import (
    BlueTeam,
    ControlCategory,
    ControlStatus,
    RemediationState,
)


class TestAttackSurface:
    def test_register_surface(self):
        bt = BlueTeam()
        e = bt.register_surface("POST /orders", "endpoint", requires_auth=True)
        assert e.entry_id.startswith("surface_")
        assert len(bt.surface_entries()) == 1

    def test_risk_score_exposed_unauthed(self):
        bt = BlueTeam()
        e = bt.register_surface("x", "endpoint", exposed=True, requires_auth=False)
        assert e.risk_score == 0.9

    def test_risk_score_not_exposed(self):
        bt = BlueTeam()
        e = bt.register_surface("x", "endpoint", exposed=False)
        assert e.risk_score == 0.1

    def test_high_risk_surface_filter(self):
        bt = BlueTeam()
        bt.register_surface("open", "endpoint", exposed=True, requires_auth=False)
        bt.register_surface("safe", "endpoint", exposed=False)
        assert len(bt.high_risk_surface()) == 1


class TestControlAssessment:
    def test_assess_control(self):
        bt = BlueTeam()
        c = bt.assess_control(ControlCategory.AUTHENTICATION, "JWT auth",
                              ControlStatus.PRESENT, 0.9)
        assert c.control_id.startswith("ctrl_")
        assert c.effectiveness == 0.9

    def test_effectiveness_clamped(self):
        bt = BlueTeam()
        assert bt.assess_control(ControlCategory.SECRETS, "x",
                                 ControlStatus.PRESENT, 5.0).effectiveness == 1.0
        assert bt.assess_control(ControlCategory.SECRETS, "y",
                                 ControlStatus.ABSENT, -1.0).effectiveness == 0.0

    def test_absent_controls(self):
        bt = BlueTeam()
        bt.assess_control(ControlCategory.RATE_LIMITING, "limits", ControlStatus.ABSENT, 0.0)
        bt.assess_control(ControlCategory.AUTHENTICATION, "auth", ControlStatus.PRESENT, 0.9)
        assert len(bt.absent_controls()) == 1

    def test_weak_controls(self):
        bt = BlueTeam()
        bt.assess_control(ControlCategory.AUDIT_LOGGING, "logs", ControlStatus.PARTIAL, 0.3)
        bt.assess_control(ControlCategory.AUTHENTICATION, "auth", ControlStatus.PRESENT, 0.95)
        weak = bt.weak_controls(0.6)
        assert len(weak) == 1
        assert weak[0].name == "logs"

    def test_controls_by_category(self):
        bt = BlueTeam()
        bt.assess_control(ControlCategory.NETWORK, "tls", ControlStatus.PRESENT, 0.9)
        bt.assess_control(ControlCategory.NETWORK, "seg", ControlStatus.PRESENT, 0.8)
        bt.assess_control(ControlCategory.SECRETS, "vault", ControlStatus.PRESENT, 0.9)
        assert len(bt.controls_by_category(ControlCategory.NETWORK)) == 2

    def test_coverage_report(self):
        bt = BlueTeam()
        bt.assess_control(ControlCategory.AUTHENTICATION, "auth", ControlStatus.PRESENT, 0.9)
        bt.assess_control(ControlCategory.RATE_LIMITING, "rl", ControlStatus.ABSENT, 0.0)
        report = bt.coverage_report()
        assert report["controls_assessed"] == 2
        assert report["controls_present"] == 1
        assert report["coverage_ratio"] == 0.5
        assert report["absent_controls"] == 1

    def test_empty_coverage_safe(self):
        report = BlueTeam().coverage_report()
        assert report["coverage_ratio"] == 0.0
        assert report["controls_assessed"] == 0


class TestRemediation:
    def test_propose(self):
        bt = BlueTeam()
        r = bt.propose_remediation("Add rate limiting", "per-IP token bucket",
                                   ControlCategory.RATE_LIMITING)
        assert r.state == RemediationState.PROPOSED

    def test_full_lifecycle(self):
        bt = BlueTeam()
        r = bt.propose_remediation("t", "d", ControlCategory.SECRETS)
        assert bt.approve_remediation(r.remediation_id, "owner") is True
        assert r.state == RemediationState.APPROVED
        assert bt.apply_remediation(r.remediation_id) is True
        assert r.state == RemediationState.APPLIED
        assert bt.verify_remediation(r.remediation_id, closed=True) is True
        assert r.state == RemediationState.VERIFIED

    def test_cannot_apply_without_approval(self):
        bt = BlueTeam()
        r = bt.propose_remediation("t", "d", ControlCategory.SECRETS)
        assert bt.apply_remediation(r.remediation_id) is False
        assert r.state == RemediationState.PROPOSED

    def test_cannot_verify_without_apply(self):
        bt = BlueTeam()
        r = bt.propose_remediation("t", "d", ControlCategory.SECRETS)
        bt.approve_remediation(r.remediation_id)
        assert bt.verify_remediation(r.remediation_id, closed=True) is False

    def test_failed_verification_reopens(self):
        bt = BlueTeam()
        r = bt.propose_remediation("t", "d", ControlCategory.SECRETS)
        bt.approve_remediation(r.remediation_id)
        bt.apply_remediation(r.remediation_id)
        bt.verify_remediation(r.remediation_id, closed=False, note="still exploitable")
        assert r.state == RemediationState.APPROVED
        assert "still exploitable" in r.verification_note

    def test_reject(self):
        bt = BlueTeam()
        r = bt.propose_remediation("t", "d", ControlCategory.SECRETS)
        assert bt.reject_remediation(r.remediation_id, "not worth it") is True
        assert r.state == RemediationState.REJECTED

    def test_open_remediations(self):
        bt = BlueTeam()
        bt.propose_remediation("a", "d", ControlCategory.SECRETS)
        r2 = bt.propose_remediation("b", "d", ControlCategory.SECRETS)
        bt.reject_remediation(r2.remediation_id)
        assert len(bt.open_remediations()) == 1

    def test_stats(self):
        bt = BlueTeam()
        r = bt.propose_remediation("a", "d", ControlCategory.SECRETS)
        bt.approve_remediation(r.remediation_id)
        bt.apply_remediation(r.remediation_id)
        bt.verify_remediation(r.remediation_id, closed=True)
        stats = bt.remediation_stats()
        assert stats["total"] == 1
        assert stats["verified_closed"] == 1

    def test_history_recorded(self):
        bt = BlueTeam()
        r = bt.propose_remediation("a", "d", ControlCategory.SECRETS)
        bt.approve_remediation(r.remediation_id)
        assert len(r.history) == 1
        assert r.history[0]["to"] == "approved"


class TestBeliefs:
    def test_observe(self):
        wm = WorldModel()
        b = wm.observe("position_count", 0, confidence=0.9)
        assert b.value == 0
        assert b.confidence == 0.9

    def test_observe_refreshes_existing(self):
        wm = WorldModel()
        wm.observe("price", 100)
        b = wm.observe("price", 200)
        assert b.value == 200
        assert len(wm.beliefs()) == 1

    def test_freshness_fresh(self):
        wm = WorldModel()
        b = wm.observe("x", 1, max_age_seconds=3600)
        assert b.freshness == Freshness.FRESH
        assert b.is_stale is False

    def test_freshness_stale(self):
        wm = WorldModel()
        b = wm.observe("x", 1, max_age_seconds=10)
        b.updated_at = time.time() - 20
        assert b.freshness == Freshness.STALE
        assert b.is_stale is True

    def test_freshness_aging(self):
        wm = WorldModel()
        b = wm.observe("x", 1, max_age_seconds=10)
        b.updated_at = time.time() - 8
        assert b.freshness == Freshness.AGING

    def test_stale_beliefs_listed(self):
        wm = WorldModel()
        b = wm.observe("x", 1, max_age_seconds=5)
        b.updated_at = time.time() - 100
        wm.observe("y", 2, max_age_seconds=3600)
        assert len(wm.stale_beliefs()) == 1

    def test_assumption_recorded(self):
        wm = WorldModel()
        b = wm.assume("market_open", True, confidence=0.5)
        assert b.kind == BeliefKind.ASSUMPTION
        assert len(wm.beliefs(BeliefKind.ASSUMPTION)) == 1

    def test_low_confidence_filter(self):
        wm = WorldModel()
        wm.observe("a", 1, confidence=0.2)
        wm.observe("b", 2, confidence=0.9)
        assert len(wm.low_confidence_beliefs(0.5)) == 1

    def test_invalidate(self):
        wm = WorldModel()
        wm.observe("x", 1)
        assert wm.invalidate("x") is True
        assert wm.belief("x") is None
        assert wm.invalidate("x") is False

    def test_update_confidence(self):
        wm = WorldModel()
        b = wm.observe("x", 1, confidence=0.5)
        b.update(2, confidence=0.95)
        assert b.confidence == 0.95
        assert b.value == 2


class TestMarketState:
    def test_set_market(self):
        wm = WorldModel()
        m = wm.set_market("XAUUSD", 2650.0, regime="trending_up")
        assert m.price == 2650.0
        assert wm.market("XAUUSD").regime == "trending_up"

    def test_synthetic_markets_flagged(self):
        wm = WorldModel()
        wm.set_market("XAUUSD", 2650.0, is_synthetic=True)
        wm.set_market("EURUSD", 1.08, is_synthetic=False)
        assert len(wm.synthetic_markets()) == 1

    def test_market_snapshot_dict(self):
        wm = WorldModel()
        wm.set_market("XAUUSD", 2650.0)
        snap = wm.market_snapshot()
        assert "XAUUSD" in snap
        assert snap["XAUUSD"]["price"] == 2650.0


class TestCapabilities:
    def test_set_capability(self):
        wm = WorldModel()
        c = wm.set_capability("live_trading", available=False,
                              constraints=["owner approval"])
        assert c.available is False
        assert wm.can("live_trading") is False

    def test_can_true_when_available(self):
        wm = WorldModel()
        wm.set_capability("read_market", available=True)
        assert wm.can("read_market") is True

    def test_can_unknown_is_false(self):
        assert WorldModel().can("nonexistent") is False

    def test_unavailable_listed(self):
        wm = WorldModel()
        wm.set_capability("a", available=False)
        wm.set_capability("b", available=True)
        assert len(wm.unavailable_capabilities()) == 1


class TestConsistency:
    def test_flags_synthetic_data(self):
        wm = WorldModel()
        wm.set_market("XAUUSD", 1.0, is_synthetic=True)
        issues = wm.consistency_check()
        assert any("Synthetic" in i for i in issues)

    def test_flags_stale_beliefs(self):
        wm = WorldModel()
        b = wm.observe("x", 1, max_age_seconds=5)
        b.updated_at = time.time() - 100
        assert any("stale" in i for i in wm.consistency_check())

    def test_flags_live_trading_enabled(self):
        wm = WorldModel()
        wm.set_capability("live_trading", available=True)
        issues = wm.consistency_check()
        assert any("live_trading" in i for i in issues)

    def test_clean_model_has_no_issues(self):
        wm = WorldModel()
        wm.set_capability("live_trading", available=False)
        assert wm.consistency_check() == []

    def test_summary(self):
        wm = WorldModel()
        wm.set_market("XAUUSD", 1.0)
        wm.set_capability("x", available=False)
        s = wm.summary()
        assert s["markets"] == 1
        assert "x" in s["unavailable_capabilities"]

    def test_to_dict(self):
        d = WorldModel().to_dict()
        assert "summary" in d
        assert "issues" in d
