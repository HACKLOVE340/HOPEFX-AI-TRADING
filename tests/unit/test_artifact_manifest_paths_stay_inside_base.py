# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A manifest entry can only name a file inside its base directory.

`core.artifact_manifest._inside` is the one place an entry path becomes a file
path. It refuses `..`, an absolute path and a symlink that points out of the
base, before anything is opened or hashed.
"""

from __future__ import annotations

import os

import pytest

from core.artifact_manifest import (
    Manifest,
    ManifestError,
    SigningKeyMissing,
    _inside,
    build_manifest,
    verify_manifest,
)


def test_a_plain_entry_resolves_inside_the_base(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a.pkl").write_bytes(b"x")
    assert _inside(tmp_path, "models/a.pkl") == (tmp_path / "models" / "a.pkl").resolve()


@pytest.mark.parametrize("rel", ["../outside.pkl", "models/../../outside.pkl", "/etc/passwd"])
def test_an_entry_that_leaves_the_base_is_refused(tmp_path, rel):
    with pytest.raises(ManifestError):
        _inside(tmp_path / "base", rel)


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks on this platform")
def test_a_symlink_out_of_the_base_is_refused(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("not an artifact")
    (base / "link.pkl").symlink_to(secret)
    with pytest.raises(ManifestError):
        _inside(base, "link.pkl")


# ── The signed manifest round trip, through core.artifact_manifest itself ────

_KEY = "k" * 32


def _signed(base, *names):
    for n in names:
        (base / n).write_bytes(b"payload-" + n.encode())
    return build_manifest(base, list(names), source="test", licence="MIT", created_by="tester", key=_KEY)


def test_a_signed_manifest_survives_json_and_verifies(tmp_path):
    m = _signed(tmp_path, "a.pkl", "b.pkl")
    again = Manifest.from_json(m.to_json())
    report = verify_manifest(again, tmp_path, key=_KEY)
    assert report.ok and report.signature_valid
    assert [e.path for e in again.entries] == ["a.pkl", "b.pkl"]


def test_verification_reports_tampered_missing_and_resized_files(tmp_path):
    m = _signed(tmp_path, "a.pkl", "b.pkl", "c.pkl")
    (tmp_path / "a.pkl").write_bytes(b"payload-a.pkX")  # same size, other bytes
    (tmp_path / "b.pkl").unlink()
    (tmp_path / "c.pkl").write_bytes(b"much longer than before")
    report = verify_manifest(m, tmp_path, key=_KEY)
    assert not report.ok
    assert report.tampered == ["a.pkl", "c.pkl"]
    assert report.missing == ["b.pkl"]
    assert report.size_mismatch == ["c.pkl"]


def test_an_entry_that_escapes_is_reported_tampered_not_opened(tmp_path):
    m = _signed(tmp_path, "a.pkl")
    m.entries[0] = type(m.entries[0])(**{**m.entries[0].__dict__, "path": "../a.pkl"})
    report = verify_manifest(m, tmp_path, key=_KEY)
    assert report.tampered == ["../a.pkl"]
    assert not report.signature_valid


def test_a_wrong_key_fails_the_signature(tmp_path):
    m = _signed(tmp_path, "a.pkl")
    assert not verify_manifest(m, tmp_path, key="z" * 32).signature_valid


def test_no_key_and_short_key_are_refused(tmp_path, monkeypatch):
    monkeypatch.delenv("AI_ARTIFACT_SIGNING_KEY", raising=False)
    (tmp_path / "a.pkl").write_bytes(b"x")
    with pytest.raises(SigningKeyMissing):
        build_manifest(tmp_path, ["a.pkl"], source="s", licence="l", created_by="c")
    with pytest.raises(SigningKeyMissing):
        build_manifest(tmp_path, ["a.pkl"], source="s", licence="l", created_by="c", key="short")


@pytest.mark.parametrize("field_name", ["source", "licence", "created_by"])
def test_blank_provenance_is_refused(tmp_path, field_name):
    (tmp_path / "a.pkl").write_bytes(b"x")
    kwargs = {"source": "s", "licence": "l", "created_by": "c", field_name: "  "}
    with pytest.raises(ManifestError, match=field_name):
        build_manifest(tmp_path, ["a.pkl"], key=_KEY, **kwargs)


def test_an_empty_file_list_and_a_directory_are_refused(tmp_path):
    with pytest.raises(ManifestError, match="at least one"):
        build_manifest(tmp_path, [], source="s", licence="l", created_by="c", key=_KEY)
    (tmp_path / "d").mkdir()
    with pytest.raises(ManifestError, match="not a file"):
        build_manifest(tmp_path, ["d"], source="s", licence="l", created_by="c", key=_KEY)


@pytest.mark.parametrize("text", ["not json", "{}", '{"entries": [{"bogus": 1}], "created_at": "x"}'])
def test_an_unreadable_manifest_is_refused(text):
    with pytest.raises(ManifestError, match="unreadable"):
        Manifest.from_json(text)
