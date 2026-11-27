# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The pinned owner account: the one account that may self-approve and clear
the terminal kill switch (ADR 0062 item 6, ADR 0065 section 2, directive 35).

## Where it lives, and why there

ADR 0062 item 6 puts the identity in *protected configuration*: not a request
field, not a database row an admin can edit, and not an environment variable a
deployment default can unset. So it is a root-owned file at a location fixed in
this code (``OWNER_ACCOUNT_FILE``), written on the deployment host by the owner.
Nothing here reads the environment (a test parses this module and fails if it
does), and the repository carries no value, not even as a default.

## Fail closed

No file, an unreadable file, an empty or malformed value, a file not owned by
root, or a file that anyone but its owner can write: then **nobody** is the owner account. The code never
falls back to the first, the only, or any superadmin. The comparison is exact
and case-sensitive, against the authenticated subject the caller passes in.

## What this module does not do

It answers one question, "is this subject the pinned owner?". It grants nothing
by itself: today every self-approval path refuses outright
(``api/safe_agent_platform.py``) and the terminal and its kill switch are not
built (ADR 0065). A caller that later relaxes a refusal must also require a
fresh TOTP step-up at that moment (directive 16, ADR 0062).
"""

from __future__ import annotations

import logging
import stat
from pathlib import Path

logger = logging.getLogger(__name__)

#: Fixed location of the pinned owner subject on the deployment host.
OWNER_ACCOUNT_FILE = Path("/etc/hopefx/owner_account")

_MAX_LEN = 254

#: The pin must be owned by this uid (root on the deployment host).
_REQUIRED_UID = 0


def pinned_owner_subject(path: Path = OWNER_ACCOUNT_FILE) -> str | None:
    """The pinned owner subject, or None when it is not validly pinned."""
    try:
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            return None
        if info.st_uid != _REQUIRED_UID:
            logger.error("owner account pin at %s is not owned by root; ignored", path)
            return None
        if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            logger.error("owner account pin at %s is writable by group or others; ignored", path)
            return None
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        logger.error("owner account pin at %s is unreadable (%s); nobody is the owner", path, exc)
        return None

    value = text.strip()
    if not value or len(value) > _MAX_LEN or any(ch.isspace() for ch in value):
        logger.error("owner account pin at %s is malformed; nobody is the owner", path)
        return None
    return value


def is_pinned_owner(subject: str | None, *, path: Path = OWNER_ACCOUNT_FILE) -> bool:
    """True only for the exact pinned subject; False for everyone when unpinned."""
    if not subject:
        return False
    pinned = pinned_owner_subject(path)
    return pinned is not None and subject == pinned
