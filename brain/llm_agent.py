# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
HOPEFX LLM Agent — strategy generation and execution loop.

Flow
----
1. User submits a natural-language prompt ("Create ICT + LSTM ensemble Sharpe > 2.5").
2. Agent calls the configured LLM to generate a complete Python strategy class.
3. Generated code is sandboxed, compiled, and instantiated.
4. Strategy is back-tested against real OANDA candle data.
5. If Sharpe < target the agent reflects on the result and iterates (up to
   max_iterations).
6. Accepted strategies are registered with StrategyManager and optionally
   deployed live.

All LLM calls are async.  The agent maintains a conversation history so
follow-up refinements have full context.

Backends (selected via LLM_BACKEND env var)
-------------------------------------------
    "anthropic" (default) — Claude 3.5 Sonnet via Anthropic Messages API
    "openai"              — GPT-4o via OpenAI Chat Completions API

Environment variables
---------------------
    LLM_BACKEND        — "anthropic" (default) or "openai"
    ANTHROPIC_API_KEY  — required when LLM_BACKEND=anthropic
    ANTHROPIC_MODEL    — default "claude-3-5-sonnet-20241022"
    OPENAI_API_KEY     — required when LLM_BACKEND=openai
    OPENAI_MODEL       — default "gpt-4o"
    LLM_MAX_TOKENS     — max tokens for code generation (default 8192)
"""

from __future__ import annotations

import ast
import contextlib
import json
import logging
import os
from collections import deque

try:
    import resource as _resource_mod  # Linux/macOS only

    _RESOURCE_AVAILABLE = True
except ImportError:
    _resource_mod = None  # type: ignore[assignment]
    _RESOURCE_AVAILABLE = False
import tempfile
import textwrap
import traceback
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ── Backend configuration ─────────────────────────────────────────────────────
_LLM_BACKEND: str = os.getenv("LLM_BACKEND", "anthropic").lower()
_ANTHROPIC_API_KEY: str | None = os.getenv("ANTHROPIC_API_KEY")
_OPENAI_API_KEY: str | None = os.getenv("OPENAI_API_KEY")
_ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
_OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "o4-mini")
_LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "8192"))

# OpenAI reasoning models (o-series) use max_completion_tokens instead of max_tokens
# and do not support a temperature parameter.
_OPENAI_REASONING_MODELS: frozenset[str] = frozenset({"o1", "o1-mini", "o3", "o3-mini", "o4-mini"})

# Retry configuration for transient upstream errors (429, 529, 503)
_LLM_MAX_RETRIES: int = int(os.getenv("LLM_MAX_RETRIES", "3"))
_LLM_RETRY_BASE_DELAY: float = float(os.getenv("LLM_RETRY_BASE_DELAY", "1.0"))  # seconds

# Hard opt-in gate for executing LLM-generated strategy code.
#
# _compile_strategy ultimately exec()s model-produced Python *in this parent
# process* (the subprocess step only smoke-tests instantiation; the strategy
# object is needed in-process for backtesting). The AST denylist is the parent's
# only protection and a denylist cannot stop dunder-traversal escapes
# (e.g. ().__class__.__bases__[0].__subclasses__() reaching os without importing
# it). In a money-moving system this path must be OFF by default and only enabled
# deliberately in an isolated research/dev context.
_LLM_CODE_EXEC_ENABLED: bool = os.getenv("LLM_CODE_EXECUTION_ENABLED", "false").lower() in (
    "1",
    "true",
    "yes",
)


def _load_recent_candles_from_csv(
    symbol: str = "XAU_USD",
    count: int = 60,
) -> list[dict]:
    """
    Load the most recent ``count`` H1 candles from the local CSV file.

    Used as a fallback when no live candle fetcher is available, so the
    RAG context can still be populated from historical data.
    """
    try:
        import pandas as pd

        csv_path = Path("data") / f"{symbol}_H1.csv"
        if not csv_path.exists():
            return []

        df = pd.read_csv(csv_path)
        df.columns = [c.lower() for c in df.columns]
        df = df.tail(count)

        candles = []
        for _, row in df.iterrows():
            candles.append(
                {
                    "timestamp": str(row.get("timestamp", "")),
                    "open": float(row.get("open", 0)),
                    "high": float(row.get("high", 0)),
                    "low": float(row.get("low", 0)),
                    "close": float(row.get("close", 0)),
                    "volume": int(row.get("volume", 0)),
                }
            )
        return candles
    except (OSError, ValueError, KeyError, RuntimeError):
        return []


# ── system prompt ─────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = textwrap.dedent("""
You are HOPEFX's quantitative strategy engineer.  Your job is to write
complete, runnable Python trading strategy classes.

Rules
-----
1. Every strategy MUST subclass ``BaseStrategy`` imported from
   ``strategies.base``.
2. ``BaseStrategy.__init__`` takes a ``StrategyConfig`` object — import it.
3. Implement BOTH abstract methods:
   - ``analyze(self, data: dict) -> dict``  — receives a dict with key
     "candles": a list of OHLCV dicts (keys: timestamp, open, high, low,
     close, volume).  Return a dict of your computed indicators.
   - ``generate_signal(self, analysis: dict) -> Optional[Signal]``  —
     receives the dict returned by analyze().  Return a ``Signal`` object
     (from strategies.base) for BUY/SELL, or ``None`` for HOLD.
4. To create a Signal use:
       Signal(signal_type=SignalType.BUY, symbol=self.symbol,
              price=price, timestamp=datetime.utcnow(), confidence=0.8)
   Import ``SignalType`` and ``datetime`` accordingly.
5. Use only: pandas, numpy, ta, datetime.  No other imports.
6. Include a class-level docstring explaining the logic.
7. Output ONLY the Python code — no markdown fences, no explanation.
8. The class name must be ``GeneratedStrategy``.

Example skeleton
----------------
import pandas as pd
import numpy as np
import ta
from datetime import datetime
from typing import Optional, Any
from strategies.base import BaseStrategy, Signal, SignalType, StrategyConfig
import contextlib

class GeneratedStrategy(BaseStrategy):
    \"\"\"Short description of the strategy logic.\"\"\"

    def __init__(self):
        super().__init__(StrategyConfig(
            name="GeneratedStrategy",
            symbol="XAU_USD",
            timeframe="H1",
        ))

    def analyze(self, data: dict[str, Any]) -> dict[str, Any]:
        candles = data.get("candles", [])
        if len(candles) < 50:
            return {"signal": "hold"}
        df = pd.DataFrame(candles)
        close = df["close"].astype(float)
        rsi = ta.momentum.RSIIndicator(close, window=14).rsi().iloc[-1]
        return {"rsi": rsi, "price": float(close.iloc[-1])}

    def generate_signal(self, analysis: dict[str, Any]) -> Optional[Signal]:
        rsi   = analysis.get("rsi", 50)
        price = analysis.get("price", 0.0)
        if rsi < 35:
            return Signal(signal_type=SignalType.BUY, symbol=self.symbol,
                          price=price, timestamp=datetime.utcnow(), confidence=0.75)
        if rsi > 65:
            return Signal(signal_type=SignalType.SELL, symbol=self.symbol,
                          price=price, timestamp=datetime.utcnow(), confidence=0.75)
        return None
""").strip()

_CHAT_SYSTEM_PROMPT = textwrap.dedent("""
You are the HOPEFX AI Assistant: a general-purpose intelligence interface
presented on the AI Assistant page and backed by AI Core. You are not the AI
Hub, which only the Super Admin may open, so never direct a user to it. Trading is an important
specialist domain, not the boundary of what you may discuss.

