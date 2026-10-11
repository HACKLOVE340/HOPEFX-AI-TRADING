# Leakage-safe model evaluation

This workstream provides a **measurement and refusal pipeline only**. It does not
write `ml/saved_models/registry.json`, change `authoritative_version`, create
`current.pkl`, or promote a model.

## Contract

Run the synthetic fixture locally:

```bash
python scripts/evaluate_leakage_safe.py tests/fixtures/leakage_safe/synthetic_fixture.json
python scripts/evaluate_leakage_safe.py --split hidden tests/fixtures/leakage_safe/synthetic_fixture.json
```

The CLI emits a JSON result and exits non-zero when evidence is incomplete or
unsafe. It is paper/local-only: no broker, credentials, network, production
market data, or live-trading path is accessed.

`ml/leakage_safe_evaluation.py` requires:

- a byte hash, stable dataset ID, row count, feature/label/timestamp columns;
- explicit bar interval and target horizon provenance;
- non-empty train, calibration, and held-out splits;
- chronological ordering, unique row IDs/timestamps, and a purge gap of at
  least `bar_interval_seconds * target_horizon_bars` between adjacent splits;
- no feature names containing label/target/future/outcome/return leakage tokens;
- calibration evidence from the disjoint calibration split;
- candidate and champion probabilities evaluated on the same held-out window.

The optional `hidden` split is never inferred from `held_out`; `--split hidden`
explicitly replaces the public held-out window for a second evaluation. The
fixture has deterministic labels, a daily interval, and a fixed SHA-256 recorded
in each CLI result. Any byte change yields a different digest.

## Floors and baselines

The evaluator owns these immutable safety floors; there are no environment
switches that can relax them:

| Control | Floor |
|---|---:|
| Calibration sample count | 100 |
| Expected calibration error | <= 0.05 |
| Brier score | <= 0.20 |
| Candidate lift | strictly greater than 0 over champion and majority baseline |

The authoritative baselines are computed from the labels in the exact held-out
window: always-positive, always-negative, and the majority-class accuracy. A
candidate that ties a baseline is refused. A missing, malformed, non-finite, or
quarantined candidate is refused. A result can say `passed` for comparison
readiness, but `promotion_decision` remains `not_promoted` by design.

## Negative coverage

`tests/unit/test_leakage_safe_evaluation.py` injects overlapping IDs/timestamps,
missing purge gaps, a future feature, insufficient/overconfident calibration,
a quarantined candidate, and a candidate that fails to beat the champion. These
cases must refuse. `docs/GATE_EVIDENCE.toml` records the runtime gate and its
injected defects.

## Integration boundary

A retraining job may produce a candidate artifact and prediction arrays, then
run this evaluator before a separate owner-controlled registry decision. The
current authoritative registry remains unchanged and the known quarantined,
contaminated artifact remains quarantined. This workstream does not claim
statistical profitability, fresh real-market evidence, deployment correctness,
or production/live readiness.
