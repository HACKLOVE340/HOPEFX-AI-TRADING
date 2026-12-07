from __future__ import annotations

"""Durable, lightweight experiment records for offline ML work.

The record is intentionally a plain JSON document.  It binds a run to the git
commit, interpreter, seed/config, dataset hashes, model hash, and registry
identity.  Promotion helpers require an approved record whose bytes still
match; a model registry entry alone is not experiment evidence.
"""

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

UTC = timezone.utc
SCHEMA_VERSION = 1
VALID_STATES = frozenset({"created", "running", "validated", "approved", "active", "retired", "quarantined", "failed"})
_ALLOWED_TRANSITIONS = {
    "created": frozenset({"running", "failed"}),
    "running": frozenset({"validated", "failed"}),
    "validated": frozenset({"approved", "quarantined", "failed"}),
    "approved": frozenset({"active", "quarantined", "failed"}),
    "active": frozenset({"retired", "quarantined"}),
    "retired": frozenset(),
    "quarantined": frozenset(),
    "failed": frozenset(),
}
_HEX64 = set("0123456789abcdef")
_REPO_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_ROOT = _REPO_ROOT / "ml" / "experiments"


class LineageError(RuntimeError, ValueError):
    """A malformed, missing, stale, or otherwise unsafe lineage record."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


#: Variables that point git at a particular repository. `GIT_DIR` wins over `-C`, so a process started from a
#: git hook would otherwise record the metadata of the repository that is committing instead of `repo`.
#: A deliberate subset of `scripts/git_env.py` (a production module does not import `scripts`);
#: `tests/unit/test_git_hook_environment_is_scrubbed.py` fails if this set names a variable that
#: `git rev-parse --local-env-vars` does not.
_REPO_LOCATING_ENV = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_PREFIX",
)


def _git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in _REPO_LOCATING_ENV}


def _run_git(repo: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            env=_git_env(),
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LineageError(f"git metadata unavailable: {exc}") from exc
    return result.stdout.strip()


def git_metadata(repo: Path = _REPO_ROOT) -> dict[str, Any]:
    """Capture immutable run identity; absence of git identity is not reproducible."""
    commit = _run_git(repo, "rev-parse", "HEAD")
    if len(commit) != 40 or any(char not in _HEX64 for char in commit.lower()):
        raise LineageError("git HEAD is not a full 40-character commit")
    status = _run_git(repo, "status", "--porcelain", "--untracked-files=all")
    return {
        "commit": commit,
        "dirty": bool(status),
        "dirty_paths": [line[3:] for line in status.splitlines() if len(line) >= 4],
    }


def _relative(path: Path, repo: Path) -> str:
    try:
        return path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _tracked(path: Path, repo: Path) -> bool:
    relative = _relative(path, repo)
    if Path(relative).is_absolute():
        return False
    try:
        subprocess.run(
            ["git", "-C", str(repo), "ls-files", "--error-unmatch", "--", relative],
            env=_git_env(),
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def artifact_descriptor(path: Path, repo: Path = _REPO_ROOT, *, role: str = "artifact") -> dict[str, Any]:
    path = Path(path).resolve()
    if not path.is_file():
        raise LineageError(f"{role} is missing or not a file: {path}")
    return {
        "role": role,
        "path": _relative(path, repo),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
        "git_tracked": _tracked(path, repo),
    }


def reproducibility_metadata(
    *,
    command: Iterable[str] = (),
    seed: int | None = None,
    config: dict[str, Any] | None = None,
    repo: Path = _REPO_ROOT,
) -> dict[str, Any]:
    config_value = config or {}
    return {
        "git": git_metadata(repo),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "command": list(command),
        "seed": seed,
        "config": config_value,
        "config_sha256": hashlib.sha256(_canonical(config_value)).hexdigest(),
        "environment": {
            key: os.environ[key]
            for key in ("APP_ENV", "MODEL_MAX_AGE_DAYS", "STALE_MODEL_BLOCK", "PYTHONHASHSEED")
            if key in os.environ
        },
    }


def create_record(
    experiment_id: str,
    *,
    datasets: Iterable[Path] = (),
    model: Path | None = None,
    model_version: str | None = None,
    artifacts: Iterable[Path] = (),
    command: Iterable[str] = (),
    seed: int | None = None,
    config: dict[str, Any] | None = None,
    repo: Path = _REPO_ROOT,
    status: str = "created",
    notes: str = "",
) -> dict[str, Any]:
    if not experiment_id or Path(experiment_id).name != experiment_id or experiment_id.endswith(".json"):
        raise LineageError("experiment_id must be a simple non-empty filename-safe identifier")
    if status not in VALID_STATES:
        raise LineageError(f"unknown experiment state: {status}")
    dataset_rows = [artifact_descriptor(path, repo, role="dataset") for path in datasets]
    artifact_rows = [artifact_descriptor(path, repo) for path in artifacts]
    model_row = artifact_descriptor(model, repo, role="model") if model is not None else None
    record: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "experiment_id": experiment_id,
        "created_at": _now(),
        "state": status,
        "notes": notes,
        "run": reproducibility_metadata(command=command, seed=seed, config=config, repo=repo),
        "datasets": dataset_rows,
        "model": model_row,
        "artifacts": artifact_rows,
        "registry": {"version": model_version, "state": "staging"} if model_version else None,
        "state_history": [{"state": status, "at": _now(), "reason": "record created"}],
    }
    validate_record(record, repo=repo, require_clean=False)
    return record


def _is_full_hex(value: Any) -> bool:
    """A full lowercase 40-hex object id; never a ref name, abbreviation or option."""
    return isinstance(value, str) and len(value) == 40 and all(char in _HEX64 for char in value)


def _git_bytes(repo: Path, *args: str) -> bytes:
    """Run git with an argument list (no shell) and return stdout bytes; raise `LineageError` on failure."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            env=_git_env(),
            check=True,
            capture_output=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LineageError(f"git object unavailable: {exc}") from exc
    return result.stdout


