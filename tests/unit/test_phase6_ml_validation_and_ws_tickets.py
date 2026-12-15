"""Tests for Phase 6 DSR selection-bias promotion guard and single-use 30s WS tickets."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from api.ws_live import _validate_ws_token, consume_ws_ticket, issue_ws_ticket, ws_auth_token
from ml.experiment_tracker import ExperimentStore
from ml.loop.promotion import check_selection_bias


def test_check_selection_bias_refuses_unmeasured_store(tmp_path: Path) -> None:
    store = ExperimentStore(tmp_path / "exp.sqlite")
    ok, info = check_selection_bias(store, entrypoint="gold_har_model", min_dsr=0.95)
    assert ok is False
    assert info["measured"] is False
    assert "reason" in info


def test_ws_ticket_is_single_use_and_works_when_query_jwt_is_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WS_ALLOW_QUERY_TOKEN", "false")
    issued = issue_ws_ticket("trader-42", role="trader", ttl_s=30.0)
    ticket = issued["ticket"]
    assert issued["expires_in_s"] == 30

    fake_ws = SimpleNamespace(headers={}, query_params={"ticket": ticket}, client=SimpleNamespace(host="127.0.0.1"))
    extracted = ws_auth_token(fake_ws)
    assert extracted is not None
    payload = _validate_ws_token(extracted)
    assert payload is not None
    assert payload["sub"] == "trader-42"
    assert payload["auth_via"] == "ws_ticket"

    # Replaying the same ticket must fail closed.
    assert _validate_ws_token(extracted) is None
    assert consume_ws_ticket(ticket) is None

    # Expired ticket must fail closed.
    expired = issue_ws_ticket("trader-42", role="trader", ttl_s=0.0)
    monkeypatch.setattr("time.monotonic", lambda: 1e12)
    assert consume_ws_ticket(expired["ticket"]) is None
