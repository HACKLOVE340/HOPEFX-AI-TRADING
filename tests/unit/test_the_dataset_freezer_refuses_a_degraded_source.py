"""The dataset freezer must refuse to launder a mostly-synthetic file.

`scripts/freeze_market_dataset.py` exists because repairing the training data
changes the training set, so the repair happens once to a named file with a
recorded digest. Its cleaning steps are careful and documented: weekend bars are
removed, impossible OHLC is widened rather than dropped, flat bars are kept but
counted, nothing is interpolated.

Measured 2026-11-18, it applied all of that to **any** input without a word about
the input's quality. `data/XAUUSD_50Y.csv`:

    rows                                   15,197
    entirely flat bars (o==h==l==c)         7,821  (51.5%)
    months with one distinct close            48 of 700
    bars inside those months                1,023  (6.7%)

Freezing that would produce a file with a digest, a manifest, and **zero**
impossible bars — which is exactly what a genuinely clean dataset looks like. The
laundering is the problem, not the cleaning: the artifact would be
indistinguishable from a real one, so later work would have no way to tell them
apart. The repository already excludes this file from automatic selection in
three places; the tooling did not enforce any of them.

It does now. `clean` refuses a source above `MAX_FLAT_FRACTION` (25%), and the
threshold is set from measurement rather than taste: the accepted source is 12.4%
flat, the excluded one is 51.5%, so the line sits well clear of both.

The 50Y file is left in place, unmodified and un-frozen. This is not a repair of
that file and is not meant to be one — the finding DATASET-FAILS-ITS-OWN-AUDIT
requires that the raw files not be repaired in place, and this change does not
touch them.

`--id FREEZER-LAUNDERS-A-SYNTHETIC-FILE`
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]


def _load_freeze_module():
    """Import the script as a module.

    It MUST be registered in `sys.modules` before `exec_module`, or
    `@dataclass` cannot resolve `cls.__module__` and raises
    `AttributeError: 'NoneType' object has no attribute '__dict__'` — the
    dataclass decorator looks its own module up by name.
    """
    import sys

    name = "freeze_mod"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / "freeze_market_dataset.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _frame(n_flat: int, n_total: int) -> pd.DataFrame:
    """A frame with `n_flat` entirely-flat bars and the rest ordinary."""
    idx = pd.date_range("2020-01-01", periods=n_total, freq="B", tz="UTC")
    rng = np.random.default_rng(7)
    close = 1800 + np.cumsum(rng.normal(0, 1, n_total))
    open_ = np.roll(close, 1)
    open_[0] = close[0]
    high = np.maximum(open_, close) + 1
    low = np.minimum(open_, close) - 1
    df = pd.DataFrame({"open": open_, "high": high, "low": low, "close": close}, index=idx)
    # Flatten the first n bars entirely.
    for col in ("open", "high", "low", "close"):
        df.iloc[:n_flat, df.columns.get_loc(col)] = 1800.0
    return df


def test_the_50y_file_would_be_refused():
    """The measured case: 51.5% flat is above the limit and must not freeze."""
    mod = _load_freeze_module()
    df = _frame(n_flat=520, n_total=1000)  # 52% flat
    with pytest.raises(SystemExit, match="REFUSING to freeze"):
        mod.clean(df, name="synthetic.csv")


def test_the_refusal_names_the_file_and_the_measurement():
    """A refusal an operator cannot act on is not a refusal."""
    mod = _load_freeze_module()
    with pytest.raises(SystemExit) as exc:
        mod.clean(_frame(n_flat=520, n_total=1000), name="synthetic.csv")
    message = str(exc.value)
    assert "synthetic.csv" in message, "the refusal does not say which file"
    assert "52.0%" in message, f"the refusal does not state the measured share: {message}"
    assert "limit 25%" in message


@pytest.mark.parametrize("flat_fraction", [0.30, 0.50, 0.90, 1.0])
def test_a_source_above_the_limit_is_refused(flat_fraction):
    mod = _load_freeze_module()
    df = _frame(n_flat=int(1000 * flat_fraction), n_total=1000)
    with pytest.raises(SystemExit, match="REFUSING"):
        mod.clean(df, name="x.csv")


@pytest.mark.parametrize("flat_fraction", [0.0, 0.05, 0.124, 0.20, 0.249])
def test_a_source_below_the_limit_still_freezes(flat_fraction):
    """The control. Refusing everything would satisfy the tests above.

    0.124 is the real accepted file's measured share; it must keep working.
    """
    mod = _load_freeze_module()
    df = _frame(n_flat=int(1000 * flat_fraction), n_total=1000)
    frozen, steps = mod.clean(df, name="x.csv")
    assert len(frozen) > 0
    flat_step = next(s for s in steps if s.name == "keep_flat_bars")
    assert flat_step.bars_touched == int(1000 * flat_fraction)


def test_the_limit_is_between_the_two_measured_files():
    """The threshold must be justified by the real numbers, not chosen to fit."""
    mod = _load_freeze_module()
    assert 0.124 < mod.MAX_FLAT_FRACTION < 0.515, (
        f"MAX_FLAT_FRACTION={mod.MAX_FLAT_FRACTION} does not separate the accepted source "
        "(12.4% flat) from the excluded one (51.5%)"
    )


# ---------------------------------------------------------------------------
# The real artifacts
# ---------------------------------------------------------------------------


def test_the_committed_frozen_artifact_still_reproduces():
    """The refusal must not have changed the artifact that IS accepted."""
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "freeze_market_dataset.py"), "--csv", "data/XAUUSD_40Y.csv", "--check"],
        check=False,
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "reproduces" in result.stdout


def test_freezing_the_50y_file_exits_nonzero_and_writes_nothing(tmp_path):
    """End to end: no artifact, no manifest, and a failing exit code."""
    import subprocess
    import sys

    before = set((REPO / "data" / "frozen").iterdir())
    result = subprocess.run(
        [
            sys.executable,
            str(REPO / "scripts" / "freeze_market_dataset.py"),
            "--csv",
            "data/XAUUSD_50Y.csv",
            "--out-dir",
            str(tmp_path),
        ],
        check=False,
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode != 0, "a refused source must fail the command"
    assert "REFUSING" in (result.stdout + result.stderr)
    assert list(tmp_path.iterdir()) == [], "a refused source must not write an artifact"
    assert set((REPO / "data" / "frozen").iterdir()) == before, "the refusal touched data/frozen"
