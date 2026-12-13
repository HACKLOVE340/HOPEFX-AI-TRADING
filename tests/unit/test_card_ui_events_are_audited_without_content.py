"""What a person does with a card is audited, and the record carries no content.

``POST /api/chat/ui-events`` takes enumerated values and ids only. A value, a
filter string, a symbol, free text or an owner field is refused (422), so the
audit chain can never hold card figures or anything a user typed. The actor is
the token's subject. The record is written to the existing tamper-evident
compliance chain (``ComplianceManager._log_audit``) as ``AI_UI_EVENT``, not to a
new sink. Each record is marked ``client_reported``: the server did not observe
the click.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user


class _Recorder:
    def __init__(self, ok: bool = True) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.ok = ok

    def log_assistant_ui_event(self, actor, data):
        self.calls.append((actor, dict(data)))
        return self.ok


@pytest.fixture()
def recorder(monkeypatch):
    from ai.generative_ui import events
    from core.app_state import app_state

    events.reset_caps()
    rec = _Recorder()
    monkeypatch.setattr(
        app_state,
        "compliance_manager",
        SimpleNamespace(log_assistant_ui_event=rec.log_assistant_ui_event),
        raising=False,
    )
    return rec


def _client(sub: str | None = "alice") -> TestClient:
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    if sub is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role="starter")
    return TestClient(app, raise_server_exceptions=False)


EVENT = {
    "event": "open_drilldown",
    "component": "chart_panel",
    "tool": "market_chart",
    "conversation_id": "c" * 32,
    "message_id": "m" * 32,
}


def test_an_event_is_recorded_for_the_token_subject(recorder):
    response = _client().post("/api/chat/ui-events", json=EVENT)
    assert response.status_code == 202, response.text
    assert response.json() == {"recorded": True}
    ((actor, data),) = recorder.calls
    assert actor == "alice"
    assert data["event"] == "open_drilldown" and data["component"] == "chart_panel"
    assert data["client_reported"] is True


@pytest.mark.parametrize(
    "extra",
    [
        {"value": "3874.59"},
        {"filter": "gold"},
        {"symbol": "XAUUSD"},
        {"text": "anything a user typed"},
        {"owner_sub": "bob"},
    ],
)
def test_a_value_or_free_text_is_refused(recorder, extra):
    assert _client().post("/api/chat/ui-events", json={**EVENT, **extra}).status_code == 422
    assert recorder.calls == []


@pytest.mark.parametrize(
    "field,value",
    [("event", "place_order"), ("component", "html"), ("tool", "get_positions"), ("message_id", "not an id!")],
)
def test_only_enumerated_values_and_ids_are_accepted(recorder, field, value):
    assert _client().post("/api/chat/ui-events", json={**EVENT, field: value}).status_code == 422


def test_an_unauthenticated_event_is_refused(recorder):
    # a bare router, no CSRF middleware: the refusal is get_current_user's own 401
    assert _client(None).post("/api/chat/ui-events", json=EVENT).status_code == 401
    assert recorder.calls == []


def test_an_unwritable_chain_is_reported_not_hidden(monkeypatch):
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "compliance_manager", None, raising=False)
    response = _client().post("/api/chat/ui-events", json=EVENT)
    assert response.status_code == 202
    assert response.json() == {"recorded": False}


def test_the_compliance_manager_writes_to_the_existing_chain(monkeypatch):
    from compliance.compliance_manager import ComplianceManager

    seen = []
    manager = ComplianceManager.__new__(ComplianceManager)
    monkeypatch.setattr(manager, "_log_audit", lambda *args: seen.append(args) or True, raising=False)
    assert manager.log_assistant_ui_event("alice", {"event": "copy_values"}) is True
    assert seen == [("AI_UI_EVENT", "alice", "copy_values", {"event": "copy_values"})]


def test_one_user_cannot_flood_the_compliance_chain(recorder, monkeypatch):
    """The chain's writer lock is shared with trading audit; the global limit
    (120/min per token) is too loose for that, so this route has its own cap."""
    from ai.generative_ui import events

    events.reset_caps()
    monkeypatch.setattr(events, "MAX_EVENTS_PER_MINUTE", 3)
    client = _client("alice")
    codes = [client.post("/api/chat/ui-events", json=EVENT).status_code for _ in range(5)]
    assert codes == [202, 202, 202, 429, 429]
    assert len(recorder.calls) == 3
    assert _client("bob").post("/api/chat/ui-events", json=EVENT).status_code == 202, "the cap is per user"
