# RL OOF evidence: generator and validator

Status: **candidate-only tooling. Not a promotion path.** Nothing here writes a
serving pointer, retrains a model, or changes what the live system trades.

## What it is

Two scripts turn the persisted shared-learning bundles into chronological
out-of-fold (OOF) prediction records, and check those records before anyone
uses them as evidence.

| Script | Role |
|---|---|
| `scripts/generate_rl_oof_predictions.py` | Reads `ml_prediction` events with `payload.role == "oof"` from a per-symbol bundle store and writes JSONL records plus a manifest. |
| `scripts/validate_rl_oof_evidence.py` | Fail-closed check of the records and manifest. Writes a machine-readable JSON report. |

Neither script imports TensorFlow, PyTorch, or Stable-Baselines3.

## Local run (no VPS)

The VPS is not reachable, so the chain was run on the repo's own local data.
This is **a daily (D1) run on XAUUSD only**, not the H1 production run. It shows
the plumbing and the promotion gates work end to end. It is not model evidence.

```bash
python scripts/generate_shared_learning_bundles.py \
    --input-dir /home/user/rl-local/candles --timeframe D1 \
    --stores-root /home/user/rl-local/stores --out-root /home/user/rl-local/bundles \
    --symbols XAU_USD GC_F --since 2020-01-01
```

- Input: `data/XAUUSD_40Y.csv` rows from 2020-01-01 onward. This is the window
  `CLEAN_SINCE` in `ml/cached_series.py` marks as containing no impossible bars. The
  unclamped file was used. Nothing was reconstructed.
- Result: XAU_USD persisted, 1567 daily bars, 2020-01-02 to 2026-03-25, 3394
  events. GC_F reported `missing_input`, because no GC_F candle file exists here.
  It is not invented.
- The RL OOF generator then wrote 601 chronological records. The validator
  returned `pass_with_warnings`, with no failures. The only warning is the
  source-stamp warning below.

The generator no longer has any host-specific default path. Every input and
output is a required argument. `--code-revision` defaults to the git HEAD of this
repo, and a bundle is refused without a 7 to 64 character hex revision.

## Inputs

- A per-symbol store `<store>/<SYMBOL>.sqlite3`, written by
  `DurableExperienceStore.persist_bundle`, under tenant `hopefx:<SYMBOL>`.
- The bundle `manifest_id` (`--dataset`).
- `final_oos_start` from that manifest. The generator refuses without it.

The generator reads the events with an uncapped, read-only SQLAlchemy query.
`DurableExperienceStore.list_events` is capped and has no offset, so it cannot
page through a full bundle.

## Run

```bash
python scripts/generate_rl_oof_predictions.py \
    --sqlite /path/to/XAU_USD.sqlite3 --tenant hopefx:XAU_USD \
    --dataset <manifest_id> --symbol XAU_USD --timeframe H1 --out out_dir

python scripts/validate_rl_oof_evidence.py \
    --records out_dir/rl_oof_predictions.jsonl --manifest out_dir/rl_oof_manifest.json \
    [--config thresholds.json] --out out_dir/validation.json
```

Exit codes from the validator: `0` pass or pass_with_warnings, `1` fail,
`2` blocked. A missing report counts as blocked, not as passed.

## What the generator refuses

- no `final_oos_start` in the manifest
- a probability that is not finite or is outside [0, 1]
- a missing `model_sha256` for a fold

Each record's `available_at` is set to its decision time, not to the source
bar's time. A reward whose horizon reaches into the final OOS suffix is
excluded.

## What the validator checks

Checksum match; timezone-aware timestamps; `as_of` and `available_at` not after
the decision time; horizon not after the decision time; reward not inside the
final OOS suffix; decisions in order with no duplicates; probabilities in range;
entropy consistent with the probability; model hashes known; fold provenance
present; minimum fold and record counts; no forbidden feature tokens (`label`,
`target`, `future`, `forward`, `fwd_`, `reward`, `pnl`, `exit_price`,
`lookahead`, `y_true`); a non-empty feature list.

Thresholds come from `--config` and are not hard-coded.

## Known warning (not a leak, but recorded)

The `ml_prediction` event stores `available_at` equal to the source bar's
timestamp. If candle timestamps are bar-open times, that stamp is up to one H1
bar before the bar closes. The validator reports this as
`pass_with_warnings`. It does not block. Whether the candle timestamps are
bar-open or bar-close is **not verified** here; the VPS data was not available
in the sandbox. Confirm the convention on real data before treating the warning
as resolved.

## Verification

- `tests/unit/test_rl_oof_evidence.py`: 16 unit tests.
- `tests/unit/test_rl_oof_end_to_end.py`: one end-to-end test. It builds a real
  bundle from synthetic H1 candles, persists it through `DurableExperienceStore`,
  runs the generator CLI on that SQLite store, and runs the validator CLI on the
  output. It proves the plumbing and the record-level timing (each record's
  `available_at` is no later than its decision time). It says nothing about
  model quality. On this data the run produced 214 records, and the validator
  returned `pass_with_warnings` with the source-stamp warning.
- Gate row `rl_oof_evidence_fail_closed` in `docs/GATE_EVIDENCE.toml`. Injection:
  disabling the `available_at`-after-decision check makes
  `test_available_after_decision_fails` fail on a copied tree (run 2026-10-25).

## Not done

- No RL trainer, no OOF run on the real VPS bundles, and no promotion decision.
  The end-to-end test uses synthetic candles only. The
  The source-stamp warning is confirmed on real pipeline output, not only on the
  fixtures. The two providers the repo fetches from both document bar-open
  timestamps: Twelve Data's `datetime` is "when the bar with specified interval
  was opened" (https://twelvedata.com/docs), and Polygon's `t` is "the start of
  the aggregate window" (https://polygon.io/docs/crypto/ws_crypto_xa). So the
  persisted source stamp is probably one H1 bar early. The VPS candle CSVs were
  not checked, so the convention for those files is still **not verified**. The
  owner chose to verify before changing the stamp (2026-10-25). Blocked on VPS
  access. Recommended fix once confirmed: stamp the source at bar close.
- The bundle generator (`scripts/generate_shared_learning_bundles.py`) has hard-coded
  VPS paths and cannot run from the sandbox.
- The RL training crash log referred to in planning was not present in this
  workspace, so no fix for it is claimed.
