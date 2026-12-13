# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A real PostgreSQL server, found or started, plus a fixture row that survives a moving schema.

Shared by `test_ledger_guards_on_real_postgres.py` and
`test_schema_constraints_enforced_on_real_postgres.py` rather than duplicated, because the
delicate part is not the SQL — it is the decision tree about where a server comes from, and two
copies of that drift.

**Where the server comes from**, in order:

1. `HOPEFX_TEST_PG_URL`, else `DATABASE_URL`, if it names a PostgreSQL server. CI's `test` job
   already satisfies this (`image: postgres:16` plus a `postgresql+asyncpg://…` `DATABASE_URL`),
   which is why proving a constraint needs no new dependency there.
2. `pgserver` from PyPI — a portable server that starts in about a second, no root, no apt.
   Useful on a laptop, and in a sandbox where `which postgres initdb psql` finds nothing.
3. Otherwise a **skip naming what is missing**, containing the word `UNPROVEN`. The repo's own
   convention (`tests/integration/test_database_restore_postgres.py`) treats an absent server as
   an environment fact rather than a code failure — but a *silent* pass is neither, which is what
   this module exists to prevent. Anything other than unreachability propagates as an error: a
   server that is up and rejects the setup is a finding, not a skip.

Every database touched here is created for the run and dropped afterwards. These tests delete and
corrupt rows on purpose; doing that inside the database `DATABASE_URL` names would break the
schema other CI steps migrate and query.

**How a row gets built.** `satisfying_row()` does not know this schema's rules and does not
pretend to: it inserts a generated row, reads the complaint the server makes, applies the
narrowest repair that answers that complaint, and retries. A hand-listed fixture drifts behind the
model within a release — and a stale fixture fails on an unrelated guard while looking like a
schema finding, which is the most expensive kind of confusing, because the next reader blames the
wrong file. Repairs are memoised per `(table, column)` so a fifty-table schema does not re-learn
the same lesson for every test; the memo is also the audit trail of what the schema demands.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import os
import re
import shutil
import uuid
from typing import Any, Iterator, NamedTuple
from urllib.parse import urlparse

import pytest

__all__ = [
    "Outcome",
    "driver",
    "configured_url",
    "probe_or_skip",
    "scratch_database",
    "server_url",
    "configured_server",
    "started_server",
    "libpq_client_dir",
    "socket_dir_in_url",
    "minimal_values",
    "satisfying_row",
    "insert_row",
    "insert_stepping_around",
    "Refusal",
    "check_recipe",
    "apply_recipe",
    "register_recipe",
    "registered_recipes",
    "repairs",
]

#: How many times a row may be told what it got wrong before giving up. Twelve was measured
#: against this schema's widest table; needing more is a sign the generator is not converging,
#: which must fail loudly rather than loop quietly.
_MAX_REPAIRS = 12

_NAME_IN_ERROR = re.compile(r'constraint "([^"]+)"')
#: `Key (a, b)=(…)` names the columns the server actually compared — the only reliable way to
#: answer a uniqueness refusal without guessing which of a table's thirty columns was the key.
#: Guessing is how one fixture spun through all twelve attempts changing the wrong column.
_KEY_COLUMNS = re.compile(r"Key \(([^)]+)\)=")

#: What the server has told us each table requires, beyond a column's type. Repairs land here, and
#: `satisfying_row` consults it first, so a schema's expectations are learned once per run.
repairs: dict[tuple[str, str], Any] = {}


def driver() -> str:
    """The installed PostgreSQL DBAPI, as a SQLAlchemy scheme suffix.

    Named explicitly rather than relying on plain `postgresql://`: that resolves to psycopg2 where
    both drivers are installed and to psycopg where only v3 is, so a test's engine would depend on
    install order — a failure no reader can see a cause for.
    """
    for name in ("psycopg", "psycopg2"):
        try:
            __import__(name)
        except ImportError:
            continue
        return f"postgresql+{name}"
    pytest.skip("no PostgreSQL driver installed (psycopg or psycopg2) — UNPROVEN here")


def configured_url() -> str | None:
    """A server the environment already provides, or None if it names no such thing."""
    raw = os.getenv("HOPEFX_TEST_PG_URL") or os.getenv("DATABASE_URL") or ""
    if not raw:
        return None
    if urlparse(raw).scheme.split("+")[0] not in ("postgresql", "postgres"):
        return None  # a sqlite DATABASE_URL is not a PostgreSQL server
    return raw


