# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Single-use TOTP time steps (TRB-10, docs/security/TERMINAL_RED_BLUE_2026-11-30.md R10).

A TOTP verifier that accepts ±1 step, and does not record which step it
accepted, lets the same code be presented again for about 90 seconds. That
includes a code relayed by a phishing page. This ledger records each
(user, time step) pair that was accepted and refuses a second claim of it.

Scope and limits:

* The key is the user id plus the time step, not the code text. A later code in
  the same step is still refused, which is the RFC 6238 §5.2 recommendation.
* The ledger is shared by both verifiers (``auth.service.verify_totp`` and
  ``api.two_factor._verify_totp``). A code used at login therefore cannot be
  replayed at the 2FA router.
* The record is shared by every API worker through the ``totp_used_steps`` table,
  whose primary key (user_id, step) is the guard; the in-process dict is only a
  fast first check. If the database cannot record the step the code is REFUSED
  (fail closed): a control that cannot remember its decision must not accept.
* Entries expire after ``_RETAIN_STEPS`` steps, past the ±1 acceptance window.
"""

from __future__ import annotations

import logging
import threading

logger = logging.getLogger(__name__)

_RETAIN_STEPS = 4

_lock = threading.Lock()
_claimed: dict[tuple[str, int], int] = {}


def _claim_shared(user_id: str, step: int, now_step: int) -> bool | None:
    """Record the step in the database.

    True: recorded. False: another worker already spent it. None: the database could
    not say (the caller refuses the code but must not remember it as spent).
    """
    from sqlalchemy.exc import IntegrityError

    from database.user_models import TotpUsedStep

    session = None
    try:
        from database.connection import SessionLocal

        session = SessionLocal()
        session.add(TotpUsedStep(user_id=user_id, step=int(step)))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return False
        try:  # housekeeping only: a failed prune never changes the answer
            session.query(TotpUsedStep).filter(TotpUsedStep.step < now_step - _RETAIN_STEPS).delete(
                synchronize_session=False
            )
            session.commit()
        except Exception:
            session.rollback()
        return True
    except Exception as exc:
        if session is not None:
            session.rollback()
        logger.error("totp_replay: cannot record the step, refusing the code (fail closed): %s", exc)
        return None
    finally:
        if session is not None:
            session.close()


def claim(user_id: str, step: int, now_step: int) -> bool:
    """Record (user_id, step) as used. False if it was already used."""
    key = (str(user_id), int(step))
    with _lock:
        cutoff = now_step - _RETAIN_STEPS
        for k in [k for k, v in _claimed.items() if v < cutoff]:
            del _claimed[k]
        if key in _claimed:
            return False
        _claimed[key] = int(step)
    recorded = _claim_shared(key[0], key[1], int(now_step))
    if recorded is None:
        # Not spent: the database never saw it. Forget it so a retry of the same
        # still-valid code reaches the database again once it recovers.
        with _lock:
            _claimed.pop(key, None)
        return False
    return recorded


def reset_for_tests() -> None:
    with _lock:
        _claimed.clear()
