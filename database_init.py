# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
database_init.py
================
Thin entry-point for database initialisation.

All real logic lives in the ``database/`` package:
  - database.connection  — connection pooling, retries, health checks
  - database.models      — SQLAlchemy ORM models (Configuration, AuditLog, …)
  - database.user_models — User, Session, APIKey models

This module provides:
  - initialize_database(db_url)  — create tables + run Alembic migrations
  - validate_schema(engine)      — assert all expected tables are present
  - recover_database(file_path)  — attempt SQLite WAL recovery or pg_dump restore
"""

from __future__ import annotations

import contextlib
import logging
import os
from pathlib import Path
from utils.redaction import redact_url

logger = logging.getLogger(__name__)

# TimescaleDB hypertable definitions: (table_name, time_column, chunk_interval)
_HYPERTABLES: list[tuple[str, str, str]] = [
    ("market_data", "timestamp", "7 days"),
    ("account_snapshots", "timestamp", "1 day"),
    ("performance_metric_samples", "timestamp", "7 days"),
]

# PostgreSQL extensions required for production
_REQUIRED_EXTENSIONS: list[str] = ["timescaledb", "pg_stat_statements"]
_OPTIONAL_EXTENSIONS: list[str] = ["pg_trgm", "btree_gin"]


def initialize_database(db_url: str | None = None) -> None:
    """Run pending Alembic migrations; in development/test, create_all() first.

    Outside development and test (an unset APP_ENV counts as production) this
    never runs create_all() and a failed upgrade raises ``RuntimeError``.

    Args:
        db_url: SQLAlchemy connection URL.  Defaults to the DATABASE_URL
                environment variable, then ``sqlite:///trading.db``.
    """
    if db_url is None:
        db_url = os.getenv("DATABASE_URL", "")
        if not db_url:
            db_url = "sqlite:///hopefx.db"
            logger.warning(
                "DATABASE_URL is not set — using SQLite fallback (%s). "
                "SQLite does not support concurrent writes and will corrupt "
                "under multi-worker load. "
                "Set DATABASE_URL=postgresql://user:pass@host:5432/hopefx for production.",  # pragma: allowlist secret
                redact_url(db_url),
            )

    from sqlalchemy import create_engine

    from database.schema_state import RUNBOOK, create_all_is_schema_source

    from database.dsn import sync_database_url

    engine = create_engine(sync_database_url(db_url))
    # create_all() is a schema source only in development and test
    # (utils.production_guard.current_env; UNSET is production). Everywhere else
    # the schema comes from the migrations alone, and a failed upgrade raises.
    local = create_all_is_schema_source()

    # Create tables defined in both model modules.
    if local:
        try:
            from database.models import Base as CoreBase

            CoreBase.metadata.create_all(engine)
            logger.info("Core tables created/verified")
        except Exception as exc:
            logger.warning("Could not create core tables: %s", exc)

        try:
            from database.user_models import Base as UserBase

            UserBase.metadata.create_all(engine)
            logger.info("User tables created/verified")
        except Exception as exc:
            logger.warning("Could not create user tables: %s", exc)
    else:
        logger.info("Not running create_all() outside development/test — the migrations build the schema.")

    # Run Alembic migrations if alembic.ini is present.
    alembic_ini = os.path.join(Path(__file__).parent, "alembic.ini")
    if Path(alembic_ini).exists():
        try:
            from alembic.config import Config  # pylint: disable=no-name-in-module

            from alembic import command  # pylint: disable=no-name-in-module

            alembic_cfg = Config(alembic_ini)
            with engine.begin() as connection:
                alembic_cfg.attributes["connection"] = connection
                command.upgrade(alembic_cfg, "head")
            logger.info("Alembic migrations applied")
        except Exception as exc:
            if not local:
                engine.dispose()
                raise RuntimeError(
                    f"alembic upgrade head failed: {exc}. The database was not stamped and "
                    f"create_all() was not run. Fix the migration and re-run; see {RUNBOOK}."
                ) from exc
            logger.warning("Alembic migration failed (non-fatal in dev): %s", exc)
    elif not local:
        engine.dispose()
        raise RuntimeError(
            f"{alembic_ini} not found: outside development/test the migrations are the only schema source."
        )
    else:
        logger.debug("alembic.ini not found — skipping migrations")

    # TimescaleDB hypertables (PostgreSQL only)
    if "postgresql" in db_url:
        _setup_timescaledb(engine)

    engine.dispose()
    logger.info("Database initialised: %s", db_url.split("@")[-1])  # hide credentials


def _setup_timescaledb(engine) -> None:
    """
    Create TimescaleDB extension and convert time-series tables to hypertables.

    Safe to call on databases that already have TimescaleDB configured —
    all operations are idempotent (IF NOT EXISTS / migrate_data => false).

    Skips silently when TimescaleDB is not installed on the PostgreSQL server.
    """
    from sqlalchemy import text

    try:
        with engine.begin() as conn:
            # Check if TimescaleDB is available
            result = conn.execute(text("SELECT COUNT(*) FROM pg_available_extensions WHERE name = 'timescaledb'"))
            if result.scalar() == 0:
                logger.info(
                    "TimescaleDB extension not available on this PostgreSQL server — "
                    "skipping hypertable setup. Install timescaledb for time-series optimisation."
                )
                return

            # Create extension if not already present
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE"))
            logger.info("TimescaleDB extension enabled")

            # Convert tables to hypertables
            for table_name, time_col, chunk_interval in _HYPERTABLES:
                # Check if already a hypertable
                result = conn.execute(
                    text("SELECT COUNT(*) FROM timescaledb_information.hypertables WHERE hypertable_name = :tbl"),
                    {"tbl": table_name},
                )
                if result.scalar() > 0:
                    logger.debug("Hypertable already exists: %s", table_name)
                    continue

                # Check if table exists before converting
                result = conn.execute(
                    text(
                        "SELECT COUNT(*) FROM information_schema.tables "
                        "WHERE table_name = :tbl AND table_schema = 'public'"
                    ),
                    {"tbl": table_name},
                )
                if result.scalar() == 0:
                    logger.debug("Table %s does not exist yet — skipping hypertable", table_name)
                    continue

                conn.execute(
                    text(
                        f"SELECT create_hypertable("  # nosec B608 — table/col names from internal constant
                        f"  '{table_name}', '{time_col}', "
                        f"  chunk_time_interval => INTERVAL '{chunk_interval}', "
                        f"  migrate_data => true, "
                        f"  if_not_exists => true"
                        f")"
                    )
                )
                logger.info(
                    "Hypertable created: %s (time_col=%s, chunk=%s)",
                    table_name,
                    time_col,
                    chunk_interval,
                )

    except Exception as exc:
        logger.warning("TimescaleDB setup failed (non-fatal — falling back to plain PostgreSQL): %s", exc)


def check_extensions(engine) -> dict[str, bool]:
    """
    Check which PostgreSQL extensions are installed.

    Returns a dict mapping extension name → installed (bool).
    Logs warnings for missing required extensions.
    """
    from sqlalchemy import text

    if "postgresql" not in str(engine.url):
        return {}

    results: dict[str, bool] = {}
    try:
        with engine.connect() as conn:
            for ext in _REQUIRED_EXTENSIONS + _OPTIONAL_EXTENSIONS:
                row = conn.execute(
                    text("SELECT COUNT(*) FROM pg_extension WHERE extname = :ext"),
                    {"ext": ext},
                )
                installed = row.scalar() > 0
                results[ext] = installed
                if not installed and ext in _REQUIRED_EXTENSIONS:
                    logger.warning(
                        "Required PostgreSQL extension '%s' is NOT installed. Run: CREATE EXTENSION IF NOT EXISTS %s;",
                        ext,
                        ext,
                    )
    except Exception as exc:
        logger.warning("Extension check failed: %s", exc)

    return results


def validate_schema(engine) -> dict[str, list[str]]:
    """Verify that all expected tables exist in the database.

    Returns a dict with keys ``present`` and ``missing``.
    Raises ``RuntimeError`` if any required tables are absent.
    """
    from sqlalchemy import inspect as sa_inspect

    inspector = sa_inspect(engine)
    existing = set(inspector.get_table_names())

    required: set[str] = set()
    for base_path in ("database.models", "database.user_models"):
        try:
            import importlib

            mod = importlib.import_module(base_path)
            base = getattr(mod, "Base", None)
            if base is not None:
                required.update(base.metadata.tables.keys())
        except Exception as exc:
            logger.debug("Could not inspect %s: %s", base_path, exc)

    present = sorted(required & existing)
    missing = sorted(required - existing)

    if missing:
        raise RuntimeError(
            f"Schema validation failed — missing tables: {missing}. "
            "Run initialize_database() or apply Alembic migrations."
        )

    logger.info("Schema validation passed: %d tables present", len(present))
    return {"present": present, "missing": missing}


def recover_database(file_path: str) -> bool:
    """Attempt to recover a corrupted SQLite database or restore from a dump.

    For SQLite: uses the ``.dump`` pragma to export and re-import data,
    which recovers from WAL corruption.

    For PostgreSQL dump files (.sql / .dump): delegates to ``psql`` /
    ``pg_restore`` via subprocess.

    Returns True on success, False on failure.
    """
    import pathlib
    import subprocess  # nosec B404 - controlled invocation for DB recovery only

    path = pathlib.Path(file_path)
    if not path.exists():
        logger.error("recover_database: file not found: %s", file_path)
        return False

    suffix = path.suffix.lower()

    # ── SQLite recovery via .dump pragma ──────────────────────────────────────
    if suffix in (".db", ".sqlite", ".sqlite3"):
        recovered = path.with_suffix(".recovered.db")
        try:
            import sqlite3

            src = sqlite3.connect(str(path))
            dst = sqlite3.connect(str(recovered))
            for line in src.iterdump():
                with contextlib.suppress(sqlite3.Error):
                    # skip rows that fail (e.g. constraint violations in corrupt data)
                    dst.execute(line)
            dst.commit()
            src.close()
            dst.close()
            logger.info("SQLite recovery complete: %s → %s", path, recovered)
            return True
        except Exception as exc:
            logger.error("SQLite recovery failed: %s", exc)
            return False

    # ── PostgreSQL plain-SQL dump (.sql) ──────────────────────────────────────
    if suffix == ".sql":
        db_url = os.getenv("DATABASE_URL", "")
        if not db_url.startswith("postgresql"):
            logger.error("recover_database: .sql restore requires DATABASE_URL=postgresql://...")
            return False
        try:
            result = subprocess.run(  # nosec B603 B607 - controlled args, no user input
                ["psql", db_url, "-f", str(path)],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if result.returncode != 0:
                logger.error("psql restore failed: %s", result.stderr[:500])
                return False
            logger.info("PostgreSQL SQL restore complete from %s", path)
            return True
        except Exception as exc:
            logger.error("PostgreSQL restore failed: %s", exc)
            return False

    # ── PostgreSQL custom-format dump (.dump) ─────────────────────────────────
    if suffix == ".dump":
        db_url = os.getenv("DATABASE_URL", "")
        if not db_url.startswith("postgresql"):
            logger.error("recover_database: .dump restore requires DATABASE_URL=postgresql://...")
            return False
        try:
            result = subprocess.run(  # nosec B603 B607 - controlled args, no user input
                ["pg_restore", "--clean", "--if-exists", "-d", db_url, str(path)],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if result.returncode != 0:
                logger.error("pg_restore failed: %s", result.stderr[:500])
                return False
            logger.info("PostgreSQL custom restore complete from %s", path)
            return True
        except Exception as exc:
            logger.error("pg_restore failed: %s", exc)
            return False

    logger.error("recover_database: unsupported file type '%s'", suffix)
    return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    db_url = os.getenv("DATABASE_URL", "sqlite:///trading.db")
    initialize_database(db_url)
