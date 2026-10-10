# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""No setup instruction may produce a .env the app refuses to start with.

Owner report, 2026-09-26: "the env file doesn't generate correctly". Measured
2026-10-01, the two instructions most guides gave both fail by construction:

* ``cp .env.example .env`` -- the template ships ``APP_ENV=production`` and
  ``CHANGE_ME_*`` placeholders. ``config/startup_validator.py`` rejects it with
  12 errors as shipped, and still rejects it with ``APP_ENV=development``
  (placeholder JWT secret). Its ``DATABASE_URL`` also names the host
  ``postgres``, which resolves only inside Docker Compose. Twenty occurrences
  across seventeen files gave this instruction.
* ``python quickstart.py`` -- README's step 2. The root ``quickstart.py`` is a
  leftover generator that writes to ``/mnt/kimi/output/...``; it exits 1 with
  ``FileNotFoundError`` on every OS and writes no .env.

The generators that do work, each verified by execution against the startup
validator: ``scripts/bootstrap_dev.py`` (local; run by ``start.sh`` /
``start.ps1`` / ``start.bat``), ``scripts/bootstrap_env.py`` and
``deployments/gen_env.sh`` (production).
"""

from __future__ import annotations

import re
import subprocess  # nosec B404 -- git ls-files, fixed argv
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]

_BROKEN = {
    re.compile(r"\b(cp|copy)\s+\.env\.example\s+\.env\b"): "copies a template the startup validator rejects",
    re.compile(r"\bpython3?\s+quickstart\.py\b"): "runs a script that exits 1 and writes no .env",
}

#: Historical records describe what was true when written; they are not instructions.
_EXEMPT_PREFIXES = ("docs/archive/", "docs/audit/", ".claude/", "tests/")


def _tracked_text_files() -> list[str]:
    out = subprocess.run(  # nosec B603 B607 -- fixed argv
        ["git", "ls-files", "*.md", "*.yml", "*.yaml", "*.sh", "*.ps1", "*.bat", "*.py", "*.txt"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [p for p in out.stdout.splitlines() if not p.startswith(_EXEMPT_PREFIXES)]


def test_the_scan_sees_the_files_that_used_to_carry_the_instruction():
    files = set(_tracked_text_files())
    for expected in ("README.md", "DEPLOYMENT.md", "docs/QUICKSTART.md", "docker-compose.yml"):
        assert expected in files, f"{expected} is outside the scan -- the guard would pass vacuously"


def test_no_setup_instruction_produces_an_env_the_app_refuses():
    offenders: list[str] = []
    for rel in _tracked_text_files():
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            for pattern, why in _BROKEN.items():
                if pattern.search(line):
                    offenders.append(f"{rel}:{number}: {line.strip()[:90]}  -- {why}")
    assert not offenders, (
        "Use scripts/bootstrap_dev.py (local) or scripts/bootstrap_env.py / deployments/gen_env.sh "
        "(production) instead:\n" + "\n".join(offenders)
    )
