# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The modify path is now a risk decision, and this file is what proves it.

`RiskManager.check_modify_order` had been written, unit-tested, documented, and never called: the
register entry `RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER` recorded that no file outside
`risk/` and `tests/` referenced it, which meant `PATCH /api/trading/orders/{id}` — and the GraphQL
`modifyOrder` mutation sharing it — sent a stop widening or a quantity multiply straight to the
venue. That is the exact hole the ceiling logic exists to close, standing open one method away from a
green test suite nobody ran.

These tests drive **the route function**, with a real `RiskManager` (real `RiskConfig`, real
effective-ceiling resolution, real reconciler latch, real override-grant reading) and real broker
dataclasses (`brokers.base.Position`, `brokers.base.AccountInfo`). The venue is the only double,
because the sole venue in this repo implementing `modify_order` is `brokers/mt5_bridge.py`, which
needs a running terminal server. What that buys, and what it does not:

* **proved** — the gate consults the resolved ceiling, refuses before the venue is contacted, leaves
  the venue untouched on a refusal, honours the "position state unknown" latch, refuses rather than
  guessing when an exposure is ambiguous or unmeasurable, and lets a within-limits move through (the
  last is what stops the rest of this file being theatre: a gate that always refuses passes it all);
* **not proved** — that MT5's `modify_order` honours the ticket semantics assumed here, or that a
  live venue's actual fill agrees with the position record consulted. That needs the venue, and no
  amount of double-ing one here changes that.

Two claims are asserted rather than narrated because they bound the severity of the fix: the paper
broker implements no `modify_order` at all (so a paper deployment answers 501 before any risk
question — the hole was live-venue-only), and no call site in `api/` reaches a venue's `modify_order`
except through the gated function, which is the shape-of-wiring check that would have caught the
original omission.
"""

from __future__ import annotations

import ast
import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException

from api import trading
import risk.manager as manager_mod
from brokers.base import AccountInfo, Order, OrderSide, OrderType, Position
from risk.manager import RiskConfig, RiskManager

REPO = Path(__file__).resolve().parents[2]

# balance/equity 10_000, ceiling 2 % -> 200 of risk allowed. 2 units against a 150-point stop is 300
# (3 %) -> refused; against a 50-point stop it is 100 (1 %) -> permitted. Entry 2000.0, so SL 1850
# widens past the limit and SL 1950 does not. Every number in this file is derived from those two.
EQUITY = 10_000.0
ENTRY = 2_000.0
QTY = 2.0
WIDENED_SL = 1_850.0
TIGHTENED_SL = 1_950.0


def _position(
    *,
    ident: str = "ord-1",
    symbol: str = "XAUUSD",
    stop: float | None = 1_900.0,
    entry: float = ENTRY,
    quantity: float = QTY,
) -> Position:
    return Position(
        symbol=symbol,
        side=OrderSide.BUY,
        quantity=quantity,
        entry_price=entry,
        current_price=entry,
        unrealized_pnl=0.0,
        stop_loss=stop,
        id=ident,
    )


class _Venue:
    """A broker that supports modification, recording every request made of it.

    `calls` is the point of the whole double: a "refusal" that still reached the venue is not a
    guard, and the only way to tell those apart is to ask the venue whether anyone spoke to it.
    """

    def __init__(
        self,
        *,
        positions: list[Position] | None = None,
        order: Order | None = None,
        account: AccountInfo | None = None,
        with_market_price: bool = True,
    ) -> None:
        self._positions = _positions_default() if positions is None else positions
        self._order = order
        self._account = account or AccountInfo(
            balance=EQUITY,
            equity=EQUITY,
            margin_used=0.0,
            margin_available=EQUITY,
            positions_count=len(self._positions),
        )
        self.with_market_price = with_market_price
        self.calls: list[str] = []
        self.modify_kwargs: dict[str, Any] | None = None
        self.initial_balance = EQUITY

    def get_positions(self) -> list[Position]:
        self.calls.append("get_positions")
        return list(self._positions)

    def get_order(self, order_id: str) -> Order | None:
        self.calls.append(f"get_order:{order_id}")
        return self._order

    def get_account_info(self) -> AccountInfo:
        self.calls.append("get_account_info")
        return self._account

    def get_market_price(self, symbol: str) -> float:
        if not self.with_market_price:
            # A venue that cannot answer is modelled as one that refuses, because that is what
            # `brokers/mt5_bridge.py` does -- and `HTTPException` is the one failure type the gate
            # must swallow into "unmeasurable" rather than let escape as a 500.
            raise HTTPException(status_code=503, detail="no price")
        self.calls.append(f"get_market_price:{symbol}")
        return ENTRY

    def modify_order(self, order_id: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(f"modify_order:{order_id}")
        self.modify_kwargs = kwargs
        return {"status": "modified", "order_id": order_id}


def _positions_default() -> list[Position]:
    return [_position()]


def _account(**overrides: Any) -> AccountInfo:
    base: dict[str, Any] = dict(
        balance=EQUITY, equity=EQUITY, margin_used=0.0, margin_available=EQUITY, positions_count=1
    )
    base.update(overrides)
    return AccountInfo(**base)


class _Store:
    """The sync store `risk.manager`'s override provider is expected to return."""

    def __init__(self, values: dict[str, str]) -> None:
        self.values = values

    def get(self, key: str) -> str | None:
        return self.values.get(key)


