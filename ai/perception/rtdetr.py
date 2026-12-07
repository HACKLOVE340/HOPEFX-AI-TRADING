# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""RT-DETR r18 (PekingU/rtdetr_r18vd) object detection, beside yolox_nano.

Apache-2.0 (card read 2026-11-30 at the pinned revision); COCO-80 classes. Loaded
with transformers' native ``RTDetrForObjectDetection`` (no repository code), from
the sha256-verified cache, local files only.

``available()`` is True only when the pinned files verify; the provider is not
added to ``providers.available_providers`` unless ``rtdetr_verdict.json`` records
a measured win over yolox_nano (``scripts/eval_detection.py``). yolox_nano stays
registered either way.

Also here: the 60-image COCO val2017 subset used to measure both, restricted to
images whose Flickr licence permits commercial use (licence ids 4 Attribution,
5 Attribution-ShareAlike, 7 no known copyright, 8 US Government work), and
``ap50``, a pooled (all-class) average precision at IoU 0.5.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from ai.hf_models.pins import HFPin, PinUnavailable, locate, register
from ai.perception.coco_eval_manifest import IMAGES as COCO_IMAGES
from ai.perception.contract import Label, PerceptionRequest, PerceptionTask

VERDICT_PATH = Path(__file__).with_name("rtdetr_verdict.json")

_R = ("PekingU/rtdetr_r18vd", "ac77a11ff0170a41b771c03264987f8ce2b0d753")  # pragma: allowlist secret
_L = ("Apache-2.0", "https://huggingface.co/PekingU/rtdetr_r18vd (card: License Apache-2.0)")
_C = ("datasets/merve/coco", "9e50abcdc1361852f34841af4939cbcd2d37c92f")  # pragma: allowlist secret
_CL = "COCO annotations CC-BY-4.0; images Flickr, commercial-use licences only (ids 4/5/7/8)"
# fmt: off
for _p in (
    HFPin("rtdetr_r18.safetensors", *_R, "model.safetensors",
          "fe87a5a30f5daf298d10794c7682a63b6107986f97d6a770ba948d89e4340093",  # pragma: allowlist secret
          80904152, *_L, "rtdetr"),
    HFPin("rtdetr_r18.config.json", *_R, "config.json",
          "8493be71f51a1c0a741f8f71ec151039227579379de7bcba047c0470d9320c3c",  # pragma: allowlist secret
          5267, *_L, "rtdetr"),
    HFPin("rtdetr_r18.preprocessor_config.json", *_R, "preprocessor_config.json",
          "ffb4b9461a1dad746be8f0f9c8330ed7743a1ba5fba4f75c232cd281b3d4c64a",  # pragma: allowlist secret
          841, *_L, "rtdetr"),
    HFPin("coco.instances_val2017", *_C, "annotations/instances_val2017.json",
          "e8c7f7908f1d7278341fae127d0da654f102f11bd7b21d8aeefa635b8c810b6f",  # pragma: allowlist secret
          19987840, "CC-BY-4.0 (COCO annotations)", "https://cocodataset.org/#termsofuse", "eval-coco"),
):
    register(_p)
# fmt: on
for _file, _iid, _lic, _sha, _size in COCO_IMAGES:
    register(HFPin(f"coco.{_iid}", *_C, _file, _sha, _size, f"{_CL} (this image: licence id {_lic})",
                   "https://cocodataset.org/#termsofuse", "eval-coco"))  # fmt: skip

_GREY_NDIM = 2
_KEYS = ("rtdetr_r18.safetensors", "rtdetr_r18.config.json", "rtdetr_r18.preprocessor_config.json")


def available() -> bool:
    try:
        for k in _KEYS:
            locate(k)
    except PinUnavailable:
        return False
    return True


_ALIASES = {"aeroplane": "airplane", "motorbike": "motorcycle", "sofa": "couch", "tvmonitor": "tv",
            "diningtable": "dining table", "pottedplant": "potted plant"}  # fmt: skip


