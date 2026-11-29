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
  --from-capture  read decisions AND later price marks from the signal engine's
               capture store (ai.learning.decision_capture) instead of files.
  --stages     comma list from resolve,datasets,train (default resolve,datasets):
               training/evaluation/proposal only run when "train" is named.
Trainers come from ``ml.trainers`` (WP-5); with none installed, the cycle stops
after building datasets and says so.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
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
from ml.loop.datasets import DatasetError, build_direction_dataset, build_rl_dataset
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


def _canon(symbol: str) -> str:
    return str(symbol).upper().replace("_", "").replace("/", "")


def bar_source_by_symbol(specs, default_symbol: str = "XAUUSD"):
    """``--bars SYM=PATH`` (repeatable) -> a BarSource that answers each symbol from its own file.

    A plain ``PATH`` is ``default_symbol``'s bars. A decision for a symbol with no
    file gets no bars, so it stays pending: ``bars_from_series`` ignores the
    symbol it is asked for, and handing it one series labelled every symbol's
    decisions with that one market's prices.
    """
    if isinstance(specs, (str, Path)):
        specs = [specs]
    sources = {}
    for raw in specs:
        spec = str(raw)
        sym, sep, path = spec.partition("=")
        if not sep:
            sym, path = default_symbol, spec
        sources[_canon(sym)] = bars_from_series(load_bars(Path(path)))

    def source(symbol: str, start: datetime, end: datetime) -> list[Bar]:
        src = sources.get(_canon(symbol))
        return src(symbol, start, end) if src else []

    return source, sorted(sources)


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
    stages = {x.strip() for x in str(getattr(args, "stages", "resolve,datasets")).split(",") if x.strip()}
    summary: dict = {"tenant": args.tenant, "stages": sorted(stages), "proposals": [], "notes": []}
    ledger = OutcomeLedger(Path(args.outcomes))
    if getattr(args, "from_capture", False):
        from ai.learning.decision_capture import DecisionCaptureStore, run_resolve_cycle

        store = DecisionCaptureStore(Path(args.capture_db))
        if "resolve" in stages:
            summary["resolution"] = run_resolve_cycle(
                store, tenant_id=args.tenant, ledger=ledger, verifier=args.verifier
            )
    elif "resolve" in stages:
        if not args.decisions or not args.bars:
            raise SystemExit("--decisions and --bars are required without --from-capture")
        bars, symbols = bar_source_by_symbol(args.bars, getattr(args, "bars_symbol", "XAUUSD"))
        summary["bar_symbols"] = symbols
        resolver = OutcomeResolver(verifier=args.verifier, bars=bars)
        rep = resolve_all(
            resolver, ledger, (d for d in load_decisions(Path(args.decisions)) if d.tenant_id == args.tenant)
        )
        summary["resolution"] = {"resolved": len(rep.resolved), "pending": len(rep.pending), "refused": rep.refused}
    if "datasets" in stages:
        labelled = ledger.labelled(args.tenant)
        components = sorted({o.component_name for o in labelled})
        summary["datasets"] = {}
        for comp in components:
            try:
                ds = build_direction_dataset(labelled, tenant_id=args.tenant, component=comp)
                summary["datasets"][comp] = {"train": len(ds.train), "holdout": len(ds.holdout), "sha256": ds.sha256}
            except DatasetError as exc:
                summary["datasets"][comp] = {"refused": str(exc)}
        # Owner rule 2026-11-29: each symbol gets its own dataset and result.
        summary["datasets_by_symbol"] = {}
        for sym in sorted({o.symbol for o in labelled}):
            per = [o for o in labelled if o.symbol == sym]
            summary["datasets_by_symbol"][sym] = {}
            for comp in sorted({o.component_name for o in per}):
                try:
                    ds = build_direction_dataset(per, tenant_id=args.tenant, component=comp)
                    summary["datasets_by_symbol"][sym][comp] = {
                        "train": len(ds.train),
                        "holdout": len(ds.holdout),
                        "sha256": ds.sha256,
                    }
                except DatasetError as exc:
                    summary["datasets_by_symbol"][sym][comp] = {"refused": str(exc)}
    if "train" not in stages:
        summary["notes"].append("training not requested (stages exclude 'train'); nothing proposed")
        summary["notes"].append("nothing was approved or promoted: a human approver must act")
        return summary
    trainers = discover_trainers()
    if not trainers:
        summary["notes"].append("no trainers installed (ml.trainers absent): stopped after datasets")
        return summary
    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    desk = PromotionDesk(tracker=ExperimentStore(args.tracker), decision_log=Path(args.decision_log))
    # Per-consumer dataset builders this cycle knows how to schedule. Each one
    # still only PROPOSES through PromotionDesk.propose below; it never
    # approves or promotes.
    dataset_builders = {
        "ml_direction": lambda: build_direction_dataset(
            ledger.labelled(args.tenant), tenant_id=args.tenant, component=args.component
        ),
        "rl_policy": lambda: build_rl_dataset(
            ledger.labelled(args.tenant), tenant_id=args.tenant, component=args.component
        ),
    }
    for trainer in trainers:
        build_dataset = dataset_builders.get(trainer.consumer)
        if build_dataset is None:
            summary["notes"].append(f"{trainer.name}: consumer {trainer.consumer} not scheduled by this cycle yet")
            continue
        try:
            ds = build_dataset()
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
    p.add_argument("--tenant", default=os.getenv("LEARNING_CAPTURE_TENANT", "platform"))
    p.add_argument("--decisions")
    p.add_argument(
        "--bars",
        action="append",
        help="bars CSV; SYM=PATH, repeatable (plain PATH is --bars-symbol's bars)",
    )
    p.add_argument("--bars-symbol", default="XAUUSD", help="symbol of a plain --bars PATH")
    p.add_argument("--from-capture", action="store_true")
    p.add_argument(
        "--capture-db", default=os.getenv("LEARNING_CAPTURE_DB", "data/lineage/loop/captured_decisions.sqlite")
    )
    p.add_argument("--stages", default="resolve,datasets")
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
