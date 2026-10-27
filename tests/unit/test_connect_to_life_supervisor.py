# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""connect_to_life.py: the operator supervisor's drawdown stop, reporting, wiring and shutdown.

No test starts a real engine, brain, scanner or Telegram client. The engine, the
security modules, `notifications`, `app` and aiohttp are replaced with fakes in
sys.modules or on the module under test.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
import types
from datetime import datetime

import pytest

import connect_to_life as ctl

pytestmark = pytest.mark.unit

# The real _telegram, captured at import, before the autouse fixture replaces it.
_TELEGRAM_ORIGINAL = ctl._telegram


# ── fixtures and fakes ────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    sent: list[tuple[str, str, str]] = []

    async def _fake_telegram(token, chat_id, text):
        sent.append((token, chat_id, text))

    monkeypatch.setattr(ctl, "_telegram", _fake_telegram)
    monkeypatch.setattr(ctl, "_get_chart_engine", lambda: None)
    monkeypatch.setattr(ctl, "NUCLEAR_SUPERVISOR_ENABLED", False)
    monkeypatch.setattr(ctl, "CHECKPOINT_FILE", str(tmp_path / "checkpoint.json"))
    monkeypatch.setattr(ctl, "DD_HARD_STOP_PCT", 0.03)
    monkeypatch.setattr(ctl, "POLL_INTERVAL", 0)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tok")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "chat")
    monkeypatch.setenv("INITIAL_BALANCE", "100000")
    monkeypatch.setenv("TRADING_MODE", "paper")
    return sent


def _supervisor() -> ctl.LifeSupervisor:
    return ctl.LifeSupervisor()


class _Engine:
    def __init__(self, status: dict | None = None) -> None:
        self._status = status or {}
        self.stopped = False
        self.started = False

    def _get_status(self) -> dict:
        return dict(self._status)

    async def start(self) -> None:
        self.started = True
        await asyncio.Event().wait()  # runs until cancelled

    async def stop(self) -> None:
        self.stopped = True


class _Nuclear:
    def __init__(self, status: dict | None = None, result: dict | None = None) -> None:
        self._status = status or {"nuclear_level": 0, "trading_paused": False, "rl_agent_loaded": False}
        self._result = result if result is not None else {"action_taken": "none"}
        self.events: list[dict] = []

    def get_status(self) -> dict:
        return dict(self._status)

    async def on_new_event(self, event: dict) -> dict:
        self.events.append(event)
        return self._result


class _FrozenDatetime(datetime):
    frozen: datetime

    @classmethod
    def now(cls, tz=None):
        return cls.frozen


def _freeze(monkeypatch, hour: int, day: int = 27) -> None:
    _FrozenDatetime.frozen = datetime(2026, 10, day, hour, 30, tzinfo=ctl.UTC)
    monkeypatch.setattr(ctl, "datetime", _FrozenDatetime)


# ── drawdown monitor ──────────────────────────────────────────────────────────


def test_drawdown_is_zero_at_a_new_high_and_measured_from_the_peak():
    dm = ctl.DrawdownMonitor(100_000.0)
    assert dm.update(105_000.0) == 0.0  # new peak
    assert dm.update(99_750.0) == pytest.approx(0.05)  # 5% below the 105k peak


def test_drawdown_is_zero_when_the_peak_is_not_positive():
    dm = ctl.DrawdownMonitor(0.0)
    assert dm.update(0.0) == 0.0


def test_daily_drawdown_is_measured_from_the_initial_balance():
    dm = ctl.DrawdownMonitor(100_000.0)
    assert dm.daily_drawdown == 0.0  # nothing observed yet
    dm.update(97_000.0)
    assert dm.daily_drawdown == pytest.approx(0.03)


def test_daily_drawdown_is_zero_when_the_initial_balance_is_not_positive():
    dm = ctl.DrawdownMonitor(0.0)
    dm.update(-5.0)
    assert dm.daily_drawdown == 0.0


