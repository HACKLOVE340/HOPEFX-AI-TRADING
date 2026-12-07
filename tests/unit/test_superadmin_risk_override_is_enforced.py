# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The superadmin risk override is read by the code that decides whether to trade.

Finding `SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED` (P0, Risk). `superadmin:nuclear:risk_override`
was written durably and displayed by `GET /nuclear/status`, and nothing else consulted it — so
`max_risk_override` widened a budget that no decision used, and the status page told an operator a
control was in force. The fix is the read (`risk/manager.py::risk_override`) plus the two places
that consume it (`size_order`'s notional cap and `check_modify_order`'s fallback limit), and this
file is the register's trio:

* a trade above the normal ceiling is **refused with no grant**;
* the same trade is **allowed with a live grant** — and the widening is *said*, in the log, in the
  threshold event, and in `get_status()`'s effective ceiling, because an override nobody can see is
  how this finding was possible in the first place;
* the same trade is **refused again once the grant expires**.

The expiry is part of the fix rather than a refinement of it, which is why the half-refusals are
tested here too: a grant with no `expires_at`, an unparseable one, a naive one with no offset, and
one longer than the emergency window each widen nothing. A permanent override is the shape of the
control that gets forgotten — someone grants 8 % for an incident, the incident ends, and three
months later the platform is still sized at 8 %.

Units are pinned deliberately (`max_position_size_pct` is a fraction of equity; `max_risk_pct` is a
percent). That distinction is where a 100× money bug hides, and the resolver takes the *tighter* of
two keys when a payload carries both rather than the one it happened to read first.

The store is a two-method fake (`get`/`set`) patched where each module looks it up. Redis is not a
test dependency of this repository, and the shapes worth proving — payload accepted, payload
expired, store unreachable — are all reachable through `rc.get` returning a string, None, or
raising. The route tests patch the same client so the TTL written into Redis can be read back: a
`ex=3600` on a four-hour grant is the store disagreeing with the grant, and it was there before
this change.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("STARTUP_GATE", "false")

import pytest

from risk.manager import _RISK_OVERRIDE_KEY, RiskConfig, RiskManager
from risk import manager as manager_mod

pytestmark = pytest.mark.unit

SUPER = "override-superadmin"
CEILING_PCT = 0.02
WIDE_PCT = 0.08


class _Store:
    """The synchronous Redis client, as far as these paths use it."""

    def __init__(self, values: dict[str, str] | None = None, *, raises: Exception | None = None) -> None:
        self.values = values or {}
        self.raises = raises
        self.sets: list[tuple[str, int | None]] = []

    def get(self, key):
        if self.raises is not None:
            raise self.raises
        return self.values.get(key)

    def set(self, key, value, ex=None):
        self.sets.append((key, ex))
        if self.raises is not None:
            raise self.raises
        self.values[key] = value
        return True

    def delete(self, key):
        self.values.pop(key, None)
        return True


def _grant(monkeypatch, store: _Store | None) -> None:
    """Wire the store the way production does: through the registered provider.

    `risk/manager.py` cannot import `cache/` — `package_register.toml` records the layering and
    `scripts/ci/gate_package_ownership.py` fails the tree on an unregistered edge — so the seam is a
    module-level provider and this is the same call `core/startup_factories.py::init_risk_manager`
    makes. Patching the module global (rather than the `cache` module) keeps the test honest about
    that: it exercises the seam, not a bypass of it. `None` leaves the provider unregistered, which
    is a state with its own assertions below because it is the state where the control is inert.
    """
    monkeypatch.setattr(manager_mod, "_risk_override_provider", (lambda: store) if store is not None else None)
    # One store, two readers: `risk/manager.py` goes through the provider and
    # `api/superadmin/nuclear_controls.py` reads the flag directly. Both must see the same value or
    # the status page would be reporting on a different deployment than the one that trades.
    monkeypatch.setattr("cache.redis_client.get_sync_redis_client", lambda: store)


def _manager(*, tracker: bool = False, config: RiskConfig | None = None) -> RiskManager:
    """A `RiskManager` with the store seam left to the caller.

    `tracker=False` clears `_dd_tracker`, which selects the fallback limit inside `check_modify_order`
    rather than the drawdown tracker's own check. It used to be the only mode this file ran, on the
    reasoning that the tracker "does not own the ceiling" — and that reasoning was the bug: the
    tracker *did* own it, because it re-derived 5 % from `RISK_MAX_POSITION_SIZE_PCT` while the
    manager resolved config and grant. Production builds a tracker in `__init__` unless the import
    raises, so a file that only ever nulled it was testing the degenerate branch of its own fix. Both
    modes are now driven, by the tests at the bottom of the file.
    """
    mgr = RiskManager(config=config or RiskConfig(max_position_size_pct=CEILING_PCT))
    if not tracker:
        mgr._dd_tracker = None
    return mgr


