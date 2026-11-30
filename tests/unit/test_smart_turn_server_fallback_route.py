"""POST /api/presence/smart-turn: the server fallback for end-of-turn detection.

Superadmin only (PRESENCE_ROLE). Raw 16 kHz mono float32 audio, at most 8 s.
Inference runs on this host; the audio is not stored and no network call is
made, so it works with hosted egress refused (§A22). An unavailable model is a
503, never a guessed answer.
"""

from __future__ import annotations

import socket

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user


class _Model:
    def __init__(self):
        self.seen = []

    def predict(self, audio):
        self.seen.append(len(audio))
        return {"complete": True, "probability": 0.91}


def _client(role, monkeypatch, model=None):
    from api import presence_turn

    monkeypatch.setattr(presence_turn, "_model", lambda: model if model is not None else _Model())
    app = FastAPI()
    app.include_router(presence_turn.router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="sa", role=role)  # type: ignore[call-arg]
    return TestClient(app)


def _audio(seconds=1.0):
    return np.zeros(int(16000 * seconds), dtype="<f4").tobytes()


def test_superadmin_only(monkeypatch):
    assert _client(None, monkeypatch).post("/api/presence/smart-turn", content=_audio()).status_code == 401
    assert _client("admin", monkeypatch).post("/api/presence/smart-turn", content=_audio()).status_code == 403


def test_answers_from_the_local_model_with_no_network(monkeypatch):
    def no_net(*a, **k):
        raise AssertionError("network call attempted")

    monkeypatch.setattr(socket, "create_connection", no_net)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("ai.gateway.chain.egress_policy_state", lambda: {"hosted_allowed": False}, raising=False)
        m = _Model()
        r = _client("superadmin", monkeypatch, m).post(
            "/api/presence/smart-turn", content=_audio(), headers={"content-type": "application/octet-stream"}
        )
    assert r.status_code == 200
    assert r.json() == {"complete": True, "probability": 0.91, "source": "server", "stored": False}
    assert m.seen == [16000]


def test_rejects_more_than_8_seconds_and_malformed_bodies(monkeypatch):
    c = _client("superadmin", monkeypatch)
    assert c.post("/api/presence/smart-turn", content=_audio(8.5)).status_code == 413
    assert c.post("/api/presence/smart-turn", content=b"\x00\x01\x02").status_code == 422
    assert c.post("/api/presence/smart-turn", content=b"").status_code == 422
    nan = np.array([np.nan] * 160, dtype="<f4").tobytes()
    assert c.post("/api/presence/smart-turn", content=nan).status_code == 422


def test_an_unavailable_model_is_503(monkeypatch):
    from api import presence_turn
    from ai.perception.weights import WeightsUnavailable

    def boom():
        raise WeightsUnavailable("not cached")

    c = _client("superadmin", monkeypatch)
    monkeypatch.setattr(presence_turn, "_model", boom)
    r = c.post("/api/presence/smart-turn", content=_audio())
    assert r.status_code == 503 and "not cached" in r.json()["detail"]
