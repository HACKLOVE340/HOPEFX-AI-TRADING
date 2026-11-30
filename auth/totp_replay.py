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
* It lives in process memory. Two API workers do not share it, so with N workers
  a code can be accepted at most once per worker. That is narrower than before,
  but not one-use across a cluster. A shared store (Redis or the database) is
  the follow-up.
* Entries expire after ``_RETAIN_STEPS`` steps, past the ±1 acceptance window.
"""

from __future__ import annotations

import threading

_RETAIN_STEPS = 4

_lock = threading.Lock()
_claimed: dict[tuple[str, int], int] = {}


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
        return True


def reset_for_tests() -> None:
    with _lock:
        _claimed.clear()