def _with_scheme(url: str, scheme: str) -> str:
    parsed = urlparse(url)
    return url.replace(f"{parsed.scheme}://", f"{scheme}://", 1)


def _admin_url(url: str, drv: str) -> str:
    """The same server, pointed at a maintenance database that always exists.

    `CREATE DATABASE` cannot be issued on the connection to the database being created, and the
    URL's own database may be the shared one — so maintenance runs against `postgres` when the
    caller named none.
    """
    parsed = urlparse(url)
    admin = _with_scheme(url, drv)
    if not parsed.path or parsed.path == "/":
        admin = f"{admin}/postgres"
    return admin


def probe_or_skip(url: str) -> None:
    """Skip when no server answers; raise when one answers and is unwell.

    `0 failed` from a run that never reached a database is the shape this repository's gate ledger
    was built to refuse, so the skip is loud and worded UNPROVEN. A reachable server that then
    fails the setup must not hide behind that skip, so everything else propagates.
    """
    from sqlalchemy import create_engine, exc, text

    engine = create_engine(url, future=True, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except exc.OperationalError as reason:
        engine.dispose()
        pytest.skip(f"PostgreSQL not reachable — UNPROVEN here: {reason.__cause__ or reason}")
    except Exception:
        engine.dispose()
        raise
    engine.dispose()


@contextlib.contextmanager
def scratch_database(url: str) -> Iterator[str]:
    """Create a throwaway database on a configured server, yield its URL, drop it."""
    from sqlalchemy import create_engine, text

    drv = driver()
    probe_or_skip(_with_scheme(url, drv))
    name = f"hopefx_cc_{uuid.uuid4().hex[:10]}"
    admin = create_engine(_admin_url(url, drv), isolation_level="AUTOCOMMIT", future=True)
    try:
        with admin.begin() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))  # `name` is a generated hex tag
    finally:
        admin.dispose()
    parsed = urlparse(url)
    scratch = _with_scheme(parsed._replace(path=f"/{name}").geturl(), drv)
    try:
        yield scratch
    finally:
        drop = create_engine(_admin_url(url, drv), isolation_level="AUTOCOMMIT", future=True)
        try:
            with drop.begin() as conn:
                # FORCE: PostgreSQL refuses to drop a database one of our own connections holds.
                conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        finally:
            drop.dispose()


#: The command-line tools a backup/restore proof needs. `psql` alone is not enough: the product
#: builds its PostgreSQL dump with `pg_dump`, so a run that found one and not the other would prove
#: the restore against a half-installed client and call the gap a pass.
_LIBPQ_CLIENTS = ("psql", "pg_dump")


def pgserver_module() -> Any:
    """The installed `pgserver`, or None when this machine cannot start a PostgreSQL at all.

    The module is returned rather than a started server so that every caller asks the same question
    ("is there a PostgreSQL I can bring up?") through the same door, and decides its own lifetime.
    """
    try:  # pragma: no cover - environment dependent by construction
        import pgserver
    except ImportError:
        return None
    return pgserver


def libpq_client_dir() -> str | None:
    """The directory holding `psql` and `pg_dump`, or None if nothing provides both.

    `PATH` wins, so CI's runner client is the one used. The `pgserver` wheel is the fallback: it
    ships a complete PostgreSQL distribution under `pginstall/bin`, including those binaries. That
    is why the restore proof is not hostage to a base image that has no `postgresql-client` — and
    it is a real client rather than a stand-in, so the assertion the test makes does not weaken.
    """
    found = shutil.which(_LIBPQ_CLIENTS[0])
    if found:
        directory = os.path.dirname(found)
        if all(shutil.which(tool) or os.path.exists(os.path.join(directory, tool)) for tool in _LIBPQ_CLIENTS):
            return directory
    module = pgserver_module()
    if module is None:  # pragma: no cover - the no-pgserver case
        return None
    # `pginstall/bin` is where the wheel unpacks the distribution it downloads at install time.
    # `bin` is probed too: the layout differs between `pgserver` releases, and picking the wrong one
    # silently would turn a closable skip back into a mystery.
    base = os.path.join(os.path.dirname(module.__file__))
    for candidate in (os.path.join(base, "pginstall", "bin"), os.path.join(base, "bin")):
        if all(os.path.exists(os.path.join(candidate, tool)) for tool in _LIBPQ_CLIENTS):
            return candidate
    return None