def _wire(
    monkeypatch: pytest.MonkeyPatch,
    venue: Any,
    *,
    config: RiskConfig | None = None,
    seed_personal: bool = False,
) -> RiskManager:
    """Install a real `RiskManager` as `app_state.risk_manager`, wired to this venue, and return it.

    By default the account's `_personal_risk_manager` is left unset, so `_risk_authority_for` builds
    one the way production does -- which is what makes the latch test below able to fail: the
    reconciler latches the *platform* instance, and a gate that consulted only the freshly built
    personal one would find a permanently clean latch. `seed_personal=True` is offered for tests that
    want the two to be the same object.
    """
    manager = RiskManager(config=config or RiskConfig(max_position_size_pct=0.02), initial_balance=EQUITY)
    if seed_personal:
        venue._personal_risk_manager = manager
    monkeypatch.setattr(
        trading, "app_state", type("S", (), {"risk_manager": manager, "broker": venue, "price_engine": None})()
    )
    monkeypatch.setattr(trading, "_check_kill_switch", lambda: None)
    # Unwired by default: an inherited grant from another test in the same process would silently
    # widen every ceiling assertion below.
    monkeypatch.setattr(manager_mod, "_risk_override_provider", None)
    return manager


def _patch_account(monkeypatch: pytest.MonkeyPatch, venue: Any, *, isolated: bool = True) -> None:
    """Point the route at this venue, the way `core.account_registry` would.

    Both seams are patched: the route calls `_resolve_account`, and other code in the same request
    graph reaches the registry directly. Patching only the first leaves a test resolving a different
    account than the one it inspects, which is an unit test in costume.
    """
    resolution = type("R", (), {"isolated": isolated, "broker": venue, "user_id": "u-1"})()

    async def resolve(_user_id: str) -> Any:
        return resolution

    monkeypatch.setattr(trading, "_resolve_account", resolve)

    class Registry:
        async def resolve(self, _user_id: str) -> Any:
            return resolution

    monkeypatch.setattr("core.account_registry.get_account_registry", lambda: Registry())


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _ceiling_cited() -> re.Pattern[str]:
    # A refusal that does not name its limit is a mood, not a measurement.
    return re.compile(r"(?:max(?:imum)?|limit|>|>)\s*2(?:\.0+)?\s*%?", re.I)


# ─────────────────────────────────── the refusal, and its scope ───────────────────────────────────
def test_a_widened_stop_beyond_the_ceiling_is_refused_before_the_venue_is_asked(monkeypatch):
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))

    assert excinfo.value.status_code == 403, excinfo.value.detail
    detail = str(excinfo.value.detail)
    assert "3.00%" in detail, detail  # 150 points x 2 units / 10_000 = 3 %
    assert _ceiling_cited().search(detail), f"the refusal must name the ceiling it applied: {detail}"
    assert venue.modify_kwargs is None, "a refused modify must not have reached the venue"


