"""The Alembic smoke test must select the PostgreSQL driver CI installs."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def test_ci_alembic_url_names_the_installed_sync_driver() -> None:
    requirements = (ROOT / "requirements-ci.txt").read_text(encoding="utf-8")
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert "psycopg2-binary" in requirements
    assert "DATABASE_URL: postgresql+psycopg2://" in workflow, (
        "CI installs psycopg2-binary, so the Alembic URL must select the "
        "psycopg2 dialect explicitly instead of relying on SQLAlchemy's default"
    )


def test_postgres_migration_test_url_names_the_production_driver(monkeypatch) -> None:
    """One driver, said explicitly: the test must not rely on SQLAlchemy's default.

    ``drivername="postgresql"`` resolves to psycopg v3 under SQLAlchemy 2.1, which
    no requirements file installs; production installs psycopg2-binary. A test
    that picks the default driver errors with ``No module named 'psycopg'`` and
    so never reaches the server it exists to check.
    """
    import importlib

    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "psycopg2-binary" in requirements
    assert "psycopg[" not in requirements and "\npsycopg>" not in requirements

    module = importlib.import_module("tests.unit.test_migration_chain_runs_on_postgres")
    for var in module._URL_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("TEST_POSTGRES_URL", "postgresql://u@127.0.0.1:5432/db")
    url = module._admin_url()
    assert url is not None
    assert url.drivername == "postgresql+psycopg2", url.drivername
    monkeypatch.setenv("TEST_POSTGRES_URL", "postgresql+psycopg://u@127.0.0.1:5432/db")
    assert module._admin_url().drivername == "postgresql+psycopg2"
