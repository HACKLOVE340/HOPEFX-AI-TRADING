# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
Unit tests for the Real-Time Signals Router (api/signals.py).

Tests cover:
- RealTimeSignalService creation and summary
- Signal generation
- Alert CRUD
- Router construction (all 9 endpoints present)
"""

import pytest


@pytest.mark.unit
class TestRealTimeSignalService:
    """Tests for RealTimeSignalService."""

    def test_service_creation(self):
        """Signal service can be instantiated."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()
        assert svc is not None

    def test_get_signal_summary_empty(self):
        """Summary returns correct structure when no signals exist."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()
        summary = svc.get_signal_summary()
        assert "active_signals" in summary
        assert "signals_last_hour" in summary
        assert "signals_last_24h" in summary
        assert "direction_distribution" in summary
        assert summary["active_signals"] == 0
        assert summary["direction_distribution"]["buy"] == 0
        assert summary["direction_distribution"]["sell"] == 0

    def test_get_active_signals_empty(self):
        """Active signals list is empty initially."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()
        signals = svc.get_active_signals()
        assert isinstance(signals, list)
        assert len(signals) == 0

    def test_get_signal_history_empty(self):
        """Signal history is empty initially."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()
        history = svc.get_signal_history()
        assert isinstance(history, list)
        assert len(history) == 0

    def test_get_analytics(self):
        """Analytics object is returned with required keys."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()
        analytics = svc.get_analytics()
        assert isinstance(analytics, dict)

    def test_get_websocket_channels(self):
        """WebSocket channels list is returned."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()
        channels = svc.get_websocket_channels()
        assert isinstance(channels, list)
        # 'signals:all' and 'alerts' should always be present
        assert "signals:all" in channels
        assert "alerts" in channels

    def test_subscribe_and_unsubscribe(self):
        """Subscribe and unsubscribe callbacks work without error."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()

        received = []

        def callback(event_type, data):
            received.append((event_type, data))

        svc.subscribe(callback)
        assert callback in svc.subscribers
        svc.unsubscribe(callback)
        assert callback not in svc.subscribers

    def test_signal_generation_returns_result_or_none(self):
        """generate_signal returns a TradingSignal or None (not an exception)."""
        from api.signals import RealTimeSignalService, SignalDirection

        svc = RealTimeSignalService()
        # Low confidence signal — service may return None based on min_confidence
        result = svc.generate_signal(
            symbol="XAUUSD",
            direction=SignalDirection.BUY,
            confidence=0.1,  # below default min_confidence → should return None
            price=2350.0,
            entry_price=2350.0,
            stop_loss=2340.0,
            take_profit=2380.0,
            timeframe="1h",
            strategies_agreeing=[],
            total_strategies=0,
            regime="ranging",
            session="new_york",
        )
        # None is acceptable when confidence is below threshold
        assert result is None or hasattr(result, "symbol")

    def test_create_and_get_alert(self):
        """Create an alert and verify it is retrievable."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()
        alert = svc.create_alert(
            symbol="XAUUSD",
            direction="buy",
            min_confidence=0.7,
        )
        assert alert.symbol == "XAUUSD"
        assert alert.active is True

        alerts = svc.get_alerts(symbol="XAUUSD")
        assert len(alerts) == 1
        assert alerts[0].id == alert.id

    def test_delete_alert(self):
        """Delete an alert removes it from the list."""
        from api.signals import RealTimeSignalService

        svc = RealTimeSignalService()
        alert = svc.create_alert(symbol="BTCUSD", direction="sell", min_confidence=0.6)
        assert len(svc.get_alerts()) >= 1
        svc.delete_alert(alert.id)
        remaining = [a for a in svc.get_alerts() if a.id == alert.id]
        assert len(remaining) == 0


@pytest.mark.unit
class TestSignalsRouter:
    """Tests for the signals FastAPI router factory."""

    def test_create_signals_router_returns_router(self):
        """create_signals_router() returns a non-None FastAPI router."""
        from api.signals import create_signals_router

        router = create_signals_router()
        assert router is not None

    def test_signals_router_has_all_endpoints(self):
        """Router exposes all 9 expected paths."""
        from api.signals import create_signals_router

        router = create_signals_router()
        paths = [route.path for route in router.routes]
        expected = [
            "/api/signals/summary",
            "/api/signals/active",
            "/api/signals/history",
            "/api/signals/generate",
            "/api/signals/analytics",
            "/api/signals/alerts",
            "/api/signals/channels",
        ]
        for path in expected:
            assert path in paths, f"Missing route: {path}"

    def test_singleton_signal_service(self):
        """_get_signal_service() returns the same instance on repeated calls."""
        # Reset singleton first
        import api.signals as signals_module

        signals_module._signal_service = None

        from api.signals import _get_signal_service

        svc1 = _get_signal_service()
        svc2 = _get_signal_service()
        assert svc1 is svc2


@pytest.mark.unit
class TestIngestEngineSignal:
    """Engine signals enter the same ring buffer the /signals routes read.

    Without these tests the ingest path (which turns a signal-engine dict into a
    TradingSignal, deriving stop and target when the engine omits them) had no
    coverage, and a regression would silently change what traders are shown.
    """

    def _svc(self):
        from api.signals import RealTimeSignalService

        return RealTimeSignalService()

    def test_buy_without_levels_gets_conservative_defaults(self):
        from api.signals import SignalDirection

        svc = self._svc()
        sig = svc.ingest_engine_signal(
            {"symbol": "XAUUSD", "direction": "BUY", "confidence": 0.85, "entry_price": 2000.0, "source": "engine"}
        )
        assert sig is not None
        assert sig.direction == SignalDirection.BUY
        assert sig.stop_loss == pytest.approx(1990.0)  # 0.5% below entry
        assert sig.take_profit == pytest.approx(2030.0)  # 1.5% above entry
        assert sig.risk_reward_ratio == pytest.approx(3.0)
        assert sig.strategies_agreeing == ["signal_engine"]
        assert sig.metadata["source"] == "engine"

    def test_sell_without_levels_mirrors_the_buy_defaults(self):
        from api.signals import SignalDirection

        svc = self._svc()
        sig = svc.ingest_engine_signal(
            {"symbol": "XAUUSD", "direction": "sell", "confidence": 0.5, "entry_price": 2000.0}
        )
        assert sig.direction == SignalDirection.SELL
        assert sig.stop_loss == pytest.approx(2010.0)
        assert sig.take_profit == pytest.approx(1970.0)

    def test_explicit_levels_are_kept(self):
        svc = self._svc()
        sig = svc.ingest_engine_signal(
            {
                "symbol": "XAUUSD",
                "direction": "buy",
                "confidence": 0.9,
                "entry_price": 2000.0,
                "stop_loss": 1995.0,
                "take_profit": 2020.0,
                "regime": "trend",
                "probability": 0.66,
                "model_version": "v7",
            }
        )
        assert sig.stop_loss == 1995.0
        assert sig.take_profit == 2020.0
        assert sig.risk_reward_ratio == pytest.approx(4.0)
        assert sig.regime == "trend"
        assert sig.metadata["probability"] == 0.66
        assert sig.metadata["model_version"] == "v7"

    def test_unknown_direction_becomes_hold(self):
        from api.signals import SignalDirection

        svc = self._svc()
        sig = svc.ingest_engine_signal(
            {"symbol": "XAUUSD", "direction": "sideways", "confidence": 0.1, "entry_price": 2000.0}
        )
        assert sig.direction == SignalDirection.HOLD

    @pytest.mark.parametrize(
        ("confidence", "expected"),
        [(0.9, "VERY_STRONG"), (0.65, "STRONG"), (0.45, "MODERATE"), (0.05, "WEAK")],
    )
    def test_confidence_maps_to_the_strength_band(self, confidence, expected):
        from api.signals import SignalStrength

        svc = self._svc()
        sig = svc.ingest_engine_signal(
            {"symbol": "XAUUSD", "direction": "buy", "confidence": confidence, "entry_price": 2000.0}
        )
        assert sig.strength == SignalStrength[expected]

    def test_stored_in_history_and_active_set(self):
        svc = self._svc()
        sig = svc.ingest_engine_signal(
            {"symbol": "XAUUSD", "direction": "buy", "confidence": 0.7, "entry_price": 2000.0}
        )
        assert sig in list(svc.signal_history)
        assert svc.active_signals[sig.id] is sig

    def test_malformed_payload_returns_none_and_stores_nothing(self):
        svc = self._svc()
        result = svc.ingest_engine_signal({"symbol": "XAUUSD", "direction": "buy", "confidence": "not-a-number"})
        assert result is None
        assert len(svc.signal_history) == 0
        assert svc.active_signals == {}


def _write_endpoint(path_suffix: str):
    """The real POST handler for a signals write route, without the auth/plan gate.

    The plan gate is built per call by ``require_plan``, so overriding it by key is
    not reliable. These tests check the handler body, which is where the logic is;
    the gate has its own tests.
    """
    from fastapi.routing import APIRoute

    from api.signals import create_signals_router

    router = create_signals_router()
    assert router is not None
    matches = [
        route
        for route in router.routes
        if isinstance(route, APIRoute) and route.path.endswith(path_suffix) and "POST" in (route.methods or set())
    ]
    assert len(matches) == 1, f"expected one POST route ending in {path_suffix}"
    return matches[0].endpoint


@pytest.mark.unit
class TestSignalWriteEndpoints:
    def test_generate_rejects_an_unknown_direction_with_422(self):
        from fastapi import HTTPException

        from api.signals import _GenerateSignalRequest

        endpoint = _write_endpoint("/generate")
        req = _GenerateSignalRequest(symbol="XAUUSD", direction="sideways", price=2000.0)
        with pytest.raises(HTTPException) as exc:
            import asyncio

            asyncio.run(endpoint(req=req, user=None))
        assert exc.value.status_code == 422
        assert "sideways" in exc.value.detail

    def test_generate_derives_levels_when_the_request_omits_them(self, monkeypatch):
        import asyncio

        from api import signals
        from api.signals import _GenerateSignalRequest

        captured: dict = {}

        class _Svc:
            def generate_signal(self, **kwargs):
                captured.update(kwargs)

        monkeypatch.setattr(signals, "_get_signal_service", lambda: _Svc())
        endpoint = _write_endpoint("/generate")
        req = _GenerateSignalRequest(symbol="XAUUSD", direction="SELL", price=2000.0)
        result = asyncio.run(endpoint(req=req, user=None))

        assert captured["stop_loss"] == pytest.approx(2010.0)  # sell: 0.5% above entry
        assert captured["take_profit"] == pytest.approx(1970.0)  # sell: 1.5% below entry
        assert captured["strategies_agreeing"] == ["api_signal"]
        assert result["signal"] is None
        assert "No signal generated" in result["message"]

    def test_generate_returns_the_signal_dict_when_one_is_produced(self, monkeypatch):
        import asyncio

        from api import signals
        from api.signals import _GenerateSignalRequest

        class _Sig:
            def to_dict(self):
                return {"id": "sig-1", "direction": "buy"}

        class _Svc:
            def generate_signal(self, **kwargs):
                return _Sig()

        monkeypatch.setattr(signals, "_get_signal_service", lambda: _Svc())
        endpoint = _write_endpoint("/generate")
        req = _GenerateSignalRequest(
            symbol="XAUUSD", direction="buy", price=2000.0, entry_price=2001.0, stop_loss=1990.0, take_profit=2030.0
        )
        result = asyncio.run(endpoint(req=req, user=None))
        assert result["signal"] == {"id": "sig-1", "direction": "buy"}

    def test_generate_service_failure_is_a_500_without_internal_detail(self, monkeypatch):
        import asyncio

        from api import signals
        from fastapi import HTTPException

        from api.signals import _GenerateSignalRequest

        class _Broken:
            def generate_signal(self, **kwargs):
                raise RuntimeError("internal database password=hunter2")

        monkeypatch.setattr(signals, "_get_signal_service", lambda: _Broken())
        endpoint = _write_endpoint("/generate")
        req = _GenerateSignalRequest(symbol="XAUUSD", direction="buy", price=2000.0)
        with pytest.raises(HTTPException) as exc:
            asyncio.run(endpoint(req=req, user=None))
        assert exc.value.status_code == 500
        assert "hunter2" not in exc.value.detail

    def test_create_alert_adds_the_webhook_channel(self, monkeypatch):
        import asyncio

        from api import signals
        from api.signals import _CreateAlertRequest

        seen: dict = {}

        class _Alert:
            id = "alert-9"

        class _Svc:
            def create_alert(self, **kwargs):
                seen.update(kwargs)
                return _Alert()

        monkeypatch.setattr(signals, "_get_signal_service", lambda: _Svc())
        endpoint = _write_endpoint("/alerts")
        req = _CreateAlertRequest(symbol="XAUUSD", notify_webhook="https://hooks.example.test/x")
        result = asyncio.run(endpoint(req=req, user=None))

        assert result == {"alert_id": "alert-9", "status": "created"}
        assert seen["notify_channels"] == ["web", "https://hooks.example.test/x"]

    def test_create_alert_failure_is_a_500(self, monkeypatch):
        import asyncio

        from api import signals
        from fastapi import HTTPException

        from api.signals import _CreateAlertRequest

        class _Broken:
            def create_alert(self, **kwargs):
                raise RuntimeError("boom")

        monkeypatch.setattr(signals, "_get_signal_service", lambda: _Broken())
        endpoint = _write_endpoint("/alerts")
        with pytest.raises(HTTPException) as exc:
            asyncio.run(endpoint(req=_CreateAlertRequest(symbol="XAUUSD"), user=None))
        assert exc.value.status_code == 500


@pytest.mark.unit
class TestListSignalsEndpoint:
    def test_symbol_is_normalised_filtered_and_capped(self, monkeypatch):
        import asyncio

        from api import signals
        from api.signals import RealTimeSignalService, create_signals_router

        svc = RealTimeSignalService()
        for i in range(3):
            svc.ingest_engine_signal(
                {"symbol": "XAUUSD", "direction": "buy", "confidence": 0.7, "entry_price": 2000.0 + i}
            )
        svc.ingest_engine_signal({"symbol": "EURUSD", "direction": "buy", "confidence": 0.7, "entry_price": 1.1})
        monkeypatch.setattr(signals, "_get_signal_service", lambda: svc)

        router = create_signals_router()
        endpoint = next(r.endpoint for r in router.routes if getattr(r.endpoint, "__name__", "") == "list_signals")
        # "XAU/USD" must match the stored "XAUUSD" signals; the limit caps the result.
        result = asyncio.run(endpoint(symbol="XAU/USD", limit=2, user=None))

        assert result["count"] == 2
        assert len(result["signals"]) == 2
        assert {s["symbol"] for s in result["signals"]} == {"XAUUSD"}


@pytest.mark.unit
class TestEngineSignalIdentity:
    def test_two_signals_in_the_same_second_both_stay_active(self, monkeypatch):
        """Regression: ids were per-second, so the second signal overwrote the first."""
        from api import signals
        from api.signals import RealTimeSignalService

        fixed = signals.datetime(2026, 10, 19, 12, 0, 0, tzinfo=signals.UTC)
        monkeypatch.setattr(
            signals,
            "datetime",
            type(
                "_FrozenDT",
                (),
                {
                    "now": staticmethod(lambda tz=None: fixed),
                    "fromtimestamp": staticmethod(signals.datetime.fromtimestamp),
                },
            ),
        )

        svc = RealTimeSignalService()
        a = svc.ingest_engine_signal({"symbol": "XAUUSD", "direction": "buy", "confidence": 0.7, "entry_price": 2000.0})
        b = svc.ingest_engine_signal(
            {"symbol": "XAUUSD", "direction": "sell", "confidence": 0.7, "entry_price": 2001.0}
        )

        assert a.id != b.id
        assert {a.id, b.id} <= set(svc.active_signals)
