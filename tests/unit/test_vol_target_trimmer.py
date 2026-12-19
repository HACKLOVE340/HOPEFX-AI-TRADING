# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The reduce-only vol-target trimmer (ADR 0072 D3; design s.9a, tests T19-T24).

Fails on the tree before ``risk/vol_target_trim.py`` existed: nothing trimmed.
"""

from __future__ import annotations

import asyncio
import json
import random
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from core import idempotency
from risk import vol_target as vt
from risk import vol_target_trim as tr
from tests.unit.test_portfolio_vol_target import _bars, _corr_bars

CFG = vt.VolTargetConfig(portfolio_target=0.10, position_budget=0.01, source="default")


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv(vt.FLAG, "true")
    monkeypatch.setenv(vt.TRIM_FLAG, "true")
    monkeypatch.setenv("TRADING_MODE", "paper")
    for name in ("LIVE_TRADING_ENABLED", "FEATURE_LIVE_TRADING"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VOL_TARGET_TRIM_STATE", str(tmp_path / "trim_state.json"))
    idempotency.reset_for_testing()
    vt.reset_for_testing()
    yield
    idempotency.reset_for_testing()


class Fake:
    """Injected gates. ``sent`` records every partial close that reached the 'broker'."""

    def __init__(self, positions, *, vol=0.40, equity=10_000.0, outcome=tr.CONFIRMED):
        self.positions_rows = positions
        self.vol = vol
        self.equity_value = equity
        self.outcome = outcome
        self.kill = None
        self.halt = None
        self.stale = None
        self.invariant = None
        self.sent: list[tuple[str, str, Decimal]] = []
        self.bars_fn = None

    def gates(self, config=None):
        async def positions(_a):
            return self.positions_rows

        async def equity(_a):
            return self.equity_value

        async def bars(sym):
            if self.bars_fn is not None:
                return self.bars_fn(sym)
            return _bars(self.vol) if sym == "XAUUSD" else _corr_bars(self.vol, +1)

        async def partial_close(account, pid, qty):
            self.sent.append((account, pid, qty))
            if self.outcome == "raise":
                raise TimeoutError("no answer")
            return self.outcome

        return tr.TrimGates(
            kill_switch=lambda: self.kill,
            halted=lambda a: self.halt,
            quote=lambda a, s: self.stale,
            invariants=lambda p, a: self.invariant,
            partial_close=partial_close,
            positions=positions,
            equity=equity,
            bars=bars,
            config=(lambda: config or CFG),
        )


def _run(fake, **kw):
    return asyncio.run(tr.run_cycle("acct-1", fake.gates(kw.pop("config", None)), **kw))


LONG = [tr.TrimPosition("p1", "XAUUSD", 20.0, 100.0)]  # weight 0.2 x 0.4 = 0.08 > budget 0.01


# ── T19: never reverses or adds ─────────────────────────────────────────────


class TestNeverReversesOrAdds:
    def test_a_rise_trims_on_the_positions_own_side(self):
        plans, why = tr.plan_trims(
            positions=LONG, equity=10_000.0, bars_by_symbol={"XAUUSD": _bars(0.40)}, config=CFG, now=_now()
        )
        assert why is None
        [p] = plans
        assert p.close_side == "SELL"
        assert p.target == Decimal("2.5000")  # weight 0.025 x 0.40 = 0.01
        assert p.trim == Decimal("17.5000")
        assert Decimal(0) < p.trim <= p.quantity

    def test_a_short_is_trimmed_by_buying(self):
        short = [tr.TrimPosition("p2", "XAUUSD", -20.0, 100.0)]
        [p], _ = tr.plan_trims(
            positions=short, equity=10_000.0, bars_by_symbol={"XAUUSD": _bars(0.40)}, config=CFG, now=_now()
        )
        assert p.close_side == "BUY"

    def test_a_fall_in_vol_produces_no_order(self):
        small = [tr.TrimPosition("p1", "XAUUSD", 2.0, 100.0)]  # weight 0.02 x 0.2 = 0.004 < 0.01
        fake = Fake(small, vol=0.20)
        out = _run(fake)
        assert fake.sent == []
        assert out == []

    def test_property_trim_is_always_in_zero_to_quantity(self):
        rng = random.Random(7)
        for _ in range(300):
            book = [
                tr.TrimPosition(f"p{i}", sym, rng.choice([-1, 1]) * rng.uniform(0.01, 500), rng.uniform(1, 3000))
                for i, sym in enumerate(rng.sample(["XAUUSD", "XAGUSD"], k=rng.randint(1, 2)))
            ]
            cfg = vt.VolTargetConfig(rng.uniform(0.005, 0.10), rng.uniform(0.0005, 0.01), "test")
            vol = rng.choice([0.05, 0.2, 0.8, 3.0])
            bars = {"XAUUSD": _bars(vol), "XAGUSD": _corr_bars(vol, rng.choice([-1, 1]))}
            plans, why = tr.plan_trims(
                positions=book, equity=rng.uniform(1e3, 1e7), bars_by_symbol=bars, config=cfg, now=_now()
            )
            assert why is None
            for p in plans:
                pos = next(b for b in book if b.position_id == p.position_id)
                assert Decimal(0) < p.trim <= p.quantity
                assert p.close_side == ("SELL" if pos.signed_quantity > 0 else "BUY")
                assert p.target >= 0

    def test_the_cycle_sends_the_planned_trim_once(self):
        fake = Fake(LONG)
        out = _run(fake)
        assert fake.sent == [("acct-1", "p1", Decimal("17.5000"))]
        assert out[-1]["outcome"] == "sent"


# ── T20: gates ──────────────────────────────────────────────────────────────


class TestGates:
    @pytest.mark.parametrize(
        "attr,reason",
        [
            ("kill", "vol_target_trim:skipped:kill_switch:active"),
            ("halt", "vol_target_trim:skipped:halted:active"),
            ("stale", "vol_target_trim:skipped:stale_quote:active"),
            ("invariant", "vol_target_trim:skipped:invariant:active"),
        ],
    )
    def test_each_gate_yields_no_order_and_a_ledger_entry(self, attr, reason):
        from ai.ledger import decisions

        decisions.reset_for_testing()
        fake = Fake(LONG)
        setattr(fake, attr, "active")
        out = _run(fake)
        assert fake.sent == []
        assert out[-1]["reason"] == reason
        assert any(e.refused_by == reason for e in decisions.entries(refused_only=True))

    def test_stale_daily_bars_trim_nothing(self):
        fake = Fake(LONG)
        fake.bars_fn = lambda s: _bars(0.4, end=_now() - 10 * 86400)
        out = _run(fake)
        assert fake.sent == []
        assert out[-1]["reason"] == "vol_target_trim:skipped:vol_target:stale:XAUUSD"

    def test_invalid_config_trims_nothing(self):
        fake = Fake(LONG)

        def bad():
            raise vt.VolTargetRefusal("config_unavailable")

        gates = fake.gates()
        gates.config = bad
        out = asyncio.run(tr.run_cycle("acct-1", gates))
        assert fake.sent == []
        assert out[-1]["reason"] == "vol_target_trim:skipped:vol_target:config_unavailable"


# ── T21: unknown outcome ────────────────────────────────────────────────────


class TestUnknownOutcome:
    @pytest.mark.parametrize("outcome", [tr.UNKNOWN, "raise"])
    def test_unknown_marks_the_key_suspends_and_sends_nothing_more(self, outcome):
        fake = Fake(LONG, outcome=outcome)
        out = _run(fake)
        assert out[-1]["outcome"] == "unknown"
        assert len(fake.sent) == 1
        state = tr.TrimState()
        assert state.suspended("acct-1")["reason"] == "unknown_outcome"
        # next cycle, a day later: no retry on the same key or a new one
        fake.outcome = tr.CONFIRMED
        later = datetime.now(UTC) + timedelta(days=1)
        out2 = _run(fake, now=later)
        assert len(fake.sent) == 1
        assert out2[-1]["reason"] == "vol_target_trim:skipped:suspended"
        # the key itself is held as unknown
        key = f"trim:acct-1:p1:{(int(_now() // 86400)) * 86400}"
        with pytest.raises(idempotency.IdempotencyConflict):
            idempotency.begin("acct-1", key, {"position_id": "p1", "trim": "17.5000", "side": "SELL"})
        assert tr.health_status().startswith("on:paper:suspended:1")

    def test_release_restores_the_trimmer(self):
        fake = Fake(LONG, outcome=tr.UNKNOWN)
        _run(fake)
        state = tr.TrimState()
        assert state.release("acct-1", "ops", state.suspended("acct-1"))
        assert tr.TrimState().suspended("acct-1") is None

    def test_a_broker_refusal_is_recorded_and_not_retried_in_the_cycle(self):
        fake = Fake(LONG, outcome=tr.REFUSED)
        out = _run(fake)
        assert [o["outcome"] for o in out] == ["refused"]
        assert tr.TrimState().suspended("acct-1") is None


# ── T22: rate limits survive a restart ──────────────────────────────────────


class TestRateLimit:
    def test_per_position_interval_holds_across_a_new_state_object(self):
        fake = Fake(LONG)
        t0 = datetime.now(UTC)
        _run(fake, now=t0)
        idempotency.reset_for_testing()  # a restart loses the in-memory key store
        out = _run(fake, now=t0 + timedelta(hours=1), state=tr.TrimState())
        assert len(fake.sent) == 1
        assert out[-1]["reason"] == "vol_target_trim:skipped:rate_limited:position_interval"

    def test_daily_cap(self, monkeypatch):
        monkeypatch.setenv("VOL_TARGET_TRIM_MAX_PER_DAY", "1")
        two = [tr.TrimPosition("p1", "XAUUSD", 20.0, 100.0), tr.TrimPosition("p2", "XAGUSD", 40.0, 50.0)]
        fake = Fake(two)
        out = _run(fake)
        assert len(fake.sent) == 1
        assert out[-1]["reason"] == "vol_target_trim:skipped:rate_limited:daily_cap"

    def test_an_unreadable_state_file_trims_nothing(self, tmp_path):
        state = tr.TrimState(tmp_path / "trim_state.json")
        state.path.write_text("{broken")
        fake = Fake(LONG)
        out = _run(fake, state=state)
        assert fake.sent == []
        assert out[-1]["reason"] == "vol_target_trim:skipped:state_unreadable"


# ── T23: off by default, never in a live-looking environment ────────────────


class TestNotConstructed:
    @pytest.mark.parametrize("unset", [vt.TRIM_FLAG, vt.FLAG])
    def test_flag_off_sends_nothing(self, monkeypatch, unset):
        monkeypatch.delenv(unset)
        fake = Fake(LONG)
        out = _run(fake)
        assert fake.sent == []
        assert out[-1]["reason"] == "vol_target_trim:skipped:off"
        assert tr.health_status() == "off"

    @pytest.mark.parametrize(
        "env", [("TRADING_MODE", "live"), ("LIVE_TRADING_ENABLED", "true"), ("FEATURE_LIVE_TRADING", "1")]
    )
    def test_live_looking_environment_sends_nothing(self, monkeypatch, env):
        monkeypatch.setenv(*env)
        fake = Fake(LONG)
        out = _run(fake)
        assert fake.sent == []
        assert out[-1]["reason"].startswith("vol_target_trim:skipped:live_looking")
        assert tr.health_status() == "not_started:live_looking"


# ── T24: unmeasured vol is "no trim", never "trim to zero" ──────────────────


class TestUnmeasuredIsNoTrim:
    @pytest.mark.parametrize(
        "bars_fn",
        [
            lambda s: [],
            lambda s: [{"timestamp": b["timestamp"], "close": 100.0} for b in _bars(0.2)],
            lambda s: _bars(0.2)[:30],
        ],
    )
    def test_no_close_to_zero_order(self, bars_fn):
        fake = Fake(LONG)
        fake.bars_fn = bars_fn
        out = _run(fake)
        assert fake.sent == []
        assert out[-1]["outcome"] == "skipped"

    def test_unmeasured_equity_or_mark(self):
        fake = Fake([tr.TrimPosition("p1", "XAUUSD", 20.0, 0.0)])
        assert _run(fake)[-1]["reason"] == "vol_target_trim:skipped:vol_target:book_unmeasured"
        fake = Fake(LONG, equity=float("nan"))
        assert _run(fake)[-1]["reason"] == "vol_target_trim:skipped:vol_target:equity_unmeasured"
        assert fake.sent == []


def test_partial_close_status_mapping():
    assert tr.classify_partial_close_status(200) == tr.CONFIRMED
    assert tr.classify_partial_close_status(409) == tr.REFUSED
    assert tr.classify_partial_close_status(422) == tr.REFUSED
    assert tr.classify_partial_close_status(503) == tr.REFUSED
    for unknown in (None, 500, 502, 504):
        assert tr.classify_partial_close_status(unknown) == tr.UNKNOWN


def _now() -> float:
    import time

    return time.time()


class _FailingIdempotency:
    def __init__(self, *, fail_complete=False, fail_unknown=False):
        self.fail_complete = fail_complete
        self.fail_unknown = fail_unknown

    def begin(self, *args):
        return idempotency.begin(*args)

    def complete(self, *args):
        if self.fail_complete:
            raise idempotency.IdempotencyUnavailable("write failed")
        return idempotency.complete(*args)

    def mark_unknown(self, *args):
        if self.fail_unknown:
            raise idempotency.IdempotencyUnavailable("write failed")
        return idempotency.mark_unknown(*args)

    def release(self, *args):
        return idempotency.release(*args)


async def test_unknown_marker_failure_still_suspends_account(monkeypatch):
    fake = Fake(LONG, outcome=tr.UNKNOWN)
    gates = fake.gates()
    gates.idempotency = _FailingIdempotency(fail_unknown=True)
    out = await tr.run_cycle("acct-1", gates)
    assert out[-1]["outcome"] == "unknown"
    assert tr.TrimState().suspended("acct-1")["reason"] == "unknown_outcome"
    later = await tr.run_cycle("acct-1", gates, now=datetime.now(UTC) + timedelta(days=1))
    assert later[-1]["reason"] == "vol_target_trim:skipped:suspended"
    assert len(fake.sent) == 1


async def test_confirmation_write_failure_suspends_before_further_trims():
    fake = Fake(LONG, outcome=tr.CONFIRMED)
    gates = fake.gates()
    gates.idempotency = _FailingIdempotency(fail_complete=True, fail_unknown=True)
    out = await tr.run_cycle("acct-1", gates)
    assert out[-1]["reason"] == "vol_target_trim:confirmation_unrecorded"
    assert tr.TrimState().suspended("acct-1")["reason"] == "unknown_outcome"
    later = await tr.run_cycle("acct-1", gates, now=datetime.now(UTC) + timedelta(days=1))
    assert later[-1]["reason"] == "vol_target_trim:skipped:suspended"
    assert len(fake.sent) == 1


async def test_cancelled_submission_suspends_even_if_unknown_write_fails():
    fake = Fake(LONG)
    gates = fake.gates()
    gates.idempotency = _FailingIdempotency(fail_unknown=True)
    started = asyncio.Event()

    async def blocked(account, pid, qty):
        fake.sent.append((account, pid, qty))
        started.set()
        await asyncio.Event().wait()

    gates.partial_close = blocked
    task = asyncio.create_task(tr.run_cycle("acct-1", gates))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert tr.TrimState().suspended("acct-1")["reason"] == "unknown_outcome"
    later = await tr.run_cycle("acct-1", gates, now=datetime.now(UTC) + timedelta(days=1))
    assert later[-1]["reason"] == "vol_target_trim:skipped:suspended"
    assert len(fake.sent) == 1


async def test_failed_suspension_write_latches_account_in_current_process(monkeypatch):
    monkeypatch.setattr(tr, "_SUSPENSION_FAILURES", set())
    fake = Fake(LONG, outcome=tr.UNKNOWN)
    state = tr.TrimState()
    monkeypatch.setattr(state, "suspend", lambda *_: (_ for _ in ()).throw(OSError("disk unavailable")))
    gates = fake.gates()
    gates.idempotency = _FailingIdempotency(fail_unknown=True)
    out = await tr.run_cycle("acct-1", gates, state=state)
    assert out[-1]["outcome"] == "unknown"
    assert state.suspended("acct-1") is None
    assert tr.health_status(state) == "on:paper:suspension_unpersisted:1"
    later = await tr.run_cycle("acct-1", gates, state=state, now=datetime.now(UTC) + timedelta(days=1))
    assert later[-1]["reason"] == "vol_target_trim:skipped:suspension_unpersisted"
    assert len(fake.sent) == 1


def test_successful_suspension_does_not_clear_an_earlier_write_failure(monkeypatch):
    monkeypatch.setattr(tr, "_SUSPENSION_FAILURES", {"acct-1"})
    [plan], refusal = tr.plan_trims(
        positions=LONG, equity=10_000.0, bars_by_symbol={"XAUUSD": _bars(0.40)}, config=CFG, now=_now()
    )
    assert refusal is None
    state = tr.TrimState()
    tr._suspend_uncertain(state, "acct-1", plan, "key")
    assert state.suspended("acct-1") is not None
    assert tr.health_status(state) == "on:paper:suspension_unpersisted:1"


async def test_cancelled_threaded_close_may_finish_after_account_is_suspended():
    import threading

    fake = Fake(LONG)
    gates = fake.gates()
    started = threading.Event()
    proceed = threading.Event()
    finished = threading.Event()

    def venue_worker(account, pid, qty):
        fake.sent.append((account, pid, qty))
        started.set()
        try:
            if not proceed.wait(5):
                raise TimeoutError("test worker not released")
            return tr.CONFIRMED
        finally:
            finished.set()

    async def threaded_close(account, pid, qty):
        return await asyncio.to_thread(venue_worker, account, pid, qty)

    gates.partial_close = threaded_close
    task = asyncio.create_task(tr.run_cycle("acct-1", gates))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not finished.is_set()
        assert tr.TrimState().suspended("acct-1")["reason"] == "unknown_outcome"
        next_run = await tr.run_cycle("acct-1", gates, now=datetime.now(UTC) + timedelta(days=1))
        assert next_run[-1]["reason"] == "vol_target_trim:skipped:suspended"
        assert len(fake.sent) == 1
    finally:
        proceed.set()
        assert await asyncio.to_thread(finished.wait, 2)


@pytest.mark.parametrize("outcome", [tr.CONFIRMED, tr.UNKNOWN])
async def test_stale_trim_cannot_mutate_replacement_claim_and_suspends(monkeypatch, outcome):
    monkeypatch.setattr(idempotency, "_redis", lambda: None)
    monkeypatch.setattr(idempotency, "_local", {})
    fake = Fake(LONG, outcome=outcome)
    gates = fake.gates()
    original = gates.partial_close
    claim = {}
    begin = idempotency.begin

    def remember(account, key, body, claim_id=None):
        claim.update(account=account, key=key, body=body)
        return begin(account, key, body, claim_id)

    monkeypatch.setattr(idempotency, "begin", remember)

    async def replace_during_close(account, position, quantity):
        result = await original(account, position, quantity)
        full = idempotency._full_key(account, claim["key"])
        with idempotency._LOCAL_LOCK:
            idempotency._local.pop(full)
        assert begin(account, claim["key"], claim["body"], "replacement") is None
        return result

    gates.partial_close = replace_during_close
    result = await tr.run_cycle("acct-1", gates)
    assert result[-1]["outcome"] == "unknown"
    assert tr.TrimState().suspended("acct-1")["reason"] == "unknown_outcome"
    assert len(fake.sent) == 1
    with pytest.raises(idempotency.IdempotencyConflict):
        begin("acct-1", claim["key"], claim["body"])
    idempotency.complete("acct-1", claim["key"], claim["body"], {"outcome": "replacement"}, "replacement")
    assert begin("acct-1", claim["key"], claim["body"]) == {"outcome": "replacement"}


async def test_refused_trim_with_replaced_claim_cannot_release_the_new_owner(monkeypatch):
    monkeypatch.setattr(idempotency, "_redis", lambda: None)
    monkeypatch.setattr(idempotency, "_local", {})
    fake = Fake(LONG, outcome=tr.REFUSED)
    gates = fake.gates()
    claim = {}
    begin = idempotency.begin

    def remember(account, key, body, claim_id=None):
        claim.update(account=account, key=key, body=body)
        return begin(account, key, body, claim_id)

    monkeypatch.setattr(idempotency, "begin", remember)

    async def replace_during_close(account, position, quantity):
        fake.sent.append((account, position, quantity))
        with idempotency._LOCAL_LOCK:
            idempotency._local.pop(idempotency._full_key(account, claim["key"]))
        assert begin(account, claim["key"], claim["body"], "replacement") is None
        return tr.REFUSED

    gates.partial_close = replace_during_close
    with pytest.raises(idempotency.IdempotencyUnavailable):
        await tr.run_cycle("acct-1", gates)
    assert len(fake.sent) == 1
    with pytest.raises(idempotency.IdempotencyConflict):
        begin("acct-1", claim["key"], claim["body"])


def _process_admit(path, position, now, barrier, results):
    try:
        barrier.wait(timeout=10)
        results.put(("ok", tr.TrimState(path).admit_attempt("same-account", position, now)))
    except Exception as exc:
        results.put(("error", repr(exc)))


def _process_suspend(path, account, barrier, results):
    try:
        barrier.wait(timeout=10)
        tr.TrimState(path).suspend(account, "unknown_outcome", "p", "key")
        results.put(("ok", account))
    except Exception as exc:
        results.put(("error", repr(exc)))


def _concurrent_processes(target, arguments, tmp_path):
    import multiprocessing

    ctx = multiprocessing.get_context("fork")
    barrier = ctx.Barrier(len(arguments))
    results = ctx.Queue()
    workers = [
        ctx.Process(target=target, args=(str(tmp_path / "state.json"), *args, barrier, results)) for args in arguments
    ]
    for worker in workers:
        worker.start()
    output = [results.get(timeout=15) for _ in workers]
    for worker in workers:
        worker.join(timeout=15)
        assert worker.exitcode == 0
    assert all(kind == "ok" for kind, _ in output), output
    return [value for _, value in output]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock and fork required")
def test_cross_process_same_position_admission_has_one_winner(tmp_path):
    now = datetime.now(UTC)
    outcomes = _concurrent_processes(_process_admit, [("p1", now)] * 8, tmp_path)
    assert outcomes.count(None) == 1
    assert outcomes.count("rate_limited:position_interval") == 7


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock and fork required")
def test_cross_process_daily_cap_and_suspensions_are_preserved(tmp_path):
    now = datetime.now(UTC)
    outcomes = _concurrent_processes(_process_admit, [(f"p{i}", now) for i in range(8)], tmp_path)
    assert outcomes.count(None) == 3
    assert outcomes.count("rate_limited:daily_cap") == 5
    accounts = [f"account-{i}" for i in range(8)]
    _concurrent_processes(_process_suspend, [(account,) for account in accounts], tmp_path)
    state = tr.TrimState(tmp_path / "state.json")
    assert state.suspended_accounts() == sorted(accounts)
    assert state.admit_attempt(accounts[0], "new-position", now) == "suspended"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX flock required")
def test_lock_failure_refuses_state_and_health_does_not_report_clean(tmp_path, monkeypatch):
    import fcntl

    state = tr.TrimState(tmp_path / "state.json")

    def unavailable(*_args):
        raise OSError("lock unavailable")

    monkeypatch.setattr(fcntl, "flock", unavailable)
    with pytest.raises(tr.TrimStateUnreadable):
        state.admit_attempt("acct", "p1", datetime.now(UTC))
    assert state.suspended_accounts() == ["<state unreadable>"]


@pytest.mark.parametrize("bad_account", [[], {"last_trim": []}, {"count": -1}, {"count": True}, {"count": "2"}])
def test_corrupt_account_state_refuses_admission(tmp_path, bad_account):
    import json

    path = tmp_path / "state.json"
    path.write_text(json.dumps({"accounts": {"acct": bad_account}}))
    with pytest.raises(tr.TrimStateUnreadable):
        tr.TrimState(path).admit_attempt("acct", "p", datetime.now(UTC))


async def test_suspension_after_initial_check_but_before_admission_prevents_close(monkeypatch):
    monkeypatch.setattr(idempotency, "_redis", lambda: None)
    monkeypatch.setattr(idempotency, "_local", {})
    fake = Fake(LONG)
    begin = idempotency.begin

    def claim_then_suspend(account, key, body, claim_id=None):
        result = begin(account, key, body, claim_id)
        tr.TrimState().suspend(account, "unknown_outcome", "other-position", "other-key")
        return result

    monkeypatch.setattr(idempotency, "begin", claim_then_suspend)
    result = await tr.run_cycle("acct-1", fake.gates())
    assert result[-1]["reason"] == "vol_target_trim:skipped:suspended"
    assert not fake.sent
    assert tr.TrimState().suspended("acct-1")["key"] == "other-key"


def test_release_fences_replaced_suspension_even_for_same_incident(tmp_path):
    state = tr.TrimState(tmp_path / "state.json")
    state.suspend("acct", "unknown_outcome", "p1", "key")
    original = state.suspended("acct")
    state.suspend("acct", "unknown_outcome", "p1", "key")
    current = state.suspended("acct")
    assert original["suspension_id"] != current["suspension_id"]
    assert current["prior_suspensions"] == [original]
    assert not state.release("acct", "ops", original)
    assert state.suspended("acct") == current
    assert state.release("acct", "ops", current)


def test_release_requires_an_exact_nonempty_snapshot_and_supports_legacy_records(tmp_path):
    state = tr.TrimState(tmp_path / "state.json")
    legacy = {"reason": "unknown_outcome", "position_id": "p1", "key": "key", "at": "old"}
    state.path.write_text(json.dumps({"accounts": {"acct": {"suspended": legacy}}}))
    assert not state.release("acct", "ops", {})
    assert not state.release("acct", "ops", {"reason": "unknown_outcome"})
    assert state.suspended("acct") == legacy
    assert state.release("acct", "ops", legacy)


def test_multiple_suspensions_retain_every_incident_for_review(tmp_path):
    state = tr.TrimState(tmp_path / "state.json")
    for i in range(4):
        state.suspend("acct", "unknown_outcome", f"p{i}", f"key-{i}")
    current = state.suspended("acct")
    assert [entry["key"] for entry in current["prior_suspensions"]] == ["key-0", "key-1", "key-2"]
    assert current["key"] == "key-3"
    assert all("prior_suspensions" not in entry for entry in current["prior_suspensions"])
    assert state.release("acct", "ops", current)
    saved = json.loads(state.path.read_text())["accounts"]["acct"]["released"]["was"]
    assert saved == current


def test_malformed_existing_suspension_history_is_not_overwritten(tmp_path):
    state = tr.TrimState(tmp_path / "state.json")
    bad = {"key": "old", "prior_suspensions": "corrupt"}
    state.path.write_text(json.dumps({"accounts": {"acct": {"suspended": bad}}}))
    with pytest.raises(tr.TrimStateUnreadable):
        state.suspend("acct", "unknown_outcome", "new", "new-key")
    assert state.suspended("acct") == bad
