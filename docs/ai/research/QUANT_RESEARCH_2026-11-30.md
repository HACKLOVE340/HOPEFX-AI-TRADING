# Quant research lane — 2026-11-30

Status: **PRE-REGISTRATION** (this section was committed before any real-data run;
`git log` on this file proves the order). Results are appended below it.

## Scope and rules

- Data: `ml.benchmark.data.load_h1` only (Dukascopy FX/XAU, Coinbase BTC/ETH,
  `data/approved_sources/manifest.json`), every bar strictly before
  `FROZEN_TEST_START` = 2024-07-10. The frozen split is not read. Each run logs the
  `H1Bars.sha256` of every symbol it read as the source tag.
- Folds: `ml.benchmark.harness.folds_by_date` (purged expanding walk-forward, 5 folds,
  min_train 500 dates, embargo 5), horizon passed = label horizon.
- Models: only the cleared set in `ml/benchmark/models.py` (logistic, HGB, OLS/HAR,
  ridge) at their fixed settings. No hyper-parameter search.
- Cost: 2.5 bps round-trip per position change (the Gate M figure, `AB_COST_BPS`).
  Strategy P&L is the **daily** P&L of the held position (no overlapping h-day returns).
- Each trial below is appended once to `docs/audit/evidence/gate_m_trials.jsonl`
  (`ml.validation.trial_ledger.append`, config-hash dedup). Failures are recorded too.

### Pass rule (all three, every trial)

1. `ml.oos_skill.skill_over_base_rate_check` on the trial's own label (OOS accuracy >
   always-majority on the same rows AND AUC 95% lower bound > 0.5);
2. Holm-adjusted (`ml.validation.multiple_testing.holm_adjust`) one-sided p < 0.05 over
   **the whole family below**, p from `date_block_bootstrap` (block 20 dates, 2000
   resamples) of the trial's primary difference; NOT_RUN trials are outside the family,
   UNMEASURED enters as p = 1;
