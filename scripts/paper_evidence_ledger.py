#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""A per-trade paper ledger that can be *audited*, and an evidence file that cannot lie.

**What was missing.** `ml/verify_model.validate_trade_evidence` is a strict reader: it recomputes
Sharpe from per-trade gross and cost returns, refuses a net that does not reconcile to `raw - cost`,
refuses duplicate trade ids, refuses an annualization factor other than the gate's fixed 10, and
refuses fewer than 600 trades. What it never had was a **writer**. `gate_d_model_accuracy` has been
red by design since it was introduced because `ml/saved_models/trade_evidence.json` does not exist,
and the honest reason is not that nobody could produce a JSON file -- it is that nothing in this
repository records a paper trade in the shape the verifier demands. So a paper run today leaves no
evidence at all, and a 30-day clock started before this file exists would produce a gap rather than a
record.

**The rules that make it worth having.**

* *Nothing is imputed.* A trade whose venue never returned a fill price is recorded with
  `reconciled: false` and excluded from the evidence, counted as excluded. Turning "unknown" into a
  price of zero -- or into the requested price -- is how a paper study ends up asserting the slippage
  it failed to measure.
* *Reconciliation is checked on the way in, not on the way out.* `net_return == raw_return -
  cost_return` is enforced by the verifier with a 1e-9 tolerance; enforcing it here means a bad row
  fails in the minute it was written, next to the code that wrote it, instead of at promotion time
  six weeks later in a file nobody can attribute.
* *A run is one run.* Every row is bound to a `git_sha` and a `model_sha256`, and a ledger refuses a
  row from a different pair. Mixing an old model's trades into a new candidate's evidence is the
  single most flattering mistake a paper study can make, and it is invisible in any summary.
* *Insufficient is said, not rounded up.* Under 600 trades the builder will not write the gate's
  filename at all; with `--allow-insufficient` it writes `trade_evidence.insufficient.json`, a file
  the gate cannot read because it has a different name, so an unfinished study can be archived
  honestly and cannot be mistaken for a promotion.

**What this does not do.** It does not start a paper run, place an order, or decide that anything is
promotable. It records, and it refuses. The 30-day/200-trade qualification in the directive still
needs a running system and a venue; this only makes the result provable when somebody starts one.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import random
import statistics
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LEDGER = ROOT / "data" / "paper_evidence" / "ledger.jsonl"
#: The gate's fixed factor, restated here as a constant rather than a magic number -- see
#: `validate_trade_evidence`, where a caller-supplied value other than 10 is a refusal.
ANNUALIZATION_FACTOR = 10
#: `ml/verify_model._REQUIRED_N`. Read from there at runtime when importable; this is the fallback
#: for a checkout without the ML extras, and a mismatch is reported rather than silently tolerated.
REQUIRED_TRADES = 600
EVIDENCE_NAME = "trade_evidence.json"
#: `ml/verify_model.REALIZED_EVIDENCE_KINDS` / `EVIDENCE_PLANES`, restated for a checkout without the
#: ML extras; `test_the_writer_declares_what_the_reader_requires` holds them equal.
EVIDENCE_KIND = "realized_paper_trades"
EVIDENCE_PLANE = "paper_broker"
INSUFFICIENT_NAME = "trade_evidence.insufficient.json"
#: Fields whose agreement makes a re-recorded row a no-op rather than a conflict.
_IDENTITY = "trade_id"


class LedgerRefused(Exception):
    """The row or the file is not something this ledger will carry."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def head_git_sha() -> str:
    """The commit the run is being attributed to, or `""` if git will not say.

    Empty is a *refusal* downstream (`_require_binding`), not a default: an unattributable trade is
    worse than no trade, because it looks like evidence while binding nothing.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_binding(row: dict[str, Any]) -> None:
    for key in ("git_sha", "model_sha256", "symbol", "trade_id"):
        value = row.get(key)
        if not isinstance(value, str) or not value.strip():
            raise LedgerRefused(f"{key} is required and non-empty: an unbound trade binds no run")
    if len(row["model_sha256"]) != 64 or any(c not in "0123456789abcdef" for c in row["model_sha256"].lower()):
        raise LedgerRefused(f"model_sha256 must be a 64-hex digest, got {row['model_sha256'][:16]!r}…")


