# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
The nuclear hedge and risk-override controls reported the flag, not the venue.

Found by sweeping every route handler for an answer disconnected from what it verified
(`scripts/audit_route_truthfulness.py`), and this file is the worst of what that sweep turned up.

`api/superadmin/nuclear_controls.py` used to read::

    if hasattr(risk_orchestrator, "activate_hedge"):
        await risk_orchestrator.activate_hedge(**body)

The orchestrator's method is `activate_hedge_mode(symbol=...)` — so the guard was never true, the
`try` never had anything to raise, and the route answered `{"ok": true, "hedge_active": true}`
having written one Redis key that no risk code reads. The emergency hedge control had **never
placed a hedge**. During the incident it exists for, that is an operator watching an account with
naked exposure while a dashboard says it is hedged.

Three more shapes in the same file are the same mistake:

* `except Exception: pass` around the state write, so a control whose bookkeeping failed reported
  success while `GET /nuclear/status` showed the flag as never set;
* `hasattr(RiskManager, "_instance")` — the module has no `_instance`, it has `get_risk_manager()`
  — so `max_risk_override` never reached the live manager and `{"override": body}` echoed the
  request back at its sender;
* the status page answering `hedge_active: False` when the store did not answer at all, turning a
  read outage into an all-clear.

Each test below drives the handler with a fake orchestrator and asserts the venue's verdict is what
the response is made of. `api/nuclear.py::activate_hedge` had the contract right already ("ok only
when the venue took the order", F81), so nothing here invents a convention — it extends the one the
repository already has to the copy that missed it.
"""

from __future__ import annotations

import asyncio
import pathlib
import json
from types import SimpleNamespace

import fakeredis
import pytest
from fastapi import HTTPException

from api.superadmin import nuclear_controls

pytestmark = pytest.mark.unit

USER = SimpleNamespace(sub="nuclear-tester")

HEDGE_KEY = "superadmin:nuclear:hedge"
OVERRIDE_KEY = "superadmin:nuclear:risk_override"


class _Orchestrator:
    """A risk orchestrator double that records what was asked and answers however the test needs.

    Deliberately exposes only the real method names. A double that also carried `activate_hedge`
    would have let the drifted call keep working, which is exactly how the bug survived: the fake
    was more accommodating than the thing it replaced.
    """

    def __init__(self, *, outcome: str = "accepted") -> None:
        self.calls: list[tuple] = []
        self._outcome = outcome
        self.max_risk_fraction = 0.05
        self._hedge_active = False

    async def activate_hedge_mode(self, symbol: str = "XAU_USD") -> bool:
        self.calls.append(("activate", symbol))
        if self._outcome == "raises":
            raise RuntimeError("venue connection reset")
        if self._outcome == "refused":
            return False
        self._hedge_active = True
        return True

    async def deactivate_hedge_mode(self) -> bool:
        self.calls.append(("deactivate",))
        if self._outcome == "raises":
            raise RuntimeError("venue connection reset")
        if self._outcome == "refused":
            return False
        self._hedge_active = False
        return True

    async def set_max_risk(self, fraction: float) -> None:
        self.calls.append(("set_max_risk", fraction))
        if self._outcome == "raises":
            raise RuntimeError("orchestrator busy")
        self.max_risk_fraction = fraction


class _BrokenStore:
    """A store whose writes raise — the shape of a Redis that is up and then is not."""

    def set(self, *a, **k):
        raise ConnectionError("READONLY you cannot write against a replica")

    def delete(self, *a, **k):
        raise ConnectionError("READONLY")


@pytest.fixture
def store(monkeypatch):
    class _Connected(fakeredis.FakeRedis):
        __module__ = "redis"

    client = _Connected(decode_responses=True)
    from cache import redis_client

    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: client)
    return client


def _orchestrator(monkeypatch, orch) -> None:
    import risk.orchestrator as module

    monkeypatch.setattr(module, "risk_orchestrator", orch)


def _run(coro):
    return asyncio.run(coro)


# ── the hedge control: what the venue said is the whole answer ───────────────


def test_a_hedge_the_venue_refused_is_refused_rather_than_reported_active(store, monkeypatch):
    """The exact regression: `ok: true, hedge_active: true` with nothing placed.

    Asserted as a raised HTTPException, not a body, because a caller that ignores `ok` still has
    to be stopped: the previous shape let `hedge_active: true` through with an `ok` nobody read.
    """
    _orchestrator(monkeypatch, _Orchestrator(outcome="refused"))

    with pytest.raises(HTTPException) as exc:
        _run(nuclear_controls.activate_hedge(body={"symbol": "XAU_USD"}, user=USER))

    assert exc.value.status_code == 503
    detail = exc.value.detail
    assert "NOT placed" in detail["message"]
    assert detail["legs"]["orchestrator"] == "refused"
    assert detail["legs"]["state"] == "not_written", "the flag was written even though no hedge exists"


def test_a_hedge_that_was_placed_sets_the_flag_and_says_so(store, monkeypatch):
    """Positive control, and it is the whole point: the flag tracks the venue."""
    orch = _Orchestrator()
    _orchestrator(monkeypatch, orch)

    out = _run(nuclear_controls.activate_hedge(body={"symbol": "XAUUSD"}, user=USER))

    assert out["ok"] is True
    assert out["hedge_active"] is True
    assert orch.calls[0] == ("activate", "XAUUSD"), "the symbol the caller asked for was not passed through"
    assert json.loads(store.get(HEDGE_KEY))["active"] is True


def test_an_orchestrator_that_raises_does_not_become_a_successful_hedge(store, monkeypatch):
    _orchestrator(monkeypatch, _Orchestrator(outcome="raises"))

    with pytest.raises(HTTPException) as exc:
        _run(nuclear_controls.activate_hedge(body={}, user=USER))

    legs = exc.value.detail["legs"]
    assert legs["orchestrator"].startswith("failed:"), legs
    assert "UNHEDGED" in " ".join(exc.value.detail["warnings"]) or "not" in exc.value.detail["message"].lower()
    assert not store.get(HEDGE_KEY), "a raised hedge must not leave an active flag behind"


def test_a_missing_verb_on_the_orchestrator_is_named_not_skipped(store, monkeypatch):
    """The bug class in one test: an attribute check that silently skips the action.

    `SimpleNamespace()` has no `activate_hedge_mode`, which is the situation the drifted name
    created. It must now be a loud refusal instead of a success.
    """
    _orchestrator(monkeypatch, SimpleNamespace())

    with pytest.raises(HTTPException) as exc:
        _run(nuclear_controls.activate_hedge(body={}, user=USER))

    assert exc.value.detail["legs"]["orchestrator"] == "no_such_method"
    assert "No hedge was placed" in " ".join(exc.value.detail["warnings"])


def test_the_hedge_control_calls_the_method_the_orchestrator_actually_exposes(store, monkeypatch):
    """Guards the fix at the level it was broken: the name of the verb.

    A test that only checked "the response is honest" would have passed on a route that refused
    forever, and this control is worth having working, not merely truthful.
    """
    import ast

    import risk.orchestrator as real

    assert hasattr(real.risk_orchestrator, "activate_hedge_mode"), "the orchestrator's API changed"
    assert not hasattr(real.risk_orchestrator, "activate_hedge"), "the drifted name is back; the guard is now redundant"

    # The union left one target assigned twice; the second overwrote the first and the first
    # leaked a handle. Read the file the way the rest of this file does.
    src = ast.parse(pathlib.Path(nuclear_controls.__file__).read_text())
    fn = next(n for n in ast.walk(src) if isinstance(n, ast.AsyncFunctionDef) and n.name == "activate_hedge")
    body = ast.unparse(fn)
    assert "activate_hedge_mode" in body, "the control is calling something else again"


# ── deactivate: the worse direction to be wrong in ───────────────────────────


def test_a_hedge_that_could_not_be_closed_leaves_the_flag_set(store, monkeypatch):
    """Silently clearing it reads "safe" over an open, untracked short."""
    _orchestrator(monkeypatch, _Orchestrator(outcome="refused"))
    store.set(HEDGE_KEY, json.dumps({"active": True, "params": {}}))

    with pytest.raises(HTTPException) as exc:
        _run(nuclear_controls.deactivate_hedge(user=USER))

    assert exc.value.status_code == 503
    assert exc.value.detail["legs"]["state"] == "left_active"
    assert json.loads(store.get(HEDGE_KEY))["active"] is True, "the store was cleared while the position stayed open"


def test_a_closed_hedge_clears_the_flag(store, monkeypatch):
    orch = _Orchestrator()
    _orchestrator(monkeypatch, orch)
    store.set(HEDGE_KEY, json.dumps({"active": True}))

    out = _run(nuclear_controls.deactivate_hedge(user=USER))

    assert out["ok"] is True
    assert out["hedge_active"] is False
    assert json.loads(store.get(HEDGE_KEY))["active"] is False


# ── risk override: the live budget, read back ────────────────────────────────


def test_the_override_carries_the_value_the_orchestrator_holds_not_the_request(store, monkeypatch):
    """`{"override": body}` was the request quoted back; `max_risk_applied` is a measurement.

    The distinction matters because the number is a limit: if the orchestrator clamped 0.9 to its
    own ceiling, the operator needs to see 0.9 *or* see that it was clamped, never just the
    number they typed.
    """
    orch = _Orchestrator()
    _orchestrator(monkeypatch, orch)

    out = _run(nuclear_controls.max_risk_override(body={"fraction": 0.42}, user=USER))

    assert orch.calls == [("set_max_risk", 0.42)]
    assert out["max_risk_applied"] == 0.42
    assert out["enforced_live"] is True
    assert out["ok"] is True


def test_an_override_with_no_fraction_changes_nothing_and_says_which_keys_it_saw(store, monkeypatch):
    """`body.get("max_risk_pct")` used to be the only reading, and `{"limit": 5}` arrived.

    A control that silently finds no number applies nothing; the warning names the keys so the
    caller can tell a wrong shape from a wrong value.
    """
    orch = _Orchestrator()
    _orchestrator(monkeypatch, orch)

    out = _run(nuclear_controls.max_risk_override(body={"limit": 5}, user=USER))

    assert orch.calls == [], "something was applied that should not have been"
    assert out["ok"] is False
    assert out["enforced_live"] is False
    assert "no usable `fraction`" in out["warnings"][0]


def test_a_live_manager_that_is_not_there_is_reported_as_not_there(store, monkeypatch):
    _orchestrator(monkeypatch, SimpleNamespace())

    out = _run(nuclear_controls.max_risk_override(body={"fraction": 0.1}, user=USER))

    assert out["ok"] is False
    assert out["enforced_live"] is False
    assert any("No live risk manager" in w for w in out["warnings"]), out["warnings"]
    assert json.loads(store.get(OVERRIDE_KEY))["set_by"] == "nuclear-tester", "the record itself must still be stored"


# ── the store that stops working mid-control ─────────────────────────────────


def test_a_hedge_with_a_read_only_store_is_still_an_hedge_but_says_it_is_unrecorded(store, monkeypatch):
    """The venue took the order, the flag did not persist: two facts, both reported.

    Refusing outright would have been the wrong fix — it would read as "no hedge" over a live one.
    """
    from cache import redis_client

    _orchestrator(monkeypatch, _Orchestrator())
    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: _BrokenStore())

    out = _run(nuclear_controls.activate_hedge(body={}, user=USER))

    assert out["hedge_active"] is True, "the venue's answer must not be lost because the bookkeeping failed"
    assert out["ok"] is False
    assert out["legs"]["state"].startswith("failed:")
    assert any("other pods" in w for w in out["warnings"])


# ── the status page: an unreadable flag is not an all-clear ──────────────────


def test_the_status_page_reports_measured_when_the_store_answered(store, monkeypatch):
    store.set(HEDGE_KEY, json.dumps({"active": True, "params": {"symbol": "XAU_USD"}}))

    out = _run(nuclear_controls.get_nuclear_status(user=USER))

    assert out["hedge_active"] is True
    assert out["state_availability"] == "measured"
    assert out["unavailable_reason"] is None


def test_the_status_page_distinguishes_an_absent_flag_from_an_unreadable_one(store, monkeypatch):
    """Both used to be `hedge_active: False`. One of them is an outage.

    The `except Exception: pass` in the reader is what made an operator's confirmation screen
    agree with whatever they hoped to see.
    """
    from cache import redis_client

    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: _BrokenStore())

    out = _run(nuclear_controls.get_nuclear_status(user=USER))

    assert out["state_availability"] == "unavailable"
    assert out["unavailable_reason"] == "hedge_store_unreadable"
    assert out["hedge_active"] is False, "the bool stays False; the reason next to it is the honest field"


def test_the_status_page_says_the_store_is_unreachable_rather_than_showing_no_override(store, monkeypatch):
    from cache import redis_client

    monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: None)

    out = _run(nuclear_controls.get_nuclear_status(user=USER))

    assert out["state_availability"] == "unavailable"
    assert out["unavailable_reason"] == "hedge_store_unreachable"
    assert out["risk_override_active"] is False