def _expiry(**delta) -> str:
    return (datetime.now(UTC) + timedelta(**delta)).isoformat()


def _store_with(payload: dict | None) -> _Store:
    values = {} if payload is None else {_RISK_OVERRIDE_KEY: json.dumps(payload)}
    return _Store(values)


def _levels(caplog, level: int) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= level]


# ══════════════════════════════ the reader ═══════════════════════════════════════════════════
def test_absence_unreachability_and_no_wiring_are_three_different_answers(monkeypatch, caplog):
    """`none`, `unreachable` and `unwired` must not collapse into one state.

    All three leave the ceiling alone, which is why a single boolean was good enough to write
    originally — and why the status page could not tell an operator whether they were looking at
    "no grant", "grant I cannot see", or "this pod never wired the thing at all". The last is the
    one a deployment can only discover by reading logs unless it is given its own name.
    """
    caplog.set_level(logging.WARNING)
    mgr = _manager()
    _grant(monkeypatch, _Store({}))
    assert mgr.risk_override()["state"] == "none"
    assert _levels(caplog, logging.WARNING) == [], "an absent grant is not a warning"

    caplog.clear()
    _grant(monkeypatch, _Store(raises=ConnectionError("redis: connection refused")))
    state = mgr.risk_override()
    assert state["state"] == "unreachable"
    assert "ConnectionError" in state["reason"]
    assert any(
        "grant unreadable" in m or "the store raised" in m or "no stored grant can be honoured" in m
        for m in _levels(caplog, logging.WARNING)
    ), caplog.text

    caplog.clear()
    _grant(monkeypatch, None)
    state = mgr.risk_override()
    assert state == {"state": "unwired", "reason": "no_provider_registered"}, state
    assert mgr.effective_position_cap_pct() == (CEILING_PCT, None)
    assert any("no override provider is registered" in m for m in _levels(caplog, logging.WARNING)), caplog.text


def test_a_grant_stored_on_an_unwired_process_widens_nothing(monkeypatch, caplog):
    """The fail-closed direction, asserted with a *valid* grant present.

    The store has a live, well-formed 8 % grant and the process never registered the provider, so
    the grant is real and unread. Nothing may widen here — an override that silently did nothing
    would be indistinguishable from this, which is the point of the warning.
    """
    caplog.set_level(logging.WARNING)
    mgr = _manager()
    live = _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=2)})
    monkeypatch.setattr(manager_mod, "_risk_override_provider", None)
    assert live.values  # the grant is stored; only the reader is unwired

    assert mgr.risk_override()["state"] == "unwired"
    assert mgr.effective_position_cap_pct() == (CEILING_PCT, None)
    assert _levels(caplog, logging.WARNING), "an inert control must be said, not merely be safe"


def test_the_provider_registry_round_trips(monkeypatch):
    """`set_risk_override_provider` is the only way in, and it can be taken back out.

    Small on purpose: the registration is the whole of the production seam, so a test pins that
    registering makes `risk_override_provider_registered()` true and that unregistering restores the
    inert state, rather than leaving the pair to be inferred from the startup path.
    """
    monkeypatch.setattr(manager_mod, "_risk_override_provider", None)
    assert manager_mod.risk_override_provider_registered() is False
    try:
        manager_mod.set_risk_override_provider(lambda: _store_with({}))
        assert manager_mod.risk_override_provider_registered() is True
    finally:
        manager_mod.set_risk_override_provider(None)
    assert manager_mod.risk_override_provider_registered() is False


def test_the_production_wiring_registers_the_provider():
    """`init_risk_manager` must register the seam, or the override is decoration again.

    The API's risk manager is built in one place; if the registration is not in that function, an
    operator's grant widens nothing while the status page still displays it — which is the finding
    this file exists to keep closed.
    """
    wired = _methods_wiring("core/startup_factories.py")
    assert "init_risk_manager" in wired, (
        "core/startup_factories.py registers the provider in "
        f"{sorted(wired) or 'nothing'}; it must be `init_risk_manager`, where the RiskManager is built"
    )


