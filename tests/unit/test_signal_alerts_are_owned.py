# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_signal_alerts_are_owned.py
=========================================
F-48 — `/api/signals/alerts` had no owner, so one account could read and delete
another account's alerts.

The alert family in `api/signals.py` is per-account configuration (symbol,
direction, confidence floor). It was stored in one process-global dict whose
records carried no owner, and neither the list nor the delete path filtered by
caller: a second account saw the first account's alert and could delete it, and
the owner watched it disappear.

The rules asserted here are the ones the *other* alert family already follows
(`api/alerts.py::_get_owned_alert`, `engine.get_alerts(user_id=user.sub)`):

1. a caller-scoped read returns only the caller's alerts;
2. an alert with **no** owner is not "everyone's" — it is quarantined out of
   scoped reads rather than shared into them;
3. deleting another account's alert answers **404**, not 403, so the id's
   existence is not confirmed, and the record survives;
4. the engine still triggers a user's alert and the trigger event names the
   owner, so the notification can be routed to that account.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.signals import (
    RealTimeSignalService,
    SignalDirection,
    SignalStrength,
    TradingSignal,
    create_signals_router,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _fresh_signal_service():
    """Each test gets its own service: the module keeps a process-global one."""
    import api.signals as signals_module

    signals_module._signal_service = None
    yield
    signals_module._signal_service = None


def _client(sub: str) -> TestClient:
    """A client authenticated as *sub*, over just the signals router."""
    from api.auth import TokenPayload, get_current_user

    app = FastAPI()
    app.include_router(create_signals_router())
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub=sub, role="trader", two_factor_verified=True
    )
    return TestClient(app)


def _signal(symbol: str = "XAUUSD", confidence: float = 0.9) -> TradingSignal:
    return TradingSignal(
        id="sig-1",
        symbol=symbol,
        direction=SignalDirection.BUY,
        strength=SignalStrength.STRONG,
        confidence=confidence,
        price=3300.0,
        entry_price=3300.0,
        stop_loss=3285.0,
        take_profit=3330.0,
        risk_reward_ratio=2.0,
        timeframe="1h",
        strategies_agreeing=["trend"],
        total_strategies=1,
        regime="trending",
        session="london",
        expiry=datetime.now(UTC) + timedelta(hours=4),
    )


# ── the route-level contract ─────────────────────────────────────────────────


def test_an_account_never_sees_another_accounts_alerts():
    """The list is the caller's, not the process's."""
    a, b = _client("account-a"), _client("account-b")

    created = a.post("/api/signals/alerts", json={"symbol": "XAUUSD", "min_confidence": 0.7})
    assert created.status_code == 200, created.text
    alert_id = created.json()["alert_id"]

    owned = a.get("/api/signals/alerts")
    assert owned.status_code == 200, owned.text
    assert [x["id"] for x in owned.json()["alerts"]] == [alert_id], (
        "the account that created the alert must see exactly that alert"
    )

    other = b.get("/api/signals/alerts")
    assert other.status_code == 200, other.text
    assert other.json()["alerts"] == [], (
        "a second account must not see the first account's alert; "
        "before F-48 this list returned every account's alerts"
    )
    assert other.json()["count"] == 0


def test_deleting_another_accounts_alert_is_404_and_leaves_it_alone():
    """404 (not 403 — the id must not be confirmed), and no deletion."""
    a, b = _client("account-a"), _client("account-b")

    alert_id = a.post("/api/signals/alerts", json={"symbol": "XAUUSD"}).json()["alert_id"]

    refused = b.delete(f"/api/signals/alerts/{alert_id}")
    assert refused.status_code == 404, (
        f"deleting another account's alert answered {refused.status_code}; "
        "404 is the answer that does not confirm the id exists"
    )
    assert refused.json()["detail"] == "Alert not found"

    still_there = a.get("/api/signals/alerts").json()["alerts"]
    assert [x["id"] for x in still_there] == [alert_id], (
        "the owner's alert must survive another account's delete attempt"
    )

    deleted = a.delete(f"/api/signals/alerts/{alert_id}")
    assert deleted.status_code == 200, deleted.text
    assert a.get("/api/signals/alerts").json()["alerts"] == []


def test_deleting_an_unknown_alert_id_is_404():
    """A stale link answers the same way as another account's id."""
    response = _client("account-a").delete("/api/signals/alerts/does-not-exist")
    assert response.status_code == 404
    assert response.json()["detail"] == "Alert not found"


# ── the service-level rules behind those routes ──────────────────────────────


class TestOwnership:
    def test_scoped_reads_exclude_everyone_else(self):
        svc = RealTimeSignalService()
        mine = svc.create_alert(symbol="XAUUSD", user_id="account-a")
        theirs = svc.create_alert(symbol="XAUUSD", user_id="account-b")

        assert [a.id for a in svc.get_alerts(user_id="account-a")] == [mine.id]
        assert [a.id for a in svc.get_alerts(user_id="account-b")] == [theirs.id]
        # The unscoped read is the engine's own view (metrics, triggering) and
        # still sees the whole store.
        assert {a.id for a in svc.get_alerts()} == {mine.id, theirs.id}

    def test_an_unowned_alert_is_not_shared_into_scoped_reads(self):
        """``None`` is not an owner — it is the reason to hold the record back."""
        svc = RealTimeSignalService()
        legacy = svc.create_alert(symbol="XAUUSD")  # no user_id
        assert legacy.user_id is None

        assert svc.get_alerts(user_id="account-a") == []
        assert [a.id for a in svc.get_alerts()] == [legacy.id]

    def test_get_alert_answers_none_rather_than_guessing_an_owner(self):
        svc = RealTimeSignalService()
        alert = svc.create_alert(symbol="XAUUSD", user_id="account-a")

        assert svc.get_alert(alert.id) is alert
        assert svc.get_alert("nope") is None


class TestTheEngineStillTriggersOwnedAlerts:
    def test_a_users_alert_is_triggered_by_a_matching_signal(self):
        svc = RealTimeSignalService()
        alert = svc.create_alert(
            symbol="XAUUSD", direction=SignalDirection.BUY, min_confidence=0.5, user_id="account-a"
        )

        svc._check_alerts(_signal(confidence=0.9))

        assert alert.triggered_count == 1
        assert alert.last_triggered is not None

    def test_the_trigger_event_names_the_owner(self):
        """The event is how a notification reaches the right account."""
        svc = RealTimeSignalService()
        events: list[tuple[str, dict]] = []
        svc.subscribe(lambda event_type, event: events.append((event_type, event)))

        svc.create_alert(symbol="XAUUSD", direction=SignalDirection.BUY, user_id="account-a")
        svc._check_alerts(_signal(confidence=0.9))

        triggered = [e for e in events if e[0] == "alert_triggered"]
        assert len(triggered) == 1, f"expected one alert_triggered event, got {events}"
        assert triggered[0][1]["data"]["alert"]["user_id"] == "account-a"
