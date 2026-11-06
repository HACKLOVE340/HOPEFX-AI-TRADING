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

## Verification

The review-only packaging regression tests are in
`tests/unit/test_package_model_bundle.py`. Workflow handoff and artifact tests
are in `tests/unit/test_retrain_workflow_checks_its_own_output.py`. The
registry's atomic per-symbol promotion checks are in
`tests/unit/test_model_registry_symbol_bundle.py`.