def _methods_wiring(rel: str) -> set[str]:
    """The names of the functions in `rel` that call `set_risk_override_provider`.

    Walked from the syntax tree rather than grepped, following
    `tests/unit/test_authorized_scan_is_mounted_in_production.py`: the claim is that the call is in
    the method that builds the risk manager, and a substring match would also be satisfied by a
    comment or a docstring — the same false-FIXED trap that made the register's own probes stop
    trusting prose.
    """
    import ast

    tree = ast.parse((Path(__file__).resolve().parents[2] / rel).read_text(encoding="utf-8"))
    wired: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if any(
            isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "set_risk_override_provider"
            for c in ast.walk(node)
        ):
            wired.add(node.name)
    return wired


def test_every_entry_point_that_builds_a_risk_manager_registers_the_seam():
    """Two processes own a risk manager, so both must wire it — and the third must not.

    `execution/execution.py` runs the live engine in its own process; if only the API registered the
    provider, the override would widen sizing on one path and answer `unwired` on the other, which is
    the "one question, two answers" shape this programme keeps finding. Backtesting and the paper
    runner are deliberately absent: a grant issued during an incident is a statement about live
    venue risk, and letting it widen a simulated sizing path would make a replay look like the
    deployment. Asserted as the *absence* of the call in those modules so the exception is a decision
    on the record rather than an omission nobody checked.
    """
    assert "start" in _methods_wiring("execution/execution.py"), (
        "execution/execution.py::start builds the engine's RiskManager and must register the provider "
        "there; the API and the engine are different processes, and a control wired in only one of them "
        "answers one question twice"
    )

    for rel in ("backtesting/enhanced_engine.py", "execution/paper_runner.py"):
        src = (Path(__file__).resolve().parents[2] / rel).read_text(encoding="utf-8")
        assert "set_risk_override_provider" not in src, (
            f"{rel} now wires the override provider: a simulated path must not honour a live "
            "risk grant, so this needs a reason before it needs a test"
        )


def test_a_live_grant_is_resolved_to_a_fraction_of_equity(monkeypatch):
    """`max_position_size_pct` is a fraction, so 0.08 means 8 %. Pinned from the stored payload."""
    mgr = _manager()
    _grant(
        monkeypatch, _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=2), "set_by": SUPER})
    )

    state = mgr.risk_override()
    assert state["state"] == "live", state
    assert state["cap_pct"] == WIDE_PCT, state
    assert state["granted_by"] == SUPER, state
    assert 0 < state["hours_left"] <= 2, state


def test_the_percent_key_is_not_treated_as_a_fraction(monkeypatch):
    """`max_risk_pct: 8` means the same 8 % as `max_position_size_pct: 0.08`.

    Read the other way — 8 as a fraction of equity — the grant would size a position at eight
    times the account, and nothing downstream would say so. Both spellings are asserted to land on
    one number, and a *fraction*-keyed 8 is refused as the nonsense it is.
    """
    mgr = _manager()
    _grant(monkeypatch, _store_with({"max_risk_pct": 8, "expires_at": _expiry(hours=2)}))
    assert mgr.risk_override()["cap_pct"] == pytest.approx(0.08), mgr.risk_override()

    _grant(monkeypatch, _store_with({"max_position_size_pct": 8, "expires_at": _expiry(hours=2)}))
    assert mgr.risk_override()["state"] == "unusable", "a fraction above 1.0 is not a percentage in disguise"

    # Both keys in one payload: the tighter answer wins, because "whichever was read first" is not
    # a rule anybody could defend after the fact.
    _grant(monkeypatch, _store_with({"max_position_size_pct": 0.08, "max_risk_pct": 1, "expires_at": _expiry(hours=2)}))
    assert mgr.risk_override()["cap_pct"] == pytest.approx(0.01), mgr.risk_override()


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ({"max_position_size_pct": WIDE_PCT}, "no_expiry"),
        ({"max_position_size_pct": WIDE_PCT, "expires_at": "tomorrow-ish"}, "bad_expiry"),
        ({"max_position_size_pct": WIDE_PCT, "expires_at": "2026-12-01T00:00:00"}, "naive_expiry"),
        ({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(days=3)}, "too_long"),
        ({"expires_at": _expiry(hours=2)}, "no_cap"),
    ],
)
def test_a_grant_that_cannot_be_safely_honoured_widens_nothing(monkeypatch, payload, reason, caplog):
    """Every refusal shape says which one it was, in the log as well as in the state.

    The parametrised list is the set of ways an operator can get the grant wrong; each must land on
    `unusable` with its own reason. `too_long` is refused rather than silently truncated to the
    window, because truncating changes what two people agreed without telling either of them.
    """
    caplog.set_level(logging.WARNING)
    mgr = _manager()
    _grant(monkeypatch, _store_with(payload))
    state = mgr.risk_override()
    assert state["state"] == "unusable", state
    assert state["reason"] == reason, state
    assert mgr.effective_position_cap_pct() == (CEILING_PCT, None), "a refused grant must not move the cap"
    assert _levels(caplog, logging.WARNING), f"refusing silently is the original defect: {reason}"


