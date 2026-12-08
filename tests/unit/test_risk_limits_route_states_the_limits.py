# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_risk_limits_route_states_the_limits.py
======================================================
F-141 — the order ticket now states the limits before the button, and this proves
the numbers it states are the ones the gate enforces.

`GET /api/trading/risk-limits` exists because the limits were previously visible
only by tripping them: the first sign a trader had of the 2% per-position ceiling
was the refusal ``403 Risk check failed: Size 4250.00 exceeds maximum 2000.00``.
A ticket that reports a limit is making a claim about the server's behaviour, so
the claim is tested here against the same objects the checks read.

Controls:

* **The check list is the gate's own.** ``checks`` equals
  ``risk.pre_trade_gate.GATE_CHECKS`` — the tuple ``PreTradeGate.check()`` verifies
  itself against — so a contract that drifts from the code fails here as well as
  in the gate.
* **A limit is a number only when it was read.** With no risk manager attached
  (the first seconds after a restart, while components start) every config-owned
  limit is ``value: null, measured: false``. It must never fall back to the module
  default 0.05, which would report a 5% ceiling to an account that is refused at
  2% — a wrong number in the most expensive direction, because it invites an order
  that cannot fill.
* **Unmeasured exposure is not zero.** A position without a usable mark is counted
  in ``positions_unmeasured`` and forces ``margin_used``/``open_risk_pct`` to null
  rather than letting a partial sum pass as the book.
* **One basis per figure.** Margin here is 2% of open notional, the basis
  ``GET /api/trading/account`` uses, and the field names that basis; the broker's
  raw ``margin_used`` (0.0 while /account reports 34.08) is not republished.
* **Halt state travels with the limits.** An account whose manager is halted says
  so, so the ticket can refuse to encourage an order.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import trading
from api.auth import TokenPayload, get_current_user
from risk.manager import RiskConfig, RiskManager
from risk.pre_trade_gate import GATE_CHECKS

USER = TokenPayload(sub="01c7f151-b70c-4796-ac3f-d2489c4e9c6d", username="superadmin@hopefx.io", role="superadmin")


class _Position:
    """The shape the broker returns: identity plus a mark that may be missing."""

    def __init__(self, symbol: str, quantity: float, current_price: float | None) -> None:
        self.symbol = symbol
        self.quantity = quantity
        self.current_price = current_price
        self.entry_price = current_price or 0.0
        self.unrealized_pnl = 0.0


class _Resolution:
    isolated = False
    broker = None


class _FakeState:
    def __init__(self, risk_manager: object | None) -> None:
        self.risk_manager = risk_manager


def _client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    risk_manager: object | None,
    positions: list | dict | None = None,
    fail_method: str | None = None,
    positions_unavailable: bool = False,
    account_info: object | None = None,
) -> TestClient:
    app = FastAPI()
    app.include_router(trading.router)
    app.dependency_overrides[get_current_user] = lambda: USER

    async def _user_broker_call(user_id, method, *args, **kwargs):
        if method == fail_method:
            raise TimeoutError("injected broker read failure")
        if method == "get_account_info":
            return account_info if account_info is not None else {"equity": 100_000.0, "balance": 100_000.0}
        if method == "get_positions":
            return None if positions_unavailable else (positions if positions is not None else [])
        return None

    async def _resolve(user_id):
        return _Resolution()

    monkeypatch.setattr(trading, "app_state", _FakeState(risk_manager), raising=False)
    monkeypatch.setattr(trading, "_user_broker_call", _user_broker_call)
    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    return TestClient(app)


class _Account:
    """The dataclass shape some brokers return instead of a dict."""

    def __init__(self, equity: float) -> None:
        self.equity = equity
        self.balance = equity


def _limits(body: dict) -> dict:
    return {row["key"]: row for row in body["limits"]}


def test_the_check_list_is_the_gates_published_sequence(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, risk_manager=RiskManager(config=RiskConfig(), initial_balance=100_000.0))

    body = client.get("/api/trading/risk-limits").json()

    assert body["checks"] == list(GATE_CHECKS)
    assert body["diagnostics"]["enforces_size_limit"] is True


def test_the_reported_ceiling_is_the_one_that_refused_the_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """2% of a 100k account is the 2000.00 in `Size 4250.00 exceeds maximum 2000.00`."""
    manager = RiskManager(
        config=RiskConfig(max_position_size_pct=0.02, daily_loss_limit_pct=0.05, max_drawdown_pct=0.10),
        initial_balance=100_000.0,
    )
    client = _client(monkeypatch, risk_manager=manager)

    body = client.get("/api/trading/risk-limits").json()
    rows = _limits(body)

    assert rows["max_position_size_pct"]["value"] == pytest.approx(2.0)
    assert rows["max_position_size_pct"]["measured"] is True
    assert rows["max_open_positions"]["value"] == manager._config.max_open_positions
    assert "RiskConfig" in rows["max_position_size_pct"]["source"]


