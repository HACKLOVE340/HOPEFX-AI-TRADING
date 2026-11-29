# Multi-symbol model bundle status and promotion boundary

## Current workflow

The full retrain workflows refresh the approved eight-symbol D1 sources, train
isolated six-year candidates with two-year OOS windows, and run the complete
candidate readiness gate. They then produce a deterministic review archive with
`scripts/ci/package_model_bundle.py`.

The archive manifest identifies the workflow run, source commit, expected
symbols, candidate artifact and source hashes, and each archived file hash. It
is explicitly marked `candidate_only`, `authenticated_provenance: false`, and
`activation_eligible: false`. Packaging does not register models, change the
serving registry, sign the archive, or claim promotion. The workflows continue
to report `promotion_refused`.

For a local, review-only package from a successfully gated candidate directory:

```bash
python scripts/ci/package_model_bundle.py \
  --bundle-dir /path/to/retrain-full \
  --output /path/outside/retrain-full/model-bundle.zip \
  --run-id 123456789 \
  --source-commit <40-character-commit-sha> \
  --source-manifest data/approved_sources/manifest.json
```

The command independently rechecks source freshness, history, approved source
hashes, exact symbol coverage, candidate source/artifact identities, and safe
archive members. It rejects symlinks, unknown candidate files, and archive
overwrite. The zip is reproducible for identical inputs.

## Production promotion is not configured

Do not upload this review archive to a production model directory or treat its
hash manifest as authenticated provenance. The repository does not yet contain
a VPS activation command or a verified transport/reload protocol. Production
activation remains blocked until all of the following are independently
provided and verified:

- Genuine realized-trade evidence bound to every candidate artifact, plus a
  fresh successful P&L reconciliation snapshot. The retrain workflows do not
  produce either and must not synthesize them.
- An authenticated workflow-artifact provenance mechanism checked by both the
  workflow and the VPS-side activation command.
- An operator-provisioned persistent model store outside the deployment
  checkout, mounted read-only to every inference service.
- A fixed, least-privilege staging/activation identity and host-pinned transport;
  no deployment key, Docker access, arbitrary shell, or caller-selected paths.
- A lock shared with the deploy workflow. The current deploy lock is private to
  the deployment state directory and is not shared with a model-promotion
  identity.
- A bounded local-only serving reload and verification that every inference
  process reports the new bundle, with rollback/refusal if verification fails.
- Confirmation that the deployed application revision supports the bundle
  schema and matches the candidate's source revision.

No `model-promotion` Actions environment or associated credentials are consumed
by the current workflows. Do not add them or wire an activation job until the
server-side protocol and evidence sources above exist. Candidate readiness is
not promotion, and neither state enables live trading.

## Where the realized-trade evidence would come from

`ml/verify_model.py::validate_trade_evidence` is a strict reader that has never had a writer. It
recomputes Sharpe from per-trade returns, requires at least 600 trades, an annualization factor of
exactly 10, `net_return == raw_return - cost_return` to 1e-9, unique trade ids, non-zero dispersion,
and a `model_sha256` matching the artifact being promoted. `ml/model_registry.py` adds that the file
must be a regular file sitting *beside* the artifact (a symlink is refused), and re-hashes the artifact
before comparing, so a digest quoted in prose is worth nothing. `gate_d_model_accuracy` has therefore
been red since it was introduced, and the reason is not that nobody could write a JSON file: it is
that nothing in this repository records a paper trade in the shape the verifier reads.

`scripts/paper_evidence_ledger.py` is that recorder.

```sh
# one row per fill the venue actually answered for (append-only, fsynced)
.venv/bin/python scripts/paper_evidence_ledger.py append --json \
  '{"trade_id":"paper-0001","symbol":"XAUUSD","side":"buy","quantity":0.02,
    "requested_price":2000.10,"fill_price":2000.35,"spread_at_fill":0.30,
    "raw_return":0.0012,"cost_return":0.0004,
    "git_sha":"<commit under test>","model_sha256":"<64-hex digest>"}'

# the document the gate reads; lands beside --model-artifact unless --out says otherwise
.venv/bin/python scripts/paper_evidence_ledger.py build --model-artifact ml/saved_models/<bundle>.json

# the study's own numbers (expectancy, profit factor, Sortino, drawdown, bootstrap CI)
.venv/bin/python scripts/paper_evidence_ledger.py rollup

# the 30-day / 200-trade qualification wording, as four named checks; exit 1 when unmet
.venv/bin/python scripts/paper_evidence_ledger.py report --require
```

Every refusal is the point of the tool, and each one is what a reviewer should expect to see:

* a row without `git_sha`, `model_sha256`, `symbol` and `trade_id`, or with a digest that is not 64
  hex characters — an unattributable trade cannot bind a run, so it cannot be evidence;
* `cost_return < 0`, any non-finite number, or a `net_return` that does not reconcile to
  `raw - cost` (refused at write time, when the row can still be named, rather than at promotion);
* a row the venue never answered for: `reconciled` requires both `requested_price` and `fill_price`,
  and unreconciled rows are excluded from scoring and reported as `excluded_unreconciled` instead of
  being quietly priced at what was asked;
* a re-append of the same `trade_id` with different numbers (refused), and with identical numbers
  (counted as `duplicate`, not double-counted);
* rows bound to a different artifact digest or commit than the one being built for;
* fewer than `REQUIRED_TRADES = 600` scored rows. With `--allow-insufficient` the output is redirected
  to `trade_evidence.insufficient.json` and the redirect is announced on stderr, so pointing the
  promotion gate at a 3-trade sample is not achievable by accident.

Two properties to keep in mind when reading its numbers. A sample with zero dispersion returns `nan`
rather than an infinite Sharpe — equal returns in every trade means a broken recorder, not a flawless
strategy. And the verifier's standard-error ceiling means that at `n = 600` a recomputed Sharpe above
roughly 3.16 is *also* refused: an implausibly good result is treated as a measurement failure, which
is the correct handling of a small sample.

**Not yet true, and do not present it as true:** nothing in `api/`, `execution/` or `brokers/` writes
to the ledger. The default `data/paper_evidence/ledger.jsonl` is a target, not a pipeline — there is
no fill handler appending to it, and the directory does not exist in a fresh checkout. Until one is
wired, the gate stays red on promotion attempts, and it should. The P&L reconciliation snapshot named
as a separate prerequisite above is not produced by this script either.

## Verification

The review-only packaging regression tests are in
`tests/unit/test_package_model_bundle.py`. Workflow handoff and artifact tests
are in `tests/unit/test_retrain_workflow_checks_its_own_output.py`. The
registry's atomic per-symbol promotion checks are in
`tests/unit/test_model_registry_symbol_bundle.py`.
