# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Re-export of :mod:`utils.bar_provenance` for packages allowed to import ``core``.

The rule lives in ``utils/bar_provenance.py`` because the writers that stamp it
(``cache``, ``data_feed``) may import ``utils`` but not ``core``
(``package_register.toml``), while ``ml`` may import ``core`` but not ``utils``.
One implementation, two import paths.
"""

from utils.bar_provenance import (  # noqa: F401
    PROVENANCE_UNKNOWN,
    REASON_FLAGGED,
    REASON_FLAT,
    REASON_UNKNOWN,
    SYNTHETIC_COLUMN,
    drop_synthetic_bars,
    ensure_tick_provenance,
    is_flat_bar,
    stamp_tick_provenance,
    synthetic_reasons,
    tag_synthetic_bars,
)
