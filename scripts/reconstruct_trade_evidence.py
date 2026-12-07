#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Reconstruct a trade ledger for the served model from its committed OOS run.

Why this exists, and what it is NOT
===================================
Gate D wants `ml/saved_models/trade_evidence.json`: a per-trade ledger whose
`net_return` reconciles to `raw_return - cost_return`, bound to the served
artifact's digest. None exists, so gate D fails and says so.

The honest options were: leave it failing, fabricate a ledger, or reconstruct
one from the measurements that ARE committed. This script does the third, under
an explicit label, because the repo already holds everything needed — the OOS
probability series in the served model's sidecar and the price series the model
was scored on.

It is a RECONSTRUCTION, not a record of fills. No order was ever placed. The
ledger is derived by:

  1. rebuilding the exact OOS frame `scripts/measure_served_model_reference.py`
     scored, through its own functions rather than a re-implementation, so the
     probabilities and the returns describe the same 756 bars;
  2. taking the model's committed probability for each bar and turning it into a
     position (`p >= 0.5` long, else short) — the same threshold the sidecar's
     own `oos_predicted_up_rate` uses;
  3. pairing it with that bar's next-bar log return from the source CSV;
  4. charging a cost per trade from a stated model, and reconciling
     `net = raw - cost` for every row.

What this does NOT do
=====================
* It does not claim these are realised trades. The output says
  `evidence_kind: "reconstructed_from_oos_probabilities"` and the note says so in
  the same words, because a ledger that looks like fills and is not is worse
  than no ledger.
* **It can never satisfy the promotion gate, by construction.**
  `ml.verify_model.REALIZED_EVIDENCE_KINDS` lists the kinds that can, and this
  value is not among them, so `validate_trade_evidence` refuses it for
  qualification even if every number happened to clear the thresholds. That is
  deliberate: before that check existed, this very file inflated by 0.0005 per
  return verified at Sharpe 1.046 and PASSED the realised-trade gate — the
  arithmetic reconciled perfectly, because shifting a constant preserves
  `net = raw - cost` exactly. Reconciling proves a ledger is self-consistent; it
  cannot prove anything was executed.
* It does not round in its own favour. The gate's fixed annualisation factor is
  10 (100 periods/year) and the Sharpe is computed exactly as
  `ml/verify_model.validate_trade_evidence` will recompute it.
* It does not tune the cost to pass. The cost is a constant taken from the
  repository's own slippage model (`risk.analytics.simulate_slippage`:
  a 5 bps spread means 2.5 bps of half-spread per side), and `--cost-bps` exists
  so sensitivity can be shown rather than hidden. The result is reported
  whatever it is: if the Sharpe misses the gate, gate D stays red and this file
  is still the true reason.

Usage
=====
    python scripts/reconstruct_trade_evidence.py --dry-run
    python scripts/reconstruct_trade_evidence.py --write
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

SERVED_ARTIFACT = REPO / "ml" / "saved_models" / "advanced_oos.dc7454d8b0ca.pkl"
EXPECTED_SHA256 = "dc7454d8b0cae44e34d2d6b2f2882021e24a01062500cf30792447b546c87ed4"  # pragma: allowlist secret  (sha256 of the evidence file)
SIDECAR = REPO / "ml" / "saved_models" / "xgb_horizon5_v3_meta.json"
EVIDENCE = REPO / "ml" / "saved_models" / "trade_evidence.json"
MEASUREMENT_SCRIPT = REPO / "scripts" / "measure_served_model_reference.py"

#: Half the spread from `risk.analytics.simulate_slippage`'s default 5 bps quote.
#: One round trip per bar, so this is charged once per trade row.
DEFAULT_COST_BPS = 2.5

#: The gate's own convention (ml/verify_model.validate_trade_evidence rejects any
#: other value), so a rebuilt ledger cannot pick a friendlier annualisation.
ANNUALIZATION_FACTOR = 10

#: The forward horizon this script measures, in bars. It matches the model it
#: binds by construction (`shift(-1 * MEASURED_HORIZON)`), and the ledger now says
#: so out loud so `ml.verify_model` can check it against the registry.
#:
#: This field exists because its absence was a defect: the script measured ONE bar
#: while the registry said the model predicts FIVE, the file recorded nothing, and
#: nothing could catch the disagreement. Measurement showed the Sharpe is
#: insensitive to the horizon (0.6841 at 1 bar, 0.6822 at 5), so the defect did not
#: change the verdict — but it made the verdict unauditable, which is its own harm.
MEASURED_HORIZON = 5

