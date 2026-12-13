# PRE-REGISTRATION: position sizing on scheduled FOMC and CPI days, 2026-12-13

Research only. Nothing here may be registered, promoted, approved or activated, or written into
`ml/saved_models` or any registry. No gate, threshold, kill switch or risk setting changes, and
`RISK_VOL_TARGETING_ENABLED` stays off. This study has **not been run**. The order is fixed: this
file and `events.json` are committed first; a runner is written and committed second; the runner is
run once; results are appended below the separator, and nothing above it changes afterwards. The
sha256 of this file and of `events.json` go into every ledger entry the run makes.

**No return was computed to write this file.** The data loader was called only to confirm each file's
path, row count and first/last date. Nothing in sections 1-7 was chosen after looking at returns on
event days or any other days.

Owner request: on a voice call on 2026-12-13 the owner said yes to "start that test, pre-registered
and honest about costs" (sizing positions around Fed and CPI days), after "We need that edge".

## 0. Sealed window

The frozen test window starting **2024-07-10 00:00 UTC stays sealed.** The runner drops every bar
dated on or after 2024-07-10 immediately after loading, before any return is computed, and refuses
to continue if one survives. The FOMC day 2024-07-31 and the CPI day 2024-07-11 fall after the seal
and are never used. This study does not open the sealed window.

## 1. Data

All daily bars, read only through `ml.cached_series.load_cached_daily(symbol, since=clean_since(symbol))`,
which applies the repository's measured clean-window rule (`ml.cached_series.CLEAN_SINCE`).

| symbol | file the loader resolves today | clean since | expected last bar used | bar convention |
|---|---|---|---|---|
| XAUUSD | `data/frozen/XAUUSD_40Y_frozen.csv` | 2020-01-02 | 2024-07-09 | weekday bars dated by trading date; close time not recorded in its provenance (see section 8) |
| BTCUSD | `data/approved_sources/ohlcv/BTCUSD_D1.csv.gz` (Coinbase Exchange) | 2016-01-01 | 2024-07-09 | UTC calendar days, 7 a week |
| ETHUSD | `data/approved_sources/ohlcv/ETHUSD_D1.csv.gz` (Coinbase Exchange) | 2017-01-01 | 2024-07-09 | UTC calendar days, 7 a week |

* The runner records each file's sha256 and the row count and first/last date it used.
* Returns are close-to-close log returns, r(D) = log(close(D) / close(previous bar)).
* Flat (close-only) bars are kept: the close is a real print and only close-to-close returns are used.
* No other price source is used in any trial.

Descriptive only (section 7): the other symbols in `CLEAN_SINCE` that have committed daily OHLC files
(EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD), if the loader resolves them. They are not trials because no
long-only base position in a currency pair is less arbitrary than its short.

## 2. Event calendar

`events.json` (committed with this file) holds the dates and their sources:

* **FOMC:** the statement day of each **scheduled** FOMC meeting that was held, 2016-01-27 to
  2024-07-31 (68 dates), from federalreserve.gov's historical and current FOMC calendar pages.
  Unscheduled meetings, conference calls, notation votes and the cancelled 2020-03-17/18 meeting are
  excluded, because none was known at the previous close. Statement time is 14:00 ET.
* **CPI:** every BLS CPI news release day, 2016-01-20 to 2024-07-11 (103 dates), from bls.gov's CPI
  news-release archive. Release time is 08:30 ET.
* **Event day:** any date in either list. The union is used; a date in both counts once.
* Both schedules are published well in advance, so an exposure set at the previous close uses no
  information from the event day.
* **Mapping to bars:** the event bar is the bar dated D. 08:30 ET and 14:00 ET fall inside both the
  NY-trading-date gold bar and the UTC-day crypto bar (12:30-13:30 UTC and 18:00-19:00 UTC). If no bar
  is dated D (a gold holiday), that event is skipped for that symbol.

## 3. Base strategy and sizing rules (no parameters chosen from data)

**Base B:** long one unit at all times, close to close, no costs charged (it has no turnover after
entry). This is the repository's own volatility-sizing base (the daily T10 re-test sized a long gold
position), and the buy-and-hold baseline the earlier session study reported.

* **Gold book:** XAUUSD alone.
* **Crypto book:** equal weight of BTCUSD and ETHUSD on each date both have a bar, BTCUSD alone on
  dates before ETHUSD's clean window (2016). Book return = mean of the available members' returns.

Sizing rules applied to a book (exposure is decided at the previous close from the calendar alone):

| rule | exposure on an event bar | exposure on any other bar |
|---|---|---|
| **FLAT** | 0 | 1 |
| **DOUBLE** | 2 | 1 |

FLAT is the "volatility is higher on these days, so step aside" hypothesis. DOUBLE is the
announcement-premium hypothesis (Savor and Wilson 2013; Lucca and Moench 2015, section 9).

