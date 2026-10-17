# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A zero on the superadmin overview must be a measurement or absent — never a default.

`GET /api/superadmin/overview` built its payload by initialising every figure to a number and
then overwriting whatever the host could measure. Two consequences, both measured on the running
deployment (F-225):

  * `db_connections` was read with `SELECT count(*) FROM pg_stat_activity …`; on SQLite that query
    fails, the value stayed at its `0` default, and the screen showed "DB Connections 0" — a
    database with no connections, which is false.
  * `uptime_pct` was the literal `99.9`, presented on every dashboard as a measured uptime.

The worst instance was `system_health`, which defaulted to `"healthy"` and was only ever
*downgraded*: a host whose resource counters and request record were both unavailable got a clean
bill of health assembled from zeros.

The contract these tests hold:

  1. a field no source answered for is `null` and is named in `unmeasured` with a reason;
  2. a field a source *did* answer for keeps its value — including a genuine zero;
  3. `system_health` says `unknown` when a health input is unmeasured, and `healthy` only when all
     of them were measured and below their thresholds.
"""

from __future__ import annotations

from typing import Any

import pytest

pytestmark = pytest.mark.unit


def _client():
    """The superadmin router with auth bypassed, exactly as the existing suite builds it."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.auth import TokenPayload, require_role
    from api.superadmin import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_role("superadmin")] = lambda: TokenPayload(
        sub="test-superadmin", role="superadmin"
    )
    return TestClient(app, raise_server_exceptions=True)


@pytest.fixture(scope="module")
def _tables():
    # Imported lazily: the module-level fixture in test_superadmin.py does the same thing, and
    # importing it here would drag that whole module's module-scoped fixtures in.
    from tests.unit.test_superadmin import _ensure_db_tables

    _ensure_db_tables()


def _overview() -> dict[str, Any]:
    resp = _client().get("/api/superadmin/overview")
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestThePayloadCanSayNotMeasured:
    def test_every_response_names_what_it_could_not_measure(self, _tables):
        body = _overview()
        assert "unmeasured" in body, (
            "the payload must state which figures no source answered for; without it a caller "
            "cannot tell a measured zero from a default"
        )
        assert isinstance(body["unmeasured"], dict)

    def test_uptime_is_not_a_constant(self, _tables):
        """The 99.9% literal is gone. Either something measures uptime, or it is absent."""
        body = _overview()
        if body["uptime_pct"] is None:
            assert "uptime_pct" in body["unmeasured"]
            assert "constant" in body["unmeasured"]["uptime_pct"], (
                "the reason should say the figure used to be a constant, so the next reader does not reintroduce one"
            )
        else:
            assert 0.0 <= body["uptime_pct"] <= 100.0
            assert "uptime_pct" not in body["unmeasured"]

    def test_an_unmeasured_figure_is_null_and_explained(self, _tables):
        body = _overview()
        for field, reason in body["unmeasured"].items():
            assert field in body, f"unmeasured names a field the payload does not carry: {field}"
            assert body[field] is None, (
                f"{field} is listed as unmeasured but still carries {body[field]!r} — a caller would "
                "read that as a measurement"
            )
            assert isinstance(reason, str) and reason.strip(), f"{field} has no reason"

    def test_a_genuine_zero_survives(self, _tables):
        """The control for the rule: a database that answered with 0 must not be nulled.

        The unit-test database is empty, so `total_users` is 0 because the query ran — which is
        exactly the value the old payload could not distinguish from "the query never ran". The
        assertion is therefore "measured and zero", not "greater than zero".
        """
        body = _overview()
        assert "total_users" not in body["unmeasured"], "a working count query must not be reported as unmeasured"
        assert body["total_users"] == 0 or body["total_users"] >= 1
        assert body["total_users"] is not None
        # A boolean that was never measured is still a boolean; it is not a figure that can be absent.
        assert body["kill_switch_active"] is False
        assert "kill_switch_active" not in body["unmeasured"]


class TestHealthIsNotClaimedFromNothing:
    def test_a_clean_bill_of_health_requires_measured_inputs(self, _tables):
        body = _overview()
        health_inputs = ("error_rate_pct", "cpu_pct", "memory_pct")
        any_unmeasured = [f for f in health_inputs if body[f] is None]
        if body["system_health"] == "healthy":
            assert not any_unmeasured, (
                f"system_health says healthy while {any_unmeasured} were never measured — the verdict "
                "is assembled from absences"
            )
        if any_unmeasured:
            assert body["system_health"] in ("unknown", "degraded", "critical")

    def test_health_is_one_of_the_four_honest_values(self, _tables):
        body = _overview()
        assert body["system_health"] in ("healthy", "degraded", "critical", "unknown")


