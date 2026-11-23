"""`ml/experiment_lineage.py` — the refusals a promotion depends on.

`test_experiment_lineage.py` proves the happy path and four refusals. This file
proves the rest of the ways a lineage record is refused, because a refusal that
has never been shown to fire is not evidence the gate exists. Every repository
here is a throwaway in `tmp_path`, built with a scrubbed git environment
(see `scripts/git_env.py`).
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path

import pytest

from ml import experiment_lineage as lin
from ml.experiment_lineage import (
    ExperimentStore,
    LineageError,
    check_store,
    create_record,
    ensure_promotion_lineage,
    promote_with_lineage,
    validate_record,
)
from scripts.git_env import scrubbed_env

pytestmark = pytest.mark.unit


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=scrubbed_env())


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "test@example.invalid")
    _git(tmp_path, "config", "user.name", "test")
    (tmp_path / ".gitignore").write_text("records/\n", encoding="utf-8")
    (tmp_path / "dataset.csv").write_text("time,value\n1,2\n", encoding="utf-8")
    (tmp_path / "model.bin").write_bytes(b"paper model bytes")
    _git(tmp_path, "add", ".gitignore", "dataset.csv", "model.bin")
    _git(tmp_path, "commit", "-qm", "fixture")
    return tmp_path


@pytest.fixture()
def record(repo: Path) -> dict:
    return create_record(
        "run-001",
        datasets=[repo / "dataset.csv"],
        model=repo / "model.bin",
        model_version="candidate-1",
        repo=repo,
    )


def _approve(store: ExperimentStore, record: dict) -> dict:
    store.save(record)
    for state, reason in (("running", "started"), ("validated", "checks"), ("approved", "review")):
        record = store.transition("run-001", state, reason=reason)
    return record


# --- creating a record ------------------------------------------------------------


@pytest.mark.parametrize("bad", ["", "a/b", "../x", "run.json"])
def test_an_unsafe_experiment_id_is_refused(repo: Path, bad: str) -> None:
    with pytest.raises(LineageError, match="filename-safe"):
        create_record(bad, repo=repo)


def test_an_unknown_state_is_refused_at_creation(repo: Path) -> None:
    with pytest.raises(LineageError, match="unknown experiment state"):
        create_record("run-002", status="launched", repo=repo)


def test_a_missing_dataset_is_refused(repo: Path) -> None:
    with pytest.raises(LineageError, match="missing or not a file"):
        create_record("run-002", datasets=[repo / "absent.csv"], repo=repo)


def test_a_directory_is_not_an_artifact(repo: Path) -> None:
    with pytest.raises(LineageError, match="missing or not a file"):
        create_record("run-002", artifacts=[repo], repo=repo)


def test_a_file_outside_the_repository_is_recorded_as_untracked(repo: Path, tmp_path_factory) -> None:
    outside = tmp_path_factory.mktemp("elsewhere") / "x.bin"
    outside.write_bytes(b"outside")
    row = lin.artifact_descriptor(outside, repo)
    assert row["git_tracked"] is False
    assert Path(row["path"]).is_absolute()


def test_the_record_carries_the_repository_commit_and_cleanliness(repo: Path, record: dict) -> None:
    git = record["run"]["git"]
    assert len(git["commit"]) == 40
    assert git["dirty"] is False
    assert record["model"]["git_tracked"] is True


def test_git_metadata_for_a_directory_that_is_not_a_repository_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LineageError, match="git metadata unavailable"):
        lin.git_metadata(tmp_path / "nowhere")


def test_git_calls_ignore_a_GIT_DIR_inherited_from_a_hook(repo: Path, tmp_path_factory, monkeypatch) -> None:
    """`GIT_DIR` wins over `-C`: without the scrub the commit recorded would be the other repository's."""
    other = tmp_path_factory.mktemp("other")
    _git(other, "init", "-q")
    _git(other, "config", "user.email", "o@example.invalid")
    _git(other, "config", "user.name", "o")
    (other / "f").write_text("f", encoding="utf-8")
    _git(other, "add", "f")
    _git(other, "commit", "-qm", "other")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    here = lin.git_metadata(repo)["commit"]
    monkeypatch.delenv("GIT_DIR")
    assert here == lin.git_metadata(repo)["commit"]
    assert here != lin.git_metadata(other)["commit"]


