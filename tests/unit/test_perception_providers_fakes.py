"""Provider logic exercised with injected fake packages, so it runs without the
optional perception dependencies (rapidocr, onnxruntime, mediapipe). The real-model
tests live in test_perception_providers.py and skip when those are absent."""

from __future__ import annotations

import hashlib
import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest

from ai.perception import providers as P
from ai.perception import weights as W
from ai.perception.contract import PerceptionRequest, PerceptionTask, PerceptionUnavailable
from ai.vision.contract import ImageInput


def _frame(h=60, w=80):
    return ImageInput(np.full((h, w, 3), 255, np.uint8), "test")


# --------------------------------------------------------------------------- OCR
def test_rapidocr_maps_quads_to_clipped_labels(monkeypatch):
    calls = []

    class FakeRapid:
        def __call__(self, img):
            calls.append(img.shape)
            return (
                [
                    [[[1, 2], [30, 2], [30, 12], [1, 12]], "XAUUSD", 0.97],
                    [[[0, 0], [0.2, 0], [0.2, 0.2], [0, 0.2]], "tiny", 0.9],  # < 1px: dropped
                    [[[5, 5], [20, 5], [20, 15], [5, 15]], "  ", 0.8],  # blank: dropped
                    [[[5, 20], [500, 20], [500, 40], [5, 40]], "wide", 1.7],  # clipped, conf capped
                ],
                None,
            )

    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", SimpleNamespace(RapidOCR=FakeRapid))
    prov = P.RapidOCRProvider()
    assert prov.supports(PerceptionTask.OCR) and not prov.supports(PerceptionTask.TOXICITY)
    labels = prov.run(PerceptionRequest(PerceptionTask.OCR, frames=(ImageInput(np.zeros((60, 80), np.uint8), "g"),)))
    assert [lb.text for lb in labels] == ["XAUUSD", "wide"]
    assert labels[1].box[2] == 80 and labels[1].confidence == 1.0
    assert calls == [(60, 80, 3)]


def test_rapidocr_missing_package_is_unavailable(monkeypatch):
    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", None)
    with pytest.raises(PerceptionUnavailable):
        P.RapidOCRProvider()._load()


# --------------------------------------------------------------------------- detection
class _FakeSession:
    def __init__(self, path, providers):
        self.providers = providers

    def get_inputs(self):
        return [SimpleNamespace(name="images")]

    def run(self, _outs, feed):
        x = feed["images"]
        assert x.shape == (1, 3, 416, 416)
        n = 52 * 52 + 26 * 26 + 13 * 13
        out = np.zeros((n, 85), np.float32)
        # objectness*class is 0 everywhere...
        for row, cls in ((100, 5), (101, 5), (3000, 0)):  # ...except two overlapping buses and one person
            out[row, 4] = 0.9
            out[row, 5 + cls] = 0.9
            out[row, 2:4] = 1.0
        return [out[None]]


def test_yolox_decodes_nms_and_labels(monkeypatch, tmp_path):
    fake_ort = SimpleNamespace(
        InferenceSession=_FakeSession, get_available_providers=lambda: ["CPUExecutionProvider", "X"]
    )
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_ort)
    monkeypatch.setattr(P, "_has", lambda _m: True)
    monkeypatch.setattr(P.weights, "locate", lambda _n: tmp_path / "yolox_nano.onnx")
    prov = P.YoloxOnnxProvider()
    labels = prov.run(PerceptionRequest(PerceptionTask.OBJECT_DETECTION, frames=(_frame(300, 500),)))
    names = sorted(lb.label for lb in labels)
    assert names == ["bus", "person"]  # the two adjacent bus anchors merge under NMS
    assert prov._session.providers == ["CPUExecutionProvider"]
    for lb in labels:
        x1, y1, x2, y2 = lb.box
        assert 0 <= x1 < x2 <= 500 and 0 <= y1 < y2 <= 300


