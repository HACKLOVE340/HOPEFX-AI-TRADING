# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Regression tests for S1-10 and S1-11 fail-open repairs in HOPEFXDecisionEngine.

S1-10 — `_apply_phase_stores` used a bare `except Exception: pass` to wrap
anomaly weighting, online blending, and deep ensemble blending. These
adjustments exist to *reduce* confidence on anomalous data; when they threw,
the unadjusted probability was used and the trade proceeded. A persistent
import or runtime error disabled all three silently — no counter, no warning.

S1-11 — A failed compliance-audit write was logged at `debug` level. A
regulatory audit trail that fails to record a trade is a compliance event,
not a routine debug occurrence.

Both are now logged at WARNING and counted so degradation is visible.
"""

import asyncio
from unittest.mock import MagicMock, patch

from core.decision.HOPEFXDecisionEngine import (
    DecisionContext,
    DecisionOutcome,
    DecisionPhase,
    DecisionResult,
    HOPEFXDecisionEngine,
)


def _engine() -> HOPEFXDecisionEngine:
    eng = HOPEFXDecisionEngine(
        brain=MagicMock(),
        risk_manager=MagicMock(),
        gatekeeper=MagicMock(),
        trade_executor=MagicMock(),
        event_bus=MagicMock(),
        ml_predictor=MagicMock(),
        allow_concurrent=True,
    )
    return eng


def _ctx() -> DecisionContext:
    return DecisionContext(symbol="XAUUSD", data={})


def _result() -> DecisionResult:
    import datetime as _dt

    return DecisionResult(
        decision_id="test-s1",
        symbol="XAUUSD",
        timestamp=_dt.datetime.now(_dt.timezone.utc),
        phase_reached=DecisionPhase.POST_TRADE,
        outcome=DecisionOutcome.EXECUTED,
    )


class TestS110PhaseStoresLogFailures:
    """S1-10: signal-engine adjustment failures must be visible, not silent."""

    def test_phase_store_exception_logs_warning_and_counts(self, caplog):
        """When a phase-store adjustment raises, it must log WARNING and count."""
        eng = _engine()
        ctx = _ctx()

        # Build a real OHLCV df so _build_ohlcv_df doesn't need stubbing.
        eng.__dict__["_build_ohlcv_df"] = lambda data: MagicMock()

        # importlib is imported inside _apply_phase_stores, so patch
        # the standard-library module globally.
        with patch("importlib.import_module", side_effect=RuntimeError("engine down")):
            with caplog.at_level("WARNING"):
                result = eng._apply_phase_stores(0.7, ctx)

        # The probability is unchanged (the adjustment failed), but the
        # failure is logged at WARNING and counted.
        assert result == 0.7
        assert eng._signal_engine_failures == 3  # three adjustments attempted
        warnings = [r for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) == 3
        assert any("anomaly_weighting" in r.message for r in warnings)
        assert any("online_blend" in r.message for r in warnings)
        assert any("deep_ensemble_blend" in r.message for r in warnings)

    def test_phase_store_success_does_not_increment_counter(self, caplog):
        """When all adjustments succeed, no warning and no counter."""
        eng = _engine()
        ctx = _ctx()
        eng.__dict__["_build_ohlcv_df"] = lambda data: MagicMock()

        # Patch import_module to return a module whose functions echo the prob.
        mock_mod = MagicMock()
        mock_mod._apply_anomaly_weighting = lambda p, df, sym: p
        mock_mod._apply_online_blend = lambda p, df, sym: p
        mock_mod._apply_deep_ensemble_blend = lambda p, df, sym: p

        with patch("importlib.import_module", return_value=mock_mod):
            with caplog.at_level("WARNING"):
                result = eng._apply_phase_stores(0.7, ctx)

        assert result == 0.7
        assert not hasattr(eng, "_signal_engine_failures") or eng._signal_engine_failures == 0
        assert not [r for r in caplog.records if r.levelname == "WARNING"]


class TestS111ComplianceAuditLogWarning:
    """S1-11: compliance audit failures must be logged at WARNING, not debug."""

    def test_compliance_log_failure_logs_warning(self, caplog):
        """A failed compliance audit write must surface at WARNING level."""
        eng = _engine()
        ctx = _ctx()
        result = _result()
        result.direction = "long"
        result.filled_quantity = 1.0
        result.average_price = 2000.0
        result.order_id = "ord-1"

        # A compliance manager whose log_trade raises.
        bad_compliance = MagicMock()
        bad_compliance.log_trade.side_effect = RuntimeError("audit store down")
        eng._compliance = bad_compliance

        with caplog.at_level("WARNING"):
            asyncio.run(eng._phase5_post_trade(ctx, result))

        warnings = [
            r for r in caplog.records
            if r.levelname == "WARNING" and "compliance" in r.message.lower()
        ]
        assert len(warnings) == 1
        assert "compliance audit log failed" in warnings[0].message.lower()
        assert "audit trail" in warnings[0].message.lower()

    def test_compliance_log_success_no_warning(self, caplog):
        """When compliance log succeeds, no warning."""
        eng = _engine()
        ctx = _ctx()
        result = _result()
        result.direction = "long"
        result.filled_quantity = 1.0
        result.average_price = 2000.0
        result.order_id = "ord-1"

        good_compliance = MagicMock()
        eng._compliance = good_compliance

        with caplog.at_level("WARNING"):
            asyncio.run(eng._phase5_post_trade(ctx, result))

        warnings = [r for r in caplog.records if r.levelname == "WARNING"]
        assert not any("compliance" in r.message.lower() for r in warnings)
        good_compliance.log_trade.assert_called_once()
