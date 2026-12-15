"""Gold's frozen file carries flat bars (open == high == low == close); training excludes them.

Investigated 2026-11-29 (owner item 3): 51 of the 66 open==close bars in
2021-2024 are fully flat. Their closes sit near the Dukascopy spot close for
the same day (median gap 3.9 vs 2.7 for normal bars), so the close is a real
print, but the bar has no range: a close-only fill. Their features would read
a zero range and a zero body that never happened. The frozen file is not
rewritten; the loader can exclude flat bars, counted, and every trainer asks it to.
"""

from __future__ import annotations

import datetime as dt

from ml.benchmark.data import FROZEN_TEST_START


def test_the_loader_can_exclude_flat_bars_and_counts_them():
    from ml.cached_series import clean_since, load_cached_daily

    kept = load_cached_daily("XAUUSD", since=clean_since("XAUUSD"), exclude_flat=False)
    clean = load_cached_daily("XAUUSD", since=clean_since("XAUUSD"))
    f = clean.frame
    assert ((f.open == f.high) & (f.high == f.low) & (f.low == f.close)).sum() == 0
    assert clean.flat_dropped > 0
    assert len(kept.frame) - len(f) == clean.flat_dropped


def test_exclusion_is_on_unless_asked_off():
    """Default flipped 2026-12-13: a reader that forgets the flag no longer trains on fills."""
    from ml.cached_series import load_cached_daily

    default = load_cached_daily("XAUUSD")
    raw = load_cached_daily("XAUUSD", exclude_flat=False)
    assert default.flat_dropped > 0
    assert raw.flat_dropped == 0
    assert len(raw.frame) - len(default.frame) == default.flat_dropped


def test_the_direction_trainer_sees_no_flat_bars():
    from ml.trainers.direction import DirectionDataset

    ds = DirectionDataset.from_cached("XAUUSD", horizon=1)
    # range_hl is feature index 11 in FEATURE_NAMES; a flat bar would make it 0.
    from ml.trainers.direction import FEATURE_NAMES

    i = FEATURE_NAMES.index("range_hl")
    assert (ds.X[:, i] == 0).sum() == 0
    assert dt.date.fromisoformat(ds.data_end) < FROZEN_TEST_START


def test_the_frozen_file_is_untouched():
    import hashlib
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    manifest = json.loads((root / "data/frozen/XAUUSD_40Y_frozen.manifest.json").read_text())
    data = (root / manifest["frozen_dataset"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == manifest["sha256"]
