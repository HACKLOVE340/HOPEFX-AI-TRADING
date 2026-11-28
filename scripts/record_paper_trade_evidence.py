#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Write a REALISED paper-trade ledger from the paper broker's closed trades.

Why this exists
---------------
`ml/saved_models/trade_evidence.json` is a **reconstruction**: the served model's
own out-of-sample probabilities paired with next-bar returns. No order was ever
placed. It supports a claim about the model's evaluation; it says nothing about
execution, fills, slippage or whether a venue would have taken the order.

Until now there was no writer for genuine evidence at all, and the promotion gate
accepted the reconstruction because it never looked at what the ledger said it
was (fixed: `ml.verify_model.REALIZED_EVIDENCE_KINDS`). Adding that check without
adding this writer would have left the gate permanently unsatisfiable by
construction — honest, but useless. This closes the loop: paper trading, which
never stops, now produces evidence that can actually qualify a model.

What makes this evidence and the reconstruction not evidence
------------------------------------------------------------
Each row here comes from `PaperTradingBroker._closed_trades`, written by the
broker at the moment a position closed, from a fill the broker actually
simulated at a price it actually had. The fields are copied, not computed:
`realized_pnl` is the broker's number, `entry_price`/`exit_price` are its fills.
This script does not derive a return from a probability — it divides the P&L the
broker reported by the notional the broker reported.

What it deliberately does NOT do
--------------------------------
* It does not fabricate rows. An empty book produces an empty ledger and a
  refusal, not a zero-row file that might later be mistaken for evidence.
* It does not choose the Sharpe threshold, and it does not "fix" a losing
  ledger. It reports what happened. A paper run that lost money produces a
  ledger that fails the gate, which is the point of running it.
* It does not claim the paper venue is the live venue. `venue` is recorded as
  `paper` and the note says what the fills were simulated against.

Usage
-----
    python3 scripts/record_paper_trade_evidence.py --out ml/saved_models/paper_evidence.json
    python3 scripts/record_paper_trade_evidence.py --from-snapshot snap.json --out ...
    python3 scripts/record_paper_trade_evidence.py --out ... --min-trades 100

Exit status is 0 when a ledger was written (whatever its Sharpe), 1 when there
was nothing to record. It never exits 0 without writing a file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    # Running this file by path puts `scripts/` on sys.path, not the repo root.
    # Without this, `import ml.model_registry` raises ModuleNotFoundError and the
    # script could never run at all — measured, not theorised.
    sys.path.insert(0, str(REPO_ROOT))

#: The ONE definition of Sharpe uncertainty. Imported at module scope, not inside
#: the function that uses it: a second copy is exactly how the recorder and the
#: gate drifted to a 4.41x disagreement over the same 82 trades.
from ml.sharpe_uncertainty import sharpe_standard_error

#: The kind that `ml.verify_model.validate_trade_evidence` accepts for
#: qualification. Must stay in that allowlist or this writer produces ledgers the
#: gate refuses.
EVIDENCE_KIND = "realized_paper_trades"


#: The gate's own convention: `ml.verify_model.validate_trade_evidence` rejects
#: any other value outright ("annualization_factor must equal the gate's fixed
#: factor 10"). Kept identical to `scripts/reconstruct_trade_evidence.py` so the
#: two ledgers are directly comparable — a difference in Sharpe between them is a
#: difference in the trading, not in the arithmetic.
ANNUALIZATION_FACTOR = 10


def _annualisation_factor(horizon_bars: int) -> float:
    """The gate's fixed annualisation factor.

    Deliberately not derived from *horizon_bars*: an earlier version of this
    function computed sqrt(6240/horizon) = 35.33 and would have been rejected by
    the gate for the factor alone, so the writer would never have produced a
    usable ledger. The parameter is kept (and validated) because a caller who
    passes a nonsense horizon should hear about it, not have it silently
    discarded. Its Sharpe effect is NOT comparable to a per-bar convention —
    that is Gate D's business, and Gate D uses the same fixed 10.
    """
    if horizon_bars <= 0:
        raise ValueError("horizon must be positive")
    return float(ANNUALIZATION_FACTOR)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve_active_artifact() -> tuple[str, str]:
    """(sha256, filename) of the model that produced the signals being recorded.

    Taken from the registry rather than a path on the command line, because a
    ledger must bind the artifact that was actually trading. Naming a file by
    hand is how a ledger ends up bound to a model that was never served.

    Note this is deliberately NOT `active_version()`. No model passes the
    promotion gate, so that returns None and a recorder that depended on it could
    never write anything — the paper run whose evidence we want is precisely the
    quarantined model's. What paper inference is actually using is
    `serving_state()["paper"]`, which exists for exactly this case and carries
    the label saying why it is paper-only.
    """
    from ml.model_registry import ModelRegistry

    registry = ModelRegistry()
    state = registry.serving_state() or {}
    paper = state.get("paper") or {}
    name = paper.get("version")
    if not name:
        raise RuntimeError(
            "no model is served to paper inference, so there is no artifact to bind "
            "evidence to. serving_state() reports: "
            f"pointer={state.get('pointer')!r} promoted={state.get('promoted')!r}"
        )
    version = registry.get_version(str(name)) or {}
    digest = version.get("sha256")
    if not digest:
        raise RuntimeError(f"paper model {name!r} records no sha256; evidence cannot bind it")
    return str(digest), str(version.get("file") or name)


