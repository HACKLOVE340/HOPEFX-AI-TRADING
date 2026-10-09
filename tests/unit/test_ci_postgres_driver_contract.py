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
