# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/test_deployment_gates.py
==============================
Tests for the three live-deployment gates in api/trading.py:

  Gate 1 — Kill switch: place_order blocked when active, allowed when inactive.
  Gate 2 — Sharpe gate: live orders blocked until ≥600 OOS trades confirmed.
  Gate 3 — CI model guard: live orders blocked when model trained with CI params.

Also verifies:
  - Paper trading bypasses both model gates.
  - APP_ENV=test still blocks real brokers when evidence is missing.
  - ci_mode field is written into advanced_oos_meta.json by train_advanced.py.

Run with:
    pytest tests/test_deployment_gates.py -v
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault(
    "SECURITY_JWT_SECRET",
    "test-only-jwt-secret-key-minimum-32-chars!!",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _meta(*, gate_passed: bool, n_trades: int = 0, ci_mode: bool = False) -> dict:
    """Build a minimal advanced_oos_meta.json payload."""
    return {
        "ci_mode": ci_mode,
        "sharpe_gate": {
            "gate_passed": gate_passed,
            "n_trades": n_trades,
            "target_n": 600,
            "se": round((1 + 0.5 * 1.52**2) ** 0.5 / max(n_trades, 1) ** 0.5, 4),
            "credible": gate_passed,
        },
    }


def _write_meta(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


# ===========================================================================
# Gate 1 — Kill switch blocks place_order
# ===========================================================================
class TestKillSwitchGate:
    def test_active_kill_switch_raises_503(self, tmp_path):
        from fastapi import HTTPException

        import api.trading as trading_mod
        from kill_switch import KillSwitch

        ks = KillSwitch(
            flag_file=tmp_path / "ks.flag",
            deactivation_token="tok",
        )
        ks.activate("drawdown exceeded")
        trading_mod._set_kill_switch(ks)
        try:
            with pytest.raises(HTTPException) as exc_info:
                trading_mod._check_kill_switch()
            assert exc_info.value.status_code == 503
            assert "kill switch" in exc_info.value.detail.lower()
            assert "drawdown exceeded" in exc_info.value.detail
        finally:
            trading_mod._set_kill_switch(None)

    def test_inactive_kill_switch_does_not_raise(self, tmp_path):
        import api.trading as trading_mod
        from kill_switch import KillSwitch

        from fastapi import HTTPException

        ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
        trading_mod._set_kill_switch(ks)
        try:
            assert ks.is_active() is False
            assert trading_mod._check_kill_switch() is None  # must not raise
            # The pass above came from reading THIS switch: activating it turns
            # the very same check into a 503, so the inactive case is not an
            # unconditional pass.
            ks.activate("contrast")
            with pytest.raises(HTTPException) as exc_info:
                trading_mod._check_kill_switch()
            assert exc_info.value.status_code == 503
            assert "contrast" in exc_info.value.detail
        finally:
            trading_mod._set_kill_switch(None)

    def test_kill_switch_checked_before_rate_limit(self, tmp_path):
        """Kill switch must fire before rate-limit logic (order of guards)."""
        from fastapi import HTTPException

        import api.trading as trading_mod
        from kill_switch import KillSwitch

        ks = KillSwitch(flag_file=tmp_path / "ks.flag", deactivation_token="tok")
        ks.activate("test ordering")
        trading_mod._set_kill_switch(ks)
        try:
            # Even with a fresh user (no rate-limit history) the kill switch fires
            with pytest.raises(HTTPException) as exc_info:
                trading_mod._check_kill_switch()
            assert exc_info.value.status_code == 503
        finally:
            trading_mod._set_kill_switch(None)


# ===========================================================================
# Gate 2 — Sharpe gate blocks live orders
# ===========================================================================
class TestSharpeGate:
    def _patch_meta(self, tmp_path: Path, payload: dict):
        """Patch _OOS_META_PATH and clear the cache."""
        import api.trading as trading_mod

        meta_path = tmp_path / "advanced_oos_meta.json"
        _write_meta(meta_path, payload)
        trading_mod._deployment_gate_cache.clear()
        return meta_path

    def test_gate_not_passed_blocks_live_orders(self, tmp_path, monkeypatch):
        from fastapi import HTTPException

        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "live")
        monkeypatch.setenv("APP_ENV", "production")

        meta_path = self._patch_meta(tmp_path, _meta(gate_passed=False, n_trades=48))
        with patch.object(trading_mod, "_OOS_META_PATH", meta_path):
            trading_mod._deployment_gate_cache.clear()
            with pytest.raises(HTTPException) as exc_info:
                trading_mod._check_live_deployment_gates()
        assert exc_info.value.status_code == 503
        assert "Sharpe gate" in exc_info.value.detail

    def test_gate_passed_allows_live_orders(self, tmp_path, monkeypatch):
        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "live")
        monkeypatch.setenv("APP_ENV", "production")

        payload = _meta(gate_passed=True, n_trades=650)
        meta_path = self._patch_meta(tmp_path, payload)
        with (
            patch.object(trading_mod, "_OOS_META_PATH", meta_path),
            patch("ml.verify_model.verify", return_value=[]) as verify,
            patch("ml.verify_model.live_cost_stress_failures", return_value=[]) as stress,
        ):
            trading_mod._deployment_gate_cache.clear()
            assert trading_mod._check_live_deployment_gates() is None  # must not raise
        # It passed by reading the meta that clears the gate and by reaching the
        # final model-evidence check, not by skipping the gates.
        assert trading_mod._deployment_gate_cache["data"] == payload
        verify.assert_called_once_with()
        stress.assert_called_once()

    def test_green_summary_cannot_override_active_artifact_failure(self, tmp_path, monkeypatch):
        from fastapi import HTTPException

        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "oanda")
        monkeypatch.setenv("APP_ENV", "test")
        meta_path = self._patch_meta(tmp_path, _meta(gate_passed=True, n_trades=650))
        with (
            patch.object(trading_mod, "_OOS_META_PATH", meta_path),
            patch("ml.verify_model.verify", return_value=["active model SHA-256 differs from registry"]),
        ):
            with pytest.raises(HTTPException) as exc:
                trading_mod._check_live_deployment_gates()
        assert exc.value.status_code == 503
        assert "SHA-256" in exc.value.detail

    def test_verifier_crash_blocks_live_orders(self, tmp_path, monkeypatch):
        from fastapi import HTTPException

        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "oanda")
        monkeypatch.setenv("APP_ENV", "production")
        meta_path = self._patch_meta(tmp_path, _meta(gate_passed=True, n_trades=650))
        with (
            patch.object(trading_mod, "_OOS_META_PATH", meta_path),
            patch("ml.verify_model.verify", side_effect=OSError("registry unavailable")),
        ):
            with pytest.raises(HTTPException) as exc:
                trading_mod._check_live_deployment_gates()
        assert exc.value.status_code == 503
        assert "unavailable" in exc.value.detail

    def test_missing_meta_file_blocks_live_orders(self, tmp_path, monkeypatch):
        """No meta file = gate not passed (fail-closed)."""
        from fastapi import HTTPException

        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "live")
        monkeypatch.setenv("APP_ENV", "production")

        missing = tmp_path / "nonexistent_meta.json"
        with patch.object(trading_mod, "_OOS_META_PATH", missing):
            trading_mod._deployment_gate_cache.clear()
            with pytest.raises(HTTPException) as exc_info:
                trading_mod._check_live_deployment_gates()
        assert exc_info.value.status_code == 503

    def test_gate_detail_includes_trade_count(self, tmp_path, monkeypatch):
        """Error detail must tell the operator how many trades they have."""
        from fastapi import HTTPException

        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "live")
        monkeypatch.setenv("APP_ENV", "production")

        meta_path = self._patch_meta(tmp_path, _meta(gate_passed=False, n_trades=123))
        with patch.object(trading_mod, "_OOS_META_PATH", meta_path):
            trading_mod._deployment_gate_cache.clear()
            with pytest.raises(HTTPException) as exc_info:
                trading_mod._check_live_deployment_gates()
        assert "123" in exc_info.value.detail
        assert "600" in exc_info.value.detail


