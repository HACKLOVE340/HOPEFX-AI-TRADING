# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Real CPU perception providers: refusal when absent, real inference when present."""

from __future__ import annotations

import importlib.util

import numpy as np
import pytest

from ai.perception import providers as P
from ai.perception import weights
from ai.perception.contract import (
    PerceptionRegistry,
    PerceptionRequest,
    PerceptionTask,
    PerceptionUnavailable,
)
from ai.vision.contract import ImageInput


def _has(mod: str) -> bool:
    return importlib.util.find_spec(mod) is not None


def _cached(name: str) -> bool:
    try:
        weights.locate(name)
        return True
    except weights.WeightsUnavailable:
        return False


def _render(text: str, size=(480, 120)) -> np.ndarray:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", size, "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 40)
    except OSError:
        font = ImageFont.load_default(size=40)
    ImageDraw.Draw(img).text((15, 35), text, fill="black", font=font)
    return np.asarray(img, dtype=np.uint8)


# ----------------------------------------------------------------- refusal paths
def test_unknown_or_missing_weights_refuse(tmp_path):
    with pytest.raises(weights.WeightsUnavailable):
        weights.locate("not-pinned.bin", tmp_path)
    with pytest.raises(weights.WeightsUnavailable, match="not in cache"):
        weights.locate("yolox_nano.onnx", tmp_path)


def test_tampered_weights_refuse(tmp_path):
    (tmp_path / "yolox_nano.onnx").write_bytes(b"not the model")
    with pytest.raises(weights.WeightsUnavailable, match="refusing to load"):
        weights.locate("yolox_nano.onnx", tmp_path)


