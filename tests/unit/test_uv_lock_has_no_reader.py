# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`uv.lock` was deleted on 2026-12-04 because nothing read it (owner decision d, §A30).

It pinned 342 packages that no workflow, Dockerfile, script or hook installed,
and 118 of the 167 GitHub Dependabot alerts were stale rows from it (the file
already held the fixed version). The two lock files that ARE installed,
`requirements.lock` (the Docker image) and `requirements-ci.lock.txt` (every CI
job), are scanned instead: `ci.yml` feeds `requirements.lock` to Trivy and the
2026-12-04 run still reports chromadb x4 and ecdsa from it, so deleting
`uv.lock` did not hide a live finding (the F221 concern in
`docs/audit/CODE_READING_FINDINGS.md`).

Two guards:

* the file stays out of the index (``uv run`` recreates it silently, and
  `AI_CONCERNS_AUDIT.md` records unexplained rewrites of it);
* nothing that runs (workflows, Dependabot, pre-commit, Dockerfiles, compose
  files, deployment and CI scripts, ``pyproject.toml``) starts reading a uv
  project lock. If something should, it needs a generator and a scan first:
  delete this test only together with that decision.
"""

from __future__ import annotations

import re
import subprocess  # nosec B404 — fixed argument list, read-only git query
from pathlib import Path

import pytest

from scripts.git_env import scrubbed_env

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parents[2]

#: A uv PROJECT lock reader or writer. `uv pip compile` is not one: it reads a
#: requirements file and writes requirements-ci.lock.txt, and stays allowed.
_READER = re.compile(
    r"\buv\.lock\b"
    r"|\buv\s+(?:sync|run|lock|export|tree|add|remove)\b"
    r"|astral-sh/setup-uv"
    r"|\[tool\.uv"
    r"|package-ecosystem:\s*[\"']?uv\b"
)


def _executed_files() -> list[Path]:
    patterns = [
        ".github/workflows/*.yml",
        ".github/workflows/*.yaml",
        ".github/dependabot.yml",
        ".pre-commit-config.yaml",
        "Dockerfile*",
        "**/Dockerfile*",
        "docker-compose*.yml",
        "deployments/**/*.yml",
        "deployments/**/*.yaml",
        "deployments/**/*.sh",
        "scripts/**/*.sh",
        "scripts/**/*.py",
        "pyproject.toml",
        "setup.py",
        "Makefile",
    ]
    found: set[Path] = set()
    for pattern in patterns:
        for path in REPO.glob(pattern):
            if path.is_file() and "node_modules" not in path.parts and ".claude" not in path.parts:
                found.add(path)
    return sorted(found)


def _code_lines(path: Path) -> list[tuple[int, str]]:
    """Non-comment lines; a comment that explains the deletion is not a reader."""
    out = []
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        out.append((number, line))
    return out


def test_the_scan_sees_the_files_that_run() -> None:
    # An empty file list satisfies every assertion below; prove it is not empty.
    names = {p.relative_to(REPO).as_posix() for p in _executed_files()}
    for required in (".github/workflows/ci.yml", ".github/dependabot.yml", ".pre-commit-config.yaml", "pyproject.toml"):
        assert required in names, f"the reader scan no longer covers {required}"
    assert any(n.startswith("scripts/") for n in names)
    assert any(Path(n).name.startswith("Dockerfile") for n in names)


def test_nothing_that_runs_reads_a_uv_project_lock() -> None:
    hits = [
        f"{path.relative_to(REPO).as_posix()}:{number}: {line.strip()}"
        for path in _executed_files()
        for number, line in _code_lines(path)
        if _READER.search(line)
    ]
    assert not hits, (
        "uv.lock was deleted because nothing read it; this now reads (or regenerates) one:\n"
        + "\n".join(hits)
        + "\nDefine its generator and scan it before relying on it (docs/audit/DEPENDENCY_SECURITY_2026-12-04.md)."
    )


def test_the_reader_pattern_catches_the_readers_it_names() -> None:
    # Positive control for the pattern itself: a guard that matches nothing is no guard.
    for reader in (
        "uv sync --frozen",
        "run: uv run pytest",
        "uses: astral-sh/setup-uv@v6",
        "cp uv.lock /app/",
        "[tool.uv]",
    ):
        assert _READER.search(reader), reader
    for not_a_reader in ("uv pip compile requirements-ci.txt", "uvicorn app:app", "requirements.lock"):
        assert not _READER.search(not_a_reader), not_a_reader


def test_uv_lock_is_not_in_the_repository() -> None:
    result = subprocess.run(  # nosec B603 B607 — fixed argument list, no shell
        ["git", "ls-files", "--", "uv.lock"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        env=scrubbed_env(),
    )
    if result.returncode != 0:
        # No git metadata (an exported tree): fall back to the file itself.
        assert not (REPO / "uv.lock").exists(), "uv.lock is back"
        return
    assert result.stdout.strip() == "", (
        "uv.lock is tracked again. Nothing installs from it, so it only adds stale scanner "
        "and Dependabot rows; see docs/audit/DEPENDENCY_SECURITY_2026-12-04.md."
    )


def test_uv_lock_is_ignored_so_uv_run_cannot_recommit_it() -> None:
    ignore = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert any(line.strip() in {"uv.lock", "/uv.lock"} for line in ignore), ".gitignore no longer ignores uv.lock"
