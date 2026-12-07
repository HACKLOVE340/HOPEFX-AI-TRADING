# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""unitary/toxic-bert as a toxicity provider BESIDE the Davidson TF-IDF one (HF plan item 5).

Weights: the int8 ONNX port Xenova/toxic-bert (its card names base_model
unitary/toxic-bert and carries no licence field of its own). A format conversion of
an Apache-2.0 model inherits Apache-2.0: unitary/toxic-bert card front-matter
``license: apache-2.0`` (read 2026-11-30). Training data: Jigsaw Toxic Comment
Classification (Kaggle, Wikipedia talk comments) -- recorded, not re-verified here.

Jigsaw has six sigmoid heads. Mapped onto the incumbent's vocabulary:
``toxic`` = max over all six heads, ``hate`` = ``identity_hate``. It replaces the
incumbent only on a measured win (``scripts/eval_toxic_bert.py``).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import Any

import numpy as np

from ai.hf_models.pins import HFPin, PinUnavailable, locate, register
from ai.perception.contract import Label, PerceptionTask

logger = logging.getLogger(__name__)

_R = (
    "Xenova/toxic-bert",
    "65cbc2607cb7fad64f98d1e8a5a3d1f8577895fd",  # pragma: allowlist secret
)
_L = (
    "Apache-2.0 (inherited from unitary/toxic-bert; the Xenova port carries no licence field)",
    "https://huggingface.co/unitary/toxic-bert (card: license apache-2.0)",
)
# fmt: off
for _p in (
    HFPin("toxic_bert.int8.onnx", *_R, "onnx/model_int8.onnx",
          "6cb1e5e2208afa58e461f070e016bc2cdfe7278327a6df495c92e47bb563d302",  # pragma: allowlist secret
          110250454, *_L, "toxicity"),
    HFPin("toxic_bert.tokenizer.json", *_R, "tokenizer.json",
          "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",  # pragma: allowlist secret
          711396, *_L, "toxicity"),
    HFPin("toxic_bert.config.json", *_R, "config.json",
          "e2c6937717530ce48ea753182c5558c8b285a0e1dd7824759d63a81adce28447",  # pragma: allowlist secret
          986, *_L, "toxicity"),
):
    register(_p)
# fmt: on


def _sigmoid(x: np.ndarray) -> np.ndarray:
    p = 1.0 / (1.0 + np.exp(-x))
    if np.isnan(p).any():
        raise ValueError("toxicity model produced NaN probabilities")
    return p


class OnnxToxicBert:
    def __init__(self, model: Any, tokenizer: Any) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.tok = Tokenizer.from_file(str(tokenizer))
        self.tok.enable_truncation(256)
        self.tok.enable_padding()

    def probs(self, texts: list[str], batch: int = 32) -> np.ndarray:
        out = []
        for i in range(0, len(texts), batch):
            enc = self.tok.encode_batch(texts[i : i + batch])
            feeds = {
                "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
            }
            if "token_type_ids" in self.inputs:
                feeds["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
            out.append(_sigmoid(self.session.run(None, feeds)[0]))
        return np.vstack(out)


class ToxicBertProvider:
    name = "toxic_bert_onnx"
    model_id = "unitary/toxic-bert via Xenova/toxic-bert int8 ONNX @65cbc2607cb7"

    def __init__(self, model: Any, id2label: dict[int, str], *, threshold: float = 0.5) -> None:
        self.model = model
        self.idx = {v: k for k, v in id2label.items()}
        self.threshold = threshold

    def supports(self, task: PerceptionTask) -> bool:
        return task is PerceptionTask.TOXICITY

    def scores(self, texts: list[str]) -> tuple[np.ndarray, np.ndarray]:
        p = self.model.probs(texts)
        return p.max(axis=1), p[:, self.idx["identity_hate"]]

    def run(self, request: Any) -> Sequence[Label]:
        toxic, hate = self.scores([str(request.text)])
        return [
            Label(name, float(v[0]), extra={"trained_on": "jigsaw_toxic_comments"})
            for name, v in (("toxic", toxic), ("hate", hate))
            if v[0] >= self.threshold
        ]


def load_provider() -> ToxicBertProvider | None:
    """The provider if its pinned files verify, else ``None`` (logged)."""
    try:
        cfg = json.loads(locate("toxic_bert.config.json").read_text(encoding="utf-8"))
        model = OnnxToxicBert(locate("toxic_bert.int8.onnx"), locate("toxic_bert.tokenizer.json"))
    except (PinUnavailable, OSError, ValueError) as exc:
        logger.info("toxic-bert provider unavailable (%s)", exc)
        return None
    return ToxicBertProvider(model, {int(k): v for k, v in cfg["id2label"].items()})
