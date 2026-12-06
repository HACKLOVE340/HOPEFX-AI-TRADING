"""Audio retention: a superadmin setting (none / 30 days / 1 year), default none, enforced by a purge.

Owner decision 2026-11-30. "none" keeps timing only: no audio may be written,
and any audio file already present is purged.
"""

from __future__ import annotations

import os

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.privacy import audio_retention as ar
from api.auth import TokenPayload, get_current_user


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_CONSENT_STORE", str(tmp_path / "consent.sqlite3"))
    monkeypatch.setenv("HOPEFX_AUDIO_DIR", str(tmp_path / "audio"))
    (tmp_path / "audio").mkdir()
    return tmp_path


def _clip(tmp_path, name, age_days, now):
    p = tmp_path / "audio" / name
    p.write_bytes(b"RIFF")
    t = now - age_days * 86400
    os.utime(p, (t, t))
    return p


def test_the_default_is_none_and_no_audio_may_be_stored():
    s = ar.read_setting()
    assert s["policy"] == "none" and s["retention_days"] == 0
    assert ar.may_store_audio() is False


def test_only_the_three_options_are_accepted():
    assert set(ar.POLICIES) == {"none", "30_days", "1_year"}
    with pytest.raises(ValueError):
        ar.set_policy("forever", actor="admin-1")


def test_a_change_is_stored_with_who_and_when_and_survives_reopen():
    ar.set_policy("30_days", actor="admin-1", now=1000.0)
    s = ar.read_setting()
    assert s["policy"] == "30_days" and s["retention_days"] == 30
    assert s["changed_by"] == "admin-1" and s["changed_at"] == 1000.0
    assert ar.may_store_audio() is True
    assert [h["policy"] for h in ar.history()] == ["30_days"]


def test_purge_under_none_removes_every_clip(tmp_path):
    now = 10_000_000.0
    _clip(tmp_path, "a.wav", 0, now)
    assert ar.purge(now=now) == 1
    assert list((tmp_path / "audio").iterdir()) == []


def test_purge_keeps_clips_inside_the_window(tmp_path):
    now = 100_000_000.0
    ar.set_policy("30_days", actor="admin-1", now=now)
    old = _clip(tmp_path, "old.wav", 31, now)
    new = _clip(tmp_path, "new.wav", 29, now)
    assert ar.purge(now=now) == 1
    assert not old.exists() and new.exists()


def test_purge_never_follows_a_path_outside_the_audio_dir(tmp_path):
    outside = tmp_path / "keep.wav"
    outside.write_bytes(b"x")
    link = tmp_path / "audio" / "link.wav"
    link.symlink_to(outside)
    # the link itself is removed (and counted); its target outside the audio dir is untouched
    assert ar.purge(now=10**10) == 1
    assert not link.is_symlink()
    assert outside.read_bytes() == b"x"


def test_an_unreadable_setting_is_none(tmp_path):
    (tmp_path / "consent.sqlite3").write_bytes(b"not a database")
    assert ar.read_setting()["policy"] == "none" and ar.may_store_audio() is False


def _client(role):
    from api import privacy_consent

    app = FastAPI()
    app.include_router(privacy_consent.router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="admin-1", role=role)  # type: ignore[call-arg]
    return TestClient(app)


def test_the_routes_are_superadmin_only_and_carry_the_privacy_note():
    assert _client(None).put("/api/privacy/consent/audio-retention", json={"policy": "1_year"}).status_code == 401
    assert _client("admin").put("/api/privacy/consent/audio-retention", json={"policy": "1_year"}).status_code == 403
    c = _client("superadmin")
    r = c.put("/api/privacy/consent/audio-retention", json={"policy": "1_year"})
    assert r.status_code == 200 and r.json()["policy"] == "1_year"
    assert c.put("/api/privacy/consent/audio-retention", json={"policy": "forever"}).status_code == 422
    body = c.get("/api/privacy/consent").json()
    assert body["audio_retention"]["policy"] == "1_year"
    assert "audio" in body["audio_retention"]["privacy_note"].lower()


def test_the_purge_is_an_admin_job():
    from api.admin_jobs import JOBS

    job = JOBS["audio_retention_purge"]
    assert job.script == "scripts/purge_audio.py"
    assert "HOPEFX_AUDIO_DIR" in job.extra_env_passthrough