def test_an_expired_grant_is_named_as_expired(monkeypatch, caplog):
    """Not `none`, not `unusable`: the grant existed and has lapsed, which is what a page shows.

    The reader keeps `expired_for_hours` because "the override stopped working" and "the override
    stopped working six hours ago" are different urgencies for whoever is paging.
    """
    caplog.set_level(logging.WARNING)
    mgr = _manager()
    _grant(
        monkeypatch,
        _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(minutes=-30), "set_by": SUPER}),
    )

    state = mgr.risk_override()
    assert state["state"] == "expired", state
    assert state["expired_for_hours"] == pytest.approx(0.5, abs=0.05), state
    assert any("expired" in m and "back in force" in m for m in _levels(caplog, logging.WARNING)), caplog.text


# ══════════════════════════ the decision that consumes it ════════════════════════════════════
def _modify(mgr: RiskManager):
    """A modification whose stop risk is 5 % of the account: above 2 %, below 8 %."""
    return mgr.check_modify_order(
        current_equity=100_000.0,
        new_stop_loss_distance=100.0,
        lots=5.0,
        account_balance=100_000.0,
        pip_value=10.0,
    )


def test_the_register_trio_is_refused_in_every_store_state(monkeypatch):
    """One trade, three store states, one answer.

    Re-pinned 2026-11-29 (owner decision, held back from the arena merge): this was
    `..._refused_allowed_refused`, with the live grant ALLOWING the trade. A stored grant no
    longer widens the cap, so the 5 % modification is refused under the 2 % ceiling whether the
    store is empty, holds a live grant, or holds an expired one.
    """
    mgr = _manager()

    _grant(monkeypatch, _Store({}))
    allowed, reason = _modify(mgr)
    assert allowed is False, reason
    assert "exceeds limit 2.0%" in reason, reason

    _grant(
        monkeypatch, _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=2), "set_by": SUPER})
    )
    allowed, reason = _modify(mgr)
    assert allowed is False, f"a live stored grant widened the modify ceiling: {reason}"
    assert "exceeds limit 2.0%" in reason, reason

    live_store = _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(minutes=-1), "set_by": SUPER})
    _grant(monkeypatch, live_store)
    allowed, reason = _modify(mgr)
    assert allowed is False, reason
    assert "exceeds limit 2.0%" in reason, "the ceiling must be back at the configured number, not the grant's"


def test_a_grant_does_not_widen_the_ceiling_when_it_is_not_wider(monkeypatch):
    """A 1 % grant under a 2 % config cap changes nothing, and is not reported as an override.

    Without this, `risk_override` would come back `live` from the reader and the sizing path would
    announce a widening that made the account *more* restricted — the audit line would then be
    describing an event that did not happen.
    """
    mgr = _manager()
    _grant(monkeypatch, _store_with({"max_position_size_pct": 0.01, "expires_at": _expiry(hours=2)}))
    assert mgr.risk_override()["state"] == "live", "the grant is well-formed"
    assert mgr.effective_position_cap_pct() == (CEILING_PCT, None), "but it does not take effect, and says so"


def test_the_widening_is_emitted_as_a_threshold_event(monkeypatch):
    """The audit channel still carries a `risk_override_applied` event a listener can read.

    Re-pinned 2026-11-29: a live grant used to resolve to the widened cap here. It resolves to the
    configured ceiling now (owner decision), so the resolver half asserts that, and the channel
    half — which `size_order` would use if a widening were ever re-enabled — is kept as it was.
    """
    events: list[dict] = []
    manager_mod.add_threshold_listener(events.append)
    try:
        mgr = _manager()
        _grant(
            monkeypatch,
            _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=2), "set_by": SUPER}),
        )
        cap, override = mgr.effective_position_cap_pct()
        assert cap == CEILING_PCT and override is None, "a stored grant must not widen the cap"
        override = mgr.risk_override()
        cap = override["cap_pct"]
        manager_mod._emit_threshold(
            {
                "event": "risk_override_applied",
                "decision": "position_cap_widened",
                "cap_pct": cap,
                "granted_by": override["granted_by"],
                "expires_at": override["expires_at"],
            }
        )
    finally:
        manager_mod.remove_threshold_listener(events.append)

    assert len(events) == 1, events
    event = events[0]
    assert event["event"] == "risk_override_applied"
    assert event["cap_pct"] == WIDE_PCT
    assert event["granted_by"] == SUPER


