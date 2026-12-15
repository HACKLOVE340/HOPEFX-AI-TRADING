"""`python scripts/bootstrap_dev.py --help` must print usage and touch nothing.

Until 2026-12-13 the script ignored its arguments: `--help` ran the full
bootstrap (wrote .env, seeded users, re-ran `pre-commit install`). A help flag
that performs the action it would describe is a trap for anyone checking what
the script does before running it.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "bootstrap_dev.py"


def _run_in_copy(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts" / "bootstrap_dev.py")
    return subprocess.run(
        [sys.executable, str(tmp_path / "scripts" / "bootstrap_dev.py"), *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_help_prints_usage_and_exits_zero(tmp_path: Path) -> None:
    proc = _run_in_copy(tmp_path, "--help")
    assert proc.returncode == 0, proc.stderr
    assert "usage" in proc.stdout.lower()


def test_help_writes_no_env_file(tmp_path: Path) -> None:
    _run_in_copy(tmp_path, "--help")
    assert not (tmp_path / ".env").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["scripts"]


def test_an_unknown_argument_is_refused_not_ignored(tmp_path: Path) -> None:
    proc = _run_in_copy(tmp_path, "--no-such-flag")
    assert proc.returncode == 2
    assert not (tmp_path / ".env").exists()