def _check_pinned_hash(row: dict[str, Any], repo: Path, expected: str) -> None:
    """Verify the bytes of `row['path']` AT `row['git_revision']`, an immutable git object.

    The recorded sha256 is still the claim being checked; the revision only says where those
    bytes live. A commit (or path) absent from this clone is a failure, never a pass, so a
    shallow checkout cannot make a pinned row vanish from the check.
    """
    revision = row.get("git_revision")
    if not _is_full_hex(revision):
        raise LineageError(f"invalid git revision (need a full 40-hex commit id) in lineage row: {row.get('path')!r}")
    blob = row.get("git_blob")
    if blob is not None and not _is_full_hex(blob):
        raise LineageError(f"invalid git blob id (need 40 hex) in lineage row: {row.get('path')!r}")
    rel = str(row.get("path", ""))
    parts = Path(rel).parts
    if not rel or Path(rel).is_absolute() or ".." in parts or rel.startswith("-") or "\\" in rel:
        raise LineageError(f"pinned lineage path must be repo-relative: {rel!r}")
    spec = f"{revision}:{Path(rel).as_posix()}"
    try:
        _git_bytes(repo, "cat-file", "-e", f"{revision}^{{commit}}")
        found_blob = _git_bytes(repo, "rev-parse", "--verify", "--end-of-options", spec).decode("ascii").strip()
        content = _git_bytes(repo, "cat-file", "blob", found_blob)
    except LineageError as exc:
        raise LineageError(
            f"pinned lineage object not available (commit {revision[:12]} or path {rel!r} missing from this clone; "
            f"fetch full history): {exc}"
        ) from exc
    if blob is not None and found_blob != blob:
        raise LineageError(f"lineage git blob id mismatch for {rel!r} at {revision[:12]}")
    if hashlib.sha256(content).hexdigest() != expected:
        raise LineageError(f"lineage SHA-256 mismatch for {rel!r} at pinned revision {revision[:12]}")


def _check_hash(row: dict[str, Any], repo: Path) -> None:
    expected = row.get("sha256")
    if not isinstance(expected, str) or len(expected) != 64 or any(char not in _HEX64 for char in expected.lower()):
        raise LineageError(f"invalid SHA-256 in lineage row: {row.get('path')!r}")
    if "git_blob" in row and "git_revision" not in row:
        raise LineageError(f"git_blob without git_revision in lineage row: {row.get('path')!r}")
    if "git_revision" in row:
        _check_pinned_hash(row, repo, expected)
        return
    path = Path(str(row.get("path", "")))
    resolved = path if path.is_absolute() else repo / path
    if not resolved.is_file():
        raise LineageError(f"lineage file is missing: {resolved}")
    actual = sha256_file(resolved)
    if actual != expected:
        raise LineageError(f"lineage SHA-256 mismatch for {row.get('path')!r}")


def validate_record(
    record: dict[str, Any],
    *,
    repo: Path = _REPO_ROOT,
    require_clean: bool = False,
) -> dict[str, Any]:
    if not isinstance(record, dict) or record.get("schema_version") != SCHEMA_VERSION:
        raise LineageError("unsupported or missing lineage schema_version")
    experiment_id = record.get("experiment_id")
    if not isinstance(experiment_id, str) or not experiment_id or Path(experiment_id).name != experiment_id:
        raise LineageError("lineage experiment_id is missing or unsafe")
    state = record.get("state")
    if state not in VALID_STATES:
        raise LineageError(f"invalid lineage state: {state!r}")
    run = record.get("run")
    if not isinstance(run, dict) or not isinstance(run.get("git"), dict):
        raise LineageError("reproducibility metadata is missing")
    commit = run["git"].get("commit")
    if not isinstance(commit, str) or len(commit) != 40 or any(char not in _HEX64 for char in commit.lower()):
        raise LineageError("lineage git commit is missing or invalid")
    if require_clean and run["git"].get("dirty") is not False:
        raise LineageError("promotion refused: experiment was recorded from a dirty git tree")
    for collection in (record.get("datasets"), record.get("artifacts")):
        if not isinstance(collection, list):
            raise LineageError("datasets and artifacts must be arrays")
        for row in collection:
            if not isinstance(row, dict):
                raise LineageError("lineage artifact row is not an object")
            _check_hash(row, repo)
    model = record.get("model")
    if model is not None:
        if not isinstance(model, dict):
            raise LineageError("model lineage row is not an object")
        _check_hash(model, repo)
    return record


