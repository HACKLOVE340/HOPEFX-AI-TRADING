# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The external cross-validation must be able to fail.

`scripts/audit_market_dataset.py` checks a file against itself — no impossible
OHLC, no weekend bars, finite returns. Every one of those passes on a series
where somebody changed the numbers correctly and consistently, so internal
coherence was never corroboration. The cross-validation script is the only thing
in the repository that compares our prices with prices we did not produce, which
means it is also the only thing whose failure modes are worth pinning.

These tests do not re-derive the measured comparison — that is the script's job
and it runs in CI. They assert that the verdict REACTS, because a comparison that
passes on a rescale-damaged series is worse than no comparison: it would be cited
as evidence the data is good.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.unit

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "cross_validate_dataset_against_external.py"
EXTERNAL = Path(__file__).resolve().parents[2] / "data" / "external" / "xauusd_spot_2004_2025.csv"


def _module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("xvalidate", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def pair():
    module = _module()
    if not EXTERNAL.exists():
        pytest.skip("external reference series is not present")
    ours = module.load_ours(module.REPO_ROOT / "data" / "XAUUSD_40Y.csv")
    external, digest = module.fetch_external(EXTERNAL)
    return module, ours, external, digest


def test_the_external_file_is_pinned_by_digest(pair):
    """A comparison against whatever the URL serves later measures nothing stable."""
    module, _, _, digest = pair
    assert digest == module.EXTERNAL_SHA256, (
        "the external reference file changed under a fixed pin — update the pin "
        "deliberately rather than letting the comparison drift"
    )


def test_the_committed_series_corroborates(pair):
    module, ours, external, _ = pair
    ok, problems = module.verdict(module.compare(ours, external))
    assert ok, f"the committed series no longer corroborates: {problems}"


def test_a_rescaled_series_is_refused(pair):
    """A consistently wrong series is exactly what internal checks cannot see."""
    module, ours, external, _ = pair
    scaled = ours.copy()
    scaled["close"] = scaled["close"] * 1.08
    ok, problems = module.verdict(module.compare(scaled, external))
    assert not ok
    assert any("rescaled" in p or "same instrument" in p for p in problems), problems


def test_a_constant_offset_is_refused(pair):
    """A plausible-looking corruption: every bar is 40 dollars off, geometry fine."""
    module, ours, external, _ = pair
    shifted = ours.copy()
    shifted["close"] = shifted["close"] + 40.0
    ok, _ = module.verdict(module.compare(shifted, external))
    assert not ok


def test_scattered_bad_prints_are_refused(pair):
    """3% of bars moved 15% keeps the median honest and must still fail the tail."""
    module, ours, external, _ = pair
    damaged = ours.copy()
    rng = np.random.default_rng(0)
    rows = rng.choice(len(damaged), int(len(damaged) * 0.03), replace=False)
    column = damaged.columns.get_loc("close")
    damaged.iloc[rows, column] = damaged.iloc[rows, column] * 1.15
    ok, problems = module.verdict(module.compare(damaged, external))
    assert not ok
    assert any("disagree" in p for p in problems), problems


def test_a_thin_overlap_is_refused_not_passed(pair):
    """Two bars in common is not corroboration, and must not read as a pass."""
    module, ours, external, _ = pair
    tiny = ours.iloc[1000:1002]
    ok, problems = module.verdict(module.compare(tiny, external))
    assert not ok
    assert any("too few" in p for p in problems), problems
