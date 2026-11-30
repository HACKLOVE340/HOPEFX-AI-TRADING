# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Florence-2-base OCR provider (owner 2026-11-30: Florence-2 for image understanding).

florence-community/Florence-2-base: the native-transformers port of Microsoft's
Florence-2-base (card: license mit, linking Microsoft's MIT LICENSE; read
2026-11-30 at the pinned revision). Loaded with the native
``Florence2ForConditionalGeneration`` / ``Florence2Processor`` classes, local
files only, ``trust_remote_code=False``. The repo's ``preprocessor_config.json``
carries a leftover ``auto_map`` to ``processing_florence2.py``; that file is not
in the repo, is never pinned or fetched, and native classes do not follow it.

Only ``<OCR>`` is measured (beside rapidocr, ``scripts/eval_florence_ocr.py``).
Captioning has no local incumbent to measure against and is not exposed. The
provider is registered only when its pins verify AND ``florence_verdict.json``
records a measured win; rapidocr stays registered either way.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from ai.hf_models.pins import HFPin, PinUnavailable, locate, register
from ai.perception.contract import Label, PerceptionRequest, PerceptionTask

VERDICT_PATH = Path(__file__).with_name("florence_verdict.json")
_R = (
    "florence-community/Florence-2-base",
    "00921df66db728a9ceb750f5eca43e5c203a2051",  # pragma: allowlist secret
)
_L = ("MIT", "https://huggingface.co/florence-community/Florence-2-base (card: license mit)")
# fmt: off
_FILES = (
    ("florence2.safetensors", "model.safetensors",
     "62f3e696da74f8869a68ddb529a9b3e14eb25b21c592cb3dea6179bf944df6a0", 463178864),  # pragma: allowlist secret
    ("florence2.config.json", "config.json",
     "2a4dfe9885d183da121f239ada734bd700ee6908b650a7a25ab32eb104fe1d7a", 2387),  # pragma: allowlist secret
    ("florence2.generation_config.json", "generation_config.json",
     "0251459c49cc358ac033b5d4b8569e61ac22bde5d76be404b97a44cfb33fb12e", 292),  # pragma: allowlist secret
    ("florence2.preprocessor_config.json", "preprocessor_config.json",
     "1396ec5a0a7adfe1c04fb777b09e8ba753be6dbb5868212ab3c3ef39d91fe031", 603),  # pragma: allowlist secret
    ("florence2.processor_config.json", "processor_config.json",
     "cd0e3bf41a39b1276503fbd273bc03b9afc70d7a15ea681a92a1b4b77f858ee6", 2264),  # pragma: allowlist secret
    ("florence2.tokenizer.json", "tokenizer.json",
     "3ad7001f773409abe6bba33eac92662611a73d72f459bda2f00d2a221dd31ce4", 3748144),  # pragma: allowlist secret
    ("florence2.tokenizer_config.json", "tokenizer_config.json",
     "cb5f80bd9afa767bb1bb798ee5f0a79eae45239b8e72506166b4218175a16723", 197922),  # pragma: allowlist secret
    ("florence2.vocab.json", "vocab.json",
     "ed19656ea1707df69134c4af35c8ceda2cc9860bf2c3495026153a133670ab5e", 798293),  # pragma: allowlist secret
    ("florence2.merges.txt", "merges.txt",
     "1ce1664773c50f3e0cc8842619a93edc4624525b728b188a9e0be33b7726adc5", 456318),  # pragma: allowlist secret
    ("florence2.added_tokens.json", "added_tokens.json",
     "1d75deda84dfa81fb6c09301f3fed00f9695059568bbb1403a6bf299cd84fc37", 22430),  # pragma: allowlist secret
    ("florence2.special_tokens_map.json", "special_tokens_map.json",
     "72ff172dc769bc1551b1b4211628ce3271643bc60379e4da45d85a9be9332c39", 146627),  # pragma: allowlist secret
)
# fmt: on
for _key, _path, _sha, _size in _FILES:
    register(HFPin(_key, *_R, _path, _sha, _size, *_L, "florence"))

_GREY_NDIM = 2
_TAGS = re.compile(r"</?s>|<pad>")


def available() -> bool:
    try:
        for k, *_ in _FILES:
            locate(k)
    except PinUnavailable:
        return False
    return True


def adopted() -> bool:
    try:
        return json.loads(VERDICT_PATH.read_text(encoding="utf-8")).get("adopt") is True
    except (OSError, ValueError):
        return False


def clean_ocr(text: str) -> str:
    return " ".join(_TAGS.sub(" ", text or "").split())


class TransformersFlorence:
    def __init__(self) -> None:
        import torch
        from transformers import Florence2ForConditionalGeneration, Florence2Processor

        torch.set_num_threads(2)  # owner, 2026-11-30: never oversubscribe the shared CPU
        for k, *_ in _FILES:
            locate(k)
        directory = str(locate("florence2.safetensors").parent)
        self.torch = torch
        self.proc = Florence2Processor.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        self.model = Florence2ForConditionalGeneration.from_pretrained(
            directory, local_files_only=True, trust_remote_code=False
        ).eval()

    def ocr(self, rgb: np.ndarray) -> str:
        from PIL import Image

        inputs = self.proc(text="<OCR>", images=Image.fromarray(rgb), return_tensors="pt")
        with self.torch.inference_mode():
            ids = self.model.generate(**inputs, max_new_tokens=128, num_beams=3, do_sample=False)
        return clean_ocr(self.proc.batch_decode(ids, skip_special_tokens=False)[0])


class FlorenceOcrProvider:
    name = "florence2_ocr"
    model_id = "florence-community/Florence-2-base@00921df6 <OCR>"

    def __init__(self, *, model: Any = None) -> None:
        self._model = model
        self._lock = threading.Lock()

    def supports(self, task: PerceptionTask) -> bool:
        return task is PerceptionTask.OCR

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                self._model = TransformersFlorence()
            return self._model

    def ocr_array(self, rgb: np.ndarray) -> list[Label]:
        text = clean_ocr(self._load().ocr(rgb))
        if not text:
            return []
        h, w = rgb.shape[:2]
        # <OCR> gives text without regions; the box is the whole frame, stated as such
        return [Label("text", 1.0, box=(0.0, 0.0, float(w), float(h)), text=text, extra={"region": "full_frame"})]

    def run(self, request: PerceptionRequest) -> Sequence[Label]:
        px = request.frames[0].pixels
        rgb = np.repeat(px[:, :, None], 3, 2) if px.ndim == _GREY_NDIM else px[:, :, :3]
        return self.ocr_array(np.ascontiguousarray(rgb))
