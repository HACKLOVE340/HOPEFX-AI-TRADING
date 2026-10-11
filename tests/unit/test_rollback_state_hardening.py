"""Synthetic, paper-only gates for rollback state storage and recovery."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deployments" / "deploy.sh"
TOOL = ROOT / "scripts" / "rollback_state.sh"


def _state(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "state"
    release = root / "release-1"
    release.mkdir(parents=True)
    (release / "compose.yml").write_text("services: {}\n", encoding="utf-8")
    (release / "override.yml").write_text("services:\n  app:\n    image: synthetic:known-good\n", encoding="utf-8")
    (release / "image-digests.tsv").write_text("app\tsha256:" + "a" * 64 + "\tsynthetic:known-good\n", encoding="utf-8")
    digest = hashlib.sha256((release / "compose.yml").read_bytes()).hexdigest()
    (release / "metadata").write_text(
        "commit=" + "a" * 40 + f"\ncompose_sha256={digest}\ncaptured_as=synthetic\ncaptured_at=2026-01-01T00:00:00Z\n",
        encoding="utf-8",
    )
    os.chmod(release, 0o700)
    for item in release.iterdir():
        os.chmod(item, 0o600)
    (root / "known-good").symlink_to("release-1")
    return root, release


def _run(state: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DEPLOY_STATE_DIR": str(state)}
    return subprocess.run([str(TOOL), *args], text=True, capture_output=True, env=env, check=False)


def test_backup_restore_and_checksum_are_verified(tmp_path: Path) -> None:
    state, _ = _state(tmp_path)
    assert _run(state, "verify").returncode == 0
    assert _run(state, "backup").returncode == 0
    archive = next((state / "backups").glob("*.tar.gz"))
    assert archive.stat().st_mode & 0o777 == 0o600
    assert _run(state, "restore", str(archive)).returncode == 0
    assert _run(state, "verify").returncode == 0

    archive.write_bytes(archive.read_bytes() + b"tamper")
    refused = _run(state, "restore", str(archive))
    assert refused.returncode != 0
    assert "checksum verification failed" in refused.stderr


def test_known_good_path_traversal_is_refused(tmp_path: Path) -> None:
    state, _ = _state(tmp_path)
    (state / "known-good").unlink()
    (state / "known-good").symlink_to("../outside")
    refused = _run(state, "verify")
    assert refused.returncode != 0
    assert "escapes state directory" in refused.stderr


def test_concurrent_operation_is_refused(tmp_path: Path) -> None:
    state, _ = _state(tmp_path)
    lock = state / "deploy.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    import fcntl

    with lock.open("w") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        refused = _run(state, "verify")
    assert refused.returncode != 0
    assert "already running" in refused.stderr


def test_deploy_contract_has_retention_and_first_deploy_refusal() -> None:
    text = DEPLOY.read_text(encoding="utf-8")
    for marker in (
        "STATE_LOCK",
        "flock -n 9",
        "RELEASE_RETENTION",
        "STATE_TOOL",
        '"$STATE_TOOL" backup',
        '"$STATE_TOOL" verify',
        "ALLOW_INITIAL_DEPLOY:-0",
        "--no-build",
    ):
        assert marker in text, f"rollback hardening control missing: {marker}"
    assert "docker image prune" not in text
    assert "refusing first deployment without rollback history" in text


def test_state_tool_contract_has_safe_permissions_and_retention() -> None:
    text = TOOL.read_text(encoding="utf-8")
    for marker in (
        "chmod 700",
        "chmod 600",
        "sha256sum",
        "unsafe archive path",
        "prune_state",
        "known-good must be an atomic symlink",
    ):
        assert marker in text