3. DSR > 0.95 of the trial's costed daily strategy returns, N = all distinct trials in
   the ledger (`ledger_dsr` convention, recomputed for each trial's own Sharpe).

A dev-only pass is "propose to owner", never "edge": confirmation needs the frozen split.

## Family (declared before scoring)

Common features `DIR` = `ml.trainers.direction.build_features` (12 causal daily features).
Direction label `y_dir5` = close[t+5] > close[t]. Baseline for direction = majority class
of the OOS rows. Sign strategy: long if p >= 0.5 else short, held daily.

| id | unit | idea | features | label | model | primary metric / baseline |
|---|---|---|---|---|---|---|
| Q01 | XAUUSD | vol-regime-conditioned direction | DIR + DIR x one-hot(`reg5_prev` tercile) | y_dir5 | logistic | accuracy − majority |
| Q02 | POOLED | same | same, standardised by symbol | y_dir5 | logistic | accuracy − majority |
| Q03 | XAUUSD | triple barrier (López de Prado 2018, ch.3) | DIR | TB: ±1.0·σ̂ barriers, σ̂ = sqrt(5·mean RV over t−4..t), vertical 5 days, first touch on the **H1 path**; vertical touch → sign of return; class = up-touch | logistic | accuracy − majority |
| Q04 | POOLED | same | same | same | HGB | accuracy − majority |
| Q05 | XAUUSD | meta-labelling on SMA20/50 rule (López de Prado 2018, ch.3.6) | DIR + rule side | meta = rule's 5-day forward return in the rule's direction > 0 | logistic | accuracy − majority of meta label; economic: costed Sharpe of filtered rule vs unfiltered rule (reported, not the pass metric) |
| Q06 | POOLED | same | same | same | logistic | same |
| Q07 | XAUUSD | cross-asset DXY proxy | DIR + USD-index proxy: mean of (−EURUSD, −GBPUSD, −AUDUSD, +USDJPY, +USDCHF) log returns over 1/5/20 days, same-date join only | y_dir5 | logistic | accuracy − majority |
| Q08 | XAUUSD | same | same | y_dir5 | HGB | accuracy − majority |
| Q09 | XAUUSD | HAR vol forecast for **sizing** (risk scaling, not direction) | HAR (`lrv_d,lrv_w,lrv_m`) OOS forecast of next-day log RV | — | HAR/OLS | Sharpe(long × target_vol/σ̂_HAR) − Sharpe(long unscaled), same rows, costed on size changes |
| Q10 | XAUUSD | stacked ensemble (owner request) | OOS predictions of components: logistic-DIR P(up), HGB-DIR P(up), HAR forecast, SMA20/50 rule side; as `peer:<name>` columns | y_dir5 | logistic meta-learner fitted only on level-1 OOS predictions, with a second purged walk-forward over them | accuracy − majority; also reported vs best single component |
| Q11 | POOLED | same | same | y_dir5 | same | same |
| Q13 | XAUUSD | regime-gated stack (owner: complementarity) | Q10 level-1 columns + each × one-hot(`reg5_prev`), forward selection: a component enters only if it raises inner-OOS AUC | y_dir5 | logistic meta-learner, same nested purged split | accuracy − majority; also vs best single component |
| Q12 | XAUUSD | component-skill-weighted ensemble | `ml/component_skill_ledger.json` weights | y_dir5 | weighted average | accuracy − majority |

Complementarity diagnostics for Q10/Q11/Q13 (reported, not extra trials): pairwise
correlation of component errors (|y − p|), per-regime-tercile accuracy of each component,
and the inner-OOS AUC gain of each forward-selection step.

### Declared NOT_RUN (outside the Holm family), with reasons

- **Real-yield proxy (FRED DFII10 / ALFRED first release):** `fred.stlouisfed.org`
  unreachable from this sandbox (HTTP 000 through the agent proxy, 2026-11-30).
- **Gold/silver ratio:** no approved XAGUSD history in `data/approved_sources`.
- **TimesFM-2.5 features / ensemble member:** no TimesFM commit on
  `origin/claude/brave-hamilton-f9ih9s` at 2026-11-30.
- **PPO policy view as ensemble member:** `ml/rl_models/nuclear_decision_ppo.zip` has no
  out-of-fold, per-date historical predictions; producing them needs retraining PPO
  per fold, which is outside this family.
- **Financial-sentiment reading:** no dated historical sentiment series before 2024-07-10
  on disk; it cannot be aligned without look-ahead.
- **Hugging Face time-series / finance models (owner request, survey 2026-11-30 via
  `huggingface.co/api/models`, card metadata read through the API, revision pinned):**

  | repo @ sha (12) | card licence | card training data | verdict |
  |---|---|---|---|
  | google/timesfm-2.5-200m-pytorch @ 1d952420fba8 | apache-2.0 | not on card | owned by the HF agent on brave-hamilton; not duplicated here |
  | amazon/chronos-bolt-tiny @ a0e552de8349 | apache-2.0 | not on card | NOT_RUN: training-data trace pending (coordinator rule) |
  | amazon/chronos-2 @ 29ec3766d36d | apache-2.0 | autogluon/chronos_datasets, Salesforce/GiftEvalPretrain | NOT_RUN: constituent dataset licences not traced |
  | ibm-granite/granite-timeseries-ttm-r2 @ d6a79570cac0 | apache-2.0 | not on card | NOT_RUN: training-data trace pending |
  | AutonLab/MOMENT-1-small @ 411e288267f8 | mit | AutonLab/Timeseries-PILE | NOT_RUN: PILE constituents not traced |
  | Datadog/Toto-Open-Base-1.0 @ 0411ceb27bdf | apache-2.0 | GiftEvalPretrain, chronos_datasets | NOT_RUN: constituents not traced |
  | thuml/sundial-base-128m @ 3212e4256449 | apache-2.0 | UTSD, lotsa_data, chronos_datasets | NOT_RUN: constituents not traced |
  | LG-AI-Research/EXAONE-Forecast-for-Finance-1.0 | other (custom) | — | owner decision (custom licence) |
  | FinGPT/fingpt-forecaster_dow30_llama2-7b_lora | apache-2.0 adapter on Llama-2 (custom base) | — | owner decision; also 7B, not CPU-feasible |
  | FinLang/finance-embeddings-investopedia | cc-by-nc-4.0 | — | never (non-commercial) |

  No HF weights were downloaded: every clean-licence candidate lacks a traced training set,
  which the coordinator made a precondition. They enter the ensemble only after that trace.
- **HF trading mirrors:** not needed for this family; not downloaded.

## Literature (labels: read-at-source only if opened this session)

- López de Prado, *Advances in Financial Machine Learning* (2018), ch.3 triple barrier and
  meta-labelling; ch.7 purged CV — **unverified this session** (not opened; cited from the
  repo's existing `ml/validation` docstrings).
- Bailey & López de Prado (2014), "The Deflated Sharpe Ratio", J. Portfolio Mgmt —
  unverified this session (implemented in `ml/validation/selection_bias.py`).
- Corsi (2009), "A Simple Approximate Long-Memory Model of Realized Volatility" (HAR),
  J. Financial Econometrics — unverified this session.
- Moreira & Muir (2017), "Volatility-Managed Portfolios", J. Finance — unverified this
  session; motivates Q09.
- Holm (1979), Scand. J. Statist. 6(2) — unverified this session.

Web fetch was not used; no claim above is labelled read-at-source.
