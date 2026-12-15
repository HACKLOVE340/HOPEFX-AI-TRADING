# Edge plan idea 1: volatility-managed sizing (pre-registered 2026-12-14)

Source of the idea, the test spec and the pass bars: the owner's Claude Doc
"HOPEFX edge plan" (2026-12-14), sections "Ideas to test", "Pass bars and stop
rules" and "Test spec for each idea". Requested by the owner on 2026-12-14
("Then let's do everything properly. Let's just run everything.").

This file is committed **before** the code that runs the trial. The results
are added in `RESULTS.md` after one run. Nothing here changes after a result
is seen; a second run with any change is a new trial.

## Hypothesis

Sizing each position by the repository's existing volatility forecast, to a
fixed risk target and rebalanced daily, gives a higher risk-adjusted return
than holding the same positions at a fixed size, after 6 bps costs, on data
before the sealed window.

## Data (development data only, every bar dated before 2024-07-10)

Directive 65 bans Dukascopy data on hosted machines, and this run is on a
hosted machine, so the approved Dukascopy exports are not used. No paid data.

| Symbol | File (sha256 prefix) | Source, as recorded in the repo |
|---|---|---|
| EURUSD | `data/real/multi/EUR_USD.csv` (`882c3431d37aee37`) | FRED H.10 `DEXUSEU`, public domain, close-only |
| GBPUSD | `data/real/multi/GBP_USD.csv` (`7a464bff2ddd6a9c`) | FRED H.10 `DEXUSUK` |
| AUDUSD | `data/real/multi/AUD_USD.csv` (`eb7b659f87f54a18`) | FRED H.10 `DEXUSAL` |
| NZDUSD | `data/real/multi/NZD_USD.csv` (`a04e60764ff2a983`) | FRED H.10 `DEXUSNZ` |
| USDJPY | `data/real/multi/USD_JPY.csv` (`72a54f0f72dbe576`) | FRED H.10 `DEXJPUS` |
| USDCHF | `data/real/multi/USD_CHF.csv` (`0ce1a064d5bb528f`) | FRED H.10 `DEXSZUS` |
| USDCAD | `data/real/multi/USD_CAD.csv` (`005761571942174a`) | FRED H.10 `DEXCAUS` |
| XAUUSD | `data/frozen/XAUUSD_40Y_frozen.csv` (`c102c2e1852b9826`) | the frozen training file (not Dukascopy), from `ml.cached_series.CLEAN_SINCE["XAUUSD"]` = 2020-01-01 |
| BTCUSD | `data/approved_sources/ohlcv/BTCUSD_D1.csv.gz` (`b1dce088ee4a705a`) | Coinbase Exchange D1 (terms unread, as recorded) |
| ETHUSD | `data/approved_sources/ohlcv/ETHUSD_D1.csv.gz` (`70ece963624ee2f7`) | Coinbase Exchange D1 (terms unread, as recorded) |

**Not measured: XAGUSD.** The only file here is the LBMA silver fix in
`data/real/multi/XAG_USD.csv`, whose provenance is not recorded and whose
licence the repo marks NEEDS REVIEW. So 10 of the 11 symbols are measured.

Rules: FRED rows with no value are dropped (holidays). Only the close is used
for every symbol. BTCUSD and ETHUSD keep Monday to Friday dates only, so a
Monday return spans the weekend, like the other markets. Rows dated on or
after 2024-07-10 are removed before anything is computed, and the run asserts
that none remain.

## The volatility forecast (the existing one, unchanged)

`risk/vol_targeting.py::t10_series`, trial T10's pre-registered recipe: Log-HAR
on daily variance, purged expanding walk-forward refitted every 63 sessions
(embargo 5, at least 250 training rows, Duan smearing), target = median of the
252 most recent forecast volatilities, factor = `clip(target / forecast, 0, 2.0)`.

The series are close-only, so each bar is passed as open = high = low = close
= C_t with `prev_close` = C_(t-1). The recipe's variance then equals the
squared close-to-close log return (floored at 1e-8). No parameter of the
recipe is changed. A symbol's factor exists only where T10 has a target
(`target` and `sigma` finite and positive); before that the symbol is not
in either book.

## Positions, books and costs

* Base position: long one unit of each symbol as quoted above (for example
  long EURUSD, long USDJPY). This is the "same positions" of the spec.
* **Candidate sleeve**, return dated t+1: `f_t * r_(t+1) - 0.0006 * |f_t - f_(t-1)|`,
  where `f_t` is the factor at the close of t, `r_(t+1) = C_(t+1)/C_t - 1`,
  and `f` is 0 before the first active day, so the entry is charged.
* **Benchmark sleeve** (fixed size): `k * r_(t+1)` on the same days, where `k`
  is the mean of the symbol's active factors (the "same average size"), with
  one entry cost `0.0006 * k` on the first day.
* Costs: 6 bps per unit of notional traded, the plan's live rule and stress
  level. **Financing is not charged**: no per-symbol financing data exists yet
  (plan, next step 2). Both books hold the same average size, so financing
  would be of similar size in each, but a pass without it is reported as
  "pass pending financing", not as a pass.
* Portfolio: each day, the equal-weight mean of the sleeves active that day,
  separately for the candidate and the benchmark.

## Measures

* Net Sharpe: mean / standard deviation of daily portfolio returns, times sqrt(252).
* Maximum drawdown: of compounded equity, as a fraction.
* Trades: candidate sleeve-days with `|f_t - f_(t-1)| > 0.01`, the entry included.
* Halves: the candidate's portfolio days split at the middle observation.
* Deflated Sharpe: `ml.validation.selection_bias.deflated_sharpe` on the
  candidate's daily net returns, autocorrelation adjusted, with
  `n_trials` = the number of distinct trial configurations in every
  `docs/audit/evidence/gate_m_trials.jsonl` on every `origin` branch at run
  time, plus this trial (96 + 1 = 97 when this file was written), and the
  trial Sharpe variance taken over those same trials. The trial is appended
  to this branch's ledger before the DSR is computed. The DSR using only this
  branch's ledger is reported too.

## Pass bars (all must hold; set before the run)

1. Deflated Sharpe probability >= 0.95 with the full trial count.
2. Candidate net Sharpe > 0.5.
3. At least 100 trades.
4. In each half: candidate net Sharpe > 0, and candidate Sharpe > benchmark Sharpe.
5. Candidate maximum drawdown no worse than 1.5 times the benchmark's.
6. Candidate Sharpe > benchmark Sharpe over the whole period (the spec's
   definition of success: a higher risk-adjusted return than fixed size).

A miss on any bar stops idea 1. There is no second run with new settings.

## Related trials already in the ledger

A3_VolManaged_MM2017, B4_VolTarget_vs_EqualRisk, T0 and T0b (2026-11-30)
scaled books by a trailing EWMA volatility on the Dukascopy data. This trial
differs in the forecast (T10's Log-HAR), the data (FRED, frozen gold,
Coinbase), the costs (6 bps) and the per-symbol long positions, so it is a
new configuration and counts as one more trial.

## Out of scope

No model is trained, registered or promoted. Nothing is wired to paper or live
trading, and `RISK_VOL_TARGETING_ENABLED` is untouched. The sealed window is
not read.
