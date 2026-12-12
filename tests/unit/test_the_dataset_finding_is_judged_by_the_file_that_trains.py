"""The dataset finding must be decided by the file that trains, not the source of record.

`DATASET-FAILS-ITS-OWN-AUDIT` asks why an impossible bar might corrupt the
features a model is built on. The answer depends on **which file the model is
built from**, and on this repository there are two:

- `data/frozen/XAUUSD_40Y_frozen.csv` — 6,571 rows, **0 blocking failures**.
  `ml/cached_series.py` reads this first, `ml/ab_baseline.py` reads it, and
  `scripts/freeze_market_dataset.py --check` proves it reproduces byte-identically
  from the raw source at digest `c102c2e1`.
- `data/XAUUSD_40Y.csv` — 6,602 rows, **2 blocking failures** (236 bars with
  `high < max(open, close)`, 31 weekend bars). This file is documented as
  never-to-be-repaired-in-place, so that the freeze stays reproducible.

The register probe returned OPEN whenever the **raw** file failed. Combined with
the rule that the raw file must not be repaired, that made the finding
permanently unclosable: the probe demanded the one action its own text forbids.
Measured 2026-11-18 the raw file still fails by exactly the same counts, and the
frozen artifact still passes by exactly zero.

The rule is now explicit in the probe: **the finding is about whether anything
trains on invalid bars.** If the frozen artifact is clean, nothing does, and it is
FIXED — with the raw file's defects recorded as an intended end state and a
warning, not as outstanding work.

`--id DATASET-PROBE-DEMANDED-THE-FORBIDDEN-FIX`
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]


def _load_register():
    name = "correction_register_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / "correction_register.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# The measured facts the rule rests on
# ---------------------------------------------------------------------------


def test_the_frozen_artifact_has_no_blocking_failures():
    """This is the fact the whole status rests on. If it ever changes, so must the status."""
    from scripts.audit_market_dataset import audit

    result = audit(REPO / "data" / "frozen" / "XAUUSD_40Y_frozen.csv")
    assert result.rows == 6571
    assert result.blocking_failures == [], (
        "the frozen artifact now fails a blocking check, so the dataset finding must reopen: "
        f"{[c.name for c in result.blocking_failures]}"
    )


def test_the_raw_source_still_fails_by_the_documented_counts():
    """The raw defects are an end state, not a task — pin the counts so drift is visible."""
    from scripts.audit_market_dataset import audit

    result = audit(REPO / "data" / "XAUUSD_40Y.csv")
    names = {c.name for c in result.blocking_failures}
    assert names == {"ohlc_is_internally_consistent", "no_weekend_bars"}, (
        f"the raw source's blocking set changed: {sorted(names)}"
    )


def test_the_freeze_still_reproduces_from_the_unmodified_source():
    """The reason the source must stay unrepaired: the artifact must be reproducible."""
    import subprocess

    done = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "freeze_market_dataset.py"), "--csv", "data/XAUUSD_40Y.csv", "--check"],
        check=False,
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "c102c2e1" in done.stdout


# ---------------------------------------------------------------------------
# The probe's status rule
# ---------------------------------------------------------------------------


def test_the_probe_reports_fixed_while_the_frozen_artifact_is_clean():
    """The finding is about what trains; the frozen artifact is what trains."""
    register = _load_register()
    status, measured = register._p_csv_audit()
    assert status == register.FIXED, f"probe reported {status}: {measured}"


def test_the_probe_still_names_the_raw_defects_in_its_evidence():
    """FIXED must not mean the raw defects are hidden — that would be the opposite error."""
    register = _load_register()
    _status, measured = register._p_csv_audit()
    assert "236" in measured and "weekend" in measured.lower(), (
        "the FIXED evidence stopped recording the raw source's defects; a reader would "
        f"conclude the source is clean: {measured}"
    )
    assert "intended end state" in measured


def test_the_probe_records_that_the_artifact_is_reproducible():
    register = _load_register()
    _status, measured = register._p_csv_audit()
    assert "--check" in measured or "reproduce" in measured.lower()


def test_the_probe_records_the_corroboration():
    """The raw defects must not read as fabricated prices."""
    register = _load_register()
    _status, measured = register._p_csv_audit()
    assert "CORROBORATED" in measured
    assert "0.22%" in measured


def test_the_probe_names_the_second_file_as_out_of_scope_not_pending():
    """50Y cannot be cleaned; calling it 'pending' would invite an impossible task."""
    register = _load_register()
    _status, measured = register._p_csv_audit()
    assert "50Y" in measured
    assert "out of scope" in measured


# ---------------------------------------------------------------------------
# The inverse: a dirty frozen artifact MUST reopen the finding
# ---------------------------------------------------------------------------


def test_a_dirty_frozen_artifact_reopens_the_finding(tmp_path, monkeypatch):
    """Mutation in the honest direction: break the artifact's input and require OPEN.

    Without this, the fix would be indistinguishable from a probe that simply
    stopped looking.
    """
    register = _load_register()

    # Build a frozen artifact that DOES fail a blocking check: impossible OHLC.
    import pandas as pd

    idx = pd.date_range("2021-01-04", periods=40, freq="B", tz="UTC")
    frame = pd.DataFrame(
        {
            "open": [1800.0] * 40,
            "high": [1790.0] * 40,  # high < open: impossible
            "low": [1795.0] * 40,
            "close": [1801.0] * 40,
            "volume": [100] * 40,
        },
        index=idx,
    )
    frame.index.name = "Date"
    frozen_dir = tmp_path / "data" / "frozen"
    frozen_dir.mkdir(parents=True)
    frame.to_csv(frozen_dir / "XAUUSD_40Y_frozen.csv")
    (tmp_path / "data" / "XAUUSD_40Y.csv").write_text(frame.to_csv())

    monkeypatch.setattr(register, "ROOT", tmp_path)
    status, measured = register._p_csv_audit()
    assert status == register.OPEN, f"a dirty frozen artifact did not reopen the finding: {measured}"
    assert "frozen artifact" in measured