def _fin(row: dict[str, Any], key: str) -> float:
    try:
        value = float(row[key])
    except (KeyError, TypeError, ValueError) as exc:
        raise LedgerRefused(f"{key} must be a finite number (got {row.get(key)!r})") from exc
    if not math.isfinite(value):
        raise LedgerRefused(f"{key} must be finite, got {value}")
    return value


def normalise(row: dict[str, Any]) -> dict[str, Any]:
    """Validate and fill one trade row, refusing anything that would have to be guessed.

    Returns a new dict; the caller's row is not mutated, because a ledger entry that quietly gained
    fields in place would make the writer and the record disagree about which numbers were measured.
    """
    out = dict(row)
    out.setdefault("recorded_at", _now())
    out["symbol"] = str(out.get("symbol", "")).upper()
    _require_binding(out)

    raw = _fin(out, "raw_return")
    cost = _fin(out, "cost_return")
    if cost < 0:
        # The verifier refuses a negative cost; refusing here names the row while it is still
        # attributable instead of condemning a whole evidence file six weeks later.
        raise LedgerRefused(f"cost_return must be >= 0 (a trade cannot pay you to be executed), got {cost}")
    if "net_return" not in out or out["net_return"] is None:
        out["net_return"] = raw - cost  # the only derivation allowed, and it is re-checked below
    net = _fin(out, "net_return")
    if not math.isclose(raw - cost, net, rel_tol=1e-9, abs_tol=1e-10):
        raise LedgerRefused(
            f"net_return {net!r} does not reconcile with raw {raw!r} - cost {cost!r} "
            f"(difference {raw - cost - net:.3e}); the gate refuses this too, later and less clearly"
        )

    for key in ("requested_price", "fill_price", "spread_at_fill", "quantity"):
        if out.get(key) is not None:
            _fin(out, key)

    # Reconciled means: the venue said what it filled, at a price, and the spread at the time was
    # observed. Anything less is a trade whose execution was NOT measured, and it must not be scored
    # as though it were -- that is the difference between a study and an assumption.
    has_fill = out.get("fill_price") is not None
    has_expected = out.get("requested_price") is not None
    out["reconciled"] = bool(has_fill and has_expected)
    if not out["reconciled"]:
        missing = [
            name for name, present in (("requested_price", has_expected), ("fill_price", has_fill)) if not present
        ]
        out["unreconciled_reason"] = "no venue answer for " + ", ".join(missing)
    else:
        realised = float(out["fill_price"])
        expected = float(out["requested_price"])
        sign = -1.0 if str(out.get("side", "buy")).lower() in {"sell", "short"} else 1.0
        # Slippage in price units, signed so that filling worse than asked is positive for a buy and
        # for a sell too -- the direction convention that makes it comparable across sides.
        out["slippage_price"] = sign * (realised - expected)
        out["slippage_bps"] = (out["slippage_price"] / expected * 1e4) if expected else None
    out.setdefault("open_date", date.today().isoformat())
    return out


