# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One definition of the canonical JSON digest that record hashes are bound to.

Shared by ``ai.learning.outcomes`` (which writes the hashes) and
``ml.loop.datasets`` (which re-verifies them); ``ml`` may not import ``ai``,
and a second copy of this function would let the two definitions drift.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
