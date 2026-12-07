"""Missing uptime history is "no data", never 100%.

Defect (reproduced by running it): ``_uptime_get`` returned 100.0 when neither
Redis nor the DB held a value, ``_UptimeHistoryProxy.get`` defaulted to 100.0,
``/api/status/history`` and ``/api/status/incidents`` used ``_uptime_cache.get(day,
100.0)``, and the HTML status page printed a hard-coded "99.9%".  Nothing in the
repository calls ``record_uptime``, so every deployment showed a perfect record it
had never measured.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from api import status as status_mod

TODAY = datetime.now(UTC).date().isoformat()


@pytest.fixture(autouse=True)
def _empty_store(monkeypatch):
    """Empty in-process cache, no Redis, and a DB that holds nothing."""
    monkeypatch.setattr(status_mod, "_uptime_cache", {})
    monkeypatch.setattr(status_mod, "_get_redis", lambda: None)
    stored: dict[str, float] = {}
    from api import db_store

    monkeypatch.setattr(db_store, "db_get", lambda key, *a, **k: stored.get(key))
    monkeypatch.setattr(db_store, "db_set", lambda key, value, *a, **k: stored.__setitem__(key, value))


def _history() -> list[dict]:
    return asyncio.run(status_mod.status_history())["history"]


def test_missing_history_is_none_not_100():
    assert status_mod._uptime_get("2001-01-01") is None


def test_history_proxy_get_reports_no_data():
    assert status_mod._uptime_history.get("2001-01-01") is None
    assert "2001-01-01" not in status_mod._uptime_history


def test_history_endpoint_has_no_figure_for_unrecorded_days():
    history = _history()
    assert len(history) == 90
    assert all(day["uptime_pct"] is None for day in history)


def test_history_endpoint_validates_against_its_response_model():
    # a None must be representable: FastAPI would 500 on a float-only model
    model = status_mod.StatusHistoryResponse(history=_history())
    assert model.history[0].uptime_pct is None


def test_no_history_is_not_an_incident_and_not_a_clean_bill():
    out = asyncio.run(status_mod.status_incidents())
    assert out == {"incidents": [], "total": 0}


def test_status_page_does_not_invent_99_9_percent(monkeypatch):
    async def _checks():
        return {"api": {"status": "healthy", "message": "ok", "response_time_ms": 1.0}}

    monkeypatch.setattr(status_mod, "_run_checks", _checks)
    html = asyncio.run(status_mod.status_page()).body.decode()
    assert "99.9%" not in html
    assert "100.0%" not in html
    assert "No data" in html


# ── positive controls: measured values are untouched ──────────────────────────


def test_a_recorded_figure_is_returned_as_measured():
    status_mod.record_uptime(TODAY, 87.5)
    assert status_mod._uptime_get(TODAY) == 87.5
    assert status_mod._uptime_history.get(TODAY) == 87.5
    assert TODAY in status_mod._uptime_history
    assert _history()[-1] == {"date": TODAY, "uptime_pct": 87.5}


def test_a_genuine_100_is_a_measurement_not_missing():
    status_mod.record_uptime(TODAY, 100.0)
    assert status_mod._uptime_get(TODAY) == 100.0
    assert _history()[-1]["uptime_pct"] == 100.0


def test_a_measured_outage_is_still_an_incident():
    status_mod.record_uptime(TODAY, 87.5)
    out = asyncio.run(status_mod.status_incidents())
    assert out["total"] == 1
    assert out["incidents"][0]["uptime_pct"] == 87.5
    assert out["incidents"][0]["severity"] == "major"  # < 90%


def test_status_page_shows_the_measured_average(monkeypatch):
    async def _checks():
        return {"api": {"status": "healthy", "message": "ok", "response_time_ms": 1.0}}

    monkeypatch.setattr(status_mod, "_run_checks", _checks)
    status_mod.record_uptime(TODAY, 80.0)
    html = asyncio.run(status_mod.status_page()).body.decode()
    assert "80.0%" in html
    assert "99.9%" not in html
