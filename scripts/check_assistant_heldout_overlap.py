#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Did the fine-tune's held-out examples share documents or text with its training data?

Reads a run's ``data/train.jsonl`` and ``data/eval.jsonl`` (the files the fine-tune built and
saved on Drive), rebuilds the exact held-out subset ``make_trainer`` scored (seeded shuffle,
first 800 by default), and reports shared source files and copied text per kind. Standard
library only; reads nothing else and writes only ``--out``.

    python scripts/check_assistant_heldout_overlap.py --data RUN_DIR/data --out RUN_DIR/heldout_overlap.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _ev():
    spec = importlib.util.spec_from_file_location(
        "hopefx_assistant_eval", REPO / "ml" / "finetune" / "assistant_eval.py"
    )
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, required=True, help="the run's data folder (train.jsonl, eval.jsonl)")
    ap.add_argument("--cap", type=int, default=800, help="held-out examples the trainer scored (make_trainer eval_cap)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    ev = _ev()
    train = _read(args.data / "train.jsonl")
    heldout = ev.heldout_subset(_read(args.data / "eval.jsonl"), cap=args.cap, seed=args.seed)
    report = ev.overlap_report(train, heldout)
    report["note"] = (
        "shared_source is by design for routing (all rows from CLAUDE.md), trades (one CSV) and hf (one dataset), "
        "which are split per row; for docs and code (split per file) any shared source is a leak. near_duplicate "
        "counts held-out answers whose 13-word runs mostly occur in training answers (text repeated across files)."
    )
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