def test_a_stop_move_within_the_ceiling_reaches_the_venue(monkeypatch):
    """Non-vacuity: the gate has to be capable of saying yes."""
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    out = _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": TIGHTENED_SL}))

    assert out["status"] == "ok", out
    assert venue.modify_kwargs == {"stop_loss": TIGHTENED_SL}, venue.modify_kwargs
    stop_gate = next(g for g in out["risk_gates"] if g["gate"] == "modify_stop_risk_gate")
    assert stop_gate["decision"] == "permit", stop_gate


def test_the_ceiling_applied_is_the_resolved_one_not_the_trackers_env_default(monkeypatch):
    """The Phase-1 fix, witnessed through the caller that made it unreachable before.

    `DrawdownTracker.check_modify` used to re-derive its ceiling from `RISK_MAX_POSITION_SIZE_PCT`
    whatever `RiskConfig` said, so a deployment configuring 10 % under the *manager's* name while a
    0.1 % value sat under that env var was measured at 0.1 % on modify. A 3 % stop move is inside the
    resolved number (min of the 5 % default and config 10 %) and outside 0.1 %: those two results
    distinguish the fix from the bug, and this route is the only place the difference is reachable.
    """
    monkeypatch.setenv("RISK_MAX_POSITION_SIZE_PCT", "0.001")
    monkeypatch.delenv("RISK_MAX_POSITION_PCT", raising=False)
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue, config=RiskConfig(max_position_size_pct=0.10))

    assert manager.effective_position_cap_pct()[0] == pytest.approx(0.05)
    out = _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))
    assert out["status"] == "ok", out
    assert venue.modify_kwargs == {"stop_loss": WIDENED_SL}


def test_a_stored_superadmin_grant_lifts_neither_modify_nor_sizing(monkeypatch):
    """One grant, two paths, and neither moves.

    Re-pinned 2026-11-29: this was `test_a_superadmin_grant_that_lifts_the_cap_lifts_modify_as_well_
    as_sizing`, asserting that a live 4 % grant let the widened stop through. The owner declined that
    widening for the merged branch (held back from e283a479d), so the same request is refused 403
    with or without the grant, and nothing reaches the venue.
    """
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    with pytest.raises(Exception) as before:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))
    assert before.value.status_code == 403, before.value.detail

    payload = {"max_position_size_pct": 0.04, "expires_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat()}
    _grant(monkeypatch, _Store({manager_mod._RISK_OVERRIDE_KEY: json.dumps(payload)}))
    assert manager.risk_override()["state"] == "live", "the grant is well-formed"
    assert manager.effective_position_cap_pct() == (
        pytest.approx(min(manager_mod._MAX_POSITION_PCT, manager._config.max_position_size_pct)),
        None,
    )

    with pytest.raises(Exception) as after:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))
    assert after.value.status_code == 403, after.value.detail
    assert venue.modify_kwargs is None, "a refused modify must not have reached the venue"


def _grant(monkeypatch: pytest.MonkeyPatch, store: _Store) -> None:
    monkeypatch.setattr(manager_mod, "_risk_override_provider", lambda: store)


