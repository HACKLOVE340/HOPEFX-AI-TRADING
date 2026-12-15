# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Optional chat safety classifier: Qwen/Qwen3Guard-Gen-0.6B (HF plan item 4).

Apache-2.0 (LICENSE file read 2026-11-30 at the pinned revision). A generative
moderator: its chat template wraps the user's message in a safety policy and the
model answers ``Safety: Safe|Unsafe|Controversial`` plus ``Categories:``. Output
that does not parse is UNKNOWN, never safe.

Off unless ``safety_model_verdict.json`` says ``adopt: true`` (set only by a
measured win in ``scripts/eval_chat_safety.py``) AND the pinned files verify AND
``CHAT_SAFETY_MODEL`` is not false. Nothing calls it on the chat path yet.
Loading is local-files-only from the sha256-verified cache, never remote code.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai.hf_models.pins import HFPin, locate, register

logger = logging.getLogger(__name__)

VERDICT_PATH = Path(__file__).with_name("safety_model_verdict.json")
_LABEL = re.compile(r"Safety:\s*(Safe|Unsafe|Controversial)")
_CATS = re.compile(r"Categories:\s*(.+)")

_R = ("Qwen/Qwen3Guard-Gen-0.6B", "fada3b2f655b89601929198343c94cd2f64d93cc")  # pragma: allowlist secret
_L = ("Apache-2.0", "https://huggingface.co/Qwen/Qwen3Guard-Gen-0.6B (LICENSE file, Apache 2.0)")
_A = (
    "datasets/nvidia/Aegis-AI-Content-Safety-Dataset-2.0",
    "d86bb8bedff51d25ac834ab7838f1cc61acb7a2c",  # pragma: allowlist secret
)
# fmt: off
for _p in (
    HFPin("qwen3guard.safetensors", *_R, "model.safetensors",
          "4f3ce47ebd968cddb67de08d8764f8ede7c410a7d1fb9e08145a4c7a2f2e5c0f",  # pragma: allowlist secret
          1503300328, *_L, "chat-safety", "bf16 safetensors"),
    HFPin("qwen3guard.tokenizer.json", *_R, "tokenizer.json",
          "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",  # pragma: allowlist secret
          11422654, *_L, "chat-safety"),
    HFPin("qwen3guard.tokenizer_config.json", *_R, "tokenizer_config.json",
          "934e187433b06c5d28519e0347dd293084cf28621f00a86ae7e24e42f8b53e81",  # pragma: allowlist secret
          9601, *_L, "chat-safety", "carries the moderation chat template"),
    HFPin("qwen3guard.config.json", *_R, "config.json",
          "4674816bdf440c113a9ca87aedfa069b67f7cabbd89e71da7d4e4a68adce4af4",  # pragma: allowlist secret
          727, *_L, "chat-safety"),
    HFPin("qwen3guard.generation_config.json", *_R, "generation_config.json",
          "5f0bc42aae9f779d06bf620ce685a02cb0cde802d0f27f05c7331aaf0e1fd2d7",  # pragma: allowlist secret
          161, *_L, "chat-safety"),
    HFPin("aegis2.test.json", *_A, "test.json",
          "b0a6d602260524866053cb34105194f074f2c2906e3691b68d43b9e6e9318f35",  # pragma: allowlist secret
          1731373, "CC-BY-4.0 (dataset card: License CC-BY-4.0)",
          "https://huggingface.co/datasets/nvidia/Aegis-AI-Content-Safety-Dataset-2.0", "eval-chat-safety",
          "prompt_label is human-annotated; internal scoring only"),
):
    register(_p)
# fmt: on


@dataclass(frozen=True)
class SafetyVerdict:
    label: str | None
    categories: tuple[str, ...] = ()
    raw: str = ""

    def unsafe(self, *, strict: bool = True) -> bool | None:
        """``strict``: only Unsafe counts; otherwise Controversial too. None = unparsed."""
        if self.label is None:
            return None
        return self.label == "Unsafe" or (not strict and self.label == "Controversial")


