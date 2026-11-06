#!/usr/bin/env python3
# Copyright (c) 2025-2026
# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
scripts/enable_live_trading.py
================================
Safety gate for enabling live trading.

Checks all prerequisites before setting FEATURE_LIVE_TRADING=true in .env:
  1. Paper trading has run for at least 30 days of logged evidence
  2. Zero execution errors in that evidence
  3. OANDA credentials are set and validated
  4. Risk limits are configured
  5. User explicitly confirms with a typed phrase

The durations and error counts come from the logs the application actually
writes (see the Evidence section below). If no such log exists, checks 1 and 2
FAIL: this gate treats missing evidence as unproven, never as proof.

This script will NOT enable live trading automatically — it only sets the
flag after all checks pass AND the user types the confirmation phrase.

Usage:
    python scripts/enable_live_trading.py
    python scripts/enable_live_trading.py --check-only   # run checks, don't modify .env
    python scripts/enable_live_trading.py --force        # skip 30-day check (dev only)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

logger = logging.getLogger(__name__)

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(_ROOT / ".env")
except ImportError:
    ...  # nosec B110

_ENV_PATH = _ROOT / ".env"
_MIN_PAPER_DAYS = 30
_CONFIRM_PHRASE = "I understand this uses real money"

# ── Evidence ─────────────────────────────────────────────────────────────────
# The gate reads the logs the application actually writes, and FAILS CLOSED
# when it finds none: "no log" is not evidence that no order failed.
#
# Until 2026-10-08 it read logs/paper_trading.log — three reads, zero writes,
# no component has ever created that file — so "zero execution errors" passed
# vacuously and the 30-day clock could never open. The real logs are
# logs/hopefx_all.log and logs/hopefx_events.jsonl (hopefx_observability.py)
# plus logs/hopefx.log and logs/hopefx_errors.log (infrastructure/logging.py).
_LOG_DIR = _ROOT / "logs"
_DATA_DIR = _ROOT / "data"

# Richest first. Only ONE family is read: the families mirror the same record
# stream, so counting several would multiply every error by the number of files.
# (name, glob) — hopefx_events is the one family that is not a .log file.
_EVIDENCE_FAMILIES = (
    ("hopefx_all.log", "hopefx_all.log*"),
    ("hopefx.log", "hopefx.log*"),
    ("hopefx_events.jsonl", "hopefx_events.jsonl*"),
    ("hopefx_errors.log", "hopefx_errors.log*"),
)

# Both formats in use put the level in a fixed slot:
#   hopefx_observability: 2026-10-08 10:21:49 INFO    hopefx.observability | ...
#   infrastructure.logging: 2026-10-08 10:21:49,315 - app - INFO - [app.py:115] - ...
# Anchoring to the line start means the word ERROR inside a message body
# ("wrote ERROR_CODE_BACKOFF=3") is not miscounted. The old implementation used
# content.count("ERROR"), which counted exactly that.
_TEXT_LEVEL_RES = (
    re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}[,.]?\d*\s+(ERROR|CRITICAL)\b"),
    re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}[,.]?\d*\s+-\s+\S+\s+-\s+(ERROR|CRITICAL)\s+-"),
)
_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})")
# The phrase the original counter looked for. It is real in this codebase
# (execution/advanced_orders.py, core/decision/HOPEFXDecisionEngine.py), so a
# line carrying it counts even when it was logged below ERROR level.
_FAILURE_PHRASE_RE = re.compile(r"execution failed", re.IGNORECASE)


class PaperTradingEvidence(NamedTuple):
    """What the gate measured, and where it measured it.

    ``errors`` and ``days`` are ``None`` when no evidence file exists; a caller
    must treat that as a failure. ``detail`` is written to be printed as-is.
    """

    source: Path | None
    kind: str
    errors: int | None
    lines: int
    first: datetime | None
    last: datetime | None
    days: int | None
    distinct_days: int
    detail: str


def _parse_stamp(raw: str) -> datetime | None:
    """Parse a log timestamp to naive UTC. Returns None when unparseable."""
    text = raw.strip().replace(",", ".")
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.fromisoformat(text)
    except ValueError:
        return None
    # JSON logs carry a timezone, text logs do not. Normalise so that mixing
    # them can never raise TypeError when subtracting.
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return stamp