def test_detector_refuses_without_verified_weights(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    reg = PerceptionRegistry()
    reg.register(P.YoloxOnnxProvider())
    req = PerceptionRequest(PerceptionTask.OBJECT_DETECTION, frames=(ImageInput(np.zeros((32, 32, 3), np.uint8), "t"),))
    with pytest.raises(PerceptionUnavailable):
        reg.run(req)


def test_toxicity_refuses_without_corpus(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    with pytest.raises(PerceptionUnavailable):
        P.TfidfToxicityProvider().run(PerceptionRequest(PerceptionTask.TOXICITY, text="hello"))


def test_packages_absent_means_nothing_available(monkeypatch, tmp_path):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    monkeypatch.setattr(P, "_has", lambda m: False)
    assert P.available_providers() == []
    reg = PerceptionRegistry()
    assert P.register_available(reg) == []
    with pytest.raises(PerceptionUnavailable):
        reg.run(PerceptionRequest(PerceptionTask.TOXICITY, text="x"))


def test_env_flag_disables_registration(monkeypatch):
    monkeypatch.setenv("PERCEPTION_PROVIDERS_ENABLED", "false")
    reg = PerceptionRegistry()
    assert P.register_available(reg) == []
    assert reg.provider_names() == []


def test_registration_is_idempotent(monkeypatch):
    monkeypatch.delenv("PERCEPTION_PROVIDERS_ENABLED", raising=False)
    reg = PerceptionRegistry()
    first = P.register_available(reg)
    assert P.register_available(reg) == []
    assert sorted(reg.provider_names()) == sorted(first)


@pytest.mark.parametrize(
    ("ext", "expected"),
    [
        ([True, True, True, True], "open_palm"),
        ([True, True, False, False], "victory"),
        ([True, False, False, False], "pointing_up"),
        ([False, False, False, False], "closed_fist"),
    ],
)
def test_gesture_rules(ext, expected):
    lm = np.full((21, 2), 0.5)
    lm[2:5, 1] = (0.5, 0.5, 0.5)  # thumb flat: not "thumb_up"
    for tip, pip, up in zip(P._TIPS, P._PIPS, ext, strict=True):
        lm[pip, 1] = 0.5
        lm[tip, 1] = 0.3 if up else 0.7
    assert P.classify_hand(lm) == expected


# ----------------------------------------------------------------- real models
@pytest.mark.skipif(not _has("rapidocr_onnxruntime"), reason="rapidocr-onnxruntime not installed")
def test_rapidocr_reads_rendered_text():
    reg = PerceptionRegistry()
    reg.register(P.RapidOCRProvider())
    img = ImageInput(_render("XAUUSD 2415.30"), "test")
    res = reg.run(PerceptionRequest(PerceptionTask.OCR, frames=(img,)))
    text = " ".join(lab.text or "" for lab in res.labels).replace(" ", "")
    assert "XAUUSD" in text and "2415" in text


@pytest.mark.skipif(
    not (_has("onnxruntime") and _cached("yolox_nano.onnx")), reason="onnxruntime or verified YOLOX weights absent"
)
def test_yolox_runs_and_respects_contract():
    reg = PerceptionRegistry()
    reg.register(P.YoloxOnnxProvider())
    rng = np.random.default_rng(0)
    img = ImageInput(rng.integers(0, 255, (240, 320, 3), dtype=np.uint8), "noise")
    res = reg.run(PerceptionRequest(PerceptionTask.OBJECT_DETECTION, frames=(img,)))
    for lab in res.labels:  # contract already validated boxes and confidences
        assert lab.label in P.COCO_CLASSES


@pytest.mark.skipif(
    not (_has("sklearn") and _cached("davidson_labeled_data.csv")), reason="sklearn or verified corpus absent"
)
def test_toxicity_classifier_has_measured_skill():
    prov = P.TfidfToxicityProvider()
    reg = PerceptionRegistry()
    reg.register(prov)
    clean = reg.run(PerceptionRequest(PerceptionTask.TOXICITY, text="Gold closed higher after the CPI release."))
    assert all(lab.label != "toxic" for lab in clean.labels)
    assert prov.metrics["toxic_auc"] > 0.9  # measured on the held-out 20%
    assert prov.metrics["n_test"] > 4000


@pytest.mark.skipif(
    P.mediapipe_legacy_solutions_reason() is not None,
    reason="mediapipe with the legacy solutions API is not installed",
)
def test_mediapipe_finds_no_hand_in_blank_frames():
    reg = PerceptionRegistry()
    reg.register(P.MediaPipeHandsProvider())
    frames = tuple(ImageInput(np.full((120, 160, 3), 255, np.uint8), "blank") for _ in range(3))
    res = reg.run(PerceptionRequest(PerceptionTask.GESTURE, frames=frames, fps=10.0))
    assert res.labels == ()


@pytest.mark.skipif(
    P.mediapipe_legacy_solutions_reason() is not None,
    reason="mediapipe with the legacy solutions API is not installed",
)
def test_expression_needs_consent_and_emits_no_identity():
    from ai.perception.contract import IDENTITY_FIELDS, PerceptionContractError

    reg = PerceptionRegistry()
    reg.register(P.MediaPipeFaceExpressionProvider())
    img = ImageInput(np.full((120, 160, 3), 128, np.uint8), "blank")
    with pytest.raises(PerceptionContractError):
        reg.run(PerceptionRequest(PerceptionTask.FACIAL_EXPRESSION, frames=(img,)))
    res = reg.run(
        PerceptionRequest(PerceptionTask.FACIAL_EXPRESSION, frames=(img,), consent_obtained=True, consent_reference="t")
    )
    assert all(not (IDENTITY_FIELDS & set(lab.extra)) for lab in res.labels)


# --------------------------------------------------------------------------- weights lookup
def test_default_cache_is_repo_relative_and_gitignored(monkeypatch):
    import subprocess

    from ai.perception import weights as W

    monkeypatch.delenv("HOPEFX_MODEL_CACHE", raising=False)
    d = W.cache_dir()
    assert d == W.REPO_ROOT / ".cache" / "hopefx-models"
    assert (W.REPO_ROOT / "ai" / "perception" / "weights.py").is_file()
    rc = subprocess.run(
        ["git", "check-ignore", "-q", str(d / "yolox_nano.onnx")], cwd=W.REPO_ROOT, check=False
    ).returncode
    assert rc == 0, "default weights cache must be gitignored"


def test_env_var_overrides_default(monkeypatch, tmp_path):
    from ai.perception import weights as W

    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    assert W.cache_dir() == tmp_path


def test_default_cache_file_is_located(monkeypatch, tmp_path):
    from ai.perception import weights as W

    monkeypatch.delenv("HOPEFX_MODEL_CACHE", raising=False)
    monkeypatch.setattr(W, "DEFAULT_CACHE", tmp_path)
    pin = W.PinnedArtifact("x.bin", "https://example.invalid/x", "", 3, "test")
    data = b"abc"
    import hashlib

    pin = W.PinnedArtifact("x.bin", pin.url, hashlib.sha256(data).hexdigest(), 3, "test")
    monkeypatch.setitem(W.PINS, "x.bin", pin)
    (tmp_path / "x.bin").write_bytes(data)
    assert W.locate("x.bin") == tmp_path / "x.bin"


def test_missing_weights_are_reported_not_dropped(monkeypatch, tmp_path, caplog):
    import logging

    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))  # empty cache
    monkeypatch.setattr(P, "_has", lambda _m: True)  # packages present; only weights missing
    with caplog.at_level(logging.WARNING, logger="ai.perception.providers"):
        names = [p.name for p in P.available_providers()]
    assert "yolox_onnx" not in names
    assert "tfidf_toxicity_davidson" not in names
    assert "not in cache" in P.SKIPPED["yolox_onnx"]
    assert "not in cache" in P.SKIPPED["tfidf_toxicity_davidson"]
    assert "yolox_onnx" in caplog.text


def test_every_artifact_records_licence_and_source():
    from ai.perception import weights as W

    for pin in W.PINS.values():
        assert pin.licence and pin.licence_source.startswith("https://") and len(pin.sha256) == 64
    for b in W.BUNDLED:
        assert b.licence and b.licence_source.startswith("https://") and len(b.sha256) == 64
    assert W.PINS["davidson_labeled_data.csv"].needs_review


def test_registration_skips_mediapipe_without_legacy_solutions(monkeypatch):
    """A mediapipe that is importable but lacks mp.solutions must be SKIPPED with the reason,
    not registered to fail on first use."""
    monkeypatch.setattr(P, "mediapipe_legacy_solutions_reason", lambda: "mediapipe 9.9 lacks the legacy solutions API")
    names = {type(p).__name__ for p in P.available_providers()}
    assert "MediaPipeHandsProvider" not in names
    assert "MediaPipeFaceExpressionProvider" not in names
    assert "legacy solutions" in P.SKIPPED["mediapipe_hands"]
    assert "legacy solutions" in P.SKIPPED["mediapipe_face_expression"]
