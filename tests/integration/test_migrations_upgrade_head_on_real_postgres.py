# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""`alembic upgrade head` against a real PostgreSQL, plus the class of bug that broke it.

Why this file exists at all: `alembic.ini` falls back to `sqlite:///hopefx.db` whenever
`DATABASE_URL` is unset, and every test in the repository is sqlite-backed. So the migration
chain — 40-odd revisions, three merge points, every money table in the finance foundation — had
never been *run* on the database production uses. `create_all()` from the models is not a substitute
for either direction: it never executes a migration, and a migration never executes it. That gap is
how `server_default=text("0")` on a Boolean column reached `database/user_models.py` and stayed
there: PostgreSQL answers `ALTER TABLE ... ADD COLUMN x BOOLEAN NOT NULL DEFAULT 0` with

    column "x" is of type boolean but default expression is of type integer

and sqlite coerces the integer without a word. The same literal sat in migration
`b0c9d8e7f6a5_record_session_second_factor_evidence`, and both now say `false()` / `sa.false()`,
which render `false` on PostgreSQL and `0` on sqlite.

Four tests, in the order a reader needs them:

1. the chain reaches `head` on a live server, and the server really is PostgreSQL (asserted, so a
   fallback to the ini file's sqlite URL cannot be reported as a pass);
2. the fixed column is stored as a boolean default, from the catalogue rather than from the model;
3. **no Boolean column anywhere in the schema has an integer default** — the generalised form of the
   bug, so the next one is caught by a test and not by a deployment;
4. the falsification: `DEFAULT 0` on a Boolean is refused by *this* server, which is what makes
   test 2 a claim about the fix instead of a claim about the fixture.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Any

import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_BOOLEAN_DEFAULT_IS_INTEGER = "default expression is of type integer"


@pytest.fixture(scope="module")
def migrated_url(tmp_path_factory: pytest.TempPathFactory) -> str:
    """An empty scratch database, brought to `head` by the repository's own alembic chain."""
    from tests.integration._postgres_server import server_url

    with server_url(tmp_path_factory) as url:
        env = dict(os.environ, DATABASE_URL=url, PYTHONPATH=REPO_ROOT)
        # `check=False`: the return code is the assertion, and it must reach the
        # failure message below rather than raising a CalledProcessError first.
        run = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=900,
            check=False,
        )
        assert run.returncode == 0, (
            "`alembic upgrade head` failed on a real PostgreSQL server. This is the finding, not a "
            f"test problem:\n{(_stdout_and_stderr(run))[-2500:]}"
        )
        yield url


def _stdout_and_stderr(run: subprocess.CompletedProcess[str]) -> str:
    return (run.stdout or "") + (run.stderr or "")


@pytest.fixture(scope="module")
def engine(migrated_url: str) -> Any:
    from sqlalchemy import create_engine

    eng = create_engine(migrated_url, future=True)
    try:
        yield eng
    finally:
        eng.dispose()


def _server_is_postgresql(engine: Any) -> str:
    """Refuse to grade a sqlite run as evidence about migrations on the production engine."""
    from sqlalchemy import text

    with engine.connect() as conn:
        version = conn.execute(text("select version()")).scalar_one_or_none() or ""
    assert version.startswith("PostgreSQL"), (
        f"the alembic run above talked to {version!r}, not PostgreSQL — `alembic.ini` falls back to "
        "`sqlite:///hopefx.db` when DATABASE_URL is unset, and that fallback must not read as a pass"
    )
    return version


def test_the_migration_chain_reaches_head_on_a_real_server(engine: Any) -> None:
    from sqlalchemy import inspect, text

    _server_is_postgresql(engine)
    with engine.connect() as conn:
        applied = conn.execute(text("select version_num from alembic_version")).scalars().all()
        tables = set(inspect(engine).get_table_names())
    heads = _declared_heads()
    assert set(applied) == heads, (
        f"the server is stamped at {sorted(applied)} but the script directory's heads are "
        f"{sorted(heads)} — `upgrade head` returned 0 without reaching the tip, which is what a "
        "stamped-but-empty database or an unresolved extra head looks like"
    )
    # Not a table-by-table list, which would rot: a floor plus the money tables the ledger and the
    # payout routes depend on. A chain that runs but builds almost nothing is the failure mode.
    assert len(tables) >= 70, f"only {len(tables)} tables exist after `upgrade head`"
    for required in (
        "ledger_transactions",
        "creator_payouts",
        "affiliates",
        "approval_records",
        "user_sessions",
    ):
        assert required in tables, f"{required} is missing from a database at `head`"


