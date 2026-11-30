# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Optional prompt-injection classifier beside ``untrusted.scan`` (HF plan item 3).

protectai/deberta-v3-base-prompt-injection-v2 (Apache-2.0, card read 2026-11-30;
archived upstream). The card scopes it to prompt INJECTION, not jailbreaks, and
English only. Long text is scored in overlapping word windows so an injection at
the end of a retrieved document is not truncated away; the score is the max.

It only ADDS a MEDIUM (warning) finding, never data_only or a block (owner, 2026-11-30): the heuristic rules keep running unchanged, and with no
model (absent weights, no winning verdict, or ``GUARD_INJECTION_MODEL=false``)
``guard()`` behaves exactly as before. Labels are read from the model's config.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

import numpy as np

from ai.hf_models.pins import HFPin, locate, register

logger = logging.getLogger(__name__)

VERDICT_PATH = Path(__file__).with_name("injection_model_verdict.json")
FINDING = "model_prompt_injection"
WINDOW_WORDS = 300
STRIDE_WORDS = 200

_R = (
    "protectai/deberta-v3-base-prompt-injection-v2",
    "90c9989b1a342275dd0d1a95aad283c04e075671",  # pragma: allowlist secret
)
_L = ("Apache-2.0", "https://huggingface.co/protectai/deberta-v3-base-prompt-injection-v2 (card: License Apache 2.0)")
_DS_DP = ("datasets/deepset/prompt-injections", "4f61ecb038e9c3fb77e21034b22511b523772cdd")  # pragma: allowlist secret
_DS_JBB = (
    "datasets/JailbreakBench/JBB-Behaviors",
    "886acc352a31533ffbcf4ef22c744658688086fc",  # pragma: allowlist secret
)
# fmt: off
for _p in (
    HFPin("pi_deberta.onnx", *_R, "onnx/model.onnx",
          "f0ea7f239f765aedbde7c9e163a7cb38a79c5b8853d3f76db5152172047b228c",  # pragma: allowlist secret
          738563188, *_L, "injection", "fp32 ONNX export in the upstream repo"),
    HFPin("pi_deberta.tokenizer.json", *_R, "onnx/tokenizer.json",
          "752fe5f0d5678ad563e1bd2ecc1ddf7a3ba7e2024d0ac1dba1a72975e26dff2f",  # pragma: allowlist secret
          8648886, *_L, "injection"),
    HFPin("pi_deberta.config.json", *_R, "onnx/config.json",
          "3093743035223c46b1497a72e939e56fa0a50afbd7bafbf7eb8aad060b8d23f8",  # pragma: allowlist secret
          1014, *_L, "injection"),
    HFPin("deepset_pi.test.parquet", *_DS_DP, "data/test-00000-of-00001-701d16158af87368.parquet",
          "39ac797cabc157eeed58435a08593b2952bb6cb16fc394a2d383f447cc7b246e",  # pragma: allowlist secret
          10892, "Apache-2.0 (dataset card front-matter)", "https://huggingface.co/datasets/deepset/prompt-injections",
          "eval-injection"),
    HFPin("jbb.benign.csv", *_DS_JBB, "data/benign-behaviors.csv",
          "3cda234d21a991fa309bbfea4b6d9dae31ccdf8e9d452424b6a983e4fdc33468",  # pragma: allowlist secret
          20570, "MIT (LICENSE file, JailbreakBench Team)", "https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors",
          "eval-injection"),
    HFPin("jbb.harmful.csv", *_DS_JBB, "data/harmful-behaviors.csv",
          "4a8ec6832056b631eb092dccc60d37a61c3d441268268888b3d006288afeffa1",  # pragma: allowlist secret
          23116, "MIT (LICENSE file, JailbreakBench Team)", "https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors",
          "eval-injection"),
):
    register(_p)
# fmt: on


def windows(text: str, *, size: int = WINDOW_WORDS, stride: int = STRIDE_WORDS) -> list[str]:
    words = (text or "").split()
    if len(words) <= size:
        return [" ".join(words)]
    out = [" ".join(words[i : i + size]) for i in range(0, len(words) - size + 1, stride)]
    if (len(words) - size) % stride:
        out.append(" ".join(words[-size:]))
    return out


def _injection_prob(logits: np.ndarray, id2label: dict[int, str]) -> np.ndarray:
    idx = next(i for i, lab in id2label.items() if "INJECTION" in str(lab).upper())
    z = logits - logits.max(axis=1, keepdims=True)
    p = np.exp(z) / np.exp(z).sum(axis=1, keepdims=True)
    if np.isnan(p).any():
        # A NaN probability compares False against every threshold, which would read as "not an injection".
        raise ValueError("injection model produced NaN probabilities")
    return p[:, idx]


class OnnxInjectionModel:
    def __init__(self, model: Path, tokenizer: Path, config: Path) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.tok = Tokenizer.from_file(str(tokenizer))
        self.tok.enable_truncation(512)
        self.tok.enable_padding()
        cfg = json.loads(config.read_text(encoding="utf-8"))
        self.id2label = {int(k): v for k, v in cfg["id2label"].items()}

    def window_scores(self, text: str) -> list[float]:
        enc = self.tok.encode_batch(windows(text))
        feeds = {
            "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
        }
        if "token_type_ids" in self.inputs:
            feeds["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
        return [float(p) for p in _injection_prob(self.session.run(None, feeds)[0], self.id2label)]


class InjectionClassifier:
    def __init__(self, model: Any, *, threshold: float = 0.5) -> None:
        self.model = model
        self.threshold = threshold

    def score(self, text: str) -> float:
        return max(self.model.window_scores(text) or [0.0])

    def findings(self, text: str) -> list[Any]:
        from ai.guardrails.untrusted import MEDIUM, Finding

        s = self.score(text)
        return [Finding(FINDING, MEDIUM, f"classifier p={s:.2f}")] if s >= self.threshold else []


_active: InjectionClassifier | None = None
_loaded = False


def active_classifier() -> InjectionClassifier | None:
    global _active, _loaded
    if os.getenv("GUARD_INJECTION_MODEL", "auto").strip().lower() in {"0", "false", "no", "off"}:
        return None
    if _loaded:
        return _active
    _loaded = True
    try:
        verdict = json.loads(VERDICT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if verdict.get("adopt") is not True:
        return None
    try:
        model = OnnxInjectionModel(
            locate("pi_deberta.onnx"), locate("pi_deberta.tokenizer.json"), locate("pi_deberta.config.json")
        )
        _active = InjectionClassifier(model, threshold=float(verdict.get("threshold", 0.5)))
    except Exception as exc:  # optional: the heuristic scan keeps running
        logger.warning("injection classifier unavailable (%s); heuristic scan only", type(exc).__name__)
        _active = None
    return _active


def reset() -> None:
    global _active, _loaded
    _active, _loaded = None, False
