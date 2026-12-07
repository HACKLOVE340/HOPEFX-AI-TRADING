"""The owner's private Mixamo-derived character is served only to PRESENCE_ROLE,
from a gitignored, docker-ignored folder, and only when its bytes match the pin.

A static path under frontend/public would let any visitor download the raw
file, which is the redistribution the Mixamo FAQ excludes (owner decision
2026-12-01)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user

ROOT = Path(__file__).resolve().parents[2]
GLB = b"glTF" + b"\x02\x00\x00\x00" + b"\x00" * 24


def _client(role, monkeypatch, folder: Path | None):
    from api import presence_character

    if folder is not None:
        monkeypatch.setenv("PRESENCE_CHARACTER_DIR", str(folder))
    else:
        monkeypatch.setenv("PRESENCE_CHARACTER_DIR", "/nonexistent-hopefx-presence")
    app = FastAPI()
    app.include_router(presence_character.router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="sa", role=role)  # type: ignore[call-arg]
    return TestClient(app)


def _install(folder: Path, body: bytes = GLB, sha: str | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "character.glb").write_bytes(body)
    pin = sha or hashlib.sha256(body).hexdigest()
    (folder / "character.json").write_text(json.dumps({"file": "character.glb", "sha256": pin, "name": "Michelle"}))


def test_refused_to_non_superadmin(monkeypatch, tmp_path):
    _install(tmp_path)
    for role in ("admin", "starter"):
        r = _client(role, monkeypatch, tmp_path).get("/api/presence/character/private")
        assert r.status_code == 403


def test_absent_says_not_installed(monkeypatch):
    r = _client("superadmin", monkeypatch, None).get("/api/presence/character/private")
    assert r.status_code == 404
    assert "not installed" in r.json()["detail"]


def test_served_when_pinned_bytes_match(monkeypatch, tmp_path):
    _install(tmp_path)
    r = _client("superadmin", monkeypatch, tmp_path).get("/api/presence/character/private")
    assert r.status_code == 200
    assert r.content == GLB
    assert "no-store" in r.headers["cache-control"]
    assert r.headers["x-character-sha256"] == hashlib.sha256(GLB).hexdigest()
    assert r.headers["x-character-name"] == "Michelle"


def test_refused_when_bytes_do_not_match_pin(monkeypatch, tmp_path):
    _install(tmp_path, sha="0" * 64)
    r = _client("superadmin", monkeypatch, tmp_path).get("/api/presence/character/private")
    assert r.status_code == 409


def test_manifest_cannot_point_outside_its_folder(monkeypatch, tmp_path):
    _install(tmp_path)
    (tmp_path / "character.json").write_text(json.dumps({"file": "../x.glb", "sha256": "a" * 64}))
    r = _client("superadmin", monkeypatch, tmp_path).get("/api/presence/character/private")
    assert r.status_code == 409


def test_default_folder_is_out_of_git_and_the_image() -> None:
    import subprocess

    assert (
        subprocess.run(
            ["git", "check-ignore", "-q", ".cache/hopefx-presence/character.glb"], cwd=ROOT, check=False
        ).returncode
        == 0
    )
    assert ".cache/hopefx-presence/" in (ROOT / ".dockerignore").read_text()
    assert not any((ROOT / "frontend" / "public" / "presence").glob("private/*"))
