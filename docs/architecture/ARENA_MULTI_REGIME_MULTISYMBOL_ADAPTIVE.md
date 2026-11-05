# Arena Multi-Regime, Multi-Symbol Adaptive Model Architecture

**Status:** Design proposal; not promotion-approved

**Scope:** Replace the current single-symbol fixed classifier path that produced the horizon-10 volatility AUC collapse from 0.658/0.720 in earlier subperiods to 0.439 in the final six-month subperiod.

## 1. Design objective

The failure is not primarily a lack of model capacity. The diagnostic model ranked outcomes reasonably in earlier regimes but failed after the regime changed, predicted UP only 36.11% of the OOS rows while the realized UP rate was 58.03%, and still lost to the always-UP baseline. The replacement must therefore do four things explicitly:

1. Share statistical strength across instruments without pooling incompatible raw price levels.
2. Detect regime changes causally and express regime uncertainty.
3. Route among specialist experts and a defensive abstention policy rather than forcing one global mapping.
4. Adapt only after labels mature, with bounded updates, rollback, and symbol/regime-specific promotion evidence.

The architecture must treat **symbol, timeframe, horizon, venue/source, and target definition as part of the model contract**.

## 2. Supported instrument universe

The repository has a **14-symbol configured training universe** in
`ml/symbol_universe.py`:

`XAU_USD, XAG_USD, EUR_USD, GBP_USD, USD_JPY, AUD_USD, NZD_USD, USD_CAD,
USD_CHF, BTC_USD, ETH_USD, CL_F, SI_F, GC_F`.

The currently approved D1 spot/export coverage contains eight symbols:

| Asset family | Symbols |
|---|---|
| Precious metal | XAUUSD |
| Crypto | BTCUSD, ETHUSD |
| G10 FX | EURUSD, GBPUSD, USDCHF, USDJPY, AUDUSD |

The six configured symbols without a matching approved D1 export at this
checkpoint are `XAG_USD`, `NZD_USD`, `USD_CAD`, `CL_F`, `SI_F`, and `GC_F`.
They remain supported by the architecture but are reported as
`missing_approved_exports` and are not silently replaced with Yahoo futures,
synthetic data, or another vendor's instrument. `GC_F` is not interchangeable
with spot `XAUUSD`, and `SI_F`/`CL_F` likewise require their own approved source
and cost contract.

Coverage is not identical. AUDUSD, EURUSD, GBPUSD, USDCHF, USDJPY, and XAUUSD currently end at 2026-10-30 in the approved D1 exports; BTCUSD and ETHUSD have later rows through 2026-11-01. For a common study cutoff, use 2026-10-30 until every participating symbol has a valid, source-approved panel. Do not use the two later crypto rows as a ten-bar forward holdout: they are insufficiently mature for the target and do not create a comparable cross-symbol evaluation window.

The initial production candidate should support D1 and H1 independently. Do not mix D1 and H1 observations in one target or one promotion record.

## 3. Model topology

### 3.1 Shared representation

Create a canonical panel keyed by `(symbol, timeframe, timestamp)` with source hashes and an availability timestamp. Every feature must be causal at the decision bar.

Use three feature blocks:

- **Local normalized features:** log returns, ATR-normalized ranges, realized volatility, volatility-of-volatility, range position, trend strength, volume/flow proxies, and rolling liquidity/spread proxies. Use ratios, ranks, z-scores, and ATR units; never use raw price levels across symbols.
- **Cross-asset features:** cross-sectional ranks of normalized returns and volatility, rolling pairwise correlations, BTC/ETH crypto-cluster state, FX basket breadth, and XAUUSD/FX/crypto relative-strength features. Missing symbols must be masked explicitly; no forward filling across unavailable assets.
- **Symbol metadata:** one-hot or learned low-dimensional embedding for asset family, liquidity tier, quote currency, and session/calendar class. The embedding is static and cannot encode future performance.

The shared encoder should initially be a regularized gradient-boosted model or small MLP with a symbol embedding. Avoid a large deep sequence model until the walk-forward panel has passed the governance gates; the current problem is regime robustness, not model size.

### 3.2 Specialist experts

Train four causal experts on the same feature contract:

1. **Trend expert:** medium-horizon momentum, trend strength, and breakout continuation.
2. **Mean-reversion expert:** distance from rolling value/ATR bands, exhaustion, and range structure.
3. **Volatility-transition expert:** compression/expansion, volatility ratios, range shocks, and flow confirmation. This is the replacement for the current horizon-10 volatility-only candidate, but it must not be allowed to dominate without current-regime evidence.
4. **Defensive expert:** calibrated low-frequency model whose principal action is `abstain`; it may issue a directional signal only when confidence, calibration, and recent regime skill pass.

