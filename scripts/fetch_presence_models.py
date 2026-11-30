#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Place the presence's browser models under frontend/public/presence/ (gitignored).

* smart-turn-v3.2-cpu.onnx (BSD-2-Clause), fetched and sha256-verified through
  ``ai.perception.weights`` (the same pin the server uses).
* onnxruntime-web's wasm runtime, copied from the installed npm package, so the
  browser loads it from this host and never from a CDN (``ORT_WASM_PATH`` in
  ``frontend/src/hub/smartTurn.ts``).
"""

from __future__ import annotations

import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai.perception import weights

DEST = ROOT / "frontend" / "public" / "presence"
ORT_DIST = ROOT / "frontend" / "node_modules" / "onnxruntime-web" / "dist"
ORT_FILES = ("ort-wasm-simd-threaded.wasm", "ort-wasm-simd-threaded.mjs")
MODEL = "smart-turn-v3.2-cpu.onnx"


def _open(url: str, timeout: float, max_bytes: int) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # nosec B310 - URL from weights.PINS, sha256 verified
        return resp.read(max_bytes)


def install(*, dest: Path = DEST, ort_dist: Path = ORT_DIST) -> dict[str, str]:
    missing = [n for n in ORT_FILES if not (ort_dist / n).is_file()]
    model = weights.fetch(MODEL, opener=_open)
    if missing:
        raise FileNotFoundError(f"onnxruntime-web files missing in {ort_dist}: {missing} (run npm ci in frontend/)")
    (dest / "ort").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(model, dest / MODEL)
    for n in ORT_FILES:
        shutil.copyfile(ort_dist / n, dest / "ort" / n)
    return {"model": str(dest / MODEL), "ort": str(dest / "ort")}


if __name__ == "__main__":
    print(install())
