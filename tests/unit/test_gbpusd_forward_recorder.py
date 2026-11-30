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