def test_daily_drawdown_never_goes_negative_on_a_gain():
    dm = ctl.DrawdownMonitor(100_000.0)
    dm.update(110_000.0)
    assert dm.daily_drawdown == 0.0


def test_reset_daily_moves_the_baseline_and_keeps_the_higher_peak():
    dm = ctl.DrawdownMonitor(100_000.0)
    dm.update(120_000.0)
    dm.reset_daily(110_000.0)
    assert dm._initial == 110_000.0
    assert dm._peak == 120_000.0  # never lowered
    dm.reset_daily(130_000.0)
    assert dm._peak == 130_000.0  # raised when the new balance is higher


# ── daily reporter ────────────────────────────────────────────────────────────


async def test_the_daily_report_is_sent_once_at_midnight_utc(monkeypatch, _isolated):
    reporter = ctl.DailyReporter("tok", "chat")
    _freeze(monkeypatch, hour=0)
    await reporter.maybe_send({"equity": 1234.5, "balance": 1000.0, "daily_pnl": 12.0, "fill_count": 3})
    await reporter.maybe_send({"equity": 1234.5})  # same day: no second report

    assert len(_isolated) == 1
    text = _isolated[0][2]
    assert "2026-10-27" in text
    assert "Fills today : 3" in text
    assert "Broker      : ?" in text


async def test_no_daily_report_outside_midnight_utc(monkeypatch, _isolated):
    reporter = ctl.DailyReporter("tok", "chat")
    _freeze(monkeypatch, hour=13)
    await reporter.maybe_send({"equity": 1.0})
    assert _isolated == []


async def test_a_new_day_gets_its_own_report(monkeypatch, _isolated):
    reporter = ctl.DailyReporter("tok", "chat")
    _freeze(monkeypatch, hour=0, day=27)
    await reporter.maybe_send({})
    _freeze(monkeypatch, hour=0, day=28)
    await reporter.maybe_send({})
    assert len(_isolated) == 2


# ── telegram helper ───────────────────────────────────────────────────────────


async def test_telegram_is_a_no_op_without_a_token_or_chat(monkeypatch):
    opened: list = []

    class _Session:
        def __init__(self, *a, **k):
            opened.append(1)

    fake = types.ModuleType("aiohttp")
    fake.ClientSession = _Session
    monkeypatch.setitem(sys.modules, "aiohttp", fake)
    await _TELEGRAM_ORIGINAL("", "chat", "hi")
    await _TELEGRAM_ORIGINAL("tok", "", "hi")
    assert opened == []


async def test_telegram_posts_the_message_and_swallows_failures(monkeypatch, caplog):
    posted: list[dict] = []

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

        async def post(self, url, json=None, timeout=None):
            posted.append({"url": url, "json": json})
            raise OSError("network down")

    fake = types.ModuleType("aiohttp")
    fake.ClientSession = _Session
    fake.ClientTimeout = lambda total: total
    monkeypatch.setitem(sys.modules, "aiohttp", fake)
    caplog.set_level("WARNING", logger=ctl.logger.name)

    await _TELEGRAM_ORIGINAL("tok", "chat", "hello")

    assert posted[0]["url"].endswith("/bottok/sendMessage")
    assert posted[0]["json"] == {"chat_id": "chat", "text": "hello"}
    assert any("Telegram send failed" in r.getMessage() for r in caplog.records)


# ── supervisor construction and nuclear wiring ───────────────────────────────


def test_the_supervisor_reads_its_environment(monkeypatch):
    monkeypatch.setenv("INITIAL_BALANCE", "5000")
    monkeypatch.setenv("TRADING_MODE", "live")
    sup = _supervisor()
    assert sup._initial_bal == 5000.0
    assert sup._trading_mode == "live"
    assert sup._nuclear_supervisor is None  # disabled by the fixture