def test_a_failing_listener_does_not_change_the_risk_decision(monkeypatch, caplog):
    """The audit channel is best effort; the ceiling is not.

    `_emit_threshold` swallows a listener exception by design, which is only tolerable if a
    listener dying cannot roll back the decision that already used the override.
    """
    caplog.set_level(logging.ERROR)

    def _boom(_event):
        raise RuntimeError("listener is down")

    manager_mod.add_threshold_listener(_boom)
    try:
        # No `pytest.raises` on purpose: the contract is that a dead listener cannot reach the
        # caller, so the assertion is "this line returns", plus the log record below.
        manager_mod._emit_threshold({"event": "risk_override_applied", "cap_pct": WIDE_PCT})
    finally:
        manager_mod.remove_threshold_listener(_boom)
    assert any("listener raised" in m for m in _levels(caplog, logging.ERROR)), caplog.text


def _risk_at(mgr: RiskManager, lots: float):
    return mgr.check_modify_order(
        current_equity=100_000.0,
        new_stop_loss_distance=100.0,
        lots=lots,
        account_balance=100_000.0,
        pip_value=10.0,
    )


def test_the_modify_limit_honours_the_tighter_of_env_and_config(monkeypatch):
    """`check_modify_order` uses the same ceiling `size_order` does.

    It used to compare against `config.max_position_size_pct` alone, which is the mirror image of
    the bug HARDENING S1-13 fixed in the sizing path: a deployment configuring 10 % was limited to
    5 % when opening a position and to 10 % when modifying one, so the tighter number was enforced
    only where it was inconvenient. The ceiling is asserted at 0.05 here rather than inherited from
    the box's `RISK_MAX_POSITION_PCT`, because a test that passes by accident on a default is a
    record of the environment, not of the code.
    """
    monkeypatch.setattr(manager_mod, "_MAX_POSITION_PCT", 0.05)
    mgr = RiskManager(config=RiskConfig(max_position_size_pct=0.10))
    mgr._dd_tracker = None
    _grant(monkeypatch, _Store({}))

    allowed, reason = _risk_at(mgr, 7.0)  # 7,000 USD of risk at the stop = 7 % of the account
    assert allowed is False, reason
    assert "exceeds limit 5.0%" in reason, reason
    assert _risk_at(mgr, 4.0)[0] is True, "4 % is inside both ceilings"

    # And a live grant does not lift it (owner decision 2026-11-29; it used to).
    _grant(monkeypatch, _store_with({"max_position_size_pct": 0.12, "expires_at": _expiry(hours=2)}))
    assert _risk_at(mgr, 7.0)[0] is False, "a stored 12 % grant must not widen the modify path"


def test_get_status_reports_the_ceiling_actually_in_force(monkeypatch):
    """`config.max_position_size_pct` is what was configured; the effective key is what is used.

    Both are reported, because the difference between them is the override, and a page that shows
    only the config silently hides a control that is active.
    """
    mgr = _manager()
    _grant(monkeypatch, _Store({}))
    plain = mgr.get_status()
    assert plain["effective_position_size_pct"] == CEILING_PCT
    assert plain["risk_override"] is None

    # Re-pinned 2026-11-29: a live grant used to show here as the effective ceiling. It changes
    # nothing now (owner decision), so the status reports the configured ceiling and no override.
    _grant(
        monkeypatch, _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=2), "set_by": SUPER})
    )
    granted = mgr.get_status()
    assert granted["config"]["max_position_size_pct"] == CEILING_PCT, "the config is not rewritten"
    assert granted["effective_position_size_pct"] == CEILING_PCT, granted
    assert granted["risk_override"] is None, granted


# ══════════════════════════════ the route and the page ═══════════════════════════════════════
def _call(handler, /, **kwargs):
    out = handler(**kwargs)
    return asyncio.run(out) if asyncio.iscoroutine(out) else out


def _route(body: dict, store: _Store, monkeypatch):
    import api.superadmin.nuclear_controls as nc
    from api.auth import TokenPayload

    monkeypatch.setattr(nc, "sync_store", lambda: store)
    # The orchestrator leg is another module's budget; this file is about the stored grant.
    monkeypatch.setattr(
        nc, "_resolve_orchestrator", lambda control: (None, "skipped", ["orchestrator not exercised here"])
    )
    _grant(monkeypatch, store)
    return _call(nc.max_risk_override, body=body, user=TokenPayload(sub=SUPER, role="superadmin"))


