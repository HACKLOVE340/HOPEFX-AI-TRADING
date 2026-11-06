# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Deterministic physical-worker and waiting-admission injection tests.

Run without provider credentials: python -m unittest discover -s tests/unit -p test_read_pool.py -v
"""

from __future__ import annotations

import contextvars
import threading
import unittest

from ai.jobs.read_pool import ReadCapacityFull, ReadPool


class ReadPoolTests(unittest.TestCase):
    def test_saturation_refuses_the_41st_and_peak_is_24(self):
        pool = ReadPool()
        release = threading.Event()
        all_started = threading.Event()
        lock = threading.Lock()
        active = 0
        peak = 0

        def work():
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
                if active == 24:
                    all_started.set()
            try:
                if not release.wait(5):
                    raise TimeoutError("test release was not signalled")
                return "evidence"
            finally:
                with lock:
                    active -= 1

        try:
            futures = [pool.submit(work) for _ in range(24)]
            self.assertTrue(all_started.wait(3), "24 physical workers must start")
            futures += [pool.submit(work) for _ in range(16)]
            self.assertEqual(pool.snapshot()["queued"], 16)
            with self.assertRaises(ReadCapacityFull):
                pool.submit(work)
            release.set()
            self.assertEqual([future.result(3) for future in futures], ["evidence"] * 40)
            self.assertEqual(peak, 24)
        finally:
            release.set()
            pool.shutdown()
        self.assertEqual(pool.snapshot()["reserved"], 0)

    def test_cancellation_reclaims_waiter_but_not_running_worker(self):
        pool = ReadPool(1, 1)
        release = threading.Event()
        called = threading.Event()
        try:
            running = pool.submit(lambda: release.wait(5))
            waiting = pool.submit(lambda: called.set())
            self.assertFalse(running.cancel())
            self.assertTrue(waiting.cancel())
            self.assertEqual(pool.snapshot()["queued"], 0)
            replacement = pool.submit(lambda: "replacement")
            with self.assertRaises(ReadCapacityFull):
                pool.submit(lambda: None)
            release.set()
            running.result(3)
            self.assertEqual(replacement.result(3), "replacement")
            self.assertFalse(called.is_set())
        finally:
            release.set()
            pool.shutdown()

    def test_exception_does_not_leak_capacity_and_context_is_explicit(self):
        pool = ReadPool(1, 1)
        operator = contextvars.ContextVar("test_operator")
        operator.set("alice")
        context = contextvars.copy_context()

        def fail():
            raise ValueError("injected tool failure")

        try:
            with self.assertRaises(ValueError):
                pool.submit(fail).result(3)
            self.assertEqual(pool.submit(lambda: context.run(operator.get)).result(3), "alice")
        finally:
            pool.shutdown()

    def test_shutdown_refuses_new_work(self):
        pool = ReadPool(1, 0)
        pool.shutdown()
        with self.assertRaises(RuntimeError):
            pool.submit(lambda: None)