def _serving_label() -> str | None:
    """The registry's own label for why this model is paper-only, if it has one."""
    try:
        from ml.model_registry import ModelRegistry

        return (ModelRegistry().serving_state() or {}).get("paper", {}).get("label")
    except Exception:
        return None


def _closed_trades_from_broker() -> list[Any]:
    """Read the paper broker's own closed-trade records.

    A read, not a replay: these rows were written when each position closed.
    """
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker()
    restore = getattr(broker, "_restore_state_from_redis", None)
    if callable(restore):
        # The trades live in the shared account state. Without restoring it the
        # broker looks empty and this script would report "no evidence" for an
        # account that has plenty.
        #
        # This named `_restore_history_from_redis` first, which DOES NOT EXIST on
        # PaperTradingBroker. The `getattr(..., None)` guard made that silent, so
        # the script reported "0 closed trades" against a broker it had never
        # asked for its history — a wrong answer delivered confidently, which is
        # worse than a crash. The method is now named correctly AND its absence is
        # an error.
        restore()
    else:
        raise RuntimeError(
            "PaperTradingBroker has no state-restoration method; the closed-trade "
            "history could not be loaded, so an empty result would be wrong rather "
            "than informative"
        )
    return list(getattr(broker, "_closed_trades", []) or [])


def _as_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _row_from_closed_trade(trade: Any, cost_bps: float) -> dict[str, Any] | None:
    """One ledger row from one broker record, or None if the record cannot carry it.

    Returns None rather than substituting a default. A row with an invented
    entry price is worse than a row that is missing, because the missing row is
    counted and the invented one is not.
    """
    payload = vars(trade) if not isinstance(trade, dict) else dict(trade)

    symbol = payload.get("symbol")
    pnl = _as_float(payload.get("realized_pnl"))
    if pnl is None:
        pnl = _as_float(payload.get("total_pnl"))
    entry = _as_float(payload.get("entry_price"))
    qty = _as_float(payload.get("entry_quantity"))
    if qty is None:
        qty = _as_float(payload.get("quantity"))
    exit_price = _as_float(payload.get("exit_price"))

    if not symbol or pnl is None or entry is None or not qty or exit_price is None:
        return None
    notional = abs(entry * qty)
    if notional <= 0:
        return None

    # THE COMMISSION IS NOT THE COST, and treating it as one made this ledger lie
    # in a way that flattered the strategy. The paper broker defaults
    # `commission_per_lot` to 0.0 and reports `commission: 0.0`; the previous code
    # read that as a MEASURED zero, so every `cost_return` came out 0.0 while the
    # summary still printed `cost_bps_per_trade: 2.5`. A configured assumption was
    # being presented as a measured charge — the exact substitution this file
    # exists to refuse.
    #
    # The broker's real costs are in the PRICES, not in a commission field: it
    # crosses a per-symbol half-spread and applies a slippage model before the fill
    # is recorded (brokers/paper_trading.py). So the executed cost is measured from
    # the recorded entry and mid, and the commission is added on top of it when one
    # was actually charged.
    commission = _as_float(payload.get("commission"))
    entry_mid = _as_float(payload.get("entry_mid")) or _as_float(payload.get("mid_price"))
    exit_mid = _as_float(payload.get("exit_mid"))
    # A recorded 0.0 is not a price. Treat it as absent so it cannot be read as a
    # measured mid and turned into a spurious "cost" of the whole notional.
    if entry_mid is not None and entry_mid <= 0:
        entry_mid = None
    if exit_mid is not None and exit_mid <= 0:
        exit_mid = None

    def _crossing(executed: float | None, reference: float | None) -> float:
        """Fraction paid to cross from *reference* to the recorded fill."""
        if executed is None or reference is None or reference <= 0:
            return 0.0
        return abs(executed - reference) / reference

    measured_cost = 0.0
    cost_basis = "unmeasured"
    if entry_mid is not None:
        # Entry crossing is always paid; the exit crossing is only measurable when
        # the broker recorded the mid it filled against.
        measured_cost = _crossing(entry, entry_mid)
        cost_basis = "measured_from_fill_vs_mid"
        if exit_mid is not None and exit_price is not None:
            measured_cost += _crossing(exit_price, exit_mid)
            cost_basis = "measured_from_fill_vs_mid"
    if commission is not None and commission != 0.0:
        measured_cost += abs(commission) / notional
        if cost_basis == "unmeasured":
            cost_basis = "commission_only"

    if cost_basis == "unmeasured":
        # Nothing was measured. Do NOT substitute the configured assumption and
        # call it a cost: record the assumption as an assumption and leave the
        # measured figure at zero, so a reader can tell the two apart.
        cost_return = 0.0
        cost_basis = "unmeasured_configured_assumption_not_charged"
    else:
        cost_return = measured_cost

    net_return = pnl / notional
    gross_return = net_return + cost_return

    side = str(payload.get("side") or "").lower()
    if side in ("long", "buy"):
        direction = "long"
    elif side in ("short", "sell"):
        direction = "short"
    else:
        return None

    exit_time = payload.get("exit_time") or payload.get("entry_time")
    if hasattr(exit_time, "isoformat"):
        exit_time = exit_time.isoformat()

    return {
        "id": str(payload.get("trade_id") or payload.get("position_id") or ""),
        "closed_at": exit_time,
        "direction": direction,
        "raw_return": round(gross_return, 12),
        "cost_return": round(cost_return, 12),
        "cost_basis": cost_basis,
        "net_return": round(net_return, 12),
        "entry_price": entry,
        "exit_price": exit_price,
        "quantity": qty,
        "pnl": pnl,
        "commission": commission,
        "strategy": payload.get("strategy"),
    }


