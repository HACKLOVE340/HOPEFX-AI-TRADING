# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Optional financial-text sentiment model (replacement for HF plan's mrm8488 pick).

The owner rejected mrm8488/distilroberta-finetuned-financial-news-sentiment-analysis
(2026-11-30) because it was fine-tuned on Financial PhraseBank (CC-BY-NC-SA).
Candidate: Shroomy/tinydistill-financial-tweets-minilm, int8 ONNX, 3 labels.
Every link of its chain was read at source on 2026-11-30 (see ``PROVENANCE``).

It scores GENERIC market sentiment of a short financial text (bullish/bearish for
whatever the text is about). The incumbent ``data_layer.sentiment.scorer`` scores
GOLD direction (rate hike = bearish gold). Those are different tasks, so even a
measured win does not wire this into the gold scorer: it stays off unless the
verdict file says ``adopt``, and nothing calls it in production.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from ai.hf_models.pins import HFPin, locate, register

logger = logging.getLogger(__name__)

VERDICT_PATH = Path(__file__).with_name("fin_sentiment_verdict.json")
DATASET_LABELS = {0: "bearish", 1: "bullish", 2: "neutral"}  # dataset card: LABEL_0 Bearish, 1 Bullish, 2 Neutral

PROVENANCE = {
    "model": "Shroomy/tinydistill-financial-tweets-minilm@0417b865 (card: license mit)",
    "base_model": "sentence-transformers/all-MiniLM-L6-v2 (Apache-2.0)",
    "teacher": "Qwen/Qwen2.5-7B-Instruct (Apache-2.0); student trained on teacher soft labels",
    "training_data": ["zeroshot/twitter-financial-news-sentiment train split (card: license mit)"],
    "excluded": "takala/financial_phrasebank (CC-BY-NC-SA-3.0) is NOT in this model's declared data",
    "caveat": "the texts are tweets (third-party content); the dataset card licence is MIT. Owner to confirm.",
}

_R = (
    "Shroomy/tinydistill-financial-tweets-minilm",
    "0417b865c303fcd3d5689570c5e0d68034265b47",  # pragma: allowlist secret
)
_L = ("MIT", "https://huggingface.co/Shroomy/tinydistill-financial-tweets-minilm (card: license mit)")
_D = (
    "datasets/zeroshot/twitter-financial-news-sentiment",
    "ccbe24de388e287beb92dd393a335c376b350ac3",  # pragma: allowlist secret
)
# fmt: off
for _p in (
    HFPin("finsent.onnx", *_R, "model.int8.onnx",
          "0e712f7f00dc940f14d30bdc5a71acd7eb66873a8d92ed125cb26cd3f95c1582",  # pragma: allowlist secret
          23043866, *_L, "fin-sentiment", "int8 ONNX export in the upstream repo"),
    HFPin("finsent.tokenizer.json", *_R, "tokenizer.json",
          "f17212c38517cfedc9306b57eeffbaf58c4976fcb42e5a87b405f36a7b9a9eb2",  # pragma: allowlist secret
          711551, *_L, "fin-sentiment"),
    HFPin("finsent.config.json", *_R, "config.json",
          "4bcef3520043b4a1cd0bf0986776de5dddba6e14a1a8b85849195f6c09d6cabd",  # pragma: allowlist secret
          968, *_L, "fin-sentiment"),
    HFPin("tfns.valid.csv", *_D, "sent_valid.csv",
          "31ea8274c98b52212daa68f2fb962811bf1913c1efe51b99765c8e2311806de6",  # pragma: allowlist secret
          217378, "MIT (dataset card)", "https://huggingface.co/datasets/zeroshot/twitter-financial-news-sentiment",
          "eval-fin-sentiment", "non-LFS; sha256 computed on first fetch 2026-11-30"),
):
    register(_p)
# fmt: on


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    p = e / e.sum(axis=1, keepdims=True)
    if np.isnan(p).any():
        raise ValueError("sentiment model produced NaN probabilities")
    return p


def label_of(probs: np.ndarray, labels: tuple[str, ...]) -> str:
    return labels[int(np.argmax(probs))]


LABEL_THRESHOLD = 0.15  # GoldSentimentScorer.score uses +/-0.15


def incumbent_label(score: float) -> str:
    """The incumbent scorer's own thresholds (``GoldSentimentScorer.score``)."""
    return "bullish" if score > LABEL_THRESHOLD else "bearish" if score < -LABEL_THRESHOLD else "neutral"


class OnnxFinSentiment:
    def __init__(self, model: Path, tokenizer: Path, config: Path) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.tok = Tokenizer.from_file(str(tokenizer))
        self.tok.enable_truncation(256)
        self.tok.enable_padding()
        cfg = json.loads(config.read_text(encoding="utf-8"))
        self.labels = tuple(cfg["id2label"][str(i)] for i in range(len(cfg["id2label"])))

    def predict(self, texts: list[str]) -> list[str]:
        enc = self.tok.encode_batch(texts)
        feeds = {
            "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
        }
        if "token_type_ids" in self.inputs:
            feeds["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
        probs = _softmax(self.session.run(None, feeds)[0])
        return [label_of(p, self.labels) for p in probs]


def load_model() -> OnnxFinSentiment:
    return OnnxFinSentiment(locate("finsent.onnx"), locate("finsent.tokenizer.json"), locate("finsent.config.json"))


_active: Any = None
_loaded = False


def active_model() -> OnnxFinSentiment | None:
    global _active, _loaded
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
        _active = load_model()
    except Exception as exc:  # optional
        logger.warning("financial sentiment model unavailable (%s)", type(exc).__name__)
    return _active


def reset() -> None:
    global _active, _loaded
    _active, _loaded = None, False
