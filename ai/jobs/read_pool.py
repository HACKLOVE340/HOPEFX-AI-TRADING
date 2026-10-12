# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Process-local read workers with separately bounded waiting admission."""
from __future__ import annotations

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from threading import RLock
from typing import Any, Callable


class ReadCapacityFull(RuntimeError):
    """Both the worker reservations and waiting queue are full."""


class ReadPool:
    """Reserve workers before accepting waiting work; cancellation frees only waiters.

    A running Future retains its reservation until the callable physically exits.
    Worker reservations include dispatch time, rather than claiming CPU activity.
    """

    def __init__(self, workers: int = 24, queued: int = 16) -> None:
        if type(workers) is not int or workers < 1 or type(queued) is not int or queued < 0:
            raise ValueError("workers must be positive and queued nonnegative integers")
        self._workers = workers
        self._queued = queued
        self._active = 0
        self._waiting: deque[tuple[Future[Any], Callable[[], Any]]] = deque()
        self._lock = RLock()
        self._executor = ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="hopefx-ai-read"
        )
        self._closed = False

    def submit(self, fn: Callable[[], Any]) -> Future[Any]:
        with self._lock:
            if self._closed:
                raise RuntimeError("read pool is closed")
            future: Future[Any] = Future()
            if self._active < self._workers:
                self._start(future, fn)
            elif len(self._waiting) < self._queued:
                self._waiting.append((future, fn))
                future.add_done_callback(self._remove_cancelled)
            else:
                raise ReadCapacityFull("agent_capacity_full")
            return future

    def _remove_cancelled(self, future: Future[Any]) -> None:
        if future.cancelled():
            with self._lock:
                self._waiting = deque(item for item in self._waiting if item[0] is not future)

    def _start(self, future: Future[Any], fn: Callable[[], Any]) -> None:
        if not future.set_running_or_notify_cancel():
            return
        self._active += 1

        def invoke() -> None:
            try:
                value = fn()
            except BaseException as exc:
                future.set_exception(exc)
            else:
                future.set_result(value)
            finally:
                with self._lock:
                    self._active -= 1
                    while self._waiting and self._active < self._workers:
                        waiting, work = self._waiting.popleft()
                        self._start(waiting, work)

        try:
            self._executor.submit(invoke)
        except BaseException as exc:
            self._active -= 1
            future.set_exception(exc)

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {
                "reserved": self._active,
                "queued": len(self._waiting),
                "max_parallel": self._workers,
                "max_queued": self._queued,
            }

    def shutdown(self) -> None:
        with self._lock:
            self._closed = True
            waiting = list(self._waiting)
            self._waiting.clear()
            for future, _ in waiting:
                future.cancel()
        self._executor.shutdown(wait=True)
