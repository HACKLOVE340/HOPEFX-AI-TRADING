#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One learning-loop cycle: resolve -> datasets -> train -> evaluate -> PROPOSE.

Scheduled-runnable and idempotent. It never approves, promotes or activates:
promotion needs a human approver distinct from the proposer
(``ml.loop.promotion.PromotionDesk.approve`` then ``promote``).

Inputs:
  --decisions  JSONL of stored decisions (fields of ai.learning.outcomes.StoredDecision;
               ``horizon_s`` in seconds, ISO ``decided_at``)
  --bars       CSV with a timestamp column (timestamp/date/time) and ``close``
Trainers come from ``ml.trainers`` (WP-5); with none installed, the cycle stops
after building datasets and says so.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.learning.outcomes import (
    Bar,
    OutcomeLedger,
    OutcomeResolver,
    StoredDecision,
    bars_from_series,
    resolve_all,
)
from ml.experiment_tracker import DEFAULT_STORE_PATH, ExperimentStore
from ml.loop.datasets import DatasetError, build_direction_dataset
from ml.loop.interfaces import discover_trainers
from ml.loop.promotion import PromotionDesk, evaluate_challenger

UTC = timezone.utc


def _ts(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def load_bars(path: Path) -> list[Bar]:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        cols = {c.lower(): c for c in reader.fieldnames or []}
        tcol = next((cols[c] for c in ("timestamp", "date", "time", "datetime") if c in cols), None)
        ccol = cols.get("close")
        if tcol is None or ccol is None:
            raise SystemExit(f"{path}: need a timestamp/date column and a close column")
        return [Bar(_ts(r[tcol]), float(r[ccol])) for r in reader if r.get(ccol)]


def load_decisions(path: Path) -> list[StoredDecision]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        d["decided_at"] = _ts(d["decided_at"])
        d["horizon"] = timedelta(seconds=float(d.pop("horizon_s")))
        out.append(StoredDecision(**d))
    return out


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True, timeout=10
        ).stdout.strip()
    except Exception:
        return "0000000"


def run_cycle(args: argparse.Namespace) -> dict:
    summary: dict = {"tenant": args.tenant, "proposals": [], "notes": []}
    resolver = OutcomeResolver(verifier=args.verifier, bars=bars_from_series(load_bars(Path(args.bars))))
    ledger = OutcomeLedger(Path(args.outcomes))
    rep = resolve_all(resolver, ledger, (d for d in load_decisions(Path(args.decisions)) if d.tenant_id == args.tenant))
    summary["resolution"] = {"resolved": len(rep.resolved), "pending": len(rep.pending), "refused": rep.refused}
    trainers = discover_trainers()
    if not trainers:
        summary["notes"].append("no trainers installed (ml.trainers absent): stopped after resolution")
        return summary
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    desk = PromotionDesk(tracker=ExperimentStore(args.tracker), decision_log=Path(args.decision_log))
    for trainer in trainers:
        if trainer.consumer != "ml_direction":
            summary["notes"].append(f"{trainer.name}: consumer {trainer.consumer} not scheduled by this cycle yet")
            continue
        try:
            ds = build_direction_dataset(ledger.labelled(args.tenant), tenant_id=args.tenant, component=args.component)
        except DatasetError as exc:
            summary["notes"].append(f"{trainer.name}: dataset refused: {exc}")
            continue
        cand = trainer.fit(ds, workdir=workdir, seed=args.seed)
        ev = evaluate_challenger(cand.predict, None, ds, margin=args.margin)
        prop = desk.propose(
            component=args.component,
            candidate=cand,
            evaluation=ev,
            dataset=ds,
            proposer=args.proposer,
            git_commit=_git_commit(),
        )
        summary["proposals"].append({"proposal_id": prop.proposal_id, "won": ev.won, "reasons": list(ev.reasons)})
    summary["notes"].append("nothing was approved or promoted: a human approver must act")
    return summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tenant", required=True)
    p.add_argument("--decisions", required=True)
    p.add_argument("--bars", required=True)
    p.add_argument("--component", default="direction")
    p.add_argument("--verifier", default="outcome-resolver")
    p.add_argument("--proposer", default="learning-cycle")
    p.add_argument("--outcomes", default="data/lineage/loop/outcomes.jsonl")
    p.add_argument("--tracker", default=str(DEFAULT_STORE_PATH))
    p.add_argument("--decision-log", default="data/lineage/loop/decisions.jsonl")
    p.add_argument("--workdir", default="data/lineage/loop/candidates")
    p.add_argument("--margin", type=float, default=0.01)
    p.add_argument("--seed", type=int, default=7)
    print(json.dumps(run_cycle(p.parse_args(argv)), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
