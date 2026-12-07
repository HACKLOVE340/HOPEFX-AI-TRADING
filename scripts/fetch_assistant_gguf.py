#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Fetch the pinned Qwen3-4B GGUF and import it into Ollama for the AI Hub (HF plan item 9).

Operator command; never called by the API. Qwen/Qwen3-4B-GGUF, Q4_K_M (2.5 GB),
Apache-2.0 (LICENSE file read 2026-11-30). The download goes through
``ai.hf_models.pins`` (revision + sha256 pinned, refused below the 4 GB free floor),
then ``scripts/import_unsloth_gguf.py``'s Modelfile import. Select it with the printed
``OLLAMA_MODEL=...`` (read by ``ai/gateway/chain.py``) or AI Core's ``llm_local_model``.
The gateway's authorisation, egress and audit controls are unchanged.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.hf_models import pins

PIN_KEY = "qwen3_4b.q4_k_m.gguf"
OLLAMA_NAME = "hopefx-assistant:qwen3-4b-q4km"
pins.register(
    pins.HFPin(
        PIN_KEY,
        "Qwen/Qwen3-4B-GGUF",
        "bc640142c66e1fdd12af0bd68f40445458f3869b",  # pragma: allowlist secret
        "Qwen3-4B-Q4_K_M.gguf",
        "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5",  # pragma: allowlist secret
        2497280256,
        "Apache-2.0",
        "https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/main/LICENSE",
        "assistant-llm",
        "4-bit K-quant GGUF for Ollama; not downloaded by any test",
    )
)


def run(
    *,
    directory: Path | None = None,
    opener: Any = None,
    importer: Callable[..., Any] | None = None,
    free_bytes: Callable[[Path], int] | None = None,
) -> str:
    kw = {"opener": opener}
    if free_bytes is not None:
        kw["free_bytes"] = free_bytes
    path = pins.fetch(PIN_KEY, directory, **kw)
    if importer is None:
        from scripts.import_unsloth_gguf import import_model as importer
    importer(path, OLLAMA_NAME)
    return f"OLLAMA_MODEL={OLLAMA_NAME}"


def main() -> int:
    from scripts.fetch_hf_models import _stream

    print(run(opener=_stream))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