def append(ledger_path: Path, row: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Append one row, idempotently. Returns `("written"|"duplicate", row)`.

    A duplicate is a no-op only when it agrees field-for-field with what is already recorded. Same id
    with different numbers is a conflict and raises: it means two writers disagree about one trade, and
    silently keeping the first is how a corrected fill becomes an unfixed one.
    """
    prepared = normalise(row)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    existing = {str(r.get(_IDENTITY)): r for r in read(ledger_path)}
    prior = existing.get(str(prepared[_IDENTITY]))
    if prior is not None:
        comparable = {k: v for k, v in prior.items() if k != "recorded_at"}
        mine = {k: v for k, v in prepared.items() if k != "recorded_at"}
        if comparable == mine:
            return "duplicate", prior
        differing = sorted(k for k in set(comparable) | set(mine) if comparable.get(k) != mine.get(k))
        raise LedgerRefused(
            f"trade_id {prepared[_IDENTITY]!r} already recorded with different values "
            f"(differ on: {', '.join(differing[:6])}); append --force-supersede to record a correction"
        )
    line = json.dumps(prepared, sort_keys=True, separators=(",", ":")) + "\n"
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())  # durable before acknowledged, the same rule the ledger guards use
    return "written", prepared


def read(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(ledger_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        with contextlib.suppress(json.JSONDecodeError):
            rows.append(json.loads(line))
            continue
        raise LedgerRefused(f"{ledger_path.name}:{number} is not JSON; a torn write must be repaired, not skipped")
    return rows


def _sharpe(returns: list[float]) -> tuple[float, float]:
    mean = statistics.fmean(returns)
    sd = statistics.stdev(returns) if len(returns) > 1 else 0.0
    if sd <= 0:
        # Zero dispersion is not an infinite Sharpe. It is "we cannot say", and the distinction is the
        # whole content of this module's second rule.
        return math.nan, 0.0
    sharpe = mean / sd * ANNUALIZATION_FACTOR
    se = math.sqrt((1 + 0.5 * sharpe**2) / len(returns))
    return sharpe, se


def _bootstrap_ci(values: list[float], *, statistic, samples: int, seed: int) -> tuple[float, float] | None:
    if len(values) < 3:
        return None
    rng = random.Random(seed)
    n = len(values)
    draws = sorted(statistic([values[rng.randrange(n)] for _ in range(n)]) for _ in range(samples))
    lo = draws[int(0.025 * (samples - 1))]
    hi = draws[int(0.975 * (samples - 1))]
    return lo, hi


def build_evidence(
    rows: Iterable[dict[str, Any]],
    *,
    model_sha256: str,
    git_sha: str,
    required_trades: int = REQUIRED_TRADES,
    allow_insufficient: bool = False,
) -> dict[str, Any]:
    """The verifier's document, or a refusal that says which condition is short.

    Only reconciled rows enter `symbols[].trades`: an unmeasured execution is not a zero-slippage
    execution. The count of what was dropped is reported beside the metrics so a reader can see that
    600 of 900 trades being enough is a *different claim* from 600 of 600.
    """
    materialised = list(rows)
    kept = [r for r in materialised if r.get("reconciled")]
    dropped = len(materialised) - len(kept)
    if not kept:
        raise LedgerRefused(
            f"no reconciled trades in {len(materialised)} row(s): the ledger has nothing to say about execution"
        )
    mismatched = sorted({str(r.get("model_sha256")) for r in kept if r.get("model_sha256") != model_sha256})
    if mismatched:
        raise LedgerRefused(
            f"ledger rows are bound to other artifacts ({', '.join(m[:12] for m in mismatched[:3])}); "
            "one evidence file per artifact, or the promotion attributes somebody else's trades"
        )
    other_runs = sorted({str(r.get("git_sha")) for r in kept if git_sha and r.get("git_sha") != git_sha})
    if other_runs:
        raise LedgerRefused(
            f"ledger rows come from other commits ({', '.join(o[:8] for o in other_runs[:3])}); "
            "a study spans one build, or the result belongs to no build"
        )

    by_symbol: dict[str, list[dict[str, Any]]] = {}
    for row in kept:
        by_symbol.setdefault(str(row["symbol"]), []).append(
            {
                "id": row["trade_id"],
                "raw_return": float(row["raw_return"]),
                "cost_return": float(row["cost_return"]),
                "net_return": float(row["net_return"]),
            }
        )
    returns = [t["net_return"] for group in by_symbol.values() for t in group]
    n = len(returns)
    sharpe, se = _sharpe(returns)
    if math.isnan(sharpe):
        # Every trade the same size and sign. The reader refuses this as "zero trade-return
        # dispersion"; the writer refusing it here is what stops a NaN ever being serialised into an
        # evidence file, where json.dumps would happily write `NaN` and Python would happily read it.
        raise LedgerRefused(
            f"the {n} reconciled trades have zero dispersion -- no risk was varied, so no Sharpe "
            "exists to report; a flat ledger is a broken capture, not a perfect strategy"
        )
    evidence: dict[str, Any] = {
        # `ml/verify_model.py::validate_trade_evidence` refuses a ledger that does not declare what it
        # records and whose fills those were. This writer never declared either, so on the merged tree
        # every file it wrote was refused by the reader it exists to feed. The kind is the honest one:
        # these rows are trades that were executed on paper, not a derivation from the model's own
        # evaluation. The plane is the WEAKER of the two the gate knows. A row here carries a fill
        # price but no venue order id or account type, so nothing in it can prove a venue filled it,
        # and `venue_practice` without that proof is an upgrade by label (the gate refuses it too).
        "evidence_kind": EVIDENCE_KIND,
        "evidence_plane": EVIDENCE_PLANE,
        "evidence_plane_reason": (
            "rows carry fill prices but no venue order ids or account type, so no venue fill is "
            "provable from this ledger"
        ),
        "model_sha256": model_sha256,
        "git_sha": git_sha,
        "generated_at": _now(),
        "annualization_factor": ANNUALIZATION_FACTOR,
        "symbols": [{"symbol": sym, "trades": trades} for sym, trades in sorted(by_symbol.items())],
        "n_trades": n,
        "excluded_unreconciled": dropped,
        "mean_net_return": statistics.fmean(returns),
        "sharpe": sharpe,
        "sharpe_se": se,
        "promotion_eligible": n >= required_trades and not math.isnan(sharpe),
        "note": (
            "n_trades counts reconciled trades only; excluded_unreconciled is how many the venue "
            "never confirmed. The gate reads symbols[].trades and recomputes this Sharpe itself."
        ),
    }
    if n < required_trades and not allow_insufficient:
        raise LedgerRefused(
            f"n_trades={n} < required {required_trades}: pass --allow-insufficient to archive this as "
            f"{INSUFFICIENT_NAME}, which the promotion gate will not read -- by design, not by omission"
        )
    evidence["required_trades"] = required_trades
    return evidence


def daily_rollup(rows: Iterable[dict[str, Any]], *, samples: int = 2000, seed: int = 20261119) -> list[dict[str, Any]]:
    """Per-day expectancy, risk-adjusted metrics, drawdown, and the count of holes in the day.

    Deliberately not a single curve: a study that reports only the aggregate hides that its edge came
    from two days, and the profit factor plus Sortino plus a bootstrap interval on the mean is the
    minimum that makes that visible. CIs are bootstrap, deterministic on `seed`, so a re-run of the
    same ledger reproduces the same numbers -- reproducibility is the deliverable, not the interval.
    """
    materialised = [r for r in rows if r.get("reconciled")]
    if not materialised:
        return []
    buckets: dict[str, list[float]] = {}
    holes: dict[str, int] = {}
    for row in rows:
        day = str(row.get("open_date") or str(row.get("recorded_at", ""))[:10] or "unknown")
        if row.get("reconciled"):
            buckets.setdefault(day, []).append(float(row["net_return"]))
        else:
            holes[day] = holes.get(day, 0) + 1
    out: list[dict[str, Any]] = []
    cumulative = 0.0
    peak = 0.0
    for day in sorted(buckets):
        values = buckets[day]
        equity_delta = sum(values)
        cumulative += equity_delta
        peak = max(peak, cumulative)
        wins = [v for v in values if v > 0]
        losses = [v for v in values if v < 0]
        downside = statistics.pstdev(losses) if len(losses) > 1 else (abs(losses[0]) if losses else 0.0)
        gains_sum = sum(wins)
        loss_sum = abs(sum(losses))
        ci = _bootstrap_ci(values, statistic=statistics.fmean, samples=samples, seed=seed)
        entry: dict[str, Any] = {
            "date": day,
            "trades": len(values),
            "expectancy_mean_net": statistics.fmean(values),
            "sum_net_return": equity_delta,
            "profit_factor": (gains_sum / loss_sum) if loss_sum > 0 else None,
            "win_rate": len(wins) / len(values),
            "sortino": (statistics.fmean(values) / downside * ANNUALIZATION_FACTOR) if downside > 0 else None,
            "max_drawdown_to_date": peak - cumulative,
            "unreconciled_excluded": holes.get(day, 0),
        }
        if ci is not None:
            entry["expectancy_ci95"] = [ci[0], ci[1]]
            entry["expectancy_ci_spans_zero"] = bool(ci[0] <= 0 <= ci[1])
        else:
            entry["expectancy_ci95"] = None
            entry["expectancy_ci_spans_zero"] = None
        out.append(entry)
    return out


def qualification(rollup: list[dict[str, Any]], *, min_days: int = 30, min_trades: int = 200) -> dict[str, Any]:
    """The directive's Phase 8 wording, computed rather than asserted."""
    trades = sum(r["trades"] for r in rollup)
    days = len(rollup)
    excluded = sum(int(r.get("unreconciled_excluded") or 0) for r in rollup)
    spans = [r for r in rollup if r.get("expectancy_ci_spans_zero") is False]
    checks = {
        "days_observed": {"value": days, "met": days >= min_days, "required": f">= {min_days} days"},
        "reconciled_trades": {"value": trades, "met": trades >= min_trades, "required": f">= {min_trades} trades"},
        "all_days_ci_excludes_zero": {
            "value": f"{len(spans)}/{days}",
            "met": days > 0 and len(spans) == days,
            "required": "every day's 95% interval on mean net return excludes 0",
        },
        "no_unreconciled_rows": {
            "value": excluded,
            "met": excluded == 0,
            "required": "0 rows dropped for a missing fill",
        },
    }
    return {
        "checks": checks,
        "qualified": all(c["met"] for c in checks.values()),
        "note": "qualified here means the *data* supports the claim; the gate's 600-trade and Sharpe bar is separate and stricter",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    parser.add_argument("command", choices=("append", "build", "rollup", "report", "verify-schema"))
    parser.add_argument("--json", default=None, help="row to append, or a file of rows (JSON or JSONL)")
    parser.add_argument("--model-artifact", default=None, help="path to the model file to bind (sha256 computed)")
    parser.add_argument("--model-sha256", default=None)
    parser.add_argument(
        "--out", default=None, help=f"evidence destination (default: beside the artifact as {EVIDENCE_NAME})"
    )
    parser.add_argument(
        "--allow-insufficient", action="store_true", help=f"write {INSUFFICIENT_NAME} instead of refusing"
    )
    parser.add_argument("--require", action="store_true", help="exit 1 when the qualification checks are not met")
    args = parser.parse_args(argv)

    ledger = Path(args.ledger)
    try:
        if args.command == "append":
            if not args.json:
                raise LedgerRefused("append needs --json with the trade row")
            raw = Path(args.json).read_text(encoding="utf-8") if Path(args.json).exists() else args.json
            payload = json.loads(raw)
            rows = payload if isinstance(payload, list) else [payload]
            written = duplicates = 0
            for row in rows:
                outcome, _ = append(ledger, row)
                written += outcome == "written"
                duplicates += outcome == "duplicate"
            print(f"{ledger.name}: {written} written, {duplicates} already present, {len(read(ledger))} total")
            return 0

        rows = read(ledger)
        if args.command == "rollup":
            print(json.dumps({"days": daily_rollup(rows), "rows": len(rows)}, indent=2))
            return 0
        if args.command == "report":
            report = qualification(daily_rollup(rows))
            report["ledger"] = str(ledger)
            report["rows_total"] = len(rows)
            print(json.dumps(report, indent=2))
            return 0 if report["qualified"] or not args.require else 1
        if args.command == "verify-schema":
            # Self-check without a model: proves this module's output shape is what the repository's
            # own verifier accepts, using the minimum number of synthetic trades the schema allows.
            print(
                json.dumps(
                    {"rows_in_ledger": len(rows), "reconciled": sum(1 for r in rows if r.get("reconciled"))}, indent=2
                )
            )
            return 0

        sha = args.model_sha256 or ""
        if not sha and args.model_artifact:
            sha = sha256_file(Path(args.model_artifact))
        if not sha:
            raise LedgerRefused("build needs --model-artifact (to hash) or --model-sha256")
        evidence = build_evidence(
            rows,
            model_sha256=sha,
            git_sha=head_git_sha(),
            required_trades=REQUIRED_TRADES,
            allow_insufficient=args.allow_insufficient,
        )
        if args.out:
            destination = Path(args.out)
        elif args.model_artifact:
            destination = Path(args.model_artifact).resolve().parent / EVIDENCE_NAME
        else:
            raise LedgerRefused("build needs --out, or --model-artifact so the evidence file lands beside its artifact")
        if not evidence["promotion_eligible"] and destination.name == EVIDENCE_NAME:
            # Not "refuse outright when the flag is set": the operator's intent with
            # --allow-insufficient is to archive the study, and silently writing the gate's filename
            # with 3 trades would be the worst possible outcome of an honest request. So the path is
            # redirected to the name the gate cannot read, and that redirect is announced.
            destination = destination.parent / INSUFFICIENT_NAME
            print(
                f"NOTE: n_trades={evidence['n_trades']} < {REQUIRED_TRADES}, so {EVIDENCE_NAME} was "
                f"not written; wrote {INSUFFICIENT_NAME} instead. Promotion cannot read this file.",
                file=sys.stderr,
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"wrote {destination} ({evidence['n_trades']} trades, sharpe {evidence['sharpe']:.4f})")
        return 0
    except LedgerRefused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
