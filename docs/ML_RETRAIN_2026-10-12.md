# ML Retraining Report — 2026-10-12

## Command

The requested advanced training workflow was run in an isolated directory so the serving artifact could not be overwritten:

```bash
.venv/bin/python ml/train_advanced.py \
  --years 50 \
  --oos-years 3 \
  --stacking \
  --use-cached \
  --no-download \
  --model-dir /home/ubuntu/jobs/retrain-20261012-oos3 \
  --symbol GC=F
```

The output directory is outside the serving model directory and was not registered or promoted.

## Result

| Metric | Result | Requirement / interpretation |
|---|---:|---|
| OOS accuracy | **0.5540** | Below the live threshold of 0.600 |
| OOS sample size | 509 bars | Three-calendar-year holdout |
| Same-window majority baseline | 0.5501 | The candidate only narrowly beats the baseline |
| Balanced accuracy | 0.5231 | Weak separation |
| OOS AUC | 0.546 | 95% CI `[0.4953, 0.5954]` crosses 0.5 |
| Binomial p-value | 0.0083 | Statistical significance alone is insufficient here |
| Walk-forward accuracy | 0.501 ± 0.026 | Not significant; p=0.8888 |
| Trade-level Sharpe evidence | Unmeasured | Sharpe gate remains blocked |

The dataset sanity check also reported 12.7% flat bars, including a manufactured-gap-fill pattern. The OOS report warned that the candidate predicts up on 81.14% of bars while the OOS window is up on 55.01%; therefore the apparent accuracy is materially affected by prior shift rather than robust predictive skill.

## Decision

The candidate was **not** copied into `ml/saved_models`, registered, promoted, or loaded by the runtime. The existing quarantined model was not replaced. No accuracy, data-freshness, contamination, drift, paper-clock, or live-trading gate was disabled. `FEATURE_LIVE_TRADING` remains off.

The correct next step is to obtain a fresh authoritative spot-XAUUSD dataset, remove or repair the manufactured-gap-fill issue, retrain with a clean chronological holdout, and then require both improvement over the same-window baseline and credible cost-adjusted paper trade evidence before promotion. A result above 0.600 on contaminated or stale data must not be treated as a valid production improvement.
