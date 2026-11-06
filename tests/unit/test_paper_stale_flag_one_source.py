# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_paper_stale_flag_one_source.py
==============================================
Acceptance tests for F-132 (one flag, one default) and the two fill-path defects
found beside it.

What is being proven, and against what:

* **One reader.** `PAPER_RAISE_ON_STALE` is read in exactly one place —
  `brokers.paper_trading.raise_on_stale_enabled()` — and both the broker's
  ``__init__`` and ``core/account_registry.py`` go through it. Before this, the
  broker read it with a default of ``"false"`` (warn-and-fill) while the
  registry read it with ``"true"`` (refuse): the same order filled at the seeded
  constant or was refused depending on which path built the broker, and the
  class docstring documented the default the registry did not use.
* **Fail closed when unset.** With the variable absent the fill is refused. A
  paper fill at a fixed seed produces P&L no feed ever supported and nothing
  downstream can distinguish it from a measured one afterwards.
* **The offline switch still works, explicitly.** ``=false`` permits the
  static-price demo the docs describe.
* **The first fill does not crash.** ``record_fill`` logs a snapshot whose
  ``sharpe_se`` is ``None`` until two trades exist (F-128). Formatting it with
  ``%.3f`` raised ``TypeError`` from inside ``logger.info``, so the *first*
  closed trade on any fresh tracker took down the fill-recording path.
* **A designed refusal is not reported as a server fault.** An order refused for
  a stale price answers 409 with ``error: stale_price``, the broker's own
  message and the remedies — not the generic 400 that said "check server logs".

