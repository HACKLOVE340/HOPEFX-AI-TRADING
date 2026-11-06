# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
brokers/oanda_paper_clock.py
============================
OANDA paper trading run clock.

Responsibilities
----------------
1. Detect when OANDA credentials are present (OANDA_API_KEY or BROKER_OANDA_TOKEN).
2. On first successful broker connection, write data/oanda_paper_start.json with
   the UTC start timestamp, environment, and account ID.
3. Expose clock_status() for the /api/status/paper-trading endpoint.
4. Auto-start: called from brokers/oanda.py connect() on success.
5. Integrate with research/pipeline/paper_trading_gate.PaperTradingGate so the
   phase gate clock starts automatically.

The stamp file survives process restarts. If it already exists, the clock is
not reset — the original start time is preserved.

Usage
-----
    from brokers.oanda_paper_clock import OandaPaperClock

    clock = OandaPaperClock()
    clock.maybe_start(account_id="101-001-123", environment="practice")
    status = clock.status()
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import tempfile
from datetime import datetime, timezone

UTC = timezone.utc
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_STAMP_PATH = Path(os.getenv("OANDA_PAPER_STAMP_PATH", "data/oanda_paper_start.json"))
_TARGET_DAYS = 30

# Sharpe tracker configuration (overridable via env)
_SHARPE_TARGET_N: int = int(os.getenv("SHARPE_TARGET_N", "600"))
_SHARPE_TARGET_SR: float = float(os.getenv("SHARPE_TARGET_SR", "1.5"))
_SHARPE_ANNUALISE: int = int(os.getenv("SHARPE_ANNUALISE", "252"))


