"""The startup migration must not replace the process's logging.

``alembic/env.py`` ran ``logging.config.fileConfig(alembic.ini)`` on every
upgrade, including the one the API runs inside its own process at startup
(``core/startup_factories.py::_migrate_or_refuse``). ``fileConfig`` removes every
handler on the root logger and sets the root level to WARNING, so after the
startup migration the process's own handlers were gone and an INFO record from
any logger left at NOTSET was dropped.

Seen as a flaky test: ``test_crypto_order_cancel.py::...completed_cancellation``
asserted on an ERROR from ``api.billing`` through ``caplog`` and read an empty
log once in 38 runs. The app's startup finishes in the background, so when the
migration ran during that test it removed caplog's handler from the root logger
and the ERROR went to alembic's stderr handler instead.

The upgrade the API runs now passes ``configure_logger=False``; the ``alembic``
command line still configures its own logging from ``alembic.ini``.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = [pytest.mark.unit]

REPO = Path(__file__).resolve().parents[2]


class _Collect(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def test_the_startup_migration_leaves_the_root_handlers_and_level_alone(tmp_path, monkeypatch):
    import sqlalchemy as sa

    from core.startup_factories import init_database

    url = f"sqlite:///{tmp_path / 'hopefx.db'}"
    monkeypatch.setenv("DATABASE_URL", url)  # alembic/env.py reads it, as in the pod
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.chdir(REPO)  # init_database reads "alembic.ini" from the working directory

    root = logging.getLogger()
    level_before = root.level
    marker = _Collect()
    root.addHandler(marker)
    root.setLevel(logging.INFO)
    state = SimpleNamespace(config=SimpleNamespace(database=SimpleNamespace(get_connection_string=lambda: url)))
    try:
        engine = asyncio.run(init_database(state))
        # A fresh database: the upgrade really ran (so alembic/env.py executed).
        assert engine is not None
        assert state.schema_state.verified is True
        assert marker in root.handlers, "the startup migration removed the process's root log handler"
        assert root.level == logging.INFO, "the startup migration changed the root log level"
        logging.getLogger("hopefx.after_startup_probe").info("still recorded after the migration")
        assert any(r.getMessage() == "still recorded after the migration" for r in marker.records)
    finally:
        root.removeHandler(marker)
        root.setLevel(level_before)
        engine = getattr(state, "db_engine", None)
        if isinstance(engine, sa.engine.Engine):
            engine.dispose()
