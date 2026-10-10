# Prediction-component audit: does every component run, on the right inputs, and count by its skill? (2026-09-25)

> **Status: complete on the worktree branch (finished 2026-10-01); draft until
> merged.** Nothing under
> `ml/saved_models/` or `ml/rl_models/` changed (sha256 of all 44 files identical
> before and after), `registry.json` and `model_checksums.json` are untouched,
> and `python -m ml.verify_model` passes. The staleness gate, the
> stale-training-data guard, the skill-over-base-rate promotion gate and the
> feature-set refusal are unchanged; the fixes extend them to paths that
> bypassed them. Live strategy signals remain off (MASTER_OUTSTANDING §A18).
>
> **Context:** `docs/ai/MASTER_OUTSTANDING.md` §A0 and §A18,
> `docs/audit/2026-09-24-a0-no-edge-investigation.md`,
> `docs/audit/2026-09-25-a0-target-research.md` and
> `docs/audit/2026-09-25-direction-research-2.md`.

## The owner's instruction, and what it had to mean here

"Make sure every prediction component works the right way, including ones
nobody is working on; make sure prediction makes use of everything; don't
remove anything; components must use the right inputs."

The earlier owner decisions stay in force: the gates above must not be
weakened, and live strategy signals stay off until A0 is fixed. So "use
everything" is implemented as: **every component runs or is measured, and
feeds the decision layer with an influence equal to its measured
out-of-sample skill over the base rate — zero until it passes the promotion
rule (`ml.oos_skill.skill_over_base_rate_check`), never a constant.** No
component was deleted.

## Answer in one paragraph

The inventory found **29 prediction components and 3 aggregators** across
four live paths (32 rows below). By execution, before this change: **8
produced a correctly shaped directional output from the right inputs** (the
frame-driven strategies), **17 were broken, constant, unloadable, unwired or
fed the wrong inputs**, the online learner abstained correctly, the nuclear
agent executed by its own approval, **2 added a fixed directional boost with
no record behind it** (the data-layer nudge, the MTF alignment boost), and
**every aggregation point weighted its inputs by fiat** — including the
authoritative decision engine's Phase 2, which let a model that DISAGREED
with the signal approve it. The
worst defects were on the paper engine's path: its scorer
(`AdvancedPredictor`) bypassed the staleness gate and the feature-set refusal
— invisibly, because a second bug made it abstain on every call — and the
hybrid ensemble served a **constant 0.5532** built from three failed
components. After this change every scorer builds the training feature set,
passes the same gates, and reports "did not score" as `None` instead of 0.5,
and every aggregation point uses one skill-weighting rule. **Measured on
clean 2018-2026 data, no component has usable skill:** 10 of 11 strategies
fail the base-rate check, and the one that passes (SMC/ICT, a 2% view rate,
4 more correct bars than always-up) earns a weight of 0.0025, which moves an
aggregate probability by at most 0.0025. Every ML model is either refused
(stale, feature set 1) or has no out-of-sample record. The decision layer
therefore abstains, and now says why.

## How the inventory was taken

By execution, not reading: a scratch probe imported each component, loaded
its artifact through its own loader, ran it on the last 400 bars of clean
daily XAUUSD (`data/XAUUSD_40Y.csv` through `fetch_gold_ohlcv(...,
allow_download=False)`, with `yfinance` import-blocked), and recorded the
output. Wiring was traced from the four entry points that can produce a
trade: `core/signal_engine.py::_tick` (signal loop), `hopefx_engine.py`
(paper engine: `HOPEFXBrain` + `NuclearStrategyAgent`),
`core/decision/HOPEFXDecisionEngine.py` (`/api/decision/tick`), and
`InferenceEngine` (every ML API).

