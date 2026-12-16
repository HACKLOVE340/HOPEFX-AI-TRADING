# Edge plan idea 2: currency carry (pre-registered 2026-12-16)

Source of the idea, the test spec and the pass bars: the owner's Claude Doc
"HOPEFX edge plan" (2026-12-14), sections "Ideas to test", "Pass bars and stop
rules" and "Test spec for each idea" ("each month, hold the three currencies
with the highest rates against the three lowest, using FRED rates. Charge real
swap costs."). Requested by the owner on a call on 2026-12-16 ("Yes, start it.").

This file is committed **before** the code that runs the trial and before any
rate data is read. The results go in `RESULTS.md` after one run. Nothing here
changes after a result is seen; a second run with any change is a new trial.

## Hypothesis

Holding the three currencies with the highest short-term interest rates
against the three with the lowest, rebalanced monthly, earns a positive
risk-adjusted return after 6 bps trading costs and broker financing, on data
before the sealed window.

## Universe

The eight currencies the platform's seven FX symbols cover: USD, EUR, GBP,
JPY, CHF, AUD, NZD, CAD. XAUUSD, XAGUSD, BTCUSD and ETHUSD are not currencies
with a policy rate and are out of scope for this idea.

## Data (development data only, every observation dated before 2024-07-10)

No paid data. Directive 65 bans Dukascopy data on hosted machines; none is used.

**Spot**, already in the repository (close-only, daily, FRED H.10 noon buying
rates, public domain as recorded by the earlier trials):

| Pair | File | FRED series |
|---|---|---|
| EURUSD | `data/real/multi/EUR_USD.csv` | `DEXUSEU` |
| GBPUSD | `data/real/multi/GBP_USD.csv` | `DEXUSUK` |
| AUDUSD | `data/real/multi/AUD_USD.csv` | `DEXUSAL` |
| NZDUSD | `data/real/multi/NZD_USD.csv` | `DEXUSNZ` |
| USDJPY | `data/real/multi/USD_JPY.csv` | `DEXJPUS` |
| USDCHF | `data/real/multi/USD_CHF.csv` | `DEXSZUS` |
| USDCAD | `data/real/multi/USD_CAD.csv` | `DEXCAUS` |

**Rates**: OECD Main Economic Indicators, "3-month or 90-day rates and yields:
interbank rates", monthly averages, percent per year, as republished on FRED:

| Currency | FRED series |
|---|---|
| USD | `IR3TIB01USM156N` |
| EUR | `IR3TIB01EZM156N` |
| GBP | `IR3TIB01GBM156N` |
| JPY | `IR3TIB01JPM156N` |
| CHF | `IR3TIB01CHM156N` |
| AUD | `IR3TIB01AUM156N` |
| NZD | `IR3TIB01NZM156N` |
| CAD | `IR3TIB01CAM156N` |

Fetched by `fetch_rates.py` from `https://fred.stlouisfed.org/graph/fredgraph.csv?id=<series>`
into `rates/<series>.csv`; the run records each file's sha256 in the ledger.
Licence: the series are OECD data (FRED's notes ask that they be cited as
OECD data); FRED states third-party series remain subject to their owner's
terms. OECD moved to open access in July 2024. The exact licence text was not
read verbatim when this file was written and must be recorded in `RESULTS.md`
by the run; if it forbids this use, the run is not reported as a result.

Rules: rows with no value (`.` or empty) are dropped. Spot uses only the dates
on which all seven pairs have a value (the common dates). Every observation
dated on or after 2024-07-10 is removed before anything is computed, and the
run asserts that none remain.

## Signal (point in time)

* Rebalance dates: the last common date of each calendar month.
* At the rebalance at the end of month m, each currency's signal is its rate
  for month m-1 (a month's average is only published after the month ends, so
  a one-month lag is used). A currency with no value for month m-1 is left out
  of that month's ranking. With fewer than 6 ranked currencies, the book is
  flat for the month.
* Long the three highest-ranked currencies at +1/3 each, short the three
  lowest at -1/3 each. Ties are broken by currency code, alphabetically.
  USD can be in either leg; its weight then funds nothing (it is the
  quote currency).
* The book is held from the rebalance close to the next rebalance close.
  The last holding month ends on the last common date of June 2024; a book
  decided at the end of June 2024 is not held.

## Returns, financing and costs

For each non-USD currency c, the daily return of one unit held against USD
from common date p to the next common date t (d calendar days apart) is

  `s_c(t)/s_c(p) - 1 + (i_c - i_USD) * d / 36500`

where `s_c` is the USD value of one unit of c (the close for XXXUSD pairs,
1/close for USDXXX pairs) and `i` is each currency's rate for the calendar
month of t (the realized financing of the holding period; if that month has
no value, the latest earlier value up to 3 months old is used; if none, the
run stops with an error). This is the broker's tom-next financing model
(OANDA: "Our funding rates for forex consist of a blend of underlying
liquidity providers' tom-next swap rates"); the 3-month interbank rate stands
in for the tom-next rate, which is not published free.

* Book return on day t: `sum over non-USD c of w_c * return_c(t)`, minus the
  broker's admin fee `0.0100 * d / 365 * sum over non-USD c of |w_c|` (OANDA
  US published "average annualised admin fee", "other currency pairs: 1.00%"),
  minus the trading cost on the first day of each holding month.
* Trading cost: 6 bps per unit of notional traded, `0.0006 * sum over non-USD c
  of |w_c(new) - w_c(old)|`, the entry included, the final exit not charged.
* Information only, not a bar: the same book with a 2.00% admin fee.

## Benchmark (for the drawdown bar only)

Long each of the seven non-USD currencies against USD at a fixed weight `k`,
where `7k` equals the candidate's average gross notional (`sum |w_c|` over
non-USD c, averaged over its holding days), on the same days, with the same
spot, financing, admin fee and a single entry cost. This is "simply holding
the same symbols at the same average size".

## Measures

* Net Sharpe: mean / standard deviation of daily book returns, times sqrt(252).
* Maximum drawdown: of compounded equity, as a fraction.
* Trades: currency legs whose weight changes by more than 0.01 at a
  rebalance, the entry included.
* Halves: the candidate's book days split at the middle observation.
* Deflated Sharpe: `ml.validation.selection_bias.deflated_sharpe` on the
  candidate's daily net returns, autocorrelation adjusted, with `n_trials` =
  the number of distinct trial configurations in every
  `docs/audit/evidence/gate_m_trials.jsonl` on every `origin` branch at run
  time plus this trial, and the trial Sharpe variance over those trials. The
  trial is appended to this branch's ledger before the DSR is computed. The
  DSR using only this branch's ledger is reported too.

## Pass bars (all must hold; set before the run)

1. Deflated Sharpe probability >= 0.95 with the full trial count.
2. Net Sharpe > 0.5, after 6 bps costs and the 1.00% financing fee.
3. At least 100 trades.
4. Net Sharpe > 0 in each half.
5. Candidate maximum drawdown no worse than 1.5 times the benchmark's.

A miss on any bar stops idea 2. There is no second run with new settings.

## Out of scope

No model is trained, registered or promoted. Nothing is wired to paper or
live trading. The sealed window is not read. No paid data, no Dukascopy data.
