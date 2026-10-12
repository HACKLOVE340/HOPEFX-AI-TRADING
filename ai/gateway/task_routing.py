# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Conservative, observable role choice for operator-selected auto generations.

This chooses an existing gateway role, never a provider or a credential. The
gateway retains the actual model chain, spending limits and refusal controls.
Unrecognised or trading-related prompts stay on the reasoning path.
"""

from __future__ import annotations

import re

_ROUTINE = re.compile(
    r"^(?:please\s+)?(?:rephrase|rewrite|format|translate|shorten|correct\s+grammar)\b",
    re.I,
)
_CONSEQUENTIAL = re.compile(
    r"\b(?:trade|trading|order|broker|capital|position|exposure|risk|signal|strategy|"
    r"portfolio|account|execute)\b",
    re.I,
)


def select_generation_role(role: str, prompt: str) -> str:
    if role in {"reasoning", "fast", "vision"}:
        return role
    if role != "auto":
        raise ValueError("unknown generation role")
    routine = _ROUTINE.search(prompt.strip()) and not _CONSEQUENTIAL.search(prompt)
    return "fast" if routine else "reasoning"


__all__ = ["select_generation_role"]
