"""Review of PR #430 (Codex, 2026-12-07): two ways the HF perception providers failed at inference.

1. RT-DETR (and Florence-2) were registered whenever `transformers` and the pinned files
   were present. Their wrappers `import torch` when they first load, and torch is installed
   separately (requirements-cpu.txt). Without torch, the registry picked RT-DETR first for
   detection and failed at the import instead of falling back to yolox_nano. It must be
   skipped with its reason instead.
2. A valid H x W x 1 frame went through `px[:, :, :3]` and reached the model with one channel.
   It must be expanded to RGB, as `providers._rgb` already does.
"""

from __future__ import annotations

import numpy as np
import pytest

from ai.perception import florence, providers, rtdetr

pytestmark = pytest.mark.unit


@pytest.fixture()
def everything_but_torch(monkeypatch):
    monkeypatch.setattr(providers, "_has", lambda m: m != "torch")
    monkeypatch.setattr(providers.weights, "locate", lambda k: k)
    for mod in (rtdetr, florence):
        monkeypatch.setattr(mod, "available", lambda: True)
        monkeypatch.setattr(mod, "adopted", lambda: True)


@pytest.mark.parametrize("name", ["rtdetr_r18", "florence2_ocr"])
def test_an_hf_provider_without_torch_is_skipped_with_the_reason(everything_but_torch, name):
    names = [p.name for p in providers.available_providers()]
    assert name not in names
    assert "torch" in providers.SKIPPED[name]


def test_with_torch_the_adopted_providers_are_still_registered(monkeypatch, everything_but_torch):
    monkeypatch.setattr(providers, "_has", lambda m: True)
    names = [p.name for p in providers.available_providers()]
    assert "rtdetr_r18" in names and "florence2_ocr" in names


def _request(task):
    from ai.perception.contract import PerceptionRequest
    from ai.vision.contract import ImageInput

    return PerceptionRequest(task, frames=(ImageInput(np.zeros((8, 9, 1), np.uint8), "t"),))


def test_rtdetr_expands_a_single_channel_frame_to_rgb():
    from ai.perception.contract import PerceptionTask

    seen = {}

    class _M:
        def detect(self, rgb, threshold):
            seen["shape"] = rgb.shape
            return []

    rtdetr.RTDetrProvider(model=_M()).run(_request(PerceptionTask.OBJECT_DETECTION))
    assert seen["shape"] == (8, 9, 3)


def test_florence_expands_a_single_channel_frame_to_rgb():
    from ai.perception.contract import PerceptionTask

    seen = {}

    class _M:
        def ocr(self, rgb):
            seen["shape"] = rgb.shape
            return ""

    florence.FlorenceOcrProvider(model=_M()).run(_request(PerceptionTask.OCR))
    assert seen["shape"] == (8, 9, 3)
