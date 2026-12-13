# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""One rule for turning a configured ``DATABASE_URL`` into a SYNC engine URL.

Standard library only, so the shell preflight (``scripts/preflight.sh``) can load
this file by path before anything else is importable, and so it can be tested
without SQLAlchemy installed.

Why it exists
-------------
SQLAlchemy 2.1 changed the driver a bare ``postgresql://`` URL selects: it is now
psycopg (v3), not psycopg2. ``requirements.txt`` installs ``psycopg2-binary``
and no requirements file installs psycopg 3, so every sync engine built from a
bare ``postgresql://`` URL failed with ``No module named 'psycopg'``. That is
what killed the app container in CI's stack smoke test at preflight step
"[ 5/9 ] Database": ``docker-compose.yml`` sets ``DATABASE_URL=postgresql://…``.

Several modules each carried their own copy of this normalisation, each
covering a different subset of spellings (one mapped only ``+asyncpg``, one
mapped ``postgres://`` to the bare scheme, which now means psycopg 3). They all
call this function now, so the next driver change is made in one place.

What it does
------------
* async drivers become the matching sync driver:
  ``sqlite+aiosqlite`` -> ``sqlite``; ``postgresql+asyncpg`` /
  ``postgresql+aiopg`` / ``postgresql+psycopg_async`` -> ``postgresql+psycopg2``;
* a PostgreSQL URL that names NO driver (``postgresql://``, and the legacy
  ``postgres://`` that SQLAlchemy 2 rejects outright) gets ``+psycopg2``, the
  driver the image installs;
* a URL that already names a sync driver is returned unchanged. An operator who
  writes ``postgresql+psycopg://`` asked for psycopg 3 by name; rewriting that
  silently would hide the decision, so it is left to fail loudly if the driver
  is absent.

Only the scheme is touched; the rest of the URL (credentials, host, query) is
returned byte for byte.
"""

from __future__ import annotations

#: The sync PostgreSQL driver the runtime image installs (``psycopg2-binary``).
SYNC_POSTGRES_SCHEME = "postgresql+psycopg2://"

#: Scheme prefix -> sync replacement. Checked in order, first match wins.
_SYNC_REWRITES: tuple[tuple[str, str], ...] = (
    ("sqlite+aiosqlite://", "sqlite://"),
    ("postgresql+asyncpg://", SYNC_POSTGRES_SCHEME),
    ("postgresql+aiopg://", SYNC_POSTGRES_SCHEME),
    ("postgresql+psycopg_async://", SYNC_POSTGRES_SCHEME),
    # No driver named: SQLAlchemy 2.1 would pick psycopg 3, which is not installed.
    ("postgresql://", SYNC_POSTGRES_SCHEME),
    # Heroku/Railway style; SQLAlchemy 2 has no "postgres" dialect at all.
    ("postgres://", SYNC_POSTGRES_SCHEME),
)


def sync_database_url(url: str) -> str:
    """Return *url* with a scheme a synchronous ``create_engine`` can open.

    See the module docstring for the mapping. Anything not listed (an explicit
    sync driver, MySQL, an empty string) is returned unchanged.
    """
    if not url:
        return url
    for prefix, replacement in _SYNC_REWRITES:
        if url.startswith(prefix):
            return replacement + url[len(prefix) :]
    return url


__all__ = ["SYNC_POSTGRES_SCHEME", "sync_database_url"]