**Costs.** Every unit of exposure change is charged half a round trip.
* Primary: **4.1 bp per round trip** (ADR 0077; the paper broker's measured cost,
  `ml/saved_models/paper_evidence.json` `summary.measured_cost_bps_per_trade` = 4.106 bp, 82 trades,
  a simulator's slippage model, not a real venue). A run of consecutive event bars is one excursion:
  FLAT pays one round trip of one unit per run (out at the close before, back in at the close of the
  last event bar), DOUBLE pays one round trip of one extra unit per run. The cost is charged on the
  last bar of the run.
* Stress: **6.0 bp per round trip**, same rule.
* Crypto venues usually charge more than 6 bp for retail taker orders; that is not modelled. Each
  trial's break-even round-trip cost is reported.

## 4. Trials (family of 4)

| ID | book | rule |
|---|---|---|
| **T1** | gold | FLAT |
| **T2** | gold | DOUBLE |
| **T3** | crypto | FLAT |
| **T4** | crypto | DOUBLE |

**Statistic.** ΔSR = annualised Sharpe (mean / sd × sqrt(252), daily net returns) of the sized book
minus that of base B, over the same dates. ×sqrt(252) is used for both books so their annualisation
does not differ; it does not change the sign or the test.

**p-value.** One-sided (H0: ΔSR <= 0) from a moving-block bootstrap over dates: block 20, 2,000
resamples, seed 42; each resample draws the same date blocks for the sized and base series and
recomputes both Sharpes; p = (1 + #{ΔSR* <= 0}) / (1 + 2000).

**Multiple testing.** `ml.validation.multiple_testing.holm_adjust` over T1-T4. A trial that cannot be
measured enters with p = 1.

**Deflated Sharpe.** `ml.validation.selection_bias.deflated_sharpe` on the trial's own daily net
returns (primary cost, autocorrelation adjusted), with N and the trial-Sharpe variance taken from the
**union** of distinct configurations in `docs/audit/evidence/gate_m_trials.jsonl` on this branch and on
every fetched `origin/*` branch, after this run appends T1-T4 (`trial_ledger.append`,
config-hash dedup). The larger N is used; the branch-only figure is also reported.

### Pass rule (all five, per trial; fixed now)

1. Holm-adjusted p < 0.05 at the primary cost;
2. DSR > 0.95 with the union N, at the primary cost;
3. at the stress cost, ΔSR > 0 and its raw bootstrap p < 0.05;
4. ΔSR > 0 at the primary cost in **both halves** of the sample, split at the median scored date;
5. the sized book's maximum drawdown (of cumulative net log return) is **no deeper** than base B's
   over the same dates, at the primary cost. (The daily volatility-sizing re-test T10 failed on
   exactly this.)

A trial that meets all five is a **"propose to owner"** result on development data, not an edge and
not a switch to turn on. Confirmation needs the sealed window (Gate C, the owner's decision) or a
forward window declared in advance (data after 2026-12-13). A pass does not satisfy Gate M and
changes nothing in `risk/`.

## 5. Power, stated before any return is read

Assumptions, not measured here: gold daily sd about 1.0%, about 1,140 scored gold bars of which about
95 are event bars; crypto book daily sd about 4%, about 3,100 scored bars of which about 165 are event
bars.

* FLAT and DOUBLE change the book only on event bars, so ΔSR is driven by the event-bar mean relative
  to its variance. The standard error of the gold event-bar mean is about 1.0% × (an assumed 1.2 event
  vol ratio) / sqrt(95) ≈ **12 bp**; crypto about 4% × 1.2 / sqrt(165) ≈ **37 bp**.
* To reach Holm worst case alpha 0.05/4 at 80% power, the event-bar mean must differ from what the
  base's Sharpe implies by roughly (2.24 + 0.84) × SE: about **37 bp a day for gold** and
  **115 bp a day for crypto**. Gold's ordinary drift is a few bp a day.

**This test has low power.** Unless event days are extreme, condition 1 will fail even if a modest
effect is real. Consequences, declared now: a non-pass is not evidence that no effect exists. Effects
are reported with 95% bootstrap intervals, and only an interval whose upper end lies below a stated
size counts as evidence against that size.

## 6. Run rules

* The runner refuses to run if T1-T4 with these configurations are already in the ledger, if the
  ledger chain does not verify, if a bar on or after the seal survives the cut, or if `events.json`'s
  sha256 differs from the one stated in this file's first commit message.
* A crash before results are written may be fixed and re-run; it must be disclosed, and every number
  from a partial run must match the full run.

## 7. Descriptive outputs (no test, no pass/fail, not in the Holm family)

* Per symbol (the three trial symbols and any FX symbol the loader resolves): count of event bars,
  sd of returns on FOMC bars, CPI bars, other bars, and the ratios; mean return on event and other
  bars with 95% bootstrap intervals. This answers whether volatility is higher on these days in this
  data, which is the premise of FLAT.
* Per trial: gross and net mean daily return, annualised Sharpe, ΔSR with its 95% interval, maximum
  drawdown, number of event runs, break-even cost, by calendar year.
* FOMC-only and CPI-only versions of each rule, reported as numbers, not tested.

Any idea taken from these outputs (for example "FOMC only", "half size", "the day before") is a new
hypothesis that needs its own pre-registration and data it was not drawn from.

## 8. What would make the result invalid

* Any bar on or after 2024-07-10 enters a computation.
* Any change above the separator after the run, or a second run reported instead of the first.
* Event dates, rules, costs, tests or pass conditions changed after any return was seen.
* Bar convention: if the XAUUSD daily close were stamped by its closing UTC date rather than its
  trading date, a 14:00 ET FOMC move could land in the next bar. The file's provenance does not record
  this; it is a stated limitation, not checked by the runner.

## 9. Literature behind the hypotheses

* Savor and Wilson (2013), "How Much Do Investors Care About Macroeconomic Risk? Evidence from
  Scheduled Economic Announcements", Journal of Financial and Quantitative Analysis 48(2): equity
  excess returns concentrate on CPI, employment and FOMC announcement days. Cited from memory; not
  re-read for this file.
* Lucca and Moench (2015), "The Pre-FOMC Announcement Drift", Journal of Finance 70(1): US equity
  returns in the 24 hours before scheduled FOMC announcements. Cited from memory; not re-read.
* Neither paper studies gold or crypto. Repository results that bound expectations: no direction
  edge in about 86 pre-registered trials; volatility is forecastable but daily volatility sizing (T10,
  2026-12-06) failed on drawdown; the gold session test (2026-12-13) failed after costs.

---

## Results

Not run. Results are appended below this line by the run, and nothing above the separator changes.
