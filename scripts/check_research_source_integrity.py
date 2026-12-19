#!/usr/bin/env python3
"""Verify the two user-supplied research originals remain byte-identical."""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = {
    "docs/ai/research/2026-12-17/raw/anthropic-research-deep-dive.md": "534f17ae433e6a8b895a5e582838fdedd83aea7cd516b2fd9b755ab659e12f6d",
    "docs/ai/research/2026-12-17/raw/text.txt": "c1d92519a150cccad140a0049f81e50c2e322ec9903e331251692d817817844d",
}


def mismatches(root: Path, sources: dict[str, str] = SOURCES) -> list[str]:
    """Return paths that cannot be read or no longer match their expected digest."""
    bad = []
    for name, expected in sources.items():
        try:
            digest = hashlib.sha256((root / name).read_bytes()).hexdigest()
        except OSError:
            bad.append(name)
            continue
        if digest != expected:
            bad.append(name)
    return bad


def main() -> int:
    bad = mismatches(ROOT)
    if bad:
        for name in bad:
            print(f"research source missing or changed: {name}")
        return 1
    print("research sources: byte hashes match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
