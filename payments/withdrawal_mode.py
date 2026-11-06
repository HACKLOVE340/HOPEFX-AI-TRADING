"""One definition of WITHDRAWAL_DEBITS_LEDGER, read by every path that must agree on it.

When the flag is on, a withdrawal is recorded in and refused against the fiat
wallet ledger (`payments/wallet.py`, ADR 0021). The balance a user is shown must
then come from that same ledger, or the shown number and the refusal disagree
(BALANCE-SOURCE-SPLIT). Two copies of this parsing would drift, so there is one.

The default is off. Turning it on before the ledger holds the balances users
have is an outage that looks like a money bug; see the reconciliation gate in
docs/audit/plans/2026-09-18-wallet-becomes-the-ledger.md.
"""

from __future__ import annotations

import os

WITHDRAWAL_DEBITS_LEDGER_ENV = "WITHDRAWAL_DEBITS_LEDGER"
_TRUE_VALUES = ("true", "1", "yes")


def withdrawals_debit_ledger() -> bool:
    """True when withdrawals are recorded in, and checked against, the wallet ledger."""
    return os.getenv(WITHDRAWAL_DEBITS_LEDGER_ENV, "false").strip().lower() in _TRUE_VALUES