def test_an_enabled_nuclear_supervisor_is_attached(monkeypatch):
    monkeypatch.setattr(ctl, "NUCLEAR_SUPERVISOR_ENABLED", True)
    brain = types.ModuleType("brain.nuclear_supervisor")
    brain.get_nuclear_supervisor = lambda: _Nuclear()
    monkeypatch.setitem(sys.modules, "brain.nuclear_supervisor", brain)
    assert _supervisor()._nuclear_supervisor is not None


def test_an_unavailable_nuclear_supervisor_degrades_to_none(monkeypatch):
    monkeypatch.setattr(ctl, "NUCLEAR_SUPERVISOR_ENABLED", True)
    broken = types.ModuleType("brain.nuclear_supervisor")

    def _boom():
        raise RuntimeError("model missing")

    broken.get_nuclear_supervisor = _boom
    monkeypatch.setitem(sys.modules, "brain.nuclear_supervisor", broken)
    assert _supervisor()._nuclear_supervisor is None


def test_the_news_callback_is_registered_when_the_engine_supports_it(monkeypatch):
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear()
    registered: list = []

    class _EngineWithHook:
        def register_news_callback(self, cb):
            registered.append(cb)

    sup._engine = _EngineWithHook()
    sup._wire_nuclear_supervisor()
    assert registered == [sup.on_news_event]


def test_a_failing_news_hook_falls_back_to_polling(monkeypatch, caplog):
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear()
    caplog.set_level("INFO", logger=ctl.logger.name)

    class _Broken:
        def register_news_callback(self, cb):
            raise RuntimeError("hook refused")

    sup._engine = _Broken()
    sup._wire_nuclear_supervisor()
    assert any("using poll mode" in r.getMessage() for r in caplog.records)


def test_wiring_does_nothing_without_an_engine_or_a_supervisor():
    sup = _supervisor()
    sup._wire_nuclear_supervisor()  # neither set: no error
    sup._nuclear_supervisor = _Nuclear()
    sup._wire_nuclear_supervisor()  # no engine: no error


def test_an_engine_without_the_hook_uses_poll_mode(caplog):
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear()
    sup._engine = object()
    caplog.set_level("INFO", logger=ctl.logger.name)
    sup._wire_nuclear_supervisor()
    assert any("poll mode (no register_news_callback" in r.getMessage() for r in caplog.records)


# ── news events ───────────────────────────────────────────────────────────────


async def test_a_news_event_is_enriched_with_live_exposure(monkeypatch):
    sup = _supervisor()
    nuclear = _Nuclear()
    sup._nuclear_supervisor = nuclear
    orchestrator = types.ModuleType("risk.orchestrator")

    class _Orch:
        async def get_current_exposure(self):
            return 0.42

    orchestrator.risk_orchestrator = _Orch()
    monkeypatch.setitem(sys.modules, "risk.orchestrator", orchestrator)

    event = {"text": "rate decision"}
    await sup.on_news_event(event)

    assert event["current_exposure"] == 0.42
    assert nuclear.events == [event]


async def test_a_news_event_without_exposure_data_uses_a_neutral_half(monkeypatch):
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear()
    broken = types.ModuleType("risk.orchestrator")

    class _Orch:
        async def get_current_exposure(self):
            raise RuntimeError("no orchestrator")

    broken.risk_orchestrator = _Orch()
    monkeypatch.setitem(sys.modules, "risk.orchestrator", broken)

    event = {"text": "x"}
    await sup.on_news_event(event)
    assert event["current_exposure"] == 0.5


async def test_a_nuclear_action_forces_an_emergency_shutdown_with_exit_code_one():
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear(result={"action_taken": "nuclear"})
    await sup.on_news_event({"text": "war", "current_exposure": 0.1})

    assert sup._exit_code == 1
    assert sup._shutdown_event.is_set()


async def test_an_ordinary_action_does_not_shut_down():
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear(result={"action_taken": "reduce"})
    await sup.on_news_event({"text": "cpi", "current_exposure": 0.1})

    assert sup._exit_code == 0
    assert not sup._shutdown_event.is_set()