Each expert has a shared global component plus a symbol-specific residual adapter. The adapter is regularized toward zero using hierarchical shrinkage: symbols with limited history borrow strength from the global component, while symbols with enough mature observations can express a residual.

For a symbol `s`, expert `e`, and regime posterior `q(r | x_t)`, the directional probability is:

```text
p_s,t = sum_e g_e(s, q_t, uncertainty_t) * p_e,s,t
```

The model must also emit `abstain_probability`, `regime_posterior`, and `prediction_entropy`. A high-confidence-looking directional probability is not sufficient if the regime posterior is diffuse or the expert has no recent evidence.

### 3.3 Causal regime encoder

Use a causal regime state with five interpretable dimensions rather than a single opaque label:

- trend: up, down, or range;
- volatility: compressed, normal, or expanding;
- liquidity: normal or impaired;
- cross-asset correlation: clustered or dispersed;
- prior shift: current label base rate relative to the training reference.

Implement the first version with a deterministic state vector plus a causal HMM/hidden-state smoother evaluated only on observations available at `t`. A regime label may be used for routing only after a minimum persistence threshold; this prevents one-bar state flicker.

The regime encoder must have an explicit `unknown/transition` state. During transitions, route weight toward the defensive expert and reduce position size. Never force a specialist prediction merely because the classifier returns a probability.

## 4. Adaptive router

The router is a **calibrated soft gate**, not a hard winner-take-all selector. For each `(symbol, regime, expert)` maintain a decayed scorecard containing:

- mature label count;
- log loss and Brier score;
- AUC with a confidence interval;
- accuracy versus the same-window majority baseline;
- calibration slope/intercept;
- execution-cost-adjusted return and drawdown;
- last update timestamp and data hash.

Use hierarchical shrinkage for small cells:

```text
score(symbol, regime, expert)
  = w_local * score_local
  + w_family * score_asset_family
  + w_global * score_global
```

The weights increase with mature sample count and are capped so a short lucky run cannot take over. Update only after the full target horizon has elapsed. A bounded EWMA update is acceptable for routing statistics; do not online-update the expert weights or labels before maturity.

Router safety rules:

- require a minimum mature count before increasing a specialist's weight;
- cap any one expert's weight, initially at 0.60;
- cap day-over-day weight movement;
- apply an abstention floor during regime transitions and high entropy;
- decay stale regime cells toward global priors;
- immediately fall back to the defensive expert if required features, source freshness, or calibration evidence is missing.

## 5. Target definitions

Do not silently replace the current target. Run targets as separate hypotheses:

- fixed forward return sign at horizons 1, 3, 5, and 10;
- volatility-scaled return sign using an ATR threshold;
- triple-barrier outcome with explicit time barrier;
- direction plus minimum-move `abstain` class.

Each target has a distinct model artifact and promotion contract. The 10-bar unfiltered target that produced the AUC 0.598 diagnostic must be treated as one hypothesis, not as the canonical target.

For multi-symbol work, thresholds must be normalized per symbol using only the training prefix. A single absolute gold-price threshold cannot be reused for BTCUSD or EURUSD.

## 6. Training and validation protocol

Use expanding chronological, purged walk-forward evaluation with a common date boundary whenever symbols have overlapping coverage.

For every fold:

1. Fit feature scaling, target thresholds, regime state calibration, expert weights, and router parameters only on the fold's training prefix.
2. Purge rows whose forward labels reach the test boundary.
3. Evaluate every symbol separately and then pool out-of-sample rows.
4. Keep a completely untouched final forward holdout after the latest approved data cutoff. It must be new data, not a slice of the 2024-10-30–2026-10-30 OOS window.
5. Recompute labels independently from raw OHLCV and verify exact row/hash alignment.

Use a two-level selection process:

- **Inner selection:** choose expert hyperparameters and router regularization by purged CV on the training prefix.
- **Outer evaluation:** select no configuration using the final OOS or forward holdout.

Run leave-one-symbol-out diagnostics to measure whether the pooled model is learning transferable structure or simply benefiting from one dominant asset. Also run leave-one-regime-out diagnostics so a regime that disappears from one symbol cannot silently dominate the pooled model.

## 7. Promotion gates

Promotion is per model contract and must not be granted merely because pooled N is large.

### Per-symbol gates

