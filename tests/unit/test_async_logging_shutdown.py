"""Async logs must not disappear silently at shutdown or bypass target levels."""

import logging
import threading
from types import SimpleNamespace

import pytest

from infrastructure.logging import AsyncLogHandler, HOPEFXLogger


def _record(message, level=logging.INFO):
    return logging.LogRecord("test", level, __file__, 1, message, (), None)


class Collect(logging.Handler):
    def __init__(self, level=logging.NOTSET):
        super().__init__(level)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def test_stop_drains_records_queued_before_start_and_does_not_restart():
    target = Collect()
    handler = AsyncLogHandler(target)
    for i in range(20):
        handler.emit(_record(str(i)))
    assert handler.stop(timeout=2) is True
    assert target.messages == [str(i) for i in range(20)]
    assert handler.get_stats()["unfinished"] == 0
    handler.emit(_record("after stop"))
    assert handler.get_stats()["dropped_count"] == 1
    with pytest.raises(RuntimeError, match="cannot restart"):
        handler.start()


def test_blocked_target_reports_timeout_and_later_drains():
    entered, release = threading.Event(), threading.Event()

    class Blocked(Collect):
        def emit(self, record):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test did not release target")
            super().emit(record)

    target = Blocked()
    handler = AsyncLogHandler(target)
    handler.start()
    handler.start()  # must not start a second worker
    worker = handler._worker_thread
    handler.emit(_record("first"))
    try:
        assert entered.wait(5)
        handler.emit(_record("second"))
        assert handler.stop(timeout=0.01) is False
        assert handler.get_stats()["unfinished"] == 2
        handler.emit(_record("rejected"))
        assert handler.get_stats()["dropped_count"] == 1
    finally:
        release.set()
    assert handler.stop(timeout=2) is True
    assert handler._worker_thread is worker
    assert target.messages == ["first", "second"]
    assert handler.get_stats()["unfinished"] == 0


def test_queue_full_is_counted():
    handler = AsyncLogHandler(Collect(), max_queue_size=1)
    handler.emit(_record("accepted"))
    handler.emit(_record("full"))
    assert handler.get_stats()["dropped_count"] == 1
    assert handler.stop(timeout=2)
    assert handler.target_handler.messages == ["accepted"]


def test_target_exception_is_counted_and_does_not_strand_queue(capsys):
    class SometimesFail(Collect):
        def emit(self, record):
            if record.msg == "bad":
                raise ValueError("secret detail must not be printed")
            super().emit(record)

    target = SometimesFail()
    handler = AsyncLogHandler(target)
    handler.emit(_record("bad"))
    handler.emit(_record("good"))
    assert handler.stop(timeout=2)
    assert target.messages == ["good"]
    assert handler.get_stats()["failed_count"] == 1
    assert handler.get_stats()["unfinished"] == 0
    err = capsys.readouterr().err
    assert "ValueError" in err
    assert "secret detail" not in err


def test_target_level_and_filter_are_honored():
    target = Collect(level=logging.ERROR)
    target.addFilter(lambda record: record.msg != "filtered")
    handler = AsyncLogHandler(target)
    handler.emit(_record("info", logging.INFO))
    handler.emit(_record("filtered", logging.ERROR))
    handler.emit(_record("error", logging.ERROR))
    assert handler.stop(timeout=2)
    assert target.messages == ["error"]


def test_manager_does_not_close_targets_after_incomplete_stop(monkeypatch, capsys):
    manager = object.__new__(HOPEFXLogger)
    outcomes = [False, True]
    stopped = []
    manager._async_handlers = [SimpleNamespace(stop=lambda: stopped.append(outcomes.pop(0)) or stopped[-1])]
    closed = []
    monkeypatch.setattr(logging, "shutdown", lambda: closed.append(True))
    assert manager.shutdown() is False
    assert closed == []
    assert "shutdown incomplete" in capsys.readouterr().err
    assert manager.shutdown() is True
    assert closed == [True]
