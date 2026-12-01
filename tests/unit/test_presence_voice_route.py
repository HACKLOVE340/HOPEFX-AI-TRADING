"""The presence voice: local Kokoro-82M, superadmin only, refusing honestly when absent.

Owner decision 2026-12-01: the owner page's captions may be spoken by a local
Kokoro-82M, optional and off by default. The route speaks one caption as WAV; it
never calls a network and says why when it cannot speak.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user


def _client(role: str | None) -> TestClient:
    from api import presence_voice

    app = FastAPI()
    app.include_router(presence_voice.router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="sa", role=role)  # type: ignore[call-arg]
    return TestClient(app)


@pytest.mark.parametrize("path", ["/api/presence/voice/status", "/api/presence/voice/speak?text=hello"])
def test_refused_to_admin_and_trader(path: str) -> None:
    for role in ("admin", "trader"):
        assert _client(role).get(path).status_code == 403


def test_status_names_the_model_licence_and_pin() -> None:
    body = _client("superadmin").get("/api/presence/voice/status").json()
    assert body["model"] == "hexgrad/Kokoro-82M"
    assert "Apache-2.0" in body["licence"]
    assert set(body["files"]) == {"model", "voice"}
    assert isinstance(body["ready"], bool)


def test_not_installed_is_a_503_with_the_reason(monkeypatch, tmp_path) -> None:
    from ai import presence_voice as pv

    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    monkeypatch.setattr(pv, "_engine", None)
    r = _client("superadmin").get("/api/presence/voice/speak?text=hello")
    assert r.status_code == 503
    assert "not installed" in r.json()["detail"]


def test_a_caption_too_long_or_empty_is_refused() -> None:
    assert _client("superadmin").get("/api/presence/voice/speak?text=" + "a" * 401).status_code == 422
    assert _client("superadmin").get("/api/presence/voice/speak?text=%20").status_code == 422


def test_speaks_wav_from_the_engine(monkeypatch) -> None:
    from ai import presence_voice as pv

    monkeypatch.setattr(pv, "synthesise", lambda text: b"RIFF" + b"\x00" * 40 + b"x")
    r = _client("superadmin").get("/api/presence/voice/speak?text=You%20asked%20why")
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert r.content.startswith(b"RIFF")
    assert "no-store" in r.headers["cache-control"]


def test_real_synthesis_when_installed() -> None:
    from ai import presence_voice as pv

    if not pv.status()["ready"]:
        pytest.skip("Kokoro files or kokoro-onnx not installed here")
    wav = pv.synthesise("You asked why this route.")
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    seconds = (len(wav) - 44) / 2 / pv.SAMPLE_RATE
    assert 0.5 < seconds < 5


# ── ai/presence_voice: pins are enforced, and nothing is fetched or spoken that does not verify ──


def _fake_pins(monkeypatch, tmp_path):
    import hashlib

    from ai import presence_voice as pv

    bodies = {"model": b"model-bytes", "voice": b"voice-bytes"}
    pins = {
        k: pv.Pin(f"x/{k}.bin", hashlib.sha256(v).hexdigest(), len(v))  # pragma: allowlist secret
        for k, v in bodies.items()
    }
    monkeypatch.setattr(pv, "PINS", pins)
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    by_url = {p.url: bodies[k] for k, p in pins.items()}
    return pv, by_url


def test_fetch_writes_only_bytes_that_match_their_pin(monkeypatch, tmp_path) -> None:
    pv, by_url = _fake_pins(monkeypatch, tmp_path)
    calls: list[str] = []

    def opener(url, timeout, max_bytes):
        calls.append(url)
        return by_url[url]

    folder = pv.fetch(opener)
    assert (folder / "model.bin").read_bytes() == b"model-bytes"
    assert all(f["verified"] for f in pv.status()["files"].values())
    pv.fetch(opener)  # already verified: not fetched again
    assert len(calls) == 2


def test_fetch_refuses_bytes_that_do_not_match(monkeypatch, tmp_path) -> None:
    pv, _ = _fake_pins(monkeypatch, tmp_path)
    with pytest.raises(pv.VoiceUnavailable, match="is not the pin"):
        pv.fetch(lambda url, timeout, max_bytes: b"tampered")
    assert not any((tmp_path / "kokoro-82m").glob("*.bin"))


def test_status_says_not_installed_and_names_the_export(monkeypatch, tmp_path) -> None:
    from ai import presence_voice as pv

    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    st = pv.status()
    assert st["ready"] is False
    assert st["export"].startswith("onnx-community/Kokoro-82M-v1.0-ONNX@")
    assert {f["present"] for f in st["files"].values()} == {False}


def test_synthesise_refuses_empty_and_long_text() -> None:
    from ai import presence_voice as pv

    with pytest.raises(ValueError, match="nothing to say"):
        pv.synthesise("   ")
    with pytest.raises(ValueError, match="longer than"):
        pv.synthesise("a" * (pv.MAX_CHARS + 1))


def test_wav_header_is_16_bit_mono_at_the_rate() -> None:
    import struct

    import numpy as np

    from ai import presence_voice as pv

    wav = pv._wav(np.zeros(240, dtype=np.float32), pv.SAMPLE_RATE)
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    channels, rate = struct.unpack("<HI", wav[22:28])
    assert (channels, rate) == (1, pv.SAMPLE_RATE)
    assert len(wav) == 44 + 240 * 2
