"""The migration probe must select a sync database driver shipped at runtime."""

import pytest

from api.health import _sync_migration_database_url


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        (
            "postgresql+asyncpg://operator@db.example/hopefx",
            "postgresql+psycopg2://operator@db.example/hopefx",
        ),
        (
            "postgresql+aiopg://operator@db.example/hopefx",
            "postgresql+psycopg2://operator@db.example/hopefx",
        ),
        (
            "postgresql://operator@db.example/hopefx",
            "postgresql+psycopg2://operator@db.example/hopefx",
        ),
        (
            "postgres://operator@db.example/hopefx",
            "postgresql+psycopg2://operator@db.example/hopefx",
        ),
        (
            "sqlite+aiosqlite:////tmp/hopefx.db",
            "sqlite:////tmp/hopefx.db",
        ),
        (
            "postgresql+psycopg://operator@db.example/hopefx",
            "postgresql+psycopg://operator@db.example/hopefx",
        ),
    ],
)
def test_sync_migration_url_uses_installed_driver(configured: str, expected: str) -> None:
    assert _sync_migration_database_url(configured) == expected