class OandaPaperClock:
    """
    Manages the 30-day OANDA paper trading run clock.

    Thread-safe for reads. Writes are idempotent — calling maybe_start()
    multiple times only writes the stamp once (on first call).
    """

    def __init__(self, stamp_path: Path | None = None) -> None:
        self._stamp_path = stamp_path or _STAMP_PATH
        self._stamp_path.parent.mkdir(parents=True, exist_ok=True)
        # Sharpe progress tracker — updated on measured realised outcomes
        self._sharpe_tracker = self._init_sharpe_tracker()

    def _init_sharpe_tracker(self) -> Any:
        """Initialise the SharpeProgressTracker, returning a stub on import failure."""
        try:
            from ml.train_advanced import SharpeProgressTracker

            return SharpeProgressTracker(
                target_n=_SHARPE_TARGET_N,
                target_sharpe=_SHARPE_TARGET_SR,
                annualise=_SHARPE_ANNUALISE,
            )
        except Exception as exc:
            logger.warning(
                "OandaPaperClock: SharpeProgressTracker unavailable (%s); fill recording disabled",
                exc,
            )
            return None

    # ── Clock start ───────────────────────────────────────────────────────────

    @staticmethod
    def _masked_account_id(account_id: str) -> str:
        """Return the redacted account binding stored in the stamp."""
        account_id = str(account_id).strip()
        return (account_id[:8] + "…") if len(account_id) > 8 else account_id

    def _write_stamp_atomically(self, stamp: dict[str, Any]) -> None:
        """Write a complete stamp, then publish it with one atomic rename."""
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{self._stamp_path.name}.",
            dir=str(self._stamp_path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                fd = -1
                handle.write(json.dumps(stamp, indent=2))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, self._stamp_path)
            temporary_name = ""
            try:
                directory_fd = os.open(
                    self._stamp_path.parent,
                    os.O_RDONLY | getattr(os, "O_DIRECTORY", 0),
                )
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                # Rename is atomic even where directory fsync is unsupported.
                logger.debug("OandaPaperClock: directory fsync unavailable", exc_info=True)
        finally:
            if fd >= 0:
                os.close(fd)
            if temporary_name:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(temporary_name)

    def maybe_start(
        self,
        account_id: str = "",
        environment: str = "practice",
        broker: str = "oanda",
    ) -> bool:
        """
        Start the clock on first real OANDA connection.

        Called by the OANDA broker connector on first successful connection.
        Handles two cases:
        1. No stamp file — write a fresh stamp and start the clock.
        2. Stamp file exists with ``requires_real_account: true`` (PENDING
           placeholder) — overwrite with the real account_id while preserving
           the original started_utc so the 30-day clock is not reset.

        Returns True if the clock was started or updated, False if already
        running with a real account.
        """
        account_id = str(account_id).strip()
        environment = str(environment).strip().lower()
        if not account_id or not environment:
            logger.error("OandaPaperClock: refusing an unbound account/environment stamp")
            return False
        masked = self._masked_account_id(account_id)

        if self._stamp_path.exists():
            try:
                existing = json.loads(self._stamp_path.read_text(encoding="utf-8"))
                if not isinstance(existing, dict):
                    raise ValueError("stamp root must be a JSON object")
                started_utc_str = existing.get("started_utc")
                if not isinstance(started_utc_str, str) or not started_utc_str.strip():
                    raise ValueError("stamp is missing started_utc")
                started_dt = datetime.fromisoformat(started_utc_str)
                if started_dt.tzinfo is None:
                    started_dt = started_dt.replace(tzinfo=UTC)
            except Exception as exc:
                logger.error(
                    "OandaPaperClock: refusing to start with unreadable qualification stamp %s: %s",
                    self._stamp_path,
                    exc,
                )
                return False

            stored_environment = str(existing.get("environment", "")).strip().lower()
            if stored_environment != environment:
                logger.error(
                    "OandaPaperClock: refusing stamp bound to environment %s from %s",
                    stored_environment or "<missing>",
                    environment,
                )
                return False

            # A stamp with no connection marker (seed file, hand edit) is not
            # evidence of a running clock. Discard it, so the clock restarts on
            # this real connection. Conservative: the live gate cannot open early
            # — which is why the discarded stamp's start time goes with it. Keeping
            # it would count days no connection ever qualified for, and
            # `live_gate_opens` is that timestamp plus the target: an unverified
            # seed stamp would have opened the live gate on the day it was written.
            if not existing.get("requires_real_account", False) and not existing.get("verified_by_connection", False):
                logger.warning(
                    "OandaPaperClock: ignoring unverified stamp at %s; clock restarts on this connection",
                    self._stamp_path,
                )
                existing = {}
                started_utc_str = None
                started_dt = datetime.now(UTC)

            # If a real account is already stamped, preserve the clock.
            if existing and not existing.get("requires_real_account", False):
                logger.debug(
                    "OandaPaperClock: already running (account=%s…), not overwriting",
                    # The stamp stores the account masked, and this line reads the
                    # stamp: it must not print more than the stamp itself holds.
                    str(existing.get("account_id", ""))[:8],
                )
                return False

            # PENDING placeholder — overwrite with real account, keep started_utc.
            logger.info(
                "OandaPaperClock: replacing PENDING placeholder with real account %s…",
                account_id[:8] if account_id else "?",
            )
        else:
            started_utc_str = None
            started_dt = datetime.now(UTC)

        if started_utc_str is None:
            started_utc_str = started_dt.isoformat()

        from datetime import timedelta

        live_gate_opens = (started_dt + timedelta(days=_TARGET_DAYS)).isoformat()

        stamp = {
            "started_utc": started_utc_str,
            "target_days": _TARGET_DAYS,
            "broker": broker,
            "account_id": masked,
            "environment": environment,
            "live_gate_opens": live_gate_opens,
            "verified_by_connection": True,
            "note": (
                f"{broker} paper trading clock running since {started_dt.date()}. "
                f"Live trading gate opens after {_TARGET_DAYS} days "
                f"({live_gate_opens[:10]})."
            ),
        }
        try:
            self._write_stamp_atomically(stamp)
            logger.info(
                "OandaPaperClock: clock stamped — started=%s account=%s env=%s gate=%s",
                started_utc_str,
                masked,
                environment,
                live_gate_opens[:10],
            )
            self._sync_gate(started_dt)
            return True
        except Exception as exc:
            logger.error("OandaPaperClock: failed to write stamp: %s", exc)
            return False

    # ── Fill recording ────────────────────────────────────────────────────────

    def record_fill(
        self,
        trade_return: float,
        symbol: str = "UNKNOWN",
    ) -> dict[str, Any]:
        """
        Record a confirmed fill's fractional P&L and update the Sharpe tracker.

        Called by the execution layer on every closed paper trade.  Updates
        the rolling Sharpe ratio and publishes three Prometheus gauges:
          hopefx_sharpe_n_trades
          hopefx_sharpe_ratio
          hopefx_sharpe_gate_passed

        Parameters
        ----------
        trade_return : Fractional P&L (e.g. 0.012 = +1.2%).
        symbol       : Instrument symbol for log context.

        Returns
        -------
        The SharpeProgressTracker status dict, or an empty dict if the
        tracker is unavailable.
        """
        if isinstance(trade_return, bool):
            raise ValueError("trade return must be a finite measurement")
        try:
            trade_return = float(trade_return)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("trade return must be a finite measurement") from exc
        if not math.isfinite(trade_return):
            raise ValueError("trade return must be a finite measurement")
        if self._sharpe_tracker is None:
            return {}

        status: dict[str, Any] = dict(self._sharpe_tracker.update(float(trade_return)))

        # ── Prometheus ────────────────────────────────────────────────────────
        try:
            from core.metrics import SHARPE_GATE_PASSED, SHARPE_N_TRADES, SHARPE_RATIO

            SHARPE_N_TRADES.set(status["n_trades"])
            SHARPE_RATIO.set(status["sharpe"])
            SHARPE_GATE_PASSED.set(1.0 if status["gate_passed"] else 0.0)
        except Exception as exc:
            logger.debug("OandaPaperClock: Prometheus update failed: %s", exc)

        # ── Structured log ────────────────────────────────────────────────────
        # `sharpe_se` is None until two trades exist (`_sharpe_se` returns None
        # rather than inf, because this snapshot is served over HTTP — see
        # ml/train_advanced.py). Formatting it with `%.3f` raised
        # `TypeError: must be real number, not NoneType` from inside
        # `logger.info`, which took the whole call down: **the first closed trade
        # on any fresh tracker crashed the fill-recording path**. A missing
        # measurement is printed as missing, never as a number and never as a
        # crash. `sharpe` and `pct_to_gate` are always reals in the snapshot.
        _se = status.get("sharpe_se")
        _se_txt = f"{_se:.3f}" if isinstance(_se, (int, float)) and not isinstance(_se, bool) else "unmeasured"
        logger.info(
            "OandaPaperClock fill: symbol=%s return=%.4f n=%d sharpe=%.3f se=%s gate=%s pct=%.1f%%",
            symbol,
            trade_return,
            status["n_trades"],
            status["sharpe"],
            _se_txt,
            status["gate_passed"],
            status["pct_to_gate"],
        )

        return status

    def sharpe_status(self) -> dict[str, Any]:
        """
        Return the current SharpeProgressTracker snapshot.

        Returns an empty dict if the tracker was not initialised.
        """
        if self._sharpe_tracker is None:
            return {
                "available": False,
                "note": "SharpeProgressTracker not initialised",
            }
        snap: dict[str, Any] = dict(self._sharpe_tracker.status())
        snap["available"] = True
        return snap

    # ── Gate sync ─────────────────────────────────────────────────────────────

    def _sync_gate(self, start_dt: datetime) -> None:
        """Sync start time to PaperTradingGate singleton."""
        try:
            from research.pipeline.paper_trading_gate import get_gate

            gate = get_gate()
            if gate.run_start is None:
                gate.set_run_start(start_dt)
                logger.debug("OandaPaperClock: synced start to PaperTradingGate")
        except Exception as exc:
            logger.debug("OandaPaperClock: gate sync skipped: %s", exc)

    # ── Status ────────────────────────────────────────────────────────────────

    def status(self) -> dict[str, Any]:
        """
        Return the current clock status dict.

        Compatible with the /api/status/paper-trading response schema.
        """
        if not self._stamp_path.exists():
            oanda_key = os.getenv("OANDA_API_KEY", "") or os.getenv("BROKER_OANDA_TOKEN", "")
            if oanda_key:
                note = (
                    "OANDA credentials detected but broker has not connected yet. "
                    "Start the server with BROKER_TYPE=oanda to begin the 30-day clock."
                )
            else:
                note = (
                    "Clock not started. Set OANDA_API_KEY (or BROKER_OANDA_TOKEN) and restart with BROKER_TYPE=oanda."
                )
            return {
                "started": False,
                "started_utc": None,
                "elapsed_days": 0.0,
                "remaining_days": float(_TARGET_DAYS),
                "target_days": _TARGET_DAYS,
                "complete": False,
                "environment": None,
                "account_id": None,
                "note": note,
                "sharpe_progress": self.sharpe_status(),
            }

        try:
            data = json.loads(self._stamp_path.read_text(encoding="utf-8"))
            if not data.get("verified_by_connection", False) and not data.get("requires_real_account", False):
                # A seeded or hand-edited stamp is not evidence of a paper run.
                return {
                    "started": False,
                    "started_utc": None,
                    "elapsed_days": 0.0,
                    "remaining_days": float(_TARGET_DAYS),
                    "target_days": _TARGET_DAYS,
                    "complete": False,
                    "environment": None,
                    "account_id": None,
                    "note": (
                        "Stamp file present but not written by a verified broker connection; "
                        "ignored. Clock not started."
                    ),
                    "sharpe_progress": self.sharpe_status(),
                }

            # PENDING placeholder — clock is pre-seeded but no real connection yet
            if data.get("requires_real_account", False):
                started_str = data.get("started_utc", "")
                started_dt = datetime.fromisoformat(started_str)
                if started_dt.tzinfo is None:
                    started_dt = started_dt.replace(tzinfo=UTC)
                now = datetime.now(UTC)
                elapsed = (now - started_dt).total_seconds() / 86400.0
                target = float(data.get("target_days", _TARGET_DAYS))
                remaining = max(0.0, target - elapsed)
                return {
                    "started": True,
                    "started_utc": started_str,
                    "elapsed_days": round(elapsed, 2),
                    "remaining_days": round(remaining, 2),
                    "target_days": int(target),
                    "complete": False,
                    "environment": data.get("environment", "practice"),
                    "account_id": "PENDING",
                    "pending_real_account": True,
                    "live_gate_opens": data.get("live_gate_opens"),
                    "note": (
                        "Clock is running but no real OANDA account has connected. "
                        "Set BROKER_TYPE=oanda, BROKER_OANDA_TOKEN, and "
                        "BROKER_OANDA_ACCOUNT, then restart the server. "
                        "The account_id will be stamped on first successful connection."
                    ),
                    "sharpe_progress": self.sharpe_status(),
                }

            account_id = data.get("account_id")
            if not isinstance(account_id, str) or not account_id.strip():
                raise ValueError("stamp is missing account binding")
            started_str = data.get("started_utc", "")
            started_dt = datetime.fromisoformat(started_str)
            if started_dt.tzinfo is None:
                started_dt = started_dt.replace(tzinfo=UTC)
            now = datetime.now(UTC)
            elapsed = (now - started_dt).total_seconds() / 86400.0
            target = float(data.get("target_days", _TARGET_DAYS))
            remaining = max(0.0, target - elapsed)
            complete = elapsed >= target

            return {
                "started": True,
                "started_utc": started_str,
                "elapsed_days": round(elapsed, 2),
                "remaining_days": round(remaining, 2),
                "target_days": int(target),
                "complete": complete,
                "environment": data.get("environment"),
                "account_id": data.get("account_id"),
                "pending_real_account": False,
                "live_gate_opens": data.get("live_gate_opens"),
                "note": (
                    f"Run complete — {elapsed:.1f} days elapsed."
                    if complete
                    else f"{elapsed:.1f} days elapsed, {remaining:.1f} days remaining."
                ),
                "sharpe_progress": self.sharpe_status(),
            }
        except Exception as exc:
            logger.warning("OandaPaperClock.status: read error: %s", exc)
            return self._unmeasured_status(f"qualification stamp is unreadable ({type(exc).__name__})")

    def _unmeasured_status(self, reason: str) -> dict[str, Any]:
        """Return an explicit refusal state; unknown elapsed time is not zero."""
        return {
            "started": False,
            "started_utc": None,
            "elapsed_days": None,
            "remaining_days": None,
            "target_days": _TARGET_DAYS,
            "complete": False,
            "environment": None,
            "account_id": None,
            "pending_real_account": False,
            "live_gate_opens": None,
            "unmeasured": True,
            "refused": True,
            "refusal_reason": reason,
            "note": f"Clock unavailable: {reason}. Refusing to claim qualification.",
            "sharpe_progress": self.sharpe_status(),
        }

    def is_complete(self) -> bool:
        """Return True if the 30-day paper run is complete."""
        return bool(self.status().get("complete", False))

    def elapsed_days(self) -> float | None:
        """Return elapsed days, or None when the clock is unmeasured."""
        value = self.status().get("elapsed_days")
        return float(value) if value is not None else None

    def reset(self) -> None:
        """Delete the stamp file (for testing only)."""
        if self._stamp_path.exists():
            self._stamp_path.unlink()
            logger.warning("OandaPaperClock: stamp file deleted (reset)")