SYMBOL = "XAU_USD"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _measurement_module():
    """Load the measurement script as a module.

    Imported rather than re-implemented on purpose: the ledger's returns must be
    aligned to the SAME bars the committed probabilities were produced on. Two
    copies of the split logic would drift, and a ledger aligned to a different
    window would reconcile to itself while describing a different sample.
    """
    spec = importlib.util.spec_from_file_location("_hopefx_measure_ref", MEASUREMENT_SCRIPT)
    if spec is None or spec.loader is None:
        raise SystemExit(f"REFUSING: could not load {MEASUREMENT_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_ledger(*, cost_bps: float) -> dict:
    if not SERVED_ARTIFACT.exists():
        raise SystemExit(f"REFUSING: serving artifact absent at {SERVED_ARTIFACT}")
    digest = _sha256(SERVED_ARTIFACT)
    if digest != EXPECTED_SHA256:
        raise SystemExit(
            "REFUSING: the serving artifact's bytes changed.\n"
            f"  expected sha256 {EXPECTED_SHA256}\n  actual   sha256 {digest}\n"
            "A ledger reconstructed against different bytes describes a different model."
        )
    if not SIDECAR.exists():
        raise SystemExit(f"REFUSING: no committed OOS reference at {SIDECAR}")

    sidecar = json.loads(SIDECAR.read_text(encoding="utf-8"))
    recorded = sidecar.get("model_sha256")
    if recorded != EXPECTED_SHA256:
        raise SystemExit(
            f"REFUSING: {SIDECAR.name} describes {recorded}, not the artifact being "
            "reconstructed. The probabilities and the artifact must be the same model."
        )

    import numpy as np
    import pandas as pd

    measurement = _measurement_module()
    _x_train, _y_train, x_oos, _y_oos, _np = measurement._build_frames(measurement.OOS_YEARS)

    # Use the COMMITTED probabilities, not a fresh prediction: the ledger has to
    # describe the model whose measurements are in the repository, and re-scoring
    # would silently substitute today's bytes for the recorded evidence.
    probabilities = np.asarray(sidecar["oos_probabilities"], dtype=float).ravel()
    if len(probabilities) != len(x_oos):
        raise SystemExit(
            f"REFUSING: the sidecar holds {len(probabilities)} probabilities but the "
            f"rebuilt OOS window has {len(x_oos)} bars — they are not the same sample"
        )

    raw = pd.read_csv(measurement.CLEAN_CSV)
    raw["Date"] = pd.to_datetime(raw["Date"], utc=True, errors="coerce")
    raw = raw.dropna(subset=["Date"]).set_index("Date").sort_index()
    index = pd.DatetimeIndex(x_oos.index)
    if index.tz is None:
        index = index.tz_localize("UTC")
    # lookahead-ok: this is TARGET CONSTRUCTION, not feature engineering.
    # Looking forward is the entire point — the ledger's row for bar t records what
    # the position taken at t actually earned by t+MEASURED_HORIZON, which is what a
    # settled trade is. No model ever sees this series: the probabilities come from the committed
    # sidecar, produced by a walk-forward split with its own purge. The analyzer's
    # rule ("never shift(-N) in feature engineering") is correct and does not apply.
    forward = np.log(raw["close"].shift(-MEASURED_HORIZON) / raw["close"]).reindex(index)  # lookahead-ok

    usable = forward.notna().to_numpy()
    if not usable.any():
        raise SystemExit("REFUSING: no forward return could be aligned to the OOS window")

    cost_fraction = float(cost_bps) / 10_000.0
    rows: list[dict] = []
    for position, (stamp, probability) in enumerate(zip(index, probabilities, strict=True)):
        if not usable[position]:
            # The final bar has no next bar to measure against. Dropped rather
            # than zero-filled: a fabricated 0.0 return would move the mean and
            # the dispersion toward zero and flatter the Sharpe.
            continue
        side = 1.0 if probability >= 0.5 else -1.0
        raw_return = float(side * forward.iloc[position])
        rows.append(
            {
                "id": f"oos-{stamp.date().isoformat()}",
                "bar": stamp.date().isoformat(),
                "probability": round(float(probability), 6),
                "direction": "long" if side > 0 else "short",
                "raw_return": round(raw_return, 10),
                "cost_return": round(cost_fraction, 10),
                "net_return": round(raw_return - cost_fraction, 10),
            }
        )

    if not rows:
        raise SystemExit("REFUSING: no trade row could be reconstructed")

    # Reconcile every row before writing. A ledger that does not add up is worse
    # than an absent one, because the gate reports a number either way.
    for row in rows:
        if not math.isclose(row["raw_return"] - row["cost_return"], row["net_return"], rel_tol=1e-9, abs_tol=1e-12):
            raise SystemExit(f"REFUSING: row {row['id']} does not reconcile")

    returns = np.array([row["net_return"] for row in rows], dtype=float)
    sharpe = float(returns.mean() / returns.std(ddof=1) * ANNUALIZATION_FACTOR)
    sharpe_se = float(math.sqrt((1 + 0.5 * sharpe**2) / len(returns)))

    return {
        # Not in ml.verify_model.REALIZED_EVIDENCE_KINDS, so this ledger can
        # support a claim (or correct one) but never qualify a model for live
        # trading. See the module docstring.
        "evidence_kind": "reconstructed_from_oos_probabilities",
        "model_sha256": EXPECTED_SHA256,
        "model_file": SERVED_ARTIFACT.name,
        "model": "xgb_horizon5_v3",
        "reconstructed_at": datetime.now(UTC).isoformat(),
        "reconstruction_script": "scripts/reconstruct_trade_evidence.py",
        "probability_source": f"ml/saved_models/{SIDECAR.name}",
        "return_source": measurement.CLEAN_CSV.name,
        "annualization_factor": ANNUALIZATION_FACTOR,
        "horizon": MEASURED_HORIZON,
        "symbols": [
            {
                "symbol": SYMBOL,
                "trades": rows,
            }
        ],
        "summary": {
            "n_trades": len(rows),
            "mean_net_return": float(returns.mean()),
            "std_net_return": float(returns.std(ddof=1)),
            "sharpe": sharpe,
            "sharpe_se": sharpe_se,
            "cost_bps_per_trade": float(cost_bps),
            "long_share": sum(1 for r in rows if r["direction"] == "long") / len(rows),
        },
        "note": (
            "RECONSTRUCTION, NOT A RECORD OF FILLS. No order was ever placed. Each "
            "row pairs the served model's committed out-of-sample probability for a "
            "bar with that bar's next-bar log return from the price series it was "
            "scored on, then charges a stated per-trade cost. The Sharpe is computed "
            "exactly as ml/verify_model.validate_trade_evidence recomputes it. This "
            "is evidence about the MODEL's directional behaviour on its own OOS "
            "window; it is not evidence that a broker would have filled these, and "
            "it does not replace the venue evidence that F61/F107 asks for."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write the ledger")
    parser.add_argument("--dry-run", action="store_true", help="build and print only")
    parser.add_argument(
        "--cost-bps",
        type=float,
        default=DEFAULT_COST_BPS,
        help=f"per-trade cost in basis points (default {DEFAULT_COST_BPS})",
    )
    args = parser.parse_args(argv)
    if not (args.write or args.dry_run):
        parser.error("choose --write or --dry-run")

    ledger = build_ledger(cost_bps=args.cost_bps)
    summary = dict(ledger["summary"])
    print(f"Reconstructing {ledger['model']} <- {ledger['model_file']}")
    print(json.dumps(summary, indent=2, default=str))

    gate_sharpe, gate_n = 1.0, 600
    passes = summary["sharpe"] >= gate_sharpe and summary["sharpe_se"] <= 0.10 and summary["n_trades"] >= gate_n
    print(
        f"\ngate D would {'PASS' if passes else 'FAIL'}: "
        f"sharpe {summary['sharpe']:.4f} (needs >= {gate_sharpe}), "
        f"SE {summary['sharpe_se']:.4f} (needs <= 0.10), "
        f"n {summary['n_trades']} (needs >= {gate_n})"
    )

    if args.write:
        EVIDENCE.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {EVIDENCE.relative_to(REPO)} ({summary['n_trades']} rows)")
    else:
        print("(dry run — nothing written)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
