# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Candidate-model promotion-readiness gate.

These tests prove the gate can both open and close. The gate evaluates the
candidate produced by the current retrain run, not a separately trained proxy.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess  # nosec B404 — runs the gate under test, fixed argument list
import sys
from pathlib import Path

import pytest

import scripts.ci.gate_candidate_model as candidate_gate
from scripts.ci.gate_candidate_model import evaluate_bundle, evaluate_candidate
from scripts.ci.model_bundle import ApprovedSource

pytestmark = [pytest.mark.unit]

GATE = Path(__file__).resolve().parents[2] / "scripts" / "ci" / "gate_candidate_model.py"


def test_the_gate_refuses_a_candidate_without_a_pythonpath_helper(tmp_path):
    """CI's `PYTHONPATH: .` is a convenience, not a precondition for refusing.

    Measured 2026-10-13: run bare from `scripts/ci/`, this gate died at the
    `from ml.oos_skill import …` line with `ModuleNotFoundError: No module named
    'ml'` — a traceback wearing the shape of a refusal — while every sibling gate
    that imports project code inserts the repository root first. The refusal must
    name the candidate, not the import.
    """
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    result = subprocess.run(  # nosec B603 — fixed argument list, no shell
        [sys.executable, str(GATE), "--candidate-dir", str(tmp_path / "empty")],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=tmp_path,
    )

    assert "ModuleNotFoundError" not in result.stderr, result.stderr
    assert result.returncode != 0, "a gate that cannot find its candidate must refuse"
    assert "BLOCKED" in result.stdout
    assert "candidate artifact missing or empty" in result.stdout


def _write_candidate(root: Path, **overrides) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    artifact = root / "advanced_oos.pkl"
    artifact.write_bytes(b"candidate")
    meta = {
        "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
        "oos_accuracy": 0.70,
        "oos_majority_baseline_accuracy": 0.55,
        "oos_auc_ci_low": 0.58,
        "oos_n": 700,
        "feature_count": 193,
        "data_end": dt.date.today().isoformat(),
        "sharpe_gate": {"gate_passed": True, "n_trades": 700, "se": 0.04, "sharpe": 1.5},
    }
    meta.update(overrides)
    (root / "advanced_oos_meta.json").write_text(json.dumps(meta))
    return root


def test_candidate_gate_opens_for_measured_skill(tmp_path):
    ok, reason = evaluate_candidate(_write_candidate(tmp_path))
    assert ok is True, reason


def test_candidate_gate_refuses_artifact_changed_after_metadata_was_written(tmp_path):
    root = _write_candidate(tmp_path)
    (root / "advanced_oos.pkl").write_bytes(b"tampered")

    ok, reason = evaluate_candidate(root)

    assert ok is False
    assert "artifact SHA-256 mismatch" in reason


def test_bundle_gate_requires_complete_candidates_with_source_and_artifact_identity(
    monkeypatch, tmp_path
):
    symbols = ("EURUSD", "BTC/USD")
    sources = {}
    source_hashes = {"EURUSD": "a" * 64, "BTC/USD": "b" * 64}
    for symbol in symbols:
        sources[symbol] = ApprovedSource(
            symbol=symbol,
            path=tmp_path / f"{symbol}.csv.gz",
            source="approved",
            source_symbol=symbol,
            sha256=source_hashes[symbol],
            first_timestamp_utc="2018-01-01T00:00:00+00:00",
            last_timestamp_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
            rows=1000,
        )
        candidate = tmp_path / "bundle" / symbol.replace("/", "-")
        _write_candidate(
            candidate,
            symbol=symbol,
            source_sha256=source_hashes[symbol],
        )
    monkeypatch.setattr(candidate_gate, "approved_daily_sources", lambda *args, **kwargs: sources)

    ok, reason = evaluate_bundle(
        tmp_path / "bundle",
        tmp_path / "manifest.json",
        expected_symbols=symbols,
    )

    assert ok is True, reason


def test_candidate_gate_refuses_base_rate_tie(tmp_path):
    ok, reason = evaluate_candidate(_write_candidate(tmp_path, oos_accuracy=0.55, oos_majority_baseline_accuracy=0.55))
    assert ok is False
    assert "base-rate skill gate" in reason


def test_candidate_gate_refuses_bad_auc_bound(tmp_path):
    ok, reason = evaluate_candidate(_write_candidate(tmp_path, oos_auc_ci_low=0.50))
    assert ok is False
    assert "base-rate skill gate" in reason


def test_candidate_gate_refuses_failed_sharpe_gate(tmp_path):
    ok, reason = evaluate_candidate(
        _write_candidate(
            tmp_path,
            sharpe_gate={"gate_passed": False, "n_trades": 700, "se": 0.04, "sharpe": 0.1},
        )
    )
    assert ok is False
    assert "Sharpe gate" in reason


def test_candidate_gate_refuses_stale_training_data(tmp_path, monkeypatch):
    monkeypatch.setenv("MODEL_MAX_AGE_DAYS", "30")
    old = (dt.date.today() - dt.timedelta(days=31)).isoformat()
    ok, reason = evaluate_candidate(_write_candidate(tmp_path, data_end=old))
    assert ok is False
    assert "stale training data" in reason


def test_candidate_gate_refuses_missing_model_artifact(tmp_path):
    root = _write_candidate(tmp_path)
    (root / "advanced_oos.pkl").unlink()
    ok, reason = evaluate_candidate(root)
    assert ok is False
    assert "advanced_oos.pkl" in reason


def test_candidate_gate_refuses_missing_metadata(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "advanced_oos.pkl").write_bytes(b"candidate")
    ok, reason = evaluate_candidate(tmp_path)
    assert ok is False
    assert "advanced_oos_meta.json" in reason