Skill was measured by `scripts/measure_component_skill.py` (committed; writes
`ml/component_skill_ledger.json`): OOS window 2018-03-26 → 2026-03-18
(2,008 bars, 5-bar direction label, base rate 57.9% up), each component's
view at bar t computed from bars ≤ t, mapped to P(up) (HOLD = no view = 0.5),
scored by `ml.oos_skill.oos_skill_metrics` (moving-block bootstrap, block 5).
Because 11 strategies are tested at once, the AUC bound the rule reads is the
**Bonferroni** bound (one-sided α = 0.025/11, 5,000 resamples); the
single-test bound is recorded beside it.

## Inventory — before and after

Legend: **L** = on a live decision path. "Weight" is the influence it has on
a decision after this change (0 until it passes the base-rate rule).

| # | Component | L | Before (measured) | After | Inputs | OOS skill (acc / majority / AUC lo) | Weight |
|---:|---|:-:|---|---|---|---|---:|
| 1 | `ml.live_inference.AdvancedModelPredictor` (scorer behind `InferenceEngine`) | L | Loads, integrity-checked; **refused** (feature set 1). Built the BASE features and zero-filled **93 of 193** (`inst_*` 39, `ri_*` 26, `of_*` 17, `frac_*` 11) | Builds `build_extended_features` (+ data layer) — **3** missing, the retired `inst_poc/vah/val`, which the refusal covers | fixed | registry: acc 0.5734 / 0.5516, **no AUC bound** | 0 |
| 2 | `ml.inference_engine.InferenceEngine` | L | Blocks (177.8 days, stale). A scorer that returned 0.5 **without scoring** was served under the model's version and the 30% online blend turned it into **LONG 0.647** (reproduced) | Abstains `predictor_did_not_score`; online learner blended by skill (0 now), its view reported | fixed | as #1 | 0 |
| 3 | `ml.advanced_predictor.AdvancedPredictor` (paper engine `HOPEFXBrain`, signal-engine path 2, hybrid XGB leg) | L | Loaded the refused model; staleness by **file mtime** → "fresh"; **no feature-set refusal**; base features; variance check on **one row** → abstained `flat_market_low_variance` on **every** call | Abstains `model_stale` (sha-bound age, same as #2) and `feature_set_mismatch`; extended features; variance on the window | fixed | as #1 | 0 |
| 4 | `HybridEnsemblePredictor` (signal-engine path 1, `HOPEFXBrain` blend) | L | Served first whenever it loaded. With every leg failing (0.5 each), the Ridge meta-blender returned a **constant 0.5532**; XGB leg bypassed both gates; callers passed raw OHLCV / a zero-filled array | Legs return `None` when they cannot score; ensemble returns `None` with no leg; XGB leg goes through #3's gates; served only with measured skill | fixed | none recorded | 0 |
| 5 | `ml.lstm_signal_layer.LSTMSignalLayer` | L | Abstains `model_unavailable`: `lstm_signal.pt` does not exist. Blended at `LSTM_SIGNAL_WEIGHT` in TWO places: the signal engine and `HOPEFXBrain`'s own copy | Unchanged; both blends now need measured skill (the `HOPEFXBrain` copy was found in the second pass) | right inputs if trained | unmeasured | 0 |
| 6 | `ml.online_learner.SklearnOnlineLearner` | L | Returns `None` (no fills yet); blended at a fixed **30%** in #2 | Blended by skill (capped at the old 30%); view + weight in every result | fine | unmeasured | 0 |
| 7 | signal-engine stores (anomaly / online / deep ensemble / MTF) | L | All `None` without their feature flags. With the flag on, the online and deep-ensemble stores blended at their **own fixed internal weights**, in `core/signal_engine.py` and in the decision engine's Phase 2 (`_apply_phase_stores`) | Online and deep-ensemble blends need measured skill (`OnlineLearnerStore`, `DeepEnsembleStore`: 0 now, view logged at INFO). Anomaly weighting is unchanged: it only shrinks toward 0.5, a damper rather than a vote | — | unmeasured | 0 |
| 8 | `ml.rl_agent.RLAgent` (`hopefx_ppo`) | – | `stable_baselines3` absent in this venv (it is in `requirements.txt`); artifact exists | Unchanged; recorded | — | unmeasured | 0 |
| 9 | `ml.regime.RegimeDetector` | – | `detect` is **async**; artifact path `./models/regime_hmm.pkl` is relative and absent | **Open** (not directional; see below) | — | n/a | — |
| 10 | `ml.regime_conditional.RegimeConditionalModel` | – | `get_regime_conditional_model()` → `None` (no fitted artifact) | Unchanged; recorded | — | unmeasured | 0 |
| 11 | `ml.robust_predictor.RobustPredictor` | – | Raises "Model not trained" | Unchanged; recorded | — | unmeasured | 0 |
| 12 | `ml.advanced_ai.AdvancedAIEnsemble` | – | **Constant** `direction=0, combined_score=0.0` (untrained) | Unchanged; recorded | — | unmeasured | 0 |
| 13 | `ml.pipeline.MLPipeline` | – | Raises "Model not fitted" | Unchanged; recorded | — | unmeasured | 0 |
| 14 | `ml.get_active_model` → `_predict_basic` (signal-engine path 3) | L | Feeds **9** hand-built features to the **193**-feature active model; raises; falls to base confidence at DEBUG | **Open**, unreachable while paths 1–2 exist | wrong | — | 0 |
| 15 | `NuclearStrategyAgent` (paper engine, parallel source) | L | Every signal its own 30-tick / 5-bar shadow backtest approved was **executed** | Executed only with measured skill; otherwise logged and dropped (fail closed) | live stream | unmeasured | 0 |
| 16 | `StrategyBrain` (aggregator; signal loop, decision engine) | L | Weights = win rate **starting at 0.5**, floored at **0.1**, normalised; all 4 strategies IDLE (A18) | Weights = measured skill, no prior, no floor, from the ledger bound to each strategy's source; result carries the skill aggregate | — | — | — |
| 17 | `HOPEFXBrain._aggregate_signals` (paper engine) | L | Acted on ML-only at 0.8× and strategy-only at 0.7× confidence; hybrid at 0.20 | A leg without measured skill is recorded (`ml_no_skill`, `strategy_no_skill`) and does not act | — | — | — |
| 18 | `HOPEFXDecisionEngine` | L | Phase 2 **replaced** the skill-weighted strategy confidence with the model's `confidence` unconditionally (weight 1 by fiat), and **never read the model's `direction`**: a model saying SHORT at 0.8 approved a BUY at 0.8 (reproduced) | A model view against the signal filters it (`ml_disagrees`); an unskilled model may lower the confidence (veto kept) but not raise it; `ml_skill_weight` on every `DecisionResult`; `status()` reports every strategy's and the model's weight and reason. Stale block unchanged | — | — | — |
| 19 | `BollingerBandsStrategy` | IDLE | `generate_signal(df)` works; `on_bar(dict)` → None | Measured | OHLCV frame | 0.5324 / 0.5792 / 0.4436 | 0 |
| 20 | `BreakoutStrategy` | – | as #19 | Measured | frame | 0.5627 / 0.5792 / 0.4590 | 0 |
| 21 | `EMAcrossoverStrategy` | – | as #19 | Measured | frame | 0.5035 / 0.5792 / 0.4458 | 0 |
| 22 | `MACDStrategy` | IDLE | as #19 | Measured | frame | 0.4861 / 0.5792 / 0.4486 | 0 |
| 23 | `MeanReversionStrategy` | – | as #19 | Measured | frame | 0.5578 / 0.5792 / 0.4684 | 0 |
| 24 | `PullbackStrategy` | – | as #19 (view on 0.3% of bars) | Measured | frame | 0.5792 / 0.5792 / 0.4977 | 0 |
| 25 | `RSIStrategy` | IDLE | as #19 | Measured | frame | 0.5448 / 0.5792 / 0.4581 | 0 |
| 26 | `StochasticStrategy` | – | as #19 | Measured | frame | 0.5428 / 0.5792 / 0.4689 | 0 |
| 27 | `MovingAverageCrossover` | IDLE | **Never signals**: 0 views in 8 years (see open items) | Measured | close stream | 0.5792 / 0.5792 / 0.5000 | 0 |
| 28 | `SMCICTStrategy` | – | Live data dict passes `prices` as floats; the code needs bar dicts → "Insufficient data" | Measured on the input its code requires | bar dicts | **0.5812 / 0.5792 / 0.5025** (single-test 0.5054) | **0.0025** |
| 29 | `ITS8OSStrategy` | – | as #28; 0 views in 8 years | Measured | bar dicts | 0.5792 / 0.5792 / 0.5000 | 0 |
| 30 | `InferenceEngine._get_data_layer_nudge` (news sentiment, order-flow imbalance, trade pressure) | L | Added to the calibrated probability at fixed coefficients, up to **±0.022** — enough to carry 0.54 across a 0.55 threshold — with no out-of-sample record | Computed and reported every call (`dl_nudge_view`, `dl_nudge_weight_reason`); applied (`dl_nudge`) only with measured skill | live orchestrator | unmeasured (`DataLayerNudge`) | 0 |
| 31 | `strategies.adaptive_edge_selector.AdaptiveEdgeSelector` (`HOPEFXBrain` optional override) | – | Injected nowhere in production. When injected, its snapshot carried **adx=0, rsi=50, volume_delta=0** for every bar, so its first gate skipped on every call — on a series rising 3/bar for 200 bars it reported `adx_weak=0.0` (reproduced). Its +0.10 confidence boost was by constant | ADX(14), RSI(14) and volume delta computed from the window (the same trend now reads ADX 100, RSI 100). Boost needs measured skill (`edge_no_skill` recorded otherwise). Routing choice kept: the strategy it routes to is skill-gated itself | fixed (cone: see open items) | unmeasured | 0 |
| 32 | `HOPEFXBrain` MTF alignment boost | L | ×1.15 confidence when the timeframes aligned, by constant | Needs measured skill (`MTFAlignment`; `mtf_aligned_no_skill` recorded otherwise). The ×0.80 divergence cut is a damper and is unchanged | — | unmeasured | 0 |

"IDLE" = registered in the production `StrategyBrain` but never started (A18).
Rows 16–18 are aggregators, not predictors. The ledger's 28 entries are rows
1–8, 10–13 and 15 (the measurable-or-recorded ML/agent components), rows
19–29, and rows 30–32.

**Not voters, and deliberately not weighted:** `ml.signal_scorer` (an
advisory grade written onto the payload; it moves no probability),
`ml.signal_filter` (a gate: it can only block), anomaly weighting (shrinks
toward 0.5), and the MTF divergence cut. Each can only reduce what reaches
execution. Weighting them by skill would mean letting an unmeasured component
*stop* blocking — loosening a filter, which this audit does not do.

## What was fixed (each test-first; red on the pre-fix tree, green after)

Red→green was run by restoring the ten pre-fix source files from the branch
tip (`7d89884c`) and running the two new test files: **19 failed, 9 passed**
before, **28 passed** after. The 9 that pass pre-fix are the rule and ledger
tests for the new module (they could only fail by `ImportError` before it
existed), one positive control, and one guard-still-works test.

| Defect | Test | Fix |
|---|---|---|
| Live scorer zero-filled 93 of 193 features (§A0 "still open") | `test_live_scorer_builds_extended_features_instead_of_zero_filling_them` | `ml.features_extended.build_inference_features`, the training builder, used by `AdvancedModelPredictor` |
| Paper-engine scorer: base features | `test_advanced_predictor_builds_extended_features_instead_of_zero_filling_them` | `AdvancedPredictor._build_features` builds `build_extended_features` |
| Paper-engine scorer: staleness by mtime | `test_advanced_predictor_staleness_is_bound_to_the_bytes_not_the_mtime`, `…calls_the_committed_artifact_stale` | `_is_stale` reads `ml.inference_engine._model_training_time` (sha-bound), `MODEL_MAX_AGE_DAYS`, fails closed; `PREDICTOR_MAX_AGE_HOURS` still applies as the stricter limit |
| Paper-engine scorer: no feature-set refusal | `test_advanced_predictor_refuses_a_model_built_on_an_older_feature_set` | `assert_feature_set_compatible` before scoring |
| Paper-engine scorer: constant abstention | `test_advanced_predictor_does_not_abstain_on_every_call_as_flat` (+ guard kept: `…still_abstains_on_a_genuinely_flat_window`) | Variance checked on the last 20 rows of the window, the newest row scored |
| `InferenceEngine` served a non-prediction | `test_inference_engine_abstains_when_the_scorer_did_not_score` | Abstains `predictor_did_not_score` when the scorer reports it did not score |
| Hybrid constant 0.5532; gate bypass | `test_hybrid_does_not_turn_three_failed_components_into_a_probability`, `test_hybrid_xgb_leg_goes_through_the_gated_scorer` | Legs return `None`; no leg → `None`; meta-blender only when every leg scored; XGB leg through `AdvancedPredictor` |
| Fiat weights, win-rate prior and 0.1 floor | `test_strategy_brain_gives_unskilled_strategies_no_vote`, `…weights_a_skilled_strategy…`, `test_a_default_brain_has_no_win_rate_prior_and_no_weight_floor`, `test_the_production_brain_is_skill_weighted` | `StrategyBrain` weights = ledger skill (default ledger), floor and prior removed; `strategy_performance` still tracked and reported |
| Paper engine acted on unskilled legs | `test_hopefx_brain_does_not_trade_an_unskilled_model` (+ positive control) | Skill gate before `_aggregate_signals`; hybrid blend skill-gated and fed OHLCV |
| Online learner at a fixed 30% | `test_inference_engine_does_not_blend_an_unmeasured_online_learner` | Blend share = `min(0.30, 2·weight)`; `online_probability`, `online_weight`, `online_weight_reason` in every result |
| LSTM blend at `LSTM_SIGNAL_WEIGHT`; hybrid served first | `test_signal_engine_lstm_blend_needs_measured_skill`, `test_signal_engine_does_not_serve_an_unskilled_hybrid` | Both need measured skill |
| Nuclear signals executed on their own shadow approval | `test_an_unmeasured_nuclear_signal_is_not_executed` | Skill gate at the top of `_on_nuclear_signal`, fail closed |
| Weights invisible | `test_decision_engine_status_reports_every_weight_and_why` (written with the code) | `HOPEFXDecisionEngine.status()["component_skill"]`, `StrategyBrain.get_statistics()["skill_weights"]` |
| A test wrote `test_round_trip.pkl.sig` into the real `ml/saved_models/` on every run | `test_with_the_opt_in_a_persisted_learner_round_trips` now asserts the real directory is unchanged | Test uses a `tmp_path` model root |

### Second pass (2026-10-01)

The pass above stopped at the aggregators it had found. Tracing every
remaining site where a number reaches a decision found four more that
weighted by fiat and one fed placeholders. Red→green was run the same way —
the four source files restored to their pre-pass state, the new tests run:
**8 failed, 3 passed** before (the 3 are positive controls: a skilled
agreeing model still sets the probability, an unskilled model can still veto,
anomaly weighting still damps), **all green after**. The `HOPEFXBrain` LSTM
blend was found afterwards, while raising that module's coverage; its test
was red first (an unmeasured LSTM at 0.95 with `LSTM_SIGNAL_WEIGHT=0.5`
turned a neutral model into **LONG**) and green after.

| Defect | Test | Fix |
|---|---|---|
| Phase 2 approved a signal the model voted AGAINST | `test_phase2_an_ml_view_against_the_signal_does_not_approve_it` | Directions normalised (BUY/long, SELL/short); disagreement filters with `ml_disagrees` |
| Phase 2 let an unskilled model replace the strategy confidence | `test_phase2_an_unskilled_model_cannot_raise_confidence`, `…can_still_veto`, `…a_skilled_agreeing_model_sets_the_probability`, `test_phase2_reads_the_real_registry_for_ml_skill` | `HOPEFXDecisionEngine._ml_skill` (registry, `active_model_weight`); weight 0 → `min(base, model)` |
| Online / deep-ensemble store blends at fixed internal weights | `test_signal_engine_store_blends_need_measured_skill[…]` (+ `…anomaly_weighting_is_not_skill_gated`) | `core.signal_engine._store_has_skill` before either blend |
| Data-layer nudge applied by constant | `test_inference_engine_does_not_apply_an_unmeasured_data_layer_nudge` | Applied only with `DataLayerNudge` skill; view and reason reported |
| Edge selector fed adx=0 / rsi=50 / volume 0 | `test_edge_selector_is_fed_the_bar_s_indicators_not_placeholders` | `brain.hopefx_brain._edge_indicators` |
| Edge boost (+0.10) and MTF boost (×1.15) by constant | `test_edge_selector_confidence_boost_needs_measured_skill`; `TestBoostsNeedSkill` in `test_hopefx_brain.py` | Both need measured skill |
| `HOPEFXBrain`'s own LSTM blend at `LSTM_SIGNAL_WEIGHT` | `test_hopefx_brain_lstm_blend_needs_measured_skill` (+ `…applies_with_measured_skill`) | Gated on `LSTMSignalLayer` skill like the signal engine's copy |
| `test_with_the_opt_in_a_persisted_learner_round_trips` failed wherever `HOPEFX_MODEL_HMAC_KEY` was unset (the learner is HMAC-signed on save) | itself | Sets a test-only key through `monkeypatch` |

Existing tests changed because they encoded a defect, each with a docstring
saying what it used to claim: four `StrategyBrain` tests (weights normalised to
1; win rate moves weights), 10 hybrid tests that pinned "abstain at 0.5",
six `_build_features` tests that patched the base builder, and two
`AdvancedPredictor` test files that relied on a just-written file reading as
fresh (the gate is now held open there with an explicit fixture, and tested
for real in the new file). One nuclear routing test holds the new skill gate
open because it tests what a pending order does after execution. In the
second pass, `test_real_dict_prediction_confidence_used` (Phase 2) now holds
a skilled model, and six store-blend tests across
`test_core_signal_engine.py`, `test_signal_engine_functions.py` and
`test_signal_engine_status_report.py` hold `_store_has_skill` open: each
tests the blend arithmetic, which used to apply to any store.

## The aggregation design

One rule, one module, `ml/component_skill.py`, extended into the aggregators
that already existed rather than a parallel one:

* **Weight** = `oos_auc_ci_low − 0.5` if `skill_over_base_rate_check` passes
  (the promotion rule), else exactly **0**. Missing metrics, an unreadable
  ledger, or a component whose **source file (strategies) or artifact bytes
  (models) changed since measurement** → 0.
* **Where weights come from:** strategies and agents from
  `ml/component_skill_ledger.json` (written only by
  `scripts/measure_component_skill.py`, verified by `--check`, which the test
  suite runs); ML models from the model registry's own recorded OOS metrics
  for the active artifact (`active_model_weight`), so promotion and influence
  read the same record.
* **Aggregate:** `p = 0.5 + Σ shareᵢ · min(1, 2wᵢ) · (pᵢ − 0.5)`. `2w` is the
  lower bound of the Gini coefficient, so each vote is shrunk by how far its
  proven ranking skill is from perfect. Plain normalisation would have handed
  a barely-passing sole component its full vote. No weighted vote → abstain
  (`probability: None`) with the reason.
* **Wired into:** `StrategyBrain` (the only weighting it has now), the paper
  engine's `HOPEFXBrain` (ML leg, strategy leg, edge boost, MTF boost),
  `InferenceEngine`'s online blend and data-layer nudge, the signal
  engine's LSTM, hybrid, online-store and deep-ensemble blends, the decision
  engine's Phase 2, and the nuclear agent's execution.
* **Gates are not loosened.** Where a component could only *reduce* what
  reaches execution (a veto, a damper, a filter) it keeps doing so at weight
  0; weight 0 removes only its power to *add* conviction. Every
  place reports the vote, the weight and the reason, so the dashboard/API can
  show why a component is silent (`/api/decision/status` →
  `component_skill`).

### Current weights

All 0 except `SMCICTStrategy` = **0.0025** (see the table). SMC/ICT is not in
the production `StrategyBrain` and is unreachable from `HOPEFXBrain` (its
`StrategyManager` holds no strategies), so today nothing acts on it; if it
did, the Gini shrink caps its effect on an aggregate probability at 0.0025,
below every threshold in the platform. Treat the pass as weak: it rests on a
2.1% view rate and 4 more correct bars than always-up over 2,008, and it
survives the Bonferroni bound by 0.0025.

## Still open — reconciled against the later branch state (2026-10-06)

This section was a snapshot from the prediction audit. Four items below changed
after that snapshot; they are retained here with their current status so an old
backlog reader does not reopen already-repaired defects.

1. **`MovingAverageCrossover` can never signal** (production `StrategyBrain`
   member). Its confidence is `0.5 + 10·|fast−slow|/slow`, evaluated on the
   crossover bar where the MAs are nearly equal, so it is ≈0.5 and always below
   `min_confidence` 0.6: 0 signals in 8 years. Changing that formula changes
   the strategy definition and remains tied to the live-strategy decision in §A18.
2. **`SMCICTStrategy` / `ITS8OSStrategy` still need their required OHLCV-bar
   input on the live path.** The audit measured them on the input their code
   actually requires; the live activation decision remains §A18.
3. **Basic-model fallback contract — contained, not promoted to a fake success.**
   `core.signal_engine._predict_basic` now checks `n_features_in_` and
   `feature_names_in_` before inference and refuses a full-model/9-feature
   mismatch explicitly. A compatible nine-feature fallback artifact is still
   required if this path is meant to contribute rather than abstain.
4. **`ml.regime.RegimeDetector` remains non-serving**: its model artifact is
   absent and it is a regime classifier rather than a directional voter.
5. **The registry-strategy `on_bar(dict)` incompatibility remains coupled to
   §A18.** Do not make live strategy activation depend on adapters that still
   hand a dict to frame/event-oriented implementations.
6. **Cone input itself is repaired; production activation is still gated.**
   `HOPEFXBrain` now has an injected `cone_provider` and a fail-closed
   `_cone_strength()` reader that accepts only fresh, same-symbol, finite ITOS
   evidence. The selector still carries weight zero until it has measured skill,
   and it must not be described as a serving decision component merely because
   the input exists.
7. ~~**`ml.mtf_features._rsi` treated an all-up window as neutral.**~~
   **Fixed.** Completed all-up windows map to 100, all-down to 0 and genuinely
   flat windows to 50; `HOPEFXBrain` uses the same implementation so training
   and live edge indicators no longer disagree on that definition.
8. ~~**Phase 2 store blends mixed directional confidence with P(up).**~~
   **Fixed.** `HOPEFXDecisionEngine` converts directional confidence to
   absolute P(up) before `_apply_phase_stores` and converts it back afterward;
   invalid scale conversions abstain rather than silently blending.
9. **No serving ML model has acquired proven directional edge merely because
   these plumbing defects were repaired.** Promotion still requires the
   measured skill-over-base-rate/AUC-bound gates. A repaired path is not model
   evidence, and those gates must not be weakened to close this backlog.

## Reproduce

```bash
python scripts/measure_component_skill.py --check   # weights == rule, identities match
python scripts/measure_component_skill.py           # re-measure (~50 s), rewrites the ledger
pytest tests/unit/test_component_skill_weighting.py tests/unit/test_prediction_components_use_right_inputs.py
python -m ml.verify_model
```
