# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_position_projection_keeps_what_the_broker_recorded.py
=====================================================================
``GET /api/trading/positions`` shipped ``opened_at: ""`` for live paper
positions (measured 2026-10-13, WP-07).

**What was found.** ``brokers/paper_trading.py`` sets a position's open time on
fill as ``Position.timestamp`` (``brokers/base.py`` declares the field). The
response projection in ``api/trading.py`` looked for ``opened_at`` and
``created_at`` only, neither of which the paper broker's ``Position`` defines.
The value existed at the source and was dropped in the mapping, so every
consumer that read it rendered an invalid date — the dashboard printed
``Invalid Date`` per row, the position detail page printed ``opened NaNd ago``
and ``Opened —``.

**Why a unit test and not just the fix.** The defect is a *projection* defect:
nothing raised, nothing 500'd, the list was the right length, and every field
the mapper did handle was correct. Only a test that supplies the broker's actual
attribute set — no ``opened_at``, no ``created_at``, ``timestamp`` populated —
can tell the difference between "the broker never measured this" and "we threw
it away". The two look identical downstream, and only one of them is a bug.

The test also pins the absence semantics in the other direction: a position with
no timestamp at all must report an empty string, never a substituted value. An
unmeasured time is absent, and absent is not zero.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import api.trading as trading
from api.trading import TokenPayload

pytestmark = pytest.mark.unit


class _PaperBrokerPosition:
    """A position with the paper broker's attribute set — and nothing else.

    Deliberately does **not** define ``opened_at`` or ``created_at``: adding them
    here would hide the defect this test exists to catch.
    """

    def __init__(self, *, timestamp=None, **extra):
        self.id = "4e012dc3-49ea-4f1e-9a4f-000000000001"
        self.symbol = "XAUUSD"
        self.side = "long"
        self.quantity = 0.1
        self.entry_price = 3300.5684
        self.current_price = 3300.5684
        self.unrealized_pnl = 12.5
        self.realized_pnl = 0.0
        self.timestamp = timestamp
        self.__dict__.update(extra)


class _Broker:
    def __init__(self, positions):
        self._positions = positions
        self.calls = 0

    async def get_positions(self):
        self.calls += 1
        return list(self._positions)


class _Resolution:
    isolated = True
    reason = "test-account"

    def __init__(self, broker):
        self.broker = broker


class _AppState:
    """Just enough process state for the route's cold-start guard.

    The guard reads ``app_state`` before it resolves an account, so a bare test
    process returns ``[]`` and the projection never runs — which is how this
    test first "passed" nothing at all. ``broker`` is left unset so the request
    is served from the per-user account under test rather than the shared book.
    """

    broker = None


def _patch_account(monkeypatch, broker):
    async def _resolve(user_id: str):
        return _Resolution(broker)

    monkeypatch.setattr(trading, "app_state", _AppState())
    monkeypatch.setattr(trading, "_resolve_account", _resolve)


async def _positions_for(monkeypatch, positions):
    _patch_account(monkeypatch, _Broker(positions))
    user = TokenPayload(sub="00000000-0000-4000-8000-000000000001", role="trader")
    return await trading.get_positions(user=user)


async def test_the_brokers_fill_time_reaches_the_response(monkeypatch):
    """The exact shape a paper fill produces: ``timestamp``, set on fill."""
    filled_at = datetime(2026, 10, 13, 1, 49, 32, 27558, tzinfo=timezone.utc)
    rows = await _positions_for(monkeypatch, [_PaperBrokerPosition(timestamp=filled_at)])

    assert rows is not None and len(rows) == 1, "the projection dropped the position entirely"
    assert rows[0].opened_at == filled_at.isoformat(), (
        "the position's open time is recorded on the broker as `timestamp`; the "
        f"projection returned {rows[0].opened_at!r} instead"
    )
    assert rows[0].opened_at != "", "an empty string here renders as Invalid Date on every surface"


async def test_a_position_with_no_recorded_time_reports_absence(monkeypatch):
    """Absent is absent — the mapper must not invent a substitute."""
    rows = await _positions_for(monkeypatch, [_PaperBrokerPosition(timestamp=None)])

    assert rows is not None and len(rows) == 1
    assert rows[0].opened_at == ""


async def test_an_explicit_opened_at_still_wins(monkeypatch):
    """The other attribute names keep working — the fix adds a fallback only."""
    explicit = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    older = explicit - timedelta(days=5)
    position = _PaperBrokerPosition(timestamp=older)
    position.opened_at = explicit

    rows = await _positions_for(monkeypatch, [position])

    assert rows is not None
    assert rows[0].opened_at == explicit.isoformat()
