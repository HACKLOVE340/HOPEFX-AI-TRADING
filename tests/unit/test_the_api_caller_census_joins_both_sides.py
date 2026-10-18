# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The API-caller census has to compare the same route spelled two ways.

F-36 and F-79 are claims about a join: the routes the backend registers against
the routes the shipped client names. One direction is
``/api/trading/account`` (OpenAPI); the other is ``api.get('/trading/account')``,
because the client keeps the prefix in its axios base URL. A census that does
not strip the prefix reports 1 019 unreachable routes instead of 439 and sends
the repair at routes the product already uses.

The test also pins the two ways the join could flatter itself: a *literal*
client path must not be accepted for a parameterised route that has more
segments, and a call under one verb must not cover the same path under another.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CENSUS = REPO / "audit-2026-10" / "api-callers.py"


def _load():
    spec = importlib.util.spec_from_file_location("api_callers", CENSUS)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


census = _load()


def test_the_prefix_is_removed_from_both_sides() -> None:
    assert census.normalise("/api/trading/account") == "/trading/account"
    assert census.normalise("/trading/account") == "/trading/account"
    assert census.matches("/api/trading/account", "/trading/account")


def test_a_query_string_and_a_template_parameter_are_the_same_path() -> None:
    assert census.normalise("/api/orders?limit=20") == "/orders"
    assert census.matches("/api/alerts/{alert_id}", "/alerts/${id}")
    assert census.matches("/api/alerts/{alert_id}", "/alerts/ALERT-1")


def test_a_shorter_literal_does_not_cover_a_deeper_route() -> None:
    assert not census.matches("/api/alerts/{alert_id}/history", "/alerts/{}")


def test_get_does_not_cover_a_write() -> None:
    document = {"paths": {"/api/orders": {"get": {}, "post": {}}}}
    calls = {("get", "/orders"): ["a.ts"]}
    rows = census.census(document, calls, set())["rows"]
    by_method = {row["method"]: row for row in rows}
    assert by_method["GET"]["callers"] == ["a.ts"]
    assert by_method["POST"]["callers"] == []


def test_a_mention_is_not_a_call_site() -> None:
    document = {"paths": {"/api/orders": {"post": {}}}}
    rows = census.census(document, {}, {"/orders"})["rows"]
    assert rows[0]["callers"] == []
    assert rows[0]["mentioned"] is True


def test_generic_arguments_and_exchange_fetch_are_read(tmp_path: Path) -> None:
    source = tmp_path / "client.ts"
    source.write_text(
        "api.get<{ orders: number }>('/orders?limit=5');\n"
        "exchangeFetch('/orders', { method: 'POST', body });\n"
        "api.delete(`/alerts/${id}`);\n"
        "const EXPLICIT = '/api/orders';\n",
        encoding="utf-8",
    )
    calls, mentions = census.scan_source(tmp_path)
    assert ("get", "/orders") in calls
    assert ("post", "/orders") in calls
    assert ("delete", "/alerts/{}") in calls
    # Only an explicit "/api/…" string counts as a mention: a bare "/orders" is
    # also a frontend route, and treating it as an API mention would let a page
    # URL hide an endpoint that nothing calls.
    assert "/orders" in mentions