def test_an_unreadable_limit_is_never_a_number(monkeypatch: pytest.MonkeyPatch) -> None:
    """Injected defect: no risk manager attached (the window right after a restart).

    A fallback to the module default would report 5% to an account refused at 2%.
    """
    client = _client(monkeypatch, risk_manager=None)

    body = client.get("/api/trading/risk-limits").json()
    rows = _limits(body)

    for key in ("max_position_size_pct", "max_open_positions", "max_daily_loss_pct", "max_drawdown_pct"):
        assert rows[key]["value"] is None, f"{key} invented a value while unreadable"
        assert rows[key]["measured"] is False
        assert rows[key]["source"] == "unreadable"
    assert body["diagnostics"]["note"], "the response must explain why the limits are unavailable"


def test_the_hard_risk_cap_is_reported_from_the_gate_module(monkeypatch: pytest.MonkeyPatch) -> None:
    """The <1% risk-per-trade cap lives in the gate, not the config, and is always readable."""
    client = _client(monkeypatch, risk_manager=None)

    rows = _limits(client.get("/api/trading/risk-limits").json())

    assert rows["risk_per_trade_cap"]["value"] == pytest.approx(1.0)
    assert rows["risk_per_trade_cap"]["measured"] is True
    assert "pre_trade_gate" in rows["risk_per_trade_cap"]["source"]


