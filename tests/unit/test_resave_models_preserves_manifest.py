# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`scripts/resave_models.py` may update the manifest it was given, not replace it.

The measured defect: `checksums` started as `{}` and the file was overwritten with
exactly the entries for `.pkl` files that this run re-saved. So one invocation deleted
provenance for every other artifact in `ml/saved_models/` — and `ml/__init__.py` prints
this very script as the remediation when a model fails to load, so the instruction an
operator is handed at the worst moment used to destroy the record for every model that
was not broken.

`docs/ai/MASTER_OUTSTANDING.md` already refuses to "go fix the hashes" for the related
reason: recomputing a digest to match the file removes the only evidence that the two
disagreed. A rebuilt manifest does that to every row at once.
"""

from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_HEX_A = "a" * 64
_HEX_B = "b" * 64
_HEX_C = "c" * 64


def _load_module(tmp_path: Path, monkeypatch):
    mod = importlib.import_module("scripts.resave_models")
    monkeypatch.setattr(mod, "MODEL_DIR", tmp_path, raising=False)
    monkeypatch.setattr(mod, "CHECKSUM_FILE", tmp_path / "model_checksums.json", raising=False)
    return mod


@pytest.fixture
def tree(tmp_path, monkeypatch):
    joblib = pytest.importorskip("joblib")
    (tmp_path / "good.pkl").write_bytes(b"placeholder")
    joblib.dump({"weights": [1, 2, 3]}, tmp_path / "good.pkl", compress=3, protocol=4)
    # A file that exists but cannot be loaded: the old code skipped it AND deleted its row.
    (tmp_path / "broken.pkl").write_bytes(b"not a pickle at all")
    # A non-pkl artifact: never iterated by the glob, so always lost in the rewrite.
    (tmp_path / "lstm_signal.pt").write_bytes(b"torch-bytes")
    manifest = {
        "broken.pkl": _HEX_B,
        "lstm_signal.pt": _HEX_A,
        # Listed but absent from disk: a missing artifact must stay a *recorded* one.
        "gone.pkl": _HEX_C,
    }
    (tmp_path / "model_checksums.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
    return tmp_path


def test_unrelated_entries_survive(tree, monkeypatch):
    mod = _load_module(tree, monkeypatch)
    code = mod.resave_all()
    after = json.loads((tree / "model_checksums.json").read_text())

    assert after["lstm_signal.pt"] == _HEX_A, "a non-.pkl artifact must not be dropped"
    assert after["broken.pkl"] == _HEX_B, "an unloadable pkl must keep its recorded digest"
    assert after["gone.pkl"] == _HEX_C, "a missing file must stay recorded, not be un-listed"
    assert code in (0, 1), code


def test_resaved_entry_is_updated(tree, monkeypatch):
    mod = _load_module(tree, monkeypatch)
    mod.resave_all()
    after = json.loads((tree / "model_checksums.json").read_text())
    actual = hashlib.sha256((tree / "good.pkl").read_bytes()).hexdigest()
    assert after["good.pkl"] == actual, "the row this run genuinely re-saved is the one that changes"


def test_a_mismatch_is_reported_not_silently_replaced(tree, monkeypatch, caplog):
    """The old value is overwritten only with a warning naming both digests."""
    import logging

    mod = _load_module(tree, monkeypatch)
    manifest = json.loads((tree / "model_checksums.json").read_text())
    # Point good.pkl at a digest that does NOT match its bytes, as a stale record would.
    manifest["good.pkl"] = _HEX_C
    (tree / "model_checksums.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))

    with caplog.at_level(logging.WARNING, logger="scripts.resave_models"):
        mod.resave_all()

    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "digest CHANGED for good.pkl" in text, text


def test_nothing_re_saved_leaves_the_file_untouched(tmp_path, monkeypatch):
    """A manifest must never be rewritten because a run found nothing to do."""
    manifest = {"lstm_signal.pt": _HEX_A}
    (tmp_path / "model_checksums.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))
    mod = _load_module(tmp_path, monkeypatch)
    before = (tmp_path / "model_checksums.json").read_text()
    code = mod.resave_all()
    assert (tmp_path / "model_checksums.json").read_text() == before
    assert code == 0, "no work and no error is not a failure of the tree"


def test_unreadable_manifest_refuses_to_overwrite(tmp_path, monkeypatch):
    (tmp_path / "model_checksums.json").write_text("{ this is not json")
    (tmp_path / "good.pkl").write_bytes(b"x")
    mod = _load_module(tmp_path, monkeypatch)
    code = mod.resave_all()
    assert code == 1
    assert tmp_path.joinpath("model_checksums.json").read_text().startswith("{ this is not json"), (
        "a manifest that cannot be parsed must be preserved for a human, not overwritten"
    )


def test_manifest_merge_is_documented_in_the_help():
    """The docstring must describe the merge, or the next reader re-breaks it.

    Wording is checked because the sentence above it is the one that used to read
    "Recomputes and updates model_checksums.json" — which described the destructive
    behaviour and read like an apology for it.
    """
    doc = importlib.import_module("scripts.resave_models").__doc__ or ""
    assert "Merges the re-saved digests" in doc, "the help text must say this is a merge"
    assert "Recomputes and updates" not in doc
