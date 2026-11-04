"""One definition of WITHDRAWAL_DEBITS_LEDGER, read by every path that must agree on it.

When the flag is on, a withdrawal is recorded in and refused against the fiat
wallet ledger (`payments/wallet.py`, ADR 0021). The balance a user is shown must
then come from that same ledger, or the shown number and the refusal disagree
(BALANCE-SOURCE-SPLIT). Two copies of this parsing would drift, so there is one.

The default is off. Turning it on before the ledger holds the balances users
have is an outage that looks like a money bug; see the reconciliation gate in
docs/audit/plans/2026-09-18-wallet-becomes-the-ledger.md.

**Owner decision 2026-11-04 (second half of BALANCE-SOURCE-SPLIT):** the gate
applies itself per account instead of waiting for an operator to flip a global
flag. `withdrawals_debit_ledger()` still answers "was it set explicitly", and
`resolve_withdrawal_mode()` answers "should *this* withdrawal go through the
ledger", which is the question the caller actually has:

* an explicit `WITHDRAWAL_DEBITS_LEDGER` wins either way — including an explicit
  `false`, because an operator saying no must not be overruled by a heuristic;
* otherwise the ledger is used for an account that has ledger history, and the
  legacy path for an account that does not.

That is the same condition `payments/wallet_reconciliation.py::readiness`
aggregates, evaluated where the harm would happen. The reason the flag shipped
off was that turning it on globally refused users whose ledger could not speak
for them — the refusal was the outage. Deciding per account means the account
that cannot be refused keeps working, and the account that can is measured
against the same rows the display reads.
"""

from __future__ import annotations

import os
from typing import Any

WITHDRAWAL_DEBITS_LEDGER_ENV = "WITHDRAWAL_DEBITS_LEDGER"
_TRUE_VALUES = ("true", "1", "yes")
_FALSE_VALUES = ("false", "0", "no")


def _parse(raw: str) -> bool | None:
    """Three answers, not two: on, off, and unset."""
    value = raw.strip().lower()
    if value in _TRUE_VALUES:
        return True
    if value in _FALSE_VALUES:
        return False
    return None


def withdrawals_debit_ledger() -> bool:
    """True when the flag was set on. Says nothing about the auto mode."""
    return os.getenv(WITHDRAWAL_DEBITS_LEDGER_ENV, "false").strip().lower() in _TRUE_VALUES


def resolve_withdrawal_mode(
    wallet_manager: Any = None,
    user_id: str | None = None,
) -> tuple[bool, str]:
    """Whether this withdrawal should be recorded in the ledger, and why.

    Returns ``(decision, reason)`` and never raises: a ledger that cannot be
    asked is treated as having no history, which keeps the pre-existing behaviour
    for that account and records the reason the decision was made on.
    """
    raw = os.getenv(WITHDRAWAL_DEBITS_LEDGER_ENV)
    if raw is not None and raw.strip() != "":
        parsed = _parse(raw)
        if parsed is True:
            return True, f"{WITHDRAWAL_DEBITS_LEDGER_ENV}=true (explicit)"
        if parsed is False:
            return False, f"{WITHDRAWAL_DEBITS_LEDGER_ENV}=false (explicit)"
        # An unreadable value is not permission. Named so it shows up in a log
        # rather than being silently treated as the default.
        return False, f"{WITHDRAWAL_DEBITS_LEDGER_ENV}={raw!r} is not a boolean; treated as off"

    if wallet_manager is None or not user_id:
        return False, "no ledger wired or no account named, so the flag's default applies"
    try:
        if wallet_manager.has_ledger_history(user_id):
            return True, "the ledger holds history for this account, so it can speak for it"
        return False, "the ledger holds no history for this account, so it cannot be refused against"
    except Exception as exc:  # pragma: no cover - wallet is defensive itself
        return False, f"the ledger could not be asked ({type(exc).__name__}: {exc})"
