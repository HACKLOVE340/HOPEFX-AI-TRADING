"""The C1 forward recorder: append-only hash chain, new data only, and no trading imports."""

from __future__ import annotations

import ast
import datetime as dt
import json
from pathlib import Path

import pytest

from ml.forward import gbpusd_c1 as F

REPO = Path(__file__).resolve().parents[2]
FEAT = dict.fromkeys(F.FEATURES, 0.0)
D = dt.date(2026, 12, 2)


def test_records_prediction_then_outcome_and_chain_verifies(tmp_path):
    log = tmp_path / "f.jsonl"
    F.record_prediction(log, D, 0.6, model_sha256="m", features=FEAT)
    F.record_outcome(log, D, 1.25, 1.26)
    assert F.summary(log) == {"predictions": 1, "outcomes": 1, "paired": 1, "accuracy": 1.0, "chain_ok": True}


def test_refusals(tmp_path):
    log = tmp_path / "f.jsonl"
    with pytest.raises(F.ForwardLogError, match="before FORWARD_START"):
        F.record_prediction(log, dt.date(2026, 11, 30), 0.5, model_sha256="m", features=FEAT)
    with pytest.raises(F.ForwardLogError, match="no prediction"):
        F.record_outcome(log, D, 1, 2)
    with pytest.raises(F.ForwardLogError, match="feature set"):
        F.record_prediction(log, D, 0.5, model_sha256="m", features={"x": 1.0})
    with pytest.raises(F.ForwardLogError, match="not a probability"):
        F.record_prediction(log, D, 1.5, model_sha256="m", features=FEAT)
    F.record_prediction(log, D, 0.5, model_sha256="m", features=FEAT)
    with pytest.raises(F.ForwardLogError, match="already recorded"):
        F.record_prediction(log, D, 0.9, model_sha256="m", features=FEAT)
    F.record_outcome(log, D, 1, 2)
    with pytest.raises(F.ForwardLogError, match="already recorded"):
        F.record_outcome(log, D, 1, 2)


def test_tampering_breaks_the_chain_and_blocks_appends(tmp_path):
    log = tmp_path / "f.jsonl"
    F.record_prediction(log, D, 0.4, model_sha256="m", features=FEAT)
    rec = json.loads(log.read_text())
    rec["p_up"] = 0.9
    log.write_text(json.dumps(rec) + "\n")
    assert F.verify(log)
    with pytest.raises(F.ForwardLogError, match="broken"):
        F.record_outcome(log, D, 1, 2)


@pytest.mark.parametrize("path", ["ml/forward/gbpusd_c1.py", "scripts/gbpusd_forward_record.py"])
def test_recorder_imports_nothing_from_trading_paths(path):
    banned = ("execution", "risk", "brokers", "api", "core", "strategy", "strategies", "backtesting")
    tree = ast.parse((REPO / path).read_text())
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
    assert mods, "the AST walk saw no imports at all"
    bad = sorted(m for m in mods if m.split(".")[0] in banned)
    assert not bad, f"{path} imports trading-path modules: {bad}"


def _write_h1(root, sym, start, end, seed):
    import numpy as np
    import pandas as pd

    idx = pd.date_range(start, end, freq="h", tz="UTC")
    c = 1.25 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 5e-4, len(idx))))
    d = root / sym / "60"
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "time": (idx - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1s"),
            "open": c,
            "high": c * 1.001,
            "low": c * 0.999,
            "close": c,
        }
    ).to_parquet(d / f"{start}.parquet")
    return idx


def test_forward_builder_reads_only_bars_from_forward_start(tmp_path):
    # ml/forward/features.py reads the forward H1 bars as parquet. pyarrow is an OPTIONAL research
    # dependency (in no requirements file, the CI lock or the image); same convention as
    # tests/unit/test_eval_pack.py.
    pytest.importorskip("pyarrow", reason="pyarrow is not installed (optional research dependency)")
    import pandas as pd

    from ml.forward import features as FF

    for i, s in enumerate(("GBPUSD", "XAUUSD", "XAGUSD")):
        _write_h1(tmp_path, s, "2026-10-01", "2026-11-30 23:00", i)  # protected period
        _write_h1(tmp_path, s, "2026-12-01", "2027-02-26 23:00", 10 + i)
    (tmp_path / "p" / "treasury").mkdir(parents=True)
    cot = pd.DataFrame(
        columns=[
            "CFTC Contract Market Code",
            "As of Date in Form YYYY-MM-DD",
            "Open Interest (All)",
            "Noncommercial Positions-Long (All)",
            "Noncommercial Positions-Short (All)",
        ]
    )
    bars = FF.load_forward_h1(tmp_path, "GBPUSD")
    assert bars.frame.index.min() >= FF.START_TS and bars.rows_dropped_frozen > 0
    out = FF.build(tmp_path, tmp_path / "p", cot)
    assert out["day"].min() >= FF.START_TS and list(out.columns[2:]) == list(F.FEATURES)
    # changing the protected-period bars changes nothing
    for i, s in enumerate(("GBPUSD", "XAUUSD", "XAGUSD")):
        _write_h1(tmp_path, s, "2026-10-01", "2026-11-30 23:00", 99 + i)
    pd.testing.assert_frame_equal(out, FF.build(tmp_path, tmp_path / "p", cot))
    with pytest.raises(F.ForwardLogError, match="before FORWARD_START"):
        FF.require_forward(pd.DatetimeIndex([pd.Timestamp("2026-11-30", tz="UTC")]), "x")
