# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A percent-encoded database URL must survive Alembic's config parser.

Regression: alembic.ini options are read through ConfigParser, which treats "%"
as interpolation syntax. The application wrote the raw URL, so a password with
"%40" or a unix-socket host "%2Ftmp" raised ValueError("invalid interpolation
syntax") before any migration ran.
"""

from pathlib import Path

import pytest

pytest.importorskip("alembic")
from alembic.config import Config

REPO = Path(__file__).resolve().parents[2]
URL = "postgresql://app:p%40ss@/hopefx?host=%2Ftmp%2Fpgdata"  # pragma: allowlist secret


def test_raw_percent_url_cannot_be_written_to_alembic_config():
    cfg = Config(str(REPO / "alembic.ini"))
    with pytest.raises(ValueError):
        cfg.set_main_option("sqlalchemy.url", URL)


def test_escaped_percent_url_round_trips():
    cfg = Config(str(REPO / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", URL.replace("%", "%%"))
    assert cfg.get_main_option("sqlalchemy.url") == URL


@pytest.mark.parametrize(
    "rel",
    ["alembic/env.py", "api/health.py", "core/startup_factories.py"],
)
def test_product_call_sites_escape_percent(rel):
    text = (REPO / rel).read_text()
    lines = [line for line in text.splitlines() if 'set_main_option("sqlalchemy.url"' in line]
    assert lines, rel
    for line in lines:
        assert '.replace("%", "%%")' in line, (rel, line.strip())