@pytest.mark.parametrize(("quantity", "expected"), [(0.05, True), (3.0, False), (12.0, False)])
def test_a_resize_is_answered_exactly_as_the_open_gate_would_answer_it(monkeypatch, quantity, expected):
    """The invariant, not an arbitrary line: a modify cannot smuggle in a size the submit path refuses.

    `can_open_position` caps notional at `equity x max_position_size_pct`, which at 2 % of 10_000 is
    200 -- brutally tight, and *the app's existing answer* to "how big may a position be". The point
    of this test is not whether 200 is a sensible number (it is a deployment's `RiskConfig` decision)
    but that the modify path and the open path cannot disagree about it: 3 units is refused on the way
    in and refused on the way up, and a resize nobody would refuse goes through and reaches the venue.
    """
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    notional = quantity * ENTRY
    direct_ok, direct_reason = manager.can_open_position(notional)
    assert direct_ok is expected, f"the open gate itself moved: {notional} -> {direct_reason}"

    if expected:
        out = _run(trading.modify_order_for_user("ord-1", "u-1", {"quantity": quantity, "price": ENTRY}))
        assert out["status"] == "ok", out
        assert venue.modify_kwargs == {"quantity": quantity, "price": ENTRY}
        size_gate = next(g for g in out["risk_gates"] if g["gate"] == "modify_size_gate")
        assert size_gate["decision"] == "permit", size_gate
        assert f"{notional:.2f}" in size_gate["reason"], size_gate
    else:
        with pytest.raises(Exception) as excinfo:
            _run(trading.modify_order_for_user("ord-1", "u-1", {"quantity": quantity, "price": ENTRY}))
        assert excinfo.value.status_code == 403, excinfo.value.detail
        assert "exceeds maximum" in str(excinfo.value.detail), (
            f"expected the same words the open gate uses, got {excinfo.value.detail!r}"
        )
        assert venue.modify_kwargs is None, "a refused resize must not have reached the venue"


def test_a_stop_move_is_not_refused_for_the_sake_of_a_missing_price(monkeypatch):
    """The over-refusal this gate could have shipped with, pinned out of existence.

    Gating size on "a quantity is knowable" rather than "a quantity is changing" made every
    stop-only modify demand a reference price, so a market order on a deployment without a price
    engine got a 503 about arithmetic it never asked for. The size question is answered only when
    this request changes size; a stop move is measured on its own terms.
    """
    venue = _Venue(with_market_price=False)
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    out = _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": TIGHTENED_SL}))
    assert out["status"] == "ok", out
    assert not [c for c in venue.calls if c.startswith("get_market_price")], (
        f"a stop-only change has no business asking for a price: {venue.calls}"
    )
    assert [g["gate"] for g in out["risk_gates"]] == [
        "risk_manager_halt",
        "modify_position_state",
        "modify_stop_risk_gate",
    ], out["risk_gates"]


def test_a_nonsense_quantity_is_refused_rather_than_coerced(monkeypatch):
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"quantity": -4.0}))

    assert excinfo.value.status_code == 422, excinfo.value.detail
    assert "positive finite" in str(excinfo.value.detail)
    assert venue.modify_kwargs is None


# ──────────────────────── what cannot be measured is refused, never passed ────────────────────────
def test_an_unreconciled_position_state_refuses_the_modify(monkeypatch):
    """The reconciler latches the *platform* manager; an isolated account trades on a personal one.

    Reading only the swapped-in instance is the fail-open this test exists for: the personal manager
    is built lazily inside `_risk_authority_for`, so its latch has never been touched and would
    report "certain" through any reconnect. The gate consults both, and this asserts the refusal that
    only the platform instance knows about.
    """
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)
    assert venue.__dict__.get("_personal_risk_manager") is None, (
        "the harness seeded the personal manager; the platform/personal split this test targets is gone"
    )
    manager.mark_position_state_unknown("broker reconnect in progress")

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))

    assert excinfo.value.status_code == 503, excinfo.value.detail
    assert "position state is unknown" in str(excinfo.value.detail)
    assert "broker reconnect in progress" in str(excinfo.value.detail)
    assert venue.modify_kwargs is None
    assert venue.calls == [], f"an unmeasurable exposure must not have read the venue at all: {venue.calls}"


def test_the_personal_managers_own_latch_is_honoured_too(monkeypatch):
    """Both directions, so "consult both" is not a claim about one of them."""
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue, seed_personal=True)
    venue._personal_risk_manager.mark_position_state_unknown("per-account reconciliation pending")

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))
    assert excinfo.value.status_code == 503, excinfo.value.detail
    assert "per-account reconciliation pending" in str(excinfo.value.detail)


