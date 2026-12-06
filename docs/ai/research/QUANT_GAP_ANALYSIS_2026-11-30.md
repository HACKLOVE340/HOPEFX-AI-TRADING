# Gap analysis: published trend/premia pipelines vs ours (2026-11-30)

Sources:
- the four replications and the premia study (`QUANT_PREMIA_REPLICATION_2026-11-30.md`);
- rounds 1–3 and C1 (`QUANT_RESEARCH_2026-11-30*.md`);
- the papers' specifications, abstracts read at source for arXiv:1904.04912 and 2105.13727 (others not opened).

Each item is measured here or marked as reasoning. Ranked by how much it is likely to matter.

## Ranked: what we lack, what is wired wrong, what to add

1. **Universe breadth (lack, highest impact).** Published trend and premia results rest on 25–60
   diversified futures (rates, equity indices, commodities, FX). We have 9 instruments: 6 USD-linked
   FX/metals series, which are highly correlated through the dollar, and 2 crypto. Measured here:
   every non-crypto sleeve of every trend rule is negative over 2005–2024. Add rates futures, equity
   indices and energy proxies (the bunqi mirror lists US-T-note, SPX500, WTI, Brent and natgas CFDs;
   licence status as for the other mirrors).
2. **Direction-classifier framing (wired wrong).** Our ML lane predicts next-day up/down with
   accuracy against majority. The literature that works sizes positions continuously: a vol-scaled
   signal, judged on costed Sharpe. Measured: 49 classifier trials gave no skill, while the
   rule-based continuous-sizing books reach Sharpe 0.2–0.65 before deflation. Re-target the ML lane
   to forecast the sign × magnitude of vol-normalised returns, and score it on portfolio Sharpe.
3. **Horizon (wired wrong).** Our labels are 1–5 days. Trend premia live at 1–12 months, and C1
   showed daily direction is close to noise. Add monthly-horizon targets.
4. **Portfolio construction (lack).** There is no portfolio layer: every lane scored one symbol or
   a pooled classifier. Measured: portfolio vol targeting cut drawdown from −1.83 to −0.46 (B4).
   Add an equal-risk book with portfolio vol targeting as the platform's default sizing layer,
   behind the existing risk gates.
5. **Carry and rate data (lack).** FX carry, a core premium in this literature, is UNMEASURED: we
   hold no foreign short rates. Add BIS/ECB/BoE/BoJ/SNB/RBA policy or 3-month rates. Their terms
   must be read first, and FRED is non-commercial.
6. **Costs (unmeasured).** Every result uses an assumed 2.5 bps round trip. Real spreads by symbol
   and hour are unmeasured (Exness terms pending). Turnover here is 0.2–1.7 units a day, so the
   cost assumption decides TSMOM-1m versus SMA-type rules.
7. **Validation (mostly in place; one gap).** We have purged walk-forward, Holm, PSR, DSR with a
   ledger-wide N, and a frozen split. Gap: there is no live or paper-forward stream yet. The C1
   recorder exists but has no forward feature feed. Wire `ml.forward.features.build` to a monthly
   mirror refresh.
8. **Data depth (lack).** The approved H1 history starts in 2005 (crypto from 2016 and 2020), while
   MOP use 1985 onwards. Short crypto history makes the crypto results look better than a full
   cycle would support (Faber's crypto edge is one bull-dominated sample).
9. **Training gate for sequence models (process).** Deep Momentum Networks and changepoint models
   need a new owner gate (Gate B is scoped to the C1 fit). They should only be tried after items
   1–4, because they rest on the same vol-scaled framework.
10. **Mixed-source bookkeeping (minor).** XAG comes from the bunqi mirror and the rest from
    approved sources. One source per symbol is respected, but cross-source checks exist only where
    both sources overlap.

## What not to add

- More direction features on daily FX: 3 rounds and 49 trials say there is nothing there to find.
- Vol-managed (Moreira-Muir) scaling per asset on FX and crypto: measured worse than unmanaged.
