"""Read-only reconciliation for the wallet opening entry (A20, step 1).

The owner's answer (2026-10-24) is one reconciled opening entry per account,
taken from the last balance users were shown, with a report of every change
produced before anything is posted.

This module produces that report. It never writes. Posting (step 2) is run by
the operator against production, and the displayed-balance switch (step 3)
waits for step 2. Until then the displayed balance is unchanged.

Rules, each held by a test:

* An account with no ledger rows gets its shown balance as the proposed
  opening entry.
* An account with ledger rows gets ``shown - ledger`` as the adjustment, so
  the ledger ends at the balance the user was shown.
* A shown balance that is missing, negative, non-finite, or in a different
  currency from the ledger is ``needs_review``, not a zero. Unmeasured is
  absent, never zero.
* A ledger account with no shown snapshot is ``no_shown_balance`` and is not
  proposed.
* Two shown rows for the same account and wallet type are ``needs_review``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

STATUS_PROPOSED = "proposed"  # ledger empty: opening = shown balance
STATUS_ADJUST = "adjust"  # ledger has rows: adjustment = shown - ledger
STATUS_NO_SHOWN = "no_shown_balance"  # ledger rows, no snapshot: not proposed
STATUS_REVIEW = "needs_review"  # cannot be proposed without a human

UNKNOWN_WALLET_TYPE = "unknown"


@dataclass(frozen=True)
class ShownBalance:
    user_id: str
    wallet_type: str
    amount: Decimal | None
    currency: str
    as_of: str
    raw: str = ""  # the value as exported, kept so a reviewer can see what was read


@dataclass(frozen=True)
class LedgerState:
    user_id: str
    wallet_type: str
    balance: Decimal
    currency: str
    rows: int


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite():
        return None
    return d


def load_shown_balances(path: str | Path) -> list[ShownBalance]:
    """Read the displayed-balance snapshot, one JSON object per line.

    Required keys: ``user_id``, ``amount``, ``currency``. Optional:
    ``wallet_type`` (default ``subscription``), ``as_of``. An ``amount`` that
    does not parse is kept as ``None`` so the reconciliation flags the row.
    """
    out: list[ShownBalance] = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        obj = json.loads(line)
        for key in ("user_id", "amount", "currency"):
            if key not in obj:
                raise ValueError(f"{path}:{line_no}: missing required key {key!r}")
        out.append(
            ShownBalance(
                user_id=str(obj["user_id"]),
                wallet_type=str(obj.get("wallet_type") or "subscription"),
                amount=_decimal(obj["amount"]),
                currency=str(obj["currency"]).upper(),
                as_of=str(obj.get("as_of") or ""),
                raw=str(obj["amount"]),
            )
        )
    return out


def load_ledger_state(session_factory) -> list[LedgerState]:
    """Read the current ledger state per account and wallet type. SELECT only.

    The balance is the ``balance_after`` of the newest row for that account and
    wallet type. The wallet type is stored in ``notes``.
    """
    from database.models import WalletTransaction

    latest: dict[tuple[str, str], tuple[int, LedgerState]] = {}
    counts: dict[tuple[str, str], int] = {}
    with session_factory() as session:
        query = session.query(WalletTransaction).order_by(WalletTransaction.id)
        for row in query.yield_per(1000):
            key = (str(row.user_id), str(row.notes or UNKNOWN_WALLET_TYPE))
            counts[key] = counts.get(key, 0) + 1
            latest[key] = (
                int(row.id),
                LedgerState(
                    user_id=key[0],
                    wallet_type=key[1],
                    balance=Decimal(str(row.balance_after)),
                    currency=str(row.currency or "USD").upper(),
                    rows=0,
                ),
            )
    return [replace_rows(state, counts[key]) for key, (_, state) in latest.items()]


def replace_rows(state: LedgerState, rows: int) -> LedgerState:
    return LedgerState(state.user_id, state.wallet_type, state.balance, state.currency, rows)


def reconcile(shown: list[ShownBalance], ledger: list[LedgerState]) -> dict[str, Any]:
    """Build the report. Pure: no I/O, no writes."""
    shown_by_key: dict[tuple[str, str], list[ShownBalance]] = {}
    for s in shown:
        shown_by_key.setdefault((s.user_id, s.wallet_type), []).append(s)
    ledger_by_key = {(s.user_id, s.wallet_type): s for s in ledger}

    entries: list[dict[str, Any]] = []
    for key in sorted(set(shown_by_key) | set(ledger_by_key)):
        user_id, wallet_type = key
        entry: dict[str, Any] = {
            "user_id": user_id,
            "wallet_type": wallet_type,
            "shown_balance": None,
            "shown_currency": None,
            "ledger_balance": None,
            "ledger_currency": None,
            "ledger_rows": 0,
            "proposed_amount": None,
            "status": None,
            "reason": "",
        }
        snapshots = shown_by_key.get(key, [])
        ledg = ledger_by_key.get(key)
        if ledg is not None:
            entry["ledger_balance"] = str(ledg.balance)
            entry["ledger_currency"] = ledg.currency
            entry["ledger_rows"] = ledg.rows

        if len(snapshots) > 1:
            entry["status"] = STATUS_REVIEW
            entry["reason"] = f"{len(snapshots)} shown rows for this account and wallet type"
            entries.append(entry)
            continue

        if not snapshots:
            entry["status"] = STATUS_NO_SHOWN
            entry["reason"] = "ledger has rows but no displayed-balance snapshot exists"
            entries.append(entry)
            continue

        s = snapshots[0]
        entry["shown_balance"] = None if s.amount is None else str(s.amount)
        entry["shown_currency"] = s.currency
        if s.amount is None:
            entry["status"] = STATUS_REVIEW
            entry["reason"] = f"shown amount {s.raw!r} is not a finite number"
            entries.append(entry)
            continue
        if s.amount < 0:
            entry["status"] = STATUS_REVIEW
            entry["reason"] = "shown balance is negative"
            entries.append(entry)
            continue
        if ledg is not None and ledg.currency != s.currency:
            entry["status"] = STATUS_REVIEW
            entry["reason"] = f"currency mismatch: ledger {ledg.currency}, shown {s.currency}"
            entries.append(entry)
            continue

        if ledg is None:
            entry["status"] = STATUS_PROPOSED
            entry["proposed_amount"] = str(s.amount)
            entry["reason"] = "no ledger rows: opening entry equals the shown balance"
        else:
            entry["status"] = STATUS_ADJUST
            entry["proposed_amount"] = str(s.amount - ledg.balance)
            entry["reason"] = "adjustment makes the ledger end at the shown balance"
        entries.append(entry)

    counts: dict[str, int] = {}
    for e in entries:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    return {
        "mode": "read_only",
        "writes_performed": False,
        "accounts": len(entries),
        "counts": counts,
        "entries": entries,
    }


def to_jsonable(report: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe copy of a report. Values are already strings."""
    return json.loads(json.dumps(report))


__all__ = [
    "LedgerState",
    "ShownBalance",
    "STATUS_ADJUST",
    "STATUS_NO_SHOWN",
    "STATUS_PROPOSED",
    "STATUS_REVIEW",
    "load_ledger_state",
    "load_shown_balances",
    "reconcile",
    "to_jsonable",
]