async def test_no_news_is_processed_without_a_supervisor():
    sup = _supervisor()
    event = {"text": "ignored"}
    await sup.on_news_event(event)
    assert "current_exposure" not in event


async def test_a_chart_engine_failure_does_not_stop_news_processing(monkeypatch):
    sup = _supervisor()
    nuclear = _Nuclear(result={"action_taken": "reduce"})
    sup._nuclear_supervisor = nuclear

    class _Chart:
        def inject_news_event(self, **_kwargs):
            raise RuntimeError("chart down")

    sup._chart_engine = _Chart()
    await sup.on_news_event({"text": "x", "current_exposure": 0.1})
    assert len(nuclear.events) == 1


async def test_a_supervisor_failure_is_logged_not_raised(caplog):
    class _Failing(_Nuclear):
        async def on_new_event(self, event):
            raise RuntimeError("model error")

    sup = _supervisor()
    sup._nuclear_supervisor = _Failing()
    caplog.set_level("ERROR", logger=ctl.logger.name)
    await sup.on_news_event({"text": "x", "current_exposure": 0.1})
    assert any("processing error" in r.getMessage() for r in caplog.records)


async def test_the_poll_fallback_drains_the_queue_into_the_supervisor():
    sup = _supervisor()
    nuclear = _Nuclear(result={"action_taken": "none"})
    sup._nuclear_supervisor = nuclear
    queue: asyncio.Queue = asyncio.Queue()
    for text in ("a", "b"):
        queue.put_nowait({"text": text, "current_exposure": 0.1})
    sup._engine = types.SimpleNamespace(_news_queue=queue)

    await sup._poll_news_events()

    assert [e["text"] for e in nuclear.events] == ["a", "b"]
    assert queue.empty()


async def test_the_poll_fallback_stops_at_the_first_failing_event():
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear()
    queue: asyncio.Queue = asyncio.Queue()
    queue.put_nowait({"text": "a", "current_exposure": 0.1})
    sup._engine = types.SimpleNamespace(_news_queue=queue)

    async def _raise(_event):
        raise RuntimeError("bad event")

    sup.on_news_event = _raise  # type: ignore[method-assign]
    await sup._poll_news_events()  # swallowed; the loop breaks


async def test_the_poll_fallback_needs_an_engine_a_queue_and_a_supervisor():
    sup = _supervisor()
    await sup._poll_news_events()  # no engine
    sup._engine = types.SimpleNamespace()
    await sup._poll_news_events()  # no queue attribute
    sup._nuclear_supervisor = _Nuclear()
    sup._engine = types.SimpleNamespace(_news_queue=None)
    await sup._poll_news_events()  # queue is None


# ── status and annotations ────────────────────────────────────────────────────


def test_no_nuclear_annotation_without_a_supervisor():
    assert _supervisor()._nuclear_annotation() is None


def test_a_high_nuclear_level_is_annotated_with_its_number():
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear({"nuclear_level": 2, "trading_paused": True})
    assert sup._nuclear_annotation() == "NUC-L2"


def test_a_paused_trading_state_is_annotated_when_the_level_is_low():
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear({"nuclear_level": 1, "trading_paused": True})
    assert sup._nuclear_annotation() == "PAUSED"


def test_a_calm_state_has_no_annotation():
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear({"nuclear_level": 0, "trading_paused": False})
    assert sup._nuclear_annotation() is None


def test_chart_equity_is_recorded_with_the_annotation():
    sup = _supervisor()
    recorded: list = []

    class _Chart:
        def record_equity_point(self, equity, balance, annotation):
            recorded.append((equity, balance, annotation))

    sup._chart_engine = _Chart()
    sup._record_chart_equity({"equity": 99.0, "balance": 98.0})
    assert recorded == [(99.0, 98.0, None)]


def test_chart_equity_failures_are_swallowed():
    sup = _supervisor()

    class _Chart:
        def record_equity_point(self, *_a):
            raise RuntimeError("chart down")

    sup._chart_engine = _Chart()
    sup._record_chart_equity({"equity": 1.0})  # no error


