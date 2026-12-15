# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The migration graph has exactly one head.

Two merges on 2026-12-08 (community storage and the pinned-card workspace)
each added a migration on top of ``7f896d29f196``. ``alembic upgrade head``
then refused to run, startup logged a failed migration, and every test that
migrates a database broke. One head is the property; this asserts it directly.
"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]


def test_the_migration_graph_has_exactly_one_head() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    heads = ScriptDirectory.from_config(cfg).get_heads()
    assert len(heads) == 1, f"multiple alembic heads: {sorted(heads)}"
