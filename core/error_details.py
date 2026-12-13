# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
core/error_details.py
=====================
The framework-free home of :func:`safe_error` (stdlib only).

``api/error_details.py`` explains what the helper is for and re-exports it; every
route that already imports it from there keeps doing so. It lives here so that a
package which may not pull in the web framework can still import it at module
level: ``from api.error_details import safe_error`` runs ``api/__init__.py``, which
imports the whole FastAPI app surface, and ``import ml`` must work on a bare
interpreter (``scripts/experiment_lineage.py`` in the ``ML experiment lineage``
workflow; ``tests/unit/test_ml_package_imports_without_web_framework.py``). Before
this module existed ``ml/__init__.py`` had to import the helper inside its one
``except`` arm, which ``tests/unit/test_exception_info_exposure.py`` refuses: a
function-local import is how a sweep misses a path.

There is ONE helper: ``api.error_details.safe_error is core.error_details.safe_error``.
Its log records keep the logger name ``api.error_details`` they have always had, so
an operator's filter or alert on that name sees every ``ref=`` line it saw before.
"""

from __future__ import annotations

import logging
import uuid

# Deliberately the historical name, not ``__name__``: the log line is the other half
# of every ``[ref:…]`` a client was shown, and moving the code must not move the log.
logger = logging.getLogger("api.error_details")

__all__ = ["safe_error"]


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