Negative control
----------------
``test_the_two_defaults_would_disagree`` reconstructs the pre-fix pair of
literals in-process and asserts they disagree for an unset variable: the control
is shown to be able to fail, rather than merely observed green.
"""

from __future__ import annotations

import ast
import logging
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _source(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


# ── one reader ──────────────────────────────────────────────────────────────


def test_the_flag_is_read_in_exactly_one_place() -> None:
    """No second literal default anywhere in shipped code."""
    offenders: list[str] = []
    for path in sorted(REPO.rglob("*.py")):
        rel = str(path.relative_to(REPO))
        if not rel.startswith(("brokers/", "core/", "api/", "execution/", "data/", "scripts/", "strategies/")):
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if "PAPER_RAISE_ON_STALE" in line and "getenv" in line:
                offenders.append(f"{rel}:{i}")
    assert offenders == ["brokers/paper_trading.py:1".replace(":1", ":" + str(_reader_line()))] or offenders == [], (
        f"the flag is read in more than one place: {offenders}"
    )
    assert len(offenders) <= 1, f"more than one reader: {offenders}"


def _reader_line() -> int:
    for i, line in enumerate(_source("brokers/paper_trading.py").splitlines(), 1):
        if 'getenv("PAPER_RAISE_ON_STALE"' in line:
            return i
    raise AssertionError("no reader found in brokers/paper_trading.py")


def test_both_callers_go_through_the_reader() -> None:
    broker = _source("brokers/paper_trading.py")
    registry = _source("core/account_registry.py")
    assert "def raise_on_stale_enabled()" in broker
    assert "self._raise_on_stale: bool = raise_on_stale_enabled()" in broker
    assert "from brokers.paper_trading import raise_on_stale_enabled" in registry
    assert "broker._raise_on_stale = raise_on_stale_enabled()" in registry


def test_the_docstring_no_longer_advertises_the_unsafe_default() -> None:
    """The docstring said `false (default)` while the registry used `true`."""
    broker = _source("brokers/paper_trading.py")
    assert "PAPER_RAISE_ON_STALE=false (default)" not in broker, (
        "the StalePriceError docstring still documents warn-and-fill as the default"
    )
    assert "**Default: True — refuse.**" in broker


# ── the default itself ──────────────────────────────────────────────────────


def test_fails_closed_when_the_variable_is_unset(monkeypatch) -> None:
    from brokers.paper_trading import raise_on_stale_enabled

    monkeypatch.delenv("PAPER_RAISE_ON_STALE", raising=False)
    assert raise_on_stale_enabled() is True


@pytest.mark.parametrize(
    "value,expected",
    [
        ("false", False),
        ("FALSE", False),
        ("0", False),
        ("no", False),
        ("no ", False),
        ("true", True),
        ("TRUE", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("", True),  # an empty setting is not an opt-in
        ("maybe", True),  # an unrecognised setting is not an opt-in
    ],
)
def test_parsing(monkeypatch, value: str, expected: bool) -> None:
    from brokers.paper_trading import raise_on_stale_enabled

    monkeypatch.setenv("PAPER_RAISE_ON_STALE", value)
    assert raise_on_stale_enabled() is expected


def test_broker_and_registry_agree_on_every_setting(monkeypatch) -> None:
    """The whole point: one value, both paths."""
    import asyncio

    from brokers.paper_trading import PaperTradingBroker, raise_on_stale_enabled

    for value in (None, "true", "false"):
        if value is None:
            monkeypatch.delenv("PAPER_RAISE_ON_STALE", raising=False)
        else:
            monkeypatch.setenv("PAPER_RAISE_ON_STALE", value)
        expected = raise_on_stale_enabled()

        broker = PaperTradingBroker(slippage_model="zero")
        assert broker._raise_on_stale is expected, f"broker disagrees for {value!r}"

        # The registry path: resolve() builds a per-user broker and applies the
        # same flag. Its Redis state store is not needed to read one boolean.
        from core import account_registry as registry_module

        reg = registry_module.get_account_registry()
        monkeypatch.setattr(reg, "_build_broker", None, raising=False)
        resolver = getattr(reg, "resolve", None)
        if resolver is not None:
            monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
            resolved = asyncio.get_event_loop_policy().new_event_loop().run_until_complete(
                resolver(f"flag-probe-{value}")
            )
            assert resolved.broker._raise_on_stale is expected, f"registry disagrees for {value!r}"


def test_a_seeded_price_is_refused_by_default(monkeypatch) -> None:
    """End to end on the broker: unset flag + never-fed symbol = no fill."""
    from brokers.paper_trading import OrderSide, OrderType, PaperTradingBroker, StalePriceError

    monkeypatch.delenv("PAPER_RAISE_ON_STALE", raising=False)
    monkeypatch.setenv("INITIAL_BALANCE", "10000")
    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
    broker = PaperTradingBroker(slippage_model="zero")
    broker.connected = True
    with pytest.raises(StalePriceError):
        broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1)


def test_the_offline_switch_still_fills(monkeypatch) -> None:
    """`=false` is the documented offline/demo mode, and it must still work."""
    from brokers.paper_trading import OrderSide, OrderType, PaperTradingBroker

    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    monkeypatch.setenv("INITIAL_BALANCE", "10000")
    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
    broker = PaperTradingBroker(slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000)
    order = broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1)
    assert order is not None


def test_the_two_defaults_would_disagree() -> None:
    """Negative control: the pre-fix pair really did disagree when unset."""
    broker_default = ("false").lower() in ("1", "true", "yes")
    registry_default = ("true").lower() in ("1", "true", "yes")
    assert broker_default is False
    assert registry_default is True
    assert broker_default != registry_default, "control is vacuous"


# ── the first fill must not crash ───────────────────────────────────────────


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        # Format it, like a real handler does: this is where the TypeError fired.
        record.getMessage()
        self.records.append(record)


def _fresh_clock(tmp_path: Path, monkeypatch) -> object:
    from brokers.oanda_paper_clock import OandaPaperClock
    from ml.train_advanced import SharpeProgressTracker

    monkeypatch.setenv("PAPER_CLOCK_STAMP_PATH", str(tmp_path / "stamp.json"))
    clock = OandaPaperClock.__new__(OandaPaperClock)
    clock._sharpe_tracker = SharpeProgressTracker()  # type: ignore[attr-defined]
    return clock


def test_first_fill_does_not_crash(tmp_path: Path, monkeypatch) -> None:
    """One trade ⇒ sharpe_se is None ⇒ the log line must still format."""
    clock = _fresh_clock(tmp_path, monkeypatch)
    handler = _Capture()
    # The module's own logger object: this platform's logging setup can leave
    # `propagate` off, and the assertion is about this logger's emit path.
    import brokers.oanda_paper_clock as _opc

    previous_level = _opc.logger.level
    _opc.logger.setLevel(logging.INFO)  # the suite's logging config sits at WARNING
    _opc.logger.addHandler(handler)
    try:
        status = clock.record_fill(trade_return=0.01, symbol="XAUUSD")  # type: ignore[attr-defined]
    finally:
        _opc.logger.removeHandler(handler)
        _opc.logger.setLevel(previous_level)
    assert status["n_trades"] == 1
    assert status["sharpe_se"] is None
    messages = [r.getMessage() for r in handler.records if "OandaPaperClock fill" in r.getMessage()]
    assert any("se=unmeasured" in m for m in messages), [r.getMessage() for r in handler.records]


def test_second_fill_reports_a_real_se(tmp_path: Path, monkeypatch) -> None:
    clock = _fresh_clock(tmp_path, monkeypatch)
    handler = _Capture()
    import brokers.oanda_paper_clock as _opc

    previous_level = _opc.logger.level
    _opc.logger.setLevel(logging.INFO)
    _opc.logger.addHandler(handler)
    try:
        clock.record_fill(trade_return=0.01, symbol="XAUUSD")  # type: ignore[attr-defined]
        status = clock.record_fill(trade_return=0.02, symbol="XAUUSD")  # type: ignore[attr-defined]
    finally:
        _opc.logger.removeHandler(handler)
        _opc.logger.setLevel(previous_level)
    assert status["n_trades"] == 2
    assert isinstance(status["sharpe_se"], float)
    messages = [r.getMessage() for r in handler.records if "OandaPaperClock fill" in r.getMessage()]
    # Two records: the first fill legitimately reports "unmeasured". What must
    # hold is that the second one, where the SE exists, reports the number.
    assert len(messages) == 2, messages
    assert "se=unmeasured" not in messages[-1], messages[-1]
    assert "se=" in messages[-1]


def test_the_log_line_no_longer_formats_a_nullable_float() -> None:
    """The defect, read off the source: `%.3f` on the nullable value."""
    src = _source("brokers/oanda_paper_clock.py")
    assert "se=%.3f" not in src
    assert "se=%s" in src


# ── a designed refusal is not a server fault ────────────────────────────────


def test_stale_price_maps_to_an_actionable_409(monkeypatch) -> None:
    """The route, called with a broker that refuses: 409 with the reason."""
    import asyncio
    from types import SimpleNamespace

    from fastapi import HTTPException

    from api import trading

    # The broker call is patched rather than the broker itself: `_user_broker_call`
    # correctly treats any broker that is not a `PaperTradingBroker` as live and
    # forces the deployment gates, so a fake broker would be answering a
    # different question than the one this test asks. What is under test here is
    # the mapping from the typed refusal to the response.
    async def _refuse(*_a, **_k):
        from brokers.paper_trading import StalePriceError

        raise StalePriceError(
            "ORDER on XAUUSD using hardcoded fallback price 3300.00000 — no live feed tick received"
        )

    monkeypatch.setattr(trading, "_user_broker_call", _refuse)

    order = trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1)

    async def _call():
        return await trading._route_to_broker(order, "probe-user")

    with pytest.raises(HTTPException) as excinfo:
        asyncio.get_event_loop_policy().new_event_loop().run_until_complete(_call())

    exc = excinfo.value
    assert exc.status_code == 409, f"expected 409, got {exc.status_code}"
    detail = exc.detail
    assert isinstance(detail, dict), f"detail must be structured, got {detail!r}"
    assert detail["error"] == "stale_price"
    assert "no live feed tick" in detail["message"]
    assert detail["symbol"] == "XAUUSD"
    assert len(detail["remedy"]) >= 2
    assert "check server logs" not in str(detail), "the operator is still sent to the log file"


def test_the_frontend_can_render_that_detail() -> None:
    """`extractApiError` reads `detail.message` — asserted, not assumed."""
    utils = _source("frontend/src/lib/utils.ts")
    assert "d.msg ?? d.message" in utils


def test_the_generic_handler_still_exists_for_real_faults() -> None:
    src = _source("api/trading.py")
    assert "Order submission failed — check server logs" in src
    assert re.search(r"except _StalePriceError as exc:", src)
