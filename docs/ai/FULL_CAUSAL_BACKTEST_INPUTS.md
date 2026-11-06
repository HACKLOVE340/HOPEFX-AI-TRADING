# Full causal backtest: input contract

Owner: owner. Script: `scripts/run_full_causal_backtest.py`.

## What changed

The script used to read and write fixed VPS paths under `/home/ubuntu/jobs/`.
Those paths are gone. The script now takes every input and output location from
one environment variable:

- `HOPEFX_BACKTEST_INPUTS`: the root directory that holds the job directories.
  It is required. If it is unset, the script exits at start with a message and
  reads nothing.

Under that root the script expects:

| Path under the root | Used for |
|---|---|
| `nlp-alternative-archive-20261025T0500Z/rss_google_news_archive.jsonl` | NLP archive input |
| `shared-rl-stores-20261025T0152Z/` | shared-learning stores |
| `retrain-batched-14-symbol-20261024T175700Z/models/` | calibration root |
| `retrain-full-agents-14-symbol-20261024T174241Z/models/` | calibration root |
| `full-causal-backtest-20261025T0511Z/` | output directory (created if missing) |

The job directory names are kept from the VPS run so a run can be matched to
its inputs. They are plain names and carry no secrets.

## What this does not establish

- It does not make the backtest reproducible on its own. The inputs still have
  to be present under the root, and that data sits on the VPS, which is not
  reachable from this sandbox.
- Committed evidence `data/full_causal_backtest_20261025.json` shows
  `promotion_state: blocked`, 0 eligible symbols and RL unavailable. Nothing in
  this change alters that result.

## Run

```
export HOPEFX_BACKTEST_INPUTS=/path/to/jobs
PYTHONPATH=. python scripts/run_full_causal_backtest.py
```

`PYTHONPATH=.` is needed when running from `scripts/`, so the `ai` and `ml`
packages import.