def test_an_ambiguous_exposure_is_refused_rather_than_picked(monkeypatch):
    venue = _Venue(
        positions=[_position(ident=""), _position(ident="")],
        order=Order(id="ord-1", symbol="XAUUSD", side=OrderSide.BUY, type=OrderType.MARKET, quantity=QTY),
    )
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))

    assert excinfo.value.status_code == 409, excinfo.value.detail
    assert "2 open positions on XAUUSD" in str(excinfo.value.detail)
    assert "guessing" in str(excinfo.value.detail)
    assert venue.modify_kwargs is None


def test_a_stop_move_with_no_price_anywhere_is_refused_as_unmeasurable(monkeypatch):
    venue = _Venue(
        with_market_price=False,
        positions=[_position(entry=0.0, stop=None)],
        order=Order(id="ord-1", symbol="XAUUSD", side=OrderSide.BUY, type=OrderType.MARKET, quantity=QTY),
    )
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))

    assert excinfo.value.status_code == 503, excinfo.value.detail
    assert "no entry price" in str(excinfo.value.detail), excinfo.value.detail
    assert venue.modify_kwargs is None


def test_an_unreadable_account_refuses_rather_than_measuring_risk_against_zero(monkeypatch):
    venue = _Venue(account=_account(balance=0.0, equity=0.0))
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))

    assert excinfo.value.status_code == 503, excinfo.value.detail
    assert "account state unreadable" in str(excinfo.value.detail)
    assert venue.modify_kwargs is None


def test_a_halted_platform_risk_manager_refuses_the_modify_too(monkeypatch):
    """Extracting `_risk_authority_for` must not have dropped the halt from this path."""
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)
    manager._halt = True
    manager._halt_reason = "emergency stop engaged by ops"

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": TIGHTENED_SL}))

    assert excinfo.value.status_code == 403, excinfo.value.detail
    assert "emergency stop engaged by ops" in str(excinfo.value.detail)
    assert venue.modify_kwargs is None


def test_the_decision_is_made_before_the_venue_is_called(monkeypatch):
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": TIGHTENED_SL}))

    modify_at = venue.calls.index("modify_order:ord-1")
    reads_first = [c for c in venue.calls[:modify_at] if c.startswith(("get_positions", "get_account_info"))]
    assert reads_first, f"the risk reads must precede the modify; got {venue.calls}"


def test_the_risk_gates_travel_in_the_response_so_a_decision_can_be_read_back(monkeypatch):
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    out = _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": TIGHTENED_SL}))
    names = [g["gate"] for g in out["risk_gates"]]
    for expected in ("risk_manager_halt", "modify_position_state", "modify_stop_risk_gate"):
        assert expected in names, names
    assert all({"gate", "decision", "reason"} <= set(g) for g in out["risk_gates"]), out["risk_gates"]


def test_the_pip_convention_is_stated_rather_than_inherited_from_whichever_body_answers(monkeypatch):
    """`check_modify_order` defaults pip_value to 10.0; the tracker's default is 1.0.

    A caller omitting the argument gets ten times the risk measured one way or the other, so the
    route passes 1.0 explicitly. If that argument is ever dropped, the percentage quoted in the
    refusal changes -- which is the observable this pins, rather than a `is not None` that would
    survive any regression.
    """
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    allowed, why = manager.check_modify_order(
        current_equity=EQUITY, new_stop_loss_distance=150.0, lots=QTY, account_balance=EQUITY, pip_value=1.0
    )
    assert allowed is False, why
    assert "3.00%" in why, why

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))
    assert "3.00%" in str(excinfo.value.detail), excinfo.value.detail


def test_a_venue_refusal_after_a_permit_is_still_reported_as_a_conflict(monkeypatch):
    """A risk 403 and a broker 409 are different events and must not blur into each other."""
    venue = _Venue()

    def _refused(_order_id: str, **_kw: Any) -> dict[str, Any]:
        venue.calls.append("modify_order")
        return {"status": "rejected", "reason": "market closed"}

    venue.modify_order = _refused  # type: ignore[method-assign]
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": TIGHTENED_SL}))

    assert excinfo.value.status_code == 409, excinfo.value.detail
    assert "not confirmed" in str(excinfo.value.detail).lower(), excinfo.value.detail


