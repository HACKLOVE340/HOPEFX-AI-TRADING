# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Fault injection on the modify path: what the platform believes after the venue stops answering.

`api/trading.py::modify_order_for_user` already had the right *words* for a broker fault — 504 "the
outcome is unknown and may or may not have taken effect", 502 "the outcome is unknown. Do not assume it
took effect". Those sentences discharge the route's duty to the caller and none of its duty to the
platform. `execution/async_engine.py::modify_order` is cancel-and-replace under a fresh uuid, so a
timeout can leave either the old ticket or a new one live, and a fault on the way back can follow a
change the venue did apply. If nothing downstream knows that, the *next* submit or modify is sized
against an exposure nobody has measured, on a deployment that has just been told its own books are
unreliable.

So the fault paths now call `mark_position_state_unknown` — the same latch `core/position_reconciler.py`
and `execution/trade_executor.py` already set when they cannot confirm position state, and the same one
`_run_modify_risk_check` reads before it will let anything through. That is the whole claim of this file,
and it is checked in both directions, because a gate that latches on everything would be just as wrong
as one that latches on nothing:

* **latches** — a hang cut off at the ceiling, a timeout, a connection error, an answer that cannot be
  read (the venue replied, but not with a confirmation);
* **does not latch** — an explicit refusal (`409`) and a venue validation error (`4xx`), both of which
  are the venue *answering* "no", after which the position is exactly where it was;
* **and the latch is the one the gate reads** — the strongest test here: after a latching fault, the
  next modify is refused 503 naming that latch and that reason, before the venue is contacted again.

What this does not prove: that the venue's real behaviour on a timed-out cancel-and-replace matches the
conservative assumption above, or that the reconciler clears the latch promptly enough to matter. Both
need a venue, and the reconciliation side is covered by its own tests.

The harness (venue double, account seam, real `RiskManager` install) is imported from
`tests/integration/test_modify_order_risk_gate.py` rather than copied, so the gate's tests and the
fault-injection tests cannot drift into describing two different routes.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Any

import pytest
from fastapi import HTTPException

from api import trading
from risk.manager import RiskConfig, RiskManager
from tests.integration.test_modify_order_risk_gate import (
    EQUITY,
    TIGHTENED_SL,
    WIDENED_SL,
    _patch_account,
    _Venue,
    _wire,
)

# A stop widening past the ceiling is refused by the gate before the venue is reached, so every case
# below moves the stop *inside* the limit: the fault under test must be the only thing that decides.
CHANGES = {"stop_loss": TIGHTENED_SL}