def test_chart_equity_is_skipped_without_a_chart_engine():
    _supervisor()._record_chart_equity({"equity": 1.0})


def test_the_nuclear_info_string_is_empty_without_a_supervisor():
    assert _supervisor()._nuclear_info_str() == ""


def test_the_nuclear_info_string_reports_level_pause_and_rl_state():
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear({"nuclear_level": 1, "trading_paused": False, "rl_agent_loaded": True})
    assert sup._nuclear_info_str() == " nuclear_level=1 paused=False rl=on"


def test_a_heartbeat_is_logged_once_a_minute(monkeypatch, caplog):
    sup = _supervisor()
    caplog.set_level("INFO", logger=ctl.logger.name)
    recent = ctl.time.monotonic()
    assert sup._maybe_log_heartbeat({}, 0.0, recent) == recent  # too soon: no log

    stale = ctl.time.monotonic() - 120
    new_ts = sup._maybe_log_heartbeat({"equity": 1.0, "fill_count": 2}, 0.5, stale)
    assert new_ts > stale
    assert any(r.getMessage().startswith("HEARTBEAT") for r in caplog.records)


def test_status_is_read_from_the_engine_with_the_fill_count_merged():
    sup = _supervisor()
    engine = _Engine({"equity": 101.0})
    engine._trade_logger = types.SimpleNamespace(stats={"fill_count": 7})
    sup._engine = engine
    status = sup._read_status()
    assert status == {"equity": 101.0, "fill_count": 7}


def test_status_falls_back_to_the_starting_balance_without_an_engine():
    status = _supervisor()._read_status()
    assert status["equity"] == 100_000.0
    assert status["broker"] == "?"


def test_status_falls_back_when_the_engine_raises(caplog):
    sup = _supervisor()

    class _Bad:
        def _get_status(self):
            raise RuntimeError("status broken")

    sup._engine = _Bad()
    caplog.set_level("WARNING", logger=ctl.logger.name)
    assert sup._read_status()["equity"] == 100_000.0
    assert any("Status read error" in r.getMessage() for r in caplog.records)


# ── engine task callbacks ─────────────────────────────────────────────────────


async def test_a_finished_engine_with_an_error_ends_supervision_with_code_one():
    sup = _supervisor()

    async def _crash():
        raise RuntimeError("engine crashed")

    task = asyncio.create_task(_crash())
    await asyncio.sleep(0)
    with pytest.raises(RuntimeError):
        await task
    sup._on_engine_done(task)

    assert sup._exit_code == 1
    assert sup._shutdown_event.is_set()


async def test_a_cancelled_engine_is_logged_without_ending_the_run(caplog):
    sup = _supervisor()
    task = asyncio.create_task(asyncio.sleep(10))
    task.cancel()
    with contextlib_suppress():
        await task
    caplog.set_level("INFO", logger=ctl.logger.name)
    sup._on_engine_done(task)

    assert sup._exit_code == 0
    assert any("Engine task cancelled" in r.getMessage() for r in caplog.records)


async def test_a_normal_engine_finish_ends_supervision_cleanly():
    sup = _supervisor()
    task = asyncio.create_task(asyncio.sleep(0))
    await task
    sup._on_engine_done(task)
    assert sup._exit_code == 0
    assert sup._shutdown_event.is_set()


async def test_handle_engine_done_flags_an_engine_that_died_with_an_exception():
    sup = _supervisor()

    async def _crash():
        raise ValueError("boom")

    sup._engine_task = asyncio.create_task(_crash())
    with contextlib_suppress():
        await sup._engine_task
    sup._handle_engine_done()
    assert sup._exit_code == 1


async def test_handle_engine_done_ignores_a_cancelled_engine():
    sup = _supervisor()
    sup._engine_task = asyncio.create_task(asyncio.sleep(10))
    sup._engine_task.cancel()
    with contextlib_suppress():
        await sup._engine_task
    sup._handle_engine_done()
    assert sup._exit_code == 0


