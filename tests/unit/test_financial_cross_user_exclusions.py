"""Focused proof that financial reads never cross an account boundary."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_pnl_engine_is_visible_to_owner_but_not_second_user():
    from api.pnl_dashboard import _get_engine

    engine = SimpleNamespace(_user_id="alice")
    state = SimpleNamespace(hopefx_engine=engine)
    with patch("core.app_state.app_state", state):
        assert _get_engine("alice") is engine
        assert _get_engine("bob") is None


def test_billing_does_not_show_alices_process_broker_to_bob():
    from api import billing

    class _Broker:
        _user_id = "alice"

        @staticmethod
        async def get_account():
            return {"balance": 1234.56, "margin_used": 0.0}

    state = SimpleNamespace(broker=_Broker(), wallet_manager=None)
    users = {"alice": SimpleNamespace(sub="alice"), "bob": SimpleNamespace(sub="bob")}
    with (
        patch("core.app_state.app_state", state),
        patch.object(billing, "_get_subscription_manager", side_effect=RuntimeError("offline")),
    ):
        alice = asyncio.run(billing.get_balance(user=users["alice"]))
        bob = asyncio.run(billing.get_balance(user=users["bob"]))

    assert alice["balance"] == 1234.56
    assert alice["source"] == "broker"
    assert bob["balance"] is None
    assert bob["balance_known"] is False


def test_alert_id_is_hidden_from_a_second_user():
    from api.alerts import _get_owned_alert
    from fastapi import HTTPException

    alert = SimpleNamespace(user_id="alice")
    engine = SimpleNamespace(get_alert=lambda _alert_id: alert)

    assert _get_owned_alert(engine, "a1", "alice") is alert
    with pytest.raises(HTTPException) as exc_info:
        _get_owned_alert(engine, "a1", "bob")
    assert exc_info.value.status_code == 404
