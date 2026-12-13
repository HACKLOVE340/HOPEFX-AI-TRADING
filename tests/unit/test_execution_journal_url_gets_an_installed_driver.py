"""The execution journal's own database URL gets the driver the image installs.

``finance/order_journal.py`` opens a private sync engine from
``HOPEFX_EXECUTION_JOURNAL_URL``. SQLAlchemy 2.1 maps a bare ``postgresql://``
URL to psycopg (v3), which no requirements file installs, so an operator who
pointed the journal at PostgreSQL with the usual spelling got
``No module named 'psycopg'`` — the same failure that stopped the stack smoke
test. The journal now passes its URL through ``database/dsn.py`` like every
other sync engine.

SQLAlchemy is replaced by a recording fake so this runs without it installed.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _load_journal_module():
    spec = importlib.util.spec_from_file_location(
        "hopefx_order_journal_under_test", REPO / "finance" / "order_journal.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def recorded_urls(monkeypatch):
    urls: list[str] = []

    fake_sqlalchemy = types.ModuleType("sqlalchemy")

    def create_engine(url, *args, **kwargs):
        urls.append(str(url))
        return object()

    fake_sqlalchemy.create_engine = create_engine
    fake_orm = types.ModuleType("sqlalchemy.orm")
    fake_orm.sessionmaker = lambda **kwargs: ("sessionmaker", kwargs)
    fake_sqlalchemy.orm = fake_orm

    class _Metadata:
        def create_all(self, engine, tables=None):
            return None

    fake_models = types.ModuleType("database.models")
    fake_models.Base = types.SimpleNamespace(metadata=_Metadata())
    fake_models.Order = types.SimpleNamespace(__table__="orders")

    # The real rule under test, loaded by path so the database package's own
    # imports (which need the full stack) do not run here.
    dsn_spec = importlib.util.spec_from_file_location("database.dsn", REPO / "database" / "dsn.py")
    real_dsn = importlib.util.module_from_spec(dsn_spec)
    assert dsn_spec.loader is not None
    dsn_spec.loader.exec_module(real_dsn)
    fake_database = types.ModuleType("database")
    fake_database.__path__ = []  # a package, so "database.dsn" resolves from sys.modules
    fake_database.dsn = real_dsn
    fake_database.models = fake_models

    monkeypatch.setitem(sys.modules, "database", fake_database)
    monkeypatch.setitem(sys.modules, "database.dsn", real_dsn)
    monkeypatch.setitem(sys.modules, "sqlalchemy", fake_sqlalchemy)
    monkeypatch.setitem(sys.modules, "sqlalchemy.orm", fake_orm)
    monkeypatch.setitem(sys.modules, "database.models", fake_models)
    return urls


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        ("postgresql://u:p@db:5432/hopefx", "postgresql+psycopg2://u:p@db:5432/hopefx"),
        ("postgres://u:p@db:5432/hopefx", "postgresql+psycopg2://u:p@db:5432/hopefx"),
        ("postgresql+asyncpg://u:p@db/hopefx", "postgresql+psycopg2://u:p@db/hopefx"),
        ("sqlite:///tmp/journal.db", "sqlite:///tmp/journal.db"),
    ],
)
def test_the_journal_engine_uses_an_installed_driver(recorded_urls, configured, expected):
    journal = _load_journal_module()

    journal._private_session_factory(configured)

    assert recorded_urls == [expected]
