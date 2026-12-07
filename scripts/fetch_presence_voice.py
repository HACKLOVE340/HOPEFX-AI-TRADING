#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Download the pinned Kokoro-82M files for the presence voice and verify each sha256.

Optional and off by default (owner decision 2026-12-01). Writes to the gitignored model
cache (``HOPEFX_MODEL_CACHE`` or ``<repo>/.cache/hopefx-models``); nothing is committed.
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai import presence_voice


def _open(url: str, timeout: float, max_bytes: int) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # nosec B310 - URL from presence_voice.PINS, verified by sha256
        return resp.read(max_bytes)


def main() -> int:
    try:
        folder = presence_voice.fetch(_open)
    except Exception as exc:
        print(f"FAIL {exc}")
        return 1
    st = presence_voice.status()
    print(
        f"ok   {presence_voice.SOURCE_MODEL} ({presence_voice.LICENCE}) -> {folder}; ready={st['ready']} {st['reason']}"
    )
    return 0 if st["files"] and all(f["verified"] for f in st["files"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
