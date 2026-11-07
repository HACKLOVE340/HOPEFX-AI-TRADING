# Arena non-production readiness runbook

This runbook prepares evidence for the Arena paper study. It does not promote a model, place live orders, or turn simulation output into account evidence.

## 1. Staging endpoint

1. Copy `config/arena_staging.env.example` into the authorized staging secret/config store.
2. Replace only the non-secret endpoint and authorization-reference placeholders. Inject credentials through the secure secret manager if the paper venue requires them.
3. Keep `APP_ENV=staging`, `BROKER_TYPE=paper`, `PAPER_TRADING=true`, `TRADING_MODE=paper`, `FEATURE_LIVE_TRADING=false`, and `STALE_MODEL_BLOCK=true`.
4. Run from the staging runtime:

```bash
python scripts/verify_arena_staging.py
```

The checker performs GET requests only. A pass proves configuration and endpoint response checks; the named owner must still complete a staging-evidence record (owner, environment URL, check timestamp, per-check outcomes) and copy it to the study result directory without adding secrets. No template file is provided: the record's required fields are listed here so the contract cannot silently drift from a copy.

## 2. Account-specific execution observations

Collect genuine quote/fill records from the authorized paper account for both Coinbase Exchange and Dukascopy. Each filled or partially-filled observation must be one JSON object per line matching `schemas/execution-cost-observation.schema.json`.

Minimum evidence:

- 30 or more filled/partially-filled observations per venue;
- unique observation IDs;
- captured reference quote and fill price;
- order/fill report reference;
- non-secret account reference;
- timestamp, side, quantity, status, fees, and currency;
- raw evidence SHA-256 where available.

Compile the observations:

```bash
python scripts/compile_execution_cost_evidence.py \
  data/dukascopy_cache/arena_paper_study/templates/observations.jsonl \
  data/dukascopy_cache/arena_paper_study/results-final/execution-costs.json \
  --fee-schedule-source 'REPLACE_WITH_APPROVED_FEE_SCHEDULE_REFERENCE' \
  --account-type 'authorized paper account'
```

The compiler refuses placeholders, simulator markers, malformed fills, duplicate IDs, and insufficient venue counts.

## 3. Clean XAUUSD spot dataset

The acquisition contract is: an OANDA-style clean XAUUSD spot series, no session filter, no spread adjustment. The delivered CSV must have exactly:

```text
timestamp_utc,open,high,low,close,volume
```

It must be XAUUSD spot, D1, UTC, and must not be `GC=F`, COMEX futures, month-mean synthetic bars, or forward-filled OHLC. Validate it before training:

```bash
python scripts/validate_clean_xauusd_spot.py \
  /secure/path/XAUUSD_spot_D1.csv \
  --max-age-days 30 \
  --output-manifest /secure/path/XAUUSD_spot_D1.provenance.json
```

The validator checks timestamps, duplicates, OHLC ordering, positive prices, volume, freshness, flat-bar rate, and month-mean matching. Vendor identity, licensing, and spot authorization must be documented separately.

## 4. Train a candidate without touching the active registry

```bash
python scripts/retrain_horizon5.py \
  --horizon 5 \
  --cached-csv /secure/path/XAUUSD_spot_D1.csv \
  --years 6 \
  --oos-years 2 \
  --splits 6 \
  --no-macro \
  --symbol XAUUSD \
  --require-fresh-data \
  --output-dir /tmp/arena-current-candidate
```

Run independent labels, leakage tests, candidate-vs-majority checks, calibration checks, and trade-level P&L checks. Do not copy the artifact into `ml/saved_models/` until the owner reviews the evidence.

## 5. Final study validation

After the five-bar target horizon accrues and the model freeze record is complete:

```bash
python scripts/refresh_arena_holdout.py --as-of YYYY-MM-DD --model-frozen-confirmed
python scripts/validate_arena_paper_study.py
```

A green result means `READY FOR REVIEW ONLY`; it does not authorize live trading or automatic production promotion. The quarantined incumbent remains quarantined and must not be used as training data.