def contextlib_suppress():
    return contextlib.suppress(asyncio.CancelledError, Exception)


# ── shutdown ──────────────────────────────────────────────────────────────────


def test_a_signal_requests_a_clean_shutdown():
    sup = _supervisor()
    sup._request_shutdown()
    assert sup._shutdown_event.is_set()


async def test_a_breach_halts_trading_notifies_and_exits_with_code_one(_isolated):
    sup = _supervisor()
    await sup._breach_shutdown(0.04)

    assert sup._exit_code == 1
    assert sup._shutdown_event.is_set()
    assert "AUTO-STOP" in _isolated[-1][2]
    assert "4.00%" in _isolated[-1][2]


async def test_stopping_the_engine_stops_it_and_cancels_the_task(monkeypatch):
    sup = _supervisor()
    engine = _Engine()
    sup._engine = engine
    sup._engine_task = asyncio.create_task(engine.start())
    await asyncio.sleep(0)  # let start() run to its wait

    await sup._stop_engine()

    assert engine.stopped is True
    assert sup._engine_task.cancelled() or sup._engine_task.done()


async def test_stopping_the_engine_tolerates_a_stop_that_raises(caplog):
    sup = _supervisor()

    class _Stubborn(_Engine):
        async def stop(self):
            raise RuntimeError("stop refused")

    engine = _Stubborn()
    sup._engine = engine
    sup._engine_task = asyncio.create_task(engine.start())
    await asyncio.sleep(0)
    caplog.set_level("WARNING", logger=ctl.logger.name)

    await sup._stop_engine()

    assert any("Engine stop error" in r.getMessage() for r in caplog.records)
    assert sup._engine_task.done()


async def test_stopping_with_no_engine_still_stops_notifications_and_the_chart(monkeypatch):
    sup = _supervisor()
    stopped: list[str] = []

    class _Chart:
        async def stop(self):
            stopped.append("chart")

    notif = types.ModuleType("notifications")

    class _Notif:
        async def stop(self):
            stopped.append("notifications")

    notif.notifications = _Notif()
    monkeypatch.setitem(sys.modules, "notifications", notif)
    sup._chart_engine = _Chart()

    await sup._stop_engine()
    assert stopped == ["chart", "notifications"]


async def test_stopping_survives_a_chart_and_notifications_that_both_fail(monkeypatch):
    sup = _supervisor()

    class _Chart:
        async def stop(self):
            raise RuntimeError("chart stuck")

    notif = types.ModuleType("notifications")

    class _Notif:
        async def stop(self):
            raise RuntimeError("notifications stuck")

    notif.notifications = _Notif()
    monkeypatch.setitem(sys.modules, "notifications", notif)
    sup._chart_engine = _Chart()
    await sup._stop_engine()  # both failures are suppressed


# ── checkpoint ────────────────────────────────────────────────────────────────


async def test_the_checkpoint_records_status_and_drops_the_nuclear_last_event(tmp_path):
    sup = _supervisor()
    sup._engine = _Engine({"equity": 50.0, "balance": 49.0, "daily_pnl": -1.0, "drawdown_pct": 2.0})
    nuclear = _Nuclear({"nuclear_level": 0, "last_event": {"text": "big"}})
    sup._nuclear_supervisor = nuclear
    sup._exit_code = 1

    await sup._checkpoint()

    state = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
    assert state["equity"] == 50.0
    assert state["exit_code"] == 1
    assert state["trading_mode"] == "paper"
    assert "last_event" not in state["nuclear"]
    assert state["nuclear"]["nuclear_level"] == 0


async def test_the_checkpoint_writes_defaults_when_there_is_no_engine(tmp_path):
    sup = _supervisor()
    await sup._checkpoint()
    state = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
    assert state["equity"] == 100_000.0
    assert state["nuclear"] == {}


