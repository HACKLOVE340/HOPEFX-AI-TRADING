# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Declarative illustrative scenes, shared by Python 3.12 and 3.13 workers.

This initial contract deliberately makes no claim to validate recorded market
data. Its output is always labelled illustrative, never performance evidence.
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from dataclasses import dataclass
from typing import Any

MAX_REQUEST_BYTES = 8192
#: The published bounds of the contract. Named rather than inlined so a reader
#: sees the limit itself, and so the supervisor enforces the same numbers
#: instead of a second copy of them.
MAX_TITLE_CHARS = 160
MAX_UNIT_CHARS = 24
MIN_VALUES = 2
MAX_VALUES = 120
MAX_MAGNITUDE = 1e9
ALLOWED_DURATIONS_S = (5, 10)
FIELDS = frozenset({"template", "title", "values", "unit", "duration_s"})


def _text(value: Any, limit: int) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= limit
        and not any(unicodedata.category(c).startswith("C") for c in value)
    )


@dataclass(frozen=True)
class SceneRequest:
    template: str
    title: str
    values: tuple[float, ...]
    unit: str
    duration_s: int = 5

    def __post_init__(self) -> None:
        if self.template not in ("line", "risk"):
            raise ValueError("unsupported animation template")
        if not _text(self.title, MAX_TITLE_CHARS) or not _text(self.unit, MAX_UNIT_CHARS):
            raise ValueError("title and unit must be bounded printable text")
        if type(self.duration_s) is not int or self.duration_s not in ALLOWED_DURATIONS_S:
            raise ValueError("duration_s must be 5 or 10")
        if not isinstance(self.values, (list, tuple)) or not MIN_VALUES <= len(self.values) <= MAX_VALUES:
            raise ValueError("values must contain 2 to 120 finite numbers")
        if any(type(v) not in (int, float) or abs(v) > MAX_MAGNITUDE or not math.isfinite(v) for v in self.values):
            raise ValueError("values must be finite numbers within the magnitude ceiling")
        if self.template == "risk" and len(self.values) != MIN_VALUES:
            raise ValueError("risk scenes require before and after values")
        object.__setattr__(self, "values", tuple(float(v) for v in self.values))

    @classmethod
    def parse(cls, payload: Any) -> SceneRequest:
        if not isinstance(payload, dict) or set(payload) - FIELDS:
            raise ValueError("scene must be an object containing only declared fields")
        if not {"template", "title", "values", "unit"} <= set(payload):
            raise ValueError("scene is missing required fields")
        return cls(**payload)

    @classmethod
    def from_json(cls, raw: bytes) -> SceneRequest:
        if len(raw) > MAX_REQUEST_BYTES:
            raise ValueError("scene exceeds request byte limit")

        def pairs(items):
            out = {}
            for key, value in items:
                if key in out:
                    raise ValueError("duplicate scene key")
                out[key] = value
            return out

        return cls.parse(json.loads(raw, object_pairs_hook=pairs))

    def input_dict(self) -> dict[str, Any]:
        return {
            "template": self.template,
            "title": self.title,
            "values": list(self.values),
            "unit": self.unit,
            "duration_s": self.duration_s,
        }

    def as_dict(self) -> dict[str, Any]:
        return {**self.input_dict(), "data_origin": "illustrative", "performance_evidence": False}

    def digest(self) -> str:
        raw = json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(raw.encode()).hexdigest()