# --- validating a record ----------------------------------------------------------


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: r.update(schema_version=99), "schema_version"),
        (lambda r: r.update(experiment_id="../escape"), "experiment_id"),
        (lambda r: r.update(experiment_id=""), "experiment_id"),
        (lambda r: r.update(state="launched"), "invalid lineage state"),
        (lambda r: r.update(run=None), "reproducibility metadata"),
        (lambda r: r["run"].update(git="abc"), "reproducibility metadata"),
        (lambda r: r["run"]["git"].update(commit="abc"), "commit is missing or invalid"),
        (lambda r: r.update(datasets="not-a-list"), "must be arrays"),
        (lambda r: r.update(artifacts=None), "must be arrays"),
        (lambda r: r.update(datasets=["row"]), "not an object"),
        (lambda r: r.update(model="row"), "model lineage row is not an object"),
        (lambda r: r["datasets"][0].update(sha256="zz" * 32), "invalid SHA-256"),
        (lambda r: r["datasets"][0].update(sha256="ab"), "invalid SHA-256"),
        (lambda r: r["datasets"][0].update(path="gone.csv"), "lineage file is missing"),
        (lambda r: r["model"].update(sha256="0" * 64), "SHA-256 mismatch"),
    ],
)
def test_a_malformed_record_is_refused(repo: Path, record: dict, mutate, message: str) -> None:
    broken = copy.deepcopy(record)
    mutate(broken)
    with pytest.raises(LineageError, match=message):
        validate_record(broken, repo=repo)


def test_a_non_object_record_is_refused(repo: Path) -> None:
    with pytest.raises(LineageError, match="schema_version"):
        validate_record(["not", "a", "record"], repo=repo)  # type: ignore[arg-type]


def test_a_record_taken_from_a_dirty_tree_cannot_be_promoted(repo: Path, record: dict) -> None:
    dirty = copy.deepcopy(record)
    dirty["run"]["git"]["dirty"] = True
    validate_record(dirty, repo=repo, require_clean=False)
    with pytest.raises(LineageError, match="dirty git tree"):
        validate_record(dirty, repo=repo, require_clean=True)


# --- the store ---------------------------------------------------------------------


def test_the_store_refuses_to_save_a_dirty_record_when_clean_is_required(repo: Path, record: dict) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    dirty = copy.deepcopy(record)
    dirty["run"]["git"]["dirty"] = True
    with pytest.raises(LineageError, match="dirty git tree"):
        store.save(dirty, require_clean=True)
    assert not list((repo / "records").glob("*.json"))


@pytest.mark.parametrize("bad", ["", "a/b", "../x"])
def test_the_store_refuses_an_unsafe_id(repo: Path, bad: str) -> None:
    with pytest.raises(LineageError, match="unsafe experiment id"):
        ExperimentStore(repo / "records", repo=repo).path_for(bad)


def test_loading_a_record_that_does_not_exist_is_refused(repo: Path) -> None:
    with pytest.raises(LineageError, match="cannot read lineage record"):
        ExperimentStore(repo / "records", repo=repo).load("absent")


