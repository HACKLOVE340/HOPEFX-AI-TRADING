# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Offline batch inference with per-row failure isolation (crosswalk 3.11.12).

Runs ``predict(batch) -> sequence`` over rows in fixed-size chunks. If a chunk
raises, it is retried row by row so one bad row fails alone; its error is
recorded and its output is ``None`` -- never a default value that could pass
for a prediction. Output order equals input order. Optional ``checkpoint``
callback receives each completed chunk so a long job can be resumed with
``start_at``. Not wired into live inference; it does not bypass the
staleness/drift gating in ``ml/inference_engine.py``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BatchResult:
    outputs: list[Any]
    errors: dict[int, str]
    chunks: int
    rows_processed: int

    @property
    def ok(self) -> bool:
        return not self.errors


def run_batch(
    rows: Sequence[Any],
    predict: Callable[[Sequence[Any]], Sequence[Any]],
    *,
    batch_size: int = 256,
    start_at: int = 0,
    checkpoint: Callable[[int, list[Any]], None] | None = None,
) -> BatchResult:
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    if not 0 <= start_at <= len(rows):
        raise ValueError("start_at out of range")
    outputs: list[Any] = [None] * len(rows)
    errors: dict[int, str] = {}
    chunks = 0
    for lo in range(start_at, len(rows), batch_size):
        chunk = rows[lo : lo + batch_size]
        try:
            preds = list(predict(chunk))
            if len(preds) != len(chunk):
                raise ValueError(f"predict returned {len(preds)} outputs for {len(chunk)} rows")
            outputs[lo : lo + len(chunk)] = preds
        except Exception:
            for j, row in enumerate(chunk):
                try:
                    one = list(predict([row]))
                    if len(one) != 1:
                        raise ValueError("predict returned the wrong number of outputs")
                    outputs[lo + j] = one[0]
                except Exception as exc:
                    errors[lo + j] = f"{type(exc).__name__}: {exc}"
        chunks += 1
        if checkpoint is not None:
            checkpoint(lo + len(chunk), outputs[lo : lo + len(chunk)])
    return BatchResult(outputs, errors, chunks, len(rows) - start_at)