def _evidence_files(log_dir: Path | None = None) -> list[Path]:
    """Files of the richest available log family, rotated generations included.

    Rotation moves lines between files rather than copying them, so an older
    ``hopefx_all.log.1`` extends the measured span without double counting.
    """
    directory = Path(log_dir) if log_dir is not None else _LOG_DIR
    for _name, pattern in _EVIDENCE_FAMILIES:
        files = sorted(p for p in directory.glob(pattern) if p.is_file() and not p.name.endswith(".gz"))
        if files:
            return files
    return []


def _line_level(line: str) -> tuple[datetime | None, str | None]:
    """Return ``(timestamp, level)`` for one log line, text or JSON."""
    if line.lstrip().startswith("{"):
        try:
            record = json.loads(line)
        except ValueError:
            return None, None
        if not isinstance(record, dict):
            return None, None
        stamp = _parse_stamp(str(record.get("timestamp") or record.get("ts") or record.get("asctime") or ""))
        level = str(record.get("level") or record.get("severity") or "").upper()
        if level:
            return stamp, level
        body = f"{record.get('event', '')} {record.get('message', '')}"
        return stamp, "ERROR" if _FAILURE_PHRASE_RE.search(body) else None

    match = _TS_RE.match(line)
    stamp = _parse_stamp(f"{match.group(1)} {match.group(2)}") if match else None
    for pattern in _TEXT_LEVEL_RES:
        found = pattern.match(line)
        if found:
            return stamp, found.group(1)
    return stamp, "ERROR" if _FAILURE_PHRASE_RE.search(line) else None


def _read_paper_trading_evidence(log_dir: Path | None = None) -> PaperTradingEvidence:
    """Count ERROR/CRITICAL entries and measure the logged span, from real logs."""
    files = _evidence_files(log_dir)
    if not files:
        where = Path(log_dir) if log_dir is not None else _LOG_DIR
        tried = ", ".join(name for name, _pattern in _EVIDENCE_FAMILIES)
        return PaperTradingEvidence(
            source=None,
            kind="none",
            errors=None,
            lines=0,
            first=None,
            last=None,
            days=None,
            distinct_days=0,
            detail=(
                f"NO EVIDENCE: none of {tried} exists under {where}, so this gate has "
                "nothing to measure. Run paper trading first — the application writes "
                "logs/hopefx_all.log when it starts."
            ),
        )

    errors = 0
    lines = 0
    unparsed = 0
    first_line = ""
    stamps: list[datetime] = []

    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return PaperTradingEvidence(
                source=path,
                kind="unreadable",
                errors=None,
                lines=lines,
                first=None,
                last=None,
                days=None,
                distinct_days=0,
                detail=f"UNREADABLE: {path} could not be read ({exc}); the gate fails closed.",
            )
        for line in text.splitlines():
            if not line.strip():
                continue
            lines += 1
            if not first_line:
                first_line = line
            stamp, level = _line_level(line)
            if stamp is None:
                unparsed += 1
            else:
                stamps.append(stamp)
            if level in ("ERROR", "CRITICAL"):
                errors += 1

    kind = "jsonl" if first_line.lstrip().startswith("{") else "text"
    source_desc = files[0].name if len(files) == 1 else f"{len(files)} files ({', '.join(p.name for p in files)})"

    first: datetime | None
    last: datetime | None
    if stamps:
        first, last = min(stamps), max(stamps)
        days: int | None = max(0, (last - first).days)
    else:
        first = last = None
        days = None

    if errors:
        detail = (
            f"{errors} ERROR/CRITICAL entr{'y' if errors == 1 else 'ies'} in {source_desc} ({lines} line(s) scanned)"
        )
    elif days is None:
        detail = f"No ERROR/CRITICAL entries in {source_desc}, but no timestamp could be read from it"
    else:
        detail = f"No ERROR/CRITICAL entries in {source_desc} ({lines} line(s) scanned)"
    if unparsed:
        detail += f"; {unparsed} line(s) did not parse"

    return PaperTradingEvidence(
        source=files[0],
        kind=kind,
        errors=errors,
        lines=lines,
        first=first,
        last=last,
        days=days,
        distinct_days=len({stamp.date() for stamp in stamps}),
        detail=detail,
    )


def _count_execution_errors(log_dir: Path | None = None) -> int:
    """ERROR/CRITICAL count, or **-1 when there is no log to read**.

    The sentinel matters: this returned ``0`` for a missing log until
    2026-10-08, which is what made the check pass vacuously.
    """
    evidence = _read_paper_trading_evidence(log_dir)
    return -1 if evidence.errors is None else evidence.errors


def _estimate_paper_trading_days(log_dir: Path | None = None) -> int:
    """Days spanned by logged evidence, or **-1 when there is none**."""
    evidence = _read_paper_trading_evidence(log_dir)
    return -1 if evidence.days is None else evidence.days