def test_loading_a_record_that_is_not_json_is_refused(repo: Path) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    (repo / "records" / "broken.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(LineageError, match="cannot read lineage record"):
        store.load("broken")


def test_a_transition_needs_a_known_state_and_a_reason(repo: Path, record: dict) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    store.save(record)
    with pytest.raises(LineageError, match="unknown experiment state"):
        store.transition("run-001", "launched", reason="x")
    with pytest.raises(LineageError, match="requires a reason"):
        store.transition("run-001", "running", reason="   ")
    assert store.load("run-001")["state"] == "created"


def test_a_transition_is_recorded_in_the_history_and_survives_a_reload(repo: Path, record: dict) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    store.save(record)
    store.transition("run-001", "running", reason="started")
    reloaded = store.load("run-001")
    assert reloaded["state"] == "running"
    assert [row["state"] for row in reloaded["state_history"]] == ["created", "running"]


def test_check_store_reports_each_bad_file_and_passes_a_good_one(repo: Path, record: dict) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    store.save(record)
    assert check_store(store) == []
    (repo / "records" / "broken.json").write_text("{not json", encoding="utf-8")
    (repo / "dataset.csv").write_text("time,value\n1,999\n", encoding="utf-8")
    failures = check_store(store)
    assert any(f.startswith("broken.json:") for f in failures)
    assert any(f.startswith("run-001.json:") and "mismatch" in f for f in failures)


# --- promotion ---------------------------------------------------------------------


def test_promotion_is_refused_for_a_record_that_is_not_approved(repo: Path, record: dict) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    store.save(record)
    running = store.transition("run-001", "running", reason="started")
    with pytest.raises(LineageError, match="not approved"):
        ensure_promotion_lineage(
            running, model_version="candidate-1", artifact_sha256=running["model"]["sha256"], repo=repo
        )


def test_promotion_is_refused_when_the_repository_moved_on(repo: Path, record: dict) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    approved = _approve(store, record)
    (repo / "later.txt").write_text("a later change", encoding="utf-8")
    _git(repo, "add", "later.txt")
    _git(repo, "commit", "-qm", "later")
    with pytest.raises(LineageError, match="commit differs"):
        ensure_promotion_lineage(
            approved, model_version="candidate-1", artifact_sha256=approved["model"]["sha256"], repo=repo
        )


def test_promotion_is_refused_for_a_different_model_digest(repo: Path, record: dict) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    approved = _approve(store, record)
    with pytest.raises(LineageError, match="digest does not match"):
        ensure_promotion_lineage(approved, model_version="candidate-1", artifact_sha256="0" * 64, repo=repo)


class _Registry:
    def __init__(self, versions: dict) -> None:
        self._versions = versions
        self.promoted: list[str] = []

    def _load(self) -> dict:
        return {"versions": self._versions}

    def promote(self, name: str) -> dict:
        self.promoted.append(name)
        return {"promoted": name}


def test_promote_with_lineage_refuses_a_version_the_registry_does_not_know(repo: Path, record: dict) -> None:
    registry = _Registry({})
    with pytest.raises(LineageError, match="registry version 'candidate-1' is missing"):
        promote_with_lineage(registry, "candidate-1", record, repo=repo)
    assert registry.promoted == []


def test_promote_with_lineage_does_not_call_the_registry_when_lineage_is_refused(repo: Path, record: dict) -> None:
    registry = _Registry({"candidate-1": {"sha256": record["model"]["sha256"]}})
    with pytest.raises(LineageError, match="not approved"):
        promote_with_lineage(registry, "candidate-1", record, repo=repo)
    assert registry.promoted == []


def test_promote_with_lineage_delegates_only_after_every_check_passes(repo: Path, record: dict) -> None:
    store = ExperimentStore(repo / "records", repo=repo)
    approved = _approve(store, record)
    registry = _Registry({"candidate-1": {"sha256": approved["model"]["sha256"]}})
    result = promote_with_lineage(registry, "candidate-1", approved, repo=repo)
    assert result == {"promoted": "candidate-1"}
    assert registry.promoted == ["candidate-1"]
    assert approved["state"] == "active"
    assert approved["registry"]["state"] == "active"
    assert approved["state_history"][-1]["reason"] == "registry promotion completed"
    json.dumps(approved)  # still serialisable
