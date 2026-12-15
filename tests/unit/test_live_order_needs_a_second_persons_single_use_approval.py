"""A live order passes only with a single-use, unexpired approval from a second person for that exact order.

Measured 2026-12-13 before the change:

* ``api/trading.py::_check_authority_ladder`` built a fresh ``AuthorityGate`` per call,
  whose token table was empty, so a token genuinely issued by
  ``POST /api/nucleus/authority/approval`` was refused ("No approval token found"),
  and ``OrderRequest`` had no field to carry one. Every live order was refused, with no
  legitimate way through; the existing factor test patched ``AuthorityGate.check``.
* The gate's action was ``place_order:<SYMBOL>``: one token passed a 1-lot and a 500-lot
  order alike, either side.
* ``ApprovalToken`` records no approver, so the account placing the order could have
  approved it itself (owner directive 16 forbids self-approval at financial sites).

The pure rule lives in ``ai/authority/order_approval.py`` and is tested here without
the web stack; the route wiring is tested below when FastAPI is installed.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from ai.authority.ladder import AuthorityError
from ai.authority.order_approval import (
    authorize_live_order,
    check_order_approval_record,
    order_approval_action,
)

NOW = 1_800_000_000.0


def _record(**over):
    base = {
        "action": "place_order:XAUUSD:buy:0.5",
        "granted_level": "restricted",
        "operator_id": "trader-1",
        "approver_id": "admin-2",
        "created_at": NOW - 10,
        "expires_at": NOW + 290,
    }
    base.update(over)
    return base


def _store(*records):
    """An atomic single-use store: a token can be taken once."""
    held = dict(records)

    def consume(token):
        return held.pop(token, None)

    return consume


def _authorize(consume, token="tok", **order):
    args = {"symbol": "XAUUSD", "side": "buy", "quantity": 0.5}
    args.update(order)
    return authorize_live_order(token, placer_id="trader-1", consume=consume, now=NOW, **args)


# ── the action names the whole order ────────────────────────────────────────


def test_the_action_binds_symbol_side_and_exact_quantity():
    assert order_approval_action("xau_usd", "BUY", "0.50") == "place_order:XAUUSD:buy:0.5"
    assert order_approval_action("XAUUSD", "sell", 2) == "place_order:XAUUSD:sell:2"
    with pytest.raises(AuthorityError):
        order_approval_action("XAUUSD", "hold", 1)
    with pytest.raises(AuthorityError):
        order_approval_action("XAUUSD", "buy", float("nan"))


def test_a_valid_approval_passes_once_and_never_again():
    consume = _store(("tok", _record()))
    assert _authorize(consume)["approver_id"] == "admin-2"
    with pytest.raises(AuthorityError, match="not found, already used"):
        _authorize(consume)


@pytest.mark.parametrize(
    "order",
    [{"quantity": 500}, {"side": "sell"}, {"symbol": "EURUSD"}],
    ids=["bigger size", "other side", "other symbol"],
)
def test_an_approval_for_one_order_does_not_pass_another(order):
    consume = _store(("tok", _record()))
    with pytest.raises(AuthorityError, match="not this order"):
        _authorize(consume, **order)
    # and it is spent: the refused token cannot be retried for the right order
    with pytest.raises(AuthorityError, match="already used"):
        _authorize(consume)


# ── two people, one account, one level, one time ────────────────────────────


def test_an_account_cannot_approve_its_own_live_order():
    with pytest.raises(AuthorityError, match="cannot approve its own"):
        _authorize(_store(("tok", _record(approver_id="trader-1"))))


@pytest.mark.parametrize("approver", [None, "", "  ", 7])
def test_an_approval_that_does_not_name_its_approver_is_refused(approver):
    rec = _record(approver_id=approver)
    with pytest.raises(AuthorityError, match="second person"):
        _authorize(_store(("tok", rec)))


def test_a_token_from_todays_issuer_is_refused_because_it_records_no_approver():
    """What /authority/approval writes today: operator == issuer, no approver_id."""
    rec = _record()
    del rec["approver_id"]
    with pytest.raises(AuthorityError, match="second person"):
        _authorize(_store(("tok", rec)))


def test_an_approval_for_another_account_is_refused():
    with pytest.raises(AuthorityError, match="different account"):
        _authorize(_store(("tok", _record(operator_id="someone-else"))))


@pytest.mark.parametrize("level", ["execute_approved", "observe", None])
def test_only_the_restricted_level_authorises_a_live_order(level):
    with pytest.raises(AuthorityError, match="restricted"):
        _authorize(_store(("tok", _record(granted_level=level))))


@pytest.mark.parametrize("expiry", [NOW, NOW - 1, float("inf"), float("nan"), None, "soon"])
def test_an_expired_or_unreadable_expiry_is_refused(expiry):
    with pytest.raises(AuthorityError, match="expir"):
        _authorize(_store(("tok", _record(expires_at=expiry))))


@pytest.mark.parametrize("token", [None, "", "   ", 123])
def test_no_token_is_refused_without_touching_the_store(token):
    calls = []

    def consume(t):
        calls.append(t)
        return _record()

    with pytest.raises(AuthorityError, match="needs an approval token"):
        _authorize(consume, token=token)
    assert calls == []


def test_a_store_that_cannot_decide_refuses():
    def broken(_token):
        raise ConnectionError("db down")

    with pytest.raises(AuthorityError, match="could not be read"):
        _authorize(broken)


def test_a_record_check_with_nothing_found_is_refused():
    with pytest.raises(AuthorityError):
        check_order_approval_record(None, placer_id="trader-1", symbol="XAUUSD", side="buy", quantity=0.5)


# ── the route wiring (needs the web stack) ──────────────────────────────────


def _live_user():
    return SimpleNamespace(sub="trader-1", role="trader", two_factor_verified=True)


def _order(**over):
    from api.trading import OrderRequest

    fields = {"symbol": "XAUUSD", "side": "buy", "quantity": 0.5, "approval_token": "tok"}
    fields.update(over)
    return OrderRequest(**fields)


@pytest.fixture
def trading(monkeypatch):
    pytest.importorskip("fastapi")
    from api import trading as module

    monkeypatch.setenv("BROKER_TYPE", "live")
    return module


def test_the_route_takes_the_approval_from_the_shared_store(trading, monkeypatch):
    live = {"tok": _record(expires_at=time.time() + 300, created_at=time.time())}
    monkeypatch.setattr(trading, "_consume_order_approval", lambda token, user: live.pop(token, None))
    trading._check_authority_ladder(_live_user(), _order())
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as again:
        trading._check_authority_ladder(_live_user(), _order())
    assert again.value.status_code == 403
    assert "already used" in str(again.value.detail)


def test_the_route_refuses_an_order_larger_than_the_approval(trading, monkeypatch):
    from fastapi import HTTPException

    live = {"tok": _record(expires_at=time.time() + 300)}
    monkeypatch.setattr(trading, "_consume_order_approval", lambda token, user: live.pop(token, None))
    with pytest.raises(HTTPException) as refusal:
        trading._check_authority_ladder(_live_user(), _order(quantity=5))
    assert refusal.value.status_code == 403


def test_the_token_never_reaches_a_dump_or_a_log_line(trading):
    order = _order()
    assert "approval_token" not in order.model_dump()
    assert "tok" not in repr(order)


def test_paper_orders_never_read_the_store(trading, monkeypatch):
    monkeypatch.setenv("BROKER_TYPE", "paper")
    calls = []
    monkeypatch.setattr(trading, "_consume_order_approval", lambda *a: calls.append(a))
    assert trading._check_authority_ladder(SimpleNamespace(sub="u", two_factor_verified=False), _order()) is None
    assert calls == []