def build_ledger(
    trades: list[Any],
    *,
    digest: str,
    model_file: str,
    cost_bps: float = 2.5,
    horizon_bars: int = 5,
    venue: str = "paper",
) -> dict[str, Any] | None:
    """Assemble a ledger from closed-trade records, or None if none are usable."""
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    dropped = 0
    for trade in trades:
        row = _row_from_closed_trade(trade, cost_bps)
        if row is None:
            dropped += 1
            continue
        payload = vars(trade) if not isinstance(trade, dict) else trade
        by_symbol[str(payload.get("symbol"))].append(row)

    if not by_symbol:
        return None

    symbols: list[dict[str, Any]] = []
    all_net: list[float] = []
    for symbol in sorted(by_symbol):
        rows = sorted(by_symbol[symbol], key=lambda r: str(r.get("closed_at") or ""))
        all_net.extend(row["net_return"] for row in rows)
        symbols.append({"symbol": symbol, "trades": rows})

    n = len(all_net)
    all_rows = [r for s in symbols for r in s["trades"]]
    basis_counts = Counter(r.get("cost_basis") for r in all_rows)
    cost_basis = basis_counts.most_common(1)[0][0] if basis_counts else "unmeasured"
    measured_cost_bps = 10_000.0 * sum(r.get("cost_return", 0.0) for r in all_rows) / n if n else 0.0
    mean = sum(all_net) / n if n else 0.0
    var = sum((x - mean) ** 2 for x in all_net) / (n - 1) if n > 1 else 0.0
    std = math.sqrt(max(var, 0.0))
    factor = _annualisation_factor(horizon_bars)
    sharpe = (mean / std * factor) if std > 0 else 0.0
    # THE SAME DEFINITION THE GATE USES. This line was `factor / sqrt(n)`, which is
    # the standard error of a MEAN return scaled by the annualisation factor — a
    # different statistic from the standard error of the SHARPE. On the 82-trade
    # ledger the two gave 1.1043 and 0.2506, a 4.41x disagreement, and the gate
    # decided promotion from its own number while the file recorded the other.
    # Imported, not re-typed: a second copy is how they drifted apart.
    sharpe_se = sharpe_standard_error(sharpe, n)
    long_share = sum(1 for s in symbols for r in s["trades"] if r["direction"] == "long") / n if n else 0.0

    return {
        "evidence_kind": EVIDENCE_KIND,
        # F268 (8df9957b1): the gate refuses a realised ledger that does not say
        # whose fills it records. Every row here comes from the paper broker's own
        # closed trades (see `return_source`), so the plane is `paper_broker` --
        # the same label `run_forward_paper_campaign.py` writes for the same source.
        # Without it, every ledger this script wrote was refused by Gate D.
        "evidence_plane": "paper_broker",
        "evidence_plane_reason": "rows are PaperTradingBroker closed trades; no venue filled them",
        "model_sha256": digest,
        "model_file": model_file,
        "venue": venue,
        # Carried so the ledger says out loud why the model behind it is
        # paper-only. A reader who skips the note still sees it.
        "model_serving_label": _serving_label(),
        "recorded_at": datetime.now(UTC).isoformat(),
        "recorder_script": "scripts/record_paper_trade_evidence.py",
        "return_source": (
            "the paper broker's own closed-trade records: realized_pnl reported at "
            "close, divided by the notional at the recorded entry fill"
        ),
        "annualization_factor": factor,
        # Declared so the gate can check it against the registry's model horizon.
        # Absent, the check silently passes by being unanswerable — the same
        # defect class as the reconstruction ledger, caught here before it shipped.
        "horizon": horizon_bars,
        "horizon_bars": horizon_bars,
        "symbols": symbols,
        "summary": {
            "n_trades": n,
            "mean_net_return": mean,
            "std_net_return": std,
            "sharpe": sharpe,
            "sharpe_se": sharpe_se,
            # These are two DIFFERENT numbers and used to be conflated. The
            # configured assumption is what the gate would apply; the measured
            # figure is what the broker's fills actually paid. Reporting only the
            # assumption, as this summary did, described a charge that no trade
            # in the file carried.
            "configured_cost_bps_per_trade": cost_bps,
            "measured_cost_bps_per_trade": measured_cost_bps,
            "cost_basis": cost_basis,
            "long_share": long_share,
            "records_dropped_as_unusable": dropped,
        },
        "note": (
            "REALISED PAPER EVIDENCE. Every row is a position the paper broker "
            "opened and closed at prices it recorded; no return here is derived "
            "from a model probability. It is still not live evidence: the fills "
            "are simulated, slippage is the simulator's model, and no venue "
            "accepted these orders. It can qualify a model for the paper-to-live "
            "gate; it cannot substitute for a recorded practice order at a real "
            "venue."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, help="where to write the ledger")
    parser.add_argument(
        "--from-snapshot",
        help="read closed trades from a JSON snapshot instead of the live broker "
        "(a list, or an object with a 'trades' key)",
    )
    parser.add_argument("--cost-bps", type=float, default=2.5)
    parser.add_argument("--horizon-bars", type=int, default=5)
    parser.add_argument("--venue", default="paper")
    parser.add_argument(
        "--min-trades",
        type=int,
        default=30,
        help="refuse to write a ledger thinner than this (default 30); the gate "
        "needs far more, but a silently empty file is the failure to avoid",
    )
    args = parser.parse_args(argv)

    if args.from_snapshot:
        try:
            raw = json.loads(Path(args.from_snapshot).read_text())
        except (OSError, ValueError) as exc:
            print(f"REFUSED: could not read snapshot {args.from_snapshot}: {exc}", file=sys.stderr)
            return 1
        trades = raw.get("trades") if isinstance(raw, dict) else raw
        if not isinstance(trades, list):
            print("REFUSED: snapshot has no list of trades", file=sys.stderr)
            return 1
    else:
        try:
            trades = _closed_trades_from_broker()
        except Exception as exc:
            print(f"REFUSED: could not read the paper broker's closed trades: {exc}", file=sys.stderr)
            return 1

    if len(trades) < args.min_trades:
        print(
            f"REFUSED: only {len(trades)} closed trade(s) available, need "
            f"{args.min_trades}. Nothing written — an empty or near-empty ledger "
            "must not be shippable as evidence.",
            file=sys.stderr,
        )
        return 1

    try:
        digest, model_file = _resolve_active_artifact()
    except Exception as exc:
        print(f"REFUSED: could not bind the active model: {exc}", file=sys.stderr)
        return 1

    ledger = build_ledger(
        trades,
        digest=digest,
        model_file=model_file,
        cost_bps=args.cost_bps,
        horizon_bars=args.horizon_bars,
        venue=args.venue,
    )
    if ledger is None:
        print(
            "REFUSED: none of the closed trades carried the fields a ledger row "
            "requires (symbol, entry/exit price, quantity, realized_pnl, side). "
            "Nothing written.",
            file=sys.stderr,
        )
        return 1

    summary = ledger["summary"]
    if summary["n_trades"] < args.min_trades:
        print(
            f"REFUSED: only {summary['n_trades']} usable row(s) after filtering "
            f"{summary['records_dropped_as_unusable']} unusable record(s). Nothing written.",
            file=sys.stderr,
        )
        return 1

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ledger, indent=2) + "\n")

    print(f"wrote {out}")
    print(f"  evidence_kind : {ledger['evidence_kind']}")
    print(f"  binds model   : {model_file} ({digest[:12]}…)")
    print(f"  trades        : {summary['n_trades']} ({summary['records_dropped_as_unusable']} dropped)")
    print(f"  sharpe        : {summary['sharpe']:.4f} (SE {summary['sharpe_se']:.4f})")
    print(f"  mean net      : {summary['mean_net_return']:.8f}")
    print()
    print("This ledger REPORTS the result; it does not gate on it. Run `python3 -m ml.verify_model`")
    print("to see what the promotion gate makes of it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
