from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import scripts.retrain_model_bundle as bundle_runner
from scripts.ci.model_bundle import ApprovedSource

pytestmark = pytest.mark.unit


def _source(symbol: str, root: Path) -> ApprovedSource:
    return ApprovedSource(
        symbol=symbol,
        path=root / f"{symbol.replace('/', '-')}.csv.gz",
        source="approved",
        source_symbol=symbol,
        sha256=("a" if symbol == "EURUSD" else "b") * 64,
        first_timestamp_utc="2018-01-01T00:00:00+00:00",
        last_timestamp_utc="2026-11-01T00:00:00+00:00",
        rows=1000,
    )


def test_training_invokes_one_isolated_candidate_per_approved_symbol(monkeypatch, tmp_path):
    sources = {symbol: _source(symbol, tmp_path) for symbol in ("EURUSD", "BTC/USD")}
    monkeypatch.setattr(bundle_runner, "approved_daily_sources", lambda *args, **kwargs: sources)
    calls: list[list[str]] = []

    def fake_run(command: list[str], check: bool = False) -> SimpleNamespace:
        calls.append(command)
        output = Path(command[command.index("--output-dir") + 1])
        output.mkdir(parents=True)
        symbol = command[command.index("--symbol") + 1]
        source = sources[symbol]
        artifact = output / "advanced_oos.pkl"
        artifact.write_bytes(symbol.encode())
        (output / "advanced_oos_meta.json").write_text(
            json.dumps(
                {
                    "symbol": symbol,
                    "source_sha256": source.sha256,
                    "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0)

    trained = bundle_runner.train_candidates(
        manifest_path=tmp_path / "manifest.json",
        output_dir=tmp_path / "candidates",
        years=6,
        oos_years=2,
        stacking=True,
        expected_symbols=tuple(sources),
        runner=fake_run,
    )

    assert set(trained) == set(sources)
    assert len(calls) == 2
    for symbol, source in sources.items():
        command = next(command for command in calls if command[command.index("--symbol") + 1] == symbol)
        assert command[command.index("--cached-csv") + 1] == str(source.path)
        assert command[command.index("--source-sha256") + 1] == source.sha256
        assert command[command.index("--years") + 1] == "6"
        assert command[command.index("--oos-years") + 1] == "2"
        assert command[command.index("--output-dir") + 1] == str(tmp_path / "candidates" / symbol.replace("/", "-"))


def test_training_refuses_output_inside_serving_model_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(
        bundle_runner,
        "approved_daily_sources",
        lambda *args, **kwargs: {"EURUSD": _source("EURUSD", tmp_path)},
    )
    calls: list = []

    with pytest.raises(ValueError, match="serving model directory"):
        bundle_runner.train_candidates(
            manifest_path=tmp_path / "manifest.json",
            output_dir=Path(bundle_runner._ROOT / "ml" / "saved_models" / "candidate"),
            expected_symbols=("EURUSD",),
            runner=lambda *args, **kwargs: calls.append(args),
        )

    assert calls == []


def test_training_stops_after_first_failed_candidate(monkeypatch, tmp_path):
    sources = {symbol: _source(symbol, tmp_path) for symbol in ("EURUSD", "BTC/USD")}
    monkeypatch.setattr(bundle_runner, "approved_daily_sources", lambda *args, **kwargs: sources)
    calls: list[list[str]] = []

    def failed_run(command: list[str], check: bool = False) -> SimpleNamespace:
        calls.append(command)
        return SimpleNamespace(returncode=1)

    with pytest.raises(subprocess.CalledProcessError):
        bundle_runner.train_candidates(
            manifest_path=tmp_path / "manifest.json",
            output_dir=tmp_path / "candidates",
            expected_symbols=tuple(sources),
            runner=failed_run,
        )

    assert len(calls) == 1


def test_training_run_is_unrecorded_before_wiring(tmp_path):
    """Before wiring the experiment tracker, nothing is recorded (baseline)."""
    from ml.experiment_tracker import ExperimentStore

    store = ExperimentStore(tmp_path / "runs.jsonl")
    assert store._records() == []


def test_each_trained_candidate_is_recorded_in_the_experiment_tracker(monkeypatch, tmp_path):
    from ml.experiment_tracker import ExperimentStore

    sources = {symbol: _source(symbol, tmp_path) for symbol in ("EURUSD", "BTC/USD")}
    monkeypatch.setattr(bundle_runner, "approved_daily_sources", lambda *args, **kwargs: sources)

    def fake_run(command: list[str], check: bool = False) -> SimpleNamespace:
        output = Path(command[command.index("--output-dir") + 1])
        output.mkdir(parents=True)
        symbol = command[command.index("--symbol") + 1]
        source = sources[symbol]
        artifact = output / "advanced_oos.pkl"
        artifact.write_bytes(symbol.encode())
        (output / "advanced_oos_meta.json").write_text(
            json.dumps(
                {
                    "symbol": symbol,
                    "source_sha256": source.sha256,
                    "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0)

    store = ExperimentStore(tmp_path / "runs.jsonl")
    bundle_runner.train_candidates(
        manifest_path=tmp_path / "manifest.json",
        output_dir=tmp_path / "candidates",
        years=6,
        oos_years=2,
        stacking=True,
        expected_symbols=tuple(sources),
        runner=fake_run,
        tracker=store,
        git_commit="abc1234",
    )

    records = [r for r in store._records() if r.get("event") == "start"]
    assert len(records) == 2, store._records()
    recorded_symbols = {next(d["dataset_id"] for d in r["datasets"]).split("_candidate")[0] for r in records}
    assert recorded_symbols == {"EURUSD", "BTC/USD"}
    # every run is finished (has a matching "finish" event) and none is approved
    finished = {r["run_id"] for r in store._records() if r.get("event") == "finish"}
    approved = {r["run_id"] for r in store._records() if r.get("event") == "approve"}
    assert finished == {r["run_id"] for r in records}
    assert approved == set()
