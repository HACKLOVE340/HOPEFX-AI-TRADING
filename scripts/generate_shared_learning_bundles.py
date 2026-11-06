#!/usr/bin/env python3
"""Build and persist shared-learning bundles from local candle CSVs.

Candidate-only. Writes per-symbol SQLite stores and a generation report. It never
writes a serving pointer and never changes a promotion state: the report always
says ``serving_model_overwrite: false`` and ``promotion_state: blocked``.

Inputs are explicit. Nothing is read from a hard-coded host path, so a run is
reproducible from the command line alone:

    python scripts/generate_shared_learning_bundles.py \\
        --input-dir /path/to/candles --timeframe D1 \\
        --stores-root /path/to/stores --out-root /path/to/bundles \\
        --symbols XAU_USD --since 2020-01-01

Each input file is ``<SYMBOL>_<TIMEFRAME>.csv`` (for example ``XAU_USD_D1.csv``)
with a ``timestamp`` or ``date`` column and lower- or upper-case
open/high/low/close columns. A symbol with no file is reported as
``missing_input``. It is not treated as a failure and it is not invented.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

REPORT_SCHEMA = "shared-learning-bundle-generation-v2"
DEFAULT_SYMBOLS = [
    "XAU_USD", "XAG_USD", "EUR_USD", "GBP_USD", "USD_JPY", "AUD_USD", "NZD_USD",
    "USD_CAD", "USD_CHF", "BTC_USD", "ETH_USD", "CL_F", "SI_F", "GC_F",
]  # fmt: skip


def _git_revision(repo: Path) -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()


def load_candles(path: Path, since: dt.date | None) -> pd.DataFrame:
    """Read one candle CSV into the column layout the bundle builder expects."""
    raw = pd.read_csv(path)
    raw.columns = [str(c).strip().lower() for c in raw.columns]
    time_col = "timestamp" if "timestamp" in raw.columns else "date" if "date" in raw.columns else None
    if time_col is None:
        raise ValueError("candle file needs a timestamp or date column")
    missing = [c for c in ("open", "high", "low", "close") if c not in raw.columns]
    if missing:
        raise ValueError(f"candle file missing columns: {missing}")
    raw["timestamp"] = pd.to_datetime(raw[time_col], utc=True, errors="raise")
    if since is not None:
        raw = raw[raw["timestamp"] >= pd.Timestamp(since, tz="UTC")]
    raw = raw.sort_values("timestamp", kind="stable").drop_duplicates("timestamp")
    if "volume" not in raw.columns:
        raw["volume"] = 0.0
    return raw[["timestamp", "open", "high", "low", "close", "volume"]].reset_index(drop=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def generate(
    *,
    input_dir: Path,
    timeframe: str,
    stores_root: Path,
    out_root: Path,
    symbols: Sequence[str],
    since: dt.date | None,
    code_revision: str,
    repo: Path,
) -> dict[str, Any]:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from ai.learning.experience_store import DurableExperienceStore
    from database.models import Base
    from ml.shared_learning import build_shared_learning_bundle_from_candles

    stores_root.mkdir(parents=True, exist_ok=True)
    out_root.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    for symbol in symbols:
        path = input_dir / f"{symbol}_{timeframe}.csv"
        if not path.is_file():
            results.append({"symbol": symbol, "status": "missing_input", "expected": path.name})
            continue
        try:
            frame = load_candles(path, since)
            candles: list[dict[str, Any]] = [
                {str(key): value for key, value in record.items()} for record in frame.to_dict("records")
            ]
            bundle = build_shared_learning_bundle_from_candles(
                candles,
                tenant_id=f"hopefx:{symbol}",
                symbol=symbol,
                timeframe=timeframe,
                code_revision=code_revision,
                artifact_dir=out_root / symbol,
                horizon_bars=1,
                min_move_atr=0.25,
                n_folds=5,
                initial_train_fraction=0.4,
                final_oos_fraction=0.2,
            )
            db = stores_root / f"{symbol}.sqlite3"
            engine = create_engine(f"sqlite:///{db}", future=True)
            Base.metadata.create_all(engine)
            store = DurableExperienceStore(
                sessionmaker(bind=engine, expire_on_commit=False), tenant_id=f"hopefx:{symbol}"
            )
            persisted = store.persist_bundle(bundle)
            results.append(
                {
                    "symbol": symbol,
                    "status": "persisted",
                    "timeframe": timeframe,
                    "source_file": path.name,
                    "source_sha256": _sha256(path),
                    "first_bar": frame["timestamp"].iloc[0].isoformat(),
                    "last_bar": frame["timestamp"].iloc[-1].isoformat(),
                    "bars": len(frame),
                    "manifest_id": bundle.manifest_id,
                    "manifest_sha256": persisted.manifest_sha256,
                    "event_count": persisted.event_count,
                    "store": str(db),
                }
            )
        except Exception as exc:  # recorded, never hidden
            results.append({"symbol": symbol, "status": "failed", "error": f"{type(exc).__name__}: {exc}"})

    return {
        "schema": REPORT_SCHEMA,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "candidate_only": True,
        "code_revision": code_revision,
        "timeframe": timeframe,
        "since": since.isoformat() if since else None,
        "input_dir": str(input_dir),
        "results": results,
        "persisted_symbols": sum(r["status"] == "persisted" for r in results),
        "missing_input_symbols": sum(r["status"] == "missing_input" for r in results),
        "failed_symbols": sum(r["status"] == "failed" for r in results),
        "serving_model_overwrite": False,
        "promotion_state": "blocked",
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--timeframe", required=True, help="for example H1 or D1; must match the file names")
    parser.add_argument("--stores-root", required=True, type=Path)
    parser.add_argument("--out-root", required=True, type=Path)
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    parser.add_argument("--since", type=dt.date.fromisoformat, default=None, help="keep bars on or after this date")
    parser.add_argument("--code-revision", default=None, help="40-hex commit; defaults to git HEAD of this repo")
    args = parser.parse_args(argv)

    repo = Path(__file__).resolve().parents[1]
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))  # run as a script: make the repo packages importable
    if not args.input_dir.is_dir():
        print(json.dumps({"status": "refused", "error": f"input dir not found: {args.input_dir}"}), file=sys.stderr)
        return 1
    revision = args.code_revision or _git_revision(repo)
    report = generate(
        input_dir=args.input_dir,
        timeframe=args.timeframe,
        stores_root=args.stores_root,
        out_root=args.out_root,
        symbols=args.symbols,
        since=args.since,
        code_revision=revision,
        repo=repo,
    )
    (args.out_root / "generation_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: report[k] for k in ("persisted_symbols", "missing_input_symbols", "failed_symbols")}))
    return 0 if report["failed_symbols"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
