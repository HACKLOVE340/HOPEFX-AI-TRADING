# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A SQLite database built by the real Alembic chain, built once per process.

Thirteen ledger and fill-posting test files each ran `alembic upgrade head` in a
subprocess for every test, about 1.7 seconds apiece. That was most of the time
the `finance/__init__.py` coverage gate spent, and it made no test stricter: each
test still gets its own database file, migrated by the same chain. The chain now
runs once and the result is copied, which is what
`test_trade_executor_ledger_integration.py` already did for its own tests.

A copy, not a shared file: tests write to their database, and one test's rows
must never be visible to the next.
"""

from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_template: str | None = None
_template_dir: str | None = None


def _remove_template() -> None:
    if _template_dir is not None:
        shutil.rmtree(_template_dir, ignore_errors=True)


def _migrated_template() -> str:
    global _template, _template_dir
    if _template is None:
        _template_dir = tempfile.mkdtemp(prefix="migrated-template-")
        atexit.register(_remove_template)
        path = os.path.join(_template_dir, "template.db")
        result = subprocess.run(  # nosec B603 - fixed argv, test-only migration of a temp database
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=_REPO,
            env=dict(os.environ, DATABASE_URL=f"sqlite:///{path}"),
            capture_output=True,
            check=False,
            text=True,
        )
        assert result.returncode == 0, f"alembic upgrade head failed:\n{result.stderr[-2000:]}"
        _template = path
    return _template


def copy_migrated_database(url: str) -> None:
    """Create the SQLite file `url` names, already migrated to head."""
    prefix = "sqlite:///"
    assert url.startswith(prefix), f"only a SQLite file URL can be copied into place, got {url!r}"
    shutil.copyfile(_migrated_template(), url.removeprefix(prefix))
