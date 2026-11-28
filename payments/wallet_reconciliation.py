"""One-time reconciliation: give every existing balance a ledger row that explains it.

The problem this solves, stated as the register states it (`BALANCE-SOURCE-SPLIT`):
the number a user is shown came from the broker or the subscription manager, while
the number a withdrawal is checked against comes from `wallet_transactions`. Turning
on `WITHDRAWAL_DEBITS_LEDGER` before the ledger knows about existing balances would
refuse a user who has funds, with a 402 — an outage that looks like a money bug, and
whose cheapest "fix" is to weaken the check that is actually correct.

So the ledger is seeded, once, and the seeding leaves a record. Two properties make
that safe to run against production:

**It is idempotent.** A user whose ledger already holds any row is skipped, whatever
the plan says. The second run changes nothing, so a crash halfway through is fixed by
running it again rather than by hand-editing balances.

**Every seed records where it came from.** The row is written through
`WalletManager.credit_wallet` with `transaction_type="opening_balance"` and
`reference="reconciliation:<source>"`, so the history explains the number instead of
the number appearing from nowhere. A seed whose legacy figure could not be
established is not written at all: an unattributed opening balance is
indistinguishable from money invented by the reconciler.

The application step is deliberately a script, not an HTTP route. It writes money
records for every account at once, and a route that does that is one compromised
session away from rewriting every balance on the platform. `scripts/wallet_reconciliation.py`
is dry-run by default and needs `--apply --confirm <token>` to write.

Order of operations, which is the owner's decision of 2026-11-04 and not this
module's to change:

1. This plan, reviewed. Every candidate shows amount, source and whether it will be
   skipped.
2. `--apply`, which writes the seeds.
3. `--readiness`, which must report zero unmatured wallets.
4. Only then `WITHDRAWAL_DEBITS_LEDGER=true`.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = [
    "AUTO_RECONCILE_ENV",
    "AUTO_RECONCILE_DRY_RUN_ENV",
    "OPENING_BALANCE_TYPE",
    "LegacyBalance",
    "OpeningSeed",
    "ReconciliationReport",
    "apply",
    "auto_reconcile",
    "broker_label",
    "is_simulated_broker",
    "plan",
    "plan_simulated_seed_reversals",
    "reverse_simulated_seeds",
    "readiness",
]

#: Automatic reconciliation: the owner's answer to `BALANCE-SOURCE-SPLIT`, second
#: half. The operator step (export, review, `--apply`, then flip a flag) needed the
#: broker balances only the operator could read — which meant the split stayed open
#: until somebody remembered. The ledger is instead seeded the first time a balance
#: is read, from whichever broker answered, and the write is the same one-time,
#: attributed, idempotent write the script performs.
AUTO_RECONCILE_ENV = "WALLET_AUTO_RECONCILE"
AUTO_RECONCILE_DRY_RUN_ENV = "WALLET_AUTO_RECONCILE_DRY_RUN"

_TRUE = ("true", "1", "yes")

#: Transaction type written for a seeded opening balance. Named rather than
#: inlined so the ledger can be queried for "how was this balance established".
OPENING_BALANCE_TYPE = "opening_balance"

#: Sources a legacy figure may come from. A seed records which one it used.
KNOWN_SOURCES = ("broker", "subscription_manager")

#: Refused as a source: the figure was not established, so it is not seeded.
UNKNOWN_SOURCE = "unknown"


def _cents(value: Decimal) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LegacyBalance:
    """What a pre-ledger source says the user has, and whether it said anything.

    ``amount`` is ``None`` when the source could not establish a figure. That is
    not zero: a broker that timed out has told us nothing, and seeding 0.00 from it
    would silently confiscate the difference.
    """

    user_id: str
    amount: Decimal | None
    source: str
    detail: str = ""
    #: Which concrete thing answered — a broker class, not the word "broker".
    #: Recorded on the ledger row so "where did this balance come from" has an
    #: answer after the process that read it is gone.
    attribution: str = ""
    #: True when the figure came from a paper/simulated broker. Simulated money is
    #: never seeded into the real wallet ledger: once there it is the balance a
    #: withdrawal is checked against.
    simulated: bool = False

    @property
    def established(self) -> bool:
        return self.amount is not None and self.source in KNOWN_SOURCES


@dataclass(frozen=True)
class OpeningSeed:
    """One decision about one user, with the reason it was taken."""

    user_id: str
    amount: Decimal | None
    source: str
    skip_reason: str = ""
    detail: str = ""
    attribution: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "amount": str(self.amount) if self.amount is not None else None,
            "source": self.source,
            "attribution": self.attribution,
            "reference": self.reference,
        }

    @property
    def reference(self) -> str:
        """What the ledger row will cite, broker class included when known."""
        return f"reconciliation:{self.source}" + (f":{self.attribution}" if self.attribution else "")

    @property
    def will_apply(self) -> bool:
        return not self.skip_reason and self.amount is not None and self.amount > Decimal("0.00")


@dataclass
class ReconciliationReport:
    """What an apply run did, in the terms an operator needs to check it."""

    applied: list[OpeningSeed] = field(default_factory=list)
    skipped: list[OpeningSeed] = field(default_factory=list)
    failed: list[tuple[OpeningSeed, str]] = field(default_factory=list)

    @property
    def written(self) -> int:
        return len(self.applied)

    def as_dict(self) -> dict[str, Any]:
        return {
            "written": len(self.applied),
            "skipped": len(self.skipped),
            "failed": len(self.failed),
            "applied": [{"user_id": s.user_id, "amount": str(s.amount), "source": s.source} for s in self.applied],
            "skipped_detail": [{"user_id": s.user_id, "reason": s.skip_reason} for s in self.skipped],
            "failures": [{"user_id": s.user_id, "error": err} for s, err in self.failed],
        }


def plan(
    wallet_manager: Any,
    candidates: Iterable[LegacyBalance],
) -> list[OpeningSeed]:
    """Decide, per user, whether to seed and from what. Writes nothing.

    Each skip names its own reason so a reviewed plan can be argued with before
    anything is written:

    * ``ledger already holds history`` — the idempotency guard. Not "already
      reconciled" (a deposit is not a reconciliation), just "do not double-count".
    * ``no source established this balance`` — an unattributed seed is
      indistinguishable from invented money.
    * ``negative balance`` — a debit cannot be created here; an overdrawn account
      needs a human, not a reconciler.
    * ``nothing to seed`` — a zero opening row would add a row and explain nothing.
    """
    seeds: list[OpeningSeed] = []
    for candidate in candidates:
        user_id = candidate.user_id
        if not user_id:
            seeds.append(
                OpeningSeed(
                    user_id="",
                    amount=None,
                    source=candidate.source,
                    skip_reason="candidate has no user id",
                )
            )
            continue
        if wallet_manager.has_ledger_history(user_id):
            seeds.append(
                OpeningSeed(
                    user_id=user_id,
                    amount=candidate.amount,
                    source=candidate.source,
                    skip_reason="ledger already holds history",
                )
            )
            continue
        if candidate.simulated or _names_a_simulated_broker(candidate.attribution):
            seeds.append(
                OpeningSeed(
                    user_id=user_id,
                    amount=candidate.amount,
                    source=candidate.source,
                    skip_reason="simulated broker balance is not money; never seeded",
                    detail=candidate.detail,
                    attribution=candidate.attribution,
                )
            )
            continue
        if not candidate.established or candidate.amount is None:
            seeds.append(
                OpeningSeed(
                    user_id=user_id,
                    amount=candidate.amount,
                    source=candidate.source,
                    skip_reason="no source established this balance",
                    detail=candidate.detail,
                    attribution=candidate.attribution,
                )
            )
            continue
        amount = _cents(candidate.amount)
        if amount < Decimal("0.00"):
            seeds.append(
                OpeningSeed(
                    user_id=user_id,
                    amount=amount,
                    source=candidate.source,
                    skip_reason="negative balance",
                )
            )
            continue
        if amount == Decimal("0.00"):
            seeds.append(
                OpeningSeed(
                    user_id=user_id,
                    amount=amount,
                    source=candidate.source,
                    skip_reason="nothing to seed",
                )
            )
            continue
        seeds.append(
            OpeningSeed(
                user_id=user_id,
                amount=amount,
                source=candidate.source,
                detail=candidate.detail,
                attribution=candidate.attribution,
            )
        )
    return seeds


def apply(wallet_manager: Any, seeds: Sequence[OpeningSeed]) -> ReconciliationReport:
    """Write the seeds that `plan` marked. Re-checks each user before writing.

    The per-user history check is repeated here rather than trusted from the plan:
    a plan can be minutes old, and the failure mode of seeding twice is a user with
    twice their money. A write that the wallet refuses is reported, not retried and
    not rounded up.
    """
    report = ReconciliationReport()
    for seed in seeds:
        if not seed.will_apply:
            report.skipped.append(seed)
            continue
        if wallet_manager.has_ledger_history(seed.user_id):
            report.skipped.append(
                OpeningSeed(
                    user_id=seed.user_id,
                    amount=seed.amount,
                    source=seed.source,
                    skip_reason="ledger gained history before the write",
                )
            )
            continue
        try:
            ok, message, _txn = wallet_manager.credit_wallet(
                seed.user_id,
                seed.amount,
                transaction_type=OPENING_BALANCE_TYPE,
                method="reconciliation",
                reference=seed.reference,
            )
        except Exception as exc:  # pragma: no cover - wallet call is guarded
            report.failed.append((seed, str(exc)))
            continue
        if ok:
            report.applied.append(seed)
        else:
            report.failed.append((seed, message))
    return report


_SIMULATED_NAME_MARKERS = ("paper", "simulat", "mock", "fake", "demo", "sandbox")


def _names_a_simulated_broker(attribution: str) -> bool:
    """True when a broker class name says it is not a real venue (PaperTradingBroker, ...)."""
    name = (attribution or "").lower()
    return any(marker in name for marker in _SIMULATED_NAME_MARKERS)


def is_simulated_broker(broker: Any) -> bool:
    """True when *broker* trades simulated money: its balance must never seed a real wallet.

    Recognised by an explicit ``is_paper`` / ``simulated`` / ``paper`` attribute,
    or by the name of its class or any base class (``PaperTradingBroker`` and its
    subclasses). Read by name because `payments` may not import `brokers`
    (package register).
    """
    if broker is None:
        return False
    for attr in ("is_paper", "simulated", "paper"):
        value = getattr(broker, attr, None)
        if isinstance(value, bool) and value:
            return True
    return any(_names_a_simulated_broker(cls.__name__) for cls in type(broker).__mro__)


def broker_label(broker: Any) -> str:
    """The broker's class name, for attribution; empty when there is no broker.

    "broker" is enough to say a broker answered. It is not enough to say *which*,
    and an OANDA balance and a MetaTrader balance are different claims about the
    same account. The class name is the cheapest honest attribution available
    without asking the venue itself.
    """
    if broker is None:
        return ""
    name = type(broker).__name__
    return name if name and name != "object" else ""


def auto_reconcile(
    wallet_manager: Any,
    candidates: Iterable[LegacyBalance],
    *,
    apply_writes: bool | None = None,
    dry_run: bool | None = None,
) -> dict[str, Any]:
    """Seed unattributed balances now, from whatever source answered.

    Runs the same `plan` + `apply` the script runs, for one account at a time,
    from the read path. The properties that made the script safe are the ones
    that make this safe, and they are not re-implemented here:

    * idempotent — `apply` re-checks history before every write, so a second read
      writes nothing, and a crash between reads is fixed by reading again;
    * attributed — the row cites the source and, where known, the broker class;
    * refusing — a balance no source established is never seeded, because an
      unattributed opening balance is indistinguishable from invented money.

    ``dry_run`` reports what would be written and writes nothing, so an operator
    can watch the first read without moving money. Both switches default from the
    environment and can be overridden per call by the tests.
    """
    enabled = (
        apply_writes if apply_writes is not None else os.getenv(AUTO_RECONCILE_ENV, "true").strip().lower() in _TRUE
    )
    observing = (
        dry_run if dry_run is not None else os.getenv(AUTO_RECONCILE_DRY_RUN_ENV, "false").strip().lower() in _TRUE
    )
    seeds = plan(wallet_manager, candidates)
    result: dict[str, Any] = {
        "enabled": enabled,
        "dry_run": observing,
        "would_write": [s.as_dict() for s in seeds if s.will_apply],
        "written": 0,
        "skipped": [{"user_id": s.user_id, "reason": s.skip_reason} for s in seeds if s.skip_reason],
        "failed": [],
    }
    if not enabled or observing:
        return result
    report = apply(wallet_manager, [s for s in seeds if s.will_apply])
    result["written"] = report.written
    result["failed"] = [{"user_id": s.user_id, "error": err} for s, err in report.failed]
    result["skipped"].extend({"user_id": s.user_id, "reason": s.skip_reason} for s in report.skipped)
    return result


def readiness(wallet_manager: Any, user_ids: Sequence[str]) -> dict[str, Any]:
    """How many accounts the ledger can speak for. Zero unmatured is the gate.

    `WITHDRAWAL_DEBITS_LEDGER` may be turned on when this reports
    ``ready: true``. Until then, turning it on refuses exactly the users counted
    under ``unmatured``.
    """
    unmatured = [uid for uid in user_ids if not wallet_manager.has_ledger_history(uid)]
    return {
        "accounts": len(user_ids),
        "matured": len(user_ids) - len(unmatured),
        "unmatured": len(unmatured),
        "ready": not unmatured,
        "unmatured_users": unmatured,
    }


# ── Reversing opening balances that were seeded from simulated money ──────────
#
# Before 2a3c8cdf4 a balance READ seeded the wallet from whichever broker
# answered, a paper broker included, so dev stacks hold `opening_balance` rows of
# simulated money (reference `reconciliation:broker:PaperTradingBroker`). Rows are
# never deleted: each one is answered by a REVERSAL debit that cites it
# (`reference = "reversal:<transaction_id>"`), so the history keeps both the
# mistake and its correction. `scripts/reverse_simulated_wallet_seeds.py` runs
# this; it is dry-run by default.

REVERSAL_TYPE = "reversal"


def _reversal_reference(transaction_id: str) -> str:
    return f"reversal:{transaction_id}"


def plan_simulated_seed_reversals(session_factory: Any) -> list[dict[str, Any]]:
    """Every opening-balance row seeded from a simulated broker, and whether it is already reversed.

    Read-only. A row qualifies when its type is `opening_balance` and its reference
    names a simulated broker class (`reconciliation:broker:<Class>`).
    """
    from database.models import WalletTransaction

    with session_factory() as session:
        rows = (
            session.query(WalletTransaction)
            .filter(WalletTransaction.transaction_type == OPENING_BALANCE_TYPE)
            .order_by(WalletTransaction.id)
            .all()
        )
        candidates = []
        for row in rows:
            reference = row.reference or ""
            attribution = reference.split(":", 2)[2] if reference.startswith("reconciliation:broker:") else ""
            if not attribution or not _names_a_simulated_broker(attribution):
                continue
            reversed_already = (
                session.query(WalletTransaction.id)
                .filter(
                    WalletTransaction.user_id == row.user_id,
                    WalletTransaction.reference == _reversal_reference(row.transaction_id),
                )
                .first()
                is not None
            )
            candidates.append(
                {
                    "transaction_id": row.transaction_id,
                    "user_id": row.user_id,
                    "amount": str(Decimal(str(row.amount)).quantize(Decimal("0.01"))),
                    "wallet_type": row.notes,
                    "reference": reference,
                    "already_reversed": reversed_already,
                }
            )
        return candidates


def reverse_simulated_seeds(wallet_manager: Any, candidates: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Write one reversal debit per unreversed candidate. Never deletes a row.

    A reversal the wallet refuses (most often: part of the simulated money has
    already been spent or withdrawn, so the balance is below the seed) is reported
    for a human, never forced through or partially applied.
    """
    reversed_rows: list[dict[str, Any]] = []
    refused: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for row in candidates:
        if row.get("already_reversed"):
            skipped.append({**row, "reason": "already reversed"})
            continue
        ok, message, _txn = wallet_manager.debit_wallet(
            row["user_id"],
            Decimal(row["amount"]),
            wallet_type=row.get("wallet_type") or "subscription",
            transaction_type=REVERSAL_TYPE,
            reference=_reversal_reference(row["transaction_id"]),
        )
        (reversed_rows if ok else refused).append({**row, "message": message})
    return {"reversed": reversed_rows, "refused": refused, "skipped": skipped}
