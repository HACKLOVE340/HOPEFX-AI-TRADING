"""Widget workspace layout: validation, persistence, and the superadmin-only route."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.core import widget_layout as layouts
from api.ai_core_actions import router
from api.auth import TokenPayload, get_current_user


def _client(role: str = "superadmin") -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-1", role=role)
    return TestClient(app)


class TestValidate:
    def test_accepts_an_ordered_unique_allowlisted_layout(self):
        assert layouts.validate(["risk", "council"]) == ["risk", "council"]

    def test_refuses_an_unknown_id_rather_than_dropping_it(self):
        with pytest.raises(layouts.LayoutError, match="unknown widget id"):
            layouts.validate(["risk", "shell"])

    def test_refuses_a_duplicate(self):
        with pytest.raises(layouts.LayoutError, match="appears twice"):
            layouts.validate(["risk", "risk"])

    def test_refuses_more_than_the_limit(self):
        too_many = list(layouts.WIDGET_IDS)[: layouts.MAX_WIDGETS + 1]
        with pytest.raises(layouts.LayoutError, match="at most"):
            layouts.validate(too_many)

    @pytest.mark.parametrize("bad", ["risk", None, {"layout": []}, [1], [None]])
    def test_refuses_a_non_list_or_non_string(self, bad):
        with pytest.raises(layouts.LayoutError):
            layouts.validate(bad)

    def test_the_limit_is_five(self):
        assert layouts.MAX_WIDGETS == 5


class TestValidateSizes:
    def test_missing_sizes_take_the_default_span(self):
        assert layouts.validate_sizes(None, ["council", "budget"]) == {"council": 12, "budget": 4}

    def test_accepts_only_allowed_spans(self):
        assert layouts.validate_sizes({"risk": 3}, ["risk"]) == {"risk": 3}

    @pytest.mark.parametrize("span", [5, 0, 13, "6", None, True])
    def test_refuses_any_other_span(self, span):
        with pytest.raises(layouts.LayoutError, match="span for"):
            layouts.validate_sizes({"risk": span}, ["risk"])

    def test_refuses_a_size_for_a_widget_not_on_the_grid(self):
        with pytest.raises(layouts.LayoutError, match="not on the grid"):
            layouts.validate_sizes({"budget": 4}, ["risk"])


class TestReadStored:
    def test_nothing_stored_is_the_default_not_saved(self):
        layout, spans, source = layouts.read_stored(None)
        assert (layout, source) == (list(layouts.DEFAULT_LAYOUT), "default")
        assert set(spans) == set(layouts.DEFAULT_LAYOUT)

    def test_a_stored_layout_that_still_validates_is_saved(self):
        assert layouts.read_stored({"layout": ["budget"], "sizes": {"budget": 6}}) == (
            ["budget"],
            {"budget": 6},
            "saved",
        )

    def test_a_stored_layout_without_sizes_gets_default_spans(self):
        assert layouts.read_stored({"layout": ["budget"]}) == (["budget"], {"budget": 4}, "saved")

    def test_a_stored_layout_that_no_longer_validates_falls_back_and_says_so(self):
        layout, _, source = layouts.read_stored({"layout": ["gone"]})
        assert (layout, source) == (list(layouts.DEFAULT_LAYOUT), "invalid")


class TestRoutes:
    def test_get_returns_the_default_with_an_honest_note_when_nothing_is_stored(self, monkeypatch):
        monkeypatch.setattr("api.db_store.db_get", lambda key: None)
        body = _client().get("/api/ai-core/widget-layout").json()
        assert body["source"] == "default"
        assert body["layout"] == list(layouts.DEFAULT_LAYOUT)
        assert set(body["sizes"]) == set(layouts.DEFAULT_LAYOUT)
        assert "not a confirmed empty store" in body["note"]
        assert body["catalogue"] == list(layouts.WIDGET_IDS)

    def test_put_persists_a_valid_layout(self, monkeypatch):
        saved: dict = {}

        def fake_set(key, value, changed_by="system"):
            saved.update(key=key, value=value, changed_by=changed_by)
            return True

        monkeypatch.setattr("api.db_store.db_set", fake_set)
        response = _client().put(
            "/api/ai-core/widget-layout", json={"layout": ["budget", "risk"], "sizes": {"budget": 6}}
        )
        assert response.status_code == 200
        assert response.json() == {
            "layout": ["budget", "risk"],
            "sizes": {"budget": 6, "risk": 6},
            "saved": True,
            "source": "saved",
        }
        assert saved == {
            "key": layouts.LAYOUT_KEY,
            "value": {"layout": ["budget", "risk"], "sizes": {"budget": 6, "risk": 6}},
            "changed_by": "op-1",
        }

    def test_put_refuses_a_span_outside_the_grid_before_storage(self, monkeypatch):
        def must_not_write(*args, **kwargs):
            raise AssertionError("an invalid span reached storage")

        monkeypatch.setattr("api.db_store.db_set", must_not_write)
        response = _client().put("/api/ai-core/widget-layout", json={"layout": ["budget"], "sizes": {"budget": 5}})
        assert response.status_code == 422

    def test_put_reports_not_saved_when_the_database_refuses(self, monkeypatch):
        monkeypatch.setattr("api.db_store.db_set", lambda key, value, changed_by="system": False)
        response = _client().put("/api/ai-core/widget-layout", json={"layout": ["budget"]})
        assert response.status_code == 503
        assert "was not saved" in response.json()["detail"]

    def test_put_refuses_an_invalid_layout_before_storage(self, monkeypatch):
        def must_not_write(*args, **kwargs):
            raise AssertionError("an invalid layout reached storage")

        monkeypatch.setattr("api.db_store.db_set", must_not_write)
        response = _client().put("/api/ai-core/widget-layout", json={"layout": ["shell"]})
        assert response.status_code == 422

    def test_a_non_superadmin_cannot_read_or_write_the_layout(self, monkeypatch):
        monkeypatch.setattr("api.db_store.db_set", lambda key, value, changed_by="system": True)
        client = _client(role="admin")
        assert client.get("/api/ai-core/widget-layout").status_code == 403
        assert client.put("/api/ai-core/widget-layout", json={"layout": []}).status_code == 403
