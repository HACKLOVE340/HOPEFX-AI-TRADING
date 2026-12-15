# Results: volatility-targeted trend study (single run, 2026-12-12)

Pre-registration `PREREG.md` (sha256 `a175130e…`, commit `67bef06a`), run once by
`run_study.py run` (code sha256 in `summary.json`). Development data before
2024-07-10 only; the sealed window was not read. The ten trials were appended
to `docs/audit/evidence/gate_m_trials.jsonl`, whose distinct trials went from
68 to 78.

**Verdict: no development evidence.** No trial passes the pre-registered rule.
Every trial fails rule 1 (smallest Holm-adjusted p is 1.0; smallest raw p 0.16)
and rule 4 (best ledger DSR 0.76 against 0.95).

Net Sharpe is annualised, after 4.106 bp per side. B1 is buy-and-hold, B2 the
vol-targeted long baseline each trial is tested against. "25 bp" is the crypto
stress cost per side. Expectancy is the mean net trade return.

| trial | Sharpe | B1 | B2 | Sharpe at 25 bp | thirds | trades | expectancy | p vs B2 | DSR (N=78) | failed rules |
|---|---|---|---|---|---|---|---|---|---|---|
| T1-XAU-D1 | -0.19 | 0.74 | 0.76 | | -0.72 / -1.36 / 1.50 | 27 | -21.5 bp | 0.91 | 0.02 | 1-6 |
| T2-XAU-D1 | -0.19 | 0.74 | 0.76 | | same as T1 | 27 | -21.5 bp | 0.91 | 0.02 | 1-7 |
| T1-BTC-D1 | 0.93 | 1.09 | 1.12 | 0.90 | 1.05 / 0.75 / 0.99 | 23 | 308 bp | 0.68 | 0.29 | 1, 2, 4, 6 |
| T2-BTC-D1 | 0.58 | 1.09 | 1.12 | 0.54 | 0.00 / 0.63 / 0.99 | 36 | 110 bp | 0.87 | 0.07 | 1, 2, 4, 7 |
| T1-ETH-D1 | 0.43 | 0.67 | 0.72 | 0.38 | -1.04 / 1.61 / 0.80 | 43 | 64 bp | 0.73 | 0.04 | 1, 2, 4, 5 |
| T2-ETH-D1 | 0.46 | 0.67 | 0.72 | 0.41 | -0.92 / 1.66 / 0.80 | 43 | 66 bp | 0.70 | 0.04 | 1, 2, 4, 5 |
| T1-BTC-H4 | 1.39 | 1.08 | 1.14 | 0.99 | 1.14 / 1.77 / 1.26 | 447 | 23.9 bp | 0.33 | 0.76 | 1, 4 |
| T2-BTC-H4 | 1.26 | 1.08 | 1.14 | 0.87 | 0.67 / 1.76 / 1.26 | 360 | 23.9 bp | 0.44 | 0.63 | 1, 4, 7 |
| T1-ETH-H4 | 1.28 | 0.63 | 0.71 | 0.92 | 1.12 / 1.88 / 0.88 | 377 | 22.1 bp | 0.16 | 0.64 | 1, 4 |
| T2-ETH-H4 | 1.21 | 0.63 | 0.71 | 0.85 | 1.12 / 1.72 / 0.88 | 351 | 21.6 bp | 0.21 | 0.57 | 1, 4, 7 |

What it says, in order of how much it matters:

* **Gold: trend lost money.** 12-month trend on gold lost after costs (Sharpe
  -0.19) while simply holding gold at the same risk made 0.76. Only 3.1 scored
  years exist (the clean window starts 2020), so this is weak in both
  directions.
* **The volatility filter never helped.** It lowered Sharpe on BTC daily and
  both H4 series and was level on ETH daily. On gold it never fired: in the
  scored window gold's volatility never reached the top fifth of its trailing
  three years (the window still held 2020), so T2-XAU equals T1-XAU. That
  duplicate is still counted as a trial in the ledger.
* **Daily crypto trend did not beat holding at the same risk** (BTC 0.93 vs
  1.12, ETH 0.43 vs 0.72).
* **The one lead: 30-day trend on 4-hour crypto bars.** Sharpe 1.39 (BTC) and
  1.28 (ETH) against 1.14 and 0.71 for B2, positive in all three sub-periods,
  positive expectancy even at the 25 bp stress cost, and a smaller drawdown
  than B2. It still fails: p 0.33 and 0.16 before correction, DSR 0.76 and
  0.64. Two series of one asset class over the same 2017-2024 crypto cycle is
  not independent evidence. Hit rate is 32-35%: it is a few large winners.
* Costs: 4.1 bp is measured on gold only. For crypto it is a floor; real
  Coinbase taker fees are often higher than the 25 bp stress for retail.

What this does not change: no model, gate, risk limit or live control was
touched; nothing was registered or promoted. Any follow-up on the H4 crypto
lead needs its own pre-registration, and a sealed-window test needs Gate C.
