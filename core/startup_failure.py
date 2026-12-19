# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Report a fatal background-startup failure before forcing process exit."""

import contextlib
import logging
import os
import threading
import time
from collections.abc import Callable, Iterable
from typing import Any


def _stderr(message: str) -> None:
    # Independent of the async logging queue; never include exception contents.
    with contextlib.suppress(OSError):
        os.write(2, message.encode("ascii"))


def on_startup_task_done(
    task: Any,
    *,
    logger: logging.Logger,
    handlers: Iterable[logging.Handler],
    exit_process: Callable[[int], Any],
    flush_timeout: float = 0.5,
) -> None:
    """Best-effort fatal logging with a shared wait budget before forced exit.

    Emitting, flushing and even stderr writes can block. These run in daemon
    threads so a blocked handler cannot prevent the terminal exit. A timeout
    can lose records, and target handlers may swallow their own I/O errors.
    This is intended only for a process that is about to terminate.
    """
    if task.cancelled():
        return
    exc = task.exception()
    if exc is None:
        return
    if isinstance(exc, Exception):
        logger.error("startup_event failed: %s", exc)
        return

    code = exc.code if isinstance(exc, SystemExit) and isinstance(exc.code, int) else 1
    code = code or 1
    deadline = time.monotonic() + max(0.0, flush_timeout)
    results: list[bool] = []

    def report_and_flush() -> None:
        incomplete = False
        try:
            _stderr("HOPEFX: fatal startup gate failure; forcing nonzero exit. Check startup logs.\n")
            try:
                logger.error("startup_event failed: %s", exc)
                logger.critical(
                    "STARTUP GATE DEMANDED EXIT (%r) — terminating the process. Without this the "
                    "container would stay 'running' with no listening socket. Fix the reported "
                    "configuration errors above and restart.",
                    exc,
                )
            except Exception:
                incomplete = True

            try:
                from infrastructure.logging import AsyncLogHandler

                async_handler_type = (AsyncLogHandler,)
            except Exception:
                # Logging setup is optional; forced exit must still be possible.
                async_handler_type = ()
                incomplete = True
            for handler in handlers:
                if isinstance(handler, async_handler_type):
                    try:
                        if not handler.stop(timeout=max(0.0, deadline - time.monotonic())):
                            incomplete = True
                    except Exception:
                        incomplete = True
                else:
                    try:
                        handler.flush()
                    except Exception:
                        incomplete = True
        except BaseException:  # noqa: B036 - the fatal-exit worker must never stop the enclosing forced exit
            # Even an unexpected failure must not prevent the terminal exit.
            incomplete = True
        finally:
            results.append(not incomplete)

    try:
        worker = threading.Thread(target=report_and_flush, name="fatal-startup-log", daemon=True)
        try:
            worker.start()
            worker.join(max(0.0, deadline - time.monotonic()))
            incomplete = worker.is_alive() or not results or not results[0]
        except Exception:
            incomplete = True
        if incomplete:
            # stderr itself may be a full pipe. Do not let the warning undo the
            # bounded wait; it may be lost when the process exits.
            try:
                warning = threading.Thread(
                    target=_stderr,
                    args=("HOPEFX: fatal startup log flush incomplete; records may be lost.\n",),
                    name="fatal-startup-warning",
                    daemon=True,
                )
                warning.start()
                warning.join(0.05)
            except Exception:  # noqa: S110  # nosec B110 — exit cannot depend on a warning thread
                pass
    finally:
        # sys.exit in an asyncio callback only raises there and can leave the
        # process alive with non-daemon threads and no listening socket.
        exit_process(code)
