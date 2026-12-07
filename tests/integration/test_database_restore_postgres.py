# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The PostgreSQL backup is restored into a real database, and the rows compared.

`tests/unit/test_database_restore.py` proves the SQLite round trip with no
external service, so it runs everywhere. This file proves the half that only a
real server can prove: that `pg_dump` output written by `database.backup`
actually loads, and that what comes back is what went in.

It is not a mock. It creates a scratch database, writes rows, backs it up,
restores into a second scratch database, and compares a checksum over the data.
Because it needs a server, it used to be written as "skip if the environment has
none" — and an untested restore is the whole defect this phase exists to close, so
a test that always skips would recreate it in a new place. The server is therefore
*found or started*: `HOPEFX_TEST_PG_URL`/`DATABASE_URL` when one is configured (CI's
`postgres:16` service), otherwise the `pgserver` wheel, whose bundled distribution
supplies the `psql`/`pg_dump` these tests shell out to as well as the server.

Two kinds of absence are reported differently, because they are different facts. No
server anywhere is an environment fact and skips, saying UNPROVEN — "0 failures" from
a suite that ran nothing is the reading this repository has been caught by before. A
*reachable server with no client binary* is not: it meant this file skipped on a CI
runner whose `postgresql-client` was absent while the job's comment claimed the proof
ran, so under `HOPEFX_REQUIRE_POSTGRES=1` (already set for this job, already used to
make the Alembic chain's skip a failure) it fails and names the tool it looked for.
"""

from __future__ import annotations

import gzip
import os
import subprocess  # nosec B404 — fixed argument lists, no shell
import uuid
from pathlib import Path
from urllib.parse import urlparse

import pytest
from tests.integration._postgres_server import (
    configured_server,
    socket_dir_in_url,
)

from database.backup import run_backup
from database.restore import BackupFormat, RestoreRefused, verify_backup

pytestmark = [pytest.mark.integration]

_CHECKSUM = "SELECT md5(string_agg(symbol || qty::text, ',' ORDER BY id)) FROM trades"

#: The tools this file shells out to. Naming them matters because the skip message has to say which
#: one was missing: "PostgreSQL not reachable" was written about the server and got used about the
#: client, which is a different fact with a different remedy.
_CLIENT_TOOLS = ("psql", "pg_dump")


def _require_server() -> bool:
    """Is a missing PostgreSQL an error here rather than a skip?

    `HOPEFX_REQUIRE_POSTGRES` is CI's existing switch for exactly this question — it already turns
    the Alembic chain's skip into a failure, because a service that is configured and then absent is
    a broken job, not an environment fact. This test used to skip regardless, so on a runner without
    the client binaries the one proof that a backup loads was silently not run while the job's own
    comment claimed it was.
    """
    return os.getenv("HOPEFX_REQUIRE_POSTGRES", "").strip().lower() in ("1", "true", "yes")


def _server_url() -> str | None:
    """A libpq URL for a reachable server, or None.

    The driver suffix is dropped here rather than in the caller: `psql` and `pg_dump` speak libpq and
    refuse a SQLAlchemy scheme, and `database.backup._backup_postgres` raises on one too.
    """
    raw = os.getenv("TEST_POSTGRES_URL") or os.getenv("HOPEFX_TEST_PG_URL") or os.getenv("DATABASE_URL") or ""
    if not raw:
        return None
    if urlparse(raw).scheme.split("+")[0] not in ("postgresql", "postgres"):
        return None  # a sqlite DATABASE_URL is not a PostgreSQL server
    return raw


def _psql(url: str, database: str, sql: str, *, stdin: bytes | None = None) -> str:
    parsed = urlparse(url)
    cmd = ["psql", "--no-password", "-v", "ON_ERROR_STOP=1", "-tAq"]
    if parsed.hostname:
        cmd += ["-h", parsed.hostname]
    else:
        # A URL naming a unix socket directory (`?host=/tmp/pgdata`, which is how `pgserver`
        # describes itself) has no host and no port. Silently omitting `-h` sends the client to
        # `/var/run/postgresql` instead — a different server, or none — and the failure then reads as
        # "PostgreSQL not reachable" when the reachable server was fine all along.
        socket_dir = socket_dir_in_url(url)
        if socket_dir:
            cmd += ["-h", socket_dir]
    if parsed.port:
        cmd += ["-p", str(parsed.port)]
    if parsed.username:
        cmd += ["-U", parsed.username]
    cmd += ["-d", database]
    if sql:
        cmd += ["-c", sql]
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    result = subprocess.run(cmd, input=stdin, capture_output=True, env=env, check=False)  # nosec B603
    if result.returncode != 0:
        raise RuntimeError(f"psql failed: {result.stderr.decode(errors='replace')[:800]}")
    return result.stdout.decode(errors="replace").strip()


@pytest.fixture(scope="module")
def server(request, tmp_path_factory: pytest.TempPathFactory) -> str:
    """A real server the `psql`/`pg_dump` on `PATH` can reach, started locally if need be.

    Two facts are separated on purpose. *Which server* is an environment question, so no server being
    findable or startable is a skip that says UNPROVEN. *Whether the client exists* is not: a running
    server with no `psql` used to fall into the same skip, which is how a suite reports 0 failures for
    a restore nobody performed. Under `HOPEFX_REQUIRE_POSTGRES` the second case fails loudly, and it
    is named for what is missing.
    """
    bundle = configured_server(tmp_path_factory)
    with bundle as (url, extra_env):
        missing = [tool for tool in _CLIENT_TOOLS if not _on_path(tool, extra_env)]
        if missing:
            message = (
                f"a PostgreSQL server is reachable but {'/'.join(missing)} is not on PATH — the "
                "restore is UNPROVEN, and installing the client (postgresql-client on CI, or the "
                "client binaries bundled in the `pgserver` wheel) is the fix"
            )
            if _require_server():
                pytest.fail(message)
            pytest.skip(message)
        saved = {key: os.environ.get(key) for key in extra_env}
        os.environ.update(extra_env)
        try:
            try:
                _psql(url, urlparse(url).path.lstrip("/") or "postgres", "SELECT 1")
            except (RuntimeError, FileNotFoundError) as exc:
                reason = f"PostgreSQL not reachable — restore is UNPROVEN here: {exc}"
                if _require_server():
                    pytest.fail(reason)
                pytest.skip(reason)
            yield url
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def _on_path(tool: str, extra_env: dict[str, str]) -> bool:
    """Would a subprocess with `extra_env` applied find `tool`?

    Checked the way the child will check it — against the env it is about to inherit, not the parent's
    `PATH`. The first version of this helper asked `shutil.which(tool)` alone and called CI's own
    client "missing" because it looked before the fixture had applied the PATH entry.
    """
    search = extra_env.get("PATH") or os.environ.get("PATH", "")
    return any(
        directory and os.access(os.path.join(directory, tool), os.X_OK) for directory in search.split(os.pathsep)
    )


@pytest.fixture
def scratch(server: str):
    """Two throwaway databases, dropped whatever the test does."""
    parsed = urlparse(server)
    admin = parsed.path.lstrip("/") or "postgres"
    tag = uuid.uuid4().hex[:10]
    live, restored = f"hopefx_bk_{tag}", f"hopefx_rs_{tag}"
    _psql(server, admin, f'CREATE DATABASE "{live}"')
    _psql(server, admin, f'CREATE DATABASE "{restored}"')
    try:
        yield server, live, restored
    finally:
        for name in (live, restored):
            try:
                _psql(server, admin, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            except RuntimeError:  # nosec B110 — cleanup must not mask the test result
                pass


def _url_for(server: str, database: str) -> str:
    parsed = urlparse(server)
    return parsed._replace(path=f"/{database}").geturl()


class TestTheRoundTripAgainstARealServer:
    def test_rows_survive_backup_and_restore(self, scratch, tmp_path: Path) -> None:
        server, live, restored = scratch
        _psql(
            server,
            live,
            "CREATE TABLE trades (id serial PRIMARY KEY, symbol text NOT NULL, "
            "qty numeric(12,4) NOT NULL);"
            "INSERT INTO trades (symbol, qty) "
            "SELECT 'XAUUSD', (n * 0.05)::numeric(12,4) FROM generate_series(1,7) n;",
        )
        before = _psql(server, live, _CHECKSUM)
        assert before, "the source database produced no checksum — the test would prove nothing"

        blob = run_backup(_url_for(server, live), backup_dir=tmp_path)
        report = verify_backup(blob)
        assert report.format is BackupFormat.POSTGRES_SQL
        assert report.tables >= 1

        with gzip.open(blob, "rb") as fh:
            _psql(server, restored, "", stdin=fh.read())

        after = _psql(server, restored, _CHECKSUM)
        assert after == before, f"restored data differs: {before} != {after}"
        assert _psql(server, restored, "SELECT count(*) FROM trades") == "7"


class TestTheVerifierRefusesARealDamagedDump:
    """Rule 1 against a genuine pg_dump rather than a fabricated string."""

    def test_a_truncated_real_dump_is_refused(self, scratch, tmp_path: Path) -> None:
        server, live, _ = scratch
        _psql(server, live, "CREATE TABLE trades (id serial PRIMARY KEY, symbol text, qty numeric);")
        blob = run_backup(_url_for(server, live), backup_dir=tmp_path)

        raw = blob.read_bytes()
        truncated = tmp_path / "truncated.sql.gz"
        truncated.write_bytes(raw[: len(raw) // 2])
        with pytest.raises(RestoreRefused):
            verify_backup(truncated)

    def test_a_dump_of_an_empty_database_is_refused(self, scratch, tmp_path: Path) -> None:
        # pg_dump against a database with no objects emits a banner and nothing
        # else. It compresses, it decompresses, and it restores to nothing —
        # the PostgreSQL twin of the SQLite WAL defect.
        server, _live, empty = scratch
        blob = run_backup(_url_for(server, empty), backup_dir=tmp_path)
        with pytest.raises(RestoreRefused, match="no statements"):
            verify_backup(blob)
