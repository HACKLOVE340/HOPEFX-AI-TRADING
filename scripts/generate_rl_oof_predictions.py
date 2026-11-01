#!/usr/bin/env python3
"""Candidate-only, chronological RL OOF predictions from persisted shared-learning bundles.

Reads the ``ml_prediction`` events (role ``oof``) of one persisted bundle from a
per-symbol SQLite experience store, keeps only the predictions whose reward window
closes before the bundle's final holdout, orders them by decision time, and writes
a JSONL file plus a manifest. The validator (``scripts/validate_rl_oof_evidence.py``)
checks the output.

What this script does NOT do:
  * It does not import TensorFlow, PyTorch or Stable-Baselines. The RL stack is not
    needed to produce the records, so a crash in that stack cannot affect this step.
  * It does not train, promote, or write any serving pointer. Output is candidate-only.

Availability: each record's ``available_at`` is its decision timestamp, the bar at
which an RL observation would first use it. The source event's own ``available_at``
is kept as ``source_available_at`` for audit, not used for gating.

Usage:
    python scripts/generate_rl_oof_predictions.py \
        --sqlite /path/to/XAU_USD.sqlite3 --tenant hopefx:XAU_USD \
        --dataset <manifest_id> --symbol XAU_USD --timeframe H1 --out out_dir
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import pandas as pd

SCHEMA_RECORD = "rl-oof-prediction-v1"
SCHEMA_MANIFEST = "rl-oof-manifest-v1"
PROMOTION_STATE = "candidate_requires_review"


class GenerationError(RuntimeError):
    """Raised instead of emitting partial or unverifiable output."""


def _ts(value: Any) -> pd.Timestamp | None:
    if value is None or value == "":
        return None
    parsed = pd.to_datetime(value, utc=True, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed


def _iso(value: pd.Timestamp) -> str:
    return value.isoformat()


def build_oof_records(
    events: Iterable[Mapping[str, Any]],
    *,
    manifest: Mapping[str, Any],
    symbol: str,
    timeframe: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Pure function: events -> chronological candidate records plus a summary.

    ``events`` items carry ``sample_id``, ``occurred_at``, ``available_at``,
    ``model_sha256``, ``fold_id`` and ``payload`` (the ``ml_prediction`` payload).
    """
    boundaries = manifest.get("split_boundaries") or {}
    final_oos_start = _ts(boundaries.get("final_oos_start"))
    if final_oos_start is None:
        raise GenerationError("manifest has no split_boundaries.final_oos_start; refusing to emit")

    skipped = {"not_oof": 0, "no_decision_timestamp": 0, "no_reward_end": 0, "reward_enters_holdout": 0}
    records: list[dict[str, Any]] = []
    for event in events:
        payload = event.get("payload") or {}
        if payload.get("role") != "oof":
            skipped["not_oof"] += 1
            continue
        probability = payload.get("probability")
        if probability is None or not math.isfinite(float(probability)) or not 0.0 <= float(probability) <= 1.0:
            # A corrupt probability is an error, not a skip: it must not disappear silently.
            raise GenerationError(f"non-finite or out-of-range probability in sample {event.get('sample_id')}")
        decision = _ts(payload.get("decision_timestamp"))
        if decision is None:
            skipped["no_decision_timestamp"] += 1
            continue
        reward_end = _ts(payload.get("reward_end_timestamp"))
        if reward_end is None:
            skipped["no_reward_end"] += 1
            continue
        if reward_end >= final_oos_start:
            skipped["reward_enters_holdout"] += 1
            continue
        if reward_end <= decision:
            raise GenerationError(f"reward window does not follow the decision in sample {event.get('sample_id')}")
        if not event.get("model_sha256"):
            raise GenerationError(f"prediction without model_sha256 in sample {event.get('sample_id')}")
        source_timestamp = _ts(event.get("occurred_at"))
        source_available_at = _ts(event.get("available_at"))
        records.append(
            {
                "schema": SCHEMA_RECORD,
                "candidate_only": True,
                "symbol": symbol,
                "timeframe": timeframe,
                "sample_id": event.get("sample_id"),
                "source_timestamp": _iso(source_timestamp) if source_timestamp is not None else None,
                "decision_timestamp": _iso(decision),
                "available_at": _iso(decision),
                "source_available_at": _iso(source_available_at) if source_available_at is not None else None,
                "reward_end_timestamp": _iso(reward_end),
                "probability": float(probability),
                "normalized_entropy": float(payload.get("normalized_entropy", float("nan"))),
                "fold_id": event.get("fold_id"),
                "model_sha256": event.get("model_sha256"),
                "training_end": payload.get("training_end"),
                "dataset_id": manifest.get("manifest_id"),
            }
        )

    records.sort(key=lambda r: (r["decision_timestamp"], r["sample_id"] or ""))
    seen: set[str] = set()
    for record in records:
        if record["decision_timestamp"] in seen:
            raise GenerationError(f"two OOF predictions share decision time {record['decision_timestamp']}")
        seen.add(record["decision_timestamp"])
    summary = {"records": len(records), "skipped": skipped, "final_oos_start": _iso(final_oos_start)}
    return records, summary


