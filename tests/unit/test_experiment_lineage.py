from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from ml.experiment_lineage import (
    ExperimentStore,
    LineageError,
    create_record,
    ensure_promotion_lineage,
    validate_record,
)

from scripts.git_env import scrubbed_env

pytestmark = pytest.mark.unit


def _repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, env=scrubbed_env())
    subprocess.run(
        ["git", "-C", str(tmp_path), "config", "user.email", "test@example.invalid"], check=True, env=scrubbed_env()
    )
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "test"], check=True, env=scrubbed_env())
    (tmp_path / ".gitignore").write_text("records/\n", encoding="utf-8")
    (tmp_path / "dataset.csv").write_text("time,value\n1,2\n", encoding="utf-8")
    (tmp_path / "model.bin").write_bytes(b"paper model bytes")
    subprocess.run(
        ["git", "-C", str(tmp_path), "add", ".gitignore", "dataset.csv", "model.bin"], check=True, env=scrubbed_env()
    )
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-qm", "fixture"], check=True, env=scrubbed_env())
    return tmp_path


def _record(tmp_path: Path) -> tuple[ExperimentStore, dict]:
    repo = _repo(tmp_path)
    store = ExperimentStore(repo / "records", repo=repo)
    record = create_record(
        "run-001",
        datasets=[repo / "dataset.csv"],
        model=repo / "model.bin",
        model_version="candidate-1",
        command=["python", "train.py", "--seed", "7"],
        seed=7,
        config={"learning_rate": 0.1},
        repo=repo,
    )
    return store, record


def test_record_is_durable_and_repeated_save_is_idempotent(tmp_path):
    store, record = _record(tmp_path)
    path = store.save(record)
    assert path.is_file()
    assert json.loads(path.read_text(encoding="utf-8"))["run"]["seed"] == 7
    assert store.save(record) == path


def test_conflicting_rewrite_is_refused(tmp_path):
    store, record = _record(tmp_path)
    store.save(record)
    changed = {**record, "notes": "changed after publication"}
    with pytest.raises(LineageError, match="overwrite"):
        store.save(changed)


def test_tampered_dataset_is_refused_before_use(tmp_path):
    store, record = _record(tmp_path)
    store.save(record)
    (tmp_path / "dataset.csv").write_text("time,value\n1,999\n", encoding="utf-8")
    with pytest.raises(LineageError, match="SHA-256 mismatch"):
        store.load("run-001")


def test_invalid_state_transition_is_refused(tmp_path):
    store, record = _record(tmp_path)
    store.save(record)
    with pytest.raises(LineageError, match="invalid lineage transition"):
        store.transition("run-001", "active", reason="skip review")


def test_approved_record_can_be_bound_to_matching_model_only(tmp_path):
    store, record = _record(tmp_path)
    store.save(record)
    record = store.transition("run-001", "running", reason="started")
    record = store.transition("run-001", "validated", reason="synthetic checks passed")
    record = store.transition("run-001", "approved", reason="human review recorded")
    record["run"]["git"]["dirty"] = False
    validate_record(record, repo=tmp_path, require_clean=True)
    ensure_promotion_lineage(
        record,
        model_version="candidate-1",
        artifact_sha256=record["model"]["sha256"],
        repo=tmp_path,
    )


def test_untracked_promotion_is_refused_even_when_digest_matches(tmp_path):
    store, record = _record(tmp_path)
    store.save(record)
    record = store.transition("run-001", "running", reason="started")
    record = store.transition("run-001", "validated", reason="synthetic checks passed")
    record = store.transition("run-001", "approved", reason="review")
    record["run"]["git"]["dirty"] = False
    record["registry"]["version"] = "other-version"
    with pytest.raises(LineageError, match="not bound"):
        ensure_promotion_lineage(
            record,
            model_version="candidate-1",
            artifact_sha256=record["model"]["sha256"],
            repo=tmp_path,
        )


def test_dirty_tree_is_refused_for_promotion(tmp_path):
    store, record = _record(tmp_path)
    store.save(record)
    record = store.transition("run-001", "running", reason="started")
    record = store.transition("run-001", "validated", reason="checks")
    record = store.transition("run-001", "approved", reason="review")
    (tmp_path / "untracked-change.txt").write_text("not part of the recorded run", encoding="utf-8")
    with pytest.raises(LineageError, match="dirty git tree"):
        ensure_promotion_lineage(
            record,
            model_version="candidate-1",
            artifact_sha256=record["model"]["sha256"],
            repo=tmp_path,
        )