def test_an_unmarked_position_is_counted_not_zeroed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Injected defect: one of two positions has no mark — the book is a floor, not a total."""
    positions = [_Position("XAUUSD", 0.5, 3300.0), _Position("EURUSD", 50.0, None)]
    client = _client(
        monkeypatch,
        risk_manager=RiskManager(config=RiskConfig(), initial_balance=100_000.0),
        positions=positions,
    )

    used = client.get("/api/trading/risk-limits").json()["used"]

    assert used["positions_measured"] == 1
    assert used["positions_unmeasured"] == 1
    assert used["gross_notional"] is None, "a partial sum must not be called the book"
    assert used["measured_gross_notional"] == pytest.approx(1650.0)
    assert used["largest_position_pct"] is None, "the unreadable position could be the largest"
    assert used["margin_used"] is None
    assert used["open_risk_pct"] is None


def test_margin_is_the_brokers_reported_figure(monkeypatch: pytest.MonkeyPatch) -> None:
    """Re-pinned (WP-H): this asserted a flat 2% of notional for every instrument.

    Margin is now what the account's broker reports (the paper broker from
    core.contract_spec), and unknown when it reports none.
    """
    positions = [_Position("XAUUSD", 0.5, 3300.0), _Position("EURUSD", 50.0, 1.08)]
    client = _client(
        monkeypatch,
        risk_manager=RiskManager(config=RiskConfig(), initial_balance=100_000.0),
        positions=positions,
        account_info={"equity": 100_000.0, "balance": 100_000.0, "margin_used": 34.08, "margin_available": 99_965.92},
    )

    used = client.get("/api/trading/risk-limits").json()["used"]
    gross = 0.5 * 3300.0 + 50.0 * 1.08

    assert used["gross_notional"] == pytest.approx(gross)
    assert used["margin_used"] == pytest.approx(34.08)
    assert used["margin_rate"] is None
    assert "broker" in used["margin_basis"]
    assert used["open_risk_pct"] == pytest.approx(round(gross / 100_000.0 * 100.0, 2))
    assert "/api/trading/account" in used["open_risk_basis"]
    assert used["largest_position_pct"] == pytest.approx(round(1650.0 / 100_000.0 * 100.0, 3))


def test_margin_the_broker_does_not_report_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, risk_manager=None, positions=[_Position("XAUUSD", 1.0, 3300.0)])
    assert client.get("/api/trading/risk-limits").json()["used"]["margin_used"] is None


def test_account_info_as_a_dataclass_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """`get_account_info` returns a dict on some brokers and an object on others."""
    client = _client(
        monkeypatch,
        risk_manager=RiskManager(config=RiskConfig(), initial_balance=100_000.0),
        account_info=_Account(equity=42_000.0),
    )

    used = client.get("/api/trading/risk-limits").json()["used"]

    assert used["equity"] == pytest.approx(42_000.0)


def test_a_halted_manager_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = RiskManager(config=RiskConfig(), initial_balance=100_000.0)
    manager._halt = True
    manager._halt_reason = "max drawdown breached"
    client = _client(monkeypatch, risk_manager=manager)

    used = client.get("/api/trading/risk-limits").json()["used"]

    assert used["halted"] is True
    assert used["halt_reason"] == "max drawdown breached"


def test_missing_equity_does_not_become_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    """Injected defect: an account snapshot without equity must not read as a $0 account."""
    client = _client(
        monkeypatch,
        risk_manager=RiskManager(config=RiskConfig(), initial_balance=100_000.0),
        positions=[_Position("XAUUSD", 0.5, 3300.0)],
        account_info={"balance": 0.0},
    )

    used = client.get("/api/trading/risk-limits").json()["used"]

    assert used["equity"] is None
    assert used["open_risk_pct"] is None
    assert used["largest_position_pct"] is None


@pytest.mark.parametrize("fault", ["timeout", "missing", "malformed"])
def test_an_unreadable_positions_list_is_not_a_flat_account(monkeypatch, fault) -> None:
    client = _client(
        monkeypatch,
        risk_manager=None,
        fail_method="get_positions" if fault == "timeout" else None,
        positions_unavailable=fault == "missing",
        positions={"error": "unavailable"} if fault == "malformed" else None,
    )

    used = client.get("/api/trading/risk-limits").json()["used"]

    assert used["open_positions"] is None
    assert used["positions_known"] is False
    for key in ("gross_notional", "measured_gross_notional", "margin_used", "open_risk_pct", "largest_position_pct"):
        assert used[key] is None, f"{key} must not imply a flat book after a {fault}"
    assert used["positions_note"], "name the failed read rather than inventing a zero"
    assert used["equity"] == 100_000.0, "one failed read must not discard an independent good read"


def test_a_failed_account_read_does_not_discard_the_positions(monkeypatch) -> None:
    client = _client(
        monkeypatch,
        risk_manager=None,
        fail_method="get_account_info",
        positions=[_Position("XAUUSD", 0.5, 3300.0)],
    )
    used = client.get("/api/trading/risk-limits").json()["used"]
    assert used["equity"] is None
    assert used["open_positions"] == 1
    assert used["positions_known"] is True
    assert used["gross_notional"] == 1650.0
    assert used["open_risk_pct"] is None
    assert used["equity_note"]


def test_a_confirmed_empty_list_really_is_a_measured_zero(monkeypatch) -> None:
    # Margin is the broker's figure (WP-H); an empty book reports 0.
    client = _client(
        monkeypatch,
        risk_manager=None,
        positions=[],
        account_info={"equity": 100_000.0, "balance": 100_000.0, "margin_used": 0.0, "margin_available": 100_000.0},
    )
    used = client.get("/api/trading/risk-limits").json()["used"]
    assert used["positions_known"] is True
    assert used["open_positions"] == 0
    assert used["gross_notional"] == 0
    assert used["margin_used"] == 0
    assert used["open_risk_pct"] == 0


def test_balance_is_not_equity_when_equity_is_absent(monkeypatch) -> None:
    client = _client(monkeypatch, risk_manager=None, account_info={"balance": 100_000.0})
    used = client.get("/api/trading/risk-limits").json()["used"]
    assert used["equity"] is None, "balance cannot stand in for an unmeasured equity value"
    assert used["equity_note"]


def test_a_reported_zero_equity_is_not_a_missing_measurement(monkeypatch) -> None:
    client = _client(monkeypatch, risk_manager=None, account_info={"equity": 0.0, "balance": 100_000.0})
    used = client.get("/api/trading/risk-limits").json()["used"]
    assert used["equity"] == 0.0
    assert used["open_risk_pct"] is None, "zero equity cannot be a divisor"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), True])
def test_non_numeric_equity_does_not_make_the_response_unserializable(monkeypatch, bad) -> None:
    client = _client(monkeypatch, risk_manager=None, account_info={"equity": bad, "balance": 100_000.0})
    response = client.get("/api/trading/risk-limits")
    assert response.status_code == 200
    assert response.json()["used"]["equity"] is None


def test_dict_positions_use_the_same_measurements_as_objects(monkeypatch) -> None:
    client = _client(
        monkeypatch,
        risk_manager=None,
        positions=[
            {"current_price": 3300.0, "quantity": 0.5},
            {"current_price": 1.08, "size": 50.0},
        ],
    )
    used = client.get("/api/trading/risk-limits").json()["used"]
    assert used["positions_measured"] == 2
    assert used["positions_unmeasured"] == 0
    assert used["gross_notional"] == pytest.approx(1704.0)


@pytest.mark.parametrize("mark,qty", [(float("inf"), 1), (3300, float("inf")), (True, 1), (3300, True), (1e308, 1e308)])
def test_invalid_or_overflowing_notional_is_not_exposure(monkeypatch, mark, qty) -> None:
    client = _client(monkeypatch, risk_manager=None, positions=[_Position("XAUUSD", qty, mark)])
    response = client.get("/api/trading/risk-limits")
    assert response.status_code == 200
    used = response.json()["used"]
    assert used["positions_unmeasured"] == 1
    assert used["gross_notional"] is None
    assert used["margin_used"] is None
    assert used["largest_position_pct"] is None