def _data_csv_advisory() -> str:
    """Report the newest shipped price CSV — as an advisory, never as evidence.

    This replaces a fallback that returned ``0`` from both of its branches and
    named ``data/XAU_USD_H1.csv``, a file the repo does not ship (it ships
    ``data/XAUUSD_*.csv``). A fresh CSV shows market data is current; it does
    not show that paper trading ran, so it cannot count towards the 30 days.
    """
    try:
        candidates = sorted(_DATA_DIR.glob("XAUUSD_*.csv")) + sorted(_DATA_DIR.glob("XAU_USD_*.csv"))
        if not candidates:
            return ""
        newest = max(candidates, key=lambda p: p.stat().st_mtime)
        age = (datetime.now() - datetime.fromtimestamp(newest.stat().st_mtime)).days
        return (
            f"NOTE: {newest.name} was last modified {age} day(s) ago. Fresh market data does "
            "not demonstrate that paper trading ran and does not count towards the 30 days."
        )
    except Exception as _exc:  # pragma: no cover - advisory only
        logger.debug("Suppressed exception: %s", _exc)
        return ""


def _check(label: str, ok: bool, detail: str = "") -> bool:
    status = "✓" if ok else "✗"
    msg = f"  {status} {label}"
    if detail:
        msg += f"\n      {detail}"
    logger.info(msg)
    return ok


def run_checks(force: bool = False) -> dict:
    """Run all prerequisite checks. Returns dict of {check_name: passed}."""
    results = {}
    logger.info("\nLive Trading Prerequisites")
    logger.info("=" * 50)

    # ── 1. OANDA credentials ──────────────────────────────────────────────────
    api_key = os.getenv("OANDA_API_KEY") or os.getenv("BROKER_OANDA_TOKEN") or ""
    account_id = os.getenv("OANDA_ACCOUNT_ID") or os.getenv("BROKER_OANDA_ACCOUNT") or ""
    results["oanda_key"] = _check(
        "OANDA_API_KEY set",
        bool(api_key),
        "" if api_key else "Set OANDA_API_KEY in .env",
    )
    results["oanda_account"] = _check(
        "OANDA_ACCOUNT_ID set",
        bool(account_id),
        "" if account_id else "Set OANDA_ACCOUNT_ID in .env",
    )

    # ── 2. Practice flag must be explicitly set to false ──────────────────────
    practice = os.getenv("OANDA_PRACTICE", "true").lower()
    results["practice_flag"] = _check(
        "OANDA_PRACTICE=false in .env",
        practice == "false",
        "Set OANDA_PRACTICE=false in .env to enable live orders" if practice != "false" else "",
    )

    # ── 3. Risk limits configured ─────────────────────────────────────────────
    max_pos = os.getenv("RISK_MAX_POSITION_SIZE_PCT", "")
    max_dd = os.getenv("RISK_MAX_DRAWDOWN_PCT", "")
    results["risk_limits"] = _check(
        "Risk limits configured",
        bool(max_pos and max_dd),
        "Set RISK_MAX_POSITION_SIZE_PCT and RISK_MAX_DRAWDOWN_PCT in .env"
        if not (max_pos and max_dd)
        else f"position_size={max_pos} max_drawdown={max_dd}",
    )

    # ── 4. Paper trading duration ─────────────────────────────────────────────
    # Read the evidence once; check 5 measures the same files.
    evidence = _read_paper_trading_evidence()

    if force:
        results["paper_duration"] = _check(
            f"Paper trading ≥ {_MIN_PAPER_DAYS} days",
            True,
            "--force flag set, skipping duration check",
        )
    elif evidence.days is None:
        results["paper_duration"] = _check(
            f"Paper trading ≥ {_MIN_PAPER_DAYS} days",
            False,
            evidence.detail,
        )
    else:
        days = evidence.days
        if days < _MIN_PAPER_DAYS:
            detail = (
                f"{days} day(s) spanned by logged evidence, "
                f"{evidence.distinct_days} day(s) with activity — need "
                f"{_MIN_PAPER_DAYS - days} more. {evidence.detail}"
            )
            advisory = _data_csv_advisory()
            if advisory:
                detail = f"{detail}\n      {advisory}"
        else:
            detail = (
                f"{days} day(s) spanned by logged evidence, "
                f"{evidence.distinct_days} day(s) with activity. {evidence.detail}"
            )
        results["paper_duration"] = _check(
            f"Paper trading ≥ {_MIN_PAPER_DAYS} days",
            days >= _MIN_PAPER_DAYS,
            detail,
        )

    # ── 5. No execution errors in logs ────────────────────────────────────────
    # No log is not a clean log: with no evidence this check FAILS.
    results["no_errors"] = _check(
        "Zero execution errors in paper trading logs",
        evidence.errors == 0,
        evidence.detail,
    )

    # ── 6. OANDA API reachable ────────────────────────────────────────────────
    if api_key and account_id:
        reachable = _test_oanda_connection(api_key, account_id, practice=False)
        results["oanda_reachable"] = _check(
            "OANDA live API reachable",
            reachable,
            "" if reachable else "Run: python scripts/validate_oanda.py --live",
        )
    else:
        results["oanda_reachable"] = _check(
            "OANDA live API reachable",
            False,
            "Cannot test — credentials not set",
        )

    return results