def write_outputs(
    records: Sequence[Mapping[str, Any]],
    summary: Mapping[str, Any],
    *,
    out_dir: Path,
    manifest: Mapping[str, Any],
    feature_names: Sequence[str],
    model_sha256s: Sequence[str],
    symbol: str,
    timeframe: str,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    records_path = out_dir / "rl_oof_predictions.jsonl"
    with records_path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    digest = hashlib.sha256(records_path.read_bytes()).hexdigest()
    result = {
        "schema": SCHEMA_MANIFEST,
        "candidate_only": True,
        "promotion_state": PROMOTION_STATE,
        "symbol": symbol,
        "timeframe": timeframe,
        "dataset_id": manifest.get("manifest_id"),
        "source_data_sha256": manifest.get("source_data_sha256"),
        "final_oos_start": summary["final_oos_start"],
        "records": summary["records"],
        "skipped": summary["skipped"],
        "first_decision": records[0]["decision_timestamp"] if records else None,
        "last_decision": records[-1]["decision_timestamp"] if records else None,
        "records_file": records_path.name,
        "records_sha256": digest,
        "feature_names": list(feature_names),
        "model_sha256s": sorted(set(model_sha256s)),
        "serving_pointer_written": False,
    }
    (out_dir / "rl_oof_manifest.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def load_from_sqlite(
    sqlite_path: Path, *, tenant_id: str, dataset_id: str
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """Read the manifest, every OOF event (uncapped), and the feature names. Read-only."""
    from sqlalchemy import create_engine, text

    if not sqlite_path.is_file():
        raise GenerationError(f"store not found: {sqlite_path}")
    engine = create_engine(f"sqlite:///{sqlite_path}", future=True)
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT manifest_json FROM training_dataset_manifests WHERE manifest_id = :m"),
            {"m": dataset_id},
        ).first()
        if row is None:
            raise GenerationError(f"no manifest {dataset_id} in {sqlite_path}")
        manifest = json.loads(row[0])
        events_rows = conn.execute(
            text(
                "SELECT sample_id, occurred_at, available_at, model_sha256, fold_id, payload_json "
                "FROM learning_experience_events "
                "WHERE tenant_id = :t AND dataset_id = :d AND event_type = 'ml_prediction' "
                "ORDER BY occurred_at, sample_id"
            ),
            {"t": tenant_id, "d": dataset_id},
        ).fetchall()
        feature_row = conn.execute(
            text(
                "SELECT payload_json FROM learning_experience_events "
                "WHERE tenant_id = :t AND dataset_id = :d AND event_type = 'market_observation' LIMIT 1"
            ),
            {"t": tenant_id, "d": dataset_id},
        ).first()
    engine.dispose()
    events = [
        {
            "sample_id": r[0],
            "occurred_at": r[1],
            "available_at": r[2],
            "model_sha256": r[3],
            "fold_id": r[4],
            "payload": json.loads(r[5]),
        }
        for r in events_rows
    ]
    feature_names = sorted(json.loads(feature_row[0])["features"].keys()) if feature_row else []
    return manifest, events, feature_names


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sqlite", required=True, type=Path)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--dataset", required=True, help="manifest_id of the persisted bundle")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--timeframe", default="H1")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        manifest, events, feature_names = load_from_sqlite(args.sqlite, tenant_id=args.tenant, dataset_id=args.dataset)
        records, summary = build_oof_records(events, manifest=manifest, symbol=args.symbol, timeframe=args.timeframe)
        result = write_outputs(
            records,
            summary,
            out_dir=args.out,
            manifest=manifest,
            feature_names=feature_names,
            model_sha256s=[e["model_sha256"] for e in events if e["payload"].get("role") == "oof"],
            symbol=args.symbol,
            timeframe=args.timeframe,
        )
    except GenerationError as exc:
        print(json.dumps({"status": "refused", "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps({"status": "written", "records": result["records"], "out": str(args.out)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
