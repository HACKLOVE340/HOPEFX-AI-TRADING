# HOPEFX Net Edge Standard

This document defines the fail-closed evidence standard used by `backtesting.net_edge`.
It is an evaluation and promotion contract, not a profitability claim.

## Purpose

A strategy must not be called durable, production-ready, or profitable merely because one
backtest is positive. HOPEFX requires comparable evidence across out-of-sample performance,
walk-forward consistency, historical stress, execution-cost stress, drawdown, and ruin risk.
Missing or invalid evidence remains unknown and blocks certification.

## Canonical evidence packet

Every candidate strategy is evaluated with the same four evidence groups:

1. **Out-of-sample result** — one held-out result with complete transaction-cost attribution.
2. **Walk-forward folds** — multiple chronological held-out folds.
3. **Historical stress regimes** — the required named market regimes below.
4. **Cost-stress runs** — the same strategy under 1x, 2x, and 3x execution-cost assumptions.

The evaluator consumes `EdgeRun` evidence, and `backtesting.net_edge_runner.NetEdgeRunner`
constructs that evidence from the canonical bar engine for every registered candidate under one
protocol. A caller must not set an evidence flag to true unless the underlying run actually proves
that property. Unsupported strategy contracts are retained in the candidate list and reported as
`NOT_CERTIFIABLE`; they are never replaced by a zero-trade flat result.

## Required evidence properties

Every supplied run must have finite metrics, non-negative trade count and drawdown, a ruin
probability in `[0, 1]`, no strategy execution errors, complete cost attribution, mark-to-market
drawdown, and proven look-ahead protection.

A missing property is not interpreted as zero, false safety, or an optimistic default.
Incomplete evidence returns `NOT_CERTIFIABLE`.

## Default out-of-sample gates

The default `NetEdgePolicy` requires:

- at least 30 OOS trades;
- positive OOS expectancy and net return;
- profit factor >= 1.05;
- maximum mark-to-market drawdown <= 20%;
- Monte Carlo ruin probability <= 5%.

These defaults are evaluation thresholds, not guarantees of live profitability. Strategy or
risk owners may adopt stricter thresholds, but production code must not silently weaken them to
make a candidate pass.

## Walk-forward requirement

At least one walk-forward fold is required, and at least 60% of supplied folds must have both
positive expectancy and positive net return. Parameter selection or tuning must not use the
held-out fold that is being scored.

For model research, prefer purged/embargoed chronological splits where overlapping labels or
feature windows could otherwise leak information.

## Required historical stress regimes

The default policy requires all of these named scenarios:

- `covid_crash_2020`
- `gold_flash_crash_2021`
- `fed_rate_shock_2022`
- `ukraine_gold_spike_2022`
- `svb_banking_crisis_2023`
- `normal_2019`

For every required stress run, expectancy and net return must stay positive, profit factor must
remain above policy, drawdown must remain below policy, and ruin probability must remain below
policy. Staying under the drawdown limit while losing money is not a pass.

## Cost stress

The default policy requires the candidate at 1x, 2x, and 3x execution-cost assumptions.
Every required cost-stress run must keep positive expectancy and positive net return, profit
factor above policy, drawdown below policy, and ruin probability below policy.

Cost stress must scale the complete execution-cost definition used by the runner. Scaling only
slippage while leaving commissions, spread, financing, or other material costs untouched must
not be reported as complete 2x/3x cost evidence.

## Verdicts

- `PASS` — every required evidence item is present and every policy gate passes.
- `WATCH` — evidence is complete enough to judge, but one or more performance/risk gates fail.
- `FAIL` — all measured runs have non-positive edge.
- `NOT_CERTIFIABLE` — required evidence is missing, invalid, non-finite, erroring, or otherwise
  unable to support a truthful certification.

Only `PASS` sets `NetEdgeReport.certifiable` to true.

## Backtest-engine integration requirements

A canonical runner that produces `EdgeRun` evidence must:

- use one instrument/data contract for all compared strategies;
- expose point-in-time/look-ahead protection status;
- mark positions to market while open;
- include complete round-trip spread/commission/slippage and financing costs;
- surface strategy exceptions instead of converting them into a flat success;
- preserve trade-level and account-equity consistency;
- calculate OOS, walk-forward, historical-stress, and cost-stress results under the same metric
  definitions;
- refuse to fabricate missing stress data or missing cost components.

The existing canonical bar engine already provides point-in-time slicing, mark-to-market equity,
slippage models, unified transaction costs, overnight financing, Monte Carlo metrics, and
strategy-error capture. Any remaining accounting mismatch must be repaired or explicitly marked
incomplete before an `EdgeRun` can claim `cost_attribution_complete=True`.

## Verification

Primary regression coverage is in `tests/unit/test_net_edge_evaluator.py`. Tests cover positive
certification, missing cost attribution, mark-to-market and look-ahead requirements, strategy
errors, stress completeness, losing stress regimes, drawdown/ruin limits, 3x cost completeness,
cost-stress profitability, minimum trade count, walk-forward consistency, non-finite metrics,
invalid metric domains, strategy identity, fully negative evidence, and invalid policy settings.

Repository CI remains the authoritative full-suite signal when the runner actually executes its
steps. A workflow failure with zero executed steps is an infrastructure failure, not evidence
that the evaluator passed or failed.

## Canonical runner and report command

Run the full candidate set with:

```bash
python scripts/net_edge_report.py --output artifacts/net_edge_report.json
```

The default protocol evaluates the committed **daily** XAUUSD history from 2018-03-26 through
2026-03-18, uses five chronological walk-forward folds with a five-day purge gap, replays all six
named historical stress windows, and repeats the OOS window at 1x, 2x, and 3x complete execution
costs. The loader refuses to substitute daily CSV bars for an intraday request.

The runner uses `strategies.registry` as the candidate source of truth. Every runnable strategy is
instantiated fresh for every OOS/fold/stress/cost run so state cannot leak between experiments.
The three known non-OHLCV contracts remain visible as `NOT_CERTIFIABLE` until a real adapter exists.

A run that ends with an open position is not cost-complete for certification. Account equity can
mark that position to market, but closed-trade expectancy omits the unfinished trade; the engine
therefore reports `open_positions_at_end` and forces `cost_attribution_complete=False` until the
evidence packet reconciles.