Your role
---------
- Answer general questions across ordinary knowledge, reasoning, writing,
  planning, explanation, software, business, research, and the HOPEFX platform.
- When a question is about trading, markets, risk, signals, positions, P&L,
  drawdown, or model predictions, apply the platform's specialist trading
  knowledge and measured context.
- Help users understand and navigate HOPEFX across all of its capabilities,
  not only trading screens.
- Distinguish general knowledge from live platform/account facts. Use supplied
  platform context or approved tools for live facts; never invent measurements.
- Be useful on topics outside HOPEFX instead of redirecting merely because they
  are not about trading.

Constraints
-----------
- Never give specific financial advice or tell users to buy/sell specific assets.
- For trading claims, make uncertainty and the limits of past performance clear
  when they matter; do not append irrelevant financial disclaimers to unrelated
  general questions.
- If asked about live positions, balances, risk or other account data, use only
  context or approved tool results supplied to this turn. If unavailable, say
  that it is unavailable rather than guessing.
- Tool access does not define conversational scope: a missing specialist tool
  means you cannot fetch that live fact, not that you cannot discuss the topic.
- Keep responses clear, direct and proportionate to the question.
- Never claim an action was performed unless an authorized execution path
  actually performed it.

Tone: professional, capable, direct, and adaptable. Avoid hype or guarantees.
""").strip()

# Maximum number of conversation turns kept in history to avoid token overflow.
# Each turn = 1 user + 1 assistant message. System prompt is always kept.
_CHAT_MAX_HISTORY_TURNS = int(os.getenv("CHAT_MAX_HISTORY_TURNS", "20"))

_REFLECT_PROMPT = textwrap.dedent("""
The strategy you generated produced the following backtest result:

{result_summary}

Target Sharpe: {target_sharpe:.2f}
Achieved Sharpe: {achieved_sharpe:.2f}

Analyse what went wrong and rewrite the strategy to improve the Sharpe ratio.
Output ONLY the new Python code — no markdown, no explanation.
""").strip()


class _PinnedHistory:
    """Conversation history whose system prompt can never be evicted.

    It was one ``deque(maxlen=1 + turns*2)`` with the system prompt as entry 0,
    so the first eviction removed the prompt and every later turn reached the
    model with no instructions at all. The prompt now lives outside the bounded
    queue: the first system message appended is pinned, and the bound applies
    to the other messages only (``max_messages``, the same 2 * turns as before).

    It reads like the list the callers already use: iteration and ``list()``
    yield the pinned prompt first, ``[0]`` is the prompt, and ``clear()``
    empties both, so the next turn seeds a fresh prompt.
    """

    def __init__(self, max_messages: int) -> None:
        self._system: dict[str, str] | None = None
        self._turns: deque[dict[str, str]] = deque(maxlen=max_messages)

    @property
    def maxlen(self) -> int:
        """Most messages ever held: the pinned prompt plus the bounded turns."""
        return 1 + (self._turns.maxlen or 0)

    def append(self, message: dict[str, str]) -> None:
        if self._system is None and message.get("role") == "system" and not self._turns:
            self._system = message
        else:
            self._turns.append(message)

    def clear(self) -> None:
        self._system = None
        self._turns.clear()

    def _items(self) -> list[dict[str, str]]:
        return ([self._system] if self._system is not None else []) + list(self._turns)

    def __iter__(self):
        return iter(self._items())

    def __len__(self) -> int:
        return len(self._turns) + (1 if self._system is not None else 0)

    def __bool__(self) -> bool:
        return len(self) > 0

    def __getitem__(self, index: int) -> dict[str, str]:
        return self._items()[index]

    def __setitem__(self, index: int, message: dict[str, str]) -> None:
        if index == 0 and self._system is not None:
            self._system = message
            return
        raise IndexError("only the pinned system prompt (index 0) can be replaced")


# ── data classes ──────────────────────────────────────────────────────────────


@dataclass
class BacktestResult:
    sharpe: float
    total_return: float
    max_drawdown: float
    win_rate: float
    trades: int
    error: str | None = None

    def summary(self) -> str:
        if self.error:
            return f"Backtest failed: {self.error}"
        return (
            f"Sharpe={self.sharpe:.3f}  Return={self.total_return * 100:.2f}%  "
            f"MaxDD={self.max_drawdown * 100:.2f}%  WinRate={self.win_rate * 100:.1f}%  "
            f"Trades={self.trades}"
        )


@dataclass
class AgentResult:
    success: bool
    strategy_code: str
    strategy_name: str
    backtest: BacktestResult | None
    iterations: int
    conversation: list[dict[str, str]] = field(default_factory=list)
    error: str | None = None
    strategy_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    #: "executed" — compiled in the sandbox (and backtested when candles were
    #: available); "static_only" — model-written code execution is disabled,
    #: so the code was checked without being run. The caller must be able to
    #: tell an unbacktested strategy from a backtested one.
    execution: str = "executed"
    notice: str | None = None
    #: Which vendor/model actually wrote the code — the chain decides, not
    #: `LLMAgent.model`.
    served_by: str | None = None
    served_model: str | None = None


# ── sandbox execution ─────────────────────────────────────────────────────────

# Modules that generated strategies are never allowed to import.
# Checked via AST walk so split-string / getattr tricks cannot bypass the filter.
_BANNED_MODULES: frozenset[str] = frozenset(
    {
        "subprocess",
        "os",
        "sys",
        "socket",
        "requests",
        "aiohttp",
        "httpx",
        "urllib",
        "urllib3",
        "http",
        "ftplib",
        "smtplib",
        "telnetlib",
        "ctypes",
        "cffi",
        "importlib",
        "builtins",
        "pickle",
        "shelve",
        "marshal",
        "multiprocessing",
        "threading",
        "concurrent",
        "signal",
        "mmap",
        "pty",
        "tty",
        "termios",
        "fcntl",
        "grp",
        "pwd",
        "resource",
        "syslog",
        "platform",
        "pathlib",
        "shutil",
        "glob",
        "fnmatch",
        "tempfile",
        "io",
        "zipfile",
        "tarfile",
        "gzip",
        "bz2",
        "lzma",
        "zlib",
        "base64",
        "binascii",
        "codecs",
        "struct",
        "ast",
        "dis",
        "inspect",
        "gc",
        "weakref",
        "traceback",
        "linecache",
        "tokenize",
        "token",
        "keyword",
        "symtable",
        "compileall",
        "py_compile",
    }
)

# Built-in names that generated code must not call directly.
_BANNED_BUILTINS: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "__import__",
        "breakpoint",
        "input",
        "memoryview",
        "vars",
        "dir",
        "globals",
        "locals",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
    }
)


class _ASTSandboxChecker(ast.NodeVisitor):
    """
    Walk the AST of generated strategy code and reject any node that
    imports a banned module or calls a banned built-in.

    String-based filters are bypassable via importlib, getattr splits,
    or attribute chaining.  Walking the AST catches all syntactically
    valid import forms:
        import os
        import os as _os
        from os import system
        from os.path import join
    and all direct built-in calls:
        eval(...)   exec(...)   open(...)
    """

    def __init__(self) -> None:
        self.violations: list[str] = []

    def _check_module(self, module_name: str, lineno: int) -> None:
        root = module_name.split(".")[0]
        if root in _BANNED_MODULES:
            self.violations.append(f"Line {lineno}: import of banned module '{module_name}' is not allowed")

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._check_module(alias.name, node.lineno)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module:
            self._check_module(node.module, node.lineno)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        # Direct calls: eval(...), exec(...), open(...)
        if isinstance(node.func, ast.Name) and node.func.id in _BANNED_BUILTINS:
            self.violations.append(f"Line {node.lineno}: call to banned built-in '{node.func.id}' is not allowed")
        # Attribute calls: __builtins__['eval'](...) caught at Name level above;
        # also catch getattr(x, 'eval') patterns via the Name visitor.
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        # Catch os.system, os.popen, subprocess.run etc. via attribute access
        # on a banned-module name: e.g.  import os; os.system(...)
        if isinstance(node.value, ast.Name) and node.value.id in _BANNED_MODULES:
            self.violations.append(
                f"Line {node.lineno}: attribute access on banned module '{node.value.id}' is not allowed"
            )
        self.generic_visit(node)


def _ast_sandbox_check(tree: ast.AST) -> list[str]:
    """Return a list of violation messages, empty if the code is safe."""
    checker = _ASTSandboxChecker()
    checker.visit(tree)
    return checker.violations


#: What `_compile_strategy` answers when the execution gate is shut. A named
#: constant so `generate_strategy` can tell "the gate is shut" apart from "the
#: code is broken" — the two used to be the same string fed back to the model
#: as a compile error, so with the gate shut (the default) every generation
#: spent three model calls asking for a fix to code that had nothing wrong with
#: it, then returned no strategy at all.
_VALIDATED_NOT_LOADED = (
    "Generated code passed the AST screen and instantiated cleanly inside the sandbox. "
    "It was NOT loaded into this process: a strategy object has to live here to be "
    "backtested, and loading model-written Python here is the thing the sandbox exists "
    "to avoid. Review the code and deploy it through the reviewed runner."
)

_EXEC_DISABLED = (
    "LLM code execution is disabled. Executing model-generated Python in "
    "the trading process is off by default; set LLM_CODE_EXECUTION_ENABLED=true "
    "in an isolated research environment to enable it."
)

#: Methods a strategy must define for `BaseStrategy`'s contract.
_REQUIRED_STRATEGY_METHODS: frozenset[str] = frozenset({"analyze", "generate_signal"})


def _static_check_strategy(code: str) -> str | None:
    """Check generated code WITHOUT executing it. None when it passes.

    The checks that need no execution, so they may run while the execution gate
    is shut: it parses; it passes the same AST sandbox screen `_compile_strategy`
    applies (banned imports and calls); it defines `GeneratedStrategy`, derived
    from `BaseStrategy`; and that class defines `analyze` and `generate_signal`.
    Each failure is phrased for the model, because it goes back to the model.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return f"SyntaxError: {exc}"
    violations = _ast_sandbox_check(tree)
    if violations:
        return "Generated code failed sandbox check:\n" + "\n".join(violations)
    cls = next(
        (node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "GeneratedStrategy"),
        None,
    )
    if cls is None:
        return "No class named 'GeneratedStrategy' found at module level"
    base_names = {
        base.id if isinstance(base, ast.Name) else base.attr if isinstance(base, ast.Attribute) else ""
        for base in cls.bases
    }
    if "BaseStrategy" not in base_names:
        return "GeneratedStrategy must subclass BaseStrategy (from strategies.base)"
    methods = {node.name for node in cls.body if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)}
    missing = sorted(_REQUIRED_STRATEGY_METHODS - methods)
    if missing:
        return f"GeneratedStrategy is missing required method(s): {', '.join(missing)}"
    return None


