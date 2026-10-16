# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The instruments this platform trades — one table, imported by everyone.

This data lived in ``api/trading.py`` and was read only from there, which was
fine until the instrument *allowlist* had to agree with it. It could not:
``api/auth.py`` cannot import ``api/trading.py`` (trading imports auth), so the
allowlist default was a hand-typed literal instead — eight instruments against
this table's seventeen, and the divergence was user-visible. The terminal offered
all seventeen after the owner's 2026-10-16 directive, and nine of them answered

    Symbol 'XAGUSD' is not in the permitted instrument list.

from ``GET /api/trading/ohlcv/{symbol}`` and from order entry, through the same
``validate_order_symbol``. Measured live, not inferred: eight permitted symbols
returned 503 ("no real OHLCV data available", the honest outage), nine refused
ones never reached the feed at all.

So the table moved here — a module neither side owns, importing nothing — and
``api/auth.py`` derives the default allowlist from its keys. The env var
``ALLOWED_SYMBOLS`` still narrows the set for a deployment; what it can no longer
do is *disagree with the platform about which instruments exist*.
"""

from __future__ import annotations

SYMBOL_CATALOGUE: dict[str, dict[str, object]] = {
    "XAUUSD": {
        "description": "Gold vs US Dollar",
        "category": "metals",
        "pip_size": 0.01,
        "lot_size": 100,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.02,
        "swap_long": -5.5,
        "swap_short": 1.2,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
    "XAGUSD": {
        "description": "Silver vs US Dollar",
        "category": "metals",
        "pip_size": 0.001,
        "lot_size": 5000,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.02,
        "swap_long": -3.2,
        "swap_short": 0.8,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
    "EURUSD": {
        "description": "Euro vs US Dollar",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.5,
        "swap_short": 0.3,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "GBPUSD": {
        "description": "British Pound vs US Dollar",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.8,
        "swap_short": 0.4,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "USDJPY": {
        "description": "US Dollar vs Japanese Yen",
        "category": "forex",
        "pip_size": 0.01,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": 0.2,
        "swap_short": -0.6,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "USDCHF": {
        "description": "US Dollar vs Swiss Franc",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.3,
        "swap_short": 0.1,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "AUDUSD": {
        "description": "Australian Dollar vs USD",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.4,
        "swap_short": 0.2,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "NZDUSD": {
        "description": "New Zealand Dollar vs USD",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.3,
        "swap_short": 0.1,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "USDCAD": {
        "description": "US Dollar vs Canadian Dollar",
        "category": "forex",
        "pip_size": 0.0001,
        "lot_size": 100000,
        "min_lot": 0.01,
        "max_lot": 100.0,
        "margin_rate": 0.01,
        "swap_long": -0.2,
        "swap_short": 0.1,
        "trading_hours": "Mon-Fri 00:00-24:00",
    },
    "BTCUSD": {
        "description": "Bitcoin vs US Dollar",
        "category": "crypto",
        "pip_size": 1.0,
        "lot_size": 1,
        "min_lot": 0.01,
        "max_lot": 10.0,
        "margin_rate": 0.10,
        "swap_long": -15.0,
        "swap_short": -15.0,
        "trading_hours": "24/7",
    },
    "ETHUSD": {
        "description": "Ethereum vs US Dollar",
        "category": "crypto",
        "pip_size": 0.1,
        "lot_size": 1,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.10,
        "swap_long": -10.0,
        "swap_short": -10.0,
        "trading_hours": "24/7",
    },
    "US30": {
        "description": "Dow Jones Industrial Average",
        "category": "indices",
        "pip_size": 1.0,
        "lot_size": 1,
        "min_lot": 0.01,
        "max_lot": 20.0,
        "margin_rate": 0.05,
        "swap_long": -2.5,
        "swap_short": 0.5,
        "trading_hours": "Mon-Fri 01:00-22:15",
    },
    "US500": {
        "description": "S&P 500 Index",
        "category": "indices",
        "pip_size": 0.25,
        "lot_size": 50,
        "min_lot": 0.01,
        "max_lot": 20.0,
        "margin_rate": 0.05,
        "swap_long": -2.0,
        "swap_short": 0.4,
        "trading_hours": "Mon-Fri 01:00-22:15",
    },
    "NAS100": {
        "description": "NASDAQ 100 Index",
        "category": "indices",
        "pip_size": 0.25,
        "lot_size": 20,
        "min_lot": 0.01,
        "max_lot": 20.0,
        "margin_rate": 0.05,
        "swap_long": -2.2,
        "swap_short": 0.4,
        "trading_hours": "Mon-Fri 01:00-22:15",
    },
    "USOIL": {
        "description": "WTI Crude Oil",
        "category": "commodities",
        "pip_size": 0.01,
        "lot_size": 1000,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.05,
        "swap_long": -3.0,
        "swap_short": 0.5,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
    "UKOIL": {
        "description": "Brent Crude Oil",
        "category": "commodities",
        "pip_size": 0.01,
        "lot_size": 1000,
        "min_lot": 0.01,
        "max_lot": 50.0,
        "margin_rate": 0.05,
        "swap_long": -2.8,
        "swap_short": 0.4,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
    "XPTUSD": {
        "description": "Platinum vs US Dollar",
        "category": "metals",
        "pip_size": 0.01,
        "lot_size": 50,
        "min_lot": 0.01,
        "max_lot": 20.0,
        "margin_rate": 0.03,
        "swap_long": -4.0,
        "swap_short": 0.8,
        "trading_hours": "Mon-Fri 01:00-24:00",
    },
}
