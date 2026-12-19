"""A fatal startup must not rely on no-op async flush before os._exit."""

import asyncio
import functools
import logging
import os
import subprocess
import sys
import textwrap
from types import SimpleNamespace

from core.startup_failure import on_startup_task_done
from infrastructure.logging import AsyncLogHandler


def _task(exception=None, cancelled=False):
    return SimpleNamespace(cancelled=lambda: cancelled, exception=lambda: exception)


def test_completed_cancelled_and_nonfatal_tasks_do_not_exit(caplog):
    exits = []
    logger = logging.getLogger("startup.nonfatal.test")
    on_startup_task_done(_task(cancelled=True), logger=logger, handlers=[], exit_process=exits.append)
    on_startup_task_done(_task(), logger=logger, handlers=[], exit_process=exits.append)
    with caplog.at_level(logging.ERROR, logger=logger.name):
        on_startup_task_done(_task(ValueError("not fatal")), logger=logger, handlers=[], exit_process=exits.append)
    assert not exits
    assert "not fatal" in caplog.text


def test_real_asyncio_done_callback_uses_fatal_path(tmp_path):
    async def run():
        target = logging.FileHandler(tmp_path / "callback.log")
        handler = AsyncLogHandler(target)
        logger = logging.getLogger("startup.callback.test")
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.INFO)
        exits = []
        task = asyncio.get_running_loop().create_future()
        task.add_done_callback(
            functools.partial(on_startup_task_done, logger=logger, handlers=[handler], exit_process=exits.append)
        )
        task.set_exception(SystemExit(9))
        await asyncio.sleep(0)
        assert exits == [9]
        assert "STARTUP GATE DEMANDED EXIT" in (tmp_path / "callback.log").read_text()
        logger.removeHandler(handler)
        target.close()

    asyncio.run(run())


def _run(script, tmp_path):
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(script), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=10,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
        check=False,
    )


def test_fatal_path_drains_async_file_before_real_forced_exit(tmp_path):
    result = _run(
        """
        import logging, os, pathlib, sys
        from types import SimpleNamespace
        from infrastructure.logging import AsyncLogHandler
        from core.startup_failure import on_startup_task_done

        target = logging.FileHandler(pathlib.Path(sys.argv[1]) / 'fatal.log')
        handler = AsyncLogHandler(target)
        # Queue before start makes the old no-op flush failure deterministic.
        logger = logging.getLogger('fatal.test')
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.INFO)
        logger.info('prior startup record')
        task = SimpleNamespace(cancelled=lambda: False, exception=lambda: SystemExit(7))
        on_startup_task_done(task, logger=logger, handlers=[handler], exit_process=os._exit)
        raise AssertionError('os._exit should not return')
        """,
        tmp_path,
    )
    assert result.returncode == 7
    log = (tmp_path / "fatal.log").read_text()
    assert "prior startup record" in log
    assert "STARTUP GATE DEMANDED EXIT" in log
    assert "fatal startup gate failure" in result.stderr
    assert "flush incomplete" not in result.stderr


def test_fatal_blocked_async_target_reports_loss_before_forced_exit(tmp_path):
    result = _run(
        """
        import logging, os, threading
        from types import SimpleNamespace
        from infrastructure.logging import AsyncLogHandler
        from core.startup_failure import on_startup_task_done

        entered = threading.Event()
        class Blocked(logging.Handler):
            def emit(self, record):
                entered.set()
                threading.Event().wait(5)
        handler = AsyncLogHandler(Blocked())
        handler.start()
        logger = logging.getLogger('fatal.blocked')
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.INFO)
        logger.info('blocked')
        assert entered.wait(2)
        task = SimpleNamespace(cancelled=lambda: False, exception=lambda: SystemExit(0))
        on_startup_task_done(task, logger=logger, handlers=[handler], exit_process=os._exit, flush_timeout=.02)
        """,
        tmp_path,
    )
    assert result.returncode == 1  # a zero SystemExit must not mask fatal startup
    assert "fatal startup gate failure" in result.stderr
    assert "flush incomplete" in result.stderr


