# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Optional PII span filter: fastino/gliner2-privacy-filter-PII-multi (HF plan item 9).

Card: Apache-2.0, trained on a synthetic corpus, base microsoft/mdeberta-v3-base
(MIT); read 2026-11-30 at the pinned revision. Library: ``gliner2`` 2.2.0
(Apache-2.0, PyPI), optional and not in requirements.txt.

The incumbent on memory writes, ``ai.guardrails.output.scan_output`` (credential
patterns, raises), is unchanged and keeps running. This filter would only ADD
PII redaction; it is off unless ``pii_model_verdict.json`` says ``adopt`` (set by
``scripts/eval_pii_filter.py``) and nothing calls it yet.

Remote code: ``gliner2`` builds its encoder with ``trust_remote_code=True``. That
only executes code when a config carries ``auto_map``, so ``refuse_remote_code``
rejects any pinned config that has one, and loading runs with the Hub offline.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai.hf_models.pins import HFPin, locate, register

logger = logging.getLogger(__name__)

VERDICT_PATH = Path(__file__).with_name("pii_model_verdict.json")
LABELS = ("person", "email", "phone_number", "address", "date_of_birth", "government_id", "bank_account",
          "iban", "card_number", "account_number", "ip_address", "username", "password", "api_key")  # fmt: skip


class RemoteCodeRefused(RuntimeError):
    """A pinned config would make transformers import repository code."""


_R = (
    "fastino/gliner2-privacy-filter-PII-multi",
    "1cb4166094dc58fa8d836429f060d6c95f62b495",  # pragma: allowlist secret
)
_L = ("Apache-2.0", "https://huggingface.co/fastino/gliner2-privacy-filter-PII-multi (card: license apache-2.0)")
_G = (
    "datasets/gretelai/synthetic_pii_finance_multilingual",
    "7b844d16738527a04264f50214cb426a4cea0897",  # pragma: allowlist secret
)
# fmt: off
for _p in (
    HFPin("gliner2_pii.safetensors", *_R, "model.safetensors",
          "0280f6f39f6012da50b6640bad438d9b7e763a1b0102094115d1b710c4dd79b6",  # pragma: allowlist secret
          1228421964, *_L, "pii"),
    HFPin("gliner2_pii.tokenizer.json", *_R, "tokenizer.json",
          "f6df10ec83bea993035b2dd7c39345a3d4fcf23421c2adb6cb4ffc1e6d1bc4b5",  # pragma: allowlist secret
          16020604, *_L, "pii"),
    HFPin("gliner2_pii.tokenizer_config.json", *_R, "tokenizer_config.json",
          "233beed1f1095cccfc7907cde31a8d90a0c6aa4fdfaf6493f8e55fd162e81ae6",  # pragma: allowlist secret
          711, *_L, "pii"),
    HFPin("gliner2_pii.config.json", *_R, "config.json",
          "164f17362bcf9d114067d3465e7374bfdd79ce6b605acb745de5a49dabb9595c",  # pragma: allowlist secret
          252, *_L, "pii"),
    HFPin("gliner2_pii.encoder_config.json", *_R, "encoder_config/config.json",
          "f27dd63cc43a248d2566f0b6ad7a115db353676ce0561dcbca45bac766464c1a",  # pragma: allowlist secret
          895, *_L, "pii"),
    HFPin("gretel_pii.english_test", *_G, "data/English_test-00000-of-00001.parquet",
          "c02b06d3c5b7c375525136d6f74acc52ab8fc07fa863d0aa50734910ec0ef2ad",  # pragma: allowlist secret
          2720729, "Apache-2.0 (dataset card)",
          "https://huggingface.co/datasets/gretelai/synthetic_pii_finance_multilingual", "eval-pii",
          "synthetic (Gretel Navigator); card: generator data has no usage restrictions"),
):
    register(_p)
# fmt: on


@dataclass(frozen=True)
class PiiSpan:
    label: str
    start: int
    end: int
    text: str
    confidence: float


def refuse_remote_code(directory: Path) -> None:
    for cfg in directory.rglob("*.json"):
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and "auto_map" in data:
            raise RemoteCodeRefused(f"{cfg} declares auto_map; refusing to load repository code")


class PiiFilter:
    def __init__(self, model: Any, *, threshold: float = 0.5, labels: tuple[str, ...] = LABELS) -> None:
        self.model = model
        self.threshold = threshold
        self.labels = labels

    def spans(self, text: str) -> list[PiiSpan]:
        res = self.model.extract_entities(
            text, list(self.labels), threshold=self.threshold, include_confidence=True, include_spans=True
        )
        ents = res.get("entities", res) if isinstance(res, dict) else {}
        out = [
            PiiSpan(lab, int(e["start"]), int(e["end"]), str(e.get("text", "")), float(e.get("confidence", 1.0)))
            for lab, items in ents.items()
            for e in items or []
            if isinstance(e, dict) and float(e.get("confidence", 1.0)) >= self.threshold
        ]
        return sorted(out, key=lambda s: (s.start, -s.end))

    def redact(self, text: str) -> str:
        out, pos = [], 0
        for s in self.spans(text):
            if s.start < pos:
                continue
            out += [text[pos : s.start], f"[{s.label.upper()}]"]
            pos = s.end
        return "".join(out) + text[pos:]


def load_model() -> Any:
    directory = locate("gliner2_pii.safetensors").parent
    for k in ("gliner2_pii.tokenizer.json", "gliner2_pii.tokenizer_config.json", "gliner2_pii.config.json",
              "gliner2_pii.encoder_config.json"):  # fmt: skip
        locate(k)
    refuse_remote_code(directory)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from gliner2 import GLiNER2

    return GLiNER2.from_pretrained(str(directory))


_active: PiiFilter | None = None
_loaded = False


def active_filter() -> PiiFilter | None:
    global _active, _loaded
    if os.getenv("MEMORY_PII_MODEL", "auto").strip().lower() in {"0", "false", "no", "off"}:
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
        _active = PiiFilter(load_model(), threshold=float(verdict.get("threshold", 0.5)))
    except Exception as exc:  # optional
        logger.warning("PII filter unavailable (%s)", type(exc).__name__)
        _active = None
    return _active


def reset() -> None:
    global _active, _loaded
    _active, _loaded = None, False
