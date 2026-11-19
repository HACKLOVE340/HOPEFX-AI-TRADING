# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One account identity, resolved the same way by every writer.

Why this module exists
----------------------
Three call sites named the same account three different ways:

* the REST route passed the USER's id (`user.sub`),
* the executor passed `broker.account_id` or the literal ``"default"``,
* reconciliation passed whatever the broker reported.

The ledger keys `account_id` as a STRING, so all three "worked" — they simply
created three separate books for one trader. `trades.account_id` is an INTEGER
foreign key into `accounts.id`, so the same three strings resolved to a row, a
different row and nothing at all. The visible damage is worse than a missing
link: a balance computed for one spelling of an account omits every posting
written under another, so a book can look balanced while half its activity is
somewhere else.

The rule
--------
A ledger account string is canonical when it is the `Account.account_id` value.
Everything else — a numeric PK, a `user_id`, a broker's own identifier — is an
ALIAS that resolves to that canonical string. One function resolves; every
writer calls it. Resolution never invents an account: an unknown identity comes
back unresolved, which the callers report rather than paper over.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: The legacy spelling used by the executor when it had no account. Kept
#: importable so callers can recognise and REJECT it rather than silently
#: creating a book that belongs to nobody.
LEGACY_DEFAULT = "default"

#: Why a resolution failed, so a caller can say something more useful than
#: "unknown account".
REASON_EMPTY = "no account identity was supplied"
REASON_NOT_FOUND = "the identity does not match any account"


@dataclass(frozen=True)
class AccountIdentity:
    """A resolved account, or the reason it could not be resolved."""

    ledger_account: str | None
    account_pk: int | None
    user_id: str | None
    resolved: bool
    reason: str | None = None

    def require(self) -> str:
        """The canonical ledger account, or raise — for writers that must have one.

        An unposted fill is recoverable through reconciliation; a fill posted to
        the wrong book is not, because it looks settled.
        """
        if not self.resolved or self.ledger_account is None:
            raise UnresolvedAccount(self.reason or REASON_NOT_FOUND)
        return self.ledger_account


class UnresolvedAccount(LookupError):
    """Raised when a writer demands a canonical account and none can be resolved."""


def resolve_account_identity(session: Any, identity: Any) -> AccountIdentity:
    """Resolve *identity* to the canonical ledger account string.

    Accepts, in order of preference:

    * an ``Account.account_id`` string — returned unchanged (already canonical),
    * a numeric ``Account.id`` primary key,
    * a ``user_id``,
    * ``None`` / empty — unresolved, never defaulted.

    The database is consulted only when the value cannot be canonical by
    inspection, so the common path costs one query and a call with the canonical
    string costs one.
    """
    if identity is None or (isinstance(identity, str) and not identity.strip()):
        return AccountIdentity(None, None, None, False, REASON_EMPTY)
    value = str(identity).strip()

    from database.models import Account

    # Already canonical: the account_id column IS the ledger vocabulary.
    found = session.query(Account).filter(Account.account_id == value).first()
    if found is not None:
        return AccountIdentity(str(found.account_id), int(found.id), getattr(found, "user_id", None), True)

    # A numeric primary key.
    if value.isdigit():
        found = session.query(Account).filter(Account.id == int(value)).first()
        if found is not None:
            return AccountIdentity(str(found.account_id), int(found.id), getattr(found, "user_id", None), True)

    # A user id. Ambiguity matters here: one user may hold several accounts, and
    # picking the first would silently post to whichever row the query planner
    # returned. Report unresolved instead of guessing.
    matches = session.query(Account).filter(Account.user_id == value).all()
    if len(matches) == 1:
        only = matches[0]
        return AccountIdentity(str(only.account_id), int(only.id), getattr(only, "user_id", None), True)
    if len(matches) > 1:
        return AccountIdentity(
            None,
            None,
            value,
            False,
            f"{len(matches)} accounts belong to user {value!r}; the identity is ambiguous and posting "
            "to the first one would be a guess",
        )

    return AccountIdentity(None, None, None, False, f"{REASON_NOT_FOUND}: {value!r}")


def same_book(session: Any, left: Any, right: Any) -> bool:
    """True when two identities name the SAME account.

    This is the check reconciliation and the writers need: comparing the raw
    strings is what let three spellings of one account look like three accounts,
    and comparing resolved rows is what catches the opposite error — two strings
    that look different but name one book.
    """
    a = resolve_account_identity(session, left)
    b = resolve_account_identity(session, right)
    if a.resolved and b.resolved:
        return a.account_pk == b.account_pk
    # Unresolved identities are only "the same" when they are literally equal;
    # anything else would be an assumption about a book that may not exist.
    return str(left) == str(right)