def test_yolox_nothing_above_threshold(monkeypatch, tmp_path):
    class Empty(_FakeSession):
        def run(self, _o, feed):
            return [np.zeros((1, 3549, 85), np.float32)]

    monkeypatch.setitem(
        sys.modules, "onnxruntime", SimpleNamespace(InferenceSession=Empty, get_available_providers=lambda: [])
    )
    monkeypatch.setattr(P, "_has", lambda _m: True)
    monkeypatch.setattr(P.weights, "locate", lambda _n: tmp_path / "w")
    assert P.YoloxOnnxProvider().run(PerceptionRequest(PerceptionTask.OBJECT_DETECTION, frames=(_frame(),))) == []


def test_yolox_unavailable_paths(monkeypatch):
    monkeypatch.setattr(P, "_has", lambda _m: False)
    with pytest.raises(PerceptionUnavailable, match="onnxruntime"):
        P.YoloxOnnxProvider()._load()
    monkeypatch.setattr(P, "_has", lambda _m: True)

    def missing(_n):
        raise W.WeightsUnavailable("yolox_nano.onnx not in cache")

    monkeypatch.setattr(P.weights, "locate", missing)
    with pytest.raises(PerceptionUnavailable, match="not in cache"):
        P.YoloxOnnxProvider()._load()


# --------------------------------------------------------------------------- mediapipe fakes
def _hand(extended):
    lm = np.full((21, 2), 0.5)
    for tip, _pip, up in zip(P._TIPS, P._PIPS, extended, strict=True):
        lm[tip, 1] = 0.3 if up else 0.7
    return SimpleNamespace(landmark=[SimpleNamespace(x=x, y=y) for x, y in lm])


def _fake_mp(monkeypatch, hand_seq=(), face=None):
    seq = list(hand_seq)

    class Hands:
        def __init__(self, **_k):
            pass

        def process(self, _img):
            h = seq.pop(0) if seq else None
            return SimpleNamespace(multi_hand_landmarks=[h] if h is not None else None)

    class FaceMesh:
        def __init__(self, **_k):
            pass

        def process(self, _img):
            return SimpleNamespace(multi_face_landmarks=[face] if face is not None else None)

    mp = types.ModuleType("mediapipe")
    mp.solutions = SimpleNamespace(hands=SimpleNamespace(Hands=Hands), face_mesh=SimpleNamespace(FaceMesh=FaceMesh))
    monkeypatch.setitem(sys.modules, "mediapipe", mp)


def test_hands_segments_gestures_over_time(monkeypatch):
    palm, fist = _hand([True] * 4), _hand([False] * 4)
    _fake_mp(monkeypatch, [palm, palm, None, fist, fist])
    prov = P.MediaPipeHandsProvider()
    assert prov.supports(PerceptionTask.GESTURE)
    req = PerceptionRequest(PerceptionTask.GESTURE, frames=tuple(_frame() for _ in range(5)), fps=10.0)
    labels = prov.run(req)
    assert [(lb.label, lb.start_s, lb.end_s) for lb in labels] == [("open_palm", 0.0, 0.2), ("closed_fist", 0.3, 0.5)]


def test_hands_without_legacy_solutions_is_unavailable(monkeypatch):
    monkeypatch.setitem(sys.modules, "mediapipe", types.ModuleType("mediapipe"))
    with pytest.raises(PerceptionUnavailable):
        P.MediaPipeHandsProvider()._load()


def _face(mouth_open=0.0, lift=0.0):
    p = np.full((468, 2), 0.5)
    p[10, 1], p[152, 1] = 0.1, 0.9  # face height 0.8
    p[13, 1], p[14, 1] = 0.6, 0.6 + mouth_open * 0.8
    p[61, 1] = p[291, 1] = 0.6 + mouth_open * 0.4 - lift * 0.8
    return SimpleNamespace(landmark=[SimpleNamespace(x=x, y=y) for x, y in p])


@pytest.mark.parametrize(("face", "want"), [(_face(0.1), "surprised"), (_face(0, 0.03), "happy"), (_face(), "neutral")])
def test_face_expression_heuristic(monkeypatch, face, want):
    _fake_mp(monkeypatch, face=face)
    req = PerceptionRequest(
        PerceptionTask.FACIAL_EXPRESSION, frames=(_frame(),), consent_obtained=True, consent_reference="t"
    )
    (lb,) = P.MediaPipeFaceExpressionProvider().run(req)
    assert lb.label == want and lb.extra["heuristic"]


