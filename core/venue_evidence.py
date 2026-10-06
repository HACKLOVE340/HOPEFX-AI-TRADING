# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Evidence gate for moving the OANDA adapter from practice to real money."""

from __future__ import annotations

import hashlib
import os
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_EVIDENCE = ROOT / "docs" / "VENUE_EVIDENCE.toml"
_ADAPTER = ROOT / "brokers" / "oanda.py"


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _evidence_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.astimezone(UTC).date() if value.tzinfo else value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


def check_oanda_practice_evidence(
    *,
    evidence_path: Path | None = None,
    adapter_path: Path | None = None,
    today: date | None = None,
) -> tuple[bool, str]:
    """Verify a practice fill/reconciliation record against current adapter bytes.

    The record contains no credential or account number. It proves only the
    contract needed before real-money routing: the exact adapter version placed
    the requested side on OANDA practice, received a fill, attached brackets,
    and reconciled the resulting venue state.
    """
    configured = os.getenv("OANDA_VENUE_EVIDENCE_PATH", "").strip()
    path = evidence_path or (Path(configured).expanduser() if configured else _DEFAULT_EVIDENCE)
    adapter = adapter_path or _ADAPTER
    max_age_days = max(1, int(os.getenv("OANDA_VENUE_EVIDENCE_MAX_DAYS", "90")))

    if not path.exists():
        return False, (
            f"OANDA practice evidence missing at {path}. "
            "Run a controlled practice order and record the non-secret result before real-money activation."
        )
    if not adapter.exists():
        return False, f"OANDA adapter missing at {adapter}"

    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"OANDA practice evidence is unreadable: {exc}"

    record = data.get("oanda")
    if not isinstance(record, dict):
        return False, "OANDA practice evidence has no [oanda] record"

    required_text = ("order_id", "requested_side", "side_confirmed", "adapter_sha256")
    missing = [key for key in required_text if not str(record.get(key) or "").strip()]
    if missing:
        return False, "OANDA practice evidence missing fields: " + ", ".join(missing)

    if str(record.get("account_type") or "").strip().lower() != "practice":
        return False, "OANDA venue evidence must come from a practice account"

    requested = str(record["requested_side"]).strip().lower()
    confirmed = str(record["side_confirmed"]).strip().lower()
    if requested not in {"buy", "sell"} or confirmed != requested:
        return False, f"OANDA side evidence mismatch: requested={requested!r}, confirmed={confirmed!r}"

    for flag in ("fill_confirmed", "brackets_confirmed", "reconciled"):
        if record.get(flag) is not True:
            return False, f"OANDA practice evidence requires {flag}=true"

    verified_on = _evidence_date(record.get("verified_on"))
    if verified_on is None:
        return False, "OANDA practice evidence verified_on is missing or invalid"
    current = today or datetime.now(UTC).date()
    age = (current - verified_on).days
    if age < 0:
        return False, "OANDA practice evidence is dated in the future"
    if age > max_age_days:
        return False, f"OANDA practice evidence is {age} days old; maximum is {max_age_days}"

    actual_digest = _digest(adapter)
    recorded_digest = str(record["adapter_sha256"]).strip().lower()
    if recorded_digest != actual_digest:
        return False, (
            "OANDA adapter changed after the practice proof. "
            f"Evidence names {recorded_digest[:12]}…, current adapter is {actual_digest[:12]}…"
        )

    return True, (
        f"OANDA practice evidence verified: order={record['order_id']}, side={confirmed}, "
        f"adapter={actual_digest[:12]}…, age={age}d"
    )


__all__ = ["check_oanda_practice_evidence"]
