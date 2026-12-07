# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Verifier-gated self-correction (crosswalk 3.4.17).

``generate(task, feedback)`` drafts an answer; ``verify(task, answer)`` returns
``(ok, feedback)``. The loop revises until the verifier passes or the attempt
budget runs out. If it runs out, the result is ``accepted=False`` and
``answer=None`` -- the last failing draft is kept in ``attempts`` for review
but is never returned as the answer. Self-assessment by the generator is not a
verifier; pass an independent check (tests, an exact recomputation, a schema).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class CorrectionResult:
    accepted: bool
    answer: str | None
    attempts: tuple[tuple[str, bool, str], ...]  # (draft, ok, feedback)


def self_correct(
    task: str,
    generate: Callable[[str, str | None], str],
    verify: Callable[[str, str], tuple[bool, str]],
    *,
    max_attempts: int = 3,
) -> CorrectionResult:
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    feedback: str | None = None
    attempts: list[tuple[str, bool, str]] = []
    for _ in range(max_attempts):
        draft = generate(task, feedback)
        ok, note = verify(task, draft)
        attempts.append((draft, bool(ok), note))
        if ok:
            return CorrectionResult(True, draft, tuple(attempts))
        feedback = note
    return CorrectionResult(False, None, tuple(attempts))
