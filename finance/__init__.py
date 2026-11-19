# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""HOPEFX Finance Domain

Financial foundation services: double-entry ledger, reconciliation,
risk decisions, position events, lifecycle state machines, transactional
outbox, and unified risk enforcement.

All services use Decimal-only arithmetic for financial amounts.
"""


# ── Startup hook registration ────────────────────────────────────────────────
# `core` may not import `finance` (package_register.toml), so the startup
# composition root keeps no reference to this package. Instead finance
# registers the behaviour it owns with core's late-bound hook table, and core
# calls whatever is registered under the name. This keeps the edge pointing
# finance -> core, which is the direction the register allows.
#
# Registered eagerly here rather than lazily inside the factory: the hook is a
# plain function reference, it costs one dict write, and importing
# `finance.reconciliation` at this point would pull the database and broker
# stack into every `import finance`. The factory imports it on first call
# instead, which only happens during real startup.
from typing import Any as _Any  # noqa: E402

from core.startup_factories import register_startup_hook as _register_startup_hook  # noqa: E402


async def _financial_integrity_loop(s: _Any, stop_event: _Any = None) -> _Any:
    """Run the broker/internal reconciliation loop for this process."""
    import asyncio as _asyncio
    import os as _os

    from finance.reconciliation import run_forever as _run_forever

    return await _run_forever(
        interval_seconds=float(_os.getenv("RECONCILIATION_INTERVAL_SECONDS", "300")),
        broker=getattr(s, "broker", None),
        risk_manager=getattr(s, "risk_manager", None),
        stop_event=stop_event if stop_event is not None else _asyncio.Event(),
    )


_register_startup_hook("financial_integrity_loop", _financial_integrity_loop)