def test_an_empty_change_set_is_not_measured_because_it_risks_nothing(monkeypatch):
    """`{}` cannot widen anything; the gate is skipped and the venue answers as it always has.

    Stated as a test because "skip the gate when there is nothing to gate" is the kind of clause a
    later reader will read as a bypass. It is not one: every key in `ModifyOrderRequest` that could
    change risk is a change, and its absence means none was requested.
    """
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    out = _run(trading.modify_order_for_user("ord-1", "u-1", {}))
    assert out["status"] == "ok", out
    assert out["risk_gates"] == []
    assert venue.calls == ["modify_order:ord-1"], venue.calls


# ────────────────────────────────── the shape of the wiring ──────────────────────────────────
def _api_functions_calling_venue_modify() -> list[tuple[str, str, bool]]:
    """`(file, function, gated?)` for every `api/` function calling a `.modify_order(...)`.

    Parsed rather than grepped: a text search counts this method's own definition, the docstrings
    naming it, and comments about it, and it cannot tell whether the *call* sits in a body that also
    awaits the gate. Both facts the finding needs come out of the tree instead.
    """
    found: list[tuple[str, str, bool]] = []
    for path in sorted((REPO / "api").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.AsyncFunctionDef | ast.FunctionDef):
                continue
            calls_venue = False
            calls_gate = False
            for sub in ast.walk(node):
                if not isinstance(sub, ast.Call):
                    continue
                fn = sub.func
                if isinstance(fn, ast.Attribute) and fn.attr == "modify_order":
                    calls_venue = True
                if isinstance(fn, ast.Name) and fn.id in {"_run_modify_risk_check", "modify_order_for_user"}:
                    calls_gate = True
            if calls_venue:
                found.append((path.name, node.name, calls_gate))
    return found


def test_no_api_call_site_reaches_a_venue_modify_order_without_the_gate() -> None:
    offenders = [f"{f}::{n}" for f, n, gated in _api_functions_calling_venue_modify() if not gated]
    assert not offenders, (
        f"these api/ functions call a venue's modify_order without consulting _run_modify_risk_check: "
        f"{offenders}. A risk method nothing calls is decoration -- that is how "
        "RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER survived a green suite for a month."
    )


def test_the_rest_route_and_the_graphql_mutation_share_the_one_gated_function() -> None:
    """Two entry points, one decision. A bolted to the REST handler alone is half a gate."""
    rest = ast.parse((REPO / "api/trading.py").read_text(encoding="utf-8"))
    gql = ast.parse((REPO / "api/graphql_schema.py").read_text(encoding="utf-8"))

    def _calls(tree: ast.AST, name: str) -> int:
        return sum(
            1
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and (
                (isinstance(n.func, ast.Name) and n.func.id == name)
                or (isinstance(n.func, ast.Attribute) and n.func.attr == name)
            )
        )

    assert _calls(rest, "modify_order_for_user") >= 1
    assert _calls(gql, "modify_order_for_user") >= 1, "the mutation no longer shares the gated REST path"
    assert _calls(gql, "modify_order") == 0, "graphql must not call a venue's modify_order directly"


def test_the_paper_venue_has_no_modify_so_a_paper_deployment_never_reaches_the_gate(monkeypatch):
    """Bounding the severity honestly, as an assertion rather than a paragraph.

    `brokers/paper_trading.py` implements no `modify_order`, so a paper deployment answers 501 before
    any risk question is asked -- which is why this hole was live-venue-only (the MT5 bridge) and not
    a paper-account emergency. If paper modification is ever added, this test says out loud that the
    gate must already cover it, because the gate sits above the capability check in the shared
    function.
    """
    import brokers.paper_trading as paper

    venue_cls = next(
        (
            getattr(paper, name)
            for name in dir(paper)
            if name.endswith("Broker") and isinstance(getattr(paper, name), type)
        ),
        None,
    )
    assert venue_cls is not None, "no broker class found on brokers.paper_trading; update this witness"
    assert not hasattr(venue_cls, "modify_order"), (
        f"{venue_cls.__name__} now supports modification: the reachability claim in this file is "
        "stale, and paper accounts have inherited the gate -- correct the wording here rather than "
        "delete the check"
    )