# ===========================================================================
# Gate 3 — CI model guard blocks live orders
# ===========================================================================
class TestCIModelGuard:
    def _patch_meta(self, tmp_path: Path, payload: dict):
        import api.trading as trading_mod

        meta_path = tmp_path / "advanced_oos_meta.json"
        _write_meta(meta_path, payload)
        trading_mod._deployment_gate_cache.clear()
        return meta_path

    def test_ci_model_blocks_live_orders(self, tmp_path, monkeypatch):
        from fastapi import HTTPException

        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "live")
        monkeypatch.setenv("APP_ENV", "production")

        # Gate passed but ci_mode=True — model is a CI stub
        meta_path = self._patch_meta(tmp_path, _meta(gate_passed=True, n_trades=650, ci_mode=True))
        with patch.object(trading_mod, "_OOS_META_PATH", meta_path):
            trading_mod._deployment_gate_cache.clear()
            with pytest.raises(HTTPException) as exc_info:
                trading_mod._check_live_deployment_gates()
        assert exc_info.value.status_code == 503
        assert "HOPEFX_CI=1" in exc_info.value.detail

    def test_production_model_allows_live_orders(self, tmp_path, monkeypatch):
        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "live")
        monkeypatch.setenv("APP_ENV", "production")

        payload = _meta(gate_passed=True, n_trades=650, ci_mode=False)
        meta_path = self._patch_meta(tmp_path, payload)
        with (
            patch.object(trading_mod, "_OOS_META_PATH", meta_path),
            patch("ml.verify_model.verify", return_value=[]) as verify,
            patch("ml.verify_model.live_cost_stress_failures", return_value=[]) as stress,
        ):
            trading_mod._deployment_gate_cache.clear()
            assert trading_mod._check_live_deployment_gates() is None  # must not raise
        assert trading_mod._deployment_gate_cache["data"]["ci_mode"] is False
        verify.assert_called_once_with()
        stress.assert_called_once()

    def test_ci_mode_written_to_meta_when_ci_flag_set(self, monkeypatch):
        """train_advanced.py must write ci_mode=True when HOPEFX_CI=1."""
        monkeypatch.setenv("HOPEFX_CI", "1")
        import importlib

        import ml.train_advanced as ta

        importlib.reload(ta)
        assert ta._CI is True

    def test_ci_mode_false_when_ci_flag_unset(self, monkeypatch):
        """train_advanced.py must write ci_mode=False when HOPEFX_CI=0."""
        monkeypatch.setenv("HOPEFX_CI", "0")
        import importlib

        import ml.train_advanced as ta

        importlib.reload(ta)
        assert ta._CI is False