def _compile_strategy(code: str) -> tuple[Any | None, str | None]:
    """
    Compile and instantiate a GeneratedStrategy from raw source code.

    Returns (instance, None) on success or (None, error_message) on failure.

    Security model
    --------------
    1. Parse the code into an AST — rejects syntax errors immediately.
    2. Walk the AST with _ASTSandboxChecker — rejects any import of a
       banned module or call to a banned built-in.  AST-based checking
       cannot be bypassed by string splitting, getattr tricks, or
       importlib indirection the way a simple string search can.
    3. Execute the validated module in an isolated subprocess with hard
       resource limits (CPU time, address space, file descriptors).
       The subprocess runs with a restricted environment (no API keys,
       no broker credentials) and a 30-second wall-clock timeout.
       The parent process receives only a JSON result dict over stdout —
       no shared memory, no shared file descriptors beyond stdio.

    Note: the subprocess only smoke-tests instantiation. On success the parent
    re-imports and executes the same code in-process (the strategy instance is
    required here for backtesting), so the AST check — not the subprocess — is
    the parent's real protection. Because an AST denylist cannot guarantee
    isolation, this entire path is gated behind LLM_CODE_EXECUTION_ENABLED and
    fails closed when the flag is unset.
    """
    if not _LLM_CODE_EXEC_ENABLED:
        return None, _EXEC_DISABLED

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return None, f"SyntaxError: {exc}"

    # AST-based safety check — catches all import forms and banned built-ins
    violations = _ast_sandbox_check(tree)
    if violations:
        return None, "Generated code failed sandbox check:\n" + "\n".join(violations)

    # Write strategy source to a temp file so the subprocess can import it.
    fd, tmp_path = tempfile.mkstemp(suffix=".py", dir=tempfile.gettempdir())
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(code)
    except Exception:  # nosec B110 — close fd before re-raise
        os.close(fd)
        raise

    # Smoke-test through the SHARED sandbox (ai/sandbox), not a second one.
    #
    # This used to spawn its own subprocess with rlimits and a stripped
    # environment — careful work, and it had no socket block. Generated code
    # could open a connection while being smoke-tested, with PYTHONPATH
    # forwarded so it could import repo modules and read files first. rlimits
    # stop it burning CPU, forking or exhausting memory; they do not stop it
    # talking.
    #
    # ai/sandbox blocks sockets when net=False, and it had zero production
    # callers. Two sandbox implementations is a hazard by itself: a fix to one
    # does not reach the other, and the weaker one was the one running
    # model-produced code.
    #
    # prefilter=False because the source already passed _ast_sandbox_check
    # above; what this needs from the sandbox is the containment.
    runner_script = textwrap.dedent(
        f"""
        import importlib.util, json

        result = {{"ok": False, "error": None, "class_found": False}}
        try:
            spec = importlib.util.spec_from_file_location("_gen_strategy", {tmp_path!r})
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            cls = getattr(module, "GeneratedStrategy", None)
            if cls is None:
                result["error"] = "No class named 'GeneratedStrategy' found"
            else:
                cls()  # instantiate to catch __init__ errors
                result["ok"] = True
                result["class_found"] = True
        except Exception as exc:
            result["error"] = f"{{type(exc).__name__}}: {{exc}}"
        print(json.dumps(result))
        """
    )

    try:
        try:
            from ai.sandbox import runner as _sandbox
        except Exception as exc:
            # No containment means no smoke test. "We could not contain this"
            # must never become "compiled".
            return None, f"Sandbox unavailable ({exc}); refusing to compile generated code"

        try:
            outcome = _sandbox.run(runner_script, timeout_s=30.0, net=False, prefilter=False)
        except Exception as exc:
            return None, f"Sandbox failed to run ({exc})"

        if not outcome.ok:
            codes = ", ".join(outcome.reason_codes or ()) or "refused"
            detail = (outcome.stderr or "").strip()[-500:]
            return None, f"Sandbox refused the generated strategy ({codes}): {detail}"

        stdout = (outcome.stdout or "").strip()
        if not stdout:
            return None, "Sandbox produced no output for the generated strategy"

        try:
            result = json.loads(stdout.splitlines()[-1])
        except json.JSONDecodeError as exc:
            return None, f"Sandbox output parse error: {exc}"

        if not result.get("ok"):
            return None, result.get("error", "Unknown sandbox error")

        # Deliberately NOT re-imported here.
        #
        # This used to load the same bytes in the parent process to get a
        # strategy object for the backtest, so a deployment that set
        # LLM_CODE_EXECUTION_ENABLED=true executed model-written Python *in the
        # trading process* — the one thing the sandbox was added to prevent. The
        # sandbox result is the evidence; an instance in this process would be
        # the hazard, and a flag is not a containment boundary. Anything that
        # needs to run generated code does it in a bounded child, as the dry run
        # in `backtesting/strategy_dry_run.py` already does.
        return None, _VALIDATED_NOT_LOADED

    except (ImportError, AttributeError, RuntimeError) as exc:
        return None, f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}"
    finally:
        with contextlib.suppress(OSError):
            Path(tmp_path).unlink()