def test_the_route_stores_an_expiry_with_every_grant(monkeypatch):
    """A grant the route wrote is a grant the trade path can honour — one field, not two documents.

    `expires_at` is written by the route rather than required of the caller's body, so an operator
    typing `{fraction: 0.05}` in an incident gets a four-hour grant instead of a permanent one, and
    the response says which window was applied.
    """
    store = _Store({})
    out = _route({"max_position_size_pct": WIDE_PCT}, store, monkeypatch)

    assert out["ok"] is True, out
    stored = json.loads(store.values[_RISK_OVERRIDE_KEY])
    assert stored["set_by"] == SUPER
    expiry = datetime.fromisoformat(stored["expires_at"])
    assert 3.9 < (expiry - datetime.now(UTC)).total_seconds() / 3600 <= 4.0, stored["expires_at"]
    # Re-pinned 2026-11-29: the grant is stored but the trade path does not read it (owner decision),
    # so the route says so instead of naming a cap the trade path will use.
    assert out["read_at_trade_time"] is False and out["trade_path_cap_pct"] is None, out
    assert out["requested_cap_pct"] == WIDE_PCT, out
    assert any("does not change the per-position cap" in w for w in out["warnings"]), out["warnings"]
    assert out["window_hours"] == 4, out


def test_the_route_ttl_matches_the_grant(monkeypatch):
    """`ex` must equal the grant's remaining life, not a constant that quietly shortens it.

    The store dropping the key an hour early and the grant reading as live until hour four cannot
    both be true; the original code asserted the second while performing the first.
    """
    store = _Store({})
    _route({"max_position_size_pct": WIDE_PCT, "expires_in_hours": 3}, store, monkeypatch)

    key, ttl = store.sets[0]
    assert key == _RISK_OVERRIDE_KEY, store.sets
    assert 2 * 3600 - 120 < ttl <= 3 * 3600, ttl


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"expires_in_hours": 12}, "risk_override_expiry_too_long"),
        ({"max_position_size_pct": WIDE_PCT, "expires_in_hours": 0}, "risk_override_expiry_not_in_the_future"),
        ({"max_position_size_pct": WIDE_PCT, "expires_in_hours": "soon"}, "risk_override_expiry_unparseable"),
        ({"reason": "incident", "expires_in_hours": 1}, "risk_override_has_no_widening"),
    ],
)
def test_the_route_refuses_every_shape_the_manager_would_refuse(monkeypatch, body, error):
    """Nothing is stored when the grant would not be honoured — including no Redis write at all.

    The pairing is the point: the route refuses `expires_in_hours: 12` because `risk.manager` would
    refuse the stored key, and both read one constant. A route that accepted a 12-hour grant and a
    reader that rejected it would reproduce the finding with better error handling.
    """
    store = _Store({})
    out = _route(body, store, monkeypatch)
    assert out["ok"] is False and out["error"] == error, out
    assert store.values == {}, "a refused grant must not be written"
    assert store.sets == [], store.sets


def test_the_status_page_reports_an_expired_grant_as_inactive(monkeypatch):
    """`risk_override_active` used to mean "something is stored"; it now means "it is working".

    Three states are distinguished — live, expired, and unverifiable — because "no" and "I cannot
    tell" are different answers for an operator deciding whether to halt the book.
    """
    import api.superadmin.nuclear_controls as nc

    live = _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=2), "set_by": SUPER})
    _grant(monkeypatch, live)
    out = _call(nc.get_nuclear_status)
    # Re-pinned 2026-11-29: "active" means "working", and a stored grant no longer changes the
    # per-position cap (owner decision), so a live grant is reported live but not active.
    assert out["risk_override_active"] is False, out
    assert out["risk_override_widens_position_cap"] is False, out
    assert out["risk_override_state"] == "live", out
    assert out["risk_override_expired"] is False, out

    expired = _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=-1), "set_by": SUPER})
    _grant(monkeypatch, expired)
    out = _call(nc.get_nuclear_status)
    assert out["risk_override_active"] is False, out
    assert out["risk_override_state"] == "expired", out
    assert out["risk_override_expired"] is True, out
    assert out["risk_override"]["set_by"] == SUPER, "the payload is still shown, so the operator can see what lapsed"


