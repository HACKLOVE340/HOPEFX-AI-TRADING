# Arena whole-platform integration gap register — 2026-11-18

**Repository:** `HACKLOVE340/HOPEFX-AI-TRADING`  
**Branch:** `arena/baccd4c0-hopefx-ai-trading`  
**Review baseline:** `53a643fc3514f08b133a05315514c131efe1a952`  
**Review type:** source-path and repository-evidence audit  
**Execution status:** static findings only; no tests, staging services, broker calls, deployments, or live operations were run  
**Trading posture:** LIVE NO-GO; no strategy, risk limit, broker, or live-execution setting changed

## 1. Executive disposition

The Arena branch contains substantial implementation, but the platform is not complete. The most serious remaining problem is not the absence of classes: it is that multiple execution routes do not share one authoritative order/fill/accounting lifecycle. Several tests exercise helper methods directly without proving that real API and execution paths call those helpers.

The existing production release-gate document is dated 2026-11-14 and still says NO-GO. It records G0/G1/G3–G8 as partial, G2/G9 as blocked, and G10–G14 as open. The AI registers are also explicit: 57/60 domains are PARTIALLY_IMPLEMENTED, 3 are EXPERIMENTAL, and none is VERIFIED_EXISTING; all 320 original capability crosswalk rows are PARTIALLY_IMPLEMENTED. These are not production-completion figures.

This report is an additional source review, not a runtime certification. Findings below must be converted into regression probes and executed on a functioning runner before any item can be marked fixed.

## 2. Critical findings

### ARENA-OMS-ROUTES-DIVERGE — P0 financial integrity / execution consistency

**Status: OPEN — static call-path evidence; runtime unverified**

The platform has multiple order and position routes that do not converge on the same lifecycle:

- `execution/trade_executor.py` calls `_post_trade_to_ledger()` and `_record_position_event()` on its confirmed-open path (around lines 720–732).
- Its `_execute_close()` path (starts around line 1086) closes through the broker and updates in-memory risk state, but does not call either accounting helper. A source search finds only the open-path call sites.
- `api/trading.py::_record_fill()` (around lines 1760–1910) records a fill in `PositionManager`, but it does not post to `LedgerService` or `PositionEventService`. If `PositionManager.open_position()` raises, the exception is logged and swallowed; the function still returns `success` or `partial`.
- REST close, partial-close and close-all routes call broker operations directly. They do not route through `TradeExecutor._execute_close()`, so the executor's accounting and risk bookkeeping are bypassed.
- The REST hedge route calls `_route_to_broker()` and `_record_fill()` directly. It checks the kill switch, but does not run the same full pre-trade decision, risk, idempotency and durable-intent sequence used by `place_order()`.
- `place_order()` journals intent, runs gates and records a pre-trade decision, but its post-fill helper still lacks the authoritative ledger and position-event writes.

The tests give a misleading impression of close-path integration: `tests/unit/test_trade_executor_ledger_integration.py` tests close accounting by calling `executor._post_trade_to_ledger()` directly; it does not drive `_execute_close()`. Likewise, `tests/unit/test_position_event_integration.py` calls the helper directly for a close event rather than proving the real close path invokes it.

**Required repair:** define one canonical lifecycle/state machine for every entry, close, partial close, close-all and hedge route. Persist intent before submission; preserve broker outcome uncertainty; record each confirmed fill exactly once; update position state, risk state, ledger, position events and audit from the same fill identity; reconcile any incomplete post-fill step. A confirmed broker fill must never be represented as fully accounted merely because a best-effort helper logged an error.

**Acceptance:** route-level tests for every public API and engine entrypoint; real broker-adapter contract tests; restart/replay tests; partial-fill and unknown-outcome tests; duplicate/retry tests; and a staging paper drill proving one broker fill maps to one durable position, ledger posting, event history and risk update.

### ARENA-LEDGER-NOT-A-BALANCE-SUBLEDGER — P0 financial integrity

**Status: OPEN — static schema/service evidence; database runtime unverified**

The current ledger validates transaction-level debit/credit equality, but it does not model separate ledger accounts:

