"""The price engine must never serve model-generated prices by default.

Owner decision D1 (2026-10-09, docs/audit/MERGE_AND_FIX_PLAN_2026-10-09.md):
the simulated price feed is dev/test-only. Production code must not import
it, the default ``PRICE_FEED_MODE`` must be ``off``, and a simulated feed only
runs when a dev or test harness injects one explicitly.

Each test here fails on the tree where the simulated feed was imported and
started by default (``PRICE_FEED_MODE=auto``, grace period of 20 s).
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

from data.real_time_price_engine import RealTimePriceEngine

REPO_ROOT = Path(__file__).resolve().parents[2]
SYMS = ["XAUUSD", "EURUSD"]


def _config() -> dict:
    return {"symbols": SYMS, "websocket_url": "", "rest_url": ""}


def test_constructing_the_engine_does_not_import_the_simulated_feed() -> None:
    """Run in a fresh interpreter so other tests cannot pre-load the module."""
    code = (
        "import sys\n"
        "from data.real_time_price_engine import RealTimePriceEngine\n"
        "RealTimePriceEngine({'symbols': ['XAUUSD'], 'websocket_url': '', 'rest_url': ''})\n"
        "loaded = [m for m in sys.modules if m.startswith(('data_feed.simulated_feed', 'tests.support.simulated_feed'))]\n"
        "assert not loaded, loaded\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "PRICE_FEED_MODE"}
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_default_feed_mode_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PRICE_FEED_MODE", raising=False)
    eng = RealTimePriceEngine(_config())
    assert eng.get_status()["feed_mode"] == "off"


def test_default_engine_never_serves_simulated_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PRICE_FEED_MODE", raising=False)
    monkeypatch.setenv("SIMULATED_START_AFTER_S", "0")
    monkeypatch.setenv("SIMULATED_TICK_INTERVAL_S", "0.1")
    eng = RealTimePriceEngine(_config())

    async def go() -> None:
        await eng.start()
        try:
            await asyncio.sleep(0.5)
            status = eng.get_status()
            assert status["simulated_active"] is False
            assert eng.get_last_price("XAUUSD") is None
        finally:
            await eng.stop()

    asyncio.run(go())


def test_forced_simulated_mode_without_an_injected_feed_stays_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """Setting PRICE_FEED_MODE=simulated in production must not fabricate prices."""
    monkeypatch.setenv("PRICE_FEED_MODE", "simulated")
    monkeypatch.setenv("SIMULATED_TICK_INTERVAL_S", "0.1")
    eng = RealTimePriceEngine(_config())

    async def go() -> None:
        await eng.start()
        try:
            await asyncio.sleep(0.5)
            assert eng.get_status()["simulated_active"] is False
            assert eng.get_last_price("XAUUSD") is None
        finally:
            await eng.stop()

    asyncio.run(go())


def test_auto_mode_without_an_injected_feed_never_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_FEED_MODE", "auto")
    monkeypatch.setenv("SIMULATED_START_AFTER_S", "0")
    eng = RealTimePriceEngine(_config())

    async def go() -> None:
        await eng.start()
        try:
            await asyncio.sleep(0.5)
            assert eng.get_status()["simulated_active"] is False
            assert eng.get_last_price("XAUUSD") is None
        finally:
            await eng.stop()

    asyncio.run(go())