def test_sync_flush_failure_cannot_mask_exit(capfd):
    class Broken(logging.Handler):
        def flush(self):
            raise OSError("secret")

    broken = Broken()
    exits = []
    on_startup_task_done(
        _task(KeyboardInterrupt()),
        logger=logging.getLogger("fatal.flush.test"),
        handlers=[broken],
        exit_process=exits.append,
    )
    assert exits == [1]
    err = capfd.readouterr().err
    assert "flush incomplete" in err
    assert "secret" not in err
    # Avoid logging.shutdown invoking this deliberately broken test handler.
    broken.flush = lambda: None


def test_blocked_synchronous_emit_cannot_hold_fatal_exit(tmp_path):
    result = _run(
        """
        import logging, os, pathlib, sys, threading
        from types import SimpleNamespace
        from core.startup_failure import on_startup_task_done
        path = pathlib.Path(sys.argv[1]) / 'emit-entered'
        class Blocked(logging.Handler):
            def emit(self, record):
                path.write_text('entered')
                threading.Event().wait(30)
        handler = Blocked()
        logger = logging.getLogger('fatal.sync.emit')
        logger.handlers = [handler]
        logger.propagate = False
        task = SimpleNamespace(cancelled=lambda: False, exception=lambda: SystemExit(12))
        on_startup_task_done(task, logger=logger, handlers=[handler], exit_process=os._exit, flush_timeout=.3)
        """,
        tmp_path,
    )
    assert (tmp_path / "emit-entered").read_text() == "entered"
    assert result.returncode == 12
    assert "flush incomplete" in result.stderr


def test_blocked_synchronous_flush_cannot_hold_fatal_exit(tmp_path):
    result = _run(
        """
        import logging, os, pathlib, sys, threading
        from types import SimpleNamespace
        from core.startup_failure import on_startup_task_done
        path = pathlib.Path(sys.argv[1]) / 'flush-entered'
        class Blocked(logging.Handler):
            def flush(self):
                path.write_text('entered')
                threading.Event().wait(30)
        logger = logging.getLogger('fatal.sync.flush')
        logger.handlers = [logging.NullHandler()]
        logger.propagate = False
        task = SimpleNamespace(cancelled=lambda: False, exception=lambda: SystemExit(13))
        on_startup_task_done(task, logger=logger, handlers=[Blocked()], exit_process=os._exit, flush_timeout=.3)
        """,
        tmp_path,
    )
    assert (tmp_path / "flush-entered").read_text() == "entered"
    assert result.returncode == 13
    assert "flush incomplete" in result.stderr


def test_full_stderr_pipe_cannot_hold_fatal_exit(tmp_path):
    import pytest

    if os.name != "posix":
        pytest.skip("requires POSIX pipe and nonblocking file descriptor semantics")
    read_fd, write_fd = os.pipe()
    script = textwrap.dedent(
        """
        import logging, os
        from types import SimpleNamespace
        from core.startup_failure import on_startup_task_done
        os.set_blocking(2, False)
        while True:
            try:
                os.write(2, b'x' * 4096)
            except BlockingIOError:
                break
        os.set_blocking(2, True)
        task = SimpleNamespace(cancelled=lambda: False, exception=lambda: SystemExit(14))
        on_startup_task_done(task, logger=logging.getLogger('blocked.stderr'), handlers=[],
                             exit_process=os._exit, flush_timeout=.1)
        """
    )
    try:
        child = subprocess.Popen([sys.executable, "-c", script], stderr=write_fd, stdout=subprocess.DEVNULL)
        os.close(write_fd)
        write_fd = -1
        try:
            assert child.wait(timeout=4) == 14
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=4)
    finally:
        os.close(read_fd)
        if write_fd != -1:
            os.close(write_fd)


def test_base_exception_in_flush_worker_cannot_mask_fatal_exit(capfd):
    class FatalFlush(logging.Handler):
        def flush(self):
            raise KeyboardInterrupt()

    handler = FatalFlush()
    exits = []
    on_startup_task_done(
        _task(SystemExit(9)),
        logger=logging.getLogger("fatal.baseexception.test"),
        handlers=[handler],
        exit_process=exits.append,
    )
    assert exits == [9]
    assert "flush incomplete" in capfd.readouterr().err
    handler.flush = lambda: None