def test_face_none_found_and_unavailable(monkeypatch):
    _fake_mp(monkeypatch, face=None)
    req = PerceptionRequest(
        PerceptionTask.FACIAL_EXPRESSION, frames=(_frame(),), consent_obtained=True, consent_reference="t"
    )
    prov = P.MediaPipeFaceExpressionProvider()
    assert prov.supports(PerceptionTask.FACIAL_EXPRESSION)
    assert prov.run(req) == []
    monkeypatch.setitem(sys.modules, "mediapipe", types.ModuleType("mediapipe"))
    with pytest.raises(PerceptionUnavailable):
        P.MediaPipeFaceExpressionProvider()._load()


# --------------------------------------------------------------------------- toxicity
def test_toxicity_trains_on_corpus_and_labels(monkeypatch):
    pytest.importorskip("sklearn")
    rng = np.random.default_rng(0)
    texts, cls = [], []
    for i in range(300):
        c = i % 3
        word = {0: "slurword hateful", 1: "rude insult", 2: "lovely weather"}[c]
        texts.append(f"{word} {word} filler{rng.integers(5)}")
        cls.append(c)
    monkeypatch.setattr(P.TfidfToxicityProvider, "load_corpus", staticmethod(lambda: (texts, np.asarray(cls))))
    prov = P.TfidfToxicityProvider()
    assert prov.needs_review and prov.supports(PerceptionTask.TOXICITY)
    hit = prov.run(PerceptionRequest(PerceptionTask.TOXICITY, text="slurword hateful filler1"))
    assert {lb.label for lb in hit} >= {"toxic", "hate"}
    assert all(lb.extra["licence_needs_review"] for lb in hit)
    assert prov.run(PerceptionRequest(PerceptionTask.TOXICITY, text="lovely weather filler2")) == []
    assert prov.metrics["toxic_auc"] > 0.9


def test_toxicity_corpus_missing_is_unavailable(monkeypatch, tmp_path):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    with pytest.raises(PerceptionUnavailable, match="not in cache"):
        P.TfidfToxicityProvider.load_corpus()


def test_toxicity_reads_pinned_csv(monkeypatch, tmp_path):
    data = b"count,class,tweet\n3,0,a\n3,2,b\n"
    pin = W.PINS["davidson_labeled_data.csv"]
    monkeypatch.setitem(W.PINS, pin.name, W.PinnedArtifact(pin.name, pin.url, hashlib.sha256(data).hexdigest(), 3, "t"))
    (tmp_path / pin.name).write_bytes(data)
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    texts, cls = P.TfidfToxicityProvider.load_corpus()
    assert texts == ["a", "b"] and cls.tolist() == [0, 2]


# --------------------------------------------------------------------------- registration
def test_register_available_and_kill_switch(monkeypatch, tmp_path):
    from ai.perception.contract import PerceptionRegistry

    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    monkeypatch.setattr(P, "_has", lambda m: m in {"rapidocr_onnxruntime", "mediapipe"})
    monkeypatch.setattr(P, "mediapipe_legacy_solutions_reason", lambda: None)  # pretend the legacy API exists
    reg = PerceptionRegistry()
    added = P.register_available(reg)
    assert added == ["rapidocr", "mediapipe_hands", "mediapipe_face_expression"]
    assert P.register_available(reg) == []  # idempotent
    assert P.SKIPPED["yolox_onnx"] == "onnxruntime is not installed"
    assert P.SKIPPED["tfidf_toxicity_davidson"] == "scikit-learn is not installed"
    monkeypatch.setenv("PERCEPTION_PROVIDERS_ENABLED", "false")
    assert P.register_available(PerceptionRegistry()) == []