- `LedgerService.create_transaction()` writes every entry with the same `account_id` supplied for the transaction.
- `database/models.py::LedgerEntry` has `account_id`, `entry_type`, amount and currency, but no ledger-account / chart-of-accounts identifier to distinguish trading capital, margin, realized P&L, fees, cash and liabilities.
- `get_account_balance()` sums credits minus debits for that account. Since each posted transaction is required to balance and all entries are assigned to the same account, the net of a balanced transaction is zero. The service therefore cannot derive meaningful non-zero account balances from its current entry model.
- If the balance query raises, `get_account_balance()` catches the exception and returns `Decimal(0)`. A database failure is consequently indistinguishable from a measured zero balance.
- `TradeExecutor._post_trade_to_ledger()` is explicitly best-effort. It also converts an absent/unconfirmed fill price to zero notional and may post a zero-value transaction rather than representing the accounting amount as pending/unmeasured.

This conflicts with the master register's prior claims that the ledger is complete and authoritative.

**Required repair:** owner-approved accounting design before schema changes. Define a chart of accounts/subledger dimension, posting rules for opens, closes, realized P&L, commissions, financing, deposits, withdrawals and reversals; make balance queries account-specific; make database/query failures explicit unavailable errors; and define the durable pending-accounting/reconciliation state when the broker has filled but posting is not yet complete.

**Owner approval required:** this is a material financial schema and accounting-semantics change. Do not silently migrate or reinterpret existing ledger rows.

**Acceptance:** migration/backfill design reviewed; balanced postings per ledger account and currency; non-zero balance fixtures; failed-DB reads return unavailable rather than zero; idempotent concurrent posting; reversal and replay; and independent reconciliation against broker statements.

### ARENA-RECONCILIATION-NOT-LEDGER-BASED — P0 financial integrity

**Status: OPEN — static source evidence; runtime unverified**

`finance.reconciliation.run_forever()` obtains broker account information but compares it with in-memory `risk_manager.account_equity/current_equity/current_balance`; it does not read the authoritative ledger. Missing broker balance/equity and missing internal balance fields default to `0.0`, and a missing account identifier defaults to `"unknown"`. A missing measurement can therefore be turned into a numeric zero and potentially appear reconciled.

**Required repair:** reconcile broker snapshots against the durable account/subledger and position valuation using explicit account identity, currency and observation timestamps. Missing or invalid fields must produce UNMEASURED/ERROR, never zero. A discrepancy or unavailable reconciliation must remain unresolved and must block new exposure where the owner-approved policy requires it.

**Acceptance:** tests for dict/object broker payloads, absent fields, malformed values, stale snapshots, wrong account/currency, ledger outage, duplicate snapshots, discrepancies, and recovery. A staging drill must demonstrate that a missing field cannot produce a clean reconciliation.

### ARENA-LEDGER-BEST-EFFORT-AND-CLOSE-GAP — P0/P1

**Status: OPEN — static call-path evidence**

The ledger and position-event helpers swallow exceptions after logging. That may be necessary to avoid pretending a broker fill did not happen, but it is not a safe completed financial workflow unless a durable pending-accounting record and recovery/reconciliation process takes ownership. The current close path does not invoke those helpers at all. Position-event tests prove the helper accepts an event; they do not prove all real position mutations emit one.

**Required repair:** use durable fill/outbox records and an explicit accounting-pending state. Do not convert database errors into success, and do not discard the fact that a broker has already executed. All open/close/partial-close/adjust operations must produce a durable event or an observable unresolved reconciliation item.

### ARENA-TRAINING-DOES-NOT-CONSUME-FROZEN-DATA — P1 research integrity

**Status: OPEN — static source evidence; data execution unverified**

`scripts/regime_analysis.py` defaults to `data/frozen/XAUUSD_40Y_frozen.csv`, but `ml/train_advanced.py` still defaults to `data/XAUUSD_40Y.csv` (its cached-CSV candidate at approximately line 375). The training code therefore does not automatically consume the frozen artifact that the research report says future training must use.

