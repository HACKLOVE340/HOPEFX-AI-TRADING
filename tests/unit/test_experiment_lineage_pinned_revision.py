"""A lineage artifact row may pin a git revision: verify the bytes AT that commit.

A mutable file (a registry that is legitimately rewritten) cannot stay a true
statement of "what the experiment saw" if the row hashes the working copy. The
pin adds a location for the recorded sha256; it never removes the check. Every
repository here is a throwaway in `tmp_path`, built with a scrubbed git env.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from ml.experiment_lineage import ExperimentStore, LineageError, check_store, validate_record
from scripts.git_env import scrubbed_env

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
OLD = b'{"version": 1}\n'
NEW = b'{"version": 2}\n'


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=scrubbed_env()
    )
    return out.stdout.strip()


@pytest.fixture()
def repo(tmp_path: Path) -> tuple[Path, str, str]:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "test@example.invalid")
    _git(tmp_path, "config", "user.name", "test")
    (tmp_path / "registry.json").write_bytes(OLD)
    _git(tmp_path, "add", "registry.json")
    _git(tmp_path, "commit", "-qm", "first")
    first = _git(tmp_path, "rev-parse", "HEAD")
    blob = _git(tmp_path, "rev-parse", "HEAD:registry.json")
    (tmp_path / "registry.json").write_bytes(NEW)  # the legitimate later rewrite
    _git(tmp_path, "commit", "-qam", "second")
    return tmp_path, first, blob


def _record(row: dict) -> dict:
    return {
        "schema_version": 1,
        "experiment_id": "run-001",
        "state": "quarantined",
        "run": {"git": {"commit": "a" * 40, "dirty": False}},
        "datasets": [],
        "artifacts": [row],
        "model": None,
    }


def _row(**extra) -> dict:
    row = {"path": "registry.json", "role": "artifact", "sha256": hashlib.sha256(OLD).hexdigest()}
    row.update(extra)
    return row


def test_pinned_row_verifies_against_the_commit_even_though_the_file_changed(repo):
    root, first, blob = repo
    # The working copy really has moved on, so only the pin can make the recorded hash true.
    assert (root / "registry.json").read_bytes() == NEW
    with_blob = _record(_row(git_revision=first, git_blob=blob))
    assert validate_record(with_blob, repo=root) is with_blob
    without_blob = _record(_row(git_revision=first))
    accepted = validate_record(without_blob, repo=root)
    assert accepted["artifacts"][0]["git_revision"] == first
    assert accepted["artifacts"][0]["sha256"] == hashlib.sha256(OLD).hexdigest()


def test_pinned_row_with_wrong_sha256_is_refused(repo):
    root, first, _ = repo
    wrong = hashlib.sha256(NEW).hexdigest()  # the CURRENT bytes are not what the commit holds
    with pytest.raises(LineageError, match="mismatch"):
        validate_record(_record(_row(sha256=wrong, git_revision=first)), repo=root)


def test_pinned_row_with_wrong_blob_id_is_refused(repo):
    root, first, _ = repo
    with pytest.raises(LineageError, match="blob"):
        validate_record(_record(_row(git_revision=first, git_blob="b" * 40)), repo=root)


def test_pinned_row_naming_a_missing_commit_fails_never_passes(repo):
    root, _, _ = repo
    with pytest.raises(LineageError, match="not available"):
        validate_record(_record(_row(git_revision="c" * 40)), repo=root)


def test_pinned_row_naming_a_commit_that_lacks_the_path_is_refused(repo):
    root, first, _ = repo
    with pytest.raises(LineageError, match="not available"):
        validate_record(_record(_row(path="nope.json", git_revision=first)), repo=root)


@pytest.mark.parametrize(
    "bad",
    ["HEAD", "main", "--output=x", "abc123", "A" * 40, "g" * 40, "a" * 41, "a" * 40 + "\n", "", 12, None],
)
def test_malformed_revision_is_refused(repo, bad):
    root, _, _ = repo
    with pytest.raises(LineageError, match="revision"):
        validate_record(_record(_row(git_revision=bad)), repo=root)


def test_malformed_blob_id_is_refused(repo):
    root, first, _ = repo
    with pytest.raises(LineageError, match="blob"):
        validate_record(_record(_row(git_revision=first, git_blob="HEAD:registry.json")), repo=root)


def test_blob_without_revision_is_refused(repo):
    root, _, blob = repo
    with pytest.raises(LineageError, match="git_blob"):
        validate_record(_record(_row(git_blob=blob)), repo=root)


@pytest.mark.parametrize("path", ["../registry.json", "/etc/passwd", "-x"])
def test_pinned_path_must_be_a_repo_relative_path(repo, path):
    root, first, _ = repo
    with pytest.raises(LineageError):
        validate_record(_record(_row(path=path, git_revision=first)), repo=root)


def test_unpinned_stale_row_still_fails(repo):
    root, _, _ = repo
    with pytest.raises(LineageError, match="mismatch"):
        validate_record(_record(_row()), repo=root)


def test_pin_in_a_dataset_row_and_model_row_is_honoured(repo):
    root, first, _ = repo
    record = _record(_row())
    record["artifacts"] = []
    record["datasets"] = [_row(role="dataset", git_revision=first)]
    record["model"] = _row(role="model", git_revision=first)
    accepted = validate_record(record, repo=root)
    assert accepted["datasets"][0]["git_revision"] == first
    assert accepted["model"]["git_revision"] == first
    # Each pinned row was checked against the commit, not the rewritten working copy.
    assert (root / "registry.json").read_bytes() == NEW


def test_check_store_reports_a_missing_pinned_commit(repo, tmp_path_factory):
    root, _, _ = repo
    store = ExperimentStore(tmp_path_factory.mktemp("records"), repo=root)
    (store.root / "run-001.json").write_text(json.dumps(_record(_row(git_revision="d" * 40))), encoding="utf-8")
    failures = check_store(store)
    assert failures and "not available" in failures[0]


def test_the_real_repository_record_passes_check():
    store = ExperimentStore(REPO_ROOT / "ml" / "experiments", repo=REPO_ROOT)
    assert check_store(store) == []
    record = json.loads((store.root / "xgb-horizon5-v3-quarantined.json").read_text(encoding="utf-8"))
    row = record["artifacts"][0]
    assert row["path"] == "ml/saved_models/registry.json"
    assert len(row["git_revision"]) == 40
