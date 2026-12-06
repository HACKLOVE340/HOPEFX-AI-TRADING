# How we should have used our assets, checked against Hugging Face (2026-12-06)

Scope: read-only research. Nothing was downloaded beyond model cards, READMEs, small metadata files and directory listings. Nothing was trained or created. All searches used generic terms only.
Status labels: **VERIFIED** means read on the Hub, an arXiv/HF paper page or a licence file on this date. **UNVERIFIED** means not confirmed. **NEEDS REVIEW** means it is a licence or legal question for the owner.

---

## 0. Summary

1. **Stop spending trials on direction. Move the programme to volatility and risk.** Our own results already say this. Direction is null after 45 pre-registered trials, including Chronos zero-shot. |returns| carry about 30x the dependence of returns, and HAR beats persistence. The published evidence agrees:
   - Brini (arXiv 2607.05291, Jul 2026, HF paper page) tested nine time-series foundation models (TSFMs) against HAR/Log-HAR on realized volatility. The 50 assets include **gold (GC futures)**, five FX pairs, CL, NG, corn, ES and 40 stocks. FX and futures data start in Sep 2009.
   - **Only TTM (IBM Granite, about 1M parameters) beats Log-HAR at every horizon**, by about 1.3–1.8% on the QLIKE loss ratio (paper's own figures).
   - An equal-weight average of TTM and Log-HAR enters the Model Confidence Set for 98–100% of assets.
   - The paper's conclusion: "choosing the right architecture matters more than … foundation vs econometric".
2. **We were sitting on a much better volatility target than daily OHLC.** `bunqi/OANDA_XAUUSD_Gold` has **M1 and 5-second** bars, not only H1. Realized variance from intraday bars is the standard input for HAR-family models. My inference, not measured here: it should give a far less noisy target than daily OHLC.
3. **The brief's description of that dataset is wrong.** The Hub shows H1 and M1 from **March 2006 to December 2026**, not "H1 2010–2024". The dataset therefore **crosses our sealed window (from 2024-07-10)**, so any use of it must firewall bars dated on or after 2024-07-10. It still has no licence and no README, so it remains **NEEDS REVIEW**.
4. **Covariate-capable TSFMs exist under Apache-2.0 and run on CPU.** Candidates: `amazon/chronos-2`, `NX-AI/TiRex-2`, `ibm-granite/granite-timeseries-ttm-r2`/`-r3`, `google/timesfm-2.5-200m-pytorch`, `Datadog/Toto-Open-Base-1.0`. **Avoid for commercial use:** `google/timesfm-3.0-pytorch` (non-commercial), `Salesforce/moirai-2.0-R-small` (CC-BY-NC-4.0) and Prior Labs TabPFN 3.5 (non-commercial).
5. **Neither public TSFM leaderboard has a volatility task.** GIFT-Eval and fev-bench rank models on generic forecasting, so their ranks do not transfer to our problem. We must benchmark on our own data.
6. **There is no licence-clean, intraday-timestamped gold news corpus on HF.** Macro release schedules exist (US public domain). Point-in-time COT exists (Apache-2.0). Consensus/surprise values and ETF flows were **not found**.

---

## 1. Q1: Time-series foundation models for volatility and risk

### 1.1 Models (Hub facts as read 2026-12-06)

| Repo | Licence | Size | Last updated | Covariates | CPU feasibility | Notes |
|---|---|---|---|---|---|---|
| `amazon/chronos-2` | Apache-2.0 | 119.5M | 2026-06-05 | Yes: past-only and known-future, univariate and multivariate | Card says CPU-capable. Latency on 4 cores is UNVERIFIED | Context up to 8192, horizon up to 1024. Trained on `autogluon/chronos_datasets` + `Salesforce/GiftEvalPretrain` |
| `amazon/chronos-bolt-small` | Apache-2.0 | 47.7M | 2025-11-21 | No (external regressor only via AutoGluon) | Yes (small) | Chronos-Bolt-S/B were among Brini's nine models; neither beat Log-HAR at all horizons |
| `autogluon/chronos-bolt-base` | Apache-2.0 | 205M | 2025-10-30 | As above | Probably; UNVERIFIED | Brini links `amazon/chronos-bolt-base` |
| `google/timesfm-2.5-200m-pytorch` | Apache-2.0 | 231M | 2025-10-02 | Via the TimesFM covariate API (card). Detail UNVERIFIED | Probably; UNVERIFIED | Pretraining: GiftEvalPretrain, Wikimedia pageviews to Nov 2023, Google Trends to end-2022, synthetic data. **Documented cutoff** |
| `google/timesfm-3.0-pytorch` | **timesfm-non-commercial-license-v1.0** (commercial use only via BigQuery) | 20 layers, dim 1280 | 2026-11-27 | "Variate Attention" | UNVERIFIED | Do not use in a product. Research only, if at all |
| `NX-AI/TiRex-2` | Apache-2.0 | UNVERIFIED | 2026-11-13 | Yes: multivariate, past and future | UNVERIFIED | NeurIPS 2026 oral. Trained on chronos_datasets + `Salesforce/lotsa_data`. Variants `-gifteval-zs`, `-fevbench` |
| `NX-AI/TiRex` | NXAI Community License (Llama-3-style; commercial licence needed only above €100M revenue embedded in a product; attribution "Built with technology from NXAI") | 35M (xLSTM) | 2026-11-13 | No | Likely, given its size | NEEDS REVIEW for commercial use |
| `ibm-granite/granite-timeseries-ttm-r2` | Apache-2.0 | 805K | 2025-02-26 | Exogenous channels supported (TTM design). Detail UNVERIFIED | **Yes, trivially**. Fine-tuning on CPU is plausible | Brini used the "r2.1 release". **The only TSFM that beat Log-HAR at every horizon** |
| `ibm-granite/granite-timeseries-ttm-r3` | Apache-2.0 | 1.4M | 2026-07-02 | As above | Yes | Not in Brini. Untested on volatility |
| `Datadog/Toto-Open-Base-1.0` | Apache-2.0 | 151M | 2026-05-14 | Multivariate | Probably; UNVERIFIED | Card: GIFT-Eval CRPS 0.517 / MASE 0.750; BOOM CRPS 0.375 / MASE 0.617 (source: https://huggingface.co/spaces/Salesforce/GIFT-Eval and the card). Toto-2.0 family (4M–2.5B, Jun 2026): licence **UNVERIFIED** |
| `Salesforce/moirai-2.0-R-small` | **CC-BY-NC-4.0** | 11.4M | 2026-01-29 | Yes | Yes | Non-commercial. Research only |
| `thuml/sundial-base-128m` | Apache-2.0 | 128M | 2026-03-09 | No | Probably | In Brini's nine |
| `time-series-foundation-models/Lag-Llama` | Apache-2.0 | 2.4M | 2024-05 | No | Yes | In Brini's nine |
| `NeoQuasar/Kronos-mini` / `-small` / `-base` (+ tokenizers) | MIT | small–base | 2025-09 | OHLCV K-line native | Yes for mini/small | Financial model trained on 45 exchanges including FX and futures. **Pretraining "up to June 2024"** (arXiv 2508.02739). Claims "9% lower MAE in volatility forecasting" vs ARCH/GARCH (paper's own number). Gold not mentioned |

### 1.2 What the volatility literature on HF says (numbers quoted from the papers, not re-measured)

- **arXiv 2607.05291** (Brini, Jul 2026), "Forecasting Realized Volatility with TSFMs vs Econometric Benchmarks". https://huggingface.co/papers/2607.05291
  - Data: VOLARE 5-minute realized measures, built from Kibot tick data.
  - Horizons: h=1, 5 and 22.
  - Models: Chronos-Bolt-S, Chronos-Bolt-B, Moirai 2.0-S, Moirai-MoE-S, Lag-Llama, TimesFM 2.5, Toto, Sundial, TTM (r2.1).
  - Results: TTM beats Log-HAR at all horizons by about 1.3–1.8% (QLIKE loss ratio). TTM+Log-HAR equal weight enters the MCS for 98–100% of assets.
  - **Gold (GC futures) is in the sample.** The gold-specific result was not extracted: UNVERIFIED.
  - Replication code: github.com/Alessiobrini/tsfm-rv. VOLARE access terms: UNVERIFIED (not in the excerpt read).
- **arXiv 2505.11163** (Goel et al.): zero-shot TimesFM is not consistently better than HAR; incremental fine-tuning beats it under DM and GW tests.
- **arXiv 2511.18578** (Rahimikia et al.): off-the-shelf TSFMs do poorly on daily excess returns; financial pretraining helps. This is consistent with our null direction result.
- **arXiv 2606.27100**: TSFM gains over a random walk on equity returns are sparse and small.
- **arXiv 2602.19732**: the VOLARE dataset paper (CC-BY-4.0 paper; data at volare.unime.it, **not on HF**).
- **arXiv 2510.13654**: TSFM evaluation leakage through train/test overlap and temporal overlap.
- **arXiv 2607.02623**: TSFMs on electricity prices; discusses contamination and dependence on covariates.
- **arXiv 2509.13906**: TFMAdapter, a covariate adapter for TSFMs.

### 1.3 Leaderboards

- **GIFT-Eval** (`Salesforce/GIFT-Eval` space). The `results/` folder covers many current models: Chronos-2, TiRex, TiRex-2, TimesFM-2.5/3, TTM-R2/R3, TabPFN-TS, Toto-2.0, Moirai2 and others. Kronos was not seen.
  - In `dataset_properties.csv`, the Econ/Fin domain is **M4 only**: no market prices and no volatility.
  - `grouped_results_by_domain.csv` is **legacy** (about 21 old models). Do not cite it as current.
- **fev-bench** (`autogluon/fev-bench` space; `autogluon/fev_datasets`, licence "other"). Its finance-adjacent content is only macro: fred_md_2025, fred_qd_2025 and gvar.
- **Neither leaderboard has a volatility or risk task.** A high rank there is weak evidence for our use case.

### 1.4 Contamination (zero-shot is clean only after a documented cutoff)

| Model | Pretraining cutoff | Implication |
|---|---|---|
| Kronos | "up to June 2024"; trained on FX/futures K-lines | **Any test fold before Jul 2024 is contaminated** if gold or correlated FX/futures were in its corpus (exact corpus UNVERIFIED). Only our sealed window (from 2024-07-10) is clean, and only barely |
| TimesFM-2.5 | Pageviews to Nov 2023, Trends to end-2022, GiftEvalPretrain | Documented. Whether GiftEvalPretrain contains any gold series is **UNVERIFIED** |
| Chronos-2, TiRex-2, Toto, TTM, Sundial, Moirai | Trained on chronos_datasets / GiftEvalPretrain / lotsa / UTSD | Cutoffs not documented on the cards: **UNVERIFIED**. chronos_datasets includes `exchange_rate` (8 FX series), m4_daily and monash_fred_md, so exposure to FX/macro history is **likely**. Gold exposure UNVERIFIED |

Rule: **treat every pre-2024-07-10 zero-shot TSFM score as optimistic.** For a clean score, either (a) use the sealed window, or (b) report pre-window results only as "possibly contaminated" and never as the deciding evidence.

---

## 2. Q2: Datasets on HF

| Repo | Licence | Size / coverage | Last updated | CPU / disk | Use |
|---|---|---|---|---|---|
| `bunqi/OANDA_XAUUSD_Gold` | **None declared; no README → NEEDS REVIEW** (OANDA data terms apply) | 69.9M rows, 1,849 parquet files, about 1.4 GB. Folders `1/` (M1), `5/`, `5S/` (5-second), `60/` (H1), `D/`. **H1 and M1: 2006-03 to 2026-12.** Each chunk has a `.pod` JSON (row count, first/last candle, "VERIFIED", generated 2026-10-18). Columns time, open, high, low, close, volume | 2026-12-05 | M1 for 2006–2024 is a fraction of 1.4 GB. Exact size UNVERIFIED. Fits within 7 GB disk if filtered by folder | **Realized variance (RV) from M1/5-min returns.** Crosses the sealed window: drop all rows with timestamp ≥ 2024-07-10 at ingest |
| `Henrik404/dukascopy-ticks` | Unknown → **NEEDS REVIEW** (Dukascopy's own terms) | XAUUSD ticks monthly 2016-01 to 2026-03, about 20–70 MB per month; also XAGUSD, EURUSD and others. Schema timestamp, ask, bid, volumes; point=1000 for XAU | UNVERIFIED | Several GB for full XAU history; **only a subset fits in 7 GB** | Independent second source for RV and spread; a cross-check on bunqi |
| `mito0o852/dukascopy-ticks` | None → NEEDS REVIEW | Includes XAUUSD | UNVERIFIED | As above | Alternative mirror |
| `expected-value/dukascopy-ticks` | MIT tag (re-uploader tag; Dukascopy terms still NEEDS REVIEW) | FX majors 2020-04 to 2026-08; **no XAU** | UNVERIFIED | — | FX covariates only |
| `Snail000/Tickmill-XAUUSD-Ticks` | MIT tag, empty README → NEEDS REVIEW | UNVERIFIED | UNVERIFIED | — | Not recommended |
| `ZombitX64/xauusd-gold-price-historical-data-2004-2025` | None (Kaggle origin) → NEEDS REVIEW | Daily-ish | UNVERIFIED | — | Not needed |
| `fokan/xauusd-2009-2026` | Template card, no licence | UNVERIFIED | UNVERIFIED | — | Not recommended |
| `XOOMAR/us-economic-release-calendar` | US public domain (per card) | BLS/BEA/Census/Fed **scheduled** release times in UTC, 2021-01-27 to 2028-02-16 | 2026-12-06 | Tiny | **Event-time volatility** around scheduled releases. Has **no actual or consensus values**. Starts in 2021, so about 3.5 years before the sealed window |
| `TradingLookup/economic-calendar` | CC-BY-4.0 | 222 rows, as of 2026-12-01 | 2026-12 | Tiny | Too short to train on |
| `forexuro/economic-calendar` | CC-BY-4.0 | Under 1K rows | UNVERIFIED | Tiny | Too short |
| `ZipLime/commitments-of-traders` | Apache-2.0 | **Point-in-time**: `report_date` plus `release_at` / `knowledge_date`; 2010-01-05 to 2026-09-08; 762 markets; Legacy, Disaggregated and TFF reports | UNVERIFIED | Small | Weekly COT positioning, as of its knowledge date. **Gold (COMEX GC) coverage UNVERIFIED**, though likely |
| `XOOMAR/cftc-commitments-of-traders` | "other" → NEEDS REVIEW | UNVERIFIED | UNVERIFIED | Small | Alternative |
| `FinzData/cftc-commitments-of-traders` | "other" | Last 12 months only | — | — | Too short |
| `paperswithbacktest/Futures-Weekly-CommitmentsOfTraders` | Gated | UNVERIFIED | — | — | Not checked |
| `autogluon/chronos_datasets`, `autogluon/fev_datasets` | "other" | Benchmark corpora | — | — | Only for understanding contamination |

**Not found** (search terms used): consensus/surprise values ("economic surprise consensus"), gold ETF holdings/flows ("gold ETF holdings"), timestamped gold or macro news ("gold news sentiment", "gold commodity news headlines", "macro news headlines", "financial news timestamp").

---

## 3. Q3: Methods (small financial samples)

| Method | HF-paged evidence | Fit for us |
|---|---|---|
| Tabular FMs vs GBMs | `Prior-Labs/TabPFN-v2-reg` / `-clf`: Prior Labs License 1.1 (Apache-2.0 plus attribution), updated 2026-10-28. Card: "16GB+ RAM, CPU (GPU optional)", which is **above our 15 GB**, so feasibility at our row count is UNVERIFIED. `jingang/TabICL` (TabICLv2): **BSD-3-Clause**, updated 2026-02 (arXiv 2502.05564, 2602.11139). arXiv 2207.08815: trees still beat deep learning on typical tabular data. arXiv 2606.30410: tabular FMs beyond IID data. TabPFN 2.5/2.6/3/3.5 are gated; **3.5 is non-commercial** | A volatility-regression alternative to our HGB, with sub-sampled training. Prefer TabICL for licence and RAM. Treat each as a new pre-registered trial |
| TabPFN-TS | arXiv 2501.02945 (ranks high on GIFT-Eval) | A volatility forecaster with calendar and macro covariates. Same RAM caveat |
| Meta-labelling (López de Prado) | **No HF paper page found** | Use to gate the H1 reversal by predicted volatility/cost regime rather than to predict direction |
| Volatility targeting for sizing | Brini (2607.05291) supplies the forecaster. arXiv 2609.05663: LLM trading agents show no directional edge and **volatility-blind sizing**, which is the failure mode to avoid | Directly uses the 30x |returns| dependence we already measured |
| Conformal intervals | arXiv 2106.00170 (adaptive conformal inference, for non-exchangeable series); 1905.03222 (conformalized quantile regression); 2107.07511 (tutorial) | Calibrated VaR/ES bands around HAR or TSFM quantiles. `ai/forecast/` already has split-conformal; adaptive conformal inference is the upgrade |
| Cautionary example | arXiv 2511.08571: gold-futures trend paper claiming Sharpe 2.88 with max drawdown 0.52% at 15% target volatility | **Implausible on its face.** Use it as a reason for our deflated-Sharpe and sealed-window discipline, never as a benchmark |

---

## 4. Q4: Text and news

| Repo | Licence | Size | CPU | Verdict |
|---|---|---|---|---|
| `ProsusAI/finbert` | **CC-BY-NC-SA-4.0** | 110M | Yes | Non-commercial; research only |
| `yiyanghkust/finbert-tone` | No licence tag → UNVERIFIED | 110M | Yes | NEEDS REVIEW |
| `mrm8488/distilroberta-finetuned-financial-news-sentiment-analysis` | Apache-2.0 (weights) | 82M | Yes, fast | Trained on financial_phrasebank, whose own licence (CC-BY-NC-SA) is UNVERIFIED, so the derived weights NEED REVIEW |
| `gtfintechlab/FOMC-RoBERTa` | Gated, CC-BY-NC-4.0 | ~125M | Yes | Non-commercial. Hawkish/dovish for Fed text |
| `SaguaroCapital/sentiment-analysis-in-commodity-market-gold` (dataset) | **CC-BY-NC-ND-4.0** | 10.6K headlines, 2000–2021, **day-level dates only** | — | Its "Past Information" labels mean same-day leakage. Ends 2021. Non-commercial, no derivatives. **Not usable for an intraday signal** |
| `gtfintechlab/fomc_communication` | CC-BY-NC-4.0 | — | — | Research only |
| `ForexNewsRadar/fx-gold-macro-news-predictions-2026` | CC-BY-4.0 | 14 days | — | Vendor sample; too short |
| `Zihan1004/FNSPID` | No tag | Stock news | — | Not gold |

Conclusion: **we have no licence-clean, timestamped gold news source on HF.** A news-sentiment experiment would rest on non-commercial models and day-level labels, and our power analysis already shows daily samples detect only AUC ≳ 0.54. **This is the lowest-priority direction.** Scheduled release times (the XOOMAR calendar) capture most of the "news" effect on volatility without any text.

---

## 5. Q5: What we should have done differently, and the next experiments ranked by expected value per CPU-hour

### 5.1 What went wrong, in hindsight

1. **The wrong target.** Forty-five trials were spent on direction, where the published TSFM evidence (2511.18578, 2606.27100) and our own power analysis predicted a null. The 30x |returns| dependence was the signal, and we only measured it.
2. **The wrong resolution.** We forecast from daily bars while intraday M1/5S bars sat on HF in the same dataset we had already pinned for H1.
3. **The wrong TSFM for the job.** We used Chronos zero-shot for direction. The one published volatility comparison that includes gold says a 1M-parameter TTM, or TTM+Log-HAR, is what beats HAR.
4. **Contamination was not separated from skill.** Pre-window zero-shot scores from models trained to mid-2024 (Kronos) or with undocumented cutoffs cannot count as clean evidence.

### 5.2 Rules that apply to every experiment below

- **Each experiment is a new pre-registered trial** and is added to the trial count N used for the deflated Sharpe ratio.
- **Detectable effect: no invented numbers.** The method is Diebold–Mariano on QLIKE (and MSE on log RV) versus Log-HAR, with Newey–West HAC at lag h−1, and MCS across candidates. The power reference is the published TSFM edge over Log-HAR of **about 1.3–1.8% QLIKE** (2607.05291). A pre-registration must state whether our sample (about 3,700 daily RV observations for 2010-01 to 2024-07, or about 1,150 from 2020) can detect a margin that size. **That power calculation is UNVERIFIED and must be run before the trial.**
- **Holdout plan, two cases:**
  - **(A) The sealed window (from 2024-07-10) is still unopened.** Do model selection with purged walk-forward on data before 2024-07-10 only. Open the sealed window **once**, for the single pre-registered winner versus Log-HAR.
  - **(B) The sealed window has already been opened** (it was "opened once" for one final candidate, so it is likely spent for direction). Then it is no longer a clean holdout for any later model. Choose one:
    - (i) Declare a **new forward holdout** (data arriving after 2026-12-06, e.g. 6–12 months of live paper RV) and seal it now.
    - (ii) Report sealed-window results as **exploratory only**.

  For any TSFM with a cutoff after 2024-07-10, or an undocumented one, a forward holdout is the only clean zero-shot evaluation.
- **Leakage firewall:** drop all bunqi or Dukascopy rows with timestamp ≥ 2024-07-10 at ingest, unless and until the sealed window is opened under (A).

### 5.3 Ranked experiments

| # | Experiment | Hypothesis | HF assets (licence) | CPU feasibility (UNVERIFIED unless stated) | Detectable effect | Leakage risk |
|---|---|---|---|---|---|---|
| **1** | **Build intraday realized variance, then the HAR family (HAR, Log-HAR, HAR-J/HAR-RS)** | RV from M1/5-min bars gives a far less noisy target than daily |r|. HAR on RV beats our current HAR-on-daily | `bunqi/OANDA_XAUUSD_Gold` M1 (**NEEDS REVIEW**); cross-check with `Henrik404/dukascopy-ticks` (**NEEDS REVIEW**) | Minutes. Reading the folder is I/O-bound and HAR is OLS | DM/QLIKE: RV-HAR versus daily-|r| HAR. This is the baseline every later trial needs | Low. Weekends, rolls and spread spikes need cleaning. Firewall at 2024-07-10 |
| **2** | **TTM-r2 (and r3) versus Log-HAR on gold RV, plus an equal-weight TTM+Log-HAR combination** | Replicate Brini's only all-horizon TSFM win, on spot XAUUSD | `ibm-granite/granite-timeseries-ttm-r2` / `-r3` (**Apache-2.0**) | 805K–1.4M parameters, so zero-shot and CPU fine-tuning are trivial | DM/MCS on QLIKE at h=1, 5, 22. Prior margin about 1.3–1.8% | Training corpus cutoff UNVERIFIED, so pre-window scores are possibly contaminated. Use the holdout plan |
| **3** | **Volatility-targeted sizing of an existing exposure** (the evaluation is risk-adjusted, not a direction claim) | Sizing by the experiment 1/2 forecast lowers drawdown and ES at equal exposure; the evidence is the 30x |r| dependence | Same as 1–2 | Seconds | Compare realized-vol tracking error and ES versus constant size. Deflated Sharpe with N including all trials | Low, if forecasts are strictly ex-ante |
| **4** | **Adaptive conformal inference (ACI) VaR bands on the best RV forecaster** | ACI gives calibrated coverage under regime shifts where split-conformal fails | Papers 2106.00170, 1905.03222 (methods, no licence issue) | Seconds | Kupiec/Christoffersen coverage tests; pinball loss | Low |
| **5** | **Covariate TSFMs: Chronos-2 and TiRex-2, with macro (DGS10, DFII10, T10YIE, DTWEXBGS) and cross-asset RV (XAG, EURUSD)** | Known-future and past covariates add something beyond univariate TTM | `amazon/chronos-2`, `NX-AI/TiRex-2` (**Apache-2.0**) | About 120M parameters: zero-shot over about 3,700 points is probably minutes to an hour on 4 cores (UNVERIFIED) | DM/MCS versus the winner of experiment 2 | Cutoffs undocumented, so possibly contaminated. Macro series must be **as-of** (FRED vintages/ALFRED), not revised |
| **6** | **Event-time volatility around scheduled US releases** | A release-day dummy or intraday release window improves next-day RV forecasts | `XOOMAR/us-economic-release-calendar` (**US public domain**) | Trivial | DM versus HAR without it. Only about 3.5 years of data before 2024-07-10, so power is likely low; state it at pre-registration | Low: the schedule is known ahead. Do not add actual values (none are available anyway) |
| **7** | **Meta-label / volatility-gate the H1 one-bar reversal** | AUC 0.528 loses money after 2 bp costs. Trading only in low-spread, high-RV regimes may clear costs | bunqi H1/M1 (**NEEDS REVIEW**) | Trivial | Net-of-cost P&L, deflated Sharpe. **High multiple-testing risk**: one pre-registered gate only | Medium: gate thresholds must be fitted inside the walk-forward |
| **8** | **COT positioning as a slow regime feature for volatility (not direction)** | Extreme managed-money positioning predicts higher subsequent RV | `ZipLime/commitments-of-traders` (**Apache-2.0**; gold coverage UNVERIFIED) | Trivial | DM on weekly or 22-day RV | **Must use `knowledge_date`/`release_at`**, not `report_date` (a 3-day publication lag) |

**Deliberately not recommended:** more direction trials; news sentiment (no licence-clean timestamped corpus, non-commercial models, day-level labels); Kronos on pre-2024-07 data (contaminated by its own stated cutoff); TimesFM-3.0, Moirai-2.0 and TabPFN-3.5 in anything heading for production (non-commercial licences); LoRA fine-tuning of large models (no GPU, and the published winner has about 1M parameters).

**Optional ninth, only if RAM allows:** TabICL (**BSD-3-Clause**) as a volatility regressor against HGB on the 291 causal features. TabPFN-v2's card asks for 16 GB+, which exceeds our 15 GB (UNVERIFIED at our sample size).

---

## 6. UNVERIFIED and NEEDS REVIEW items

- bunqi dataset: licence and provenance (NEEDS REVIEW); exact size of the M1 folder; whether `.pod` "VERIFIED" means anything beyond row counts.
- Dukascopy mirrors: redistribution terms (NEEDS REVIEW).
- All re-uploader licence tags (MIT/Apache on third-party market data) are **not grants from the rights holder**.
- CPU latency and RAM for Chronos-2, TiRex-2, TimesFM-2.5, Toto and TabPFN-v2 on 4 cores and 15 GB.
- TiRex-2 and Toto-2.0 sizes; Toto-2.0 licence.
- Pretraining cutoffs for Chronos-2, TiRex-2, TTM-r2/r3, Toto, Sundial and Moirai; whether GiftEvalPretrain or chronos_datasets contain gold.
- Kronos's exact corpus (whether gold or XAUUSD is included).
- The gold-specific result in Brini (2607.05291) and VOLARE's access and licence terms.
- Gold coverage in `ZipLime/commitments-of-traders`.
- financial_phrasebank licence (and so the derived distilroberta weights); finbert-tone licence.
- Statistical power of our RV sample to detect a 1.3–1.8% QLIKE margin. **Run this before pre-registering experiments 2 and 5.**
- Whether the sealed window is already spent. Case (A) or (B) above applies accordingly.

## 7. Searches that returned nothing relevant

"gold news sentiment", "gold commodity news headlines", "economic surprise consensus", "macro news headlines", "gold ETF holdings", "financial news timestamp". No HF paper page was found for meta-labelling.