class _FaultVenue(_Venue):
    """A venue that supports modification and can be told how to break.

    `attempts` counts calls to `modify_order` only. The gate's own seams (`get_positions`,
    `get_account_info`) are inherited untouched, so a test can distinguish "the gate refused" from
    "the gate measured and the venue faulted" — which is the difference between a guard and a lie.
    """

    def __init__(
        self,
        *,
        fault: BaseException | None = None,
        ack: Any = None,
        hang: threading.Event | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._fault = fault
        self._ack = ack
        self._hang = hang
        self.attempts = 0

    def modify_order(self, order_id: str, **kwargs: Any) -> dict[str, Any]:
        self.attempts += 1
        self.calls.append(f"modify_order:{order_id}")
        self.modify_kwargs = kwargs
        if self._hang is not None:
            # Bounded so the thread cannot outlive the test: asyncio.run() joins the default executor,
            # and a thread waiting forever would hang the suite rather than fail one test.
            self._hang.wait(timeout=2.0)
            return {"status": "modified", "order_id": order_id}
        if self._fault is not None:
            raise self._fault
        if self._ack is not None:
            return self._ack
        return {"status": "modified", "order_id": order_id}


def _latched(manager: Any) -> tuple[bool, str]:
    """What the manager itself says about the exposure, read off the manager rather than off a mock."""
    unknown, reason = manager.position_state_unknown()
    return bool(unknown), str(reason or "")


def _modify(order_id: str = "ord-1", changes: dict[str, Any] | None = None) -> Any:
    return asyncio.run(trading.modify_order_for_user(order_id, "u-1", CHANGES if changes is None else changes))


# ───────────────────────────── silence latches ─────────────────────────────
def test_a_venue_that_hangs_is_cut_off_at_the_ceiling_and_latches(monkeypatch, caplog):
    """The 10 s ceiling is real, and the path it hands control to is the latching one.

    `asyncio.wait_for` is re-armed with a 0.05 s ceiling so the test measures the guard instead of a
    wall clock. The venue never returns on its own, so nothing but the guard can produce the 504; the
    event is released in `finally` so the worker thread cannot outlive the test.
    """
    released = threading.Event()
    venue = _FaultVenue(hang=released)
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    real_wait_for = asyncio.wait_for

    async def short_wait_for(awaitable: Any, timeout: float | None = None, **kw: Any) -> Any:
        return await real_wait_for(awaitable, 0.05)

    monkeypatch.setattr(asyncio, "wait_for", short_wait_for)
    try:
        with caplog.at_level("WARNING"):
            with pytest.raises(HTTPException) as excinfo:
                _modify()
    finally:
        released.set()

    assert excinfo.value.status_code == 504, excinfo.value.detail
    assert "unknown" in str(excinfo.value.detail).lower(), excinfo.value.detail
    assert venue.attempts == 1, "the guard only matters if the venue was actually reached"
    unknown, reason = _latched(manager)
    assert unknown, "a venue that never answered left the exposure unmeasured — the latch must say so"
    assert "ord-1" in reason, reason


def test_a_timeout_latches_the_platform_manager_and_the_accounts_own(monkeypatch):
    """Both managers, because the gate consults them disjunctively.

    `_wire` deliberately leaves `venue._personal_risk_manager` unset so `_risk_authority_for` builds
    one the way production does. Marking only the platform instance would leave an isolated account's
    own authority reading a clean latch, which is the fail-open this file exists to close.
    """
    venue = _FaultVenue(fault=TimeoutError("broker did not answer"))
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    with pytest.raises(HTTPException) as excinfo:
        _modify()

    assert excinfo.value.status_code == 504, excinfo.value.detail
    assert _latched(manager)[0], "the platform manager was never told"
    personal = venue._personal_risk_manager
    assert personal is not None and personal is not manager, "the harness did not exercise the swap"
    assert _latched(personal)[0], "the account's own manager reads a clean latch — the gate would pass"


def test_a_connection_failure_latches_because_the_change_may_have_applied(monkeypatch):
    venue = _FaultVenue(fault=ConnectionResetError("connection reset by peer"))
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    with pytest.raises(HTTPException) as excinfo:
        _modify()

    assert excinfo.value.status_code == 502, excinfo.value.detail
    unknown, reason = _latched(manager)
    assert unknown, reason
    assert "ConnectionResetError" in reason, f"the latch must name what it is reacting to: {reason}"


def test_an_unreadable_answer_latches_even_though_the_venue_replied(monkeypatch):
    """The nastiest case: the venue answered, but not with anything that says yes or no.

    A truthy `{"status": "ok_maybe"}` used to be the one shape where the route could refuse to believe
    its own result *and* leave the books looking reconciled. The 502 text already says "do not assume
    it took effect"; the latch is what makes the next order respect that.
    """
    venue = _FaultVenue(ack={"status": "ok_maybe"})
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    with pytest.raises(HTTPException) as excinfo:
        _modify()

    assert excinfo.value.status_code == 502, excinfo.value.detail
    assert "unknown" in str(excinfo.value.detail).lower(), excinfo.value.detail
    assert _latched(manager)[0], "an unreadable ack is silence about exposure, and must latch"


# ───────────────────────────── an answer does not ─────────────────────────────
def test_an_explicit_refusal_does_not_latch_and_the_next_modify_still_reaches_the_venue(monkeypatch):
    """The positive control: without this, every test above passes by latching unconditionally.

    A `rejected` answer means nothing moved. Refusing the following order as well would turn one
    venue's "no" into a platform-wide outage, so the next modify must get through to the venue.
    """
    venue = _FaultVenue(ack={"status": "rejected"})
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    with pytest.raises(HTTPException) as excinfo:
        _modify()
    assert excinfo.value.status_code == 409, excinfo.value.detail
    assert not _latched(manager)[0], "an answered 'no' is not unknown exposure"

    venue._ack = {"status": "modified"}
    assert _modify()["status"] == "ok", "the next in-limits modify must not inherit somebody else's refusal"
    assert venue.attempts == 2, venue.calls


def test_a_validation_error_from_the_venue_is_an_answer_not_silence(monkeypatch):
    venue = _FaultVenue(fault=HTTPException(status_code=422, detail="stop_loss outside tick size"))
    _patch_account(monkeypatch, venue)
    manager = _wire(monkeypatch, venue)

    with pytest.raises(HTTPException) as excinfo:
        _modify()

    assert excinfo.value.status_code == 502, excinfo.value.detail
    assert not _latched(manager)[0], (
        "a 4xx from the venue says the order was not accepted; latching here would refuse unrelated "
        "later work on the strength of a formatting error"
    )


def test_a_refused_ticket_leaves_the_ceiling_question_to_the_gate(monkeypatch):
    """Injection must not have moved a refusal earlier than it belongs.

    A stop beyond the ceiling is still refused *by the risk gate* with the ceiling quoted, and the
    venue is still not spoken to — i.e. adding the fault path did not make "ask the venue" the place
    where limits get enforced.
    """
    venue = _FaultVenue(fault=ConnectionResetError("unreachable"))
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(HTTPException) as excinfo:
        _modify(changes={"stop_loss": WIDENED_SL})

    assert excinfo.value.status_code == 403, excinfo.value.detail
    assert "3.00%" in str(excinfo.value.detail), excinfo.value.detail
    assert venue.attempts == 0, f"a refusal that reached the venue is not a guard: {venue.calls}"
    assert not _latched(venue._personal_risk_manager)[0]


# ───────────────────────────── the latch is wired to the gate ─────────────────────────────
def test_a_latched_fault_makes_the_next_modify_refuse_before_the_venue_is_asked(monkeypatch):
    """The end-to-end proof: the latch the fault sets is the latch the gate reads.

    Every assertion above could be satisfied by a flag nobody consults. This one cannot — it asks the
    *route*, on the next request, whether it still trusts its own books, and demands that the answer
    arrive with the reason attached, before the venue is contacted again.
    """
    venue = _FaultVenue(fault=TimeoutError("broker did not answer"))
    _patch_account(monkeypatch, venue)
    _wire(monkeypatch, venue)

    with pytest.raises(HTTPException):
        _modify()
    assert venue.attempts == 1

    with pytest.raises(HTTPException) as excinfo:
        _modify()

    assert excinfo.value.status_code == 503, excinfo.value.detail
    detail = str(excinfo.value.detail)
    assert "position state is unknown" in detail, detail
    # The refusal has to carry the *reason* the fault wrote, not just the fact that a latch is set:
    # "position state is unknown" on its own sends an operator to the reconciler when the cause was a
    # broker timeout on order ord-1.
    assert "outcome unconfirmed" in detail, detail
    assert "ord-1" in detail, f"the refusal should name the order that latched it: {detail}"
    assert venue.attempts == 1, f"the second request must be refused before the venue: {venue.calls}"


def test_a_manager_that_cannot_latch_is_reported_rather_than_failing_quietly(monkeypatch, caplog):
    """A deployment whose risk manager lacks the latch must be audible, not merely unrefused.

    The other failure mode of this fix is silent: if `mark_position_state_unknown` is absent, the
    request still answers 504, the caller is told not to assume, and the *platform* goes on sizing new
    orders against an unmeasured exposure with no record anywhere. So the gap is logged at ERROR and
    the response is unchanged — the operator gets an outage report, not a 500.
    """

    class _ManagerWithoutALatch(RiskManager):
        mark_position_state_unknown = None  # type: ignore[assignment]

    venue = _FaultVenue(fault=TimeoutError("broker did not answer"))
    _patch_account(monkeypatch, venue)
    orphan = _ManagerWithoutALatch(config=RiskConfig(), initial_balance=EQUITY)
    # Present before the call, so `_risk_authority_for` uses this instance instead of building one.
    venue._personal_risk_manager = orphan
    monkeypatch.setattr(
        trading, "app_state", type("S", (), {"risk_manager": orphan, "broker": venue, "price_engine": None})()
    )
    monkeypatch.setattr(trading, "_check_kill_switch", lambda: None)

    with caplog.at_level("ERROR"):
        with pytest.raises(HTTPException) as excinfo:
            _modify()

    assert excinfo.value.status_code == 504, excinfo.value.detail
    assert "exposes no position-state latch" in caplog.text, caplog.text
    assert "ord-1" in caplog.text