def coco_name(name: str) -> str:
    """One vocabulary for scoring: yolox_nano writes ``dining_table``, RT-DETR's config ``diningtable``."""
    n = name.strip().lower().replace("_", " ")
    return _ALIASES.get(n, n)


def _iou(a: Sequence[float], b: Sequence[float]) -> float:
    iw = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    ih = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = iw * ih
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def ap50(gt: dict[Any, list], pred: dict[Any, list]) -> float:
    """Pooled AP at IoU 0.5: classes must match, each gt matched at most once, all-point interpolation."""
    n_gt = sum(len(v) for v in gt.values())
    dets = sorted(((s, img, c, b) for img, ps in pred.items() for c, s, b in ps), key=lambda d: -d[0])
    used: set[tuple[Any, int]] = set()
    tps = []
    for _s, img, c, b in dets:
        best, bi = 0.5, -1
        for j, (gc, gb) in enumerate(gt.get(img, [])):
            if gc == c and (img, j) not in used and (v := _iou(b, gb)) >= best:
                best, bi = v, j
        tps.append(bi >= 0)
        if bi >= 0:
            used.add((img, bi))
    if not n_gt or not tps:
        return 0.0
    tp = np.cumsum(tps)
    prec = tp / np.arange(1, len(tps) + 1)
    rec = tp / n_gt
    prec = np.maximum.accumulate(prec[::-1])[::-1]
    r_prev, ap = 0.0, 0.0
    for p, r in zip(prec, rec, strict=True):
        ap += p * (r - r_prev)
        r_prev = r
    return float(ap)


class TransformersRTDetr:
    def __init__(self) -> None:
        import torch
        from transformers import RTDetrForObjectDetection, RTDetrImageProcessor

        directory = str(locate(_KEYS[0]).parent)
        for k in _KEYS:
            locate(k)
        self.torch = torch
        self.proc = RTDetrImageProcessor.from_pretrained(directory, local_files_only=True)
        self.model = RTDetrForObjectDetection.from_pretrained(
            directory, local_files_only=True, trust_remote_code=False
        ).eval()

    def detect(self, rgb: np.ndarray, threshold: float) -> list[tuple[str, float, tuple[float, ...]]]:
        inputs = self.proc(images=rgb, return_tensors="pt")
        with self.torch.inference_mode():
            out = self.model(**inputs)
        h, w = rgb.shape[:2]
        res = self.proc.post_process_object_detection(out, target_sizes=[(h, w)], threshold=threshold)[0]
        names = self.model.config.id2label
        return [(names[int(c)], float(s), tuple(float(x) for x in b))
                for s, c, b in zip(res["scores"], res["labels"], res["boxes"], strict=True)]  # fmt: skip


class RTDetrProvider:
    name = "rtdetr_r18"
    model_id = "PekingU/rtdetr_r18vd@ac77a11f (COCO-80)"

    def __init__(self, *, model: Any = None, score_threshold: float = 0.5) -> None:
        self._model = model
        self._lock = threading.Lock()
        self.score_threshold = score_threshold

    def supports(self, task: PerceptionTask) -> bool:
        return task is PerceptionTask.OBJECT_DETECTION

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                self._model = TransformersRTDetr()
            return self._model

    def detect_array(self, rgb: np.ndarray) -> list[Label]:
        from ai.perception.providers import _clip_box  # the same clip yolox_nano uses

        h, w = rgb.shape[:2]
        out: list[Label] = []
        for c, s, b in self._load().detect(rgb, self.score_threshold):
            box = _clip_box(b, w, h)
            if s >= self.score_threshold and box is not None:
                out.append(Label(c, min(1.0, max(0.0, s)), box=box))
        return out

    def run(self, request: PerceptionRequest) -> Sequence[Label]:
        px = request.frames[0].pixels
        rgb = np.repeat(px[:, :, None], 3, 2) if px.ndim == _GREY_NDIM else px[:, :, :3]
        return self.detect_array(rgb)


def adopted() -> bool:
    try:
        return json.loads(VERDICT_PATH.read_text(encoding="utf-8")).get("adopt") is True
    except (OSError, ValueError):
        return False