# ── Module-level singleton ────────────────────────────────────────────────────

_clock: OandaPaperClock | None = None


def get_clock() -> OandaPaperClock:
    """Return the module-level OandaPaperClock singleton."""
    global _clock
    if _clock is None:
        _clock = OandaPaperClock()
    return _clock


# ── Startup validation ────────────────────────────────────────────────────────


def validate_oanda_account_at_startup() -> dict[str, Any]:
    """
    Validate OANDA account state at server startup.

    Called from startup_factories.init_broker() after the broker is
    initialised.  Logs a prominent warning when:

    1. The stamp file has ``requires_real_account: true`` (PENDING) — meaning
       the 30-day clock is running but no real fills are being collected.
    2. BROKER_TYPE=oanda but credentials are missing — the clock will never
       start.
    3. The stamp file is missing entirely — clock has not been seeded.

    Returns a dict with keys:
      account_verified  bool   — True only when a real account_id is stamped
      account_id        str    — masked account_id or "PENDING"
      elapsed_days      float  — days elapsed since clock start
      remaining_days    float  — days until live gate opens
      warnings          list   — human-readable warning strings
    """
    clock = get_clock()
    status = clock.status()
    warnings: list[str] = []

    account_id = status.get("account_id") or "PENDING"
    pending = status.get("pending_real_account", False) or account_id == "PENDING"
    broker_type = os.getenv("BROKER_TYPE", "paper").lower()
    has_token = bool(os.getenv("BROKER_OANDA_TOKEN", "") or os.getenv("OANDA_API_KEY", ""))
    has_account = bool(os.getenv("BROKER_OANDA_ACCOUNT", "") or os.getenv("OANDA_ACCOUNT_ID", ""))

    # Validate account ID format — reject placeholder values like ACC123
    # that look like they might be real but are not OANDA v20 format.
    raw_account_env = os.getenv("BROKER_OANDA_ACCOUNT", "") or os.getenv("OANDA_ACCOUNT_ID", "")
    if raw_account_env and raw_account_env not in ("PENDING", ""):
        try:
            from brokers.oanda import validate_oanda_account_id

            if not validate_oanda_account_id(raw_account_env):
                warnings.append(
                    f"OANDA account ID {raw_account_env!r} does not match the required format "
                    f"101-XXX-XXXXXXXX-XXX. This is not a valid OANDA v20 account ID. "
                    f"Obtain your real account ID from the OANDA portal."
                )
                logger.warning(
                    "⚠ OANDA account ID %r is not a valid v20 format (101-XXX-XXXXXXXX-XXX).",
                    raw_account_env[:12],
                )
        except Exception as _exc:
            logger.debug("Account ID format check skipped: %s", _exc)

    if pending:
        elapsed = status.get("elapsed_days", 0.0)
        remaining = status.get("remaining_days", float(_TARGET_DAYS))
        warnings.append(
            f"OANDA paper account is PENDING — no real fills are being collected. "
            f"Clock has been running {elapsed:.1f} days ({remaining:.1f} days remain). "
            f"Set BROKER_TYPE=oanda, BROKER_OANDA_TOKEN, and BROKER_OANDA_ACCOUNT "
            f"then restart to connect a real practice account."
        )
        logger.warning(
            "⚠ OANDA account PENDING — %s days elapsed, %s days remain. No real fills until credentials are set.",
            round(elapsed, 1),
            round(remaining, 1),
        )

    if broker_type == "oanda" and not has_token:
        warnings.append(
            "BROKER_TYPE=oanda but BROKER_OANDA_TOKEN is not set. The broker will fall back to paper simulation."
        )
        logger.warning("⚠ BROKER_TYPE=oanda but BROKER_OANDA_TOKEN not set — falling back to paper simulation.")

    if broker_type == "oanda" and has_token and not has_account:
        warnings.append(
            "BROKER_OANDA_TOKEN is set but BROKER_OANDA_ACCOUNT is missing. "
            "Set BROKER_OANDA_ACCOUNT to your practice account ID."
        )
        logger.warning("⚠ BROKER_OANDA_TOKEN set but BROKER_OANDA_ACCOUNT missing.")

    if not status.get("started", False):
        warnings.append(
            "OANDA paper trading clock has not started. Connect OANDA credentials to begin the 30-day paper run."
        )

    result = {
        "account_verified": not pending and status.get("started", False),
        "account_id": account_id,
        "elapsed_days": status.get("elapsed_days", 0.0),
        "remaining_days": status.get("remaining_days", float(_TARGET_DAYS)),
        "live_gate_opens": status.get("live_gate_opens"),
        "warnings": warnings,
        "broker_type": broker_type,
        "credentials_present": has_token and has_account,
    }

    if not warnings:
        logger.info(
            "OANDA account verified: %s (%s) — %.1f days elapsed",
            account_id,
            status.get("environment", "practice"),
            status.get("elapsed_days", 0.0),
        )

    return result
