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

from core.artifact_manifest import ManifestError, _inside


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