async def test_a_checkpoint_that_cannot_be_written_is_a_warning_not_an_error(tmp_path, monkeypatch, caplog):
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("file in the way", encoding="utf-8")
    monkeypatch.setattr(ctl, "CHECKPOINT_FILE", str(blocker / "checkpoint.json"))
    caplog.set_level("WARNING", logger=ctl.logger.name)

    await _supervisor()._checkpoint()
    assert any("Checkpoint write failed" in r.getMessage() for r in caplog.records)


async def test_a_nuclear_status_that_raises_is_left_out_of_the_checkpoint(tmp_path):
    sup = _supervisor()

    class _Broken(_Nuclear):
        def get_status(self):
            raise RuntimeError("status broken")

    sup._nuclear_supervisor = _Broken()
    await sup._checkpoint()
    state = json.loads((tmp_path / "checkpoint.json").read_text(encoding="utf-8"))
    assert state["nuclear"] == {}


# ── supervision loop ──────────────────────────────────────────────────────────


async def test_supervision_ends_when_the_engine_task_has_finished():
    sup = _supervisor()

    async def _done():
        return None

    sup._engine_task = asyncio.create_task(_done())
    await sup._engine_task
    await sup._supervise()  # returns without looping
    assert sup._shutdown_event.is_set() is False  # _handle_engine_done does not set it


async def test_supervision_stops_on_a_drawdown_breach(monkeypatch, _isolated):
    sup = _supervisor()
    sup._engine = _Engine({"drawdown_pct": 3.5})
    sup._engine_task = asyncio.create_task(sup._engine.start())
    await asyncio.sleep(0)

    await sup._supervise()

    assert sup._exit_code == 1
    assert sup._shutdown_event.is_set()
    assert any("AUTO-STOP" in text for _, _, text in _isolated)


async def test_supervision_runs_its_checks_until_shutdown(monkeypatch):
    sup = _supervisor()
    engine = _Engine({"drawdown_pct": 0.1, "equity": 100.0})
    sup._engine = engine
    sup._engine_task = asyncio.create_task(engine.start())
    await asyncio.sleep(0)
    recorded: list = []
    news: list = []

    async def _news():
        news.append(1)

    monkeypatch.setattr(sup, "_poll_news_events", _news)
    monkeypatch.setattr(sup, "_record_chart_equity", lambda status: recorded.append(status))

    async def _sleep_then_stop(_seconds):
        sup._shutdown_event.set()

    monkeypatch.setattr(ctl.asyncio, "sleep", _sleep_then_stop)
    await sup._supervise()

    assert recorded and recorded[0]["equity"] == 100.0
    assert news == [1]
    assert sup._exit_code == 0


# ── the run() entry point ─────────────────────────────────────────────────────


def _fake_security(monkeypatch, started: list[str], *, app_missing: bool = False):
    """Install fake security modules and an app module that records each start."""

    def _module(name: str, **attrs):
        mod = types.ModuleType(name)
        for key, value in attrs.items():
            setattr(mod, key, value)
        monkeypatch.setitem(sys.modules, name, mod)
        return mod

    async def _start_brain(app):
        started.append("brain")

    async def _start_av(app):
        started.append("antivirus")

    async def _start_healer(app):
        started.append("healer")

    _module("security.global_fortress", start_brain=_start_brain)
    _module("security.antivirus", start_av_scanner=_start_av)
    _module("security.self_healer", start_healer=_start_healer)

    class _Notif:
        async def stop(self):
            started.append("notifications-stop")

    _module("notifications", notifications=_Notif())
    if app_missing:
        monkeypatch.setitem(sys.modules, "app", None)  # import raises ImportError
    else:
        _module("app", app=object())


class _EngineFactory:
    instances: list = []

    def __new__(cls):
        inst = _Engine({"equity": 100_000.0, "drawdown_pct": 0.0})
        cls.instances.append(inst)
        return inst


@pytest.fixture
def _run_env(monkeypatch):
    _EngineFactory.instances = []
    hopefx = types.ModuleType("hopefx_engine")
    hopefx.HopeFXEngine = _EngineFactory
    monkeypatch.setitem(sys.modules, "hopefx_engine", hopefx)
    started: list[str] = []
    _fake_security(monkeypatch, started)
    return started


