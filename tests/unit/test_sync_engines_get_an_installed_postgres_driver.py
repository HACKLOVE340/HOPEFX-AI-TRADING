# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every sync engine built from DATABASE_URL must name a driver the image installs.

Regression (CI "Stack smoke test", 2026-12-13): the app container exited unhealthy
at ``scripts/preflight.sh`` step "[ 5/9 ] Database" with::

    error: No module named 'psycopg'

``requirements.lock`` pins SQLAlchemy 2.1, which made psycopg (v3) the driver a
bare ``postgresql://`` URL selects. The image installs ``psycopg2-binary`` only,
and ``docker-compose.yml`` sets ``DATABASE_URL=postgresql://…``. The preflight
check, ``alembic/env.py`` and the app's main engine all rewrote the async
spellings and passed the bare scheme through (``alembic/env.py`` even rewrote
``postgresql+asyncpg://`` and ``postgres://`` *to* the bare scheme), so each of
them would have failed the same way.

The rule now lives once, in ``database/dsn.py`` (standard library only), and the
tests here need neither SQLAlchemy nor a server: the preflight probe runs against
a stand-in ``sqlalchemy`` that behaves like 2.1 does for a URL with no driver.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


def _dsn():
    """Load database/dsn.py by path, as preflight does (no package import)."""
    spec = importlib.util.spec_from_file_location("hopefx_dsn_under_test", REPO / "database" / "dsn.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        # What docker-compose.yml and the generated .env files write.
        ("postgresql://hopefx@postgres:5432/hopefx", "postgresql+psycopg2://hopefx@postgres:5432/hopefx"),
        ("postgres://u@h:5432/d", "postgresql+psycopg2://u@h:5432/d"),
        ("postgresql+asyncpg://u@h:5432/d", "postgresql+psycopg2://u@h:5432/d"),
        ("postgresql+aiopg://u@h:5432/d", "postgresql+psycopg2://u@h:5432/d"),
        ("postgresql+psycopg_async://u@h:5432/d", "postgresql+psycopg2://u@h:5432/d"),
        ("sqlite+aiosqlite:///hopefx.db", "sqlite:///hopefx.db"),
        # Already a sync driver, or not PostgreSQL: unchanged.
        ("postgresql+psycopg2://u@h:5432/d", "postgresql+psycopg2://u@h:5432/d"),
        ("postgresql+psycopg://u@h:5432/d", "postgresql+psycopg://u@h:5432/d"),
        ("sqlite:///hopefx.db", "sqlite:///hopefx.db"),
        ("mysql+pymysql://u@h/d", "mysql+pymysql://u@h/d"),
        ("", ""),
    ],
)
def test_the_rule(configured, expected):
    assert _dsn().sync_database_url(configured) == expected


def test_only_the_scheme_is_touched():
    """Credentials, percent-escapes and the query survive byte for byte."""
    url = "postgresql://app%40ops@/hopefx?host=%2Ftmp%2Fpgdata&sslmode=require"
    out = _dsn().sync_database_url(url)
    assert out == "postgresql+psycopg2://app%40ops@/hopefx?host=%2Ftmp%2Fpgdata&sslmode=require"


# ── The preflight database probe, run for real ────────────────────────────────

_FAKE_SQLALCHEMY = textwrap.dedent(
    '''
    """Stand-in for SQLAlchemy 2.1: a URL with no driver selects psycopg 3."""
    import os

    def text(sql):
        return sql

    class _Conn:
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        def execute(self, stmt):
            return None

    class _Engine:
        def connect(self):
            return _Conn()

    def create_engine(url, **kwargs):
        with open(os.environ["FAKE_SA_RECORD"], "w") as fh:
            fh.write(url)
        scheme = url.split("://", 1)[0]
        if scheme == "postgresql":
            raise ModuleNotFoundError("No module named 'psycopg'")
        if scheme == "postgres":
            raise Exception("Can't load plugin: sqlalchemy.dialects:postgres")
        return _Engine()
    '''
)


def _preflight_db_probe() -> str:
    script = (REPO / "scripts" / "preflight.sh").read_text(encoding="utf-8")
    match = re.search(
        r"DB_CHECK=\$\(python3 - 2>\"\$\{DB_ERR_FILE\}\" <<'PYEOF'\n(.*?)\nPYEOF\n",
        script,
        re.S,
    )
    assert match, "preflight.sh no longer has the DB_CHECK heredoc this test runs"
    return match.group(1)


@pytest.mark.parametrize(
    "configured",
    [
        "postgresql://hopefx@postgres:5432/hopefx",
        "postgres://hopefx@postgres:5432/hopefx",
        "postgresql+asyncpg://hopefx@postgres:5432/hopefx",
    ],
)
def test_the_preflight_probe_opens_the_compose_url(tmp_path, configured):
    """On the pre-fix script this printed ``error: No module named 'psycopg'``."""
    fake = tmp_path / "fake"
    (fake / "sqlalchemy").mkdir(parents=True)
    (fake / "sqlalchemy" / "__init__.py").write_text(_FAKE_SQLALCHEMY, encoding="utf-8")
    record = tmp_path / "url.txt"
    env = {
        **os.environ,
        "PYTHONPATH": str(fake),
        "DATABASE_URL": configured,
        "FAKE_SA_RECORD": str(record),
    }
    proc = subprocess.run(
        [sys.executable, "-"],
        input=_preflight_db_probe(),
        capture_output=True,
        text=True,
        cwd=REPO,  # preflight.sh cd's to the repository root before this step
        env=env,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "ok"
    assert record.read_text(encoding="utf-8").startswith("postgresql+psycopg2://")


# ── Every other sync-engine call site uses the same rule ──────────────────────

#: Places that hand DATABASE_URL (or a config value derived from it) to a sync
#: ``create_engine``. Each carried its own partial copy of the rewrite.
_CALL_SITES = (
    "alembic/env.py",
    "core/startup_factories.py",
    "database/connection.py",
    "api/health.py",
    "api/status.py",
    "api/superadmin/reliability.py",
    "database_init.py",
    "database/optimization.py",
    "cli.py",
    "scripts/bootstrap_dev.py",
    "scripts/create_admin.py",
    "scripts/create_superadmin.py",
    "finance/order_journal.py",
)


@pytest.mark.parametrize("rel", _CALL_SITES)
def test_each_sync_engine_call_site_uses_the_shared_rule(rel):
    text = (REPO / rel).read_text(encoding="utf-8")
    assert "sync_database_url(" in text, f"{rel} builds a sync engine without database/dsn.py"


def test_alembic_no_longer_rewrites_urls_to_the_bare_scheme():
    """``.replace(..., "postgresql://")`` is how env.py turned a working
    ``postgresql+asyncpg://`` into one SQLAlchemy 2.1 reads as psycopg 3."""
    text = (REPO / "alembic" / "env.py").read_text(encoding="utf-8")
    assert '"postgresql://")' not in text