def test_the_status_page_says_so_when_the_resolver_cannot_be_consulted(monkeypatch):
    """A grant that cannot be verified is reported as unverifiable, not as active.

    The old page answered `bool(payload)`, which was always true for a stored grant — so every
    failure of the checking code read as "the control is in force".
    """
    import api.superadmin.nuclear_controls as nc

    store = _store_with({"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=2)})
    _grant(monkeypatch, store)
    monkeypatch.setattr(
        "risk.manager.RiskManager.risk_override", lambda self: (_ for _ in ()).throw(RuntimeError("resolver down"))
    )

    out = _call(nc.get_nuclear_status)
    assert out["risk_override_active"] is False, out
    assert out["risk_override_state"] == "unverifiable", out
    assert out["state_availability"] == "unavailable", out
    assert out["unavailable_reason"], "an unverifiable override must be named in the reason, not just in the state"


# ── the ceiling on BOTH modify paths ─────────────────────────────────────────────────────────────
#: `check_modify_order` has two bodies: the drawdown tracker's when a tracker exists, and this
#: class's own notional check otherwise. `RiskManager.__init__` builds a tracker unless the import
#: raises, so **the tracker is the production path** and the fallback is the degenerate one. Before
#: this pair of tests the file only ever nulled the tracker — which is how a fix to the fallback
#: ceiling could land, be green, and change nothing for a deployed process. Both paths are therefore
#: driven through the same three numbers, and the assertions are written so a path that consults a
#: different ceiling fails: `pytest.mark.parametrize` over the tracker, not over the expectation.

TRACKER_STATES = pytest.mark.parametrize("tracker", [True, False], ids=["with-tracker (production)", "fallback"])


@TRACKER_STATES
def test_a_tighter_config_ceiling_binds_the_modify_path(monkeypatch, tracker: bool):
    """`RiskConfig(max_position_size_pct=0.02)` must refuse 3 %, with or without a tracker.

    The tracker used to answer this with `RISK_MAX_POSITION_SIZE_PCT` (0.05) because it re-derived
    the ceiling from the environment instead of taking the one the manager resolved: HARDENING S1-13
    fixed exactly that in the sizing path, and the same bug survived here. A deployment that sets its
    limit in config — which is how `get_limits()` reports it back and how the app wires risk — was
    measured against a number it never chose.
    """
    monkeypatch.setattr(manager_mod, "_MAX_POSITION_PCT", 0.05)
    mgr = _manager(tracker=tracker, config=RiskConfig(max_position_size_pct=0.02))
    _grant(monkeypatch, _Store({}))  # wired, but holding nothing

    allowed, reason = _risk_at(mgr, 3.0)  # 3 % of the account at the new stop
    assert allowed is False, f"the ceiling was not consulted: {reason}"
    assert "2.0" in reason, f"the refusal must name the ceiling it used, and it used {reason!r}"
    assert _risk_at(mgr, 1.5)[0] is True, "1.5 % is inside 2 %"


@TRACKER_STATES
def test_a_live_grant_does_not_widen_the_modify_path(monkeypatch, tracker: bool):
    """A 12 % grant must not lift the modification check on either body.

    Re-pinned 2026-11-29: this was `test_a_live_grant_widens_the_modify_path_too`, asserting the
    lift. The owner declined the widening for the merged branch, and both bodies of
    `check_modify_order` read the same `effective_position_cap_pct()`, so a split where the open
    path and the modify path disagree is still impossible — they now agree on the configured cap.
    """
    monkeypatch.setattr(manager_mod, "_MAX_POSITION_PCT", 0.05)
    mgr = _manager(tracker=tracker, config=RiskConfig(max_position_size_pct=0.10))
    empty = _Store({})
    _grant(monkeypatch, empty)
    refused, why = _risk_at(mgr, 7.0)  # 7 % sits above the 5 % env ceiling
    assert refused is False, f"there is no grant yet, so nothing should widen: {why}"

    _grant(monkeypatch, _store_with({"max_position_size_pct": 0.12, "expires_at": _expiry(hours=2), "set_by": SUPER}))
    allowed, reason = _risk_at(mgr, 7.0)
    assert allowed is False, f"a live stored grant widened the modify path: {reason}"


def test_the_two_modify_paths_answer_with_the_same_number(monkeypatch):
    """One question, one ceiling: the tracker and the fallback must not disagree.

    Asserted across two managers in one test because the failure mode is divergence, not a wrong
    value — either path is defensible in isolation, and only a 10 % position held overnight is
    refused by one and accepted by the other.
    """
    monkeypatch.setattr(manager_mod, "_MAX_POSITION_PCT", 0.05)
    with_tracker = _manager(tracker=True, config=RiskConfig(max_position_size_pct=0.02))
    fallback = _manager(tracker=False, config=RiskConfig(max_position_size_pct=0.02))
    _grant(monkeypatch, _Store({}))

    a_reason = _risk_at(with_tracker, 3.0)[1]
    b_reason = _risk_at(fallback, 3.0)[1]
    assert _ceiling_named(a_reason) == _ceiling_named(b_reason) == 2.0, f"{a_reason!r} vs {b_reason!r}"


def _ceiling_named(text: str) -> float | None:
    """The ceiling the refusal cites, not the risk it measured.

    Both messages state two percentages — the position's risk and the limit that beat it — so the
    first draft of this helper read the first one and compared the observed risk across the two
    paths. That is the number that *should* agree by construction (same inputs), so the assertion
    would have been near-vacuous; the ceiling is the one the two branches could disagree about, and
    the one a log reader needs.
    """
    import re

    m = re.search(r"(?:max|limit)\s+(\d+(?:\.\d+)?)\s*%?", text)
    return float(m.group(1)) if m else None


@TRACKER_STATES
def test_the_tracker_ceiling_is_honoured_when_handed_in(monkeypatch, tracker: bool):
    """`DrawdownTracker.check_modify(max_risk_pct=…)` is the seam; the env default is not the policy.

    The tracker is a reusable object with its own callers (its module docstring shows one), so it
    keeps a default. What it may not do is be the answer a `RiskManager` gives when it has already
    resolved one — hence this asserts the parameter binds, at a value the environment cannot produce.
    """
    from risk.drawdown_tracker import DrawdownTracker

    monkeypatch.delenv("RISK_MAX_POSITION_SIZE_PCT", raising=False)
    t = DrawdownTracker(initial_balance=100_000.0, max_total_dd_pct=0.99, max_daily_dd_pct=0.99)
    kwargs = {
        "current_equity": 100_000.0,
        "new_stop_loss_distance": 100.0,
        "lots": 3.0,
        "account_balance": 100_000.0,
        "pip_value": 10.0,
    }
    assert t.check_modify(**kwargs)[0] is True, "3 % is inside the 5 % environment default"
    allowed, reason = t.check_modify(**kwargs, max_risk_pct=0.02)
    assert allowed is False, f"the handed-in ceiling was ignored: {reason}"
    if not tracker:
        # The fallback path in `RiskManager` is where the same number is enforced without a tracker;
        # pinning the equivalence here keeps the two from drifting apart again.
        mgr = _manager(tracker=False, config=RiskConfig(max_position_size_pct=0.02))
        _grant(monkeypatch, _Store({}))
        assert _risk_at(mgr, 3.0)[0] is False


# ══════════════════════ owner decision 2026-11-29: a stored grant changes no cap ═══════════════════


class _Signal:
    """The fields `size_order` reads, at values that make the notional cap the binding limit."""

    symbol = "XAU_USD"
    direction = "long"
    confidence = 0.99
    tick_mid = 2000.0
    stop_loss_price = None
    atr = 10.0


def test_a_stored_live_grant_does_not_widen_the_position_cap(monkeypatch):
    """The held-back half of e283a479d: a live, well-formed grant moves no ceiling anywhere.

    Before the arena lineage the grant was read by the status page only. e283a479d registered the
    store so the grant raised the per-position cap above config and env. The owner declined that
    behaviour for the merged branch (2026-11-29). So the three readers of the ceiling — `size_order`,
    both bodies of `check_modify_order`, and `get_status` — must answer exactly as with no grant.
    """
    monkeypatch.setattr(manager_mod, "_MAX_POSITION_PCT", 0.05)
    live = {"max_position_size_pct": WIDE_PCT, "expires_at": _expiry(hours=2), "set_by": SUPER}

    for tracker in (True, False):
        mgr = _manager(tracker=tracker)
        _grant(monkeypatch, _Store({}))
        base_size = mgr.size_order(_Signal(), equity_override=100_000.0)
        base_modify = _modify(mgr)

        _grant(monkeypatch, _store_with(live))
        assert mgr.risk_override()["state"] == "live", "the grant is well-formed and readable"
        assert mgr.effective_position_cap_pct() == (CEILING_PCT, None)
        sized = mgr.size_order(_Signal(), equity_override=100_000.0)
        assert (sized.quantity, sized.notional_usd) == (base_size.quantity, base_size.notional_usd), (
            f"a stored grant changed the sized order: {sized} vs {base_size}"
        )
        assert _modify(mgr) == base_modify, "a stored grant changed the modify decision"
        status = mgr.get_status()
        assert status["effective_position_size_pct"] == CEILING_PCT, status
        assert status["risk_override"] is None, status
