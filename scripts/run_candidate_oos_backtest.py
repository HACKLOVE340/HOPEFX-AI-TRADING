#!/usr/bin/env python3
"""Simulate a fresh candidate over its recorded OOS period.

This is research-only: it uses historical OHLCV, a fixed five-bar hold, a
probability threshold, and an explicitly supplied slippage assumption. It
never changes the model registry and does not create account evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("candidate_oos_backtest")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--meta", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--confidence", type=float, default=0.55)
    parser.add_argument("--slippage-bps-per-side", type=float, default=2.2416666667)
    parser.add_argument("--unit-value-usd", type=float, default=1.0)
    parser.add_argument("--initial-balance", type=float, default=100000.0)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    meta = json.loads(args.meta.read_text(encoding="utf-8"))
    oos_meta = meta.get("oos", meta)
    oos_period = oos_meta.get("period", "2024-10-29/2026-10-25")
    oos_start, oos_end = [pd.Timestamp(value, tz="UTC") for value in oos_period.split("/")]
    model = joblib.load(args.model)  # nosec B301 - explicitly supplied local research artifact
    raw = pd.read_csv(args.data, parse_dates=["timestamp_utc"])
    raw["timestamp_utc"] = pd.to_datetime(raw["timestamp_utc"], utc=True)
    raw = raw.set_index("timestamp_utc").sort_index()
    raw = raw[["open", "high", "low", "close", "volume"]].astype(float)

    from ml.features_extended import build_extended_features

    X, _ = build_extended_features(
        raw,
        horizon=5,
        use_filtered_target=False,
        min_move_atr=0.0,
        smoke=False,
        drop_unlabelled=False,
    )
    expected = list(getattr(model, "feature_names_in_", X.columns))
    missing = [col for col in expected if col not in X.columns]
    for col in missing:
        X[col] = 0.0
    X = X[expected].replace([np.inf, -np.inf], np.nan).fillna(0.0)
    probabilities = model.predict_proba(X)[:, 1]
    signals = pd.Series(0, index=X.index, dtype=int)
    signals.loc[probabilities >= args.confidence] = 1
    signals.loc[probabilities <= (1.0 - args.confidence)] = -1

    raw_positions = {timestamp: index for index, timestamp in enumerate(raw.index)}
    trades: list[dict] = []
    for timestamp in X.index:
        if timestamp < oos_start or timestamp > oos_end:
            continue
        index = raw_positions.get(timestamp)
        if index is None or index + 5 >= len(raw):
            continue
        direction = int(signals.loc[timestamp])
        if direction == 0:
            continue
        entry_row = raw.iloc[index + 1]
        exit_row = raw.iloc[index + 5]
        entry_price = float(entry_row["open"])
        exit_price = float(exit_row["close"])
        notional = entry_price * args.unit_value_usd
        gross = (exit_price - entry_price) * direction * args.unit_value_usd
        cost = (entry_price + exit_price) * args.unit_value_usd * (args.slippage_bps_per_side / 10000.0)
        net = gross - cost
        trades.append(
            {
                "signal_timestamp_utc": timestamp.isoformat(),
                "entry_timestamp_utc": raw.index[index + 1].isoformat(),
                "exit_timestamp_utc": raw.index[index + 5].isoformat(),
                "side": "BUY" if direction == 1 else "SELL",
                "prob_up": float(probabilities[X.index.get_loc(timestamp)]),
                "entry_price": entry_price,
                "exit_price": exit_price,
                "gross_pnl_usd": gross,
                "slippage_cost_usd": cost,
                "net_pnl_usd": net,
                "return_on_notional": net / notional if notional else 0.0,
            }
        )

    trade_df = pd.DataFrame(trades)
    if trade_df.empty:
        raise SystemExit("No OOS trades generated at the selected confidence threshold")
    trade_df["exit_timestamp_utc"] = pd.to_datetime(trade_df["exit_timestamp_utc"], utc=True)
    _numeric_cols = ["net_pnl_usd", "gross_pnl_usd", "slippage_cost_usd", "return_on_notional"]
    _numeric = trade_df[_numeric_cols].apply(pd.to_numeric, errors="coerce")
    if _numeric.isna().any().any():
        raise SystemExit(
            "OOS trade rows carry missing or non-numeric P&L figures; "
            "refusing to summarise them into report metrics"
        )
    trade_df[_numeric_cols] = _numeric
    trade_df = trade_df.sort_values("exit_timestamp_utc").reset_index(drop=True)
    trade_df["equity_usd"] = args.initial_balance + trade_df["net_pnl_usd"].cumsum()  # intentional: NaN-gated
    trade_df["peak_equity_usd"] = trade_df["equity_usd"].cummax()
    trade_df["drawdown_usd"] = trade_df["equity_usd"] - trade_df["peak_equity_usd"]
    trade_df["drawdown_pct"] = trade_df["drawdown_usd"] / trade_df["peak_equity_usd"] * 100.0

    pnls = trade_df["net_pnl_usd"].to_numpy(dtype=float)
    returns = trade_df["return_on_notional"].to_numpy(dtype=float)
    sharpe = (
        float(np.mean(returns) / np.std(returns, ddof=1) * np.sqrt(252 / 5))  # intentional: NaN-gated
        if len(returns) > 1 and np.std(returns, ddof=1)
        else 0.0
    )
    metrics = {
        "schema_version": 1,
        "simulation_only": True,
        "model_path": str(args.model),
        "model_sha256": hashlib.sha256(args.model.read_bytes()).hexdigest(),
        "data_path": str(args.data),
        "data_sha256": hashlib.sha256(args.data.read_bytes()).hexdigest(),
        "oos_period": f"{oos_start.date().isoformat()}/{oos_end.date().isoformat()}",
        "confidence_threshold": args.confidence,
        "hold_bars": 5,
        "unit_value_usd": args.unit_value_usd,
        "initial_balance_usd": args.initial_balance,
        "slippage_bps_per_side": args.slippage_bps_per_side,
        "slippage_source": "review-only sample statistics; not account evidence",
        "trades": int(len(trade_df)),
        "wins": int((pnls > 0).sum()),  # intentional: NaN-gated
        "win_rate": float((pnls > 0).mean()),  # intentional: NaN-gated
        "gross_pnl_usd": float(trade_df["gross_pnl_usd"].sum()),  # intentional: NaN-gated
        "slippage_cost_usd": float(trade_df["slippage_cost_usd"].sum()),  # intentional: NaN-gated
        "net_pnl_usd": float(pnls.sum()),
        "return_pct": float(pnls.sum() / args.initial_balance * 100.0),
        "max_drawdown_usd": float(trade_df["drawdown_usd"].min()),
        "max_drawdown_pct": float(trade_df["drawdown_pct"].min()),
        "simulated_sharpe": sharpe,
        "note": "Research simulation only. No live orders, no account fills, no promotion evidence, and no registry changes.",
    }
    trade_df.to_csv(args.out_dir / "trades.csv", index=False)
    (args.out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    log.info(
        "Simulation complete: trades=%d net_pnl=$%+.2f max_dd=$%+.2f",
        len(trade_df),
        metrics["net_pnl_usd"],
        metrics["max_drawdown_usd"],
    )
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
