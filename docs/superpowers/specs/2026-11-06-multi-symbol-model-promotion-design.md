# Multi-symbol model promotion design

**Status:** Approved by owner, 2026-11-06
**Date:** 2026-11-06  
**Scope:** Scheduled retraining, candidate evidence, registry promotion, and model
serving selection. This design does not enable live trading.

## Goal

Retrain on the available approved daily histories for multiple instruments and
automatically activate a new per-symbol model bundle only when every candidate
in the bundle passes the existing promotion requirements. A failed, incomplete,
or unverifiable candidate must leave every currently serving model and pointer
unchanged.

The initial bundle is the complete set of instruments with valid daily exports
in `data/approved_sources/manifest.json`: XAUUSD, EURUSD, GBPUSD, USDJPY,
AUDUSD, USDCHF, BTC/USD, and ETH/USD. The 14-symbol training universe is not
proof that all 14 have approved datasets. Unsupported symbols are excluded
until approved, validated histories are available; the workflow must not silently
substitute futures or Yahoo Finance data for spot instruments.

## Current constraints and implementation status (2026-11-06)

- Both scheduled full-retrain workflows now validate the approved eight-symbol
  daily source manifest, train isolated six-year candidates with two-year OOS
  windows, and run source/artifact integrity and bundle-readiness checks.
  Candidates and a deterministic review-only bundle are uploaded as artifacts.
  The bundle manifest explicitly marks it unauthenticated and not activation
  eligible; this implementation does not register or promote candidates.
- `ModelRegistry` currently serves one `active_version` through `current.pkl`.
  Merely storing multiple symbols in candidate metadata does not provide
  per-symbol model selection.
- Registry promotion checks freshness, serving provenance, statistical
  thresholds, skill over the same OOS base rate, P&L reconciliation, artifact
  digest, and artifact-bound realized trade evidence. The workflow does not
  currently create valid realized-trade or reconciliation evidence.
- The convenience XAUUSD training CSV's sidecar says its vendor provenance must
  be supplied separately. Multi-symbol training must use exports whose hashes
  and source records are verified against the approved-source manifest, or fail
  closed.
- `docs/runbooks/model-bundle-promotion.md` records the review package contract
  and the external prerequisites still blocking VPS activation.

## Proposed flow

1. On the scheduled run, fetch or refresh the approved daily exports through
   the existing market-export pipeline, then validate each source, instrument,
   timeframe, date range, row quality, and content hash against generated
   provenance. Do not fetch or train from unapproved symbols.
2. Train one isolated candidate per instrument. Each candidate records the
   exact source hash, instrument, timeframe, target horizon, train/OOS boundary,
   data end, model digest, and OOS metrics. Candidate training must not write
   into the serving model directory.
3. Before any serving-state mutation, validate the entire proposed bundle:
   every configured instrument has a candidate and all existing recency,
   integrity, statistical, base-rate-skill, Sharpe, and realized trade-evidence
   checks pass. Trade evidence must be real, cost-adjusted, and bound to that
   exact artifact; classification bars or fabricated/synthetic evidence do not
   satisfy it. P&L reconciliation remains a required gate and may not be
   replaced by CI-generated claims.
4. Persist a versioned registry mapping each symbol to its active model and
   evidence. Serving resolves the requested symbol to that entry and refuses
   missing, mismatched, stale, or integrity-failed mappings. Preserve the
   current registry and serving contract for existing installations during a
   tested migration.
5. Commit the new bundle state atomically only after all candidates and the
   serving mappings are prepared and verified. If a candidate, validation,
   reconciliation, or pointer update fails, restore or retain the prior
   registry and every prior serving pointer. Report the exact refusal; never
   report a promotion that did not occur.
6. Automated promotion changes model selection only. `SIGNAL_ENGINE_SYMBOLS`,
   live broker configuration, live-trading opt-ins, risk gates, and kill
   switches remain unchanged.

## Persistent VPS activation

The retrain runner is ephemeral; a registry mutation on that runner is not a
production promotion. After the candidate bundle passes local readiness gates,
the scheduled workflow may transfer it to the persistent VPS through a
dedicated model-promotion credential boundary and invoke one fixed,
repository-owned activation command. This is separate from the immutable
code-deployment workflow and may not fetch or reset the VPS code checkout.