class TestTheSourcesAreTheOnlyWayIn:
    def test_when_every_source_is_down_nothing_is_measured_and_health_is_unknown(self, monkeypatch, _tables):
        """Cut the database, the cache and the host counters at once.

        This is the state the old code could not express: it answered 200 with zeros and a green
        "healthy" badge. Now it answers 200 with nulls, a reason per figure, and `unknown`.
        """
        import builtins

        real_import = builtins.__import__

        def _no_psutil(name, *args, **kwargs):
            if name == "psutil":
                raise ImportError("psutil unavailable in this test")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", _no_psutil)

        from cache import redis_client

        monkeypatch.setattr(redis_client, "get_sync_redis_client", lambda *a, **k: None)

        import database.connection as db_connection

        def _db_down():
            raise RuntimeError("database unavailable in this test")

        monkeypatch.setattr(db_connection, "SessionLocal", _db_down)

        body = _overview()

        for field in ("cpu_pct", "memory_pct", "error_rate_pct", "avg_response_ms", "redis_memory_mb", "total_users"):
            assert body[field] is None, f"{field} should be absent when its source is down"
            assert field in body["unmeasured"], f"{field} must be named in unmeasured"
        assert body["system_health"] == "unknown", (
            f"with every health input unavailable the verdict must be unknown, not {body['system_health']!r}"
        )
        # Nothing about this response may be a traceback or a fabricated success.
        assert body["engine_status"] in ("running", "paused", "stopped")


def test_the_frontend_never_coerces_an_absence_to_zero() -> None:
    """`data.field ?? 0` is exactly how an absence became a measured zero.

    The backend fix is only half the contract: a reader that writes `?? 0` puts the defect back on
    screen without touching the payload, so the source is pinned here too.
    """
    import re
    from pathlib import Path

    section = Path("frontend/src/pages/superadmin/OverviewSection.tsx").read_text(encoding="utf-8")
    code = re.sub(r"/\*[\s\S]*?\*/", "", section)
    code = re.sub(r"^\s*//.*$", "", code, flags=re.M)

    offenders = re.findall(r"data\.\w+\s*\?\?\s*0", code)
    assert not offenders, (
        f"these coerce an absent measurement into a zero: {offenders}. Render `—` and the reason "
        "from `data.unmeasured` instead."
    )
    assert "data.unmeasured?" in code, "the section must read the reasons the payload carries"


class TestTheInfrastructurePanelsSayWhatTheyMeasured:
    """The same rule, on the two endpoints behind `/superadmin`'s Infrastructure panel.

    `/infra/db` ran three PostgreSQL-only probes behind bare `except: pass`, leaving zeros;
    `/infra/cache` computed six figures from `{}` after suppressing a failed `INFO`; and
    `/infra/queues` fabricated a whole `default` queue whenever Redis was unreachable. Each of
    those arrived on the dashboard as a measurement.
    """

    def test_db_probes_name_what_the_dialect_could_not_answer(self, _tables):
        body = _client().get("/api/superadmin/infra/db").json()
        assert body["dialect"], "the handler must say which dialect it asked"
        for field in ("active_connections", "size_mb", "slow_queries"):
            if body["dialect"] != "postgresql":
                assert body[field] is None, f"{field} is PostgreSQL-only but carries {body[field]!r} here"
                assert field in body["unmeasured"], f"{field} must carry its reason"
            else:
                assert body[field] is not None
        # Pool counters come from the engine object, not a probe, so they are always real.
        assert isinstance(body["pool_size"], int)

    def test_queue_depths_are_never_fabricated(self, _tables):
        body = _client().get("/api/superadmin/infra/queues").json()
        assert isinstance(body["queues"], list)
        for q in body["queues"]:
            assert q["workers"] is None, "worker registration is not a cache fact"
            assert isinstance(q["pending"], int)
        if not body["queues"]:
            assert "queues" in body["unmeasured"], "an empty list must say why it is empty"

    def test_cache_figures_are_measured_or_absent(self, _tables):
        body = _client().get("/api/superadmin/infra/cache").json()
        if not body.get("available"):
            return  # nothing was reached; the caller is told so by `available`
        for field in ("hit_rate_pct", "total_keys", "memory_used_mb"):
            if body.get(field) is None:
                assert field in body.get("unmeasured", {}), f"{field} is absent without a reason"
