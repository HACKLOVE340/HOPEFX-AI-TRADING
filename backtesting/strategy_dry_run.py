# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
backtesting/strategy_dry_run.py — no strategy code goes live without having run
================================================================================

Owner decision §A24 (2026-10-02). ``POST /api/brain/deploy-strategy`` handed
model-written code to ``strategies/dynamic_registry.py``, which ``exec()``s it
in the trading process. ``LLM_CODE_EXECUTION_ENABLED`` (default false) stops
the generator from running that code, so code that had never executed once —
in any sandbox, on any data — could be activated on an admin's say-so.

This module is the missing step. ``DynamicStrategyRegistry.register_strategy``
calls :func:`run_dry_run` BEFORE its in-process compile, for every route that
registers code, whatever ``LLM_CODE_EXECUTION_ENABLED`` says. The flag governs
whether the *generator* executes code; it was never a reason to deploy code
nobody ran.

What a dry run is
-----------------
1. **The same static screens registration applies** (the registry's AST
   denylist and ``security.ai_repair_sandbox``). Unsafe code is refused before
   a process is spawned.
2. **The registry's own compile path, in the shared sandbox.** The child
   process (``ai/sandbox``: scrubbed environment — no broker credentials, no
   API keys, no database URL — no network, rlimits, wall-clock kill) calls
   ``DynamicStrategyRegistry._compile_strategy``, so the namespace that is
   exercised is exactly the one deployment will exec the code in. A dry run in
   a more permissive namespace would pass code that then fails to deploy, or
   worse, test something other than what goes live.
3. **The canonical backtester.** The compiled instance is driven through its
   declared two-step contract (``analyze({"candles": [...]})`` then
   ``generate_signal(analysis)``) by a thin shim that does NOT catch
   exceptions, wrapped in ``backtesting.strategy_adapter.BacktestStrategyAdapter``
   and run by ``backtesting.engine_config.BacktestEngine`` — point-in-time
   slicing, the unified transaction-cost model, Kelly sizing. The engine's
   bars come from the parent; the child never reaches the database.
4. **Held-out bars.** The most recent window of the committed XAUUSD history
   (``ml.cached_series``, clean since ``CLEAN_SINCE``). The generator only
   ever sees live candles from the market feed, so this window is held out
   from generation by construction. It is DAILY history: a strategy declaring
   an intraday timeframe is dry-run on daily bars and the report says so
   (``timeframe_mismatch``). That is a test that the code runs, trades and
   does not lose on real prices — not a measurement of its intraday edge.

