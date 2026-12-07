# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Deterministic bag-of-words vectors shared by the few-shot and zero-shot code.

Lexical only. There is no embedding model here; a caller that has one can pass
its own ``embed`` callable to the classifiers instead.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping

_TOKEN = re.compile(r"[a-z0-9]+")

Vector = Mapping[str, float]


def tokens(text: str) -> list[str]:
    return _TOKEN.findall((text or "").lower())


def bow(text: str) -> dict[str, float]:
    """L2-normalised term-frequency vector (empty text gives an empty vector)."""
    counts = Counter(tokens(text))
    norm = math.sqrt(sum(v * v for v in counts.values()))
    if norm == 0:
        return {}
    return {k: v / norm for k, v in counts.items()}


def cosine(a: Vector, b: Vector) -> float:
    if len(a) > len(b):
        a, b = b, a
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def centroid(vectors: list[Vector]) -> dict[str, float]:
    if not vectors:
        return {}
    acc: dict[str, float] = {}
    for vec in vectors:
        for k, v in vec.items():
            acc[k] = acc.get(k, 0.0) + v
    n = float(len(vectors))
    return {k: v / n for k, v in acc.items()}
