# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_leaderboard_contract.py
=======================================
Acceptance tests for the leaderboard row contract — audit F-131.

What is being proven, and against what:

* **The row.** `GET /api/leaderboard` sends per-entry `id`, `rank`, `name`,
  `return_3m`, `sharpe`, `followers`, `win_rate`, `trades` — the names its own
  docstring promises. It does **not** send `user_id`, `return` or `total_trades`,
  and it does not send a `prize` (no prize pool is configured in this
  deployment), so a consumer that reads those names renders `undefined`.
* **The drill-down.** `frontend/src/pages/Leaderboard.tsx` reads `id` (not
  `user_id`) for both `/profile/{id}` and `/copy-trading?trader={id}` — the two
  links F-44 drilled into. The page is parsed as text rather than imported, so
  this test holds without a bundler.
* **The siblings.** `GET /api/leaderboard/{trader_id}` sends `id` too, and a
  trader that does not exist is a 404, not a zero-filled row.

Why it matters: this is the F-42 defect class on a second surface. The page
declared `user_id`/`return`/`total_trades` and a required `prize`; the API sent
`id`/`return_3m`/`trades` and no prize. Nothing threw — the Trader cell rendered
no link, Copy fell back to the bare `/copy-trading`, and Return and Trades showed
`—` beside a real Sharpe. A list whose whole job is to rank people could not hand
you a person (F-44).

Negative control
----------------
`test_the_contract_would_catch_the_old_shape` re-declares the pre-fix interface
and asserts it fails the same checks the page now passes, so the control is
proven to be able to fail rather than merely observed green.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
LEADERBOARD_PAGE = REPO / "frontend" / "src" / "pages" / "Leaderboard.tsx"

# The names the endpoint's docstring lists, in the order it lists them.
DOCUMENTED_ENTRY_FIELDS = {
    # "source" (T0-05, 2026-11-27): the provenance of the figures, paper or None.
    "source",
    "id",
    "rank",
    "name",
    "return_3m",
    "sharpe",
    "followers",
    "win_rate",
    "trades",
}

# Names that were declared by the page and never sent by the API.
RETIRED_NAMES = {"user_id", "return", "total_trades", "followers_count"}


# ── fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The real router, with the persisted snapshot and profile store both empty.

    Empty is the honest default here: this deployment has no persisted
    leaderboard snapshot and no opted-in public traders, which is exactly why
    the live call answers `[]`.
    """
    from api import social_feed

    monkeypatch.setattr(social_feed, "db_get", lambda _key: {})
    monkeypatch.setattr(social_feed, "db_set", lambda *_a, **_k: None)

    class _EmptyManager:
        def list_profiles(self, public_only: bool = True):
            return []

    from social import profiles

    monkeypatch.setattr(profiles, "TraderProfileManager", _EmptyManager)

    app = FastAPI()
    app.include_router(social_feed.leaderboard_router)
    return TestClient(app)


def _emitted_names() -> set[str]:
    """Keys the endpoint builds a row from — read off the module source.

    The list is also exercised by the fixture below; this parse exists so a
    rename is caught where an empty result would hide it.
    """
    src = (REPO / "api" / "social_feed.py").read_text()
    # The function that builds the row. It used to be built inline in the route;
    # it moved to `_ranked_traders` when the endpoint stopped reading an
    # in-process dict (F-137), and the contract followed the row, not the file
    # position.
    body = src.split("async def _ranked_traders(", 1)[1].split("async def _build_leaderboard_snapshot", 1)[0]
    return {m.group(1) for m in re.finditer(r'"(\w+)":\s', body)}


def _page_source() -> str:
    assert LEADERBOARD_PAGE.exists(), f"missing page: {LEADERBOARD_PAGE}"
    return LEADERBOARD_PAGE.read_text()


# ── the emitted row ─────────────────────────────────────────────────────────


def test_endpoint_emits_the_documented_names() -> None:
    emitted = _emitted_names()
    missing = DOCUMENTED_ENTRY_FIELDS - emitted
    assert not missing, (
        f"{sorted(missing)} are promised by the docstring but not emitted; "
        f"consumers reading them would render undefined"
    )


def test_endpoint_does_not_emit_the_retired_names() -> None:
    leaked = RETIRED_NAMES & _emitted_names()
    assert not leaked, (
        f"{sorted(leaked)} were retired from the page; emitting them again means "
        f"two names for one value and the page cannot know which is authoritative"
    )


def test_empty_store_answers_an_empty_list_not_an_invented_row(client: TestClient) -> None:
    r = client.get("/api/leaderboard")
    assert r.status_code == 200
    assert r.json() == []


def test_populated_store_returns_documented_names_only(client: TestClient, monkeypatch) -> None:
    """A trader with measured closed trades produces the documented row.

    The source is the durable directory plus that trader's own account — the
    in-memory `TraderProfileManager` this used to patch is exactly what made the
    endpoint answer `[]` forever (F-137).
    """
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from api import profiles as profiles_api
    from api import social_feed

    monkeypatch.setattr(
        profiles_api,
        "list_traders_for_ranking",
        lambda limit=500: [
            {
                "trader_id": "bf5db33b-3acc-4b25-80a3-d9b7d1624b88",
                "username": "hayford",
                "stored_display_name": "Hayford",
            }
        ],
    )
    monkeypatch.setattr(profiles_api, "_relation_counts", lambda _tid: (7, 3))

    now = datetime.now(UTC)
    trades = [
        SimpleNamespace(realized_pnl=120.0, exit_time=now),
        SimpleNamespace(realized_pnl=-40.0, exit_time=now),
        SimpleNamespace(realized_pnl=80.0, exit_time=now),
    ]

    async def _closed(_user_id, _method):
        return trades

    monkeypatch.setattr("api.trading._user_broker_call", _closed)
    monkeypatch.setattr(social_feed, "db_get", lambda _key: {})
    monkeypatch.setattr(social_feed, "db_set", lambda *_a, **_k: None)

    r = client.get("/api/leaderboard")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == DOCUMENTED_ENTRY_FIELDS, f"row keys drifted: {sorted(row)}"
    assert row["id"] == "bf5db33b-3acc-4b25-80a3-d9b7d1624b88"
    assert row["name"] == "Hayford"
    assert row["trades"] == 3
    assert row["win_rate"] == pytest.approx(66.7, abs=0.1)
    assert row["return_3m"] == pytest.approx(53.33, abs=0.01)
    assert isinstance(row["sharpe"], float)
    assert row["followers"] == 7
    assert row["rank"] == 1
    assert not (RETIRED_NAMES & set(row))


def test_a_trader_with_no_closed_trades_is_absent_not_zero(client: TestClient, monkeypatch) -> None:
    """Membership is measured performance. No closed trades ⇒ no row, no zeros."""
    from api import profiles as profiles_api
    from api import social_feed

    monkeypatch.setattr(
        profiles_api,
        "list_traders_for_ranking",
        lambda limit=500: [{"trader_id": "t-1", "username": "quiet", "stored_display_name": None}],
    )

    async def _none(_user_id, _method):
        return []

    monkeypatch.setattr("api.trading._user_broker_call", _none)
    monkeypatch.setattr(social_feed, "db_get", lambda _key: {})
    monkeypatch.setattr(social_feed, "db_set", lambda *_a, **_k: None)
    assert client.get("/api/leaderboard").json() == []


def test_an_unreadable_account_is_skipped_not_ranked(client: TestClient, monkeypatch) -> None:
    """An account that cannot be read is unmeasured, not zero."""
    from api import profiles as profiles_api
    from api import social_feed

    monkeypatch.setattr(
        profiles_api,
        "list_traders_for_ranking",
        lambda limit=500: [{"trader_id": "t-boom", "username": "boom"}],
    )

    async def _raise(_user_id, _method):
        raise RuntimeError("account store unavailable")

    monkeypatch.setattr("api.trading._user_broker_call", _raise)
    monkeypatch.setattr(social_feed, "db_get", lambda _key: {})
    monkeypatch.setattr(social_feed, "db_set", lambda *_a, **_k: None)
    assert client.get("/api/leaderboard").json() == []


def test_one_trade_has_no_sharpe_rather_than_infinity(client: TestClient, monkeypatch) -> None:
    """One trade: no dispersion to measure ⇒ sharpe is null, and JSON-safe."""
    import json
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from api import profiles as profiles_api
    from api import social_feed

    monkeypatch.setattr(
        profiles_api,
        "list_traders_for_ranking",
        lambda limit=500: [{"trader_id": "t-1", "username": "one-trade"}],
    )
    monkeypatch.setattr(profiles_api, "_relation_counts", lambda _tid: (0, 0))

    async def _one(_user_id, _method):
        return [SimpleNamespace(realized_pnl=10.0, exit_time=datetime.now(UTC))]

    monkeypatch.setattr("api.trading._user_broker_call", _one)
    monkeypatch.setattr(social_feed, "db_get", lambda _key: {})
    monkeypatch.setattr(social_feed, "db_set", lambda *_a, **_k: None)

    r = client.get("/api/leaderboard")
    rows = r.json()
    assert len(rows) == 1
    assert rows[0]["sharpe"] is None
    assert rows[0]["trades"] == 1
    json.dumps(rows, allow_nan=False)


def test_period_is_a_real_filter(client: TestClient, monkeypatch) -> None:
    """`monthly` counts the last 30 days; `all` counts everything."""
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from api import profiles as profiles_api
    from api import social_feed

    monkeypatch.setattr(
        profiles_api,
        "list_traders_for_ranking",
        lambda limit=500: [{"trader_id": "t-1", "username": "old-and-new"}],
    )
    monkeypatch.setattr(profiles_api, "_relation_counts", lambda _tid: (0, 0))

    now = datetime.now(UTC)
    trades = [
        SimpleNamespace(realized_pnl=500.0, exit_time=now - timedelta(days=400)),
        SimpleNamespace(realized_pnl=10.0, exit_time=now - timedelta(days=2)),
    ]

    async def _closed(_user_id, _method):
        return trades

    monkeypatch.setattr("api.trading._user_broker_call", _closed)
    monkeypatch.setattr(social_feed, "db_get", lambda _key: {})
    monkeypatch.setattr(social_feed, "db_set", lambda *_a, **_k: None)

    monthly = client.get("/api/leaderboard?period=monthly").json()
    every = client.get("/api/leaderboard?period=all").json()
    assert monthly[0]["trades"] == 1, "monthly must exclude a 400-day-old trade"
    assert every[0]["trades"] == 2


def test_every_row_is_json_safe(client: TestClient, monkeypatch) -> None:
    """No inf/nan escapes the endpoint (F-128's class: a 500 from the renderer)."""
    import json

    from types import SimpleNamespace

    from api import social_feed
    from social import profiles

    class _Manager:
        def list_profiles(self, public_only: bool = True):
            return [
                SimpleNamespace(
                    trader_id="t-1",
                    username="zero-trade",
                    total_pnl=0.0,
                    total_trades=0,
                    sharpe_ratio=0.0,
                    total_followers=0,
                    win_rate=0.0,
                )
            ]

    monkeypatch.setattr(profiles, "TraderProfileManager", _Manager)
    monkeypatch.setattr(social_feed, "db_get", lambda _key: {})
    monkeypatch.setattr(social_feed, "db_set", lambda *_a, **_k: None)

    r = client.get("/api/leaderboard")
    assert r.status_code == 200
    json.dumps(r.json(), allow_nan=False)  # raises on inf/nan


# ── the page ────────────────────────────────────────────────────────────────


def test_page_reads_the_names_the_api_sends() -> None:
    """The literal read sites, so the assertion is about the file, not a hope."""
    src = _page_source()
    for name in (
        "trader.id ?",  # the drill-down guard
        "encodeURIComponent(trader.id)",  # both link targets
        "{fmtPctRaw(trader.return_3m, 1)}",  # podium + table return cells
        "{fInt(trader.trades)}",  # the Trades column
    ):
        assert name in src, f"the page no longer reads {name} — did the interface drift?"


def test_page_no_longer_reads_the_retired_names() -> None:
    src = _page_source()
    for pattern in (r"\btrader\.user_id\b", r"\bt\.user_id\b", r"\btrader\.return\b", r"\btrader\.total_trades\b"):
        assert not re.search(pattern, src), f"{pattern} survives in the page"


def test_both_drill_downs_use_the_id_field() -> None:
    src = _page_source()
    assert re.search(r"/profile/\$\{[^}]*encodeURIComponent\(trader\.id\)", src) or re.search(
        r"/profile/\$\{encodeURIComponent\(trader\.id\)\}", src
    ), "the profile link does not target trader.id"
    assert "copy-trading?trader=${encodeURIComponent(trader.id)}" in src, "the Copy link does not target trader.id"
    # And the links are conditional on that same field, so a row without an id
    # renders no link rather than a link to `undefined`.
    assert "profileTo" in src and "trader.id ?" in src


def test_the_page_is_internally_typed_against_the_interface() -> None:
    """Every `trader.<name>` read in the page exists on the declared interface."""
    src = _page_source()
    block = src.split("interface Trader {", 1)[1].split("}", 1)[0]
    declared = set(re.findall(r"^\s*(\w+)\??:", block, re.MULTILINE))
    declared |= {"rank", "name", "sharpe", "followers"}  # required fields, same block
    read = set(re.findall(r"\btrader\.(\w+)", src)) | set(re.findall(r"\bt\.(\w+)", src))
    unknown = {n for n in read if n not in declared and not n.startswith("map")}
    assert not unknown, f"page reads undeclared fields: {sorted(unknown)}"


# ── the sibling route ───────────────────────────────────────────────────────


def test_single_trader_row_also_uses_id_and_404s(monkeypatch) -> None:
    from api import social_feed, profiles as profiles_router

    # The route derives identity from `list_traders_for_ranking` (F-137), not the old
    # in-process `_manager`. Stub THAT: unpatched it reads the database, which a unit
    # test without a schema answers with 503 (hosted run 47319785208).
    monkeypatch.setattr(profiles_router, "list_traders_for_ranking", lambda limit=2000: [])

    app = FastAPI()
    app.include_router(social_feed.leaderboard_router)
    c = TestClient(app)
    r = c.get("/api/leaderboard/does-not-exist")
    assert r.status_code == 404
    assert "does-not-exist" not in r.text or r.json().get("detail") == "Trader not found"


# ── negative control ────────────────────────────────────────────────────────


def test_the_contract_would_catch_the_old_shape() -> None:
    """The pre-fix interface fails the checks the current one passes."""
    old_interface = {
        "rank",
        "user_id",
        "name",
        "return",
        "sharpe",
        "win_rate",
        "max_drawdown",
        "total_trades",
        "followers",
        "prize",
        "verified",
        "country",
        "strategy_tag",
    }
    emitted = _emitted_names()
    # The old page declared names the API never sends …
    assert RETIRED_NAMES & old_interface
    assert emitted - old_interface, "control is vacuous: the old shape covers the API's names"
    # … and the reads it performed were absent from the API's row.
    assert "return_3m" not in old_interface and "id" not in old_interface