def test_the_symbol_fallback_never_borrows_another_symbols_exposure(monkeypatch):
    """A XAUUSD stop move must not be measured against a BTCUSD entry price.

    Positions with no id are normal for symbol-keyed venues, so the lookup falls back to a unique
    symbol match. With two symbols on the account, that scoping is the difference between measuring
    the right exposure and measuring *an* exposure.
    """
    venue = _Venue(
        positions=[
            _position(ident=""),
            _position(ident="", symbol="BTCUSD", entry=60_000.0, quantity=1.0, stop=None),
        ],
        order=Order(id="ord-1", symbol="XAUUSD", side=OrderSide.BUY, type=OrderType.MARKET, quantity=QTY),
    )
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))

    assert excinfo.value.status_code == 403, excinfo.value.detail
    assert "3.00%" in str(excinfo.value.detail), (
        f"the refusal quotes {excinfo.value.detail!r}; a BTCUSD entry would have produced a different "
        "percentage, which is how you would know the lookup drifted"
    )


def test_the_personal_manager_config_is_copied_not_shared(monkeypatch):
    """One account's ceiling tweak must not become every account's.

    `_risk_authority_for` re-assigns a deepcopy of the platform config on every call. The line reads
    innocently either way, so the property is checked where it hurts: mutate the personal manager's
    config, re-run, and the platform's number must be untouched and the personal one re-derived.
    """
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)
    _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": TIGHTENED_SL}))  # builds it
    personal = venue._personal_risk_manager
    assert personal is not manager, "the isolated-account swap did not happen"
    assert personal._config is not manager._config, "the personal manager shares the platform config object"

    personal._config.max_position_size_pct = 0.99

    # The mutation must not survive into the next call -- so the widened stop is still refused, which
    # is observable as a 403 here (the gate raises rather than returning, and the reason quotes the
    # 2 % ceiling rather than 99 %).
    with pytest.raises(Exception) as excinfo:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))
    assert excinfo.value.status_code == 403, excinfo.value.detail
    assert "max 2.00%" in str(excinfo.value.detail), (
        f"a leaked personal ceiling would have quoted 99 %: {excinfo.value.detail!r}"
    )
    assert manager._config.max_position_size_pct == pytest.approx(0.02), "the platform ceiling was mutated"
    assert personal._config.max_position_size_pct == pytest.approx(0.02), (
        "the personal config was shared, so one account's tweak became another account's ceiling"
    )


def test_a_resume_after_reconciliation_measures_against_the_reconciled_positions(monkeypatch):
    """The latch is the whole story only if clearing it actually restores measurement.

    `clear_position_state_unknown` is what `core/position_reconciler.py` calls with an authoritative
    snapshot. Refusing while unknown is easy; the useful half is that the same request is then
    *measured*, against the reconciled list, rather than passing because the latch went away.
    """
    venue = _Venue()
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)
    manager.mark_position_state_unknown("reconciling after reconnect")

    with pytest.raises(Exception) as refused:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))
    assert refused.value.status_code == 503

    manager.clear_position_state_unknown(
        [{"id": "ord-1", "symbol": "XAUUSD", "quantity": QTY, "entry_price": ENTRY, "stop_loss": 1_900.0}]
    )
    assert manager.position_state_unknown() == (False, "")

    with pytest.raises(Exception) as measured:
        _run(trading.modify_order_for_user("ord-1", "u-1", {"stop_loss": WIDENED_SL}))
    assert measured.value.status_code == 403, (
        f"after reconciliation the request must be refused on the numbers, not on the latch: {measured.value.detail}"
    )
    assert "3.00%" in str(measured.value.detail)