def test_nothing_installed_is_recorded(monkeypatch):
    monkeypatch.setattr(P, "_has", lambda _m: False)
    assert P.available_providers() == []
    assert set(P.SKIPPED) == {
        "rapidocr",
        "yolox_onnx",
        "mediapipe_hands",
        "mediapipe_face_expression",
        "tfidf_toxicity_davidson",
        "rtdetr_r18",
        "florence2_ocr",
    }


def test_has_tolerates_bad_names():
    assert P._has("json")
    assert not P._has("")


# --------------------------------------------------------------------------- weights.fetch
def _pin(monkeypatch, data, sha=None):
    pin = W.PinnedArtifact(
        "f.bin", "https://example.invalid/f", sha or hashlib.sha256(data).hexdigest(), len(data), "t"
    )
    monkeypatch.setitem(W.PINS, "f.bin", pin)
    return pin


def _opener(data):
    return lambda _url, _timeout, _max: data


def test_fetch_downloads_verifies_and_reuses(monkeypatch, tmp_path):
    _pin(monkeypatch, b"payload")
    path = W.fetch("f.bin", tmp_path, opener=_opener(b"payload"))
    assert path.read_bytes() == b"payload" and not (tmp_path / ".f.bin.part").exists()
    assert W.fetch("f.bin", tmp_path, opener=lambda *_a: pytest.fail("re-downloaded")) == path


def test_fetch_discards_hash_mismatch(monkeypatch, tmp_path):
    _pin(monkeypatch, b"payload", sha="0" * 64)
    with pytest.raises(W.WeightsUnavailable, match="discarded"):
        W.fetch("f.bin", tmp_path, opener=_opener(b"payload"))
    assert list(tmp_path.iterdir()) == []


def test_fetch_without_a_downloader_refuses_instead_of_reaching_the_network(tmp_path):
    with pytest.raises(W.WeightsUnavailable, match="no downloader"):
        W.fetch("yolox_nano.onnx", tmp_path)


def test_unpinned_and_tampered_are_refused(monkeypatch, tmp_path):
    with pytest.raises(W.WeightsUnavailable, match="not a pinned"):
        W.locate("nope")
    with pytest.raises(W.WeightsUnavailable, match="not a pinned"):
        W.fetch("nope")
    _pin(monkeypatch, b"payload")
    (tmp_path / "f.bin").write_bytes(b"tampered")
    with pytest.raises(W.WeightsUnavailable, match="refusing"):
        W.locate("f.bin", tmp_path)


# --------------------------------------------------------------------------- YOLOX decode
def test_yolox_drops_predictions_with_non_finite_box_size():
    """exp() of a huge log-size is inf; that must not become a full-frame detection."""
    prov = P.YoloxOnnxProvider()
    s = prov.input_size
    n = sum((s // st) ** 2 for st in (8, 16, 32))
    out = np.zeros((n, 85), np.float32)
    out[:, 4] = 0.0  # objectness 0 everywhere: below any threshold
    out[10, :2], out[10, 2:4], out[10, 4], out[10, 5] = (5.0, 5.0), (np.log(3.0), np.log(3.0)), 1.0, 1.0
    out[20, :2], out[20, 2:4], out[20, 4], out[20, 5] = (5.0, 5.0), (1000.0, 1000.0), 1.0, 1.0  # exp -> inf

    class FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name="images")]

        def run(self, _outputs, _feed):
            return [out[None]]

    prov._session = FakeSession()
    res = prov.run(PerceptionRequest(PerceptionTask.OBJECT_DETECTION, frames=(_frame(s, s),)))
    assert len(res) == 1


def test_fetch_says_why_a_cached_artifact_was_rejected(tmp_path, caplog, monkeypatch):
    name = "yolox_nano.onnx"
    (tmp_path / name).write_bytes(b"corrupt")

    def offline(*_a):
        raise OSError("offline")

    with caplog.at_level("INFO", logger="ai.perception.weights"), pytest.raises(OSError):
        W.fetch(name, tmp_path, opener=offline)
    assert any(
        "not usable from cache" in r.getMessage() and "refusing to load" in r.getMessage() for r in caplog.records
    )
