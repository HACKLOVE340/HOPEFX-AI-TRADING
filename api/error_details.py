# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
api/error_details.py
====================
One place that decides what an unexpected exception is allowed to tell a client.

The problem this solves
-----------------------
Handlers across the API caught a broad ``Exception`` and put ``str(exc)`` into
the response — ``{"ok": False, "error": str(exc)}``, ``detail=str(exc)``, and
so on. The *message* of an arbitrary exception is not a description of what the
caller did wrong; it is whatever the failing library chose to say. In this
codebase that routinely means a DSN with credentials in it (``psycopg2``,
``redis``), an absolute filesystem path (``FileNotFoundError``), a SQL fragment
with column names and bound row values (``sqlalchemy``), or an upstream broker
response. None of that belongs on the wire.

What replaces it
----------------
``safe_error()`` returns the exception's *class name* plus a short reference,
and writes the full exception — message and traceback — to the server log under
that same reference:

    return {"ok": False, "error": safe_error(exc, "broker reconnect")}
    # client sees:  "ConnectionRefusedError [ref:9f3a1c72]"
    # log contains: broker reconnect [ref=9f3a1c72]: ConnectionRefusedError: ...

The class name is deliberately kept. It is the part a frontend can branch on
and an operator can recognise, and it carries no data from the failure itself.
The reference is what turns a support report back into the real traceback, so
the superadmin diagnostics pages lose no debuggability — the detail moves from
the response body to the log, where it was already going.

When *not* to use this
----------------------
A message we raise ourselves is product copy, not a leak. Where a handler
catches a specific exception that our own validation raised — the ``except
ValueError`` in ``api/nocode.py`` that reports why a strategy graph is invalid,
for instance — that message is the whole point of the response and must be
passed through unchanged. This helper is for the catch-all ``except Exception``
arm, where nobody chose the wording.
"""

from __future__ import annotations

import logging
import uuid

logger = logging.getLogger(__name__)

__all__ = ["safe_error", "unavailable_read"]


def safe_error(exc: BaseException, context: str = "") -> str:
    """Log *exc* in full and return a description that is safe to send to a client.

    Parameters
    ----------
    exc:
        The caught exception. Logged with its traceback.
    context:
        Short description of what was being attempted, e.g. ``"redis ping"``.
        Appears in the log line only — never in the returned string.

    Returns
    -------
    str
        ``"<ExceptionClassName> [ref:<8 hex chars>]"``. The reference matches
        the ``ref=`` field of the log entry written by this call.
    """
    ref = uuid.uuid4().hex[:8]
    logger.error(
        "%s [ref=%s]: %s: %s",
        context or "unhandled error in request handler",
        ref,
        type(exc).__name__,
        exc,
        exc_info=exc,
    )
    return f"{type(exc).__name__} [ref:{ref}]"


def unavailable_read(what: str, exc: BaseException, *, control: str, status_code: int = 503) -> Exception:
    """The refusal a read route returns when its source did not answer.

    ``{"events": []}``, ``{"sessions": []}`` and ``{"masters": [], "total": 0}`` are all answers a
    page can render, and all of them are *measurements* — they say the audit log is empty, that no
    other device is signed in, that nobody is worth copying. A database that raised says none of
    those things. This is the write-side rule in ``api/db_store.py`` (a record that could not be
    stored is a 503, not a success) turned around to face reads, and the same three-key shape the
    alert, audit and whitelabel readers already use, so a frontend has one thing to branch on:

        {"error": "..._unreadable", "control": "...", "note": "...", "availability": "unavailable",
         "measurement_status": "unmeasured", "unavailable_reason": "DatabaseError [ref:…]"}

    ``what`` is the noun in the operator's vocabulary ("the audit log"), ``control`` the endpoint's
    own name; the exception is reduced to ``safe_error`` because the class name and a log reference
    are what a caller needs, and the message of a driver exception is not (see
    :func:`safe_error` for the credentials that used to reach the wire from those strings).

    Returned, not raised — ``raise unavailable_read(...)`` — so the route keeps the decision in
    plain sight, and so this helper stays usable from a function that is not an HTTP handler.
    """
    from fastapi import HTTPException

    reason = safe_error(exc, f"{control}: {what} unreadable")
    return HTTPException(
        status_code=status_code,
        detail={
            "error": f"{what.replace(' ', '_')}_unreadable",
            "control": control,
            "availability": "unavailable",
            "measurement_status": "unmeasured",
            "unavailable_reason": reason,
            "note": (
                f"{what} could not be read — this is not a claim that it is empty. "
                "Do not retry on a schedule; treat the page as unavailable."
            ),
        },
    )