def test_the_second_factor_column_default_is_a_boolean_literal(engine: Any) -> None:
    """`two_factor_verified` reads back as `false`, not `0`, from the catalogue.

    Read out of `pg_attrdef` rather than off an ORM object, because the bug lived in the DDL: the
    model layer happily reports `False` for a column the server would not let exist.
    """
    from sqlalchemy import text

    with engine.connect() as conn:
        default = conn.execute(
            text(
                "select pg_get_expr(d.adbin, d.adrelid) from pg_attrdef d "
                "join pg_attribute a on a.attrelid = d.adrelid and a.attnum = d.adnum "
                "where a.attrelid = cast('user_sessions' as regclass) "
                "and a.attname = 'two_factor_verified'"
            )
        ).scalar_one_or_none()
    assert default is not None, "user_sessions.two_factor_verified has no default at all"
    assert default.strip("()").lower() in {"false", "'false'::boolean", "((false)::boolean)"}, (
        f"the server stores the default as {default!r}; an integer literal here is the pre-fix shape"
    )


def test_no_boolean_column_anywhere_has_an_integer_default(engine: Any) -> None:
    """The generalised guard. `DEFAULT 0` was not a one-off; it is a shape, and shapes recur.

    Every boolean column in the migrated schema is asked what its default expression looks like,
    and a bare integer is named in the failure. `'0'::text`-style quoted defaults are *allowed*
    here on purpose: PostgreSQL casts them, the two migrations that use that form work on a real
    server, and tidying them would be churn dressed as a fix.
    """
    from sqlalchemy import text

    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                select r.relname, a.attname, pg_get_expr(d.adbin, d.adrelid) as default_expr
                from pg_attrdef d
                join pg_attribute a on a.attrelid = d.adrelid and a.attnum = d.adnum
                join pg_class r on r.oid = a.attrelid
                join pg_namespace n on n.oid = r.relnamespace
                where n.nspname = current_schema()
                  -- to_regtype(), not `'boolean'::regtype`: the `::` would be read as a bind
                  -- parameter by text(), and the internal name is `bool`, not `boolean`.
                  and a.atttypid = to_regtype('boolean')
                  and r.relkind = 'r'
                """
            )
        ).all()
    bare_integer = [
        (table, column, expr)
        for table, column, expr in rows
        if (expr or "").strip().strip("()").isdigit()
    ]
    assert not bare_integer, (
        f"boolean column(s) with an integer default, which PostgreSQL refuses to even create: "
        f"{bare_integer} — see correction register PGSCHEMA-01"
    )
    assert rows, (
        "no boolean column in the migrated schema has a default at all, which means this query "
        "matched nothing and is proving nothing"
    )


def test_this_server_rejects_an_integer_default_on_a_boolean(engine: Any) -> None:
    """The falsification for the three tests above: the pre-fix DDL, executed verbatim.

    If this ever *succeeds*, the bug class is not real on this server and the other tests in this
    file are asserting a property that nothing could violate.
    """
    from sqlalchemy import text
    from sqlalchemy.exc import ProgrammingError

    with pytest.raises(ProgrammingError) as excinfo, engine.begin() as conn:
        conn.execute(
            text("alter table user_sessions add column pre_fix_shape boolean not null default 0")
        )
    message = str(excinfo.value)
    assert _BOOLEAN_DEFAULT_IS_INTEGER in message, (
        f"user_sessions accepted DEFAULT 0 on a Boolean for a reason this file does not describe: "
        f"{message[:200]}"
    )
    # The column must not have been left behind by the refused statement, or every later test on
    # this table inherits a fixture's mistake. PostgreSQL rolls the whole statement back; asserted,
    # because "the error was raised" and "nothing was changed" are different claims.
    from sqlalchemy import inspect

    assert "pre_fix_shape" not in {
        column["name"] for column in inspect(engine).get_columns("user_sessions")
    }


def _declared_heads() -> set[str]:
    """The heads the script directory declares, asked of alembic itself."""
    env = dict(os.environ, PYTHONPATH=REPO_ROOT)
    # alembic's own answer about this repository, asked rather than reimplemented.
    run = subprocess.run(
        [sys.executable, "-m", "alembic", "heads"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert run.returncode == 0, f"`alembic heads` failed: {(run.stdout + run.stderr)[-500:]}"
    heads = {line.split(" ")[0].strip() for line in run.stdout.splitlines() if line.strip()}
    assert heads, "`alembic heads` printed nothing"
    return heads
