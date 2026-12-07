#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Download the pinned perception artifacts into the model cache and verify each sha256."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.perception import weights


def _open(url: str, timeout: float, max_bytes: int) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # nosec B310 - URL comes from weights.PINS, content verified by pinned sha256
        return resp.read(max_bytes)


def main() -> int:
    failed = 0
    for name, pin in weights.PINS.items():
        try:
            path = weights.fetch(name, opener=_open)
            print(f"ok   {name}  sha256={pin.sha256[:16]}…  licence={pin.licence}  -> {path}")
        except Exception as exc:  # report every artifact, then fail
            failed += 1
            print(f"FAIL {name}: {exc}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