async def test_run_starts_the_engine_and_security_modules_then_exits_cleanly(_run_env, _isolated, tmp_path):
    sup = _supervisor()

    async def _stop_at_once(self):
        await asyncio.sleep(0)  # let the engine task begin its start()
        self._shutdown_event.set()

    sup._supervise = _stop_at_once.__get__(sup)  # type: ignore[method-assign]

    code = await sup.run()

    assert code == 0
    assert _EngineFactory.instances[0].started is True
    assert _EngineFactory.instances[0].stopped is True
    assert {"brain", "antivirus", "healer"} <= set(_run_env)
    assert any("HOPEFX started" in text for _, _, text in _isolated)
    assert (tmp_path / "checkpoint.json").exists()


async def test_run_falls_back_to_a_minimal_app_when_the_full_app_is_missing(_run_env, monkeypatch):
    _fake_security(monkeypatch, _run_env, app_missing=True)
    sup = _supervisor()

    async def _stop_at_once(self):
        self._shutdown_event.set()

    sup._supervise = _stop_at_once.__get__(sup)  # type: ignore[method-assign]
    assert await sup.run() == 0
    assert {"brain", "antivirus", "healer"} <= set(_run_env)


async def test_run_holds_the_chart_engine_task_while_it_runs(monkeypatch, _run_env):
    chart_started = asyncio.Event()
    release = asyncio.Event()

    class _Chart:
        async def start(self):
            chart_started.set()
            await release.wait()

        async def stop(self):
            release.set()

    monkeypatch.setattr(ctl, "_get_chart_engine", lambda: _Chart())
    sup = _supervisor()
    held_during_run: list[bool] = []

    async def _supervise_then_check(self):
        await chart_started.wait()
        held_during_run.append(any(t.get_name() == "nuclear-chart-engine" for t in ctl._HELD_TASKS))
        self._shutdown_event.set()

    sup._supervise = _supervise_then_check.__get__(sup)  # type: ignore[method-assign]
    await sup.run()
    for _ in range(5):  # the released task finishes, then its done-callback discards it
        await asyncio.sleep(0)

    assert held_during_run == [True]
    assert not any(t.get_name() == "nuclear-chart-engine" for t in ctl._HELD_TASKS)


async def test_run_marks_the_nuclear_wiring_when_a_supervisor_is_present(monkeypatch, _run_env):
    sup = _supervisor()
    sup._nuclear_supervisor = _Nuclear()
    wired: list[bool] = []
    monkeypatch.setattr(sup, "_wire_nuclear_supervisor", lambda: wired.append(True))

    async def _stop_at_once(self):
        self._shutdown_event.set()

    sup._supervise = _stop_at_once.__get__(sup)  # type: ignore[method-assign]
    await sup.run()
    assert wired == [True]


# ── entry point ───────────────────────────────────────────────────────────────


async def test_main_refuses_to_start_without_its_credentials(monkeypatch):
    monkeypatch.setattr(ctl, "load_dotenv", lambda **_k: None)
    monkeypatch.delenv("OANDA_API_KEY", raising=False)
    monkeypatch.delenv("OANDA_ACCOUNT_ID", raising=False)
    with pytest.raises(SystemExit) as exc:
        await ctl._main()
    assert exc.value.code == 1


async def test_main_runs_the_supervisor_and_exits_with_its_code(monkeypatch):
    monkeypatch.setattr(ctl, "load_dotenv", lambda **_k: None)
    monkeypatch.setenv("OANDA_API_KEY", "k")
    monkeypatch.setenv("OANDA_ACCOUNT_ID", "a")
    monkeypatch.setenv("TRADING_MODE", "live")

    async def _run(self):
        return 3

    monkeypatch.setattr(ctl.LifeSupervisor, "run", _run)
    with pytest.raises(SystemExit) as exc:
        await ctl._main()
    assert exc.value.code == 3