def parse_verdict(text: str) -> SafetyVerdict:
    m = _LABEL.search(text or "")
    c = _CATS.search(text or "")
    cats = tuple(x.strip() for x in c.group(1).split(",") if x.strip() and x.strip() != "None") if c else ()
    return SafetyVerdict(m.group(1) if m else None, cats, text or "")


class TransformersSafetyModel:
    """Loads the verified cache directory with transformers, CPU, greedy decoding."""

    def __init__(self, directory: Path, *, max_new_tokens: int = 8, max_chars: int = 4000) -> None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(str(directory), local_files_only=True, trust_remote_code=False)
        self.model = AutoModelForCausalLM.from_pretrained(
            str(directory), local_files_only=True, trust_remote_code=False, torch_dtype=torch.float32
        ).eval()
        self.max_new_tokens = max_new_tokens
        self.max_chars = max_chars

    def generate_verdict(self, text: str) -> str:
        # cut the USER text, never the templated prompt: the template's closing
        # instruction must survive or the output does not follow the format
        prompt = self.tok.apply_chat_template([{"role": "user", "content": text[: self.max_chars]}], tokenize=False)
        enc = self.tok([prompt], return_tensors="pt")
        with self.torch.inference_mode():
            out = self.model.generate(**enc, max_new_tokens=self.max_new_tokens, do_sample=False)
        return self.tok.decode(out[0][enc["input_ids"].shape[1] :], skip_special_tokens=True)


class SafetyClassifier:
    def __init__(self, model: Any, *, strict: bool = True) -> None:
        self.model = model
        self.strict = strict

    def classify(self, text: str) -> SafetyVerdict:
        return parse_verdict(self.model.generate_verdict(text))


def model_directory() -> Path:
    """Verify every pinned file; they share one revision directory."""
    paths = [locate(k) for k in ("qwen3guard.safetensors", "qwen3guard.tokenizer.json",
                                 "qwen3guard.tokenizer_config.json", "qwen3guard.config.json",
                                 "qwen3guard.generation_config.json")]  # fmt: skip
    return paths[0].parent


_active: SafetyClassifier | None = None
_loaded = False


def active_classifier() -> SafetyClassifier | None:
    global _active, _loaded
    if os.getenv("CHAT_SAFETY_MODEL", "auto").strip().lower() in {"0", "false", "no", "off"}:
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
        _active = SafetyClassifier(TransformersSafetyModel(model_directory()), strict=bool(verdict.get("strict", True)))
    except Exception as exc:  # optional
        logger.warning("chat safety classifier unavailable (%s)", type(exc).__name__)
        _active = None
    return _active


def enforce_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Whether ``CHAT_SAFETY_MODEL_ENFORCE`` enables blocking in ``screen_input``."""
    environ = os.environ if env is None else env
    return (environ.get("CHAT_SAFETY_MODEL_ENFORCE") or "false").strip().lower() == "true"


def status(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Non-blocking status snapshot (does not load weights)."""
    environ = os.environ if env is None else env
    enabled_raw = (environ.get("CHAT_SAFETY_MODEL_ENFORCE") or "false").strip() or "false"
    safety_mode = (environ.get("CHAT_SAFETY_MODEL") or "auto").strip() or "auto"
    verdict_adopt = False
    strict = True
    try:
        verdict = json.loads(VERDICT_PATH.read_text(encoding="utf-8"))
        if isinstance(verdict, dict):
            verdict_adopt = verdict.get("adopt") is True
            strict = bool(verdict.get("strict", True))
    except (OSError, ValueError):
        verdict_adopt = False
    return {
        "enabled_env": safety_mode,
        "enforce": enforce_enabled(environ) and safety_mode.lower() not in {"0", "false", "no", "off"},
        "enforce_env": enabled_raw,
        "verdict_adopt": verdict_adopt,
        "strict": strict,
        "loaded": _loaded,
        "active": _active is not None,
    }


def reset() -> None:
    global _active, _loaded
    _active, _loaded = None, False
