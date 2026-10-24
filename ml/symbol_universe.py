"""The one training universe (owner decision 2026-10-24: widen training, keep trading).

Every reader of ``ML_SYMBOLS`` takes its default from here, so the trainers,
the retrain script and the startup factory cannot drift apart. Symbols use the
data layer's underscore form (``XAU_USD``), which is the form the feeds, the
cache and the lineage store already use.

Trading is not governed by this list. ``SIGNAL_ENGINE_SYMBOLS`` stays as it is
until the models trained on this universe pass the promotion gate.
"""

from __future__ import annotations

import os

#: Metals, energy and FX majors plus crypto. Gold stays first: it is the
#: primary instrument the platform was built for.
TRAINING_UNIVERSE: tuple[str, ...] = (
    "XAU_USD",
    "XAG_USD",
    "EUR_USD",
    "GBP_USD",
    "USD_JPY",
    "AUD_USD",
    "NZD_USD",
    "USD_CAD",
    "USD_CHF",
    "BTC_USD",
    "ETH_USD",
    "CL_F",
    "SI_F",
    "GC_F",
)


def training_symbols() -> list[str]:
    """``ML_SYMBOLS`` if set and non-empty, otherwise the universe above."""
    raw = os.getenv("ML_SYMBOLS")
    if raw is not None:
        parsed = [s.strip() for s in raw.split(",") if s.strip()]
        if parsed:
            return parsed
    return list(TRAINING_UNIVERSE)
