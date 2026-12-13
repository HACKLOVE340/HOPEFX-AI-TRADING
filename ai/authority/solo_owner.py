"""Solo-owner approvals: the one pinned owner account approving their own live orders and limits.

Directive 16 (``docs/ai/OWNER_DIRECTIVES.md``) says owner self-approval does not apply
to live trading: a live order, and standing limits for the engine, need a second
person. The owner, Hop, decided on 2026-12-13 that he is the only owner and admin
("I'm the only owner. It's a solo building hub.") and asked for a solo-owner rule in
its place. He accepted that change, ADR 0075, the same day.

So this module is the switch for that rule, and it is off. Self-approval of a live
order or of engine limits is allowed only when **both** hold:

* ``HOPEFX_SOLO_OWNER_APPROVALS=on`` (anything else is off), which the owner sets
  when he chooses to; accepting ADR 0075 did not turn it on; and
* the approving account is the pinned owner account
  (``security/owner_account.py``, ADR 0062 item 6), which nobody is until the
  root-owned pin file names it.

Even then every self-approval needs a fresh TOTP code, is for one exact order or
one set of limits, expires, is marked ``self_approved`` in the ledger, and a live
order must still fit the standing limits. Any other account, or the switch off,
keeps the two-person rule exactly as directive 16 has it.
"""

from __future__ import annotations

import logging
import os
from typing import Final

logger = logging.getLogger(__name__)

SWITCH: Final = "HOPEFX_SOLO_OWNER_APPROVALS"


def solo_mode_on() -> bool:
    """``True`` only for an explicit ``on``."""
    return os.getenv(SWITCH, "off").strip().lower() == "on"


def self_approval_allowed(actor: str | None) -> bool:
    """May *actor* approve their own live order or engine limits right now?"""
    if not solo_mode_on():
        return False
    subject = str(actor or "").strip()
    if not subject:
        return False
    try:
        from security.owner_account import is_pinned_owner
    except Exception as exc:  # cannot check the pin, so nobody is the owner
        logger.error("solo-owner approvals: owner pin unavailable (%s); refusing self-approval", exc)
        return False
    try:
        return bool(is_pinned_owner(subject))
    except Exception as exc:  # an unreadable pin is no pin
        logger.error("solo-owner approvals: owner pin unreadable (%s); refusing self-approval", exc)
        return False


def refusal_message() -> str:
    return (
        "approving your own live order or engine limits is allowed only for the pinned owner account, with "
        f"{SWITCH}=on (ADR 0075); while it is off, it needs a second person "
        "(directive 16)"
    )