Pass criteria (``DryRunPolicy``)
--------------------------------
Every bar runs without raising (the canonical backtester's predecessor in
``brain/llm_agent.py::_run_backtest`` swallowed per-bar exceptions into "0
trades"); at least one order; net return not below ``min_return_pct``
(default 0 — it must not lose money after costs); max drawdown within
``max_drawdown_pct`` (default 25%). Environment variables may tighten these
and may loosen them only to fixed floors: the gate cannot be configured away.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import textwrap
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from collections.abc import Callable
from typing import Any, TypedDict

import pandas as pd

logger = logging.getLogger(__name__)

__all__ = ["DryRunPolicy", "DryRunReport", "held_out_bars", "refusal", "run_dry_run"]

_ROOT = Path(__file__).resolve().parent.parent
_MARKER = "DRYRUN_RESULT "

_DRY_RUN_ADDRESS_SPACE = 1024 * 1024 * 1024
_SINGLE_THREADED = dict.fromkeys(
    ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"), "1"
)

#: Bars of history handed to `analyze()` on each step — the same lookback the
#: generator's own quick backtest uses (`brain/llm_agent.py::_run_backtest`).
_ANALYZE_WINDOW = 100


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        logger.warning("%s=%r is not a number — using %s", name, raw, default)
        return default
    return value if math.isfinite(value) else default


class DryRunMetrics(TypedDict):
    orders: int
    closed_trades: int
    total_return_pct: float
    max_drawdown_pct: float
    win_rate: float
    sharpe: float | None
    error_bars: int
    bars: int


@dataclass(frozen=True)
class DryRunPolicy:
    """What a dry run must show. Env may tighten; it may loosen only to a floor."""

    bars: int = 500
    min_bars: int = 120
    min_orders: int = 1
    max_error_bars: int = 0
    min_return_pct: float = 0.0
    max_drawdown_pct: float = 25.0
    timeout_s: float = 180.0
    initial_capital: float = 100_000.0

    #: Floors no configuration can cross. A dry run that accepts a strategy
    #: losing half the account, or one that never placed an order, is not a
    #: dry run — it is the ungated deploy this module replaced.
    FLOOR_MIN_RETURN_PCT = -10.0
    CEILING_MAX_DRAWDOWN_PCT = 50.0

    @classmethod
    def from_env(cls) -> DryRunPolicy:
        base = cls()
        return cls(
            bars=int(max(base.min_bars, min(_env_float("STRATEGY_DRY_RUN_BARS", base.bars), 2000))),
            min_orders=int(max(1, _env_float("STRATEGY_DRY_RUN_MIN_TRADES", base.min_orders))),
            min_return_pct=max(cls.FLOOR_MIN_RETURN_PCT, _env_float("STRATEGY_DRY_RUN_MIN_RETURN_PCT", 0.0)),
            max_drawdown_pct=min(
                cls.CEILING_MAX_DRAWDOWN_PCT, max(0.0, _env_float("STRATEGY_DRY_RUN_MAX_DRAWDOWN_PCT", 25.0))
            ),
            timeout_s=max(10.0, min(_env_float("STRATEGY_DRY_RUN_TIMEOUT_S", base.timeout_s), 600.0)),
        )

    def with_timeout(self, timeout_s: float) -> DryRunPolicy:
        return replace(self, timeout_s=float(timeout_s))


@dataclass(frozen=True)
class DryRunReport:
    """The outcome, with enough evidence to judge it without re-running it."""

    passed: bool
    reason_code: str
    reason: str
    source_sha256: str
    data: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    policy: dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canonical(symbol: str) -> str:
    try:
        from utils.symbol import canonical

        return canonical(symbol)
    except Exception:  # pragma: no cover — the helper is part of the repo
        return symbol.upper().replace("_", "").replace("/", "")


def refusal(source_code: str, reason_code: str, reason: str, policy: DryRunPolicy | None = None) -> DryRunReport:
    """A refusal reached before any run (e.g. no held-out history)."""
    policy = policy or DryRunPolicy.from_env()
    digest = hashlib.sha256(source_code.encode()).hexdigest()
    return _report(False, reason_code, reason, digest, policy, time.perf_counter())


def held_out_bars(symbol: str, policy: DryRunPolicy | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The most recent clean window of committed history for *symbol*.

    Raises ``FileNotFoundError`` when no committed series exists for it —
    callers turn that into a refusal, never into a run on substitute data.
    """
    from ml.cached_series import CLEAN_SINCE, load_cached_daily

    policy = policy or DryRunPolicy.from_env()
    key = _canonical(symbol)
    series = load_cached_daily(key, since=CLEAN_SINCE.get(key))
    frame = series.frame.tail(policy.bars)
    out = frame.reset_index()
    out = out.rename(columns={out.columns[0]: "timestamp"})
    provenance = {
        "source": Path(str(series.source)).name,
        "timeframe": "D1",
        "first_bar": out["timestamp"].iloc[0].date().isoformat() if len(out) else None,
        "last_bar": out["timestamp"].iloc[-1].date().isoformat() if len(out) else None,
        "bars": len(out),
        "held_out": "committed history; the strategy generator only ever sees live feed candles",
        "stale": bool(getattr(series, "is_stale", False)),
    }
    return out, provenance


def _screen(source_code: str) -> list[str]:
    """The registry's own AST screen, run before any process exists.

    ``core.strategy_dry_run`` adds ``security.ai_repair_sandbox`` on top (this
    package may not import ``security`` — see ``package_register.toml``).
    """
    from strategies.dynamic_registry import DynamicStrategyRegistry

    return DynamicStrategyRegistry()._validate_safety(source_code)


def _child_script(payload: dict[str, Any]) -> str:
    """The program the sandbox runs. Payload is embedded as a JSON literal."""
    return textwrap.dedent(
        f"""
        import json, sys
        sys.path.insert(0, {str(_ROOT)!r})
        _MARKER = {_MARKER!r}

        def emit(d):
            sys.stdout.write(_MARKER + json.dumps(d, default=str) + "\\n")
            sys.stdout.flush()

        P = json.loads({json.dumps(json.dumps(payload))})
        try:
            import pandas as pd
            from strategies.dynamic_registry import DynamicStrategyRegistry
            from backtesting.engine_config import BacktestConfig, BacktestEngine
            from backtesting.strategy_adapter import BacktestStrategyAdapter
        except Exception as exc:
            emit({{"stage": "import", "error": f"{{type(exc).__name__}}: {{exc}}"}})
            sys.exit(0)

        try:
            instance = DynamicStrategyRegistry()._compile_strategy(
                P["name"], P["source"], symbol=P["config_symbol"], timeframe=P["timeframe"]
            )
        except Exception as exc:
            emit({{"stage": "compile", "error": f"{{type(exc).__name__}}: {{exc}}"}})
            sys.exit(0)

        frame = pd.DataFrame(P["bars"])
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)

        class _Contract:
            # BaseStrategy's two-step contract, uncaught: an exception here
            # propagates to the adapter, which RECORDS it per bar. It declares
            # the contract it implements (a frame in, a signal out); without the
            # declaration the adapter refuses every bar, correctly, as unsupported.
            input_contract = "ohlcv_frame"

            def __init__(self, inner, window):
                self.inner = inner
                self.window = window
                self.name = getattr(inner, "name", P["name"])

            def generate_signal(self, history):
                candles = history.tail(self.window).to_dict("records")
                return self.inner.generate_signal(self.inner.analyze({{"candles": candles}}))

        class _Bars:
            async def load_data(self, *args, **kwargs):
                return frame.copy()

        config = BacktestConfig(
            start_date=frame["timestamp"].iloc[0].to_pydatetime(),
            end_date=frame["timestamp"].iloc[-1].to_pydatetime(),
            symbols=[P["symbol"]],
            initial_capital=P["capital"],
            bars_per_day=P["bars_per_day"],
        )
        engine = BacktestEngine(config=config)
        engine.data_loader = _Bars()
        adapter = BacktestStrategyAdapter(_Contract(instance, P["window"]), P["symbol"])
        orders = []
        _generate = adapter.generate_signals

        def _counting(**kwargs):
            out = _generate(**kwargs)
            orders.extend(out)
            return out

        adapter.generate_signals = _counting
        engine.add_strategy(adapter)

        def _drive(coro):
            # No event loop: asyncio's loop needs socket.socketpair(), which the
            # sandbox blocks. The engine's only await is the in-memory loader
            # above, so the coroutine completes on the first send. Anything that
            # suspends is real I/O the dry run must not perform — refused.
            try:
                coro.send(None)
            except StopIteration as done:
                return done.value
            coro.close()
            raise RuntimeError("the backtest awaited real I/O inside the dry-run sandbox")

        try:
            result = _drive(engine.run())
        except Exception as exc:
            emit({{"stage": "engine", "error": f"{{type(exc).__name__}}: {{exc}}"}})
            sys.exit(0)

        errors = list(adapter.errors) + list(engine.strategy_errors)
        emit({{
            "stage": "done",
            "orders": len(orders),
            "closed_trades": int(result.total_trades),
            "total_return": float(result.total_return),
            "max_drawdown": float(result.max_drawdown),
            "win_rate": float(result.win_rate),
            "sharpe": float(result.sharpe_ratio),
            "error_bars": len(errors),
            "errors": errors[:5],
            "bars": int(len(frame)),
        }})
        """
    )


def _report(
    passed: bool,
    code: str,
    reason: str,
    digest: str,
    policy: DryRunPolicy,
    started: float,
    **kw: Any,
) -> DryRunReport:
    report = DryRunReport(
        passed=passed,
        reason_code=code,
        reason=reason,
        source_sha256=digest,
        policy={k: v for k, v in asdict(policy).items()},
        duration_ms=round((time.perf_counter() - started) * 1000, 1),
        **kw,
    )
    log = logger.info if passed else logger.warning
    log("strategy dry run %s: %s — %s (sha256 %s)", "PASSED" if passed else "REFUSED", code, reason, digest[:12])
    return report


def run_dry_run(
    source_code: str,
    *,
    name: str,
    symbol: str,
    timeframe: str,
    sandbox_run: Callable[..., Any] | None,
    screen: Callable[[str], list[str]] | None = None,
    bars: pd.DataFrame | None = None,
    provenance: dict[str, Any] | None = None,
    policy: DryRunPolicy | None = None,
) -> DryRunReport:
    """Dry-run *source_code* and say whether it may be deployed. Blocking.

    ``sandbox_run`` is ``ai.sandbox.runner.run`` (or a callable with its
    signature and result shape). It is a required argument rather than an
    import because this package may not import ``ai``; ``None`` is a refusal
    (``NOT_RUN``), never a run outside the sandbox. ``screen`` is an extra
    static screen applied after the registry's own. Callers outside tests use
    ``core.strategy_dry_run.dry_run_strategy``, which supplies both.

    ``bars`` overrides the held-out history (tests use synthetic markets);
    production callers leave it unset. Never raises for a property of the code
    or the data: every outcome is a :class:`DryRunReport`, and anything other
    than ``reason_code == "PASSED"`` is a refusal.
    """
    started = time.perf_counter()
    policy = policy or DryRunPolicy.from_env()
    digest = hashlib.sha256(source_code.encode()).hexdigest()
    engine_symbol = _canonical(symbol)

    try:
        problems = _screen(source_code)
        if not problems and screen is not None:
            problems = list(screen(source_code))
    except Exception as exc:
        return _report(False, "NOT_RUN", f"static screen unavailable: {exc}", digest, policy, started)
    if problems:
        return _report(
            False, "UNSAFE", "refused by the static safety screen", digest, policy, started, errors=problems[:10]
        )

    if bars is None:
        try:
            bars, provenance = held_out_bars(engine_symbol, policy)
        except FileNotFoundError as exc:
            return _report(False, "NO_DATA", f"no held-out history to dry-run against: {exc}", digest, policy, started)
    data = dict(provenance or {"source": "supplied"})
    data["strategy_timeframe"] = timeframe
    data["timeframe_mismatch"] = bool(data.get("timeframe") and str(timeframe).upper() != data["timeframe"])
    if len(bars) < policy.min_bars:
        return _report(
            False,
            "NO_DATA",
            f"only {len(bars)} held-out bars; a dry run needs at least {policy.min_bars}",
            digest,
            policy,
            started,
            data=data,
        )

    frame = bars.copy()
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True).map(lambda t: t.isoformat())
    payload = {
        "name": name,
        "source": source_code,
        "symbol": engine_symbol,
        "config_symbol": symbol,
        "timeframe": timeframe,
        "capital": policy.initial_capital,
        "bars_per_day": 1.0,
        "window": _ANALYZE_WINDOW,
        "bars": frame[["timestamp", "open", "high", "low", "close", "volume"]].to_dict("records"),
    }

    if sandbox_run is None:
        return _report(
            False,
            "NOT_RUN",
            "no sandbox was supplied; a dry run never runs in-process",
            digest,
            policy,
            started,
            data=data,
        )

    # CPU limit above the wall clock, so a spin loop is ended by the wall-clock
    # kill and reported as a timeout rather than as an opaque SIGXCPU exit.
    outcome = sandbox_run(
        _child_script(payload),
        timeout_s=policy.timeout_s,
        net=False,
        prefilter=False,  # the strategy was screened above; this is the harness
        cpu_seconds=int(policy.timeout_s) + 5,
        # The engine's native libraries need ~1 GiB of address space (512 MiB
        # hangs them — see ai/sandbox/runner.py::MAX_ADDRESS_SPACE_BYTES), and
        # single-threaded maths keeps a dry run off the trading process's cores.
        address_space_bytes=_DRY_RUN_ADDRESS_SPACE,
        extra_env=_SINGLE_THREADED,
    )
    if not outcome.ok and "timeout" in (outcome.reason_codes or ()):
        return _report(
            False,
            "TIMEOUT",
            f"the strategy did not finish {len(bars)} bars within {policy.timeout_s:.0f}s and was killed",
            digest,
            policy,
            started,
            data=data,
        )

    lines = [ln for ln in (outcome.stdout or "").splitlines() if ln.startswith(_MARKER)]
    if not lines:
        tail = (outcome.stderr or "").strip()[-400:]
        return _report(
            False, "CRASHED", f"the dry-run process exited without a result: {tail}", digest, policy, started, data=data
        )
    result = json.loads(lines[-1][len(_MARKER) :])
    stage = result.get("stage")
    if stage == "import":
        return _report(False, "NOT_RUN", f"dry-run harness failed to start: {result['error']}", digest, policy, started)
    if stage == "compile":
        return _report(
            False,
            "COMPILE_FAILED",
            f"the deployment namespace could not load this code: {result['error']}",
            digest,
            policy,
            started,
            data=data,
            errors=[result["error"]],
        )
    if stage == "engine":
        return _report(
            False,
            "ENGINE_FAILED",
            f"the backtest engine refused the run: {result['error']}",
            digest,
            policy,
            started,
            data=data,
        )

    metrics: DryRunMetrics = {
        "orders": int(result["orders"]),
        "closed_trades": int(result["closed_trades"]),
        "total_return_pct": round(float(result["total_return"]) * 100, 4),
        "max_drawdown_pct": round(float(result["max_drawdown"]) * 100, 4),
        "win_rate": round(float(result["win_rate"]), 4),
        "sharpe": round(float(result["sharpe"]), 4) if math.isfinite(float(result["sharpe"])) else None,
        "error_bars": int(result["error_bars"]),
        "bars": int(result["bars"]),
    }
    errors = list(result.get("errors") or [])
    common = {"data": data, "metrics": metrics, "errors": errors}

    if metrics["error_bars"] > policy.max_error_bars:
        first = errors[0] if errors else "unknown error"
        return _report(
            False,
            "RAISED",
            f"the strategy raised on {metrics['error_bars']} of {metrics['bars']} bars — first: {first}",
            digest,
            policy,
            started,
            **common,
        )
    if metrics["orders"] < policy.min_orders:
        return _report(
            False,
            "NO_TRADES",
            f"the strategy placed {metrics['orders']} orders over {metrics['bars']} held-out bars; a run that never "
            "trades proves nothing about the order path (the dry run is long/flat: a SELL while flat opens nothing)",
            digest,
            policy,
            started,
            **common,
        )
    if metrics["total_return_pct"] < policy.min_return_pct:
        return _report(
            False,
            "LOSING",
            f"net return {metrics['total_return_pct']:.2f}% after costs is below the {policy.min_return_pct:.2f}% floor",
            digest,
            policy,
            started,
            **common,
        )
    if metrics["max_drawdown_pct"] > policy.max_drawdown_pct:
        return _report(
            False,
            "DRAWDOWN",
            f"max drawdown {metrics['max_drawdown_pct']:.2f}% exceeds the {policy.max_drawdown_pct:.2f}% ceiling",
            digest,
            policy,
            started,
            **common,
        )
    note = " (daily bars; the strategy declares an intraday timeframe)" if data.get("timeframe_mismatch") else ""
    return _report(
        True,
        "PASSED",
        f"{metrics['orders']} orders over {metrics['bars']} held-out bars, "
        f"net {metrics['total_return_pct']:.2f}%, max drawdown {metrics['max_drawdown_pct']:.2f}%{note}",
        digest,
        policy,
        started,
        **common,
    )
