"""Tests for Phase 5 frontend SPA routes (/kyc) and GeopoliticalPanel null-score guard."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import pages as pages_api


def test_kyc_direct_navigation_serves_spa_not_404(monkeypatch, tmp_path: Path) -> None:
    fake_index = tmp_path / "index.html"
    fake_index.write_text("<!doctype html><html><body>HOPEFX SPA</body></html>", encoding="utf-8")
    monkeypatch.setattr(pages_api, "_SPA_INDEX", fake_index)

    app = FastAPI()
    app.include_router(pages_api.router)
    with TestClient(app) as client:
        resp = client.get("/kyc")
        assert resp.status_code == 200
        assert "HOPEFX SPA" in resp.text


def test_geopolitical_panel_guards_data_available_false_and_non_finite_score() -> None:
    src = Path("frontend/src/features/chart-bot/components/GeopoliticalPanel.tsx").read_text(encoding="utf-8")
    assert "data_available" in src
    assert "Number.isFinite(score)" in src
    assert "Geopolitical data unavailable" in src