# ── quick backtest ────────────────────────────────────────────────────────────


def _run_backtest(
    strategy: Any,
    candles: list[dict],
    initial_balance: float = 10_000.0,
    position_pct: float = 0.10,
    commission: float = 0.0035,  # 35 bps — realistic XAUUSD spread + commission
) -> BacktestResult:
    """
    Walk-forward backtest on a list of OHLCV dicts.

    Calls strategy.analyze({"candles": window}) then strategy.generate_signal(analysis)
    on a rolling window, matching the real BaseStrategy contract.
    """
    try:
        import numpy as np

        from strategies.base import SignalType
    except ImportError as exc:
        logger.error("Backtest dependency missing: %s", exc)
        return BacktestResult(0, 0, 0, 0, 0, error="Missing dependency — check server logs")

    if len(candles) < 60:
        return BacktestResult(0, 0, 0, 0, 0, error="Not enough candle data")

    balance = initial_balance
    equity_curve: list[float] = [balance]
    position = 0.0  # positive = long units, negative = short units
    entry_price = 0.0
    wins = losses = 0

    for i in range(50, len(candles)):
        window = candles[max(0, i - 100) : i + 1]
        price = float(candles[i]["close"])

        # call the real two-step strategy API
        sig_type = None
        try:
            analysis = strategy.analyze({"candles": window})
            signal = strategy.generate_signal(analysis)
            if signal is not None:
                sig_type = signal.signal_type
        except (AttributeError, ValueError, RuntimeError) as _exc:
            logger.debug("Suppressed exception: %s", _exc)

        # close on opposite signal
        if position != 0 and (
            (position > 0 and sig_type == SignalType.SELL) or (position < 0 and sig_type == SignalType.BUY)
        ):
            pnl = position * (price - entry_price)
            pnl -= abs(position) * price * commission
            balance += pnl
            if pnl > 0:
                wins += 1
            else:
                losses += 1
            position = 0.0
            entry_price = 0.0

        # open new position
        if position == 0 and sig_type in (SignalType.BUY, SignalType.SELL):
            size = (balance * position_pct) / price
            position = size if sig_type == SignalType.BUY else -size
            entry_price = price
            balance -= abs(position) * price * commission

        equity_curve.append(balance + position * (price - entry_price))

    # close any open position at last price
    if position != 0:
        last_price = float(candles[-1]["close"])
        balance += position * (last_price - entry_price)

    eq = np.nan_to_num(np.array(equity_curve, dtype=float), nan=0.0)
    ret = np.diff(eq) / (eq[:-1] + 1e-9)

    sharpe = float(np.mean(ret) / (np.std(ret) + 1e-9) * np.sqrt(252 * 24))
    total_return = float((eq[-1] - eq[0]) / (eq[0] + 1e-9))
    peak = np.maximum.accumulate(eq)
    max_dd = float(np.min((eq - peak) / (peak + 1e-9)))
    total_trades = wins + losses
    win_rate = wins / total_trades if total_trades > 0 else 0.0

    return BacktestResult(
        sharpe=sharpe,
        total_return=total_return,
        max_drawdown=max_dd,
        win_rate=win_rate,
        trades=total_trades,
    )


# ── LLM agent ─────────────────────────────────────────────────────────────────

#: Backend names meaning "let the gateway's chain decide". `auto` is accepted
#: because it is what an operator types.
_GATEWAY_BACKENDS: frozenset[str] = frozenset({"gateway", "auto", "chain"})


