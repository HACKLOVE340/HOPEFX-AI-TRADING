from __future__ import annotations

import subprocess
import sys
from pathlib import Path


_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "validate_env.py"


def test_bare_rate_limit_key_fails_with_clear_validation_error(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("AUTH_RATE_LIMIT_REQUESTS\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(_SCRIPT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "AUTH_RATE_LIMIT_REQUESTS='' must be a plain integer" in result.stdout


def test_missing_rate_limit_keys_use_documented_defaults(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(_SCRIPT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