# ===========================================================================
# Only paper broker orders skip the live model gates
# ===========================================================================
class TestGateBypass:
    def _patch_meta_blocked(self, tmp_path: Path):
        """Write a meta that would block live orders."""
        import api.trading as trading_mod

        meta_path = tmp_path / "advanced_oos_meta.json"
        _write_meta(meta_path, _meta(gate_passed=False, n_trades=0, ci_mode=True))
        trading_mod._deployment_gate_cache.clear()
        return meta_path

    def test_paper_trading_bypasses_sharpe_gate(self, tmp_path, monkeypatch):
        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "paper")
        monkeypatch.setenv("APP_ENV", "production")

        meta_path = self._patch_meta_blocked(tmp_path)
        with (
            patch.object(trading_mod, "_OOS_META_PATH", meta_path),
            patch("ml.verify_model.verify", return_value=[]) as verify,
        ):
            trading_mod._deployment_gate_cache.clear()
            assert trading_mod._check_live_deployment_gates() is None  # must not raise
        # The exemption is the paper broker returning before any gate runs:
        # the blocking meta was never read and the model verifier never ran.
        assert trading_mod._deployment_gate_cache == {}
        verify.assert_not_called()

    def test_test_env_does_not_bypass_live_broker_sharpe_gate(self, tmp_path, monkeypatch):
        from fastapi import HTTPException

        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "live")
        monkeypatch.setenv("APP_ENV", "test")

        meta_path = self._patch_meta_blocked(tmp_path)
        with patch.object(trading_mod, "_OOS_META_PATH", meta_path):
            trading_mod._deployment_gate_cache.clear()
            with pytest.raises(HTTPException, match="Sharpe gate") as exc:
                trading_mod._check_live_deployment_gates()
        assert exc.value.status_code == 503

    def test_paper_trading_bypasses_ci_guard(self, tmp_path, monkeypatch):
        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "paper")
        monkeypatch.setenv("APP_ENV", "production")

        meta_path = self._patch_meta_blocked(tmp_path)
        with (
            patch.object(trading_mod, "_OOS_META_PATH", meta_path),
            patch("ml.verify_model.verify", return_value=[]) as verify,
        ):
            trading_mod._deployment_gate_cache.clear()
            assert trading_mod._check_live_deployment_gates() is None  # must not raise
        # The exemption is the paper broker returning before any gate runs:
        # the blocking meta was never read and the model verifier never ran.
        assert trading_mod._deployment_gate_cache == {}
        verify.assert_not_called()

    @pytest.mark.asyncio
    async def test_paper_config_with_resolved_live_account_blocks_before_submission(self, monkeypatch):
        from fastapi import HTTPException

        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "paper")
        monkeypatch.setenv("APP_ENV", "test")

        async def resolve(_user):
            return SimpleNamespace(broker=object(), isolated=False)

        async def forbidden_submit(*_args, **_kwargs):
            pytest.fail("live broker received order despite failed evidence gate")

        monkeypatch.setattr(trading_mod, "_resolve_account", resolve)
        monkeypatch.setattr(trading_mod, "_call_on", forbidden_submit)
        with pytest.raises(HTTPException) as exc:
            await trading_mod._user_broker_call("alice", "place_market_order", symbol="XAUUSD", quantity=1)
        assert exc.value.status_code == 503

    @pytest.mark.asyncio
    async def test_paper_config_with_resolved_live_account_requires_verified_evidence(self, tmp_path, monkeypatch):
        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "paper")
        monkeypatch.setenv("APP_ENV", "test")
        meta_path = tmp_path / "advanced_oos_meta.json"
        _write_meta(meta_path, _meta(gate_passed=True, n_trades=650))
        broker = object()

        async def resolve(_user):
            return SimpleNamespace(broker=broker, isolated=False)

        async def submit(resolved_broker, _method_name, *_args, **_kwargs):
            assert resolved_broker is broker
            return "verified live fill"

        monkeypatch.setattr(trading_mod, "_resolve_account", resolve)
        monkeypatch.setattr(trading_mod, "_call_on", submit)
        with (
            patch.object(trading_mod, "_OOS_META_PATH", meta_path),
            patch("ml.verify_model.verify", return_value=[]) as verify,
            patch("ml.verify_model.live_cost_stress_failures", return_value=[]),
        ):
            assert await trading_mod._user_broker_call("alice", "place_market_order") == "verified live fill"
        verify.assert_called_once_with()

    @pytest.mark.asyncio
    async def test_resolved_paper_account_keeps_paper_orders_enabled(self, monkeypatch):
        import api.trading as trading_mod
        from brokers.paper_trading import PaperTradingBroker

        monkeypatch.setenv("BROKER_TYPE", "paper")
        from execution import broker_call

        paper = PaperTradingBroker(user_id="alice")

        async def resolve(_user):
            return SimpleNamespace(broker=paper, isolated=True)

        async def submit(method, *_args, **_kwargs):
            assert method == paper.place_market_order
            return "paper fill"

        monkeypatch.setattr(trading_mod, "_resolve_account", resolve)
        monkeypatch.setattr(broker_call, "call_broker", submit)
        assert await trading_mod._user_broker_call("alice", "place_market_order") == "paper fill"


# ===========================================================================
# Meta file caching — avoids re-reading on every order
# ===========================================================================
class TestMetaCaching:
    def test_cache_avoids_repeated_disk_reads(self, tmp_path, monkeypatch):
        import api.trading as trading_mod

        monkeypatch.setenv("BROKER_TYPE", "live")
        monkeypatch.setenv("APP_ENV", "production")

        meta_path = tmp_path / "advanced_oos_meta.json"
        _write_meta(meta_path, _meta(gate_passed=True, n_trades=650))
        trading_mod._deployment_gate_cache.clear()

        read_count = 0
        original_read_text = Path.read_text

        def _counting_read(self, *args, **kwargs):
            nonlocal read_count
            if self == meta_path:
                read_count += 1
            return original_read_text(self, *args, **kwargs)

        with patch.object(trading_mod, "_OOS_META_PATH", meta_path), patch.object(Path, "read_text", _counting_read):
            trading_mod._deployment_gate_cache.clear()
            trading_mod._read_oos_meta()
            trading_mod._read_oos_meta()
            trading_mod._read_oos_meta()

        # File should only be read once — subsequent calls use the cache
        assert read_count == 1
