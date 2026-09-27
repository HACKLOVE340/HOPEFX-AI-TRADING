"""The synchronous CI fixture must select the driver that CI installs."""

from __future__ import annotations

import os
import subprocess
import sys


def test_postgres_sync_fixture_uses_installed_psycopg2_driver() -> None:
    env = {**os.environ, "DATABASE_URL": "postgresql+asyncpg://localhost:5432/hopefx"}
    result = subprocess.run(  # nosec B603 — fixed interpreter and module under test
        [sys.executable, "-c", "from tests.fixtures.db import _SYNC_URL; print(_SYNC_URL)"],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    assert result.stdout.strip().startswith("postgresql+psycopg2://")