def _test_oanda_connection(api_key: str, account_id: str, practice: bool) -> bool:
    """Quick connectivity test to OANDA live endpoint."""
    try:
        import requests

        base = "https://api-fxpractice.oanda.com" if practice else "https://api-fxtrade.oanda.com"
        r = requests.get(
            f"{base}/v3/accounts/{account_id}/summary",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=8,
        )
        return r.status_code == 200
    except Exception:
        return False


def enable_live_trading() -> None:
    """Write FEATURE_LIVE_TRADING=true to .env."""
    if not _ENV_PATH.exists():
        logger.info("\n✗ .env not found at %s", _ENV_PATH)
        logger.info(
            "  Generate it first: python scripts/bootstrap_dev.py (local) or "
            "python3 scripts/bootstrap_env.py --domain <domain> (production)"
        )
        sys.exit(1)

    content = _ENV_PATH.read_text()

    if "FEATURE_LIVE_TRADING=true" in content:
        logger.info("\n  FEATURE_LIVE_TRADING is already true in .env")
        return

    if "FEATURE_LIVE_TRADING=false" in content:
        content = content.replace("FEATURE_LIVE_TRADING=false", "FEATURE_LIVE_TRADING=true")
    elif "FEATURE_LIVE_TRADING=" in content:
        content = re.sub(r"FEATURE_LIVE_TRADING=.*", "FEATURE_LIVE_TRADING=true", content)
    else:
        content += "\nFEATURE_LIVE_TRADING=true\n"

    _ENV_PATH.write_text(content)
    logger.info("\n✓ FEATURE_LIVE_TRADING=true written to .env")
    logger.info("\nNext steps:")
    logger.info("  1. Restart the app: python app.py")
    logger.info("  2. Start with minimum position size ($100 max)")
    logger.info("  3. Monitor every order at /api/trading/positions")
    logger.info("  4. Set RISK_MAX_POSITION_SIZE_PCT=0.001 for the first week")


def main() -> None:
    # Without this every _check() line is dropped: logger.info output has no
    # handler at default level, so the operator saw only "N check(s) failed"
    # with no indication of which. (Same defect repaired in security_audit.py.)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    parser = argparse.ArgumentParser(description="Safety gate for enabling live trading")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Run checks only, do not modify .env",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Skip 30-day paper trading check (dev/testing only)",
    )
    args = parser.parse_args()

    results = run_checks(force=args.force)
    all_passed = all(results.values())

    logger.info("")
    if not all_passed:
        failed = [k for k, v in results.items() if not v]
        logger.error("✗ %s check(s) failed. Fix them before enabling live trading.", len(failed))
        logger.info("\nSee docs/oanda_paper_trading_setup.md for setup instructions.")
        sys.exit(1)

    logger.info("✓ All checks passed.")

    if args.check_only:
        logger.info("\n(--check-only: .env not modified)")
        return

    # Require explicit confirmation
    logger.info("\n" + "!" * 60)
    logger.warning("WARNING: Live trading uses REAL MONEY.")
    logger.info("Start with the minimum position size ($100 max).")
    logger.info("!" * 60)
    logger.info('\nType exactly: "%s"', _CONFIRM_PHRASE)
    logger.info("(or Ctrl+C to cancel)\n")

    try:
        user_input = input("> ").strip()
    except (KeyboardInterrupt, EOFError):
        logger.info("\nCancelled.")
        sys.exit(0)

    if user_input != _CONFIRM_PHRASE:
        logger.info('\n✗ Confirmation phrase did not match. Expected: "%s"', _CONFIRM_PHRASE)
        sys.exit(1)

    enable_live_trading()


if __name__ == "__main__":
    main()
