# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/live_trading_gate.py
=========================
Production live trading gate — single authoritative check before any live order.

Gate checks (all must pass)
---------------------------
1. Kill-switch       — KillSwitch.is_active() must be False
2. Paper clock       — 30-day OANDA paper run must be complete
3. OOS accuracy      — advanced_oos_meta.json accuracy >= 0.60, p-value < 0.05
4. Sharpe SE         — verified N >= 600 realized, cost-adjusted trades
5. Model evidence    — active artifact, serving pointer and trades reconcile
6. Feature flag      — FEATURE_LIVE_TRADING=true must be set

Any failing check blocks the order and fires a Sentry alert.
All checks degrade gracefully — if a component is unavailable the gate
defaults to BLOCKED (fail-safe).

Usage
-----
    from core.live_trading_gate import LiveTradingGate, get_gate

    gate = get_gate()
    result = gate.check()
    if not result.allowed:
        raise OrderBlockedError(result.reason)

    # Or as a decorator:
    @gate.require_open
    def place_live_order(symbol, units):
        ...

Environment variables
---------------------
FEATURE_LIVE_TRADING=true   — master switch (default: false)
LIVE_GATE_OOS_MIN_ACC=0.60  — minimum OOS accuracy (default: 0.60)
LIVE_GATE_OOS_MAX_PVAL=0.05 — maximum OOS p-value (default: 0.05)
LIVE_GATE_MIN_TRADES=600    — minimum pooled trades for Sharpe gate (default: 600)
LIVE_GATE_PAPER_DAYS=30     — minimum paper trading days (default: 30)
"""

from __future__ import annotations

import functools
import json
import math
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")

logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent

# ── Module-level lazy imports (patchable in tests) ────────────────────────────
# kill_switch and get_clock are imported at module level so unit tests can
# patch ``core.live_trading_gate.kill_switch`` and
# ``core.live_trading_gate.get_clock`` without entering the method body.
try:
    from kill_switch import kill_switch
except Exception:  # pragma: no cover
    kill_switch = None  # type: ignore[assignment]

try:
    from brokers.oanda_paper_clock import get_clock
except Exception:  # pragma: no cover
    get_clock = None  # type: ignore[assignment]

# ── Gate thresholds (overridable via env) ─────────────────────────────────────
_LIVE_TRADING_ENABLED = os.getenv("FEATURE_LIVE_TRADING", "false").lower() == "true"
_OOS_MIN_ACC = float(os.getenv("LIVE_GATE_OOS_MIN_ACC", "0.60"))
_OOS_MAX_PVAL = float(os.getenv("LIVE_GATE_OOS_MAX_PVAL", "0.05"))
_MIN_TRADES = int(os.getenv("LIVE_GATE_MIN_TRADES", "600"))
_PAPER_DAYS = int(os.getenv("LIVE_GATE_PAPER_DAYS", "30"))
#: Minimum OOS observations before an accuracy/p-value pair means anything.
#: Chosen as the point below which a binomial p-value cannot reach 0.05 at
#: all: with fewer than ~30 observations even a perfect record is not
#: significant at that level. Configurable, because a venue with a genuine
#: reason may differ — but the default must not admit an empty sample.
_MIN_OOS_BARS = int(os.getenv("LIVE_GATE_MIN_OOS_BARS", "30"))


def validate_trading_mode_config() -> tuple[bool, list[str]]:
    """Detect contradictory trading-mode configuration ('paper vs live' traps).

    Live trading is governed by several independent env vars that can disagree:
      FEATURE_LIVE_TRADING  — master live switch (default false)
      BROKER_TYPE           — paper | oanda | ibkr (default paper)
      APP_ENV / ENVIRONMENT — development | staging | production
      OANDA_PRACTICE        — demo (true) vs real-money (false) OANDA account

    Returns ``(is_consistent, issues)``. Only contradictions that could lead to
    *unintended live routing* are blocking; safe-but-noteworthy states are
    returned as advisory issues prefixed with 'NOTE:' and do NOT flip
    is_consistent to False. Used both at startup (logged loudly) and by the
    live gate, which fails CLOSED on any blocking inconsistency.
    """
    live = os.getenv("FEATURE_LIVE_TRADING", "false").lower() == "true"
    broker = os.getenv("BROKER_TYPE", "paper").lower()
    app_env = os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "development")).lower()
    practice_raw = os.getenv("OANDA_PRACTICE", "").strip().lower()
    environment_raw = os.getenv("OANDA_ENVIRONMENT", "").strip().lower()
    trading_mode = os.getenv("TRADING_MODE", "").strip().lower()

    blocking: list[str] = []
    advisory: list[str] = []

    if practice_raw and practice_raw not in {"true", "false", "1", "0", "yes", "no", "on", "off"}:
        blocking.append(f"OANDA_PRACTICE={practice_raw!r} is not a recognised boolean")
    if environment_raw and environment_raw not in {"practice", "live"}:
        blocking.append(f"OANDA_ENVIRONMENT={environment_raw!r} must be 'practice' or 'live'")

    practice_from_bool = practice_raw in {"true", "1", "yes", "on"} if practice_raw else True
    venue_from_bool = "practice" if practice_from_bool else "live"
    venue = environment_raw or venue_from_bool

    if practice_raw and environment_raw and venue_from_bool != environment_raw:
        blocking.append(
            f"OANDA_PRACTICE={practice_raw!r} and OANDA_ENVIRONMENT={environment_raw!r} name different venues"
        )

    # Dangerous / incoherent for live routing → block.
    if live and broker in ("paper", ""):
        blocking.append("FEATURE_LIVE_TRADING=true but BROKER_TYPE=paper — live intent with a paper broker")
    if live and app_env not in ("production", "prod", "live"):
        blocking.append(f"FEATURE_LIVE_TRADING=true while APP_ENV={app_env!r} (expected 'production')")
    if live and trading_mode != "live":
        blocking.append(
            f"FEATURE_LIVE_TRADING=true but TRADING_MODE={trading_mode or 'unset'!r}; both controls must explicitly say live"
        )
    if live and broker == "oanda" and venue != "live":
        blocking.append("FEATURE_LIVE_TRADING=true with BROKER_TYPE=oanda but the resolved OANDA venue is not live")

    # Safe but worth surfacing loudly → advisory.
    if not live and broker == "oanda" and venue == "live":
        advisory.append(
            "NOTE: OANDA is configured for the real-money venue while FEATURE_LIVE_TRADING is off — "
            "the broker is staged one explicit live switch away from capital"
        )
    if not live and trading_mode == "live":
        advisory.append("NOTE: TRADING_MODE=live while FEATURE_LIVE_TRADING=false — the master gate remains closed")

    return (len(blocking) == 0), (blocking + advisory)



def _as_gate_flag(value: Any, *, field: str, source: str) -> tuple[bool | None, str]:
    """Read a `gate_passed`-style flag, refusing anything that is not a bool.

    `bool(...)` on a JSON value is the whole defect: `bool("false")` and
    `bool("no")` are **True**, so a report that recorded a FAILURE as the string
    "false" certified the Sharpe gate. Measured 2026-11-14 across all three
    fallback paths — authoritative, extended backtest, and the primary
    `sharpe_gate` block all passed with `gate_passed: "false"` and with
    `gate_passed: "no"`.

    Returns `(flag, reason)` where `flag is None` means the value was not
    readable as a boolean and the caller must refuse.
    """
    if isinstance(value, bool):
        return value, ""
    if isinstance(value, str):
        folded = value.strip().lower()
        if folded in ("true", "yes", "1"):
            return True, ""
        if folded in ("false", "no", "0"):
            return False, ""
    elif isinstance(value, int) and value in (0, 1):
        return bool(value), ""
    return None, (
        f"{source} recorded {field}={value!r} ({type(value).__name__}), which is not a "
        "boolean; a flag that cannot be read as pass or fail is not a pass"
    )


@dataclass
class GateResult:
    """Result of a live trading gate check."""

    allowed: bool
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)
    reason: str = ""
    checked_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "checked_at": self.checked_at,
            "checks": self.checks,
        }


class LiveTradingGate:
    """
    Single authoritative gate for live order placement.

    All five checks must pass. Any failure blocks the order and
    fires the appropriate Sentry alert.
    """

    # ── Individual checks ─────────────────────────────────────────────────────

    def _check_kill_switch(self) -> tuple[bool, str]:
        """Check 1: Kill-switch must be inactive."""
        import sys

        try:
            # When sys.modules["kill_switch"] is explicitly set to None (e.g.
            # in tests simulating a missing dependency), treat as unavailable.
            if "kill_switch" in sys.modules and sys.modules["kill_switch"] is None:
                return False, "Kill-switch module unavailable"

            # Read the running singleton, including its memory-only halt.
            # A fresh instance only restores disk state; failed propagation
            # must never turn an active emergency stop into an approval.
            ks = kill_switch
            if ks is None:
                return False, "Kill-switch module unavailable"
            if ks.is_active():
                return False, f"Kill-switch is ACTIVE: {ks.reason}"
            return True, "Kill-switch inactive"
        except Exception as exc:
            logger.debug("Kill-switch check failed: %s", exc)
            return False, f"Kill-switch check unavailable: {exc}"

    def _check_paper_clock(self) -> tuple[bool, str]:
        """Check 2: 30-day paper trading clock must be complete."""
        try:
            if get_clock is None:
                return False, "Paper clock module unavailable"
            clock = get_clock()
            status = clock.status()
            if status.get("unmeasured"):
                reason = status.get("refusal_reason", "qualification state is unavailable")
                return False, f"Paper clock unavailable: {reason}"
            elapsed = float(status.get("elapsed_days", 0.0))
            complete = status.get("complete", False)
            # `complete` is a FLAG from the clock, and a flag can be wrong. The
            # 30-day requirement is a number in this file, so it is enforced
            # here against the number the clock actually reports. Measured
            # 2026-11-14: a clock returning complete=True passed this check with
            # elapsed_days of 0.0, of 3.0, and of -5.0 — the requirement was
            # decorative, and a negative elapsed time was accepted as a
            # completed run.
            if not math.isfinite(elapsed):
                return False, f"Paper clock reports a non-finite elapsed time ({elapsed})"
            if complete and elapsed < _PAPER_DAYS:
                return False, (
                    f"Paper clock claims complete but reports {elapsed:.1f} days elapsed, "
                    f"below the {_PAPER_DAYS}-day requirement. The flag and the measurement "
                    "disagree, so neither is trusted."
                )
            if not complete:
                remaining = status.get("remaining_days", _PAPER_DAYS)
                # Fire Sentry alert
                try:
                    from monitoring.sentry_config import capture_paper_clock_alert

                    capture_paper_clock_alert(
                        elapsed_days=elapsed,
                        remaining_days=remaining,
                        environment=status.get("environment", "practice"),
                    )
                except Exception as _exc:
                    logger.debug("Suppressed exception: %s", _exc)
                return False, (
                    f"Paper clock incomplete: {elapsed:.1f}/{_PAPER_DAYS} days elapsed. {remaining:.1f} days remaining."
                )
            return True, f"Paper clock complete: {elapsed:.1f} days elapsed"
        except Exception as exc:
            logger.debug("Paper clock check failed: %s", exc)
            return False, f"Paper clock unavailable: {exc}"

    def _check_oos_accuracy(self) -> tuple[bool, str]:
        """Check 3: OOS accuracy >= threshold and p-value < threshold."""
        meta_paths = [
            ROOT / "ml" / "saved_models" / "advanced_oos_meta.json",
            ROOT / "ml" / "saved_models" / "advanced_training_report.json",
            # Direct path (used when ROOT is overridden to a tmp dir in tests)
            ROOT / "advanced_oos_meta.json",
        ]
        for path in meta_paths:
            if not path.exists():
                continue
            try:
                meta = json.loads(path.read_text())
                # Handle nested structure from training report
                oos = meta.get("oos", meta)
                acc = float(oos.get("oos_accuracy", oos.get("accuracy", 0.0)))
                pval = float(oos.get("oos_p_value", oos.get("p_value_binomial", 1.0)))
                n_raw = oos.get("oos_n", oos.get("oos_size"))
                # A MISSING n is not zero observations to be waved through; it is
                # an unmeasured sample size. `int(None or 0)` produced 0 and 0 was
                # never compared to anything, so a metadata file with no `oos_n`
                # at all passed this gate on an accuracy and a p-value that no
                # sample backed.
                n_oos = 0 if n_raw is None else int(n_raw)

                # Measured 2026-11-14: every one of the following passed this gate
                # before these checks existed — n=0, n omitted, n=-100,
                # accuracy=1.5 and p=-3.0. This is the single authoritative check
                # before real capital, and it was accepting claims that cannot be
                # true of any measurement.
                if n_raw is None:
                    return False, (
                        f"OOS metadata records no sample size (oos_n/oos_size absent) in {path.name}. "
                        "An accuracy and a p-value with no n behind them are not a measurement."
                    )
                if n_oos < _MIN_OOS_BARS:
                    return False, (
                        f"OOS sample size {n_oos} < required {_MIN_OOS_BARS} (in {path.name}). "
                        "An accuracy computed on fewer observations than this cannot support a "
                        "statistical claim, whatever its value."
                    )
                if not (0.0 <= acc <= 1.0):
                    return False, (
                        f"OOS accuracy {acc} is outside [0, 1], so it is not an accuracy "
                        f"(in {path.name})."
                    )
                if not (0.0 <= pval <= 1.0):
                    return False, (
                        f"OOS p-value {pval} is outside [0, 1], so it is not a p-value "
                        f"(in {path.name})."
                    )

                if acc < _OOS_MIN_ACC:
                    return False, (
                        f"OOS accuracy {acc:.3f} < threshold {_OOS_MIN_ACC:.3f} "
                        f"(n={n_oos}). Retrain: python ml/train_advanced.py --years 50 --oos-years 3"
                    )
                if pval >= _OOS_MAX_PVAL:
                    return False, (
                        f"OOS p-value {pval:.4f} >= threshold {_OOS_MAX_PVAL:.4f} "
                        f"(not statistically significant). n={n_oos}"
                    )
                return (
                    True,
                    f"OOS accuracy {acc:.3f} (p={pval:.4f}, n={n_oos}) — gate passed",
                )
            except Exception as exc:
                logger.debug("OOS meta read failed for %s: %s", path, exc)
                continue

        return False, ("OOS metadata not found. Run: python ml/train_advanced.py --years 50 --oos-years 3")

    def _check_sharpe_gate(self) -> tuple[bool, str]:
        """Check 4: N >= 600 pooled trades with SE <= 0.10 (Sharpe SE gate).

        Resolution order:
          1. backtest/results/multi_symbol_report.json  (live backtest output)
          2. advanced_oos_meta.json sharpe_gate_authoritative  (pre-computed, authoritative)
          3. advanced_oos_meta.json multi_symbol_backtest_extended  (7-symbol extended run)
          4. advanced_oos_meta.json sharpe_gate  (measured OOS trades only)

        The 3-symbol multi_symbol_backtest block (N=628, SE=0.121) is intentionally
        NOT used — it did not satisfy the SE<=0.10 requirement and its
        sharpe_gate_passed flag was historically incorrect.
        """
        # ── 1. Live backtest report ───────────────────────────────────────────
        report_path = ROOT / "backtest" / "results" / "multi_symbol_report.json"
        if report_path.exists():
            try:
                report = json.loads(report_path.read_text())
                pooled = report.get("pooled")
                if not pooled or not isinstance(pooled, dict):
                    logger.warning(
                        "Sharpe gate: multi_symbol_report.json has no 'pooled' "
                        "metrics section — treating as gate-blocked"
                    )
                    try:
                        from monitoring.sentry_config import capture_sharpe_gate_alert

                        capture_sharpe_gate_alert(n_trades=0, sharpe=0.0, se=999.0)
                    except Exception as _exc:
                        logger.debug("Suppressed exception: %s", _exc)
                    return False, (
                        "Sharpe gate BLOCKED: multi_symbol_report.json exists but "
                        "contains no 'pooled' metrics. "
                        "Re-run: python backtest/multi_symbol_backtest.py --years 10"
                    )
                n_total = pooled.get("n_total_trades")
                gate_passed, flag_problem = _as_gate_flag(
                    pooled.get("sharpe_gate_passed", False),
                    field="sharpe_gate_passed",
                    source="backtest/results/multi_symbol_report.json",
                )
                if gate_passed is None:
                    return False, f"Sharpe gate BLOCKED: {flag_problem}"
                se = pooled.get("pooled_sharpe_se")
                sharpe = pooled.get("pooled_sharpe")
                if n_total is None or se is None:
                    return False, "Sharpe gate BLOCKED: trade count or Sharpe SE unmeasured."
                n_total = int(n_total)
                se = float(se)
                if not gate_passed or n_total < _MIN_TRADES or not (0 <= se <= 0.10):
                    try:
                        from monitoring.sentry_config import capture_sharpe_gate_alert

                        capture_sharpe_gate_alert(n_trades=n_total, sharpe=float(sharpe or 0.0), se=se)
                    except Exception as _exc:
                        logger.debug("Suppressed exception: %s", _exc)
                    return False, (
                        f"Sharpe gate BLOCKED: N={n_total} trades, SE={se:.3f}. "
                        f"Need N>={_MIN_TRADES}. "
                        "Run: python backtest/multi_symbol_backtest.py --years 10"
                    )
                return True, f"Sharpe gate passed: N={n_total} trades, SE={se:.3f}"
            except Exception as exc:
                logger.debug("Sharpe gate report read failed: %s", exc)

        # ── 2–4. OOS meta fallback ────────────────────────────────────────────
        meta_path = ROOT / "ml" / "saved_models" / "advanced_oos_meta.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())

                # 2. Top-level authoritative field (set by fix script / training)
                auth = meta.get("sharpe_gate_authoritative")
                if auth and isinstance(auth, dict):
                    gate_passed, flag_problem = _as_gate_flag(
                        auth.get("gate_passed", False), field="gate_passed", source="sharpe_gate_authoritative"
                    )
                    if gate_passed is None:
                        return False, f"Sharpe gate BLOCKED (authoritative): {flag_problem}"
                    n = auth.get("pooled_n_trades")
                    se = auth.get("pooled_sharpe_se")
                    msg = auth.get("message", "")
                    if n is None or se is None:
                        return False, "Sharpe gate BLOCKED (authoritative): trade count or SE unmeasured."
                    n, se = int(n), float(se)
                    if gate_passed and n >= _MIN_TRADES and 0 <= se <= 0.10:
                        return True, f"Sharpe gate passed (authoritative): N={n}, SE={se:.3f}. {msg}"
                    return False, f"Sharpe gate BLOCKED (authoritative): N={n}, SE={se:.3f}. {msg}"

                # 3. Extended 7-symbol backtest block
                mse = meta.get("multi_symbol_backtest_extended", {})
                if mse and isinstance(mse, dict):
                    gate_passed, flag_problem = _as_gate_flag(
                        mse.get("sharpe_gate_passed", False),
                        field="sharpe_gate_passed",
                        source="multi_symbol_backtest_extended",
                    )
                    if gate_passed is None:
                        return False, f"Sharpe gate BLOCKED (extended backtest): {flag_problem}"
                    n = mse.get("pooled_n_trades")
                    se = mse.get("pooled_sharpe_se")
                    if n is None or se is None:
                        return False, "Sharpe gate BLOCKED (extended backtest): trade count or SE unmeasured."
                    n, se = int(n), float(se)
                    if gate_passed and n >= _MIN_TRADES and 0 <= se <= 0.10:
                        return True, (f"Sharpe gate passed (extended backtest): N={n}, SE={se:.3f}")
                    return False, (
                        f"Sharpe gate BLOCKED (extended backtest): N={n}, SE={se:.3f}. Need N>={_MIN_TRADES}, SE<=0.10."
                    )

                # 4. Only measured trade evidence from the primary Sharpe gate.
                sg = meta.get("sharpe_gate", {})
                n = sg.get("n_trades")
                gate_passed, flag_problem = _as_gate_flag(
                    sg.get("gate_passed", False), field="gate_passed", source="sharpe_gate"
                )
                if gate_passed is None:
                    return False, f"Sharpe gate BLOCKED: {flag_problem}"
                se = sg.get("se")
                if n is None or se is None:
                    return (
                        False,
                        "Sharpe gate BLOCKED: OOS trade count or Sharpe SE unmeasured. Run multi-symbol backtest.",
                    )
                n, se = int(n), float(se)
                if not gate_passed or n < _MIN_TRADES or not (0 <= se <= 0.10):
                    return False, (
                        f"Sharpe gate BLOCKED: N={n} OOS trades, SE={se:.3f}. "
                        f"Need N>={_MIN_TRADES} trades. Run multi-symbol backtest."
                    )
                return True, f"Sharpe gate passed via OOS meta: N={n}, SE={se:.3f}"
            except Exception as exc:
                logger.debug("OOS meta sharpe gate read failed: %s", exc)

        return False, (
            "Sharpe gate: no backtest report found. Run: python backtest/multi_symbol_backtest.py --years 10"
        )

    def _check_config_consistency(self) -> tuple[bool, str]:
        """Check 0: trading-mode env vars must be mutually consistent.

        Fails CLOSED on any contradiction that could route live orders
        unexpectedly (e.g. FEATURE_LIVE_TRADING=true with a paper broker, or
        live enabled outside production). Advisory NOTE-level issues do not
        block but are surfaced in the message.
        """
        ok, issues = validate_trading_mode_config()
        if ok:
            note = "; ".join(i for i in issues if i.startswith("NOTE:"))
            return True, ("Trading-mode config consistent" + (f" ({note})" if note else ""))
        blocking = [i for i in issues if not i.startswith("NOTE:")]
        return False, "Trading-mode config inconsistent: " + "; ".join(blocking)

    def _check_model_eligibility(self) -> tuple[bool, str]:
        """Every symbol allowed to auto-trade must match the active model's evidence contract."""
        try:
            from ml.model_eligibility import active_model_eligibility

            symbols = [
                symbol.strip() for symbol in os.getenv("SIGNAL_ENGINE_SYMBOLS", "XAUUSD").split(",") if symbol.strip()
            ]
            if not symbols:
                return False, "No live signal symbols are configured"
            failures: list[str] = []
            for symbol in symbols:
                result = active_model_eligibility(symbol)
                if not result.allowed:
                    failures.append(f"{symbol}: {result.code} — {result.reason}")
            if failures:
                return False, "Live model eligibility BLOCKED: " + "; ".join(failures)
            return True, "Active model is eligible for all configured live symbols"
        except Exception as exc:
            return False, f"Live model eligibility unavailable: {exc}"

    def _check_venue_evidence(self) -> tuple[bool, str]:
        """Real-money OANDA requires practice evidence bound to these adapter bytes."""
        if os.getenv("BROKER_TYPE", "paper").strip().lower() != "oanda":
            return True, "OANDA venue evidence not applicable to selected broker"
        try:
            from core.venue_evidence import check_oanda_practice_evidence

            result = check_oanda_practice_evidence()
        except Exception as exc:
            return False, f"OANDA practice venue evidence unavailable: {exc}"

        # Validate the shape. Measured 2026-11-14: this returned whatever the
        # helper returned, with no check, and `check()` decides with
        # `if not passed:` — so a helper answering `("false", "no evidence")`
        # opened the gate on a truthy non-empty STRING while recording
        # `passed: 'false'` and the message "no evidence". The verdict and the
        # evidence that produced it disagreed, and the gate believed the string.
        # Any non-bool is a contract violation, and the safe reading of an
        # unreadable verdict on a real-money check is refusal.
        if not isinstance(result, tuple) or len(result) != 2:
            return False, f"OANDA practice venue evidence returned an unreadable verdict: {result!r}"
        allowed, reason = result
        if not isinstance(allowed, bool):
            return False, (
                f"OANDA practice venue evidence returned {allowed!r} for its verdict, which is "
                f"not a boolean, so it cannot be read as approval (message was {reason!r})"
            )
        return allowed, str(reason)

    def _check_feature_flag(self) -> tuple[bool, str]:
        """Check 5: FEATURE_LIVE_TRADING=true must be set."""
        # Re-read env at check time (allows runtime toggle)
        enabled = os.getenv("FEATURE_LIVE_TRADING", "false").lower() == "true"
        if not enabled:
            return False, (
                "FEATURE_LIVE_TRADING is not set to 'true'. Set this env var only after all other gates pass."
            )
        return True, "FEATURE_LIVE_TRADING=true"

    def _check_model_evidence(self) -> tuple[bool, str]:
        """Check the deployed model and its realized trade evidence as one unit.

        A report's claimed Sharpe or trade count cannot authorize live orders.
        The verifier reads the active registry, serving pointer and digest-bound
        cost-adjusted trade rows each time the gate is checked.
        """
        try:
            from ml.verify_model import verify

            failures = verify()
            # `verify()` is contracted to return `list[str]` — the refusals, empty
            # when everything checks out. Measured 2026-11-14: `None`, `""` and
            # `0` all certified the model, because the only test was `if failures`
            # and every falsy non-list is falsy. A verifier that returns nothing at
            # all is not a verifier that found nothing; it is one whose contract
            # was broken, and "no answer" must not clear a real-money check.
            if not isinstance(failures, list):
                return False, (
                    f"Model evidence verifier returned {type(failures).__name__} instead of a "
                    "list of refusals — an absent answer is not a clean bill of health"
                )
            if failures:
                return False, "Model evidence BLOCKED: " + "; ".join(str(f) for f in failures)
            return True, "Active model and realized trade evidence verified"
        except Exception as exc:
            logger.warning("Live model evidence verification unavailable: %s", exc)
            return False, f"Model evidence unavailable: {exc}"

    def _check_redteam_release_gate(self) -> tuple[bool, str]:
        """Check that the Red Team independent release gate has approved.

        This is the security assurance check: the Red Team's
        :class:`~ai.redteam.assurance.IndependentReleaseAssurance` must
        have run and returned ``approved=True`` before any live order is
        permitted. The decision is cached via :class:`ReleaseGateCache`
        — the expensive 7-gate re-derivation only runs when the
        underlying state (memory, evidence, policy) has changed.

        The cache is security-safe: any change to memory, evidence, or
        policy invalidates the cache via a fingerprint, so a stale
        decision is never returned.

        If the Red Team module is unavailable (e.g. in a stripped-down
        deployment), the check fails closed — live trading is blocked
        until the Red Team release gate is available and passes.
        """
        try:
            from ai.redteam.release_cache import ReleaseGateCache

            cache = ReleaseGateCache()
            decision, from_cache = cache.get_or_assess(target="live_trading_release")

            source = " (cached)" if from_cache else ""

            if not decision.approved:
                failures = "; ".join(
                    f"{g.gate}: {g.message}" for g in decision.critical_failures
                )
                return False, (
                    f"Red Team release gate BLOCKED — {decision.failed_gates} "
                    f"gate(s) failed. {failures}{source}"
                )
            return True, (
                f"Red Team release gate passed — {decision.passed_gates}/"
                f"{len(decision.gates)} gates verified, digest {decision.digest}{source}"
            )
        except ImportError:
            # Red Team module not available — fail closed for security
            return False, (
                "Red Team release gate unavailable — the independent "
                "security assurance module is not installed. Live trading "
                "is blocked until the Red Team release gate is available."
            )
        except Exception as exc:
            logger.warning("Red Team release gate check failed: %s", exc)
            return False, f"Red Team release gate unavailable: {exc}"

    # ── Master check ──────────────────────────────────────────────────────────

    def check(self) -> GateResult:
        """
        Run all five gate checks. Returns GateResult with allowed=True only
        when every check passes.

        Checks run in order — first failure short-circuits the reason string
        but all checks are still evaluated for the status dict.
        """
        check_fns = [
            ("config_consistency", self._check_config_consistency),
            ("kill_switch", self._check_kill_switch),
            ("paper_clock", self._check_paper_clock),
            ("model_eligibility", self._check_model_eligibility),
            ("oos_accuracy", self._check_oos_accuracy),
            ("sharpe_gate", self._check_sharpe_gate),
            ("model_evidence", self._check_model_evidence),
            ("venue_evidence", self._check_venue_evidence),
            ("redteam_release_gate", self._check_redteam_release_gate),
            ("feature_flag", self._check_feature_flag),
        ]

        checks: dict[str, dict[str, Any]] = {}
        all_passed = True
        first_failure = ""

        for name, fn in check_fns:
            try:
                passed, msg = fn()
            except Exception as exc:
                passed, msg = False, f"Check error: {exc}"
            # Every check must answer with a bool. `if not passed:` below reads any
            # truthy value as approval, so a check that leaked a non-bool could
            # open the gate while its own message said otherwise. With each check
            # validating its own inputs this should never fire; it is here because
            # this is the one place where the decision is actually made, and a
            # verdict that is not a boolean is not a pass.
            if not isinstance(passed, bool):
                msg = f"Check returned {passed!r} ({type(passed).__name__}) instead of a boolean: {msg}"
                passed = False
            checks[name] = {"passed": passed, "message": msg}
            if not passed:
                all_passed = False
                if not first_failure:
                    first_failure = f"[{name}] {msg}"

        return GateResult(
            allowed=all_passed,
            checks=checks,
            reason="" if all_passed else first_failure,
        )

    def require_open(self, fn: Callable[P, R]) -> Callable[P, R]:
        """Decorator: raise RuntimeError if gate is not open."""

        @functools.wraps(fn)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            result = self.check()
            if not result.allowed:
                raise RuntimeError(f"Live trading gate BLOCKED: {result.reason}")
            return fn(*args, **kwargs)

        return wrapper

    def status_dict(self) -> dict[str, Any]:
        """Return gate status as a dict for the /api/status endpoint."""
        result = self.check()
        return result.to_dict()


# ── Module-level singleton ────────────────────────────────────────────────────

_gate: LiveTradingGate | None = None


def get_gate() -> LiveTradingGate:
    """Return the module-level LiveTradingGate singleton."""
    global _gate
    if _gate is None:
        _gate = LiveTradingGate()
    return _gate