The VPS activation command must verify the bundle's exact symbol set, artifact
hashes, source provenance, GitHub workflow/artifact provenance, evidence binding,
freshness, registry gates, and replay identity before changing serving state.
The persistent registry and immutable model artifacts must live outside the
deployment checkout; deployment's `git reset --hard` must not erase a promotion.
The API and trading services mount active model state read-only. No worker may
write active artifacts. A host lock shared with code deployment protects the
activation commit point, which changes one authoritative bundle pointer only
after all files are staged and verified. Keep the old bundle for rollback.

Transport must use pinned host identity and a separate, least-privilege,
forced-command SSH identity, with forwarding and TTY disabled. The host command
ignores client-supplied shell text and accepts only a validated bundle
identifier. It may not use the Docker group or the deployment credential. After
the pointer commit it must request a bounded local-only serving reload and
verify that every inference process reports the new bundle. If persistent
storage, authenticated workflow provenance, a shared deployment lock, or a
bounded reload mechanism is unavailable, activation refuses and reports the
bundle as staged-but-not-active; it must not claim promotion.

The training job has no VPS credentials. A separate activation job may run only
after a successful scheduled retrain or an explicitly full manual run from the
protected `main` branch. It verifies authenticated artifact provenance and exact
source-commit/deployed-schema compatibility. The workflow must refuse activation
if promotion credentials, server-side compatible activation code, persistent
storage, authenticated workflow provenance, reload verification, genuine
trade-evidence, or fresh P&L reconciliation are unavailable. It must not
synthesize evidence, bypass the protected code-deployment process, or mark
deployment/trading as enabled. The current workflow does not produce real
candidate-specific trade evidence or reconciliation, so promotion remains
blocked until those external inputs are available and verified.
Production activation is not run from this repository-editing session.

## Failure and retry behavior

- Missing data, stale data, a bad source hash, missing metrics or trade evidence,
  failed P&L reconciliation, or any failed per-symbol gate is terminal for that
  bundle: no active mapping changes.
- A transient source-fetch failure may be retried by the existing fetch
  mechanism. A repeated workflow run must use fresh source hashes and a unique
  candidate identity; it must not overwrite registered model bytes or silently
  reuse evidence from another candidate.
- Registry/pointer update errors must be observable and must not yield success.
  The prior bundle remains the served bundle.
- CI without authenticated, real reconciliation and realized-trade evidence
  must refuse promotion. No credentials or fabricated evidence are added to the
  repository to make the workflow green.

## Implementation boundaries

- Add a bundle-level promotion operation that validates every candidate before
  changing registry state; do not loop over the existing single-model
  `promote()` method, because partial promotion would violate all-or-nothing
  semantics.
- Store evidence references per candidate and bind every evidence document to
  the candidate digest. Keep existing fail-closed checks; do not lower
  thresholds or make an absent measurement equivalent to zero.
- Update all serving consumers to use the symbol-aware registry contract, with
  regression coverage for legacy registry migration, unknown symbols, stale
  candidates, artifact tampering, partial candidate failure, and atomic
  promotion failure.
- Update retrain workflows and documentation together. A readiness check is not
  a successful promotion; workflow status must distinguish candidate-ready,
  promotion-refused, and promotion-complete states.

## Acceptance criteria

- The full scheduled retrain consumes at least two verified, multi-year
  instrument histories and refreshes the histories so the data-end freshness
  gate remains meaningful.
- Each candidate has independently verifiable source and artifact provenance,
  out-of-sample skill, Sharpe, and artifact-bound realized trade evidence.
- No serving mapping changes unless every member of the configured promotion
  bundle passes every existing gate.
- Injecting a failure at each bundle-validation and activation boundary proves
  that the prior active mappings remain unchanged.
- Inference selects only the model mapped to the requested symbol and refuses
  unknown or invalid mappings.
- No live-trading configuration or risk control is changed.

## Approval record

The owner approved the initial eight-symbol bundle, all-or-nothing promotion,
and addition of a persistent VPS activation path. Real trade-evidence and
reconciliation inputs remain external prerequisites; their absence must block
activation rather than be simulated.