The correction-register probe for `TRAINING-DATA-WAS-NEVER-FROZEN` checks that the frozen artifact can be reproduced; it does not check that every training/evaluation consumer actually reads it. The finding is marked FIXED while the trainer's default path remains the raw CSV. This is a probe/acceptance mismatch.

**Required repair:** make the frozen artifact the explicit, digest-verified input for all training, evaluation, baseline, and research consumers; refuse to train if the manifest/digest does not match. Add a caller-level test that fails if the trainer silently falls back to the raw source. Keep the original source and prior results as historical evidence.

### ARENA-MODEL-HEALTH-IS-DIAGNOSTIC-NOT-TRAINING-BLOCK — P1 ML integrity

**Status: PARTIAL — no replacement model approved**

The calibration-collapse cause has been documented: the isotonic cross-validation pipeline can produce a degenerate prediction distribution. `ml/prediction_health.py` now measures this, but `ml/train_advanced.py` logs DEGENERATE as a warning and deliberately continues; its comment says this is not a hard failure. `assert_usable()` exists but is not used as the trainer's acceptance precondition. The training code still constructs isotonic `CalibratedClassifierCV` pipelines.

The previous artifact was retired under OD-07. The latest research also found and corrected future-distribution leakage in regime thresholds, but the corrected experiment has not been executed successfully. No new model has been demonstrated to beat a comparable rule baseline after realistic costs and walk-forward validation.

**Required repair:** make prediction-distribution health and per-fold calibrator health hard candidate-acceptance checks; record fold-level calibration diagnostics; rerun research only on the verified frozen dataset; bind every result to source digest, code SHA, model artifact SHA and evaluation window. Keep all promotion and live paths blocked until a genuinely independent OOS edge is demonstrated.

### ARENA-MARKET-DATA-QUORUM-AND-RUNTIME — P1

**Status: PARTIAL — no authorized provider runtime evidence**

`GoldFeedManager` has timestamp and stale-tick protections, but `MIN_FEED_QUORUM` defaults to 1. Its own code comments say operators handling live capital should raise the quorum to at least 2 so a single source cannot drive execution unchecked. The release-gate record says no authorized provider runtime or connected UI was demonstrated.

**Required repair:** identify the owner-approved provider set and source independence; define the production quorum and fail-closed behavior; prove provider timestamp, stale/future tick, circuit-breaker, outage and recovery behavior through the data orchestrator, signal engine, API and UI. No provider being configured must be UNAVAILABLE, not a healthy or synthetic live price.

### ARENA-CAPABILITY-REGISTRY-NOT-VERIFIED — P1 product/integration

**Status: PARTIAL**

The 60-domain register reports 57 PARTIALLY_IMPLEMENTED and 3 EXPERIMENTAL, with zero VERIFIED_EXISTING. The original 320-capability crosswalk reports all 320 as PARTIALLY_IMPLEMENTED. The Group 1 backlog itself records numerous modules with no production caller, no persistence, or missing end-to-end lifecycle. A code path or resolving file is not proof of integration.

**Required repair:** work by dependency order, not by capability count. For each capability, identify its real caller, permission boundary, inputs/outputs, persistence, error behavior, telemetry, tests and runtime proof. Build the foundational governor, identity/authority boundaries, data boundaries, evaluation and durable outcome memory before higher-level autonomy. Keep experimental research isolated from production and financial execution.

## 3. Release, CI, security and integration blockers

### CI and runner

- Current branch head: `53a643fc3514f08b133a05315514c131efe1a952`.
- Tests run `44179410825` and CI run `44179410868` concluded failure; queried Python 3.11 and 3.12 test jobs had zero steps.
- The latest Gates (self-hosted) run `44179674406` is still queued; its job has zero steps so far.
- These results do not prove source tests failed; they prove the jobs have not demonstrated execution. No green hosted run exists for the regime-threshold regression tests.

**Owner dependency:** restore the GitHub billing/runner arrangement or approve the documented local-CI evidence as a release-gate substitute. A self-hosted runner must be provisioned and shown to execute a named job before CI can be treated as evidence.

### Production release gates

