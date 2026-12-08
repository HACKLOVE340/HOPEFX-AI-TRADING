"""Florence-2-base OCR provider beside rapidocr (owner 2026-11-30: Florence-2 for image understanding)."""

from __future__ import annotations

import inspect

import numpy as np

from ai.hf_models import pins
from ai.perception import florence


def test_pins_mit_revision_pinned_and_no_python_file():
    keys = pins.GROUPS["florence"]
    assert "florence2.safetensors" in keys
    for k in keys:
        p = pins.PINS[k]
        assert p.licence.startswith("MIT") and len(p.revision) == 40 and len(p.sha256) == 64
        assert not p.path.endswith(".py")  # the leftover auto_map points at a file we never fetch


def test_loader_uses_native_classes_without_remote_code():
    src = inspect.getsource(florence.TransformersFlorence)
    assert "Florence2ForConditionalGeneration" in src and "Florence2Processor" in src
    assert "trust_remote_code=False" in src and "local_files_only=True" in src and "set_num_threads(2)" in src


def test_ocr_text_is_normalised():
    assert florence.clean_ocr("</s><s>XAUUSD  2415.30</s>") == "XAUUSD 2415.30"


def test_provider_returns_one_full_frame_text_label():
    from ai.perception.contract import PerceptionRegistry, PerceptionRequest, PerceptionTask
    from ai.vision.contract import ImageInput

    class _M:
        def ocr(self, rgb):
            return "XAUUSD 2415.30"

    reg = PerceptionRegistry()
    reg.register(florence.FlorenceOcrProvider(model=_M()))
    req = PerceptionRequest(PerceptionTask.OCR, frames=(ImageInput(np.zeros((20, 40, 3), np.uint8), "t"),))
    res = reg.run(req)
    assert [(lab.text, lab.box) for lab in res.labels] == [("XAUUSD 2415.30", (0.0, 0.0, 40.0, 20.0))]


def test_empty_ocr_gives_no_label():
    class _M:
        def ocr(self, rgb):
            return "   "

    assert florence.FlorenceOcrProvider(model=_M()).ocr_array(np.zeros((5, 5, 3), np.uint8)) == []


def test_not_registered_without_a_measured_win(monkeypatch):
    from ai.perception import providers

    monkeypatch.setattr(florence, "available", lambda: True)
    monkeypatch.setattr(florence, "adopted", lambda: False)
    monkeypatch.setattr(providers, "_has", lambda m: True)
    assert "florence2_ocr" not in [p.name for p in providers.available_providers()]
    assert "measured win" in providers.SKIPPED["florence2_ocr"]
    monkeypatch.setattr(florence, "adopted", lambda: True)
    assert "florence2_ocr" in [p.name for p in providers.available_providers()]


def test_available_adopted_and_grey_frames(tmp_path, monkeypatch):
    from ai.perception.contract import PerceptionRequest, PerceptionTask
    from ai.vision.contract import ImageInput

    monkeypatch.setattr(florence, "locate", lambda k: k)
    assert florence.available() is True
    monkeypatch.setattr(florence, "VERDICT_PATH", tmp_path / "v.json")
    assert florence.adopted() is False
    (tmp_path / "v.json").write_text('{"adopt": true}')
    assert florence.adopted() is True
    seen = {}

    class _M:
        def ocr(self, rgb):
            seen["shape"] = rgb.shape
            return "x"

    p = florence.FlorenceOcrProvider(model=_M())
    assert p.supports(PerceptionTask.OCR) and not p.supports(PerceptionTask.OBJECT_DETECTION)
    p.run(PerceptionRequest(PerceptionTask.OCR, frames=(ImageInput(np.zeros((6, 7), np.uint8), "t"),)))
    assert seen["shape"] == (6, 7, 3)


def test_unavailable_when_a_pin_is_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("HOPEFX_MODEL_CACHE", str(tmp_path))
    assert florence.available() is False


def test_transformers_wrapper_with_fakes(monkeypatch, tmp_path):
    import sys
    import types

    seen = {}

    class _Proc:
        @staticmethod
        def from_pretrained(d, **k):
            seen["proc"] = k
            return _Proc()

        def __call__(self, text, images, return_tensors):
            seen["task"] = text
            return {"input_ids": 0}

        def batch_decode(self, ids, skip_special_tokens):
            return ["</s><s>XAUUSD 1.00</s>"]

    class _Model:
        @staticmethod
        def from_pretrained(d, **k):
            seen["model"] = k
            return _Model()

        def eval(self):
            return self

        def generate(self, **k):
            return [[1]]

    class _Ctx:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    torch = types.ModuleType("torch")
    torch.inference_mode = lambda: _Ctx()
    torch.set_num_threads = lambda n: seen.__setitem__("threads", n)
    tf = types.ModuleType("transformers")
    tf.Florence2ForConditionalGeneration, tf.Florence2Processor = _Model, _Proc
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", tf)
    monkeypatch.setattr(florence, "locate", lambda k: tmp_path / "model.safetensors")
    m = florence.TransformersFlorence()
    assert m.ocr(np.zeros((4, 4, 3), np.uint8)) == "XAUUSD 1.00"
    assert seen["task"] == "<OCR>" and seen["threads"] == 2 and seen["model"]["trust_remote_code"] is False
    assert florence.FlorenceOcrProvider()._load is not None