For every symbol with sufficient mature observations:

- accuracy strictly above the same-window majority baseline;
- moving-block AUC lower confidence bound above 0.5;
- Brier score and calibration slope within predefined limits;
- no material degradation in the latest regime block;
- positive cost-adjusted expectancy after real account-specific execution evidence;
- no target, source, symbol, or timeframe mismatch.

If a symbol lacks enough observations, it is `insufficient_evidence`, not a pass.

### Pooled gates

The pooled report may support a portfolio-level decision only after the per-symbol gates pass. Report both raw and effective sample size; correlated BTCUSD/ETHUSD and correlated FX pairs must not be treated as independent evidence for uncertainty calculations. Use cluster-aware bootstrap by date and asset family.

### Regime coverage gate

A model cannot be promoted if its performance is supported by only one regime. Require minimum mature evidence in trend, range, compression/expansion, and transition states, or explicitly restrict its serving contract to the regimes it has proven and route all other states to abstention.

### Operational gates

Retain the existing Arena requirements for fresh approved data, serving provenance, account-specific execution costs, authorized staging evidence, and P&L reconciliation. The registry should record `symbols`, `timeframe_s`, `target_horizon_bars`, target definition, expert set, regime schema version, router schema version, source manifest hash, and all per-symbol/per-regime metrics.

## 8. Rollout plan

### Phase A — data and contract

Build a canonical multi-symbol D1 panel for the eight approved symbols, normalize symbol identifiers, verify coverage, and add panel-level source hashes. Keep the common cutoff at 2026-10-30 until a fresh export is available.

### Phase B — offline experts

Train the four experts with fixed, predeclared target definitions. Produce per-symbol and per-regime OOS ledgers. No online adaptation and no registry changes yet.

### Phase C — causal router

Add the regime encoder, soft router, shrinkage scorecards, abstention behavior, and transition handling. Unit-test future-bar invariance, target maturity, missing-symbol masking, and router weight caps.

### Phase D — forward holdout

Refresh all symbols with an approved post-cutoff export. Reserve the new forward period before inspecting results. Evaluate each symbol, asset family, regime, and pooled cluster-aware metrics.

### Phase E — paper staging

Run the complete router in paper mode with shadow predictions first. Collect genuine account-specific quote/fill observations by symbol and regime. Compare predicted versus realized costs and verify that the router's abstentions and symbol isolation work after restart.

### Phase F — restricted promotion

Promote only a model whose exact contract passes the per-symbol, regime-coverage, pooled, execution-cost, staging, freshness, and reconciliation gates. Start with the symbols and regimes that pass; leave all other symbols in shadow or abstain mode.

## 9. Failure modes this design prevents

- **Final-regime collapse:** detected by latest-block and regime-coverage gates; router shifts to defensive/abstain.
- **Cross-symbol leakage:** prevented by symbol-aware panel joins, causal availability timestamps, and leave-one-symbol-out tests.
- **Dominant-symbol pooling:** prevented by per-symbol gates and cluster-aware uncertainty.
- **Small-cell overfitting:** prevented by hierarchical shrinkage and minimum mature counts.
- **Premature adaptation:** prevented by target-maturity timestamps and delayed updates.
- **False AUC improvement:** prevented by common untouched forward holdout, accuracy-versus-baseline gate, calibration checks, and cost-adjusted paper evidence.
- **Operational mismatch:** prevented by registry contracts that bind symbols, timeframe, horizon, target, feature schema, regime schema, router schema, and source manifest.

## 10. Existing repository integration points

The implementation can build on the current repository rather than creating a parallel trading stack:

- `backtesting/multi_symbol_backtest.py` already defines multi-symbol backtesting and pooled reporting.
- `ml/features_extended.py` supplies the current extended feature construction and can be wrapped in a symbol-aware panel builder.
- `ml/regime.py` and `ml/regime_conditional.py` contain regime detection/conditional-model primitives that require a causal, multi-symbol evaluation wrapper.
- `strategies/regime_router.py` and `strategies/adaptive_edge_selector.py` provide serving-side routing concepts, but their runtime decisions must be bound to the validated model artifact and registry contract.
- `ml/model_registry.py` already records `symbol`/`symbols`, timeframe, and target horizon; extend the manifest schema with target, regime, router, source, and per-cell evidence hashes.

This architecture should be implemented as an offline research pipeline first. It must not bypass the existing promotion gates or claim that multi-symbol pooling repairs the XAUUSD collapse until the new forward holdout and account-specific operational evidence are available.