The current `docs/production/release-gates.md` is dated 2026-11-14 and records NO-GO:
- PARTIAL: G0, G1, G3, G4, G5, G6, G7, G8.
- BLOCKED: G2 (PostgreSQL schema/migration runtime), G9 (Redis/worker resilience).
- OPEN: G10 (browser/mobile acceptance), G11 (staging deployment/rollback), G12 (backup/restore), G13 (monitoring/operational handoff), G14 (security/dependency triage).

This evidence must be refreshed against the current Arena head; its date is not a current 2026-11-18 runtime pass.

### Security and quality

- The release-gate document reports 20 npm audit findings (2 low, 18 moderate), with triage still open.
- Repository-wide MyPy remains an open issue (#324).
- Browser/mobile acceptance remains open (#323/#387 context); build and unit tests do not establish connected user workflows.
- Security authorization issues #327 and #329 remain open pending integration proof, even though local contract tests were reported as passing.

### Open repository work and branch reconciliation

There are 15 open GitHub issues and 2 open PRs at this review (the GitHub issues endpoint also includes pull requests). The open issue set includes repeated scheduled ML retrain failures (#391, #343, #319, #295, #275, #270, #186, #185, #184, #183), replay empty-state recovery (#387), authorization exception gates (#327/#329), repository MyPy (#324), and frontend build/acceptance (#323).

PR #414 and PR #415 must not be merged wholesale into Arena. Comparing their heads to this Arena review baseline shows only five changed files relative to Arena, while the PR heads are substantially behind Arena (PR #414: 4 commits ahead / 197 behind; PR #415: 5 ahead / 281 behind). The five differing paths are:
- `ai/learning/experience_store.py`
- `api/ml_ops.py`
- `tests/conftest.py`
- `tests/unit/test_remaining_list_matches_the_register.py`
- `tests/unit/test_shared_candidate_serving_api.py`

Review and selectively reconcile those changes against the current Arena tree. Do not merge stale branch histories or change the target branch.

## 4. Required engineering order

1. **P0 execution/accounting truth:** unify API, executor, OMS, broker, close, partial-close, close-all and hedge routes; design the chart of accounts; make fill/accounting state durable; correct reconciliation. Owner approval is required for the financial schema/accounting design.
2. **P0 evidence infrastructure:** restore an executable CI runner or approve local CI; refresh all gate evidence on the current branch; obtain a disposable PostgreSQL/Redis/Docker environment.
3. **P1 market-data integrity:** make the frozen data artifact the actual training input; establish authorized live provider/quorum and prove stale/unavailable propagation end to end.
4. **P1 ML validity:** enforce prediction-health and calibration-fold acceptance; resolve model provenance; rerun corrected walk-forward research and a real paper evaluation. No model promotion by documentation or synthetic evidence.
5. **P1 connected product flows:** browser/mobile journeys for login, order admission, denial, position lifecycle, history, stale data, WebSocket reconnect, AI Core/Presence and recovery.
6. **P1 AI Core integration:** implement by dependency order; every domain/capability must have a real production caller and evidence before it can move to VERIFIED_EXISTING.
7. **P1/P2 operations and security:** PostgreSQL migration/upgrade, Redis/Celery loss/recovery, backup/restore, monitoring alerts/runbooks, dependency and secret scanning, MyPy and deployment rollback.
8. **Release acceptance:** refresh G0–G14 and obtain owner approval. Live trading remains NO-GO until all required evidence is current and all owner gates are explicitly satisfied.

## 5. Definition of done for every work item

A work item is not complete because a file, class, endpoint, page, test or document exists. Its evidence record must include:

- requirement and invariant;
- canonical caller and every alternate route;
- dependency and permission path;
- durable state and transaction boundary, where applicable;
- success, refusal, partial, timeout, retry and recovery behavior;
- regression test that fails before the fix;
- executed test result on the exact commit;
- integration/staging evidence when the requirement is operational;
- observability and operator recovery;
- canonical register update and commit reference.

**No production-financial, security-sensitive, destructive, deployment or live-execution change is authorized by this audit report.** Preserve the current branch, preserve historical evidence, and keep live trading NO-GO.

## 6. Work-order item 7 — dependency and secret scanning, measured 2026-11-14

The §4 item 7 line "dependency and secret scanning" had never been run against
this tree; the Security workflow reads a report, and no local audit existed. What
was measured, and what it found:

### Dependency scanning (the pins, not the ranges)

`requirements.txt` holds ranges, so auditing it resolves versions that do not
ship — the failure `tests/unit/test_dependency_scan_reads_the_pins.py` records
as F271. Auditing `requirements.lock`, the real pin file:

| Package | Pinned | Advisories | Fix | Status |
|---|---|---|---|---|
| chromadb | 1.5.9 | PYSEC-2026-311, 3813, 3814, 3815 (CVE-2026-45829/45830/45831/45833) | none published | accepted in `.trivyignore.yaml`; embedded `PersistentClient` only, no listener |
| ecdsa | 0.19.2 | PYSEC-2026-1325 (CVE-2024-23342, Minerva) | wontfix upstream | accepted; transitive, not on any signing path |
| soupsieve | 4.0.1 | none | — | clean; earlier `2.10` findings came from auditing the range file (F243) |

`python scripts/ci/gate_dependency_audit_report.py` on the audited lock report:
**0 blocking, 5 remaining**, all five covered by an acceptance with a stated
unreachability argument and an expiry date. Cross-checking the CVE aliases in
`.trivyignore.yaml` against the audited set: **5 observed, 5 accepted, 0
observed-but-unaccepted.** (The three remaining acceptances — `CVE-2025-71329`,
`CVE-2025-71330`, `CVE-2026-81726` — cover `image-size` and `nltk`, which this
Python audit does not reach.)

Two defects fell out of doing this, both of which the scan alone would not have
surfaced:

- **F242.** `pip-audit -r requirements.lock` first failed with `Failed to
  install packages`. The cause was not the tool: `requirements.lock` documents
  `pip install -r requirements.lock` as an "exact reproducible install", and
  seven of its 300 pins require Python >=3.12 while `pyproject.toml` declares
  `>=3.11`. The usage line now names 3.12, the seven pins are listed, and the
  regeneration workflow emits the caveat.
- **F243.** `requirements.txt` floored `soupsieve` at `>=2.8.4`, which a fresh
  resolve satisfies with 2.10 — the vulnerable version the floor was added to
  exclude. Fixed releases need Python >=3.11.5 and the project floor is >=3.11,
  so a bare `>=4.0.1` breaks the install on 3.11.2; the floor is now split by
  interpreter version with the compromise labelled.

### Secret scanning

`.secrets.baseline` holds **1,745** entries across **121** files (prior
audit output, `generated_at` 2026-11-13). The pre-commit hook enforces the
baseline, and `security-scan.yml` runs trufflehog with `--only-verified`.

A fresh entropy scan of all 6,906 tracked files did not complete inside a
900-second budget, so what follows is a targeted scan for credential *shapes*
across every tracked text file — the classes where a false negative would
actually matter:

| Shape | Hits | Verdict |
|---|---|---|
| postgres/redis URI with embedded password | 100 | all `${VAR}` interpolation or `user:password@host` doc placeholders |
| AWS access key id | 2 | test fixtures |
| private key block | 4 | test fixtures |
| GitHub PAT / Slack / OpenAI / Anthropic | 16 | test fixtures and one doc example (`docs/audit/AI_CORE_SPEC_INTAKE.md:191`) |
| JWT (HS256-shaped, two-segment payload) | 2 | test fixtures |
| Stripe live key, Google API key, SendGrid key | 0 | — |

Every deployment manifest hit is `redis://:${REDIS_PASSWORD}@redis:6379/0` or
equivalent — interpolation, no literal. **No commit-ready credential was
found.** This is a targeted scan, not a full-history trufflehog run; the
verified-only trufflehog job in CI remains the authority, and this section does
not claim more than it measured.

### npm dependencies (frontend, dashboard, mobile-app)

GitHub reports 144 alerts on the default branch (10 critical). `npm audit`
against the three committed lock files measures **112** total — frontend 26,
dashboard 13, mobile-app 73 — and **none critical**. All 112 are in build and
test tooling (`vite`, `vitest`, `@rollup/*`, `@expo/metro`, `jest`, `tailwindcss`),
not in code a browser executes in production, except `node-forge` in
mobile-app, which has real patches (1.4.3).

Three advisories account for nearly all of it:

| Advisory | Package | Vulnerable | Patched | Reaches app |
|---|---|---|---|---|
| GHSA-fc5q-39xc-vjpf (high) | picomatch | `<= 4.0.7` | **none** | dev/build only |
| GHSA-g3hv-75wg-m249 (med) | minimatch | `>=7.0.0, <11.0.1` | 11.0.1 | dev/build only |
| GHSA-3g3m-2fjr-6pw4 (med) | glob | `>=9.0.0, <=14.0.1` | 14.0.2 | dev/build only |
| GHSA-6889-vf6x-f3g5 etc. | node-forge | `<= 1.4.2` | 1.4.3 | mobile-app |

`picomatch <= 4.0.7` has **no patched release**, so it cannot be cleared by
upgrading anything. `npm audit` nonetheless reports `fixAvailable` for it — as a
major-version *downgrade* of `vite` (8.3.5 → 6.2.7) and `vitest` (4.1.12 →
3.1.4) — and for the ~18 glob tools that inherit it. An `overrides` bump of
`glob`/`minimatch` was tested in a scratch copy: it clears the `glob` advisory
and does not move `picomatch`, and forcing `minimatch` moves it to 9.0.9, still
vulnerable. The gate now says so instead of demanding it (F244) — blocking
entries fall from 19/11/61 to 1/0/8, and the 9 remaining are genuine upgrades.

**Not fixed here:** the 103 fixable high advisories need a coordinated build-
tool major upgrade (`vite` 8 → 9+, `vitest` 4 → 5+, Expo/Metro) that changes the
bundle, so it belongs in a PR with build and visual regression evidence, not in
an audit pass. Live trading is unaffected; the frontend is not part of the
execution path.

### The Gate M verdict, re-measured on validated bars (F245)

`gate_m_ml_edge.py` defaulted to `data/XAUUSD_40Y.csv` and `ml/ab_baseline.py`
audited nothing about its input. That file fails two blocking checks of its own
dataset audit — **463 bars (7.01%) with impossible OHLC geometry**, 31 weekend
bars — while `data/frozen/XAUUSD_40Y_frozen.csv` (the same source, weekend rows
dropped, high/low widened to contain open and close, open/close never altered)
passes every check and sat unread in the repository.

`ab_baseline` now refuses an invalid dataset before reading a bar, with no bypass
flag, and Gate M defaults to the frozen artifact. Both runs, same parameters
(horizon 5, 3 OOS years, 2.5 bps):

| | baseline acc | ML acc | lift | ML Sharpe | prediction health |
|---|---|---|---|---|---|
| raw `XAUUSD_40Y.csv` | 0.595 | 0.583 | **−1.2 pp** | 2.889 | DEGENERATE, 97.0% up, 15 distinct |
| **frozen artifact** | 0.586 | 0.578 | **−0.79 pp** | 2.760 | **DEGENERATE, 97.4% up, 18 distinct** |

Two things follow, and they point in opposite directions:

1. **The contaminated input was flattering the defect.** On clean bars the ML
   lift is less negative (−1.2 → −0.79 pp) and its Sharpe advantage shrinks. The
   earlier figure was not a conservative one.
2. **Cleaning the data did not rescue the model.** The ML arm is still degenerate
   at 97.4% up-share with 18 distinct probabilities across 756 bars. That is the
   calibration collapse diagnosed in `docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md`,
   and it is independent of data quality.

**What I deliberately did not do.** The root-cause document specifies four steps.
Step 1 is implemented (`ml/prediction_health.py`). Steps 2–4 — reporting per-fold
calibration maps, calibrating on temporally contiguous folds rather than shuffled
ones, and re-running the configuration sweep — change the fitted object. Doing
that unasked would replace a diagnosed fault with an undiagnosed one that happens
to produce a better-looking number, which is the thing the document itself
refuses to do. **This needs an owner decision, and it is in the popup.**
