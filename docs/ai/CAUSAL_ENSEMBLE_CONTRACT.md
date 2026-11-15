# Causal Ensemble Contract

Status: implementation scaffold with supervised candidate diagnostics complete; not a serving promotion.

## Purpose

The arena may combine three forecast sources for the same symbol and forecast horizon:

1. **Supervised**: calibrated XGBoost, Random Forest, and optionally LSTM outputs.
2. **RL**: the RL/PPO policy's probability of the same directional event.
3. **NLP**: a timestamped, model-versioned news/macro probability for the same event.

An RL or NLP score is never allowed to replace a missing supervised forecast. Missing,
stale, future-dated, uncalibrated, malformed, or conflicting component output causes
that component to be excluded; if the supervised forecast is unusable, the ensemble
abstains.

## Required component record

Every component must emit the following fields through `ml/causal_ensemble.py`:

- `component`: `supervised`, `rl`, or `nlp`.
- `symbol`, `probability_up`, and the exact `decision_time`.
- `as_of`: the latest timestamp of data used by the component.
- `horizon_end`: the event boundary being predicted.
- `model_version` and a feature/content `feature_hash`.
- `calibration_score` and `quality_score`.
- `stale_after_seconds`.

The contract rejects naive timestamps, `as_of > decision_time`, invalid probabilities,
invalid scores, duplicate component records, and mismatched symbols or decision times.

## Blend rules

The initial bounded weights are supervised `0.70`, RL `0.15`, and NLP `0.15`. Each
auxiliary component is independently capped at `0.20`; auxiliary weight is never
renormalized into a missing supervised forecast. Components must have calibration
score at least `0.70` and be fresh at decision time. A weighted disagreement above
`0.25`, or confidence below `0.20`, returns a neutral abstention with an explicit
reason. The public result is the calibrated ensemble probability, not a raw component
score.

`fit_causal_weights()` fits only on earlier out-of-sample rows and validates on a
later chronological window. It returns the selected weights, Brier score, boundaries,
sample counts, and `contract: causal-v2 (adds explicit component availability: `declared_availability`, per-row `{name}_available`, `excluded_components`, `component_coverage`)`. This is evidence for review; it is not an
automatic promotion authorization.

## RL and NLP training requirements

RL and NLP components must target the same binary event and horizon as the supervised
models. Their training rows require publication/observation timestamps and must be
joined with `as_of <= decision_time`; no future news, reward, label, or macro release
may be visible to the feature row. Calibration and quality reports are component-
specific. Training outputs must be staged with checksums and remain separate from
active serving artifacts until the promotion gate accepts:

- supervised discrimination and calibration;
- RL/NLP calibration and causal timestamp audit;
- ensemble held-out Brier/ECE and disagreement/abstention rates;
- feature/content schema and model-version compatibility;
- unchanged `SIGNAL_ENGINE_SYMBOLS` and serving gate evidence.

The installed RL and NLP libraries are available in the environment. They are not
silently promoted or mixed into live probabilities until they produce these records
and pass the chronological held-out gates.

## Evidence status (2026-10-25)

The 91 calibrated supervised candidate datasets have verified model checksums and
two explicit feature schemas (103 and 106 features). No persisted shared-learning
manifest or durable experience-store database is present for generating the required
RL OOF/final-OOS directional record, so the legacy raw-bar RL path remains refused.

RSS sentiment ingestion now rejects articles without a provider publication or
updated timestamp instead of substituting ingestion time. Historical attachment uses
backward as-of alignment and right-labeled time buckets, so a price row can only see
news published at or before that row. This makes the NLP path causally safe, but it
does not create a historical NLP calibration set from live RSS; publication-timestamped
archive rows are still required before the NLP component can enter the ensemble.

The Finnhub historical forex-news archive probe for 2024-01-01 through 2026-10-24
returned one usable publication-timestamped row, which is retained as an archive
but is below the chronological calibration minimum. Fourteen empty tenant-scoped
SQLite experience stores have been initialized by `scripts/init_shared_rl_stores.py`.
They contain zero manifests and zero events by design; shared-learning manifests
remain blocked until immutable source candles and supervised OOF/final-OOS events
are persisted into those stores.

The candidate-only shared-learning run has now persisted full bundles for all 14
symbols. It generated 29,742 matured labels, 21,971 OOF predictions, 10,987 final-OOS
predictions, and 117,627 immutable learning events. These bundles remain
`candidate_requires_review`; they do not overwrite serving models or alter
`SIGNAL_ENGINE_SYMBOLS`.

The alternative timestamped archive combines Google News RSS with MarketWatch,
Investing.com, and Yahoo Finance RSS. It contains 1,265 deduplicated rows across
219 publication days with zero fetch errors. This is sufficient for archive-level
chronological testing, but provider/source relevance and symbol mapping still
require per-symbol NLP quality gates before promotion.

## Serving-level record (added 2026-11-04)

This document specifies the per-component record the ensemble requires. It is not
the same thing as the record a *served prediction* carries, and the gap between the
two was the `inference-contract` dossier item: the ensemble contract described what a
component must emit, while `InferenceEngine.predict` returned a bare dict and
`ml/robust_predictor.py::PredictionResult` carried no identity.

That half is now implemented by `ml/prediction_contract.py::PredictionContract`,
recorded as ADR 0027. It is frozen and validated, carries the artefact SHA-256 (not a
digest of the version string), the provider chain, the calibrator, the feature-schema
digest and the refusal reason, and `core/signal_engine.py` will not serve a
probability that does not arrive with a verified one.

The two records compose: the ensemble's component record says what went into a
forecast, the prediction contract says what came out and from which bytes. Neither
substitutes for the other.