# ─────────────────────────── the same gate, on the *position* route ───────────────────────────
class _PositionVenue(_Venue):
    """The order venue double, plus the one method `PATCH /positions/{id}` asks for."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.position_calls: list[tuple[str, dict[str, Any]]] = []

    def modify_position(self, position_id: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(f"modify_position:{position_id}")
        self.position_calls.append((position_id, kwargs))
        return {"status": "ok", "position_id": position_id}


def _modify_position(monkeypatch, venue, *, stop_loss: float):
    """Drive the real route function, the way the HTTP layer does, and return its result or error."""
    from types import SimpleNamespace

    return asyncio.run(
        trading.modify_position(
            "ord-1",
            trading.ModifyPositionRequest(stop_loss=stop_loss),
            user=SimpleNamespace(sub="u-1"),
        )
    )


def test_a_stop_widened_on_an_open_position_meets_the_same_ceiling(monkeypatch):
    """`PATCH /positions/{id}` was one route short of the fix, and that is the whole test.

    Moving a stop on a position already open changes the account's exposure exactly as moving one on a
    pending order does, but only the order route consulted the ceiling: the number a submit gate enforced
    could be loosened afterwards through the door beside it. Same fixture numbers as the order cases
    above — 150 points on 2 units against 10_000 is 3 %, and the ceiling in force is 2 %.
    """
    venue = _PositionVenue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as refused:
        _modify_position(monkeypatch, venue, stop_loss=WIDENED_SL)

    assert refused.value.status_code == 403, refused.value.detail
    assert "3.00%" in str(refused.value.detail), refused.value.detail
    assert venue.position_calls == [], "a refusal that still moved the venue's stop is not a refusal"


def test_a_position_stop_inside_the_ceiling_still_reaches_the_venue(monkeypatch):
    """The positive control for the route above, because over-refusal is the failure mode here.

    Gating "the size of a position" on any change to it — rather than on *this* change widening the
    risk — would make every stop adjustment demand a reference price and 503 without one. A 1 % move
    must go through, unchanged, with the venue's own answer as the response.
    """
    venue = _PositionVenue()
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    result = _modify_position(monkeypatch, venue, stop_loss=TIGHTENED_SL)

    assert result["status"] == "ok", result
    assert venue.position_calls == [
        ("ord-1", {"stop_loss": TIGHTENED_SL, "take_profit": None, "trailing_stop": None})
    ], venue.position_calls


def test_a_venue_that_cannot_modify_a_position_still_answers_501_first(monkeypatch):
    """Ordering claim: the capability answer is not displaced by the new risk question.

    A deployment whose broker has no `modify_position` must keep getting 501 — measuring an exposure
    this platform cannot change would spend the account lookup and the latch probe first, and would
    turn an honest "not supported" into a 503 about risk.
    """
    venue = _Venue()  # no `modify_position` attribute at all
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(Exception) as unsupported:
        _modify_position(monkeypatch, venue, stop_loss=WIDENED_SL)

    assert unsupported.value.status_code == 501, unsupported.value.detail
    assert venue.calls == [], f"the capability answer must precede even the account reads: {venue.calls}"


def test_a_manager_that_cannot_answer_the_latch_probe_refuses_rather_than_raising(monkeypatch):
    """A malformed answer from the authority is uncertainty, and uncertainty has a status code.

    The gate unpacks `position_state_unknown()` as `(bool, str)`. Unpacked naively, an object that
    answers with anything else raises `ValueError` on the way through the handler and reaches the
    caller as a 500 — a refusal by accident, naming no object, and indistinguishable in the logs from
    a broker fault. That the answer is unreadable is now itself the reason given, in a 503.
    """
    venue = _PositionVenue()
    _patch_account(monkeypatch, venue)
    monkeypatch.setattr(trading, "_check_kill_switch", lambda: None)
    odd_manager = type("M", (), {"position_state_unknown": lambda self: "yes"})()
    state = type("S", (), {"risk_manager": odd_manager, "broker": venue, "price_engine": None})()
    monkeypatch.setattr(trading, "app_state", state)

    with pytest.raises(Exception) as refused:
        _modify_position(monkeypatch, venue, stop_loss=TIGHTENED_SL)

    assert refused.value.status_code == 503, refused.value.detail
    assert "not (bool, str)" in str(refused.value.detail), refused.value.detail
    assert venue.position_calls == []
