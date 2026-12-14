# Edge plan idea 1: volatility-managed sizing. Result: FAIL

One run, 2026-12-14, of `run_trial.py` at commit `4ffa52a4`, after the
pre-registration commit `ad932991`. Full output: `results.json`. The trial is
record 68 of `docs/audit/evidence/gate_m_trials.jsonl` (the chain verifies).

Idea 1 misses three of the six pre-set bars, so by the plan's stop rule it is
stopped. There is no second run.

## Pass bars

| Bar | Needed | Measured | Met |
|---|---|---|---|
| 1. Deflated Sharpe, full trial count (N = 97) | >= 0.95 | 0.101 | no |
| 2. Candidate net Sharpe | > 0.5 | 0.62 | yes |
| 3. Trades | >= 100 | 21,232 | yes |
| 4. Both halves: Sharpe > 0 and above fixed size | both | first half −0.18 vs 0.03; second half 1.02 vs 1.06 | no |
| 5. Max drawdown vs fixed size | <= 1.5x | −41.8% vs −41.2% (1.02x) | yes |
| 6. Sharpe above fixed size, whole period | > | 0.62 vs 0.70 | no |

The deflated Sharpe with this branch's ledger alone (N = 69) is 0.276, also
far below 0.95.

## The two books (2013-01-03 to 2024-07-09, 2,957 days, net of 6 bps)

| | Sizing by forecast | Fixed size |
|---|---|---|
| Net Sharpe | 0.62 | 0.70 |
| Annual return | 12.0% | 13.6% |
| Annual volatility | 19.2% | 19.5% |
| Max drawdown | −41.8% | −41.2% |

Sizing by the forecast lowered the Sharpe in all 10 symbols and did not
lower the drawdown in any. The portfolio's positive Sharpe comes from holding
crypto and USDJPY long over this period, which the fixed-size book does too.
It is not an edge from sizing.

## Per symbol

| Symbol | Active from | Days | Mean size | Sharpe sized | Sharpe fixed | Max DD sized | Max DD fixed |
|---|---|---|---|---|---|---|---|
| EURUSD | 2013-01-03 | 2,878 | 1.05 | −0.26 | −0.19 | −32.6% | −32.3% |
| GBPUSD | 2013-01-03 | 2,878 | 1.03 | −0.37 | −0.18 | −40.2% | −38.6% |
| AUDUSD | 2013-01-03 | 2,878 | 1.05 | −0.51 | −0.33 | −52.4% | −47.4% |
| NZDUSD | 2013-01-03 | 2,878 | 1.06 | −0.44 | −0.20 | −52.5% | −38.6% |
| USDJPY | 2013-01-03 | 2,878 | 1.04 | 0.44 | 0.63 | −25.7% | −21.1% |
| USDCHF | 2013-01-03 | 2,878 | 1.03 | −0.07 | 0.02 | −27.3% | −19.4% |
| USDCAD | 2013-01-03 | 2,878 | 1.03 | 0.39 | 0.43 | −19.0% | −18.1% |
| XAUUSD | 2022-04-04 | 568 | 1.03 | 0.61 | 0.72 | −19.1% | −18.7% |
| BTCUSD | 2017-09-21 | 1,774 | 1.08 | 0.73 | 0.90 | −88.1% | −86.0% |
| ETHUSD | 2018-07-23 | 1,557 | 1.10 | 0.77 | 0.80 | −89.7% | −85.7% |

XAGUSD was not measured: its only file here has no recorded provenance and a
licence marked NEEDS REVIEW.

## What limits this result

* **Financing was not charged.** No per-symbol financing data exists. The
  verdict would not change: the candidate already fails before financing.
* **Close-only FX data.** FRED H.10 quotes have four decimals, so unchanged
  days hit the recipe's variance floor (AUDUSD 988 and NZDUSD 951 of about
  13,400 days, mostly in the early decades used only to fit the forecast).
  That is below the recipe's 10% refusal level, and the recipe was used
  unchanged, as pre-registered.
* **Gold is short.** Its committed file is clean only from 2020, so its
  sizing is active only from 2022-04-04.
* **Base positions are long only**, as the spec's "same positions" was read.
  A different base book would be a different trial.
* **Same idea, different data.** Trials A3, B4, T0 and T0b (2026-11-30) sized
  books by a trailing volatility on other data; none of them passed either.

## What this does not change

Nothing was trained, registered or promoted. `RISK_VOL_TARGETING_ENABLED`
stays off, and the paper and live paths are untouched. The sealed window from
2024-07-10 was not read. The volatility forecast itself is not in question
here: it forecasts volatility, but sizing by it did not raise risk-adjusted
returns on these markets.
