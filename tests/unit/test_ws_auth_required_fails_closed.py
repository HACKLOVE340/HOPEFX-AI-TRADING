# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""WS_AUTH_REQUIRED turns socket authentication OFF only when it says so.

Both readers (`api/ws_live.py` and the Community chat socket) compared the
value to exactly ``"true"``, so ``1``, ``yes`` or ``on`` — the spellings the
rest of the platform accepts as true — silently turned WebSocket
authentication off (third independent review of PR #438). Now only an
explicit false spelling (``0``, ``false``, ``no``, ``off``) disables it; an
unset or empty value, any true spelling and any unrecognised value keep it on,
and an unrecognised value is logged. The parametrised true-spelling and
unrecognised cases failed on 5ef7cb812; the explicit-false and default cases
are positive controls.
"""

from __future__ import annotations

import logging

import pytest

from tests.unit import _community as K

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("value", ["true", "TRUE", "1", "yes", "on", " On "])
def test_true_spellings_require_auth(monkeypatch, value):
    from api.ws_live import ws_auth_required

    monkeypatch.setenv("WS_AUTH_REQUIRED", value)
    assert ws_auth_required() is True


@pytest.mark.parametrize("value", ["false", "FALSE", "0", "no", "off"])
def test_only_false_spellings_turn_it_off(monkeypatch, value):
    from api.ws_live import ws_auth_required

    monkeypatch.setenv("WS_AUTH_REQUIRED", value)
    assert ws_auth_required() is False


def test_unset_or_empty_requires_auth(monkeypatch):
    from api.ws_live import ws_auth_required

    monkeypatch.delenv("WS_AUTH_REQUIRED", raising=False)
    assert ws_auth_required() is True
    monkeypatch.setenv("WS_AUTH_REQUIRED", "")
    assert ws_auth_required() is True


def test_an_unrecognised_value_requires_auth_and_is_logged(monkeypatch, caplog):
    from api.ws_live import ws_auth_required

    monkeypatch.setenv("WS_AUTH_REQUIRED", "flase")
    with caplog.at_level(logging.WARNING):
        assert ws_auth_required() is True
    assert any("WS_AUTH_REQUIRED" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("value", ["1", "yes", "on"])
def test_the_chat_socket_refuses_a_tokenless_client(monkeypatch, value):
    K.install(monkeypatch)
    monkeypatch.setenv("WS_AUTH_REQUIRED", value)
    with K.client().websocket_connect("/ws/chat/general") as ws:
        assert ws.receive_json()["code"] == "AUTH_REQUIRED"