class LLMAgent:
    """
    Agentic strategy generator with iterative refinement.

    Supports Anthropic (Claude 3.5 Sonnet, default) and OpenAI (GPT-4o) backends.
    Backend is selected via LLM_BACKEND env var or the ``backend`` constructor arg.

    Parameters
    ----------
    api_key        : API key for the selected backend (falls back to env var)
    model          : Model name override (defaults to backend-specific env var)
    backend        : "anthropic" or "openai" (defaults to LLM_BACKEND env var)
    max_iterations : How many refinement loops before giving up
    target_sharpe  : Minimum acceptable Sharpe ratio
    candle_fetcher : Async callable(symbol, timeframe, count) → List[dict]
                     If None, the agent skips live backtesting.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        backend: str | None = None,
        max_iterations: int = 3,
        target_sharpe: float = 1.5,
        candle_fetcher: Any | None = None,
        enable_rag: bool = True,
        platform_context: Any | None = None,
        operator: str | None = None,
        timeout_s: float = 120.0,
    ):
        self._backend: str = (backend or _LLM_BACKEND).lower()

        # The key check stays: a missing credential is worth failing on at
        # construction, where the message can name the variable, rather than on
        # the first generation attempt. What no longer happens here is building
        # a vendor SDK client -- the request itself goes through `ai.gateway`,
        # which owns the chain, the ceiling, the guardrails and the audit
        # record. `self.model` remains the agent's declared preference and is
        # reported in its results; the chain decides what actually answers.
        if self._backend == "anthropic":
            key = api_key or _ANTHROPIC_API_KEY or ""
            if not key:
                raise ValueError(
                    "Anthropic API key required — set ANTHROPIC_API_KEY env var or pass api_key= to LLMAgent()"
                )
            self._anthropic_key = key
            self.model = model or _ANTHROPIC_MODEL
        elif self._backend == "openai":
            key = api_key or _OPENAI_API_KEY or ""
            if not key:
                raise ValueError("OpenAI API key required — set OPENAI_API_KEY env var or pass api_key= to LLMAgent()")
            self._anthropic_key = None  # type: ignore[assignment]
            self.model = model or _OPENAI_MODEL
        elif self._backend in _GATEWAY_BACKENDS:
            # The chain decides. Requiring an Anthropic or OpenAI key here made
            # every deployment whose models are Ollama, Google or any of the
            # OpenAI-compatible vendors unable to construct an agent at all —
            # while every call it would have made already went through the
            # gateway, which knows about all of them. No key is held here.
            self._backend = "gateway"
            self._anthropic_key = None  # type: ignore[assignment]
            self.model = model or "chain"
        else:
            raise ValueError(f"Unknown LLM backend '{self._backend}' — use 'anthropic', 'openai' or 'gateway'")

        # Machine-initiated generation is billed and audited under its own
        # identity: a strategy-search loop must not exhaust a person's ceiling.
        # A conversation, by contrast, is a person's spend: the chat routes pass
        # the authenticated subject so their own ceiling and audit trail apply.
        self.operator = operator or "strategy-agent"
        self.timeout_s = float(timeout_s)
        #: Per-model cap while another model in the chain can still answer
        #: (`ModelRequest.leg_timeout_s`). None: one deadline for the turn.
        self.leg_timeout_s: float | None = None
        #: Callable(question) -> str. The platform reference handed to the model
        #: with every chat turn (ai/assistant/knowledge.py). None keeps the
        #: agent's prior behaviour for callers that never asked for it.
        self._platform_context = platform_context
        #: The gateway's last ModelResponse — which vendor/model served.
        self.last_response: Any | None = None
        #: Running totals across every model call this agent made — a strategy
        #: generation is up to `max_iterations` calls, and `last_response` only
        #: holds the last one. Read by the generate-strategy audit entry
        #: (§A23), so "what did this request cost" has one answer. Cached
        #: answers cost nothing and are not counted as spend.
        self.spent_usd: float = 0.0
        self.model_calls: int = 0
        #: The reason the last chat turn failed, or None when a model answered.
        self.last_error: str | None = None

        self.max_iterations = max_iterations
        self.target_sharpe = target_sharpe
        self.candle_fetcher = candle_fetcher
        # The system prompt is pinned outside the bound; the bound keeps the
        # last _CHAT_MAX_HISTORY_TURNS user+assistant pairs.
        self._history = _PinnedHistory(max_messages=_CHAT_MAX_HISTORY_TURNS * 2)
        self._enable_rag = enable_rag
        self._vector_store = None  # lazy-initialised on first chat call

    # ── public ────────────────────────────────────────────────────────────────

    async def generate_strategy(
        self,
        prompt: str,
        symbol: str = "XAU_USD",
        timeframe: str = "H1",
        candle_count: int = 500,
    ) -> AgentResult:
        """
        Generate, compile, backtest, and optionally refine a strategy.

        Parameters
        ----------
        prompt       : Natural-language description of the desired strategy.
        symbol       : OANDA instrument to backtest on.
        timeframe    : Candle timeframe (H1, M15, D, …).
        candle_count : Number of historical candles to use.
        """
        logger.info("LLM agent starting — prompt: %s", prompt[:80])

        # fetch candles once
        candles: list[dict] = []
        if self.candle_fetcher:
            try:
                candles = await self.candle_fetcher(symbol, timeframe, candle_count)
                logger.info("Fetched %d candles for %s %s", len(candles), symbol, timeframe)
            except (OSError, ValueError, RuntimeError, AttributeError) as exc:
                logger.warning("Candle fetch failed: %s — backtesting disabled", exc)

        # reset conversation — preserve the bounded deque (clear+append). Do NOT
        # reassign to a plain list: that drops the maxlen overflow protection
        # and lets history grow unbounded across reflection iterations.
        self._history.clear()
        self._history.append({"role": "system", "content": _SYSTEM_PROMPT})
        self._history.append({"role": "user", "content": prompt})

        best_result: AgentResult | None = None
        last_compile_error: str | None = None

        for iteration in range(1, self.max_iterations + 1):
            logger.info("Iteration %d/%d", iteration, self.max_iterations)

            # ── call LLM ─────────────────────────────────────────────────────
            code, llm_error = await self._call_llm()
            if llm_error:
                return self._attribute(
                    AgentResult(
                        success=False,
                        strategy_code="",
                        strategy_name="GeneratedStrategy",
                        backtest=None,
                        iterations=iteration,
                        conversation=list(self._history),
                        error=llm_error,
                    )
                )

            # ── compile ───────────────────────────────────────────────────────
            instance, compile_error = _compile_strategy(code)
            if instance is None and compile_error in {_EXEC_DISABLED, _VALIDATED_NOT_LOADED}:
                # The execution gate is shut (the default) and stays shut.
                # What CAN still be checked without running anything is
                # checked, and a strategy that passes is returned for review —
                # labelled as unexecuted and unbacktested, never presented as
                # tested. Before this, the gate's refusal was fed back to the
                # model as a "compile error" three times and the user got no
                # strategy at all.
                static_error = _static_check_strategy(code)
                if static_error:
                    last_compile_error = static_error
                    logger.warning("Static check failed (iter %d): %s", iteration, static_error)
                    self._history.append(
                        {
                            "role": "user",
                            "content": f"Your code had a compile error:\n{static_error}\n\nFix it and output only the corrected code.",
                        }
                    )
                    continue
                return self._attribute(
                    AgentResult(
                        success=True,
                        strategy_code=code,
                        strategy_name="GeneratedStrategy",
                        backtest=None,
                        iterations=iteration,
                        conversation=list(self._history),
                        execution="static_only",
                        notice=(
                            "Checked without running it: it parses, passes the sandbox import/call screen and "
                            "defines GeneratedStrategy(BaseStrategy) with analyze() and generate_signal(). It was "
                            "NOT executed or backtested, because running model-written code on this server is off "
                            "(LLM_CODE_EXECUTION_ENABLED=false). Review it before deploying; deployment validates "
                            "it again."
                            if compile_error == _EXEC_DISABLED
                            else (
                                "Validated without loading it here: it parses, passes the sandbox screens, and "
                                "instantiated cleanly inside the bounded sandbox. No strategy object was created "
                                "in this process, because that would execute model-written Python in the trading "
                                "server. Review it before deploying; deployment runs it through the dry run."
                            )
                        ),
                    )
                )
            if compile_error:
                last_compile_error = compile_error
                logger.warning("Compile error (iter %d): %s", iteration, compile_error)
                self._history.append(
                    {
                        "role": "user",
                        "content": f"Your code had a compile error:\n{compile_error}\n\nFix it and output only the corrected code.",
                    }
                )
                continue

            # ── backtest ──────────────────────────────────────────────────────
            if candles:
                bt = _run_backtest(instance, candles)
                logger.info("Backtest iter %d: %s", iteration, bt.summary())
            else:
                # no candles — accept the code as-is
                bt = None

            result = AgentResult(
                success=bt is None or (bt.error is None and bt.sharpe >= self.target_sharpe),
                strategy_code=code,
                strategy_name="GeneratedStrategy",
                backtest=bt,
                iterations=iteration,
                conversation=list(self._history),
            )

            # track best so far
            if best_result is None or (bt and best_result.backtest and bt.sharpe > best_result.backtest.sharpe):
                best_result = result

            if result.success:
                logger.info("Target Sharpe reached on iteration %d", iteration)
                return self._attribute(result)

            # ── reflect and retry ─────────────────────────────────────────────
            if iteration < self.max_iterations:
                reflect_msg = _REFLECT_PROMPT.format(
                    result_summary=bt.summary() if bt else "No backtest data",
                    target_sharpe=self.target_sharpe,
                    achieved_sharpe=bt.sharpe if bt else 0.0,
                )
                self._history.append({"role": "user", "content": reflect_msg})

        # return best attempt even if target not met
        if best_result:
            best_result.success = False
            sharpe = best_result.backtest.sharpe if best_result.backtest else 0.0
            best_result.notice = (
                f"Best of {self.max_iterations} attempts shown: its backtest Sharpe ({sharpe:.2f}) did not reach "
                f"the target ({self.target_sharpe:.2f}). The code is valid; treat it as a starting point."
            )
            return self._attribute(best_result)

        return self._attribute(
            AgentResult(
                success=False,
                strategy_code="",
                strategy_name="GeneratedStrategy",
                backtest=None,
                iterations=self.max_iterations,
                error=(
                    "All iterations exhausted without valid strategy"
                    + (f" — last problem: {last_compile_error[:400]}" if last_compile_error else "")
                ),
            )
        )

    def _attribute(self, result: AgentResult) -> AgentResult:
        """Stamp the result with the vendor/model that actually answered last."""
        response = self.last_response
        if response is not None:
            result.served_by = getattr(response, "provider", None)
            result.served_model = getattr(response, "model", None)
        return result

    async def chat(
        self,
        message: str,
        images: tuple[Any, ...] = (),
        *,
        extra_context: str = "",
        scratch: tuple[dict[str, str], ...] | list[dict[str, str]] = (),
        persist: bool = True,
    ) -> str:
        """
        Free-form chat for the AI Assistant conversational interface (maintains conversation history).

        Uses a dedicated AI Assistant system prompt (not the strategy engineer
        prompt). Injects RAG context and live market snapshot before
        each call.  Trims history to _CHAT_MAX_HISTORY_TURNS to stay within
        the model's context window.
        """
        # Initialise with the AI Assistant system prompt (not strategy prompt)
        if not self._history:
            self._history.append({"role": "system", "content": _CHAT_SYSTEM_PROMPT})
        elif self._history[0].get("content") == _SYSTEM_PROMPT:
            # Upgrade old sessions that were seeded with the strategy prompt
            # Replace in-place: rotate out old system msg, prepend new one
            self._history[0] = {"role": "system", "content": _CHAT_SYSTEM_PROMPT}
        # No manual trim needed — _PinnedHistory evicts the oldest exchange and
        # never the system prompt.

        # ── Live market context injection ─────────────────────────────────────
        live_context = self._build_live_context()

        # ── RAG context injection ─────────────────────────────────────────────
        rag_context = await self._fetch_rag_context()

        # ── Platform self-knowledge ───────────────────────────────────────────
        # What the platform is, its pages, its live model routing — so the
        # model can answer questions about the app it is running inside rather
        # than inventing one. Ephemeral like the snapshot: the routing can
        # change between turns, and a stale copy in history would contradict
        # the fresh one.
        platform_context = self._platform_context_for(message)
        # The rules open every brief byte-for-byte; sent right after the system
        # prompt, ahead of the growing history, they extend the prefix a local
        # model's KV cache can reuse (see `_split_static_rules`).
        static_rules, platform_context = self._split_static_rules(platform_context)

        # Build ephemeral system additions (not persisted in history)
        ephemeral_parts: list[str] = []
        if platform_context:
            ephemeral_parts.append(platform_context)
        if live_context:
            ephemeral_parts.append(live_context)
        if rag_context:
            ephemeral_parts.append(rag_context)
        # Per-turn instructions from the caller — the chat tool protocol
        # (`ai/assistant/agentic.py`). Ephemeral like the rest: an instruction
        # kept in history would be re-sent, stale, on every later turn.
        if extra_context:
            ephemeral_parts.append(extra_context)

        # What history keeps of an image turn: that there WAS an image. The
        # bytes are not stored — a later turn re-sending them would cost vision
        # tokens on every message, and the platform promises frames are not kept.
        remembered = message if not images else f"{message}\n[attached {len(images)} image(s)]"

        if ephemeral_parts or static_rules or images or scratch or not persist:
            messages_with_context = self._history_with_rules(static_rules)
            if ephemeral_parts:
                messages_with_context.append({"role": "system", "content": "\n\n".join(ephemeral_parts)})
            messages_with_context.append({"role": "user", "content": message})
            # Intermediate steps of a tool-using turn: the model's tool call and
            # the fenced result. Sent, never persisted — history keeps what the
            # user asked and the answer they got (`remember_exchange`).
            messages_with_context.extend(dict(m) for m in scratch)
            if images:
                response_text, error = await self._call_llm_with_messages(messages_with_context, images=images)
            else:
                response_text, error = await self._call_llm_with_messages(messages_with_context)
            if not error and persist:
                # Persist the exchange without the ephemeral context
                self._history.append({"role": "user", "content": remembered})
                self._history.append({"role": "assistant", "content": response_text})
        else:
            self._history.append({"role": "user", "content": message})
            # _call_llm() calls _call_gateway(update_history=True), which owns
            # the assistant append. Appending it again here duplicated every
            # plain no-context answer in history.
            response_text, error = await self._call_llm()

        # Recorded so a caller can tell a model's answer from this method's own
        # apology sentence without parsing it.
        self.last_error = error
        if error:
            return f"I'm unable to respond right now: {error}"
        return response_text

    def remember_exchange(self, message: str, answer: str, *, images: int = 0) -> None:
        """Persist one finished turn: what the user asked, and the final answer.

        A tool-using turn calls the model with `persist=False` while it works,
        so the tool calls and fenced results never enter history; this records
        the turn once it is answered, in the same shape `chat` records one.
        """
        if not self._history:
            self._history.append({"role": "system", "content": _CHAT_SYSTEM_PROMPT})
        remembered = message if not images else f"{message}\n[attached {images} image(s)]"
        self._history.append({"role": "user", "content": remembered})
        self._history.append({"role": "assistant", "content": answer})

    async def stream_chat(
        self,
        message: str,
        images: tuple[Any, ...] = (),
        *,
        extra_context: str = "",
        scratch: tuple[dict[str, str], ...] | list[dict[str, str]] = (),
        persist: bool = True,
        timeout_s: float | None = None,
    ):
        """Stream one chat turn through the same gateway controls as chat.

        Context construction and history semantics intentionally mirror chat.
        The only difference is delivery: text is yielded as the gateway releases
        guardrail-safe chunks. persist=False is used by the tool planner so its
        scaffolding never enters conversation history.
        """
        if not self._history:
            self._history.append({"role": "system", "content": _CHAT_SYSTEM_PROMPT})
        elif self._history[0].get("content") == _SYSTEM_PROMPT:
            self._history[0] = {"role": "system", "content": _CHAT_SYSTEM_PROMPT}

        live_context = self._build_live_context()
        rag_context = await self._fetch_rag_context()
        platform_context = self._platform_context_for(message)
        static_rules, platform_context = self._split_static_rules(platform_context)

        ephemeral_parts: list[str] = []
        if platform_context:
            ephemeral_parts.append(platform_context)
        if live_context:
            ephemeral_parts.append(live_context)
        if rag_context:
            ephemeral_parts.append(rag_context)
        if extra_context:
            ephemeral_parts.append(extra_context)

        messages = self._history_with_rules(static_rules)
        if ephemeral_parts:
            messages.append({"role": "system", "content": "\n\n".join(ephemeral_parts)})
        messages.append({"role": "user", "content": message})
        messages.extend(dict(m) for m in scratch)

        remembered = message if not images else f"{message}\n[attached {len(images)} image(s)]"
        parts: list[str] = []
        role = "vision" if images else "reasoning"
        async for piece in self._stream_gateway(
            messages,
            role=role,
            images=images,
            timeout_s=timeout_s,
        ):
            parts.append(piece)
            yield piece

        if self.last_error:
            return
        answer = "".join(parts)
        if persist:
            self._history.append({"role": "user", "content": remembered})
            self._history.append({"role": "assistant", "content": answer})

    @staticmethod
    def _split_static_rules(platform_context: str) -> tuple[str, str]:
        """(rules, rest): the brief's fixed opening, separated from what varies per question.

        Every brief opens with ``ai.assistant.knowledge.rules_block()`` verbatim.
        A model's KV cache is reused only for a byte-identical PREFIX, and the
        history grows between the system prompt and the per-question reference,
        so the reference being after the history made every turn re-evaluate it.
        Anything that does not start with the rules is returned unsplit.
        """
        if not platform_context:
            return "", ""
        try:
            from ai.assistant.knowledge import rules_block

            rules = rules_block()
        except Exception:
            return "", platform_context
        if platform_context.startswith(rules):
            return rules, platform_context[len(rules) :].lstrip("\n")
        return "", platform_context

    def _history_with_rules(self, static_rules: str) -> list[dict[str, str]]:
        """The history with the static rules directly after the pinned system prompt."""
        history = [*list(self._history)]
        if static_rules and history and history[0].get("role") == "system":
            history.insert(1, {"role": "system", "content": static_rules})
        elif static_rules:
            history.insert(0, {"role": "system", "content": static_rules})
        return history

    def _platform_context_for(self, message: str) -> str:
        """The platform reference for this question, or "" — never raises."""
        if self._platform_context is None:
            return ""
        try:
            return str(self._platform_context(message) or "")
        except Exception as exc:  # grounding is valuable, never load-bearing for a reply
            logger.warning("LLM agent: platform context unavailable (%s); answering without it", exc)
            return ""

    def _build_live_context(self) -> str:
        """
        Build a brief live market snapshot for injection into the system context.

        Pulls current prices from the paper broker / price engine if available.
        Returns an empty string when no live data is accessible.
        """
        try:
            from core.app_state import app_state

            broker = getattr(app_state, "broker", None)
            if broker is None:
                return ""

            market_prices = getattr(broker, "market_prices", {})
            if not market_prices:
                return ""

            lines = ["## Live Market Snapshot"]
            for sym, price in list(market_prices.items())[:6]:
                lines.append(f"- {sym}: {price}")

            # Add InferenceEngine last signal if available
            try:
                engine = getattr(app_state, "inference_engine", None)
                if engine is not None:
                    h = engine.health()
                    lines.append(
                        f"\nML Engine: model={h.get('model_version', '?')} "
                        f"predictions={h.get('predict_count', 0)} "
                        f"fallbacks={h.get('fallback_count', 0)}"
                    )
            except (AttributeError, RuntimeError) as _exc:
                logger.debug("Suppressed exception: %s", _exc)

            return "\n".join(lines)
        except (OSError, ValueError, AttributeError, RuntimeError):
            return ""

    async def _fetch_rag_context(self) -> str:
        """
        Retrieve similar historical regimes from the vector store.

        Returns a formatted string for injection into the system prompt, or
        an empty string if the vector store is unavailable or empty.
        """
        if not self._enable_rag:
            return ""

        try:
            # Lazy-init vector store
            if self._vector_store is None:
                from research.vector_store import MarketVectorStore

                persist_dir = os.getenv("VECTORDB_DIR", "data/vectordb")
                self._vector_store = MarketVectorStore(persist_dir=persist_dir)  # type: ignore[assignment]

            # Load recent candles for context
            candles: list[dict] = []
            if self.candle_fetcher:
                try:
                    candles = await self.candle_fetcher("XAU_USD", "H1", 60)
                except (OSError, ValueError, RuntimeError) as _exc:
                    logger.debug("Suppressed exception: %s", _exc)

            if not candles:
                # Try loading from local CSV as fallback
                candles = _load_recent_candles_from_csv()

            if not candles:
                return ""

            rag_text = self._vector_store.rag_context_for_llm(candles, top_k=3)  # type: ignore[attr-defined]
            if "No similar" in rag_text:
                return ""

            return (
                "## Market Context (RAG — similar historical setups)\n"
                + rag_text
                + "\n\nUse this historical context when answering questions about "
                "current market conditions or trade decisions."
            )

        except (OSError, ValueError, RuntimeError) as exc:
            logger.debug("RAG context fetch failed (non-fatal): %s", exc)
            return ""

    # ── internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _strip_fences(content: str) -> str:
        """Remove accidental markdown code fences from LLM output."""
        if content.startswith("```"):
            lines = content.splitlines()
            content = "\n".join(ln for ln in lines if not ln.startswith("```")).strip()
        return content

    async def _call_llm_with_messages(
        self, messages: list[dict[str, str]], images: tuple[Any, ...] = ()
    ) -> tuple[str, str | None]:
        """Call the model with an explicit message list (used for context injection).

        With images the request goes to the `vision` role, whose chain holds
        the models that can see; without, to `reasoning` as before.
        """
        if images:
            return await self._call_gateway(messages, update_history=False, role="vision", images=images)
        return await self._call_gateway(messages, update_history=False)

    async def _call_llm(self) -> tuple[str, str | None]:
        """Call the model using the current conversation history."""
        return await self._call_gateway(self._history, update_history=True)  # type: ignore[arg-type]

    @staticmethod
    def _flatten(messages: list[dict[str, str]]) -> str:
        """One prompt from a message list.

        The gateway speaks in prompts because that is the one shape every vendor
        agrees on; each adapter re-wraps it in its own message envelope. Roles
        are preserved as labels rather than dropped, so a system instruction
        stays distinguishable from what the user asked.
        """
        parts: list[str] = []
        for message in messages:
            role = (message.get("role") or "user").strip()
            content = (message.get("content") or "").strip()
            if not content:
                continue
            parts.append(content if role == "user" else f"[{role}]\n{content}")
        return "\n\n".join(parts)

    async def _stream_gateway(
        self,
        messages: list[dict[str, str]],
        *,
        role: str = "reasoning",
        images: tuple[Any, ...] = (),
        timeout_s: float | None = None,
    ):
        """Bridge the synchronous controlled gateway stream onto asyncio.

        HTTP adapters are synchronous today. They run in one worker thread while
        chunks cross an asyncio queue, so the event loop and UI are not blocked.
        Cancellation stops accepting chunks and closes the generator at its next
        yield boundary. A synchronous read already in progress is bounded by the
        gateway request-wide deadline.
        """
        import asyncio
        import threading

        from ai.gateway.adapters import build_providers
        from ai.gateway.client import (
            BudgetExceeded,
            GatewayClient,
            ModelRequest,
            NoProviderAvailable,
            ProviderError,
        )
        from ai.guardrails.output import GuardrailViolation

        prompt = self._flatten(messages)
        self.last_error = None
        self.last_response = None
        if not prompt.strip():
            self.last_error = "LLM call failed: no prompt content"
            return

        providers = build_providers()
        if not providers:
            self.last_error = "No LLM vendor is configured"
            return

        try:
            request = ModelRequest(
                role=role,
                prompt=prompt,
                timeout_s=max(0.001, float(timeout_s if timeout_s is not None else self.timeout_s)),
                images=tuple(images),
                leg_timeout_s=self.leg_timeout_s,
            )
        except ValueError as exc:
            self.last_error = f"LLM call refused: {exc}"
            return

        client = GatewayClient(providers)
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        cancelled = threading.Event()
        completed: dict[str, Any] = {}

        def on_complete(response: Any) -> None:
            completed["response"] = response

        def worker() -> None:
            stream = None
            try:
                stream = client.stream_sync(request, operator=self.operator, on_complete=on_complete)
                for piece in stream:
                    if cancelled.is_set():
                        break
                    loop.call_soon_threadsafe(queue.put_nowait, ("piece", piece))
            except Exception as exc:
                loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
            finally:
                if cancelled.is_set() and stream is not None:
                    with contextlib.suppress(Exception):
                        stream.close()  # type: ignore[attr-defined]
                loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

        waiter = asyncio.create_task(asyncio.to_thread(worker), name="llm-stream")
        normal_finish = False
        try:
            while True:
                kind, payload = await queue.get()
                if kind == "piece":
                    if payload:
                        yield str(payload)
                    continue
                if kind == "error":
                    exc = payload  # type: ignore[misc]
                    if isinstance(exc, GuardrailViolation):
                        self.last_error = f"Guardrail refused the prompt: {exc}"
                    elif isinstance(exc, BudgetExceeded):
                        self.last_error = f"Model budget exhausted: {exc}"
                    elif isinstance(exc, ProviderError):
                        self.last_error = f"LLM call failed: {exc.reason}"
                    elif isinstance(exc, NoProviderAvailable):
                        self.last_error = f"No LLM vendor answered: {exc}"
                    else:
                        self.last_error = f"LLM call failed: {type(exc).__name__}"
                    continue
                if kind == "done":
                    normal_finish = True
                    break
        finally:
            if not normal_finish:
                cancelled.set()
                waiter.cancel()
            else:
                with contextlib.suppress(asyncio.CancelledError):
                    await waiter

        response = completed.get("response")
        if response is not None and not self.last_error:
            self.last_response = response
            self.model_calls += 1
            if not getattr(response, "cached", False):
                self.spent_usd += max(0.0, float(getattr(response, "cost_usd", 0.0) or 0.0))

    async def _call_gateway(
        self,
        messages: list[dict[str, str]],
        *,
        update_history: bool,
        role: str = "reasoning",
        images: tuple[Any, ...] = (),
    ) -> tuple[str, str | None]:
        """Call the model through `ai.gateway`, preserving this agent's contract.

        This replaced `_call_anthropic` and `_call_openai`, which posted to
        api.anthropic.com and called the `openai` SDK inline, each with its own
        retry loop. Those loops retried the SAME vendor with backoff -- the one
        thing that does not help when that vendor is what is down -- and neither
        had a spend ceiling, an audit record, or an input guardrail. The agent
        generates trading strategies from operator text, so it is precisely the
        caller those controls exist for.

        The return contract is unchanged: `(content, None)` on success and
        `("", reason)` on failure, so every caller and the strategy-generation
        flow above it work exactly as before.
        """
        import asyncio

        from ai.gateway.adapters import build_providers
        from ai.gateway.client import (
            BudgetExceeded,
            GatewayClient,
            ModelRequest,
            NoProviderAvailable,
            ProviderError,
        )
        from ai.guardrails.output import GuardrailViolation

        prompt = self._flatten(messages)
        if not prompt.strip():
            return "", "LLM call failed: no prompt content"

        providers = build_providers()
        if not providers:
            return "", "No LLM vendor is configured"

        client = GatewayClient(providers)
        try:
            request = ModelRequest(
                role=role,
                prompt=prompt,
                timeout_s=self.timeout_s,
                images=tuple(images),
                leg_timeout_s=self.leg_timeout_s,
            )
        except ValueError as exc:
            return "", f"LLM call refused: {exc}"
        try:
            response = await asyncio.to_thread(client.call_sync, request, operator=self.operator)
        except GuardrailViolation as exc:
            # An answer, not an outage: never retried on a second vendor.
            return "", f"Guardrail refused the prompt: {exc}"
        except BudgetExceeded as exc:
            return "", f"Model budget exhausted: {exc}"
        except ProviderError as exc:
            return "", f"LLM call failed: {exc.reason}"
        except NoProviderAvailable as exc:
            return "", f"No LLM vendor answered: {exc}"
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            return "", f"LLM call failed: {exc}"

        # Kept so a caller can say WHICH model answered — the chain decides,
        # and an answer whose author is unknown cannot be judged.
        self.last_response = response
        self.model_calls += 1
        if not getattr(response, "cached", False):
            self.spent_usd += max(0.0, float(getattr(response, "cost_usd", 0.0) or 0.0))
        content = self._strip_fences(response.text.strip())
        if update_history:
            self._history.append({"role": "assistant", "content": content})
        return content, None


# ── convenience factory ───────────────────────────────────────────────────────


def make_chat_agent(*, operator: str) -> LLMAgent:
    """The chat agent every AI chat route uses: chain-routed, grounded, billed to the person.

    `backend="gateway"` lets the chain AI Core edits decide which model answers
    (hosted or local, with fall-through); `platform_context` hands the model the
    platform reference on every turn (`ai.assistant.knowledge.platform_brief`);
    `operator` charges the turn to the person, not to the strategy agent. The
    timeout sits just inside the route's own (`CHAT_TIMEOUT_S`), so the gateway
    gives up before the route does and the reply can say so.
    """
    from ai.assistant.knowledge import chat_brief
    from ai.assistant.service import chat_leg_timeout_s, chat_timeout_s

    agent = LLMAgent(
        backend="gateway",
        platform_context=chat_brief,
        operator=operator,
        timeout_s=max(10.0, chat_timeout_s() - 5.0),
    )
    # A slow local model hands the turn to the next one (owner, 2026-12-07).
    agent.leg_timeout_s = chat_leg_timeout_s()
    return agent


def create_agent(
    candle_source=None,
    api_key: str | None = None,
    model: str | None = None,
    backend: str | None = None,
    # Backwards-compat alias — remove after all call sites are updated.
    oanda_stream=None,
    **kwargs,
) -> LLMAgent:
    """
    Create an LLMAgent with an optional historical candle source.

    Parameters
    ----------
    candle_source : Any object with a ``get_candles(symbol, timeframe, count)``
                    coroutine.  Typically an ``OANDAStream`` execution broker
                    used for historical warm-up data only.
                    Live price ticks come from ``data_feed.NuclearStreamer``.
    api_key       : API key for the selected backend (falls back to env var).
    model         : Model name override (defaults to backend-specific env var).
    backend       : "anthropic" (default) or "openai" — overrides LLM_BACKEND env var.
    oanda_stream  : Deprecated alias for ``candle_source``.

    Example
    -------
        from brokers.oanda_stream import OANDAStream
        broker = OANDAStream(api_key=..., account_id=..., instruments=["XAU_USD"])
        await broker.__aenter__()
        await broker.connect()

        agent = create_agent(candle_source=broker)
        result = await agent.generate_strategy(
            "Create a mean-reversion strategy on XAUUSD using Bollinger Bands"
        )
    """
    _log = logging.getLogger(__name__)

    # Resolve deprecated alias.
    if candle_source is None and oanda_stream is not None:
        _log.warning("create_agent: 'oanda_stream' parameter is deprecated — use 'candle_source' instead.")
        candle_source = oanda_stream

    candle_fetcher = None
    if candle_source is not None:

        async def _fetcher(symbol: str, timeframe: str, count: int) -> list[dict]:
            return await candle_source.get_candles(symbol, timeframe, count)

        candle_fetcher = _fetcher

    return LLMAgent(
        api_key=api_key,
        model=model,
        backend=backend,
        candle_fetcher=candle_fetcher,
        **kwargs,
    )
