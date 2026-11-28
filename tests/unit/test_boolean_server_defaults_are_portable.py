"""A Boolean column's server default must be valid DDL on SQLite AND PostgreSQL.

``user_sessions.two_factor_verified`` was declared ``server_default=text("0")``.
SQLite stores booleans as integers and accepts it; PostgreSQL refuses it::

    psycopg2.errors.DatatypeMismatch: column "two_factor_verified" is of type
    boolean but default expression is of type integer

so ``Base.metadata.create_all()`` could not build the schema on the production
database. The first two tests need no server (they compile the DDL); the third
runs ``create_all`` against a real PostgreSQL and says so loudly when none is
configured -- ``HOPEFX_REQUIRE_POSTGRES=1`` turns that skip into a failure.
"""

from __future__ import annotations

import importlib.util
import io
import os
import warnings
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.schema import CreateTable

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
_URL_VARS = ("TEST_POSTGRES_URL", "HOPEFX_TEST_POSTGRES_URL", "HOPEFX_TEST_PG_URL", "DATABASE_URL")


def _ddl(dialect) -> str:
    from database.user_models import UserSession

    return str(CreateTable(UserSession.__table__).compile(dialect=dialect))


def _column_line(ddl: str) -> str:
    lines = [ln for ln in ddl.splitlines() if "two_factor_verified" in ln]
    assert lines, f"harness is blind: no two_factor_verified column in\n{ddl}"
    return lines[0].strip()


def test_model_ddl_has_no_integer_default_for_a_boolean_on_postgresql() -> None:
    line = _column_line(_ddl(postgresql.dialect()))
    assert "DEFAULT 0" not in line and "DEFAULT 1" not in line, line
    assert "DEFAULT false" in line, line


def test_model_ddl_still_defaults_to_not_verified_on_sqlite() -> None:
    # SQLite renders false as 0; the fail-closed default must survive there too.
    line = _column_line(_ddl(sqlite.dialect()))
    assert "DEFAULT 0" in line and "NOT NULL" in line, line


def _load(name: str):
    path = next((REPO / "alembic" / "versions").glob(f"{name}_*.py"))
    spec = importlib.util.spec_from_file_location(f"_mig_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("revision", ["b0c9d8e7f6a5", "e2f3a4b5c6d7"])  # pragma: allowlist secret
def test_migrations_that_add_the_column_emit_postgres_valid_sql(revision, monkeypatch) -> None:
    """Render the migration as offline PostgreSQL SQL; the default must not be 0."""
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    module = _load(revision)
    # Both migrations skip when the column is present; make them see it absent.
    if hasattr(module, "_existing_columns"):
        monkeypatch.setattr(module, "_existing_columns", lambda: {"id"})
    if hasattr(module, "_has_column"):
        monkeypatch.setattr(module, "_has_column", lambda bind: False)
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer})
    with Operations.context(context):
        monkeypatch.setattr(module.op, "get_bind", lambda: None, raising=False)
        module.upgrade()
    sql = buffer.getvalue()
    assert "two_factor_verified" in sql, f"harness is blind, nothing rendered:\n{sql}"
    assert "DEFAULT 0" not in sql, sql
    assert "DEFAULT false" in sql, sql


def _pg_url():
    for var in _URL_VARS:
        raw = os.getenv(var, "")
        if raw.split("://", 1)[0].split("+", 1)[0] in ("postgresql", "postgres"):
            return sa.engine.make_url(raw.replace("postgres://", "postgresql://", 1)).set(
                drivername="postgresql+psycopg2"
            )
    return None


def test_create_all_builds_user_sessions_on_a_real_postgresql() -> None:
    url = _pg_url()
    reason = f"none of {', '.join(_URL_VARS)} names a postgresql:// server -- create_all on PostgreSQL is UNPROVEN"
    if url is None:
        if os.getenv("HOPEFX_REQUIRE_POSTGRES", "").lower() in ("1", "true", "yes"):
            pytest.fail(reason, pytrace=False)
        warnings.warn(reason, stacklevel=1)
        pytest.skip(reason)
    from database.models import Base

    admin = sa.create_engine(url, isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 3})
    name = f"hopefx_ca_{os.getpid()}"
    try:
        with admin.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
        engine = sa.create_engine(url.set(database=name))
        try:
            Base.metadata.create_all(engine)
            with engine.connect() as conn:
                cols = {c["name"]: c for c in sa.inspect(conn).get_columns("user_sessions")}
                assert "two_factor_verified" in cols
                assert "false" in str(cols["two_factor_verified"]["default"]).lower()
        finally:
            engine.dispose()
    finally:
        with admin.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