class ExperimentStore:
    """Atomic JSON persistence; conflicting rewrites are refused."""

    def __init__(self, root: Path | None = None, *, repo: Path = _REPO_ROOT) -> None:
        self.root = Path(root or _DEFAULT_ROOT)
        self.repo = Path(repo)
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, experiment_id: str) -> Path:
        if not experiment_id or Path(experiment_id).name != experiment_id:
            raise LineageError("unsafe experiment id")
        return self.root / f"{experiment_id}.json"

    def save(self, record: dict[str, Any], *, require_clean: bool = False) -> Path:
        validate_record(record, repo=self.repo, require_clean=require_clean)
        destination = self.path_for(str(record["experiment_id"]))
        encoded = json.dumps(record, indent=2, sort_keys=True) + "\n"
        if destination.exists():
            if destination.read_text(encoding="utf-8") != encoded:
                raise LineageError(f"refusing to overwrite existing lineage record: {destination}")
            return destination
        fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            Path(temporary).replace(destination)
            directory_fd = os.open(self.root, os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except Exception:
            with suppress(OSError):
                Path(temporary).unlink()
            raise
        return destination

    def load(self, experiment_id: str) -> dict[str, Any]:
        path = self.path_for(experiment_id)
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise LineageError(f"cannot read lineage record {path}: {exc}") from exc
        return validate_record(record, repo=self.repo, require_clean=False)

    def transition(self, experiment_id: str, state: str, *, reason: str) -> dict[str, Any]:
        if state not in VALID_STATES:
            raise LineageError(f"unknown experiment state: {state}")
        record = self.load(experiment_id)
        previous = record["state"]
        if state not in _ALLOWED_TRANSITIONS.get(previous, frozenset()):
            raise LineageError(f"invalid lineage transition {previous!r} -> {state!r}")
        if not reason.strip():
            raise LineageError("state transition requires a reason")
        record["state"] = state
        record.setdefault("state_history", []).append({"state": state, "at": _now(), "reason": reason})
        self._replace(record)
        return record

    def _replace(self, record: dict[str, Any]) -> Path:
        path = self.path_for(str(record["experiment_id"]))
        validate_record(record, repo=self.repo, require_clean=False)
        encoded = json.dumps(record, indent=2, sort_keys=True) + "\n"
        fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=self.root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            Path(temporary).replace(path)
        except Exception:
            with suppress(OSError):
                Path(temporary).unlink()
            raise
        return path


def ensure_promotion_lineage(
    record: dict[str, Any],
    *,
    model_version: str,
    artifact_sha256: str,
    repo: Path = _REPO_ROOT,
) -> None:
    """Refuse promotion unless an approved, hash-bound experiment exists."""
    validate_record(record, repo=repo, require_clean=True)
    recorded_git = record["run"]["git"]
    current_git = git_metadata(repo)
    if current_git["commit"] != recorded_git["commit"]:
        raise LineageError("promotion refused: repository commit differs from recorded experiment")
    if current_git["dirty"]:
        raise LineageError("promotion refused: current repository has a dirty git tree")
    if record.get("state") != "approved":
        raise LineageError("promotion refused: lineage record is not approved")
    registry = record.get("registry")
    if not isinstance(registry, dict) or registry.get("version") != model_version:
        raise LineageError("promotion refused: lineage is not bound to this registry version")
    model = record.get("model")
    if not isinstance(model, dict) or model.get("sha256") != artifact_sha256:
        raise LineageError("promotion refused: lineage model digest does not match registry artifact")


def promote_with_lineage(
    registry: Any, name: str, record: dict[str, Any], *, repo: Path = _REPO_ROOT
) -> dict[str, Any]:
    """Validate lineage, then delegate all existing registry gates unchanged."""
    manifest_entry = registry._load().get("versions", {}).get(name)
    if not isinstance(manifest_entry, dict):
        raise LineageError(f"promotion refused: registry version {name!r} is missing")
    ensure_promotion_lineage(
        record, model_version=name, artifact_sha256=str(manifest_entry.get("sha256", "")), repo=repo
    )
    promoted = registry.promote(name)
    record["state"] = "active"
    record["registry"] = {"version": name, "state": "active", "promoted_at": _now()}
    record.setdefault("state_history", []).append(
        {"state": "active", "at": _now(), "reason": "registry promotion completed"}
    )
    return promoted


def check_store(store: ExperimentStore, *, require_clean: bool = False) -> list[str]:
    failures: list[str] = []
    for path in sorted(store.root.glob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            validate_record(record, repo=store.repo, require_clean=require_clean)
        except (OSError, json.JSONDecodeError, LineageError) as exc:
            failures.append(f"{path.name}: {exc}")
    return failures