@contextlib.contextmanager
def started_server(tmp_path_factory: Any) -> Iterator[tuple[str, dict[str, str]]]:
    """A server this process brought up, with the environment a libpq *client* needs to reach it.

    The second item is the reason this exists beside `server_url`: a URL that SQLAlchemy can open is
    not proof that a subprocess can. Two things a driver hides and `psql`/`pg_dump` do not are
    arranged here — the client binaries, and the fact that a `pgserver` URI names a unix socket
    directory in its query string instead of a host, which libpq tools honour through `PGHOST`
    rather than through the URI's authority.

    The URL is the libpq form (no `+psycopg` suffix): a client cannot parse a SQLAlchemy scheme, and
    `database.backup._backup_postgres` rejects one. A caller that wants an engine applies
    `_with_scheme(url, driver())` itself.

    Skips with `UNPROVEN` when no server can be started; a caller that also needs the client
    binaries checks `libpq_client_dir()` itself, because "server up, client missing" is a different
    fact and deserves a different message.
    """
    module = pgserver_module()
    if module is None:
        pytest.skip(
            "no PostgreSQL to reach: set HOPEFX_TEST_PG_URL (CI's postgres:16 service works) or "
            "pip install 'pgserver' to start one — UNPROVEN here"
        )
    root = tmp_path_factory.mktemp("pgdata")
    # Deliberately unguarded: a server that will not start is an error worth reading, not something
    # to swallow into a skip.
    server = module.get_server(root)
    env: dict[str, str] = {}
    bin_dir = libpq_client_dir()
    if bin_dir:
        env["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
    info = None
    with contextlib.suppress(Exception):
        info = server.get_postmaster_info()
    if info is not None:
        socket_dir = getattr(info, "socket_dir", None)
        port = getattr(info, "port", None)
        if socket_dir:
            env["PGHOST"] = str(socket_dir)
        if port:
            env["PGPORT"] = str(port)
    try:
        yield _with_scheme(server.get_uri(), "postgresql"), env
    finally:  # pragma: no cover - only reached on the bundled path
        server.cleanup()


def socket_dir_in_url(url: str) -> str | None:
    """The unix-socket directory a libpq connection string names in its query, if any.

    `postgresql://user@/db?host=/tmp/pgdata` is how `pgserver` describes itself. The path component
    is empty and there is no port, so a tool that reads only `-h`/`-p` falls back to
    `/var/run/postgresql` — a different server, or none. Both the driver and libpq honour the query
    parameter; a hand-rolled `psql` argument list does not, which is the bug this exists to catch.
    """
    from urllib.parse import parse_qs

    hosts = parse_qs(urlparse(url).query).get("host") or []
    return hosts[0] if hosts else None


@contextlib.contextmanager
def configured_server(tmp_path_factory: Any) -> Iterator[tuple[str, dict[str, str]]]:
    """A server the environment names, or the one `started_server` can bring up.

    Yields the same `(libpq URL, env)` pair either way, so a caller does not have to know which path
    it is on — that is the point: on CI the answer is "the service, nothing extra", on a laptop it
    is "the wheel, plus a PATH entry", and a test that branches on that difference branches wrong as
    soon as someone installs the client. A configured URL that names a socket still gets `PGHOST`,
    because the client needs it whoever provided the server.
    """
    configured = configured_url()
    if configured is not None:
        env: dict[str, str] = {}
        socket_dir = socket_dir_in_url(configured)
        if socket_dir:
            env["PGHOST"] = socket_dir
        bin_dir = libpq_client_dir()
        if bin_dir and not shutil.which(_LIBPQ_CLIENTS[0]):
            env["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
        yield _with_scheme(configured, "postgresql"), env
        return
    with started_server(tmp_path_factory) as bundle:
        yield bundle


@contextlib.contextmanager
def server_url(tmp_path_factory: Any) -> Iterator[str]:
    """A live server's URL, from the environment if not from `pgserver`.

    A context manager rather than a fixture, so each module owns its own teardown and the skip
    rules stay in one place. `pgserver.get_server` is deliberately unguarded: a server that will
    not start is an error worth reading, not something to swallow into a skip.
    """
    configured = configured_url()
    if configured is not None:
        with scratch_database(configured) as scratch:
            yield scratch
        return
    with started_server(tmp_path_factory) as (uri, _env):
        yield _with_scheme(uri, driver())


# --------------------------------------------------------------------------------------------
# Values
# --------------------------------------------------------------------------------------------


def _sqltype(column: Any) -> str:
    return str(column.type).lower()


def base_value(column: Any) -> Any:
    """The first value to try for a required column, before the server objects to it."""
    sqltype = _sqltype(column)
    if "bool" in sqltype:
        return False
    if "time" in sqltype:
        return dt.datetime.now(dt.UTC)
    if "json" in sqltype:
        return {}
    if "numeric" in sqltype or "float" in sqltype or "decimal" in sqltype:
        return 1
    if "int" in sqltype:
        return 1
    return "x"


def fresh_value(column: Any) -> Any:
    """A new, type-correct value for one column.

    Type matters because this feeds timestamps too: an earlier version passed the string "other"
    to a `TIMESTAMPTZ` column and 21 tests failed on `invalid input syntax for type timestamp with
    time zone` — a fixture bug dressed as a schema finding.
    """
    sqltype = _sqltype(column)
    if "time" in sqltype:
        # A distinct instant, not a distinct string: a unique index on a timestamp is real.
        return dt.datetime.now(dt.UTC) + dt.timedelta(microseconds=uuid.uuid4().int % 1_000_000)
    if "bool" in sqltype:
        return bool(uuid.uuid4().int % 2)
    if "json" in sqltype:
        return {"tag": uuid.uuid4().hex[:10]}
    if "int" in sqltype:
        return uuid.uuid4().int % 10_000_000
    if "numeric" in sqltype or "float" in sqltype or "decimal" in sqltype:
        return float(uuid.uuid4().int % 100_000) / 100.0
    tag = uuid.uuid4().hex[:10]
    if "char" in sqltype:
        length = getattr(column.type, "length", None)
        return tag[: int(length)] if length and length <= len(tag) else tag
    return tag


def minimal_values(table: Any, **overrides: Any) -> dict[str, Any]:
    """Fill a table's required columns from the model, not from a remembered list.

    A hand-written dict is how a test ends up asserting against a schema that no longer exists:
    when a table gains a NOT NULL column the fixture keeps posting the old shape, and whatever it
    then reports proves nothing about the guard its name claims.

    Only an *integer* primary key is skipped — that is the one a sequence fills in. A UUID or
    VARCHAR key must be generated or the row is inserted with a null identity, which this file
    learned when eleven tables failed on `null value in column "manifest_id" … not-null
    constraint`, the column having been skipped as "a primary key" by a rule true only of ids.
    """
    values: dict[str, Any] = {}
    for column in table.columns:
        if column.name in overrides:
            continue
        if column.primary_key and "int" in _sqltype(column):
            continue
        if column.nullable:
            continue
        values[column.name] = base_value(column)
    values.update(overrides)
    return values


# --------------------------------------------------------------------------------------------
# CHECK recipes: the six shapes this schema uses, and a loud refusal for any other
# --------------------------------------------------------------------------------------------

_IN_VALUES = re.compile(r"^\s*(\w+)\s+IN\s*\((.*?)\)\s*$", re.IGNORECASE | re.DOTALL)
_GE_ZERO = re.compile(r"^\s*(\w+)\s*>=\s*0\s*$", re.IGNORECASE)
_GT_ZERO = re.compile(r"^\s*(\w+)\s*>\s*0\s*$", re.IGNORECASE)
_LEN_EQ = re.compile(r"^\s*length\((\w+)\)\s*=\s*(\d+)\s*$", re.IGNORECASE)
_LEN_LE = re.compile(r"^\s*length\((\w+)\)\s*<=\s*(\d+)\s*$", re.IGNORECASE)
#: `slow_mode_s >= 0 AND slow_mode_s <= 3600` — one integer column held inside an inclusive range.
#: The backreference requires both bounds to name the SAME column; a two-column range is a
#: different guard and must not be read as this one.
_INT_RANGE = re.compile(r"^\s*(\w+)\s*>=\s*(-?\d+)\s+AND\s+\1\s*<=\s*(-?\d+)\s*$", re.IGNORECASE)
#: `user_low <> user_high` — two columns of one row that must differ.
_COLUMNS_DIFFER = re.compile(r"^\s*(\w+)\s*<>\s*(\w+)\s*$", re.IGNORECASE)


class NoRecipe(AssertionError):
    """Raised when a CHECK has no violation/valid pair, so a new shape cannot go unproved."""


#: Constraints whose text needs the table's arithmetic rather than a pattern: a split that must
#: sum to gross, a total that must equal two parts. Registered by the test that understands them,
#: because a rule invented here would be a guess about money.
_EXTRA_RECIPES: dict[str, tuple[str, Any, Any]] = {}


def register_recipe(name: str, column: str, accepted: Any, refused: Any) -> None:
    """Declare the accepted and refused value for one named constraint.

    Called from the test module, not from here, so the exception list stays next to the
    explanation of why each entry needs one. `accepted`/`refused` may be a dict, for a constraint
    whose truth is about *two* columns: `platform_fee + creator_amount = gross_amount` has no
    valid value for one column in isolation, and inventing one is how a money guard ends up
    "tested" by a row that violates three other things.
    """
    _EXTRA_RECIPES[name] = (column, accepted, refused)


def apply_recipe(values: dict[str, Any], spec: Any, column: str = "") -> dict[str, Any]:
    """Write a recipe's value(s) into `values`, whether it names one column or several."""
    if isinstance(spec, dict):
        values.update(spec)
    else:
        values[column] = spec
    return values


def registered_recipes() -> dict[str, tuple[str, Any, Any]]:
    return dict(_EXTRA_RECIPES)


def check_recipe(sqltext: str, name: str = "") -> tuple[str, Any, Any]:
    """`(column, accepted, refused)` for one CHECK's SQL text.

    Derived rather than hand-listed per table, because the point of this harness is that a guard
    added next month is tested next month. What it refuses to do is guess: an unmatched shape
    raises, so `ck_something_new` shows up as a failure naming its own text instead of a skip that
    reads as coverage. Both halves come from one function so they cannot drift apart.
    """
    if name in _EXTRA_RECIPES:
        return _EXTRA_RECIPES[name]
    text = (sqltext or "").strip()
    match = _GE_ZERO.match(text) or _GT_ZERO.match(text)
    if match:
        return match.group(1), 1, -1
    match = _IN_VALUES.match(text)
    if match:
        choices = [v.strip().strip("'\"") for v in match.group(2).split(",") if v.strip()]
        if not choices:
            raise NoRecipe(f"CHECK ({text!r}) lists no acceptable values, so none can be built")
        # Short, and not one of the choices: `entry_type IN ('debit','credit')` sits on a
        # VARCHAR(10), so the earlier 19-character sentinel was refused by the *column width*
        # before the CHECK was consulted — a refusal that proves nothing about the guard. The
        # refused value must be as small as the narrowest plausible enum column.
        for candidate in ("nope", "zzz", "none", "null_x", "x_y"):
            if candidate not in choices:
                return match.group(1), choices[0], candidate
        raise NoRecipe(f"CHECK ({text!r}) accepts every short token this generator would try")
    match = _LEN_EQ.match(text)
    if match:
        width = int(match.group(2))
        # Fresh content at the declared length, not `"a" * width`: `manifest_id` is guarded by
        # `length(manifest_id) = 64` *and* is the primary key, so a constant accepted value fixes
        # the CHECK and breaks uniqueness on the second row — a fixture that cannot insert itself
        # twice is how 8 repair attempts get burned without any guard being at fault.
        filler = uuid.uuid4().hex
        accepted = (filler * (width // len(filler) + 1))[:width]
        return match.group(1), accepted, "too-short"
    match = _LEN_LE.match(text)
    if match:
        return match.group(1), "acceptable", "z" * (int(match.group(2)) + 1)
    match = _INT_RANGE.match(text)
    if match:
        low, high = int(match.group(2)), int(match.group(3))
        if low > high:
            raise NoRecipe(f"CHECK ({text!r}) is an empty range, so no value can be accepted")
        # The accepted value is the inclusive upper bound itself and the refused one is a single
        # step past it: a guard written as `< 3600` (off by one) refuses the accepted row, and a
        # guard that caps nothing accepts the refused one. Either mistake fails this tier.
        return match.group(1), high, high + 1
    match = _COLUMNS_DIFFER.match(text)
    if match:
        left, right = match.group(1), match.group(2)
        if left.lower() == right.lower():
            raise NoRecipe(f"CHECK ({text!r}) compares a column with itself, so no row can satisfy it")
        # A whole-row fragment, because the guard is about two columns at once (as the creator
        # sales split is): no value of one column is valid or invalid in isolation. The accepted
        # pair is ordered low < high, which is how `CommunityStore` writes a DM pair; the refused
        # pair is the same value twice, the only thing `<>` refuses. Digit strings, so the pair
        # binds to a text column and to an integer one alike.
        return "", {left: "1", right: "2"}, {left: "1", right: "1"}
    raise NoRecipe(
        f"no violation recipe for CHECK ({text!r}). Add a branch to `check_recipe` covering both "
        "the accepted and the refused value, so this guard is refused *by name* rather than "
        "assumed to work."
    )


# Backwards-friendly alias used by the tests: `check_recipe` is the single source.
def _valid_for(sqltext: str) -> tuple[str, Any]:
    column, accepted, _ = check_recipe(sqltext)
    return column, accepted


def _violation_for(sqltext: str) -> tuple[str, Any]:
    column, _, refused = check_recipe(sqltext)
    return column, refused


# --------------------------------------------------------------------------------------------
# Rows
# --------------------------------------------------------------------------------------------


def guard_index() -> dict[str, dict[str, Any]]:
    """Every named constraint in the model, keyed by name. Cached; discovery is 100 tables."""
    global _GUARD_INDEX
    if _GUARD_INDEX:
        return _GUARD_INDEX
    from database.models import Base

    # The model modules alembic/env.py registers on `Base` besides `database.models` itself. They
    # are imported here so the inventory is the schema the migrations describe, not whatever an
    # earlier test in the same process happened to import: `database.community_models` arrives
    # only through `api.community_store`, and `database.assistant_models` only through `api.chat`,
    # so without this the guard set — and EXPECTED_GUARD_NAMES' verdict — depended on test order.
    import importlib

    for module in ("database.assistant_models", "database.community_models", "database.user_models"):
        importlib.import_module(module)

    out: dict[str, dict[str, Any]] = {}
    for table in Base.metadata.sorted_tables:
        for constraint in table.constraints:
            name = getattr(constraint, "name", None)
            if not name:
                continue
            # `sqltext` is a ClauseElement, so `or ""` on it raises ("Boolean value of this
            # clause is not defined"): test for None, then stringify.
            declared = getattr(constraint, "sqltext", None)
            out[name] = {
                "table": table,
                "kind": type(constraint).__name__,
                "sqltext": "" if declared is None else str(declared),
                "columns": [c.name for c in getattr(constraint, "columns", []) or []],
            }
    _GUARD_INDEX = out
    return out


_GUARD_INDEX: dict[str, dict[str, Any]] = {}

#: One accepted row per table, reused as the FK target by every child. Without this, a 40-guard
#: run creates a fresh `users`, `accounts` and `training_dataset_manifests` row per attempt, and
#: the parents of a parent multiply the same way — the fixture spends longer building ancestors
#: than testing anything. Reusing one parent is also what the schema expects: many children,
#: one parent.
_ACCEPTED_ROWS: dict[str, dict[str, Any]] = {}


class Outcome(NamedTuple):
    """What one pass through the insert loop ended with.

    `row` is set when the row landed, `cause` when a named guard refused it. Both are never empty
    at once: a refusal by some *other* constraint raises `Refusal` instead, so a caller never has
    to tell "the guard under test fired" apart from "the fixture collided" by reading prose.
    """

    row: dict[str, Any] | None
    cause: str


def insert_row(engine: Any, table: Any, values: dict[str, Any]) -> dict[str, Any]:
    """Insert one row and return it as the database stored it.

    "As stored" is the point: a generated primary key is not in the values the caller built, and a
    child row has to point at the id that was actually assigned.
    """
    from sqlalchemy import insert

    with engine.begin() as conn:
        result = conn.execute(insert(table).values(**values))
        stored = dict(values)
        primary_key = getattr(result, "inserted_primary_key", None)
        if primary_key:
            for column, assigned in zip(table.primary_key.columns, primary_key, strict=False):
                stored[column.name] = assigned
        return stored


def _repair(table: Any, values: dict[str, Any], cause: str, *, pinned: Any = ()) -> bool:
    """Apply the narrowest change that answers `cause`. False when nothing here can.

    Each branch is keyed on what the server said rather than on a model of the schema, which is
    why this survives a migration: the complaint *is* the specification.
    """
    named = _NAME_IN_ERROR.search(cause)
    key = _KEY_COLUMNS.search(cause)
    columns = [part.strip() for part in key.group(1).split(",")] if key else []

    pinned = set(pinned)
    if named:
        guard = guard_index().get(named.group(1))
        if guard is not None and guard["kind"] == "CheckConstraint":
            if named.group(1) in pinned:
                return False  # the caller is testing this guard; repairing it would hide it
            try:
                column, accepted, _ = check_recipe(guard["sqltext"], named.group(1))
            except NoRecipe:
                # A CHECK whose shape we cannot read must not be quietly worked around: the row
                # this table needs is exactly the row that guard is about.
                return False
            if isinstance(accepted, dict) and set(accepted) & pinned:
                return False
            if not isinstance(accepted, dict) and column in pinned:
                return False
            apply_recipe(values, accepted, column)
            for name, value in accepted.items() if isinstance(accepted, dict) else [(column, accepted)]:
                if _must_stay_unique(table, name):
                    # Learned once and reused forever is right for `status = 'pending'` and wrong
                    # for a key: the memo would hand every later row the same id.
                    continue
                repairs[(table.name, name)] = value
            return True

    if "not-null constraint" in cause and columns:
        column = table.columns.get(columns[0])
        if column is not None:
            values[column.name] = base_value(column)
            return True

    if "unique" in cause.lower() or "duplicate key" in cause.lower():
        if not columns:
            return False
        changed = False
        for name in columns:
            column = table.columns.get(name)
            if column is None or name in pinned:
                continue  # a pinned key is the test's own value, not an obstacle to route around
            values[name] = fresh_value(column)
            changed = True
        return changed

    if "foreign key" in cause.lower():
        return False  # handled by the caller, which can build a parent row

    return False


class Refusal(Exception):
    """The server refused a row this helper was asked to get accepted.

    Carrying the guard's name matters: a test that wants `ck_ledger_txn_status` to refuse a row has
    to be able to tell that apart from a row refused by a missing parent, and the difference is the
    whole claim.
    """

    def __init__(self, guard: str, cause: str) -> None:
        super().__init__(f"refused by {guard}: {cause[:200]}")
        self.guard = guard
        self.cause = cause


def _must_stay_unique(table: Any, column_name: str) -> bool:
    """Is this column inside a uniqueness guard, so a fixed value would collide?"""
    for constraint in table.constraints:
        if type(constraint).__name__ in ("UniqueConstraint", "PrimaryKeyConstraint") and (
            column_name in [c.name for c in getattr(constraint, "columns", []) or []]
        ):
            return True
    return any(index.unique and column_name in [c.name for c in index.expressions] for index in table.indexes)


def _parent_holding(engine: Any, parent_table: Any, key_column: str, value: Any) -> bool:
    """Does the parent table already have a row with this key? Checked, not assumed: the first
    child inserts the parent, and the duplicate and sibling rows must then reuse it rather than
    try to insert the same primary key twice."""
    from sqlalchemy import select

    with engine.connect() as conn:
        return (
            conn.execute(
                select(parent_table.columns[key_column]).where(parent_table.columns[key_column] == value).limit(1)
            ).first()
            is not None
        )


def insert_stepping_around(
    engine: Any,
    table: Any,
    values: dict[str, Any],
    *,
    want_guard: str = "",
    pinned: Any = (),
    attempts: int = 8,
) -> str:
    """Insert `values`, repairing whichever complaint the server raises.

    Two jobs, one loop, because they are the same walk with different endings:

    * `want_guard` empty — the row must be accepted. Any refusal is an obstacle to route around
      (usually a unique index this table also carries, which has nothing to do with the guard
      under test), and the repaired values are written back into `values` so the caller can see
      what actually posted.
    * `want_guard` set — the row must be refused *by that guard*. A refusal by anything else is
      still routed around, so a test cannot be satisfied by an unrelated constraint; acceptance,
      or an unanswerable refusal, raises.

    Both are needed because the fixtures share tables: 33 of these tests initially failed not on a
    guard but on `duplicate key value violates unique constraint "ix_affiliates_code"`, two tests
    each minding their own business in the same table with the same generated "x".
    """
    from sqlalchemy.exc import IntegrityError

    pinned = set(pinned)
    first_cause = ""
    for _attempt in range(attempts):
        try:
            stored = insert_row(engine, table, dict(values))
            if want_guard:
                raise AssertionError(
                    f"{table.name}: the row {want_guard} describes was ACCEPTED, so the guard is "
                    "not enforced for this insert — which is the finding, not a pass"
                )
            return Outcome(row=stored, cause="")
        except IntegrityError as exc:
            cause = str(exc.__cause__ or exc)
            first_cause = first_cause or cause.split("\n")[0][:160]
            named = _NAME_IN_ERROR.search(cause)
            if want_guard and named and named.group(1) == want_guard:
                return Outcome(row=None, cause=cause)
            if not _repair(table, values, cause, pinned=pinned):
                raise Refusal((named.group(1) if named else "unknown"), cause) from exc
    raise AssertionError(
        f"{table.name}: no verdict from {want_guard or 'the schema'} after {attempts} attempts "
        f"(first refusal: {first_cause!r}). Unrelated guards are being repaired forever; check "
        "whether a pinned column is itself a unique key here."
    )


def satisfying_row(
    engine: Any,
    table: Any,
    *,
    pinned: Any = (),
    overrides: dict[str, Any] | None = None,
    _depth: int = 0,
) -> dict[str, Any]:
    """One row this table accepts, with foreign-key parents built the same way.

    `pinned` names columns the caller chose and the repair must not touch — a test asserting one
    guard cannot have its violating value "repaired" into validity by the fixture that supplies
    it. Parents are built through this same function, so a table whose own FK parents need
    learning gets the same treatment instead of a placeholder that fails two guards down.
    """
    pinned = set(pinned)
    values = minimal_values(table, **(overrides or {}))
    for (table_name, column_name), value in repairs.items():
        if table_name == table.name and column_name not in pinned:
            values.setdefault(column_name, value)
    # Parents first, and each parent is itself a `satisfying_row`: an FK pointing at a placeholder
    # is a refusal by the parent's own guards, credited here to the child by nobody but the log.
    if _depth <= 6:
        for column in table.columns:
            if not column.foreign_keys:
                continue
            fk = next(iter(column.foreign_keys))
            parent_table = fk.column.table
            if column.name in pinned or column.name in (overrides or {}):
                # The test pinned a column that is *also* a foreign key: `uq_approvals_revocation`
                # guards `approval_id`, which references `approval_records`. The value under test
                # then has to exist in the parent table or the FK refuses the row and the unique
                # guard never gets to speak — the fixture, not the schema, would be deciding.
                if values.get(column.name) is not None and not _parent_holding(
                    engine, parent_table, fk.column.name, values[column.name]
                ):
                    satisfying_row(
                        engine,
                        parent_table,
                        pinned=(fk.column.name,),
                        overrides={fk.column.name: values[column.name]},
                        _depth=_depth + 1,
                    )
                continue
            cached = _ACCEPTED_ROWS.get(parent_table.name)
            if cached and fk.column.name in cached:
                values[column.name] = cached[fk.column.name]
                continue
            parent_values = satisfying_row(engine, parent_table, _depth=_depth + 1)
            if fk.column.name in parent_values:
                values[column.name] = parent_values[fk.column.name]
    try:
        outcome = insert_stepping_around(engine, table, values, pinned=pinned)
    except AssertionError as exc:
        raise AssertionError(f"{table.name}: {exc}") from exc
    except Refusal as refusal:
        raise AssertionError(f"{table.name}: {refusal.cause[:200]}") from refusal
    stored = outcome.row or values
    _ACCEPTED_ROWS[table.name] = stored
    return stored
