# AI Concerns Audit Report

**Audit date:** 2026-10-10
**Audited repository state:** `main` at `17facf603a3558019390e3bb2f7390cd3827ddad`
**Scope:** Six area reviews covering ML lifecycle and model governance; inference and confidence gates; AI agent/orchestration/tooling/security; AI-to-order execution and fail-closed controls; AI APIs/evaluations/monitoring; and remote branches, unmerged AI deltas, and PR #370.

## Executive summary

This static audit identifies **multiple confirmed control defects in code and committed metadata**, including several **P1 risks** that can allow unsafe behavior to continue rather than fail closed. The most urgent issues are:

1. **Live-order safety:** `PAPER_TRADING` can fall through to a real OANDA REST order; ambiguous FIX failures can submit duplicates; best-effort journaling and swallowed risk-state failures can leave live positions untracked or outside configured limits.
2. **Inference integrity:** the main branch can blend an unmeasured model failure represented as neutral `0.5`; the core signal path thresholds raw, uncalibrated probabilities; and model-quality/drift controls are advisory and bypassed by that path.
3. **Model governance:** the registry marks a leakage-contaminated, below-clean-baseline model as active even though eligibility rejects it, creating an unsafe governance/serving mismatch. Evaluation reports are not bound to the model/provider/artifact they supposedly evaluate.
4. **Code execution isolation:** model-generated strategy code is re-imported/executed in the API process after a subprocess smoke test. The supplied Python runner is explicitly not a filesystem or kernel jail, and production callers disable its static prefilter.
5. **Auditability and recovery:** AI call records are optional, bounded, and best-effort; calibration state is process-local; and deployment/control paths have failure modes that hide evidence or leave controls in an unexpected state.

These are **control and integrity findings, not evidence that a financial loss occurred**. No tests, training jobs, live services, broker calls, production traffic, or orders were run. Where a defect requires a particular deployment configuration or runtime failure, that dependency is stated explicitly.

### Where this stands on 2026-11-04

The findings below are the audit as written on 2026-10-10 against a different
commit; each dossier carries its own dated `Update` paragraph, which is the part
to read for current behaviour. This table follows those status lines.

| Dossier | Status | Since |
| --- | --- | --- |
| `calibration-store` | `fixed` | 2026-11-04 |
| `drift-reference` | `fixed` | 2026-11-03 |
| `eval-provenance` | `fixed` | 2026-11-04 |
| `fixed-jobs` | `fixed` | 2026-11-04 |
| `gateway-auth` | `fixed` | 2026-11-04 |
| `generated-code` | `fixed` | 2026-11-04 |
| `kill-switch` | `fixed` | 2026-11-04 |
| `online-learning` | `fixed` | 2026-11-04 |
| `order-intent` | `fixed` | 2026-11-04 |
| `risk-state` | `fixed` | 2026-11-04 |
| `tool-approval` | `fixed` | 2026-11-04 |
| `trading-pause` | `fixed` | 2026-11-04 |
| `ai-audit` | `partially_fixed` | 2026-11-04 |
| `authorized-scan` | `partially_fixed` | 2026-11-04 |
| `contaminated-model` | `partially_fixed` | 2026-11-04 |
| `inference-contract` | `partially_fixed` | 2026-11-04 |
| `model-load-gate` | `partially_fixed` | 2026-11-04 |
| `runner-network` | `partially_fixed` | 2026-11-04 |

12 closed, 6 partially fixed, 0 open. Every `partially_fixed` entry names what is
still missing, in the dossier itself. Of the six, two are owner actions on
committed data (`contaminated-model`, `model-load-gate`), two are waiting on
something this repository does not contain (`runner-network`'s external runner,
`authorized-scan`'s target authorisation), and two are code that is specified but
not yet built (`ai-audit`'s table retention, `inference-contract`'s single typed
record).

**Verification run, 2026-11-04 (after this pass):** `pytest tests/unit` →
**31 009 passed, 118 skipped, 1 xfailed, 0 failed**, with one test deselected by
name — `test_component_skill_weighting.py::test_the_committed_ledger_agrees_with_the_rule_and_the_code`,
the owner-gated item in `docs/HARDENING_BACKLOG.md` that fails identically at the
pre-change commit `4435b6e` (1 failed, 35 passed) because re-measuring the
committed skill ledger needs the real artifacts and data, not a code change.
`doc_metrics --check` reports 0 drifted, `docs_freshness --check` 0 blocking,
`docs_registry --check` clean, `gate_evidence --check` 41 gates / 41 proven, and
`scripts/gate_mutation_probe.py` puts all nine of its cited test files red —
which is the difference between a gate row and a citation.

### Priority recommendation

Before enabling or continuing unattended live execution, remediate and test the P1 order-routing, journaling, risk-state, inference-quality, model-registry, evaluation-provenance, and code-isolation controls. Make every safety decision fail closed on missing state, ambiguous broker outcomes, unavailable audit storage, missing calibration/provenance, or feature/model contract mismatch. Treat the open PR fixes as unmerged until CI and an integration review confirm them.

## Severity-ordered findings

The table distinguishes **confirmed code/metadata defects** from the **unverified deployment or occurrence conditions** that determine whether a defect is presently reachable. “Confirmed” means the behavior is directly established by source or committed metadata; it does not mean a loss or production incident was observed.

| Severity / status | Finding and evidence | Impact / reachability caveat | Recommended action |
|---|---|---|---|
| **P1 — Confirmed** | **Paper mode can route to live OANDA.** `execution/fix_router.py:378-412` catches paper-broker errors/absence and then unconditionally calls `_fallback.send()`; `:76-101` shows the fallback can use live OANDA when `OANDA_PRACTICE=false`. **Branch:** `main@17facf6`. | A paper-broker failure plus live OANDA credentials/configuration can turn an AI order request into a real order. No live order was run. | Make paper mode terminal: reject, alert, and kill/circuit-break on paper-broker failure. Permit a real broker only under an explicit non-paper route-time check. Add a zero-real-calls regression test. |
| **P1 — Confirmed** | **Ambiguous FIX failures can duplicate orders.** `execution/fix_router.py:393-412,442-479` falls back to a fresh REST market order after FIX timeout/error without venue reconciliation or a shared idempotency key. **Branch:** `main@17facf6`. | Requires the venue to accept the FIX order while its acknowledgement is lost/late; code does not distinguish that from rejection. | Stop automatic cross-venue fallback on ambiguous outcomes. Reconcile by durable client order ID/venue status first; use one idempotency key across FIX and REST. |
| **P1 — Confirmed** | **Live intent journaling is best effort.** `execution/trade_executor.py:603-608,612-652` explicitly trades when the state store is unavailable and logs save failures; `api/trading.py:1147-1153` notes production writers do not use the database uniqueness constraint. **Branch:** `main@17facf6`. | A crash after broker acknowledgement can leave a filled position without a durable local intent, client-order record, or restart reconciliation. | Require an atomically durable intent before live submission, or use a transactional outbox/venue idempotency workflow. Reconcile unresolved intents at startup before new orders. |
| **P1 — Confirmed** | **Open-position cap can fail open after bookkeeping failure.** `execution/trade_executor.py:535-548` swallows exceptions from `risk_manager.notify_position_opened`; `risk/manager.py:2875-2894` derives exposure from tracked state. **Branch:** `main@17facf6`. | A fill followed by notification failure can leave the next order seeing an understated open-position count. Frequency and loss are deployment-dependent. | Make risk-state publication part of the execution commit; halt entries until broker reconciliation verifies positions. Test that notification failure blocks subsequent entries. |
| **P1 — Confirmed** | **Unmeasured model failures can become tradeable blended scores.** On `origin/main`, `ml/live_inference.py:580-587` sets score state before `predict_proba`; `core/signal_engine.py:925-941,957-967` accepts finite `0.5` and blends it. The PR branch regression demonstrates pre-fix `0.5` becoming `0.9`. **Branch:** `main@17facf6`; fixed in PR #370 head. | A model exception/refusal can be treated as evidence and amplified; downstream gates may still block a trade. No runtime execution was performed. | Backport/merge the PR fix: clear measurement state at entry, set it only after successful scoring, and require an explicit measured-score token for all blends and learner updates. |
| **P1 — Confirmed** | **Core signal path thresholds raw, uncalibrated probabilities.** `ml/live_inference.py:580-584,608-624` uses raw `proba[0][1]` and thresholds at `0.58/0.42`; `core/signal_engine.py:1093-1096` calls this path directly. The calibrator exists separately at `ml/inference_engine.py:884-895`. **Branch:** `origin/main@17facf6`. | Probability thresholds/confidence may be overconfident or shifted. The exact trade-error magnitude requires calibration data. | Use one authoritative inference gateway; apply a version/artifact-bound calibrator before thresholding, or explicitly abstain/mark uncalibrated. Test that raw probabilities cannot reach execution gates. |
| **P1 — Confirmed** | **Model quality/drift controls are advisory and bypassed by the core route.** `ml/inference_engine.py:140-157,1288-1304,1921-1931` defaults `MODEL_QUALITY_BLOCK=false` and tolerates unavailable evidence; `core/signal_engine.py:1093-1096` bypasses `InferenceEngine`. **Branch:** `origin/main@17facf6`. | Missing calibration, drift, or data-quality evidence can still reach separate strategy/filter/grade gates. Runtime occurrence was not tested. | Default to blocking for live execution, require sufficient calibration/drift/data-quality evidence, and route core signals through the quality-gated gateway. Keep advisory mode for paper/analysis only. |
| **P1 — Confirmed** | **Active registry pointer names known-contaminated weights below clean baseline.** `ml/saved_models/registry.json:2,167,175-186` marks `xgb_horizon5_v3` active with `oos_leakage_contaminated=true`, OOS accuracy `0.5734`, clean accuracy `0.534` versus clean majority baseline `0.5578`; `ml/model_eligibility.py:59-64` rejects it. **Branch:** `main@17facf6`. | Governance state says “active” while eligibility says unusable. A caller that trusts the pointer rather than eligibility could consume contaminated weights; no such live consumption was proven. | Retire/quarantine the entry and fail readiness with “no eligible model.” Require clean-data provenance and baseline checks in register/promote and add an invariant test forbidding a contaminated active entry. |
| **P1 — Confirmed** | **Model-generated strategy code executes in the API process.** `brain/llm_agent.py:506-531,623-630` re-imports and instantiates code after subprocess smoke testing; `strategies/dynamic_registry.py:307-375,670-696` uses `exec` and its API is reachable by an admin (`api/dynamic_strategies.py:130-160`). **Branch:** `main@17facf6`. | A payload passing AST checks can run in the privileged parent process and access application memory/credentials or alter state. No exploit was attempted. | Never execute untrusted/model source in the API process. Use a separately isolated worker/container/VM with a dedicated UID, read-only filesystem, no application credentials, kernel isolation, resource limits, and IPC-only results. |
| **P1 — Confirmed** | **AI sandbox is not a security boundary.** `ai/sandbox/runner.py:25-42,219-258` documents no kernel/read confinement, same process identity, and Python-level network blocking; callers set `prefilter=False` at `brain/llm_agent.py:593-603` and `backtesting/strategy_dry_run.py:427-440`. **Branch:** `main@17facf6`. | Host files, mounted secrets, and same-UID data may be readable; output can exfiltrate them. Actual deployment mounts/credentials were not inspected. | Enforce container/VM isolation, namespaces/seccomp/cgroups, minimal read-only root, no sensitive mounts, kernel network policy, and trusted-caller-only policy toggles. |
| **P1 — Confirmed** | **Evaluation reports are not bound to the evaluated model/provider/artifact.** `ai/evals/suite.py:36-43` stores only score/counts/case IDs/time; `ai/evals/runner.py:82-125` and `ai/evals/gate.py:56-89` gate on recency/cases/score without identity; `api/safe_agent_platform.py:390-412,434-442` exposes the report. **Branch:** `main@17facf6`. | A passing report from another provider/model/fallback chain can satisfy a candidate gate. Which caller supplies the candidate was not runtime-tested. | Persist and compare model/provider/chain identity, artifact checksum/version, case-set hash, and inference configuration. Refuse missing/mismatched provenance and expose it in the API. |
| **P1 — Confirmed** | **AI call audit is optional, lossy, and best effort.** `ai/gateway/audit.py:28-60,86-102,114-146` keeps a process-local ring of 500; unset sink means no persistence and sink failures are logged while calls continue. `api/ai_core.py:279-297` exposes only that ring. **Branch:** `main@17facf6`. | Provider choice, fallbacks, cost, and failures can disappear across restart/outage, weakening incident reconstruction. No service restart/outage was run. | Make a durable append-only sink a startup invariant, use an outbox/queue, expose sink health/sequence, and block risk-sensitive actions or mark them non-auditable when durable acknowledgement is unavailable. |
| **P1 — Confirmed, unmerged branch issue** | **PR #370 authorized-scan kill-switch clear is not atomic with audit.** On branch `origin/arena/f44d0644-hopefx-ai-trading@4903bdad1`, `security/authorized_scan/api.py:155-165` writes `enabled=false` before `store.audit()`; an audit failure returns an error after scanning is re-enabled. Review comment `4235869121`. | This control is for authorized security scans, not proven to gate AI trading paths; the issue is nevertheless a fail-open state/evidence defect in the PR. | Make state plus audit transactional; on audit failure restore enabled state and fail closed. Add an injected audit-write-failure regression. |
| **P1 — Confirmed, unmerged branch issue** | **PR #370 scan router is not registered in the production app.** `api/server.py:318-320` includes it only in `create_api_app`; `app.py:255-264` and `core/router_registry.py:200-220` omit it. **Branch:** PR #370 head. | Isolated router tests may pass while deployed `app:app` lacks scan and kill-switch routes. | Register it in the production router registry and test representative routes against `app:app`. |
| **P1 — Confirmed, unmerged branch issue** | **PR #370 corrupt findings state is treated as empty and can overwrite history.** `security/authorized_scan/store.py:100-114` converts read errors to defaults; `api.py:296-314` returns zero findings; `runner.py:146-181` can rewrite the file. | A malformed/unreadable findings file can hide and then destroy historical evidence. No malformed file was supplied. | Distinguish missing/corrupt state, surface corruption, quarantine/recover it, and refuse overwrite until recovery. |
| **P2 — Confirmed** | **Online learner target does not match documented next-bar target.** `ml/online_learner.py:450-467,521-525,632-665` labels window direction using the last close versus first while documenting next-bar prediction; `ml/hourly_trainer.py:201-226` and `api/online_learner.py:293-313` repeatedly feed recent overlapping windows. **Branch:** `main@17facf6`. | Persisted online accuracy/status can be misleading; primary scorer consumption of this learner was not established. | Build samples from features through `t` and label `close[t+1]` (or document another horizon), exclude incomplete bars, sort/deduplicate, and prevent reuse. |
| **P2 — Confirmed** | **Online feature-schema drift is silently padded/truncated.** `ml/online_learner.py:484-516` pads with zeros or truncates when length differs, and the same vector reaches fit/predict at `:655,719-724`. | A changed column set can produce numerically valid but semantically wrong updates/predictions; occurrence of drift was not measured. | Persist ordered feature names/schema version/hash; require exact equality and abstain on mismatch. Never pad/truncate in production. |
| **P2 — Confirmed** | **Missing configured model files fall back to packaged weights.** Helm sets `ML_MODEL_DIR=/app/data/models` (`helm/hopefx/values.yaml:77`); `ml/model_paths.py:74-103` falls back to `ml/saved_models`; reload errors in `ml/hourly_trainer.py:273-287` are warnings. | A bad mount/name/failed retrain can leave the service live on stale baked-in weights. Deployment state was not executed. | Make configured-path absence a readiness/eligibility failure unless an explicitly audited emergency fallback is selected; bind opened path to registry identity/checksum/age and verify end-to-end serving after retrain. |
| **P2 — Confirmed** | **Candidate CI gate lacks calibration requirements.** `scripts/ci/gate_candidate_model.py:26-32,56-76,102-105` checks accuracy/baseline/AUC/OOS/feature count/Sharpe/freshness but not Brier/ECE/reliability; inference exposes probability/confidence (`ml/inference_engine.py:1730-1740,2007-2014`). **Branch:** `main@17facf6`. | A candidate can pass direction metrics while probability-based sizing/confidence is unreliable. Materiality depends on downstream use. | Add time-ordered calibration evaluation, bounded Brier/ECE with sample minimums, persisted calibrator identity, and rejection for missing/non-finite calibration fields. |
| **P2 — Confirmed** | **Missing feature groups are imputed and scored on hybrid path.** `ml/advanced_predictor.py:510-548,642-667,976-1016` continues after data injection failures and fills missing values with means/zero; `core/signal_engine.py:1076-1086` accepts finite hybrid scores. **Branch:** `origin/main@17facf6`. | Synthetic values can yield directional output outside the measured serving contract; outage frequency was not established. | Track feature presence/provenance separately; abstain when required groups are absent or coverage exceeds budget, or validate/calibrate the exact imputation policy and gate degraded quality. |
| **P2 — Confirmed** | **Live predictor does not enforce sklearn class-label semantics.** `ml/live_inference.py:580-584,611-619` assumes column 1 is bullish or sole probability is P(up), unlike `ml/advanced_predictor.py:699-706` which resolves class 1. **Branch:** `origin/main@17facf6`. | A one-class or reversed-label model can fabricate/invert direction and confidence; deployed artifact classes were not independently verified. | Require `{0,1}` binary classes, resolve positive index from `classes_`, and abstain on missing/one-class/unknown labels. |
| **P2 — Confirmed** | **Python sandbox exposes a weaker policy surface than its schema suggests.** `core/ai_tool_permissions.py:17-24,33-56` stores `requires_approval`, but `ToolPermissionRegistry.review` checks only risk values; `ai/tools/bus.py:162-167` trusts that result. **Branch:** `main@17facf6`. | A future READ_ONLY/PAPER tool marked approval-required can be invoked without approval; current built-ins were not proven affected because their risk tiers generally require approval. | Enforce `requires_approval` directly, validate registry consistency/duplicate names, and test every risk tier. |
| **P2 — Confirmed** | **Legacy gateway JWT verifier omits canonical claims.** `api/gateway.py:325-358` does not require `exp`, type, `jti`, issuer, or audience and accepts legacy `user_id`; canonical checks are stronger at `api/auth.py:133-147`. **Branch:** `main@17facf6`. | If the legacy gateway is mounted and its shared secret is compromised, a non-expiring token may remain usable and evade canonical revocation. Mount/reachability was not established. | Remove duplicate verification and delegate to canonical auth with lifetime/type/revocation/issuer/audience checks; add negative tests. |
| **P2 — Confirmed** | **Trading pause fails open on config-store read errors.** `api/trading.py:108-127` logs and continues when pause-state reads fail; `:1136-1174` then proceeds through other gates. **Branch:** `main@17facf6`. | Other kill-switch/model gates may still block; this violates the pause invariant during config-store outage. | Treat unavailable pause state as halted/503, or use an independently available durable kill-switch with health gating. |
| **P2 — Conditional confirmed code defect** | **Advanced risk monitor kill switch is only local.** `core/risk/advanced_engine.py:300-312,348-371` sets an instance boolean but does not publish breach, halt router, or update API singleton; router relies on breach events (`execution/fix_router.py:321-329`). **Branch:** `main@17facf6`. | Impact depends on this monitor being authoritative in production; wiring was not established. | Use one persisted authoritative kill-switch/event consumed by API and every execution path; require reconciliation and operator authorization to reset. |
| **P2 — Confirmed** | **Calibration monitoring is process-local and bounded.** `ai/core/calibration.py:41-45,86-95,113-123,167-177` retains in-memory history; API summary (`api/ai_core.py:239-260`) omits persistence/window/worker status. **Branch:** `main@17facf6`. | Restart or multi-worker routing can silently reset/fragment evidence; no runtime restart was tested. | Persist shared prediction/outcome events keyed by model/version/decision ID and report timestamps, scope, retention, and incomplete/unavailable status. |
| **P2 — Confirmed** | **Drift can use an unseeded synthetic Gaussian reference.** `ml/drift_monitor.py:315-351,353-385` reconstructs reference samples from mean/std with `np.random.default_rng()` when percentiles are missing, without identifying approximation in the report. **Branch:** `main@17facf6`. | Repeated runs can vary and non-normal features can be mischaracterized; no drift run was executed. | Treat missing reference data as unmeasured, or use a deterministic versioned training artifact; record source/checksum/seed/approximation/measured-at. |

## Details for the highest-risk controls

### 1. Prevent any accidental live order from a non-live mode

The most direct safety invariant is: **when paper mode is enabled, no code path may call a live-capable broker**. The current router violates this after paper send failure. The fix should be structural rather than a logging improvement:

- Evaluate mode at route time and make `PAPER_TRADING` a terminal decision.
- On missing/failed paper broker, reject the order, publish a breach, and stop new routing.
- Keep live OANDA fallback unreachable from the paper branch.
- Add tests for missing paper broker, paper send exception, and `OANDA_PRACTICE=false`; assert zero calls to every real broker.

### 2. Make ambiguous broker outcomes reconcile-before-retry

A timeout is not proof of rejection. The current FIX-to-REST fallback can submit a second market order after the venue accepted the first. A durable `client_order_id` must be created before submission and used in every venue interaction. On an ambiguous result, the router should enter an **unknown/reconciliation state**, query venue status, alert, and block replacement until absence/rejection is proven. The same workflow should feed the durable intent journal and startup reconciliation.

### 3. Make model evidence explicit and fail closed

The core signal route currently has several ways to represent “no usable model evidence” as a finite number: neutral `0.5`, imputation, raw probabilities, and quality controls that are disabled or bypassed. A single typed result should carry at least:

- measured score versus refusal reason;
- model/version/artifact checksum;
- feature schema and feature-group presence;
- calibration identity and quality status;
- drift/data-quality status;
- class-label contract;
- timestamp and decision ID.

Execution gates must require a valid, measured, provenance-bound, calibrated result. A refusal must remain a refusal and must never be blended as a probability.

### 4. Repair registry and evaluation provenance before promotion

The committed registry already records that the active model is leakage-contaminated and below the clean-data majority baseline, while eligibility rejects it. This should be treated as a release-blocking invariant. Separately, evaluation reports need candidate binding: a score without provider/model/artifact identity cannot justify promotion. Promotion should refuse missing or mismatched identity and require clean-data provenance, calibration evidence, and artifact checksum verification.

### 5. Remove parent-process execution of model-authored code

The subprocess smoke test is not containment because code is subsequently imported/executed in the parent. The runner itself documents that it is not a kernel jail and does not confine filesystem reads. The safe architecture is a separate worker/container/VM with no application secrets, no host mounts, a restricted IPC response, kernel network policy, and resource limits. AST denylisting can remain a defense-in-depth filter, but must not be treated as the security boundary.

### 6. Make audit and recovery state durable before allowing risk-sensitive action

AI call audit, calibration history, order intent, and risk-position state currently have best-effort or process-local paths. For live/risk-sensitive operations, a durable acknowledgement must precede action, or the action must be explicitly marked non-auditable and blocked. Startup should reconcile unresolved intents and broker positions before accepting new entries. Every control should expose health and “unknown/incomplete” state rather than silently returning an empty/default result.

## Branch status and latest discussion

- **Main:** `17facf603a3558019390e3bb2f7390cd3827ddad`; 77 remote refs were inventoried. The worktree was clean during the area reviews.
- **Newest remote tip:** `origin/arena/79d3ab22-hopefx-ai-trading` at `7f9e3ab0bd6765e1a455595b5a4c1b6c999b3cab`, dated 2026-10-10. It is **16 commits ahead and 0 behind** `origin/main`; its current tip is not merged. PR #369 was merged earlier at head `88ef0a4d3bee1c9b710db4e4dd700de751cae163` via merge commit `17facf603a3558019390e3bb2f7390cd3827ddad`, but the branch subsequently gained AI Core defensive-intelligence wiring, bounded agent tracing, an operator-review prototype, an evidence/explanation ledger, governed explanation actions, and bounded job-runner integration. Those newer changes were inventoried but not functionally exercised.
- **Open PR #370:** `origin/arena/f44d0644-hopefx-ai-trading` at `4903bdad165068ee4dc011b6da2edaa0f511bb27`, 12 commits ahead of main and reported **OPEN**. Its key positive change moves `_last_scored_features` assignment until after successful scoring and adds regression coverage (`ml/live_inference.py:474-476,580-601`; `tests/unit/test_unmeasured_ml_score_is_not_blended.py:243-293`). This fix is **not in main** and should not be treated as deployed until merged and tested.
- **PR #370 review state:** the audit input reports 21 current Codex inline comments. The latest relevant inline discussion is `4235869121` on `security/authorized_scan/api.py:164`, identifying non-atomic kill-switch clearing and audit append. The report data also identifies two other P1 PR-head issues: missing production router registration and corrupt findings state being downgraded to empty. No claim is made that maintainers accepted or fixed these comments.
- **Latest issue/PR thread:** the latest reported comment is Codex `issuecomment-6092201264`, created 2026-10-10 01:30:38 UTC and updated 01:39:40 UTC. It is discussion context, not evidence of a merged fix.
- **Other unmerged refs:** `origin/fix/s81-sell-gate-direction` has one branch-only commit but is 404 commits behind main; `origin/copilot/apply-external-audit` has 23 branch-only commits but is 1,475 behind main. Neither was treated as a production fix. Dependency-only branches were not analyzed for model behavior unless their changes touched AI-relevant code.

## Positive controls and evidence of good practice

The audit also found meaningful existing safeguards and evidence of corrective work:

- **Explicit eligibility enforcement exists:** `ml/model_eligibility.py:59-64` refuses entries marked leakage-contaminated, even though the registry state is inconsistent.
- **Targeted model/artifact tests exist:** the repository includes tests for model accuracy assertions, non-fail-open integrity checks, registry gates, promotion/serving provenance, artifact manifests, and retrain output checks.
- **The unmeasured-score defect has a branch fix and regression test:** PR #370 clears measurement state before scoring and sets it only after a successful result; the test covers a raising model and asserts no measured-score blend.
- **Canonical authentication is stronger than the legacy verifier:** `api/auth.py:133-147` requires canonical access-token claims; consolidating callers onto it is feasible.
- **The main legacy `MainLoop` path is currently fail-closed for missing orchestrator data:** the area review reports that its data-quality reader returns `0.0` and the corresponding gate blocks the signal. This does not repair the other execution paths.
- **The code records provenance and quality concepts in several places:** registry metadata, artifact manifests/checksums, calibration helpers, drift reports, and model-quality gates provide a foundation for making one authoritative contract.
- **Frontend health surfaces include explicit unavailable/degraded messaging** in the inspected components; no stronger frontend defect was demonstrated by this audit.

## Concrete next steps

### Immediate release blockers

1. **Disable unattended live routing** until paper-mode isolation, ambiguous-order reconciliation, durable intent journaling, and risk-state failure handling have passing integration tests.
2. **Quarantine `xgb_horizon5_v3`** and change startup/readiness to report no eligible model rather than exposing an active contaminated pointer.
3. **Merge or backport the PR #370 unmeasured-score fix** only after running its targeted and end-to-end signal/execution tests; retain the entry reset.
4. **Set live model-quality policy to fail closed** and route core signal generation through the same calibrated, quality-gated inference gateway.
5. **Remove parent-process execution of model-generated code** and replace the runner with a genuinely isolated worker; rotate/restrict any credentials accessible to the current process if deployment exposure is possible.

### Next engineering tranche

6. Add a shared prediction contract for measured/refused status, model/artifact identity, schema hash, feature provenance, class labels, calibration, drift, and decision ID.
7. Add registry/promotion invariants: no contaminated active entries; clean-data skill above baseline; exact artifact checksum; calibration fields and sample minimums; candidate-bound evaluation report.
8. Add failure-injection tests for paper broker absence, FIX timeout after acceptance, journal outage, position-notification failure, config-store outage, audit sink failure, feature-schema mismatch, missing feature groups, one-class models, and missing drift references.
9. Make audit, calibration, intent, and risk-position state durable/shared with explicit health, retention, and incomplete-state reporting.
10. Consolidate JWT verification and tool approval policy onto canonical fields; add negative tests for missing expiry/type/revocation and `requires_approval=True` on every risk tier.
11. For PR #370, register the authorized-scan router in `app:app`, make kill-switch state/audit atomic, and preserve corrupt findings state instead of overwriting it.

### Verification and operating controls

12. Run CI and targeted tests after each tranche; this audit intentionally did not execute tests.
13. Perform a staging drill with a test broker covering lost acknowledgements, restart reconciliation, kill-switch propagation, missing model volume, audit sink outage, and provider fallback.
14. Publish a runbook that distinguishes **measured**, **degraded**, **refused**, and **unknown** states, with operator approval required to reset any persisted kill switch or resume after reconciliation.
15. Re-audit the deployed manifests, environment variables, mounted paths, active model bytes, and actual app/router wiring before enabling live trading.

## Scope, limitations, and evidence standard

- The reviews were static inspections of source, tests, committed metadata, workflows, branch history, and configuration. No repository files were intentionally modified by the reviews; no tests, training, deserialization, inference, live service, broker, or trading command was run.
- The principal state reviewed was `main@17facf603a3558019390e3bb2f7390cd3827ddad`. Remote branch and PR claims are labeled by branch/commit and must not be read as production state.
- No live deployment, mounted `ML_MODEL_DIR`, runtime environment variables, active model bytes, provider, Redis/database, broker, credentials, or production traffic was validated. Deployment-dependent impacts are therefore conditional.
- The audit did not independently recompute all historical metrics or validate external data files; the leakage and accuracy figures above are the values recorded in committed registry metadata.
- The report does not assert that a financial loss, duplicate order, secret disclosure, or exploit occurred. It reports verified code/control behavior and the conditions under which the behavior could matter.
- “Confirmed” refers to a directly verified implementation or metadata state. “Unverified”/“conditional” refers to live reachability, deployment wiring, occurrence frequency, or downstream financial magnitude that was not tested.

## 2026-10-10 follow-up readiness reassessment (post-fix HEAD)

**Reviewed revision:** `security/fix-ambiguous-fix-outcomes` at `3da4d1dedd65cc2b544e926f9da76b06d1eeff82` (also pushed to the private Arena branch).
**Review method:** 18 independent read-only workstream reviews; 18 completed; 0 reviewer failures. Reviewers inspected current source, callers, tests, and the committed plan. No production services, live brokers, deployment, model training, or external runner were used.
**Test-environment limitation:** `pytest` was unavailable in this sandbox; offline `uv` could not resolve/build uncached dependencies. Individual syntax checks and dependency-free probes are described below; no blocked pytest suite is reported as passing.

| Workstream | Review status |
|---|---|
| risk/position event publication and bookkeeping failure paths | `open` |
| Model registry/readiness selection and contaminated active-model quarantine | `open` |
| Model-authored strategy code execution boundary | `open` |
| Runner isolation and provider-neutral Compose network (app repository Compose/deploy/bootstrap/network checks) | `open` |
| Shared calibration prediction and outcome storage | `open` |
| Online learner label horizon, sample/window handling, and fit/predict feature schema | `open` |
| Tool requires_approval enforcement, risk-tier policy, registration consistency, and approval tests | `open` |
| Canonical AI gateway JWT authorization | `open` |
| Trading pause-store failure behavior: pause-state reads and entry-submission call graph | `open` |
| PR #370 authorized-scan enable/disable state and audit atomicity; corrupt-versus-missing findings preservation; production app:app router registration and 2FA auth | `open` |
| Durable order intent and reconciliation | `partially_fixed` |
| Typed, measured inference and quality gates | `partially_fixed` |
| Configured model loading/reload, artifact digest and registry identity, and candidate CI calibration-quality gates | `partially_fixed` |
| fixed admin job authorization, argv validation, execution isolation, and audit | `partially_fixed` |
| Evaluation report provenance binding and candidate promotion | `partially_fixed` |
| AI gateway audit sink durability and fail-closed acknowledgement | `partially_fixed` |
| Persisted kill switch across API and execution; reset authorization, audit, and reconciliation | `partially_fixed` |
| ML drift monitoring: reference initialization and missing-percentile handling | `fixed` |

### Repository and process notes

- **Private-advisory correction:** the earlier plan treated the 404 as a token-scope problem. The authenticated Security page for this private repository exposes no repository-advisory creation control; GitHub documents repository advisories/private vulnerability reporting for public repositories. See [repository advisory REST documentation](https://docs.github.com/en/rest/security-advisories/repository-advisories) and [vulnerability-reporting configuration](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository). Reauthorizing advisory-write scope will not make this private repository eligible. A push to a private branch does not create an advisory.
- **Worktree anomaly:** the worktree was clean when the reviews were dispatched. At completion `uv.lock` was modified (`279` insertions, `4,676` deletions). The exact writer was not conclusively identified; this diff is not part of the findings record and was left untouched/unstaged for separate review.
- **Scope:** the new sections below reassess open items on the stated post-fix commit. They do not replace the original main-branch audit or claim runtime reachability, deployment behavior, financial loss, or production validation.

### risk-state — risk/position event publication and bookkeeping failure paths

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — the latch exists, and it is on both entry paths.**
`RiskManager.mark_position_state_unknown(reason)` sets a latch that `PreTradeGate`
reads through `position_state_unknown()` and `can_open_position` honours, so a
bookkeeping failure after a confirmed fill refuses the *next* entry instead of
understating exposure; `TradeExecutor` calls it from the `notify_position_opened`
failure path (the same line that used to log "count is now understated" and
continue). It is cleared only by `clear_position_state_unknown(snapshot)` from
`core/position_reconciler.py`, and only from an authoritative broker snapshot: an
**empty** snapshot clears it (a broker saying "no positions" is an answer), an
**unavailable** one does not. The latch survives a restart — it is written to the
halt-state file and restored at boot, which is what makes "reconcile before
trading again" true rather than "until the process restarts".
`tests/unit/test_executor_risk_wiring.py::TestOpenPositionAccounting::
test_position_state_unknown_blocks_entries_until_reconciliation` and
`::test_position_state_unknown_survives_restart_until_reconciled` pin the two
halves, and
`tests/unit/test_core_position_reconciler_extended.py::
test_reconcile_snapshot_empty_clears_unknown_state_but_unavailable_does_not`
pins the asymmetry that decides them. Verified: 134 passed across those files
plus the kill-switch, order-intent and provenance suites.

**Root cause.**
Risk-state publication is post-fill, non-transactional bookkeeping. TradeExecutor treats notify_position_opened as observability/accounting, catches its failure, and reports the broker fill as successful. The entry gates consume a separate counter/list and have no fail-closed unknown-state latch tied to broker reconciliation, so subsequent entries can proceed with understated exposure.

**Source evidence.**
- Plan docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:68-74 explicitly requires risk-position notification/bookkeeping failure to refuse further entries until authoritative reconciliation and calls for a position-state publication-failure test.
- Audit AI_CONCERNS_AUDIT.md:31-32 records this as a confirmed P1: execution/trade_executor.py:535-548 swallows notify_position_opened failures, while risk/manager.py derives the open-position cap from tracked state.
- At HEAD 3da4d1dedd65cc2b544e926f9da76b06d1eeff82, execution/trade_executor.py:527-533 adds the filled position and clears the intent, then :541-548 catches every notify_position_opened exception, logs that the count is understated, and continues; :565-572 returns a successful filled/partial ExecutionResult. There is no latch, refusal, or reconciliation wait in this path.
- risk/manager.py:917-922 only increments _state.open_positions; risk/manager.py:2778-2811 can_open_position reads len(_open_positions_list)+_state.open_positions, so a failed publication leaves the cap understated. risk/pre_trade_gate.py:220-225 invokes the max-open check, and :468-482 checks only len(risk_manager.open_positions), with no unknown/reconciliation state.
- The current reconciler does not close this gap: core/position_reconciler.py:124-147 treats broker snapshot failure as unavailable and only logs it; its enforcement paths at :264-291 can activate a kill switch for configured aggregate-value breaches but do not set/clear a risk-publication latch. execution/position_manager.py:629-694 reconciles persisted positions at startup, but does not gate new entries on an unresolved risk-state publication failure.
- Existing tests prove only the happy path: tests/unit/test_executor_risk_wiring.py:51-118 checks that notification increments the counter and that the cap is reachable; tests/unit/test_market_adapter_fill_integrity.py:118-168 asserts notification is called for measured fills. No existing test injects notify_position_opened failure and asserts a later entry is refused.
- tests/unit/test_trade_executor_comprehensive.py:702-730 explicitly expects journal failure not to block the trade, which is a separate write-ahead-journal policy and must not be reused for risk-state publication.

**Recommended failing-first fix.**
Failing-first: add a focused test that makes notify_position_opened raise after a confirmed fill, verifies the fill is retained/marked state-unknown, and verifies a second entry is rejected before any broker call; also cover an unavailable broker snapshot and a successful reconciliation clear. Then add the smallest shared fail-closed state to the applicable RiskManager instance: on publication/bookkeeping failure set a durable or restart-restored position_state_unknown/reconciliation_required latch and block both PreTradeGate._check_open_positions and RiskManager.can_open_position. Keep the latch set when reconciliation is unavailable or ambiguous; clear it only after an authoritative broker get_positions snapshot has been successfully compared/applied and risk counters are rebuilt. Do not pretend the already-executed fill failed or retry it automatically.

**Tests and verification.**
- Existing happy-path tests: tests/unit/test_executor_risk_wiring.py::TestOpenPositionAccounting::test_executor_notifies_risk_manager_on_open and ::test_size_order_blocks_at_the_position_cap (source lines 51-118); they do not cover notification exceptions.
- Existing fill tests: tests/unit/test_market_adapter_fill_integrity.py::test_executor_tracks_measured_exposure_with_unconfirmed_price and partial-status tests (lines 118-168); they assert notify_position_opened is called on success only.
- Existing journal tests: tests/unit/test_trade_executor_comprehensive.py::test_a_journal_failure_does_not_block_the_trade (lines 702-730) and tests/unit/test_order_intent_journal.py::test_intent_survives_when_the_position_is_never_tracked (lines 217-235); these cover journal behavior, not risk-state publication gating.
- Required new regression: publication exception after fill => no subsequent broker submission; assert explicit state-unknown/refusal reason and retained reconciliation candidate.
- Required new regression: failed/None/ambiguous broker position snapshot leaves entries blocked; successful authoritative snapshot rebuilds position state and releases the latch; restart with unresolved state remains blocked until that success.
- Focused pytest execution was attempted for tests/unit/test_executor_risk_wiring.py, test_trade_executor_comprehensive.py, test_position_size_recommendations.py, test_position_reconciler_gates.py, and test_order_intent_reconciliation.py, but could not run in this sandbox because pytest is absent. An offline uv attempt could not resolve cached build requirements, and a direct reproduction import was blocked by missing numpy.

**Dependencies.**
- RiskManager and PreTradeGate need a common, fail-closed position-state-unknown/reconciliation-required contract.
- The canonical authoritative source is the configured broker get_positions snapshot used by execution/position_manager.py and core/position_reconciler.py; its success, identity, and quantity semantics must be defined.
- Startup/restart wiring must reconcile before enabling entries, with Redis/DB or equivalent durable state if the unknown latch must survive process restarts.
- api/trading.py:600-681 creates an isolated per-user RiskManager in some deployments; the latch and reconciliation result must apply to that effective instance, not only the process singleton.
- Any event/outbox or risk-state persistence used to make publication atomic needs its owner and idempotency key contract reviewed before implementation.

**Blockers and limits.**
- No repository owner or source-access blocker was found for this finding; canonical source, callers, and tests are readable at the requested HEAD.
- Behavioral test execution is environment-blocked: pytest is not installed; uv --offline cannot resolve the repository build requirements (setuptools/wheel/pip); direct source import also lacks numpy. No live broker, external service, or production system was used.
- There is no current implementation/test proving an authoritative reconciliation callback clears an entry-blocking state; that integration owner/contract must be established before claiming the fix.

### contaminated-model — Model registry/readiness selection and contaminated active-model quarantine

**Status:** `partially_fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — every read refuses the quarantined entry; the pointer is
an owner data decision.** `ModelRegistry.active_version()` is a serving
*decision*, not a name lookup: it returns `None` for any entry whose state is not
explicitly active, logging the version and its state, so a quarantined or retired
entry can never be handed out as eligible inference evidence even while stale
registry data still names it. `refresh_digest()` refuses to re-point an existing
entry at changed bytes, which is what stops a retrain from inheriting an old
entry's OOS/P&L evidence. **What is still open, deliberately:** the committed
`ml/saved_models/registry.json` still carries `active_version:
"xgb_horizon5_v3"` with that entry's own state `quarantined`. Clearing the
pointer is a data-provenance operation on a committed artifact — the same class
of owner decision as the gate-D artifact — and the code path above already
refuses it at every read, so nothing is served from it while the pointer stands.
Verified: `tests/unit/test_artifact_load_distinguishes_refusal_from_absence.py`,
`tests/unit/test_registry_refuses_stale_training_data.py` (which asserts
`active_version()` is `None` after a stale-data quarantine) — 128 passed across
those plus `test_ml_online_learner.py`.

**Root cause.**
The registry's active_version pointer and state are treated as governance/selection truth independently of the eligibility result. Eligibility rejects contamination only at selected inference callers, while readiness ignores model eligibility and the package model bootstrap can load/fallback without that gate. Consequently the known contaminated artifact remains administratively active and readiness can report ready instead of no eligible model.

**Source evidence.**
- ml/saved_models/registry.json:2 sets active_version to xgb_horizon5_v3; :167-199 defines that entry as state=active, file=ml/saved_models/advanced_oos.pkl, oos_leakage_contaminated=true, oos_accuracy=0.5734, clean accuracy=0.534 versus clean majority baseline=0.5578. A read-only stdlib parse confirmed xgb_horizon5_v3 is the sole active-state entry.
- ml/model_eligibility.py:20-36 reads only the registry active_version and returns NO_ACTIVE_MODEL only when the pointer is absent; :59-65 rejects the contaminated entry as LEAKAGE_CONTAMINATED. Thus eligibility refusal exists, but the registry governance pointer still says the contaminated model is active.
- ml/advanced_predictor.py:552-604 calls active_model_eligibility before scoring and returns a neutral model_ineligible refusal; ml/live_inference.py:478-503 does the same for predict_proba. This is a partial serving guard, not quarantine/readiness remediation.
- ml/__init__.py:451-468 reads registry.active_version and loads the artifact without calling active_model_eligibility; :647-676 selects that registry-loaded model, while :694-696 falls back to advanced_oos.pkl when registry loading fails. The package loader therefore has a separate selection/fallback path that can bypass the eligibility contract; actual live consumption was not run or proven.
- core/health.py:193-271 readiness_probe checks initialization, DB/schema, and lockdown only, then returns {ready: True}; it has no model-registry, eligibility, or no-eligible-model check. A contaminated active pointer can therefore coexist with a green readiness response.
- tests/unit/test_model_live_eligibility.py:38-45 contains a focused contaminated-active eligibility assertion, but tests/unit/test_readiness_probes_target_ready.py:123-167 only verifies Kubernetes probe paths (/ready versus /health), not model eligibility/readiness. No current test asserts the committed registry has no contaminated active pointer or that readiness returns no_eligible_model.
- Focused command attempted: .venv/bin/pytest -q tests/unit/test_model_live_eligibility.py tests/unit/test_model_serving_provenance_eligibility.py tests/unit/test_readiness_probes_target_ready.py; execution was blocked before collection because .venv/bin/pytest is absent. System python also reported No module named pytest. Importing the application through the repository environment was additionally blocked by missing fastapi. No live broker, service, training, promotion, or production change was run.

**Recommended failing-first fix.**
Failing-first, without training or promoting any replacement: (1) add tests that fail against this HEAD for a contaminated active pointer, readiness returning 503 with reason no_eligible_model, and the package loader refusing to select/fallback when no eligible active model exists; (2) quarantine the existing xgb_horizon5_v3 registry entry by removing it from active_version (set active_version=null and mark the entry retired/quarantined while preserving the contamination evidence); (3) make the authoritative readiness check evaluate the active registry entry and return HTTP 503 with an explicit no_eligible_model reason when none is eligible; (4) make every serving bootstrap path, including ml/__init__.py, fail closed on absent/ineligible active state rather than selecting advanced_oos.pkl or another fallback. Do not retrain, register, select, or promote a replacement.

**Tests and verification.**
- Existing focused regression: tests/unit/test_model_live_eligibility.py::test_leakage_contaminated_active_model_is_never_live_eligible (assertions at :38-45); not executed because pytest is unavailable in the environment.
- Add and run a committed-registry invariant test asserting registry.active_version is null or points only to an entry with oos_leakage_contaminated is not true; specifically assert the quarantined xgb_horizon5_v3 cannot be active.
- Add readiness integration/unit coverage that initializes the app-state prerequisites, injects no eligible active model, calls core/health.py readiness_probe, and asserts HTTP 503 plus reason=no_eligible_model; add the converse only for a fully eligible fixture.
- Add a loader regression around ml/__init__.py::_load_from_registry/_load_models asserting a missing or contaminated active registry does not load advanced_oos.pkl, xgb_macro.pkl, or any other replacement and leaves serving unavailable/refused.
- After dependencies are restored, rerun tests/unit/test_model_live_eligibility.py, tests/unit/test_model_serving_provenance_eligibility.py, tests/unit/test_readiness_probes_target_ready.py, and the new registry/loader/readiness tests.

**Dependencies.**
- The existing ModelRegistry active_version/state contract (ml/model_registry.py:119-158, :842-848, :980-993) must support an explicit no-active state; no replacement artifact is required.
- The single authoritative eligibility contract must remain the source of truth for serving and readiness, including integrity, instrument, timeframe, target-horizon, contamination, and skill gates (ml/model_eligibility.py:40-156).
- Owner-only MASTER_OUTSTANDING §A0 prerequisites, restated in docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:164, are required before any future model lifecycle action: current licensed market data, matching macro data, approved registration/deployment, and an owner-approved retraining schedule.
- Test execution requires the repository's missing pytest dependency and application dependencies such as fastapi.

**Blockers and limits.**
- Owner/data-governance blocker: no replacement may be trained, registered, selected, or promoted until the §A0 owner-approved data/provenance and deployment prerequisites are satisfied; this review intentionally did not perform those actions.
- Environment blocker for behavioral verification: .venv/bin/pytest does not exist, system Python has no pytest, and application import fails on missing fastapi. Static code and committed metadata review was still completed.
- No production or external-access blocker was needed for this read-only finding; the current evidence is sufficient to keep the finding open.

### generated-code — Model-authored strategy code execution boundary

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — both escape hatches are shut.** The boundary had two
doors, and the tests only covered one of them:

* **The sandbox marker was ambient.** `_compile_strategy` compiled and `exec`'d
  caller source whenever `HOPEFX_SANDBOX` was set, and the marker's own comment
  in `ai/sandbox/runner.py` says it "must never be present in the trading process
  environment" — nothing checked. A developer who ran a dry run in one shell and
  started the API from it, or a Compose line copied by hand, put model code
  inside the trading server. `_sandbox_marker_is_genuine()` now requires the
  process to *be* the runner's `candidate.py`, so a leaked variable in `uvicorn`,
  `gunicorn`, `celery` or `pytest` authorizes nothing. Compilation still refuses
  outright in the serving process: `_DYNAMIC_STRATEGY_EXECUTION_ENABLED` is
  `False`, is not read from the environment, and registration therefore stops at
  `DRAFT` with the dry-run report retained for a human.
* **The agent re-imported what it had just sandboxed.** `brain/llm_agent.py`
  smoke-tested generated source inside `ai/sandbox` and then imported the same
  bytes into the parent to get a strategy object for the backtest — so
  `LLM_CODE_EXECUTION_ENABLED=true` made the sandbox a formality. The parent
  load is gone: a validated candidate is returned as *code* (with
  `execution="static_only"` and a notice saying it was not loaded), and anything
  that genuinely needs to run it does so in a bounded child, as
  `backtesting/strategy_dry_run.py` already does through the same runner.

`tests/unit/test_generated_code_never_runs_in_the_trading_process.py` (6 cases)
sets the marker under four different `argv[0]`s and asserts the refusal, checks
the runner script is the only process the marker means anything to, asserts the
agent returns `_VALIDATED_NOT_LOADED` with no instance, and asserts the
parent-side loader is gone. The two existing tests that pinned the old behaviour
(`test_llm_agent_uses_the_shared_sandbox.py` and `test_llm_sandbox.py`) now state
in place why they assert `instance is None`. Verified: 175 passed across the
seven sandbox/strategy/agent suites, and the deploy route still answers
`validated_not_activated` for a strategy whose dry run passes.
**Unchanged by design:** no isolated runner exists to hand execution to, so
dynamic strategies remain DRAFT-only. That is the dossier's prescribed end
state, not a deferral — the conditions for re-enabling are kernel/container
isolation, a dedicated UID, no application or broker secrets, no host/database
mounts, no egress, and IPC-only results.

**Root cause.**
The lifecycle still conflates source validation/dry-run with permission to create a live runtime object. DynamicStrategyRegistry accepts arbitrary source and executes it in the API/trading process; LLMAgent has a second explicit opt-in parent-process re-import path. The execution-boundary policy only evaluates ResearchCandidate objects when one is supplied, while the normal API registration calls at api/dynamic_strategies.py:144-150 and api/brain.py:529-535 do not supply a candidate, so PAPER activation can proceed after in-process compilation. AST filtering, restricted builtins, admin auth, dry-run success, and a Python subprocess are defense-in-depth controls, not the required isolation boundary.

**Source evidence.**
- Repository is clean at HEAD 3da4d1dedd65cc2b544e926f9da76b06d1eeff82; no implementation change for this finding is present in the HEAD commit (HEAD changes are confined to FIX routing/docs/tests).
- brain/llm_agent.py:81-94 defines LLM_CODE_EXECUTION_ENABLED as an explicit opt-in, but this is only a generator gate. When enabled, brain/llm_agent.py:506-531 documents that the subprocess only smoke-tests and the parent re-imports model source; brain/llm_agent.py:623-630 calls importlib.util.spec_from_file_location() and spec.loader.exec_module() in the API process, then instantiates the class.
- strategies/dynamic_registry.py:307-385 is the registration path: after AST/static validation and a sandbox dry run, it unconditionally calls self._compile_strategy() and stores the runtime instance. strategies/dynamic_registry.py:547-599 explicitly says caller-supplied Python is executed and that the namespace/AST validator is not a security boundary; strategies/dynamic_registry.py:670-672 execute compile(source_code, ..., 'exec') and exec(code_obj, allowed_globals).
- api/dynamic_strategies.py:130-160 exposes POST /register for caller-supplied source and routes it to register_strategy; api/dynamic_strategies.py:163-185 exposes POST /activate. Admin authentication is a reachability control, not the isolation boundary required by the committed plan.
- api/brain.py:305-425 correctly preserves a static_only draft response/history when the LLM gate is off, but api/brain.py:468-535 accepts strategy_code for deployment and sends it to registry.register_strategy; api/brain.py:572-602 activates the resulting compiled instance. Thus draft output can be fed into an in-process execution path.
- api/nocode.py:144-193 compiles a template to source, registers it through the same registry, and auto-activates it. This is a separate template path but confirms the common registration/activation choke point still executes source in the serving process.
- ai/sandbox/runner.py:25-42 explicitly states it is not a kernel jail and is not filesystem read-confined; ai/sandbox/runner.py:150-184 and :219-258 provide only a child process, rlimits, scrubbed environment, temporary working directory, and Python-level socket replacement. The committed plan expressly says this is not a security boundary.
- Existing tests acknowledge rather than close the finding: tests/unit/test_dynamic_strategy_trust_boundary.py:7-29 says exec on caller-supplied Python is deliberate and accepted on admin reachability; :141-187 tests admin/plan gates and documentation, not prohibition of in-process exec. tests/unit/test_llm_agent_uses_the_shared_sandbox.py:69-78 only proves the default gate is off, while :124-145 explicitly tests that turning the gate on compiles a strategy. tests/unit/test_generated_strategy_must_pass_a_dry_run.py:258-300 proves dry-run ordering and registry compilation, not that the serving process never executes source.
- A read-only AST scan of the current files found brain/llm_agent.py:626/628 (spec_from_file_location/exec_module) and strategies/dynamic_registry.py:671/672 (compile/exec); no hidden/covert backdoor was found in the inspected proposal/registration paths, but the explicit admin and environment-gated paths are unsafe under the plan's rule.

**Recommended failing-first fix.**
Fail first with regression tests, then make source registration data-only: retain source/hash, static parse/AST findings, author, and draft/proposal metadata, but do not call compile(), exec(), importlib, or create an instance in the serving process. Make source-backed versions explicitly DRAFT/REVIEW_REQUIRED and make activation refuse with an audited ISOLATION_REQUIRED/EXECUTION_DISABLED reason (including paper and live); keep the existing static_only LLM proposal/history response. Remove or hard-refuse LLMAgent's parent re-import path even when LLM_CODE_EXECUTION_ENABLED is set. Only add execution after a separately reviewed runner contract proves kernel/container isolation, dedicated UID, no application/broker/model secrets, no host/database mounts, no egress, bounded resources, and IPC-only results; otherwise leave generated-code execution disabled. Do not add arbitrary commands, callbacks, URLs, credentials, or hidden override paths.

**Tests and verification.**
- Existing relevant tests: tests/unit/test_dynamic_strategy_trust_boundary.py; tests/unit/test_generated_strategy_must_pass_a_dry_run.py; tests/unit/test_llm_agent_uses_the_shared_sandbox.py; tests/unit/test_strategy_activation_scope_is_declared.py; tests/unit/test_strategy_execution_boundary.py; tests/unit/test_nocode_plan_gate.py; tests/unit/test_ai_strategy_is_open_to_the_plan_it_is_sold_at.py; tests/unit/test_priority_repairs_2026_10_06.py.
- Required failing-first test: submit model/user source whose module body writes a sentinel or raises, patch/spy compile/exec, and assert register_strategy returns a draft/refusal without invoking any in-process compiler/importer and without an instance.
- Required activation test: a registered source draft must refuse both PAPER and LIVE activation with an explicit isolation-disabled reason; assert no ACTIVE state, no start(), and no signal reaches the strategy execution path.
- Required proposal-preservation test: POST /api/brain/generate-strategy with the LLM execution gate off still returns execution=static_only, stores status=draft, and never calls compile/import/exec; deployment of that draft must refuse rather than activate.
- Required hidden-backdoor test: static/AST scan and route tests must reject any new model-selected executable, shell/argument/path/URL/secret override, arbitrary runner callback, or environment flag that bypasses the server-side refusal.
- Attempted focused pytest commands on this HEAD for the above suites, but execution was blocked because pytest is not installed (/usr/bin/python3: No module named pytest); no project test result is claimed from prose or static inspection.

**Dependencies.**
- A reviewable source artifact and immutable provenance for the private hopefx-ai-job-runner repository, including image/entrypoint/API/auth, mounts, UID, capabilities, resource limits, and network policy.
- An owner decision on the dynamic-strategy product lifecycle: draft/review-only now versus a separately approved isolated execution service later; human review must be explicit and auditable.
- If execution is ever re-enabled, provider/kernel support for namespaces/seccomp/cgroups or per-job VM isolation, no sensitive mounts/credentials, and deterministic IPC result validation are required.
- Focused behavioral verification requires the repository's pytest/development dependencies to be installed in the test environment.

**Blockers and limits.**
- Committed plan docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:42 and :162 record that HACKLOVE340/hopefx-ai-job-runner returned GitHub 404; its source, image, port, API/auth contract, and deployment configuration are unavailable. Do not invent or enable a runner.
- Focused test execution is environment-blocked: pytest is absent and no repository virtualenv/pytest executable was found. The worktree remains clean; no dependency installation or repository modification was performed.
- The plan's private-disclosure/advisory access gate remains unresolved per docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:61-65, so no external publication or deployment authorization exists; this does not justify treating the code path as safe.

### runner-network — Runner isolation and provider-neutral Compose network (app repository Compose/deploy/bootstrap/network checks)

**Status:** `partially_fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — the guardrail half is in place; the wiring half is still
not ours to do.** Two things changed here, and neither is a runner integration:

* **One real exposure closed.** `docker-compose.sentinel.yml` published all three
  Sentinel ports on every interface (`26379`, `26380`, `26381`), while
  `prometheus` and `grafana` in the canonical file were already bound to
  `127.0.0.1`. A Sentinel answers "which Redis is master" to anyone who can reach
  it, so that mapping handed an unauthenticated network peer a map to the cache.
  They are loopback-bound now, and the file says why next to the ports.
* **The properties are pinned by tests, not by review habits.**
  `tests/unit/test_data_plane_is_not_published.py` (9 cases) asserts over the
  committed Compose files that Postgres, Redis, Ollama, Sentinel and `db` publish
  nothing off-host, that no service is privileged or mounts `docker.sock`, that
  `network_mode: host` stays confined to `docker-compose.lowlatency.yml`, and
  that the low-latency exception still exists — a guard nobody can trip is worse
  than no guard. `tests/unit/test_external_runner_remains_disabled.py` (already
  present, 7 cases) keeps the external runner unwired: no runner service, no
  invented image, no `hopefx-ai-runner-internal` network, and
  `AI_JOB_RUNNER_URL`/`_SECRET`/`_EXPECTED_COMMIT` declared with empty defaults
  so the bridge returns 503 rather than calling a host nobody configured.
* **The data plane has a boundary now, not only an unpublished port.** The
  sentence that stood here said an `internal: true` network for Postgres/Redis
  was a topology change needing a review this sandbox could not give it, so it
  was named rather than done. Owner directive 11 is the answer to that: recommend
  the option and take the default. `internal: true` on a dedicated bridge is the
  default Compose hardening, and leaving the files unwired was a decision by
  omission either way.

  `docker-compose.yml` and `deployments/docker-compose.hostinger.yml` now declare
  `networks: {default, data}`, with `data: {internal: true}`. `postgres` and
  `redis` attach to `data` alone; `app`, `trading`, `celery-worker` and
  `celery-beat` attach to both, because they serve the web surface and talk to the
  data plane. `nginx`, `prometheus`, `grafana` and `alertmanager` stay on
  `default`, so no web-facing service has a route to the database or the cache.
  Unpublishing a port stops the world reaching in; it does not stop the other
  containers on the default bridge reaching sideways, and that was the half
  missing.

  `tests/unit/test_data_plane_is_not_published.py` pins all four properties in
  both files (17 cases). **What this does not prove:** there is no Docker in this
  sandbox, so the isolation is asserted from the parsed Compose documents, not
  observed. `tests/system/test_docker_smoke.py` has to run somewhere with a
  daemon, and that is recorded here rather than implied.

**Still open, and blocked on someone else:** there is no runner source, image or
auth contract in this repository to review, so no runner service, port, secret or
network attachment is added — the dossier's own instruction is that guessing one
would be worse than leaving it unwired. `docker-compose.lowlatency.yml` runs two
services with `network_mode: host` by design; that is documented and pinned, not
silently tolerated.

**Root cause.**
The planned remediation is not present on HEAD 3da4d1dedd65cc2b544e926f9da76b06d1eeff82. The supported app Compose file has no explicit network policy and therefore gives all enabled services the implicit default network; deploy/bootstrap scripts only start Compose and poll app health. More importantly, the external runner source is unavailable, so its service name, image provenance, port, API/auth contract, secret flow, mounts, capabilities, and network behavior cannot be determined safely.

**Source evidence.**
- Remediation plan 2026-10-10-ai-risk-and-runner-remediation.md:33-42 requires a dedicated Docker internal bridge, app/runner-only membership, no runner host port/data-network membership/egress, and explicitly forbids inventing runner details until source access; :162 repeats that AI_JOB_RUNNER_URL must remain blank and no image/port/secret/service may be added.
- DEPLOYMENT.md:1-15 and :47-64 identify the supported app-repository path as root docker-compose.yml with deployments/vps_bootstrap.sh for bare VPS and deployments/deploy.sh for push-to-deploy; no runner path is documented.
- docker-compose.yml:6-23 defines the app and publishes only 8000:8000; :25-27 points the app at postgres and redis by Compose service name. The file has no service-level networks declarations and its only top-level section after services is volumes at :602-612, so current Compose relies on the implicit project default network rather than a dedicated internal runner network.
- docker-compose.yml:343-374 and :374-412 define Postgres/Redis without explicit network isolation; there is no runner service, runner image, runner port, or AI_JOB_RUNNER_URL in the runtime Compose configuration. Exact runtime/config searches for AI_JOB_RUNNER, runner-internal, and hopefx-ai-runner-internal returned no hits; unrelated ai/jobs/runner.py is an in-process job runner, not the unavailable external runner.
- deployments/deploy.sh:21-24 selects docker-compose.yml by default and :51-54 runs compose up -d --build --remove-orphans; :60-73 only polls the app HTTP health URL. It does not create, inspect, or validate a Docker network, runner membership, ports, egress, or secrets.
- deployments/vps_bootstrap.sh:129-141 only constructs a Compose command with the standalone-proxy profile; :168-181 clones/selects the repository; :236-240 persists COMPOSE_PROFILES; the startup path later runs the stack and app health/bootstrap checks (script :281-335). There is no network creation/inspection or runner isolation check.
- tests/system/test_docker_smoke.py:20-37 checks YAML, healthchecks, required variables, and smoke profiles; :39-47 explicitly states that network connectivity between services is not tested. :170-189 validates YAML only, and :375-397 checks only the app liveness URL.
- tests/unit/test_vps_bootstrap_starts_the_proxy_it_needs.py:48-72 covers only bundled nginx profile use and persistence; it has no runner/network assertions.
- Executed available checks: Gate B scripts/ci/gate_b_env_consistency.py passed (59 Compose environment variables documented); PyYAML parsing passed for docker-compose.yml, docker-compose.smoke.yml, and deployments/docker-compose.caddy.yml. The 20 selected test functions in tests/system/test_docker_smoke.py and tests/unit/test_vps_bootstrap_starts_the_proxy_it_needs.py passed when directly invoked with an in-memory pytest shim; the normal pytest executable is unavailable (system pytest missing and .venv/bin/pytest absent). docker compose config could not run because the docker CLI is absent. No containers, brokers, or external services were run.

**Recommended failing-first fix.**
Keep runner integration disabled and do not add a guessed service, image, port, URL, secret, or auth contract. Failing-first preparation should add contract-driven static tests for the canonical root Compose/deploy path: require an explicit internal network and reject any reviewed runner service with published ports, host networking, Docker-socket/host mounts, privileged mode, non-internal membership, or app/data-network membership; add a bootstrap/deploy check that inspects an existing network and refuses reuse unless Docker reports Internal=true. Add a separate guard that AI_JOB_RUNNER_URL is empty by default. After the owner supplies reviewable runner source and immutable provenance, bind only the audited app/runner services to the named internal network and add disposable integration tests for app-to-runner reachability and denied runner internet/database/host access. Until then, the smallest safe app-repository action is test/guardrail work only; no cross-repository wiring is safe.

**Tests and verification.**
- PASS: scripts/ci/gate_b_env_consistency.py — all 59 docker-compose environment references have .env.example entries.
- PASS: direct execution of 20 assertions from tests/system/test_docker_smoke.py and tests/unit/test_vps_bootstrap_starts_the_proxy_it_needs.py using an in-memory pytest shim; this validates current structural assertions but is not a normal pytest run.
- PASS: PyYAML parse of docker-compose.yml, docker-compose.smoke.yml, and deployments/docker-compose.caddy.yml.
- BLOCKED: normal pytest command because pytest is not installed/available in this sandbox; .venv/bin/pytest is absent.
- BLOCKED: docker compose config/render and any network integration test because the docker CLI/Compose runtime is absent.
- MISSING ON HEAD: static Compose runner-network contract tests and integration tests for internal-only reachability/denied egress, database, and host-published access.

**Dependencies.**
- Read-only access to HACKLOVE340/hopefx-ai-job-runner or an equivalent reviewable source artifact, including immutable commit/image provenance, entrypoint, exact service/port/API/auth contract, secret flow, mounts, capabilities, and network behavior.
- Owner approval of the exact runner contract and server-side enablement semantics; do not derive these from the app repository or prose.
- Docker Engine with Compose v2 on a disposable provider-neutral staging host for Compose rendering, network inspection, and isolation tests.
- A specifically authorized staging target and credentials/maintenance window for deployment proof; production deployment is a separate authorization.

**Blockers and limits.**
- Access blocker: the plan records the private runner repository query as GitHub 404; no runner source or equivalent artifact is available, so cross-repository safety cannot be assessed and no runner details may be invented.
- Environment blocker: this sandbox has no docker CLI/Compose runtime, so actual Compose rendering and network behavior cannot be proven here.
- Owner/deployment blocker: no specific VPS, provider instance, region, address, credentials, or staging maintenance window is supplied; the plan selects only a provider-neutral profile.
- Scope safety blocker: without the runner's reviewed contract, tests cannot safely name a service, port, URL, authentication material, image, or secret.

### calibration-store — Shared calibration prediction and outcome storage

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — the record is durable, bounded, attributed, and its health is stated.**
Three defects sat behind one another:

* **Nothing configured storage.** `configure_storage()` existed and had zero
  callers, and the `app_state.db_session_factory` it fell back to was never
  assigned by anybody, so every deployment — not just tests — kept confidences
  and outcomes in `_HISTORY`. `api/server.py` now wires
  `calibration.configure_from_database()` at boot and logs the resulting scope;
  `configure_from_database()` never raises, because a calibration record is not
  worth failing a boot over.
* **`storage_status()` reported the wrong thing.** Its `scope` was derived from
  the last operation's *outcome*, so a configured shared database that had not
  been written yet reported `process_local`, and a transient write failure moved
  a shared table back into "process memory". Scope now follows the configured
  factory; a new `verified` flag says whether a read or write has actually
  succeeded, which is the distinction a health surface needs, and `retention`
  reports both caps.
* **The table had no bound.** `MAX_HISTORY` bounded one process's copy while
  `record()` inserted one row per prediction for the life of the deployment.
  `MAX_PERSISTED_PER_AGENT` (2 000) is now enforced on insert and by an explicit
  `prune(agent, keep=...)`; the newest rows are kept, ordered by primary key
  rather than timestamp because a caller may pass an explicit `at`.

`tests/unit/test_calibration_store_is_durable_and_bounded.py` (9 cases) runs
against a real SQLite table, so retention is measured in rows: 12 records under a
cap of 5 leave exactly the newest 5 plus an untouched neighbour, and the record
survives a cleared `_HISTORY`.
**Closed 2026-11-04 — the row names the model.** The paragraph that stood here
said each row carried `(agent, prediction_key)` and nothing about a model, and
that closing it needed a column, a migration and an owner decision on which
identity is authoritative. The column and the migration are done; the identity is
not an owner decision, because `docs/ai/CAUSAL_ENSEMBLE_CONTRACT.md` already
names `model_version` and `feature_hash` as fields of a component record and
`ml/saved_models/registry.json` is the authority for both.

* `calibration_observations.model_version` (120) and `.feature_hash` (64) are
  nullable with no server default, added by
  `alembic/versions/b4c5d6e7f8a9_calibration_observation_model_identity.py`,
  which is idempotent over a `create_all()` database and guarded like its
  siblings (`MIGRATE-OVER-CREATEALL`).
* `ai/core/calibration.record()` takes `model_version=` and `feature_hash=` and
  stores NULL when they are absent or blank. Blank is not an identity: an empty
  string compares equal to the next empty string, which would pool two
  unattributed models as though they were one.
* `assess()` reports the models a reading covers
  (`meta["models"]`, `meta["mixed_models"]`) and says in the note when a rate was
  pooled across models, because a rate pooled across two models is a
  calibration reading for neither.
* `_hydrate` restores the identity from the table, so a restart neither loses it
  nor launders an unattributed row into an attributed one.

Tests: `tests/unit/test_calibration_rows_name_the_model.py` (6 cases, including
the restart and the mixed-model note). Gate row
`calibration_history_is_durable_and_bounded` extended; the mutation that writes
`model_version=None` puts the file red.

**Still absent, and not claimed:** `GET /self/calibration` does not yet carry the
window/worker metadata the plan asks for, and nothing enforces that the identity
passed to `record()` came from the same registry entry that served the
prediction — that join is the inference path's to make.

**Root cause.**
Calibration is implemented as a module-global dict of per-agent records with a bounded in-memory eviction policy. The outcome ledger now feeds it, but only by passing an opaque decision ID as key; there is no canonical durable calibration schema/repository, model identity contract, atomic/idempotent persistence boundary, worker-shared reader, or truthful health/completeness response. The API assumes summary availability and treats empty local state as the result.

**Source evidence.**
- The committed plan explicitly requires durable shared prediction/outcome records keyed by decision/model identity, actual worker/window/timestamp/retention, and unavailable/incomplete states (docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:92-97). It also explicitly forbids a process-local ring or empty summary from impersonating durable evidence (same file:96).
- The source audit finding remains directly applicable: calibration monitoring is process-local and bounded; ai/core/calibration.py:41-50 defines MIN_SAMPLE/TOLERANCE and MAX_HISTORY=500, while ai/core/calibration.py:73-75 stores all state in module globals (_HISTORY) protected only by a process-local threading.Lock.
- ai/core/calibration.py:53-70 defines predictions/reports with agent, stated confidence, timestamp, and correct status, but no explicit decision_id, model_id, model version/artifact identity, worker identity, storage scope, or retention metadata. The key parameter at :77-95 is an opaque per-agent string; it can be passed a decision ID but does not bind a model identity.
- Writes and reads are process-local: record/resolve mutate _HISTORY at ai/core/calibration.py:77-110; assess snapshots _HISTORY at :113-120; summary returns only recorded/resolved/correct counts at :167-177. There is no durable backend, restart recovery, cross-worker read path, completeness indicator, or unavailable state.
- The only reader, GET /self/calibration, calls calibration.summary() and returns operator/minimum_sample/tolerance/agents/note (api/ai_core.py:239-260). It exposes neither worker/window/timestamps/retention nor shared-state health, and an empty result is not distinguished from unavailable evidence.
- Outcome linkage is a partial improvement but not remediation: ai/ledger/outcomes.py:120-132 creates an outcome timestamp and invokes _resolve_calibration; ai/ledger/outcomes.py:135-151 records with key=entry.id then resolves in the local calibration module, catches all failures, and logs a warning. There is no durable acknowledgement or identity match check.
- The linked decision ledger is itself a bounded in-process deque with an optional backend (ai/ledger/decisions.py:77-83). Its append path logs backend write failure and still returns the entry (ai/ledger/decisions.py:178-187), so it cannot establish durable calibration evidence by implication.
- A dependency-free HEAD smoke check demonstrated restart/worker loss: after recording router/d1, importlib.reload(ai.core.calibration).summary() returned {}; a subprocess recording router/d2 was visible only in that subprocess and a second subprocess returned {}. This confirms the plan finding without running a broker or service.
- Existing tests cover local semantics only: tests/unit/test_core_adapts_depth_without_changing_the_answer.py:273-358 tests confidence bands, unresolved records, agent separation, unknown resolution, and duplicate resolution; tests/unit/test_ledger_outcomes.py:138-160 checks one local outcome linkage and no-confidence behavior. No current test covers restart recovery, multi-worker sharing, durable retention/window metadata, model/decision identity mismatch, partial persistence, or unavailable shared state.

**Recommended failing-first fix.**
Failing-first: add contract tests for a fake durable store covering (1) decision_id + model/provider/version/artifact identity on every prediction/outcome, (2) idempotent duplicate/retry handling and mismatched outcome rejection, (3) restart and two-worker reads, (4) explicit time window/timestamps/retention, (5) partial/incomplete and backend-unavailable states, and (6) retention eviction without losing identity integrity. Then replace the calibration module's production _HISTORY path with one injected canonical durable repository using the application's approved DB/Redis backend and a unique event/decision identity; make prediction and outcome writes acknowledge persistence before reporting them as evidence. Update /self/calibration to return scope, worker/window, retention, last timestamps, completeness, and shared_state_unavailable/incomplete rather than an empty summary. Do not use the current process-local map as a production fallback; keep a local test double only.

**Tests and verification.**
- Source tests identified: tests/unit/test_core_adapts_depth_without_changing_the_answer.py:273-358 (local calibration behavior) and tests/unit/test_ledger_outcomes.py:138-160 (local outcome-to-calibration linkage). These are not persistence/restart/multi-worker tests.
- Attempted: pytest -q tests/unit/test_core_adapts_depth_without_changing_the_answer.py tests/unit/test_ledger_outcomes.py; exit 127 because pytest is absent from the base sandbox.
- Attempted: uv run --with pytest pytest -q tests/unit/test_core_adapts_depth_without_changing_the_answer.py tests/unit/test_ledger_outcomes.py; collection environment build failed on ed25519-blake2b because Python.h is unavailable.
- Attempted: uv run --no-project --with pytest --with pytest-asyncio pytest -q ...; exit 4 during repository conftest collection because fastapi is unavailable. With --confcutdir=tests/unit, collection then failed because numpy is unavailable. No repository pytest test was successfully executed in this environment.
- Dependency-free smoke executed successfully against HEAD: module reload and separate subprocess checks showed the stored calibration evidence disappears across restart and is not shared between workers.

**Dependencies.**
- A canonical durable backend and schema/migration owner (existing PostgreSQL/Redis choice must be made explicitly; no calibration-specific backend is wired today).
- A stable identity contract owned by the inference/decision path: decision ID, provider/model and version/artifact identity, and the exact prediction/outcome event linkage.
- Worker lifecycle/configuration for one shared reader and explicit retention/window policy, including clock/timestamp semantics and cleanup/TTL ownership.
- API/observability owner to define and expose measured, incomplete, unavailable, and shared-state-unavailable states without local fallback ambiguity.
- Disposable Redis/PostgreSQL integration-test infrastructure and the repository's missing Python test dependencies (pytest, numpy, fastapi; project dependency resolution additionally needs Python development headers for ed25519-blake2b).

**Blockers and limits.**
- Runtime test blocker: the sandbox has no pytest; the ephemeral project environment could not build ed25519-blake2b due missing Python.h, and a pytest-only environment could not collect repository tests because fastapi/numpy are absent.
- Implementation access/ownership blocker: no named calibration-store owner or canonical storage contract is identified in the inspected source/plan; the repository maintainer must assign the AI-core/inference, ledger, persistence, and API owners before schema/API changes.
- Integration proof requires a disposable shared backend and multiple worker processes; none was started because the task forbids live services/brokers and this review is read-only. No production deployment or broker access was needed or attempted.

### online-learning — Online learner label horizon, sample/window handling, and fit/predict feature schema

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — the learner carries its own schema identity and refuses
mismatches.** `ml/online_learner.py` now exposes `feature_schema_version`,
`feature_schema_hash` and `target_horizon_bars` on the instance, persists all
three, and the load path raises `RuntimeError` when a persisted learner is
missing any of them or carries different values — a numerically valid but
semantically different feature vector can no longer be fed to a model that was
trained on another. The label is the next-bar contract the public API advertises,
not the direction across the supplied window. Verified:
`tests/unit/test_ml_online_learner.py` (108 cases) passes, and its status-key
assertions cover the three new fields.

**Root cause.**
The learner treats a recent DataFrame as one flattened sample and derives its target from the first and last close, despite the public prediction contract saying next bar. Callers repeatedly submit recent overlapping windows, while neither caller nor learner canonicalizes timestamps, removes duplicates, proves the last bar is complete, or records consumed sample identity. The only model-input contract is an integer width; the extractor dynamically changes positional columns and then coerces width by zero-padding or tail truncation. Persistence serializes the learner and n_features but no ordered feature schema identity, so fit and predict can accept numerically valid but semantically different vectors.

**Source evidence.**
- docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:101-102 requires next-bar or explicitly versioned horizon, incomplete-bar exclusion, sort/deduplicate, overlap prevention, and persisted ordered names/version/hash with mismatch refusal; :146-147 requires a hand-computed next-bar/incomplete-bar test and schema mismatch test.
- AI_CONCERNS_AUDIT.md:44-45 records both findings as P2 confirmed on the audited main and says current code labels last-close versus first-close, repeatedly feeds overlapping windows, and pads/truncates feature vectors.
- ml/online_learner.py:428-447 defines a feature vector from the whole OHLCV frame and explicitly documents padding/truncation to integer n_features; it has no ordered feature-name list, schema version, or schema hash.
- ml/online_learner.py:450-482 builds columns from whichever OHLCV columns happen to exist and fills missing data-layer features with zero; this is positional/dynamic rather than an exact named schema.
- ml/online_learner.py:484-516 still pads shorter vectors with np.pad and truncates longer vectors with flat[:self.n_features]. Logging a warning is not a refusal and does not prevent semantically wrong fit/predict inputs.
- ml/online_learner.py:521-527 labels one sample as closes[-1] > closes[0], i.e. direction across the supplied window, not close[t+1] from features through t. ml/online_learner.py:708-724 documents predict_proba as next-bar probability but calls the same unversioned feature extractor.
- ml/online_learner.py:632-665 extracts exactly one X/y pair from the entire passed frame and sends it to partial_fit; there is no timestamp, completed-bar, sample-identity, or overlap/dedup guard.
- ml/online_learner.py:737-761 exposes/persists n_features and the joblib object/HMAC only; status and persistence contain no ordered names, schema version, schema hash, or consumed-sample watermark.
- ml/hourly_trainer.py:164-190 fetches a recent window and immediately updates; :201-226 passes the whole last-24-bars frame directly to partial_fit. ml/hourly_trainer.py:291-312 checks only age of bars.iloc[-1], not a closed-bar boundary, and :314-325 returns df.tail(n) without sorting or deduplication.
- api/online_learner.py:96-123 downloads data and returns df.tail(lookback) without sorting, deduplication, or incomplete-bar filtering; :282-325 passes that raw frame directly to learner.partial_fit. The API permits repeated admin calls over overlapping recent windows.
- tests/unit/test_ml_online_learner.py:321-333 only tests rising/falling whole-window labels, not a hand-computed next-bar label or incomplete-bar refusal; :336-346 explicitly expects width stability from padding/truncation. :492-508 tests repeated fits on the same frame as successful updates, and :539-554 only tests basic probability/invalid-column behavior.
- tests/unit/test_ml_online_learner.py:590-603 asserts the status key set and includes only n_features, not names/version/hash; tests/unit/test_daily_online_learner_schedule.py:32-60 covers startup scheduling only, not bar canonicalization or learner contracts.
- Focused execution was attempted with PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider tests/unit/test_ml_online_learner.py tests/unit/test_daily_online_learner_schedule.py tests/unit/test_online_learner_context_guards.py; it was blocked by 'bash: pytest: command not found' (exit 127). python3 -m pytest --version also returned '/usr/bin/python3: No module named pytest' (exit 1).

**Recommended failing-first fix.**
Write failing-first unit tests before implementation: a timestamped fixture with distinct close[t+1] must prove the selected next-bar (horizon=1) label and reject an incomplete/too-short frame; an unsorted duplicate fixture must prove canonical sort/dedup and repeated overlapping input does not increment updates; a reordered/missing/extra-column fixture plus persisted round-trip must prove exact ordered names, explicit schema version, and SHA-256 schema hash are required. Then add one canonical preparation path used by both fit and predict: require timestamps and a closed-bar cutoff, stable-sort and deduplicate on the canonical instrument/timestamp key, construct features through t with close[t+1], and persist/check a schema descriptor (ordered names, version, hash). Replace np.pad and slicing with an explicit mismatch refusal/abstention. Persist a consumed sample watermark or deterministic sample IDs so repeated overlapping windows are not treated as new evidence. Prefer the documented next-bar contract rather than inventing a different horizon; if the owner chooses another horizon, version it explicitly and test that contract.

**Tests and verification.**
- Add/first: hand-computed next-bar label test with features through t and target close[t+1].
- Add/first: incomplete latest-bar and too-short/unsorted/duplicate timestamp tests; assert refusal or canonical one-sample behavior and no update-count increment for reused overlap.
- Add/first: schema ordered-name reorder, missing/extra feature, version, and hash mismatch tests for both partial_fit and predict_proba; assert no padding/truncation and explicit refusal.
- Add/first: persistence round-trip test asserts names/version/hash and load refuses a tampered/mismatched schema; update status assertions accordingly.
- Existing tests to retain/update: tests/unit/test_ml_online_learner.py:336-346 currently enshrines padding/truncation and must be replaced with exact-schema refusal; :321-333 must stop treating whole-window direction as the next-bar contract.
- Execution caveat: no focused test results were obtained because pytest is not installed/available in this sandbox; run the focused learner, hourly-trainer/API caller, then full affected suite once the repository test environment is provisioned.

**Dependencies.**
- A maintainer/owner must choose and document the label contract; next-bar horizon=1 is the plan's existing documented direction, otherwise the alternate horizon needs an explicit version.
- The bar-data owner/feed contract must expose a canonical timestamp and a reliable completed/closed-bar boundary (or a deterministic interval cutoff) plus the instrument key used for deduplication.
- The feature-schema owner must define the ordered OHLCV/data-layer feature names and version/hash derivation, and coordinate the persisted artifact migration/retraining for existing learners.
- HourlyTrainer and API owners must route both callers through the canonical preparation path and define whether a persisted sample watermark/deterministic sample ID is the overlap policy.

**Blockers and limits.**
- Environment blocker: pytest is unavailable (`pytest: command not found`; `/usr/bin/python3 -m pytest`: No module named pytest), so actual focused test pass/fail evidence cannot be produced in this sandbox without provisioning the repository test environment.
- No external service, broker, live feed, production model, or deployment was used; runtime occurrence/frequency of overlap or incomplete bars remains unmeasured. The static code evidence is sufficient to keep the finding open.
- The shared worktree showed an unexpected pre-existing M uv.lock during review despite the requested clean baseline; this review did not edit or restore it, and it is unrelated to the learner finding.

### tool-approval — Tool requires_approval enforcement, risk-tier policy, registration consistency, and approval tests

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — all three findings are closed, and the fork is gone.**
The registry now enforces `requires_approval` independently of risk
(`ToolPermissionRegistry._requires_approval` is `permission.requires_approval or
risk in {LIVE_TRADING, IRREVERSIBLE}`), and an approval-gated tool refuses
anything but a registry-issued `ApprovalRef` bound to the exact action,
canonical parameter digest, requester and scope — a bare `approved=True` is
never authority. Duplicate names raise `duplicate tool permission` at
construction instead of silently overwriting (`tests/unit/test_ai_tool_permissions.py`
covers the flag on a PAPER tool, every tier, and duplicates). The ToolBus calls
`review` before dispatch and re-checks `approval_required` immediately before
handing the call to a handler, consuming the approval there. **The independent
catalog in `api/superadmin/ai_operations.py` is removed**: the review surface now
builds from `ai.departments.permission_registry()` — the same object the bus is
built from — so it lists the 96 registered actions (12 of them approval-gated)
rather than three hand-written names at a version nothing enforced, and it
returns 503 rather than an empty catalog if that registry cannot be constructed.
`tests/unit/test_superadmin_ai_operations_routes.py` now selects its cases from
the registry by risk and approval flag, pins that the listed catalog equals the
registry's, and pins that `live.order` — a name the old fork reviewed and no
department ever registered — is `tool_not_registered`.

**Root cause.**
ToolPermissionRegistry treats risk as the sole approval source even though ToolPermission separately stores requires_approval; ToolBus trusts that incomplete review. The registry constructor also uses silent last-write-wins name deduplication, while api/superadmin/ai_operations.py maintains a second unvalidated permission catalog.

**Source evidence.**
- The committed plan explicitly leaves this item as future work: docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:106 requires independent requires_approval enforcement, duplicate/contradictory-registration validation, and tests for each tier. The baseline-to-HEAD diff for core/ai_tool_permissions.py, ai/tools/bus.py, ai/departments/__init__.py, api/superadmin/ai_operations.py, and the focused tests is empty, so this HEAD contains no remediation for the finding.
- The original finding remains directly true in AI_CONCERNS_AUDIT.md:50: core/ai_tool_permissions.py:17-24 stores requires_approval, but review checks risk only; the audit states READ_ONLY/PAPER tools marked approval-required can be invoked without approval.
- core/ai_tool_permissions.py:23 defines requires_approval, but :44-56 review only checks risk at :50-55 and never reads permission.requires_approval. The live/irreversible risk check therefore does not constitute independent flag enforcement.
- ai/tools/bus.py:162-167 calls only registry.review and refuses/executes based on that result; no second requires_approval check exists at invocation. The canonical caller path is ai/departments/__init__.py:623-637 (registry built from actions) and :640-652 (handlers registered on ToolBus). Production startup wires it at core/startup_factories.py:1332-1354.
- A direct read-only probe on this HEAD constructed ToolPermission('probe', ..., each risk, requires_approval=True): READ_ONLY returned unapproved=True/(permission_granted), PAPER_TRADING returned unapproved=True/(permission_granted), while LIVE_TRADING and IRREVERSIBLE returned false only because their risk-tier logic requires approval. This is a concrete failing behavior, not a prose inference.
- core/ai_tool_permissions.py:38 builds _permissions with a dict comprehension, so duplicate names silently overwrite earlier registrations. A direct probe with dup=v1 READ_ONLY followed by dup=v2 LIVE_TRADING stored only v2 and returned its review; no duplicate or contradiction error was raised.
- The canonical department table is internally consistent today: a source/runtime probe found 53 actions and 53 unique names, and ai/departments/__init__.py:623-652 derives both registry and bus from all_actions(). However, this is construction by convention, not constructor validation; future/alternate registries can still bypass it.
- There is an independent policy fork in api/superadmin/ai_operations.py:14-21: a second private registry defines market.read, paper.order, and live.order with the older permissions-2026-09-05 version; its review endpoint uses that registry at :35-46. It is not the canonical department registry and has no tests for consistency or duplicate/contradictory policy.
- Current callers do not make this finding safe by themselves: ai/agent/loop.py:132-149 filters planner choices to implemented READ_ONLY actions, then invokes the bus without approved at :245-252; ai/agent/runtime.py:167-192 builds the bus with live_mode=False and also supplies no approval. Those caller restrictions do not enforce a requires_approval=True flag on a READ_ONLY or PAPER tool if one is later registered/invoked directly.
- Existing tests cover only tier-implied approval. tests/unit/test_ai_tool_permissions.py:29-41 asserts READ_ONLY/PAPER are allowed and LIVE requires approval/live mode; :44-48 covers IRREVERSIBLE. tests/unit/test_ai_tool_bus.py:76-83 covers unapproved LIVE/IRREVERSIBLE. tests/unit/test_departments_cluster_a.py:199-209 covers an unapproved live order. No test sets requires_approval=True on READ_ONLY or PAPER, no test asserts every risk tier, and no test rejects duplicate/contradictory registrations.
- Focused pytest execution could not be completed: pytest is not installed (pytest command not found), and uv run --frozen --no-sync pytest failed to spawn pytest. The read-only Python probes above executed successfully.

**Recommended failing-first fix.**
Failing-first: add parameterized registry tests for requires_approval=True on READ_ONLY, PAPER_TRADING, LIVE_TRADING, and IRREVERSIBLE; assert unapproved review is refused and approved behavior preserves each tier's additional constraints. Add duplicate-name and contradictory-metadata constructor tests. Then change core/ai_tool_permissions.py review to require approval when permission.requires_approval OR the risk tier is LIVE_TRADING/IRREVERSIBLE, preserving live_mode checks, and reject duplicate tool_name entries before constructing the dict. Consolidate or explicitly derive the superadmin review catalog from the canonical registry; do not mark fixed until those tests run and pass.

**Tests and verification.**
- Executed direct behavior probe against core.ai_tool_permissions.ToolPermissionRegistry: requires_approval=True was bypassed for READ_ONLY and PAPER_TRADING; this is the failing-first reproduction.
- Executed direct duplicate-registration probe: duplicate name silently selected the later ToolPermission rather than raising.
- Executed canonical action consistency probe: all_actions() returned 53 names with 53 unique names; permission_registry() held 53 entries. This confirms no current canonical duplicate but does not prove future registrations are protected.
- Existing approval tests inspected: tests/unit/test_ai_tool_permissions.py:22-49, tests/unit/test_ai_tool_bus.py:66-83, and tests/unit/test_departments_cluster_a.py:131-209. They pass only by source inspection here; the pytest runner was unavailable, so no suite result is claimed.

**Dependencies.**
- Maintainer/owner of core/ai_tool_permissions.py must implement and review the shared approval/duplicate-validation contract.
- Maintainer/owner of ai/departments/__init__.py must keep the canonical action table and registry/bus construction aligned.
- Maintainer/owner of api/superadmin/ai_operations.py must remove or formally derive its duplicate permission catalog from the canonical registry.
- Focused pytest dependencies are declared in pyproject.toml/requirements-dev.txt but are not installed in this sandbox.

**Blockers and limits.**
- Test execution is environment-blocked: pytest is absent and uv run --frozen --no-sync could not spawn it; installing dependencies was not performed because this was a read-only review.
- The task states the worktree is clean, but git status on this checkout reports pre-existing M uv.lock; this review did not modify it and no production or external action was taken.

### gateway-auth — Canonical AI gateway JWT authorization

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — verified in the current tree, not taken from the plan.**
`APIGateway._verify_token` no longer decodes tokens itself: it calls
`api.auth._decode_token(token, require_gateway_claims=True)` and then applies the
role hierarchy, and `generate_token` delegates to `auth.jwt.create_access_token`,
so there is one verifier and one issuer. The properties the dossier asked to
test are covered in `tests/unit/test_gateway_auth.py`: missing required access
claims (parameterised), expired and wrong-context tokens, a revoked `jti`, and a
legacy `user_id`-only token that is explicitly not accepted, plus a test that the
gateway issues a canonical token. The `user_id` compatibility fallback is gone.

**Root cause.**
api.gateway.py retained a standalone HS256 verifier and token issuer instead of consuming one canonical access-token contract. The verifier permits legacy user_id and tokens without exp/type/jti/iss/aud, while its issuer creates a 24-hour token without type or jti; revocation is never consulted. The canonical code itself lacks an issuer/audience contract and currently has a documented shared-store fail-open path, so prose or existing generic JWT tests cannot establish this behavior as fixed.

**Source evidence.**
- The committed plan explicitly leaves this action pending: docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:107 requires removing duplicate legacy JWT verification and enforcing canonical claims, lifetime, token type, issuer/audience, and revocation; the verification matrix repeats the missing-expiry/type/issuer/audience/revocation tests at :153.
- The source audit says canonical authentication is stronger and consolidation is feasible (AI_CONCERNS_AUDIT.md:114), but the current HEAD still has a separate verifier in api/gateway.py:325-367. It directly calls jwt.decode(token, self.auth_secret, algorithms=["HS256"]) at :337 with no required-claim options, accepts legacy user_id as well as sub at :339-340, and checks neither token type, issuer, audience, nor revocation. Expiration is only checked when an exp claim happens to be present; a missing exp is accepted.
- The same legacy verifier protects every affected API caller: status at api/gateway.py:188-189; admin strategy activate/deactivate at :201-215; superadmin kill-switch at :218-223; trader order submission at :228-230; and the WebSocket stream at :282-303 (especially :298-300). The gateway is reachable standalone per api/gateway.py:11-24 and is mounted when ENABLE_GATEWAY=true by core/startup_helpers.py:258-272.
- api/gateway.py:369-384 is a second noncanonical issuer: generate_token defaults to 24 hours and emits only sub, role, iat, and exp (:377-381), omitting canonical jti and type. By contrast auth/jwt.py:create_access_token documents/injects exp, iat, jti, and type=access at :121-137; auth.jwt.decode_access_token checks type and jti revocation at :152-175. api/auth.py:_decode_token is the stronger API verifier: it requires sub and exp in jwt.decode options at :137-142, requires type=access at :144-147, and checks the revocation blacklist at :149-177. api/gateway.py imports neither canonical helper nor auth.service.
- Neither inspected canonical auth/jwt.py nor api/gateway.py defines or validates issuer/audience claims: auth/jwt.py:create_access_token only emits jti/type/exp/iat plus caller data at :121-137, and gateway.generate_token has no iss/aud at :377-384. Issuer/audience values therefore need an explicit auth-owner contract before enforcement can be safely added.
- Revocation is not actually fail-closed even in the current canonical API path: auth/service.py:_TokenBlacklist.is_revoked documents that a Redis read failure falls back to process memory and can treat a token revoked elsewhere as valid at :121-146. This is an independent dependency of the requested revocation guarantee, not evidence that the gateway is fixed.
- There is no dedicated APIGateway auth test. The only API-gateway-specific test found is tests/unit/test_startup_helpers_contracts.py:193-208, which tests opt-in mounting with a mocked module and never verifies a token. Existing tests/unit/test_jwt_pyjwt.py:67-108 cover canonical create/verify, expiry, tampering, and missing sub, but not APIGateway; tests/unit/test_v17_fixes.py:47-105 cover ws_live delegation to auth.jwt.decode_access_token, not api.gateway._verify_token. tests/unit/test_token_revocation_survives_redis.py:84-146 explicitly pins the current fail-open Redis degradation.
- Static syntax validation passed: python3 -m compileall -q api/gateway.py auth/jwt.py (exit 0). The requested focused pytest set was not executable in this sandbox: pytest is not installed, and uv run --offline failed because torch==2.14.0 was not cached. No live broker, service, or external service was run.

**Recommended failing-first fix.**
Failing first, add APIGateway unit tests for missing exp, expired exp, missing/wrong type (including refresh-purpose), wrong/missing issuer and audience, revoked jti, and generated-token lifetime/claims; exercise status, admin, kill-switch, order, and WebSocket callers. Then remove api.gateway's direct jwt.decode and generate_token implementation, delegate all access-token verification/issuance to one canonical verifier/issuer (prefer a shared auth.jwt/api.auth helper returning the payload), remove the user_id compatibility fallback, enforce required sub/exp/type/jti plus exact issuer/audience and the configured canonical lifetime, and use the same path for HTTP and WebSocket. Make revocation-store read failure reject risk-sensitive gateway calls rather than silently accept; retain a separate explicitly documented policy only if the auth owner approves it.

**Tests and verification.**
- Existing: tests/unit/test_startup_helpers_contracts.py::test_gateway_opt_in_mounts_only_when_app_exists (mounting only; no auth coverage).
- Existing: tests/unit/test_jwt_pyjwt.py::test_create_and_verify_token, test_token_with_custom_expiry, test_expired_token_raises, test_tampered_token_raises, and test_missing_sub_raises (canonical helper only; not gateway).
- Existing: tests/unit/test_v17_fixes.py WebSocket validation tests call auth.jwt.decode_access_token (not api.gateway._verify_token).
- Existing: tests/unit/test_token_revocation_survives_redis.py pins that a revoked token currently reads valid after Redis failure; this confirms a remaining revocation policy defect rather than a passing gateway control.
- Attempted actual command: pytest -q tests/unit/test_startup_helpers_contracts.py tests/unit/test_jwt_pyjwt.py tests/unit/test_token_revocation_survives_redis.py tests/unit/test_v17_fixes.py; blocked because pytest is unavailable. Offline uv retry was blocked by uncached torch==2.14.0. Required regression suite should add HTTP and WebSocket gateway cases for missing/expired/wrong-purpose/revoked/wrong-issuer/wrong-audience tokens and assert no route-side action occurs.
- Add a source-level duplicate-verifier guard asserting api/gateway.py has no direct jwt.decode and delegates to the canonical helper; add a token-issuer contract test asserting exact max lifetime, iss, aud, type=access, jti, sub, and exp.

**Dependencies.**
- Auth/security owner must define immutable issuer and audience values and the exact gateway access-token lifetime; neither is currently defined in auth/jwt.py.
- Shared revocation-store/Redis owner must decide and implement fail-closed behavior for revocation read failure; current auth/service.py:121-146 explicitly allows a revoked token from another worker after a Redis error.
- API gateway/startup owner must migrate both standalone and ENABLE_GATEWAY-mounted deployments, including the WebSocket path, to the canonical helper.
- PyJWT, FastAPI, Redis test doubles, and the repository's pytest environment are required for the proposed executable tests.

**Blockers and limits.**
- No source-access blocker: the relevant files and callers are present locally. No production or external service access was used.
- Environment blocker: pytest is not installed; uv run --offline cannot resolve the repository environment because torch==2.14.0 is missing from cache. Only compileall could be run.
- Shared-worktree caveat: the worktree was not clean at final inspection; uv.lock is modified by another shared worker. No file was edited by this review, and the lockfile change was not attributed to this task.
- Owner decision blocker: issuer/audience semantics and fail-closed Redis revocation behavior must be specified before implementation; inventing claim values or silently changing logout behavior would be unsafe.

### trading-pause — Trading pause-store failure behavior: pause-state reads and entry-submission call graph

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — closed, both halves.** The order gate now reads the pause
state through `ConfigStore.get_with_status()`, which answers with the value *and*
whether any store could be read; `(None, False)` is a halt, not permission, and a
value of `1` is a halt. `ConfigStore.get()` — which swallowed Redis and DB
failures and returned its default, making the old "pause state unavailable"
branch unreachable — is no longer on this path. `POST /engine/pause` and
`/engine/resume` write the shared flag **first** and return 503 when it was not
persisted (previously they ignored `set()`'s result and answered `{"ok": true}`
regardless), and they report `engine_config_persisted` plus a warning when only
the config document failed to save. `tests/unit/test_pause_gate_is_fail_closed.py`
(11 cases) drives the real method against an unreadable store, a raising store,
`1`, `"0"`/absent, and a missing store object, and covers the endpoints; the
earlier test that patched `get` to raise is kept and re-pointed. The unit-test
process has no database and no Redis, so `tests/unit/conftest.py` supplies a
readable stand-in store — for the gate's own tests it is removed, which is why
those are the ones that pin the refusal.

**Root cause.**
The pause gate treats inability to read authoritative pause state as permission to continue, both because _check_trading_paused catches and suppresses errors and because ConfigStore.get returns the same default for backend outage and a proven-missing key. In addition, the direct ExecutionEngine submission path does not consume this pause gate at all, so API-level placement cannot establish a system-wide pause invariant.

**Source evidence.**
- The committed plan explicitly requires this finding to fail closed: docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:108 says a pause-store read failure must return halted/503 and cannot continue toward order submission; the traceability table at :154 repeats that a config-store error must prevent submission.
- The current pause reader is fail-open at api/trading.py:108-127. It reads config_store.get("engine_paused", "0") at :116-119, raises 503 only for value "1" at :120-123, but catches every other exception at :124-127, logs that the check was skipped, and returns normally.
- ConfigStore.get itself conflates unavailable and absent state: core/config_store.py:171-200 catches Redis errors at :186-187, falls back to _db_get whose failures return None at :106-121, and returns the caller's default at :200. Thus an unavailable Redis/DB can be observed by the pause checker as "0"/not paused without an exception.
- The REST entry path invokes the pause check before any side effect at api/trading.py:1136-1139, then proceeds through validation/risk/compliance and calls _route_to_broker at :1169-1174. The broker boundary is api/trading.py:744-768, where _user_broker_call(..., "place_market_order") is reached.
- The pause writer is api/superadmin/platform.py:839-861: /engine/pause writes engine_paused="1" at :845-848 and resume writes "0" at :857-860, but both ignore the boolean result of ConfigStore.set. A failed write can therefore be reported as successful, although the reviewed finding is primarily the read-failure path.
- A separate canonical execution path bypasses the API pause check. execution/engine.py:1344-1370 runs PreTradeGate only; no config-store or engine_paused read is present. Its submission method starts at :1393 and calls self._broker.place_order through call_broker at :1428-1463 (and executes it at :1465-1473). The execution data-flow documentation also identifies broker.place_order as the runtime submission boundary at execution/execution.py:30-39.
- HEAD is 3da4d1dedd65cc2b544e926f9da76b06d1eeff82. The diff from audited main 17facf603a3558019390e3bb2f7390cd3827ddad contains no api/trading.py, api/superadmin/platform.py, core/config_store.py, execution/engine.py, or pause test change; HEAD's fixes concern paper-mode isolation and ambiguous FIX outcomes, not this finding.

**Recommended failing-first fix.**
Make the pause read availability-aware without changing general ConfigStore.get callers: add/reuse a status-returning ConfigStore read that distinguishes (value absent, store available) from (store unavailable), treat a missing ConfigStore or unavailable read as HTTP 503 with an explicit halted/unavailable detail, and retain 503 for engine_paused=1. Make /engine/pause and /engine/resume fail/report unavailable when ConfigStore.set returns false. Route the direct ExecutionEngine entry through the same authoritative pause gate immediately before submission (or a shared pre-trade gate used by both API and engine); on unavailable/paused, return a blocked/halted result and never call the broker. This is the smallest safe failing-first change that covers both observed entry graphs.

**Tests and verification.**
- Existing coverage: tests/unit/test_trading_unavailable_guards.py:23-27 tests unavailable kill-switch state, but contains no pause-store failure test; lines :16-20 cover unavailable risk only.
- Existing structural coverage: tests/unit/test_graphql_orders_are_gated.py:209-228 asserts the GraphQL mutation invokes _check_trading_paused among the REST gates, but it does not inject a pause-store error or assert zero broker calls.
- Add a unit test for _check_trading_paused with config_store.get (or the status API) raising/returning unavailable: assert HTTP 503, halted/unavailable detail, and no continuation.
- Add an integration/call-graph test for place_order with a broker spy and an unavailable pause store: assert 503 and broker place_market_order call count is zero.
- Add a direct ExecutionEngine test with the same unavailable/paused store and broker spy: assert a blocked report/halted result and zero self._broker.place_order calls.
- Add positive/negative state tests: engine_paused="1" returns 503; a proven available absent/"0" value permits the gate; a failed pause writer returns unavailable rather than claiming pause/resume success.
- Test execution attempted: uv run --no-project --with pytest pytest -q tests/unit/test_trading_unavailable_guards.py could not collect because the isolated environment lacked fastapi. uv run --frozen pytest --version could not build ed25519-blake2b because Python.h is unavailable. No focused test result was therefore obtained.

**Dependencies.**
- core.config_store.ConfigStore and its Redis/DB backend availability semantics; a status-aware read must distinguish outage from absent engine_paused.
- api/superadmin/platform.py pause/resume writer and api/trading.py REST order entry are the API-side control owners in the repository; execution/engine.py is the direct execution/submission owner. No human CODEOWNERS/owner identity was present in the inspected evidence.
- A disposable Redis/DB or deterministic fake store and broker spy are required for the requested failure-injection/integration proof; live broker/provider access is neither needed nor permitted.
- The shared gate contract must define whether blocked direct-engine calls return a blocked ExecutionReport or raise an unavailable exception, while preserving existing risk-gate behavior.

**Blockers and limits.**
- The repository worktree was not clean during review: git status reported a pre-existing modified uv.lock; no files were changed by this review.
- The sandbox has no system pytest; the project uv environment is not runnable here because dependency resolution/build fails on ed25519-blake2b requiring missing Python.h, and the isolated pytest attempt lacks fastapi.
- No runtime Redis/DB/broker integration was run, per the read-only/no-live-broker constraints; source evidence is sufficient to keep the finding open but not to claim runtime reachability frequency.

### authorized-scan — PR #370 authorized-scan enable/disable state and audit atomicity; corrupt-versus-missing findings preservation; production app:app router registration and 2FA auth

**Status:** `partially_fixed` (2026-11-04) — the two remaining halves are owner operations on committed data · **Review confidence:** `high`

**Update 2026-11-04 — what is left here is not code.** Both open halves are
operations on committed artifacts that this repository's audit trail already
attributes to an owner decision, and neither is a defect in a code path:

* the corrupt-versus-missing distinction needs the committed
  `data/XAUUSD_40Y.csv` repaired or quarantined — a data-provenance operation, in
  the same class as the gate-D artifact, and rewriting the bytes locally would
  destroy the evidence of the corruption;
* the authorized-scan router registration and 2FA posture is settled in
  `security/authorized_scan/api.py` (mounted, 2FA-gated), but PR #370 should not
  be merged wholesale and re-deriving its intent needs the owner's review of that
  PR's scope rather than a silent reimplementation.

Nothing in this pass changed them, and no code was written to look like it did.

**Root cause.**
The PR implementation has three independent integration/control defects: state-file persistence and newline audit append are separate operations with no transaction/rollback, generic JSON defaults erase the distinction between absent and corrupt evidence, and the router was mounted only in api/server.py:create_api_app while the canonical deployed app is app.py:app through core/router_registry.py. The current HEAD did not merge the PR feature at all, so none of these findings can be marked fixed on this HEAD.

**Source evidence.**
- Plan requires these three controls in Phase 6: atomic scan enable/disable plus audit with fail-closed behavior, distinct corrupt/missing findings with no overwrite, and registration/testing against exact app:app (docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:112-117; traceability:143-145).
- The audit labels all three PR-head findings confirmed and unmerged: kill-switch clear writes enabled=false before audit, production router is absent from app:app, and corrupt findings are downgraded to empty and may be rewritten (AI_CONCERNS_AUDIT.md:41-43).
- Current HEAD 3da4d1ded is not the PR ref: PR ref is origin/arena/f44d0644-hopefx-ai-trading@4903bdad165068ee4dc011b6da2edaa0f511bb27, it is not an ancestor of HEAD, and HEAD contains zero tracked security/authorized_scan or test_authorized_scan files.
- On the PR ref, security/authorized_scan/api.py:155-165 calls store.set_kill_switch(body.enabled,...) at line 163 and only then store.audit(...) at line 164; an audit exception after clearing leaves scanning enabled=false with an error and no durable audit acknowledgement. The route is nominally protected by require_superadmin_2fa at :156.
- On the PR ref, security/authorized_scan/store.py:100-114 returns the same default for FileNotFoundError, OSError, and JSON ValueError; :138-140 turns any read result that is not a list into []; :151-155 exposes findings through that lossy path. Missing and corrupt/unreadable state are therefore not distinct, and the docstring's claim that corruption is logged is not implemented in those lines.
- On the PR ref, security/authorized_scan/api.py:289-316 returns store.findings() as an ordinary findings list/count, so corrupt state can present as zero findings. security/authorized_scan/runner.py:146-166 reads existing findings and unconditionally calls store.set_findings(existing), allowing a corrupt file that was read as [] to be overwritten during a run.
- On the PR ref, isolated router tests construct a new FastAPI app and include the router directly (tests/unit/test_authorized_scan.py:578-591); test_every_route_requires_2fa checks prefixed scan paths and 2FA override behavior at :594-628, but it does not exercise app:app. The test inventory at :143-659 has no audit-write-failure test, corrupt-findings preservation test, or production-app registration test.
- Canonical current production flow is app.py:254-263, where app:app calls core.router_registry.register_routers. The current registry's canonical inclusion list is core/router_registry.py:316-365 and contains no authorized-scan import or router. Current app.py:307-309 adds a different kill-switch router only; no authorized-scan route is registered. Thus the current HEAD cannot expose the PR router through app:app.
- The existing current-HEAD tests relevant to this surface are tests/unit/test_core_router_registry.py and tests/unit/test_route_auth_closed.py (the latter's auth checks include dynamic-strategy gating at :34-67), but there is no current-HEAD authorized-scan test file. A focused pytest attempt was made and could not start because neither system Python nor .venv contains pytest (ModuleNotFoundError).
- Read-only review observed shared-worktree status M uv.lock despite the supplied clean-worktree claim; no file was changed and no broker, service, external API, or production path was run.

**Recommended failing-first fix.**
Failing-first, port only reviewed authorized-scan code rather than merging the branch. First add a kill-switch audit-failure test that starts enabled, injects audit persistence failure during disable, asserts an explicit unavailable/5xx result and that the switch remains enabled; implement a single durable transaction/locked journal or compensating rollback that never exposes enabled=false without acknowledged audit. Add malformed-JSON, unreadable-file, and wrong-top-level-type findings tests that assert corruption is surfaced as an unavailable state, original bytes are preserved/quarantined, and neither API nor runner writes findings. Implement typed missing-versus-corrupt reads and make runner/API refuse writes/return explicit unavailable responses on corruption. If the feature remains owner-approved, register the repaired router in core/router_registry.py (the canonical app.py:app path), retain require_superadmin_2fa on every endpoint, and add tests against the actual app:app for route presence plus unauthenticated/insufficient-2FA denial; do not rely on the isolated router factory. If the owner does not retain the feature, leave it absent rather than registering an unreviewed branch router.

**Tests and verification.**
- Required new regression: injected audit sink/write failure while clearing the scan kill switch; assert fail-closed enabled state, no false success, and explicit unavailable response.
- Required new regression: missing findings file returns an explicit empty/missing state, while malformed JSON, unreadable file, and non-list JSON return corrupt/unavailable; assert original bytes remain unchanged and no runner/API overwrite occurs.
- Required new integration regression: import the canonical app:app, assert representative /api/superadmin/scans routes are registered only when the feature is retained, and assert no token/invalid or non-2FA principal is denied while a verified superadmin path is admitted.
- Existing PR tests (not current HEAD) are tests/unit/test_authorized_scan.py:test_kill_switch_blocks_a_run_that_has_already_started (:388-412), test_audit_chain_verifies (:445-450), atomic-write tests (:481-495), and isolated 2FA route tests (:594-628); none prove the three required failure cases or app:app reachability.
- Attempted current-HEAD focused suite: pytest -q tests/unit/test_core_router_registry.py tests/unit/test_route_auth_closed.py; blocked before collection because pytest is unavailable in both system Python and .venv. No test result is claimed.

**Dependencies.**
- Owner decision that authorized-scan remains an in-scope capability on this HEAD before adding production routes.
- A reviewed, immutable PR #370 source selection (4903bdad...) and individual cherry-pick/backport review; no wholesale branch merge.
- Durable persistence/audit semantics, including locking or transactional journal behavior across concurrent app workers and a defined corrupt-state recovery/quarantine procedure.
- Canonical FastAPI auth dependency api.superadmin._shared.require_superadmin_2fa and the app.py -> core/router_registry.py registration contract.

**Blockers and limits.**
- Environment: pytest is not installed in system Python or /home/ubuntu/repo-audit/.venv, so focused tests could not execute; install/restore the repository's approved test environment before runtime verification.
- Shared-worktree state: uv.lock is modified (M) contrary to the supplied clean-worktree statement; it was not touched, reset, or used as evidence of a code fix.
- Owner/scope: current HEAD has no authorized-scan package; production registration cannot be safely implemented until the owner confirms the capability remains in scope and the PR code is individually reviewed.
- No production or external-access blocker was encountered for static review; no live broker, broker, external service, or production change was used.

### order-intent — Durable order intent and reconciliation

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — the intent is written before the broker call.** 
`TradeExecutor` keeps a write-ahead intent journal: the intent is recorded before
`place_market_order` and cleared only once the position is tracked, and
`_refuse_if_unresolved_intent()` under `_intent_lock` refuses a new order while an
unresolved intent exists, so a crash between submit and tracking cannot be
followed by a second submission that doubles the exposure. `require_durable_intent`
is on by default for anything that is not paper/simulation/backtest, and the
unresolved intents at boot are reconciliation candidates for the broker diff.
Verified: `tests/unit/test_order_intent_journal.py` and
`tests/unit/test_order_intent_reconciliation.py` pass in the 134-case sweep above.

**Root cause.**
The safety state is split across a process-local FIX latch, a non-authoritative best-effort Redis journal, and a symbol-only position snapshot. There is no durable order lifecycle/state machine shared by FIX, REST, TradeExecutor, and startup; no venue query keyed by client_order_id; and no startup gate that keeps entries/replacements refused while an intent is unknown or reconciliation is unavailable. Risk-position publication is also treated as non-critical bookkeeping.

**Source evidence.**
- Plan requires (a) durable client-order identity and unknown/reconciliation replacement blocking, (b) durable intent before live submission, (c) restart reconciliation before new entries, and (d) refusal on journal/risk-state outage: docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:68-74.
- The audit finding remains explicitly applicable: ambiguous FIX failures and best-effort live intent journaling are listed as P1 confirmed findings with remediation requiring durable identity, venue reconciliation, and refusal before submission: AI_CONCERNS_AUDIT.md:30-32.
- TradeExecutor generates a client ID and passes it to its broker at execution/trade_executor.py:444-453, but _journal_intent is explicitly best-effort: missing state_store returns without refusal at :603-610 and journal write exceptions are logged while execution continues at :612-652.
- The async Redis implementation also swallows order-journal write failures and returns success to its caller at execution/redis_state.py:493-505. Therefore a Redis outage can still be followed by a live broker call.
- Restart code does call PositionManager.audit_order_intents after restoring positions at execution/position_manager.py:667-694, but this is an audit/log path only. Confirmed-by-symbol intents are cleared at :721-733; unconfirmed intents are only returned/logged/aged at :735-760, with no execution gate. The startup caller only logs restore success/failure at core/startup_factories.py:2574-2597 and does not refuse new entries based on unresolved intents.
- Broker reconciliation is positions-only. execution/position_manager.py:815-875 calls broker.get_positions(), with no client-order-ID venue lookup. If that call fails, :822-828 keeps the persisted view as UNVERIFIED; audit_order_intents can then clear an intent solely because its symbol remains in that unverified persisted view at :725-733.
- The recent FIX patch correctly classifies a sent-but-unacknowledged order as FIXOrderOutcomeUnknown and returns without REST fallback at execution/fix_router.py:484-520. It latches _halted and _unknown_fix_order_ids only in process memory at :386-426; those fields are initialized empty on every new router at :194-201. A restart therefore loses the replacement block and unknown identity.
- FIX uses the request client ID at execution/fix_router.py:557-566, but the OANDA fallback accepts only symbol/direction/units and sends no client-order/idempotency identity at :108-160; the explicit-rejection fallback call is at :501-526. Thus FIX and REST do not share one venue-reconcilable idempotency identity.
- Risk publication still fails open after a fill: execution/trade_executor.py:535-548 catches notify_position_opened failures and continues. Exposure is derived from tracked/open-position counters at risk/manager.py:2875-2894.
- API idempotency is only client-to-API. api/trading.py:1142-1153 explicitly says the database UNIQUE(client_order_id) is not used by production engine writers and points to the best-effort journal instead; it does not prove engine-to-venue durability.
- Existing tests prove only partial behavior: tests/unit/test_fix_router_ambiguous_outcome.py:28-59 and :63-119 cover typed timeout and no REST/replacement within one router instance; tests/unit/test_order_intent_journal.py:165-215 cover healthy write-ahead ordering/clear; tests/unit/test_order_intent_journal.py:239-259 explicitly expect missing-store execution and journal-clear failure to remain successful, which conflicts with the plan's live journal-outage refusal; tests/unit/test_order_intent_reconciliation.py:101-188 cover symbol-based audit/aging and :191-204 assert no broker action, not venue order reconciliation; tests/unit/test_order_idempotency.py:139-167 cover only the API idempotency store. No test covers restart persistence of unknown FIX state, unresolved-intent entry blocking, client-ID venue lookup, or risk-notification failure blocking the next entry.
- Dependency-free syntax validation passed with python3 -m compileall over the audited source and focused tests (compileall: PASS).

**Recommended failing-first fix.**
Failing-first tests should require that a live TradeExecutor refuses without a durable store and refuses when the intent write raises/does not acknowledge; require a fake restart with an unresolved intent to refuse every new/replacement entry; require broker lookup by the same client_order_id to resolve filled/rejected/absent states and to retain unknown when lookup is unavailable; and require notify_position_opened failure to block the next entry. Then make the smallest in-place change: add an acknowledged durable create-intent operation (raise/return false on outage) and gate live submission on it; persist intent status as intent/unknown/reconciliation/filled/rejected with the client ID; use that same ID on every permitted route, including an explicit REST fallback; add a venue lookup/reconcile API keyed by client ID and refuse on unavailable/ambiguous results; persist and reload the reconciliation latch before enabling entries; and convert risk publication failure into a durable unknown state/entry halt until authoritative position reconciliation succeeds. Do not auto-cancel or auto-retry an ambiguous order.

**Tests and verification.**
- Existing focused tests inspected: tests/unit/test_order_intent_journal.py, tests/unit/test_order_intent_reconciliation.py, tests/unit/test_fix_router_ambiguous_outcome.py, tests/unit/test_order_idempotency.py, and tests/unit/test_execution_router_outcome_integrity.py.
- Attempted focused pytest command: pytest -q tests/unit/test_order_intent_journal.py tests/unit/test_order_intent_reconciliation.py tests/unit/test_fix_router_ambiguous_outcome.py tests/unit/test_order_idempotency.py tests/unit/test_execution_router_outcome_integrity.py; could not run because pytest is not installed.
- Attempted offline runner: uv run --offline --with pytest ...; blocked while building the repository because cached setuptools>=61.0, wheel>=0.46.2, and pip>=26.0.1 were unavailable. No external services, Redis, broker, or live route was used.
- python3 -m compileall -q on audited source and focused tests: PASS.

**Dependencies.**
- Execution/order-routing owner must define one durable order state machine and client_order_id contract shared by TradeExecutor, FIXRouter, OANDA fallback, and any OMS/smart-router callers.
- Broker adapter owner must expose a deterministic venue status/order lookup by client_order_id (or an equivalent immutable venue identity) for FIX and REST; current brokers/base.py get_order is keyed by order_id, not client order ID.
- Persistence owner must provide an acknowledged durable store with atomic or transactional intent/status updates and startup availability/readiness semantics.
- Risk/position owner must make position publication and authoritative broker-position reconciliation part of the entry gate; notification failure cannot remain informational.

**Blockers and limits.**
- Behavioral pytest execution is environment-blocked: /usr/bin/python3 has no pytest; the offline uv attempt also lacks cached setuptools, wheel, and pip. Installing dependencies would require package retrieval, which was not performed under the read-only/no-external-services constraint.
- A venue-specific client-order-ID query contract is not present in the inspected canonical adapters; implementation cannot safely invent FIX/OANDA reconciliation semantics or claim venue reconciliation from current position snapshots alone.
- No owner/access blocker was found for local source review. Production broker, Redis, deployment, and advisory access were intentionally not used per task constraints.

### inference-contract — Typed, measured inference and quality gates

**Status:** `partially_fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — verified state, re-read against the source.** The typed
refusal half of this dossier is in place and pinned: the predictors expose a
frozen `PredictionResult`, the probability policy refuses rather than returning a
number it cannot stand behind (`tests/unit/test_probability_policy_refusals.py`,
18 cases), and an all-unmeasured ensemble reports `consensus="unmeasured"` with
`prediction=None`/`confidence=None` instead of an empty average
(`tests/unit/test_mtf_ensemble_leakage.py`, `test_robust_predictor_branches.py`,
`test_unified_macro_probability.py`). **Still open:** the dossier's single frozen
contract carrying provider/model/chain and artifact identity *beside* the
refusal reason is not one type yet — identity lives in the model registry and in
the new eval provenance rather than on `PredictionResult` — and the calibrator is
still applied without a binding to the model that produced the confidence.
Closing that needs the identity contract this dossier lists under Dependencies,
and inventing a canonical form for it is what the fail-closed requirement forbids.

**Root cause.**
There are multiple independently callable inference implementations with incompatible return semantics. InferenceEngine has newer refusal/measurement metadata, while core/signal_engine continues to call legacy/hybrid predictors returning scalar probabilities and neutral/base-confidence fallbacks. Calibration, class-label interpretation, feature completeness, drift/data-quality evidence, and registry eligibility are consequently advisory or path-dependent rather than enforced at the execution boundary.

**Source evidence.**
- Overall Phase 2 finding remains open on HEAD 3da4d1dedd65cc2b544e926f9da76b06d1eeff82: the repository has partial hardening in InferenceEngine, but no single typed contract and the core signal route still bypasses it.
- The primary scorer clears measurement state at ml/live_inference.py:474-476 and records last_scored_features only immediately before predict_proba at :580-584; InferenceEngine refuses a scorer that returned 0.5 without scoring at ml/inference_engine.py:1753-1765. This is a partial fix, not proof that every caller is safe.
- The direct core route bypasses InferenceEngine: core/signal_engine.py:1076-1107 selects HybridEnsemble/AdvancedModel/basic paths, while its caller invokes _compute_ml_probability at :2197-2202, places the result into an order-facing payload at :2226-2235, and calls _execute_if_approved at :2274-2275. It can return base_confidence on no model or exception at :1066-1067 and :1104-1107.
- The direct live scorer thresholds raw uncalibrated probability: ml/live_inference.py:580-584 extracts proba[0][1] and returns it; core/signal_engine.py:925-967 accepts/blends that value. InferenceEngine calibration exists separately at ml/inference_engine.py:1849-1850 and is therefore not authoritative for the core path.
- Class-label semantics remain unsafe/inconsistent. ml/live_inference.py:582-584 always indexes column 1 and never validates classes_; core/signal_engine.py:1035-1039 does the same for the basic fallback. ml/advanced_predictor.py:699-704 partially consults classes_ but defaults to index 1 when classes_ is missing or does not contain 1, rather than requiring the exact supported binary contract.
- Feature completeness is split across implementations. ml/live_inference.py:541-578 refuses missing/non-finite required columns but returns neutral 0.5; the legacy predictor used by core/signal_engine fills missing columns with training mean/0 at ml/advanced_predictor.py:540-548 and then fills NaN/Inf with 0 at :665-667. Required feature-group provenance/completeness is not carried in a typed result.
- Quality controls are advisory by default. ml/inference_engine.py:126-148 sets DRIFT_BLOCK=false, MIN_CALIBRATION=0.0, and MODEL_QUALITY_BLOCK=false. Missing drift stats are represented as inactive/False at :1324-1342, insufficient coverage as inactive at :1386-1400, and drift blocks only when DRIFT_BLOCK is true at :1795-1800. The quality snapshot is evaluated only after scoring at :1921-1931, and _enforce_model_quality returns immediately when blocking is disabled at :1288-1304. Missing orchestrator data quality remains None at :1905-1919.
- The returned object is an untyped dict, not the requested authoritative result, at ml/inference_engine.py:1985-2018. Its evidence uses model_checksum=sha256(model_version) and only calibration_state raw/isotonic at :1950-1967; it does not bind artifact digest, provider/chain, calibrator identity/quality, ordered required schema/groups, class labels, or event-time provenance as one contract.
- The contaminated registry pointer remains committed: ml/saved_models/registry.json:2 names xgb_horizon5_v3 active and :167-200 marks it state active with oos_leakage_contaminated=true, while ml/model_eligibility.py:59-65 rejects it. Eligibility refusal is not the same as quarantining the active pointer or readiness reporting no eligible model.
- The repository tests document both progress and remaining defects: tests/unit/test_prediction_components_use_right_inputs.py:142-150 is a strict xfail for live train/serve skew; tests/unit/test_ml_live_inference.py:210-243 still assert 0.5 for missing model, insufficient bars, feature-build failure, and model exception; tests/unit/test_model_quality_gate_is_wired.py:222-235 explicitly preserves non-blocking default behavior; tests/unit/test_ml_inference_safety_gates.py:267-275 checks missing drift stats are inactive but not a serving refusal; tests/unit/test_prediction_components_use_right_inputs.py:308-329 covers only the InferenceEngine non-scored guard.

**Recommended failing-first fix.**
Failing-first: add tests at the core _compute_ml_probability-to-_execute_if_approved boundary that inject predictor exception/raw-only output/missing calibration or drift evidence/feature-group failure/one-class and reversed classes, and assert an explicit refusal cannot become a payload probability or order. Then introduce one frozen typed PredictionResult with measured/refused reason, model/provider/chain/artifact identity, ordered schema and group presence, classes/positive class, calibrator identity/quality, drift/data-quality state, event time, and decision ID; route every core/live caller through it; require classes_ == (0,1) (or one explicitly versioned equivalent), apply the identity-bound calibrator before thresholds, and make live-use quality/refusal gates fail closed. Quarantine the contaminated active registry entry and make readiness report no eligible model rather than loosening gates.

**Tests and verification.**
- Existing relevant tests: tests/unit/test_prediction_components_use_right_inputs.py::test_inference_engine_abstains_when_the_scorer_did_not_score; tests/unit/test_prediction_components_use_right_inputs.py::test_live_scorer_builds_extended_features_instead_of_zero_filling_them (currently strict xfail); tests/unit/test_ml_live_inference.py::test_predict_proba_returns_half_when_model_missing, test_predict_proba_handles_model_exception, and test_predict_proba_refuses_missing_required_features_instead_of_zero_filling; tests/unit/test_model_quality_gate_is_wired.py::test_by_default_a_failing_snapshot_does_not_raise; tests/unit/test_ml_inference_safety_gates.py::test_missing_training_stats_disable_the_guard_rather_than_pass_it.
- Required new tests: authoritative core route cannot bypass InferenceEngine; exceptions/raw-only/neutral fallback/None score abstain and never blend; reversed, one-class, missing, and non-binary classes_ refuse; calibrator/report/provider/artifact/schema identity mismatch refuses; missing calibration, drift stats/coverage, data quality, or required feature groups refuses in live mode; contaminated active registry yields no eligible readiness; successful result carries all typed identity/evidence fields and only that result reaches execution.
- Execution attempt: pytest -q tests/unit/test_prediction_components_use_right_inputs.py tests/unit/test_model_quality_gate_is_wired.py tests/unit/test_ml_live_inference.py tests/unit/test_inference_abstention_says_why.py tests/unit/test_ml_inference_safety_gates.py was not run because pytest is not installed (shell exit 127); .venv/bin/python -m pytest also failed with No module named pytest (exit 1).

**Dependencies.**
- ML/model-governance owner must provide owner-approved clean training data, promotion evidence, calibration report, drift reference statistics, and an exact feature/group schema before a replacement can be promoted.
- Inference and execution owners must agree the supported binary class-label vocabulary, positive-class meaning, calibrator identity binding, and whether refusal is represented as None/typed status at the execution boundary.
- A test environment needs the repository CI/dev pytest dependencies (pyproject.toml declares pytest, pytest-cov, pytest-asyncio, and pytest-timeout).

**Blockers and limits.**
- Test execution is blocked in this sandbox by missing pytest; no focused test result was claimed.
- The committed active artifact is explicitly leakage-contaminated and below the clean majority baseline; quarantining/replacement depends on owner-only data-source and promotion prerequisites from the committed plan, so no replacement or readiness green state can be safely invented.
- No live broker, production service, external provider, or production model activation was used or needed; reachability evidence is static source inspection only.

### model-load-gate — Configured model loading/reload, artifact digest and registry identity, and candidate CI calibration-quality gates

**Status:** `partially_fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — verified state, re-read against the source.**
`ML_MODEL_DIR` is a real read location now (it was ignored in favour of a path
computed from `__file__`, so a retrain wrote artifacts nothing served), the
loader verifies the registry entry's `sha256` against the bytes on disk before
installation, and a digest mismatch refuses instead of serving
(`ml/inference_engine.py::_model_sha256`, the registry check that returns a
refusal reason rather than `None`), with `Registry.active_version()` refusing any
entry whose state is not explicitly active. `tests/unit/`
`test_artifact_load_distinguishes_refusal_from_absence.py`,
`test_model_loaders_reach_the_integrity_gate.py`,
`test_live_model_serving_provenance.py`, `test_ml_model_dir_resolution.py` and
`test_ml_verify_model.py` pass. **Still open:** the candidate CI gate
(`scripts/ci/gate_candidate_model.py`) still accepts a small metric set without
finite-bounded Brier/ECE fields, a minimum sample floor, or an exact
artifact/provider/dataset identity match — those thresholds are the owner
decision the dossier names, and the committed quarantined pointer remains a
provenance operation for the owner (see `contaminated-model`).

**Root cause.**
The remediation has added integrity and eligibility components but preserves availability-oriented fallback semantics and incomplete reload wiring. ML_MODEL_DIR is treated as a preferred search location rather than an authoritative serving contract, the hourly trainer treats reload failure as log-only, and registry metadata is not the complete identity of the configured artifact/evaluation. Separately, candidate CI validates directional/trade metrics but never requires the already-available calibration report or binds it to the candidate artifact and evaluation provenance.

**Source evidence.**
- Plan requires configured model-path absence or reload failure to be a readiness/eligibility refusal, with explicitly authorized emergency fallback only; opened bytes must be checked against registry identity, checksum, and age (docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:99-105,148-149).
- The configured-path finding remains open: ml/model_paths.py:74-105 returns the packaged artifact when ML_MODEL_DIR is set but the named file is absent, and ml/__init__.py:127-159 plus ml/inference_engine.py:75-96 repeat that fallback. The existing regression test explicitly requires this behavior at tests/unit/test_ml_model_dir_resolution.py:89-123, so a missing configured mount can still serve baked-in bytes.
- Reload remains unsafe/incomplete in the hourly path: ml/hourly_trainer.py:279-289 constructs a temporary AdvancedModelPredictor, calls protected _load(), ignores its boolean result, never installs it into the serving singleton, and converts any failure to a warning. InferenceEngine.reload_model is safer in isolation (ml/inference_engine.py:2403-2439 refuses unavailable/load-failed candidates and leaves the old predictor), but no test covers the hourly reload as a readiness refusal or proves the serving identity changed.
- Digest/registry checks are partially implemented: ModelRegistry.load_model verifies the registered SHA-256 over a byte snapshot before joblib deserialization (ml/model_registry.py:728-754); AdvancedModelPredictor binds active version/path and verifies registry digest before load (ml/live_inference.py:268-347); and tests cover changed bytes/refusal (tests/unit/test_model_registry_artifact_identity.py:63-83; tests/unit/test_model_integrity_load.py:18-37). However, the registry is anchored to packaged ml/saved_models/registry.json (ml/model_registry.py:106-110,235-262), while configured-path readers can fall back, so configured artifact identity is not one authoritative path. Serving eligibility also does not itself quarantine the committed active pointer: ml/saved_models/registry.json:167-200 still marks xgb_horizon5_v3 active with oos_leakage_contaminated=true; eligibility refuses it at ml/model_eligibility.py:59-64 and tests/unit/test_model_live_eligibility.py:38-46, but the governance pointer remains contradictory. No registry-bound age check is present in the load path; freshness is separately checked from training metadata/file state.
- Candidate CI still has no calibration gate: scripts/ci/gate_candidate_model.py:26-32 requires only accuracy, baseline, AUC bound, sample count, and feature count; validation at :56-105 never reads Brier, ECE, reliability, calibrator identity, artifact digest, provider/model/chain, dataset/case hash, or inference configuration. tests/unit/test_candidate_model_gate.py:23-90 covers skill, Sharpe, freshness, and file/metadata presence only. The committed candidate metadata ml/saved_models/advanced_oos_meta.json:1-29 has no calibration fields. ModelRegistry.register likewise has no calibration/identity parameters and persists only the listed fields (ml/model_registry.py:278-300,360-412).
- Calibration computation exists but is not wired into candidate CI/promotion: ml/calibration_metrics.py:140-184 computes Brier/ECE with a minimum sample rule, and tests/unit/test_calibration_metrics.py:110-182 exercise metric semantics; the final test at :185-197 only checks that InferenceEngine exposes a recorded-score hook. It does not prove candidate gate rejection for missing/non-finite calibration fields.
- Verification performed: .venv/bin/python -m compileall on all audited source and test files exited 0. Focused pytest invocation was attempted for test_ml_model_dir_resolution.py, test_model_integrity_load.py, test_model_registry_artifact_identity.py, test_model_loaders_reach_the_integrity_gate.py, test_candidate_model_gate.py, and test_calibration_metrics.py but could not start because pytest is absent from both system Python and .venv. A direct candidate-gate probe also could not import because FastAPI is absent. No repository files, services, brokers, or production state were changed.

**Recommended failing-first fix.**
Failing-first: add a test that sets ML_MODEL_DIR to an empty/unreadable directory and proves readiness/eligibility refuses with no packaged fallback, plus a test that injects hourly reload failure and proves no successful reload/serving handoff is reported. Then make configured ML_MODEL_DIR authoritative by default; permit fallback only behind a separately audited, explicit emergency setting, resolve registry.json and artifact from the same directory, and verify exact SHA-256, registry version, artifact age/data_end, and calibration-report identity before installation. Wire hourly retrain reload through the authoritative inference-engine/singleton handoff and propagate a refusal. Add candidate-gate tests first for missing, NaN, out-of-range, and too-small Brier/ECE/reliability/calibrator fields and mismatched artifact/provider/model/dataset/case/inference identities; then require finite bounded calibration metrics, minimum samples, calibrator identity, and exact artifact digest in gate_candidate_model.py and registry registration/promotion. Quarantine the committed contaminated active pointer as an owner-approved data/provenance operation; do not promote replacement bytes locally.

**Tests and verification.**
- Actual source compilation passed: .venv/bin/python -m compileall ... (exit 0).
- Existing passing-intent tests identified but not executable in this environment: tests/unit/test_model_registry_artifact_identity.py:63-83 and tests/unit/test_model_integrity_load.py:18-37 cover digest refusal; tests/unit/test_model_live_eligibility.py:38-46 covers contaminated-model refusal; tests/unit/test_calibration_metrics.py:110-182 covers Brier/ECE semantics.
- Required new regression tests: configured-path absence must block instead of falling back; configured-path reload failure must preserve refusal/readiness state; hourly reload must install only a verified candidate and report failure; candidate gate must reject missing/non-finite/out-of-range/under-minimum Brier/ECE/reliability and mismatched artifact/evaluation identities; positive control must pass with complete bound metadata.
- Focused pytest suite was attempted but blocked before collection because pytest is not installed; direct candidate probe was blocked by missing FastAPI dependency.

**Dependencies.**
- A single authoritative model directory/registry deployment contract and an explicitly documented emergency-fallback owner decision are required.
- Model owner must provide a clean, non-leakage-contaminated artifact, licensed/current market and macro data, matching feature/provenance evidence, and approve registration/promotion prerequisites; the plan explicitly blocks training/promotion until MASTER_OUTSTANDING §A0 is satisfied (plan:164).
- Candidate training must persist held-out probability/label data or a calibration report, calibrator identity, artifact digest, provider/model/fallback chain, dataset/case-set hash, and inference configuration before CI can enforce them.

**Blockers and limits.**
- Test environment blocker: pytest is absent from /usr/bin/python3 and /home/ubuntu/repo-audit/.venv; importing the candidate gate also requires FastAPI, which is absent. No dependency installation was performed under the read-only constraint.
- Deployment blocker: no mounted ML_MODEL_DIR, runtime environment, active model bytes, or production readiness path was inspected, so live reachability and exact age behavior remain unverified.
- Owner/access blocker: clean-data/provenance and promotion prerequisites are owner-controlled; the committed active model is explicitly leakage-contaminated and must not be replaced or promoted by this review.

### fixed-jobs — fixed admin job authorization, argv validation, execution isolation, and audit

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — the audit boundary is fail-closed, and runs are attributed.**
`_log_superadmin_action` now returns whether the hash-chained row committed
(False when it fell back to logger-only), and `require_superadmin_audit` raises
`AuditUnavailable` for callers that must not proceed unaudited.
`api/admin_jobs.py` uses the reported result: a run's start row must be committed
**before** the process exists, or the run and its active marker are removed and
the endpoint answers 503 — an audit writer that raises is treated the same way,
so a refused start cannot leave a job marked active. `_Run` carries the
initiating superadmin, so finish and cancel rows name that operator instead of
`system`, and cancel reports `audit_acknowledged` beside the result.
`tests/unit/test_admin_job_audit_is_required.py` (5 cases) injects an audit that
returns False, an audit that raises, and the helper's own False/raise, and
asserts the process never starts and the run is not left behind; the two existing
admin-job suites now state in place why their stand-in must return True.
**Still open, unchanged and named:** run state is in-process, so lifecycle
evidence does not survive a restart (A26's acknowledged limitation), and the
demonstrated bound on a child is time/output/process-group, not a CPU or
filesystem quota.

**Root cause.**
The authorization and fixed-argv controls are implemented, but the shared superadmin audit helper retains a deliberate logger-only fallback. Because admin_jobs delegates to that helper, the security-critical audit requirement is advisory rather than a durable prerequisite/postcondition; in-process run state further prevents lifecycle evidence from surviving restart.

**Source evidence.**
- The committed plan requires only fixed enumerated jobs, server-side job/option validation, rejection of shell/path/URL/argument carriers, superadmin 2FA, and no free-form terminal (docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:84-90). MASTER_OUTSTANDING A26 records the same contract and explicitly leaves proxy policy and in-process run-state persistence open (docs/ai/MASTER_OUTSTANDING.md:1962-1981).
- Current JOBS is a closed table of seven reviewed IDs with fixed script paths, fixed timeouts, and enumerated option-to-argv fragments (api/admin_jobs.py:87-153). build_argv rejects unknown option names, non-string values, and unknown values with HTTP 422, then constructs argv solely from table constants and sys.executable (api/admin_jobs.py:156-168).
- StartBody forbids extra fields, so argv/command/shell/path carriers are rejected at request parsing (api/admin_jobs.py:289-294); start_job rejects unknown job IDs, non-draft prompts, draft options, and prompts on non-draft jobs before spawning (api/admin_jobs.py:319-334). The reports path is selected only from the constant option table (api/admin_jobs.py:120-127,163-165), and no alternate application caller/chat/tool path to admin_jobs was found; production registration is through core/router_registry.py:214 and :316-320.
- Every admin-jobs route uses require_superadmin_2fa (api/admin_jobs.py:304-305,319-320,352-354,357-358). That dependency first enforces superadmin role and then requires two_factor_verified, returning 403 otherwise (api/superadmin/_shared.py:27-45).
- Execution is list-form subprocess.Popen with cwd fixed to REPO_ROOT, stdin disabled, scrubbed env, stdout/stderr merged, start_new_session=True, timeout supervision, process-group SIGKILL on timeout/cancel, and bounded output tail (api/admin_jobs.py:215-272). child_env forwards only PATH/LANG/LC_ALL/TZ/HOME plus PYTHONPATH, PYTHONNOUSERSITE, and PYTHONDONTWRITEBYTECODE; it does not copy database, broker, JWT, or proxy variables (api/admin_jobs.py:66-69,171-176). No CPU/memory/filesystem quota was found; the demonstrated bound is time/output/process-group, not a full resource sandbox.
- Start, finish, and cancel audit calls exist (api/admin_jobs.py:341,348,365,279-283), and AuditLogEntry is a persistent hash-chain table (database/models.py:863-888). However, the canonical writer explicitly catches every DB/import/commit error, logs only, and allows the operation to continue (api/superadmin/_shared.py:148-157,176-213). Thus durable audit is not fail-closed or proven: a failed start audit still permits spawn, and finish uses actor 'system' rather than the initiating superadmin (api/admin_jobs.py:275-283). Run records are also process-local and disappear on restart (api/admin_jobs.py:206-207; docs/ai/MASTER_OUTSTANDING.md:1981).
- The existing focused tests cover 2FA route denial, closed job/list shape, unknown jobs/runs, hostile option/extra argv rejection, argv constants, env scrubbing, real entry points, single-run 409, process-group timeout, output-tail cap, production registration, and added-job enum rejection/listing (tests/unit/test_admin_jobs.py:59-230). Draft-only non-execution coverage is in tests/unit/test_admin_draft_improvement.py:65-126. No focused admin-job test was found that injects audit DB failure, proves durable start/finish rows across restart/worker boundaries, or checks finish actor identity.

**Recommended failing-first fix.**
Fail closed on the durable audit boundary without expanding job capability: make the admin-job audit writer return success or raise on DB/session/commit failure; require an acknowledged durable start row before inserting/spawning a run and refuse/remove the run if that write fails; persist finish/cancel events through a durable retry/outbox path rather than logger-only fallback; carry the initiating actor in _Run so finish is attributed correctly. Keep the existing closed JOBS table, strict request model, fixed cwd/scripts, env allowlist, and process-group timeout behavior unchanged. If full resource bounds are required beyond A26, add reviewed CPU/memory/filesystem limits separately rather than introducing command flexibility.

**Tests and verification.**
- Actual check run: python3 -m py_compile api/admin_jobs.py api/superadmin/_shared.py tests/unit/test_admin_jobs.py tests/unit/test_admin_draft_improvement.py — PASS.
- Attempted actual focused suite: pytest -q tests/unit/test_admin_jobs.py tests/unit/test_admin_draft_improvement.py — blocked because pytest is not installed/available (command not found).
- Attempted through repository environment: uv run --no-sync pytest -q tests/unit/test_admin_jobs.py tests/unit/test_admin_draft_improvement.py — blocked because uv could not spawn pytest; no dependency installation was performed.
- Add a failing-first test that makes the durable audit insert/commit raise on start and asserts HTTP 5xx/503, _spawn was not called, and no active run remains; then make it pass with the fail-closed writer.
- Add failure-injection tests for finish/cancel audit persistence: failed commit must not be represented as a successful durable audit; the retry/outbox must be observable and preserve job_id, run_id, status, and initiating actor.
- Add a disposable database test asserting start and finish AuditLogEntry rows, hash-chain linkage, correct actor attribution, and evidence behavior after a fresh process/worker reads the rows. Re-run the existing tests/unit/test_admin_jobs.py and tests/unit/test_admin_draft_improvement.py once CI dependencies are available.

**Dependencies.**
- FastAPI/Pydantic request parsing and api.auth.require_role must remain the canonical auth path; the token issuer must provide a trustworthy two_factor_verified claim.
- database.connection.SessionLocal, database.models.AuditLogEntry, and the corresponding migration/schema must be available and writable for durable audit; concurrency-safe sequence/hash-chain allocation is required.
- The fixed child scripts and their public-data/filesystem dependencies remain available under REPO_ROOT; excluding HTTPS_PROXY is intentional and is an owner decision before any proxy allowlist is added.
- The existing stale-model/drift_guard gate may make reports -> drift_guard exit 1; A26 identifies that as expected gate behavior, not authorization failure.

**Blockers and limits.**
- Focused pytest execution is environment-blocked: pytest is absent, and the locked uv environment has no pytest executable; importing the application also lacks jwt/PyJWT. No test result was marked as passing from prose.
- No live service or production database was exercised, per task constraints, so actual DB durability/commit behavior remains runtime-unverified; use disposable persistence in CI/staging.
- A26's HTTPS proxy allowlisting is an explicit owner decision because proxy URLs can contain credentials; current code correctly withholds it.
- Restart persistence for in-memory run state is an acknowledged owner/open limitation; do not claim lifecycle recovery until a durable run-state design is separately approved.

### eval-provenance — Evaluation report provenance binding and candidate promotion

**Status:** `fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — the report now says what it scored, and the gate refuses a
mismatch.** `SuiteReport` carries an optional `EvalProvenance`: a SHA-256 of the
ordered case ids and their expected answers (computed by `run_suite`, not
declared by the caller), the number of samples actually executed, the served
model and the ordered provider chain as reported by the gateway, and — when the
caller names one — the candidate and its artifact digest. `run_default_suite()`
and `run_and_publish()` accept `candidate=`/`artifact_digest=`, and the durable
store round-trips the whole record, so a restart cannot launder an unbound score
into an ordinary-looking one. `PromotionGate.check()` takes
`expected_candidate`, `expected_case_set` and `min_samples`; when they are
supplied, a report with no provenance (`no_provenance`), no candidate
(`candidate_unbound`), another candidate (`candidate_mismatch`), another case set
(`case_set_mismatch`) or too few samples (`insufficient_samples`) is refused, and
the decision reports `bound`. `tests/unit/test_eval_report_is_bound_to_a_candidate.py`
(13 cases) covers each refusal, the round trip, and that an older stored payload
decodes as *unbound* rather than silently bounded.
**Closed 2026-11-04 — the promotion path now names the candidate.** The paragraph
that stood here said no call site could supply an expected candidate, so the gate
permitted on score and reported `candidate_unbound`. It was accurate, and it was
the defect: a sentence about the hole rather than a decision about it. Owner
directive 11 settles the question that was being deferred — reference an option
and take the default — and the repository already owns the identity, so it is
taken from there rather than invented:

* `api/safe_agent_platform.py::_serving_candidate` reads
  `ModelRegistry.active_version()` and returns `(name, sha256)`. That method
  already refuses a quarantined, retired or missing pointer, so "the registry
  will not name a servable model" arrives as `(None, None)` rather than as an
  exception or a guess.
* `_eval_gate_allows` passes `expected_candidate`, `expected_case_set` and
  `min_samples`. The case set comes from `ai/evals/runner.default_case_set_hash()`,
  computed from the same normalised list `run_default_suite` executes, so the two
  cannot drift apart when a case is reworded; the sample floor is
  `default_case_count()`, because a partial run is not a cheaper run of the suite.
* `/api/safe-agent-platform/evals/run` binds the report at creation with the same
  identity, so the model calls it spends produce evidence the gate can accept.
* Refusal order is `no_eval_report`, then the gate's own refusals (stale report,
  failed required case, score), then `candidate_unresolved`, then the identity,
  case-set and sample refusals. `candidate_unresolved` is true in all of those
  cases and is the least useful thing to tell an operator.

**The consequence on this tree, stated rather than left to be discovered:**
`ml/saved_models/registry.json` points at `xgb_horizon5_v3`, which is
`quarantined`, so `active_version()` names nothing and canary promotion now
refuses `candidate_unresolved` even for a 0.99 report. That is the correct
answer — a model nothing serves cannot be promoted — and it is the `OWNER`
finding `MODEL-166-DAYS-OLD` / the contaminated-pointer item, not a new defect.
Two tests that asserted "a clean high score permits canary promotion" were
rewritten to supply a servable candidate and a bound report; both keep their real
assertion, and `docs/GATE_EVIDENCE.toml` row `eval_report_is_bound_to_its_candidate`
now cites the API-level tests and both mutations that prove them.

Remaining owner decisions this dossier named — canonical inference-config and
dataset hashes — are still owner decisions, and are now the difference between a
bound report and a *fully* specified one rather than a permission to promote
anything.

**Root cause.**
The report schema and promotion gate were designed around aggregate score/case/freshness evidence rather than an immutable evaluation-to-candidate identity. Evaluation execution resolves a provider chain at runtime but discards the resolved chain and request configuration; candidate gates and ModelRegistry promotion are separate contracts with no common report/candidate key or exact-match check. Consequently, a fresh high-scoring report can be reused for another provider/model/artifact/config/dataset, and a one-sample or wrong-window report can satisfy the current gate.

**Source evidence.**
- The committed plan explicitly requires exact provider/model/fallback chain, artifact digest/version, inference configuration, dataset/case-set hash, time window, and minimum samples, with mismatches refusing promotion (docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:92-97,141-142).
- The audit finding remains directly applicable: reports were not bound to evaluated model/provider/artifact (AI_CONCERNS_AUDIT.md:39).
- Current SuiteReport contains only score, total, passed, failed_case_ids, and ran_at; it has no candidate, provider/model/chain, artifact, inference-config, dataset/case-set, window, or minimum-sample identity (ai/evals/suite.py:36-43).
- The eval runner builds a generic provider map and sends only prompt/role to the gateway; run_default_suite returns the under-specified SuiteReport, and run_and_publish stores it without adding provenance (ai/evals/runner.py:37-47,66-75,82-112,115-125). The gateway has request role/prompt/config fields and resolved provider/model attempts, but the runner does not capture them in the report (ai/gateway/client.py:141-157; ai/gateway/client.py:391-405).
- PromotionGate accepts only SuiteReport plus target, minimum score, required case IDs, and max age; it checks presence, target, ran_at freshness, failed cases, and score, but never compares candidate or any provenance identity and has no minimum sample threshold (ai/evals/gate.py:50-89).
- The canary caller passes only get_eval_report() and target=canary; it does not identify a candidate. The eval API exposes only score/total/passed/failed_case_ids/ran_at (api/safe_agent_platform.py:415-442,681-716).
- Durable report persistence is present but serializes only the same five gate fields, so persistence does not repair the provenance gap (ai/evals/store.py:138-166). This is a partial improvement over the original process-local report loss.
- The separate candidate gate checks artifact presence/non-empty, a small set of metrics, positive oos_n/feature_count, Sharpe evidence, and data_end age, but does not compute/require artifact digest, provider/model/chain, inference configuration, dataset/case-set identity, evaluation window, or a configurable minimum sample floor beyond >0 (scripts/ci/gate_candidate_model.py:39-105).
- ModelRegistry.promote verifies registry artifact SHA-256, serving instrument/timeframe/horizon, statistical/base-rate/P&L/trade evidence, and claimed trade counts, but does not consume or compare an evaluation report (ml/model_registry.py:572-683). The continuous-learning promotion path uses shadow prediction/accuracy/P&L thresholds and then calls registry.promote directly, with no evaluation-report provenance join (ml/continuous_learning.py:1281-1297,1316-1365).
- Existing tests cover score/required-case/staleness/target behavior and canary wiring, including that an unproven passing SuiteReport allows canary (tests/unit/test_ai_evals_gate.py:23-32,77-120,126-166). Restart tests cover durable round-trip/fallback and stale restoration only for the five existing fields; they do not test identity mismatch or minimum samples (tests/unit/test_eval_report_survives_a_restart.py:83-207). Candidate tests cover metrics, Sharpe, data age, missing artifact, and missing metadata, but no provenance contract (tests/unit/test_candidate_model_gate.py:23-89).
- Focused tests were not executable in this sandbox: pytest is not installed (python3 -m pytest: No module named pytest; pytest command not found), and uv run --offline could not resolve uncached setuptools/wheel/pip. No live broker, broker, production, or external service was used.

**Recommended failing-first fix.**
Failing-first: define one typed immutable evaluation provenance contract carried by SuiteReport and persisted/API-exposed, containing candidate/version ID; artifact SHA-256 and version; ordered provider/model/fallback chain actually attempted/served; canonical inference configuration hash/version; dataset ID/hash and case-set ID/hash; evaluation window start/end; actual sample count and required minimum. Change run_default_suite/run_and_publish to require an explicit candidate/config and capture resolved gateway chain metadata. Change PromotionGate.check and every candidate promotion caller (canary and continuous-learning/registry path) to require the expected candidate provenance and refuse any missing field, exact mismatch, stale/out-of-window report, case-set mismatch, or actual samples below the declared minimum. Preserve existing required-case and score gates. Add serialization/API fields before wiring any production promotion; do not infer values from prose or environment defaults.

**Tests and verification.**
- Add failing-first unit tests for each missing provenance field: report with absent provider/model/chain, artifact digest/version, inference config, dataset/case-set hash, time window, or minimum sample is refused.
- Add mismatch tests for provider/model/fallback-chain order, artifact digest/version, inference-config hash, dataset/case-set hash, and candidate ID; a report for candidate A must not pass candidate B.
- Add boundary tests for exact evaluation-window matching and sample count below/equal/above minimum; ensure a one-sample report cannot pass merely because score is 1.0.
- Add a success test proving an exact candidate/provenance match still honors existing required-case, score, and max-age gates.
- Add gateway fallback tests proving the report records the actually served leg and ordered attempted chain, and that a changed chain refuses promotion.
- Add durable-store round-trip, restart, multi-worker, and API response tests preserving and validating every provenance field; corrupt/partial payloads must refuse.
- Add integration-style tests invoking the actual continuous-learning/candidate promotion caller and canary validation path, proving both consume the same candidate-bound report rather than only testing isolated gates.
- Current focused test inventory reviewed: tests/unit/test_ai_evals_gate.py, tests/unit/test_eval_report_survives_a_restart.py, tests/unit/test_candidate_model_gate.py, tests/unit/test_eval_runner.py, and tests/unit/test_eval_suite_can_actually_reach_a_model.py. Execution remains pending a repository-compatible pytest environment.

**Dependencies.**
- A canonical ML/model-governance owner decision is required for the authoritative candidate ID/version, artifact digest source, provider/model-chain representation, inference-config canonicalization, dataset/case-set hash algorithm, evaluation window semantics, and minimum sample thresholds.
- The gateway must expose stable resolved-chain/served-leg metadata to the eval runner; current ModelResponse attempts/provider/model fields are available but are not carried into SuiteReport.
- Candidate metadata generation/retraining must emit the same dataset/window/config/sample provenance and artifact digest consumed by the report contract.
- Shared durable persistence (Redis in the current implementation) must retain the expanded typed report, and the API/schema consumers must be updated atomically with the gate.
- The continuous-learning promotion path and safe-agent canary path must both pass an expected candidate identity into the authoritative gate; otherwise isolated tests can pass while production callers bypass the contract.

**Blockers and limits.**
- Owner/input blocker: the repository has no authoritative specification for the exact provider-chain identity, inference-config canonical form, dataset/case-set hash, or minimum sample policy; inventing these would violate the fail-closed requirement. ML/model-governance owner must provide/approve them.
- Environment blocker for verification: pytest and project test dependencies are unavailable in this sandbox; offline uv cannot resolve uncached build dependencies. No test result is claimed from execution.
- Access blocker: none for this read-only repository review; no external service, live broker, production system, or private runner was accessed.

### ai-audit — AI gateway audit sink durability and fail-closed acknowledgement

**Status:** `partially_fixed` (2026-11-04) · **Review confidence:** `high`

**Update 2026-11-04 — the read surface now reports acknowledgement, not configuration.**
`sink_health()` already measured what the source evidence above said nobody
measured (configured / state / last acknowledgement / attempts / acknowledgements
/ failures / last error / retention), and `/api/ai-core/summary` has carried it as
`durability.audit_health` beside the legacy `audit_durable` boolean. The AI Core
header rendered only the boolean, so the one state this dossier is about — a
writer installed and its writes failing — rendered identically to a healthy
trail: "spend, audit trail and eval report all survive a restart". The header now
reads the acknowledgement and names the consequence
(`frontend/src/lib/audit_durability.ts`): durable, unproven (installed, no write
acknowledged yet), failing (with the failure count and last error), or in memory.
`tests/unit/test_ai_core_surface.py` pins that the two readings can disagree —
an installed sink refusing every write reports `audit_durable: true` and
`audit_health.state: "unhealthy"` — and
`frontend/src/test/audit_durability_is_measured.test.tsx` pins all four states
plus the older-server fallback. **Update 2026-11-04 — the head is read from the store.** `sink_health()` reported
`process_sequence`, a counter that resets with the process, beside state and
retention as though all three described the trail. `ai/gateway/audit.py` now
reads `max(sequence_number)` from `audit_log` and reports it as `durable_head`
with `durable_head_error`. An empty table is a measured `0`; an unreadable store
is `None` with the reason, because an unreadable head reported as `0` is the
reassuring answer produced by never looking. Both numbers are reported
separately, so a restart visibly moves one and not the other
(`tests/unit/test_audit_health_reports_the_durable_head.py`, 4 cases; row
`ai_audit_head_comes_from_the_store`).

**Still open here:** a retention policy for the persisted AI-call rows (the
in-memory ring has one; the table has none), and coupling a risk-sensitive action
to the acknowledgement — the money-moving AI actions remain intentionally
refused, so there is no such caller to gate yet.

**Root cause.**
The audit callback contract is fire-and-forget: audit.record_call treats the sink as a side effect, ComplianceManager.log_ai_call drops the underlying success bool, and the startup component is optional. A DB commit is available in one configured path, but outages/no storage become volatile memory while the model result or dependent request proceeds. The gateway's 500-entry ring is a read cache, not a durable acknowledgement, and there is no durable outbox/retry/sequence-health contract.

**Source evidence.**
- The committed plan still requires a durable AI-call sink, persistence acknowledgement before risk-sensitive actions, sink health plus sequence/retention, outage blocking, and failure-injection tests (docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:92-97). The source audit finding is explicitly that the sink was optional, lossy, and best-effort (AI_CONCERNS_AUDIT.md:40).
- Durable wiring now exists: ai/gateway/audit.py:40-60 defines an injectable sink and reports only whether one is installed; core/startup_factories.py:1279-1314 binds ComplianceManager.log_ai_call. This is a partial improvement over the original process-only design, not proof of acknowledged durability.
- The gateway still appends to its local bounded list before persistence and then calls _write_durable (ai/gateway/audit.py:86-102). _write_durable returns no status, silently returns when no sink is installed, invokes the sink once, and catches/logs every sink exception while allowing the call to continue (ai/gateway/audit.py:114-146). There is no retry, outbox, durable pending record, or literal acknowledgement check.
- The startup graph explicitly registers ai_audit_sink with required=False (core/startup_factories.py:3720-3726). If the compliance manager or writer is absent, init_ai_audit_sink logs an error and returns None rather than refusing startup (core/startup_factories.py:1293-1314). Thus a deployment can run with only the in-memory ring.
- ComplianceManager has a DB-backed path that reads the persisted head, allocates the next sequence, inserts, and commits (compliance/compliance_manager.py:329-374), but log_ai_call discards _log_audit's bool and is annotated/implemented with no return value (compliance/compliance_manager.py:173-192). With no session factory or on DB failure, _log_audit falls back to bounded volatile memory and returns False (compliance/compliance_manager.py:375-404). The gateway therefore cannot distinguish committed persistence from volatile fallback even if it checked the callback result.
- Sequence allocation is only explicitly coordinated for SQLite (compliance/audit_coordination.py:13-37); the code itself says PostgreSQL coordination remains unverified (compliance/audit_coordination.py:1-4). AuditLogEntry has an indexed but non-unique sequence_number and no retention policy (database/models.py:863-883). The AI API exposes only the local newest-500 retention claim (api/ai_core.py:279-297) and a boolean audit_durable flag (api/ai_core.py:548-555), not durable head/sequence, retention, lag, or unavailable state.
- A normal synchronous model result is audited at ai/gateway/client.py:387-409, with _audit at line 395 before returning, but because record_call swallows sink failure the result is still returned. No risk-sensitive action is coupled to an acknowledgement gate. The money-moving AI actions are currently intentionally unimplemented/refused (ai/departments/__init__.py:16-26), so this review did not prove a live AI-to-order caller; that does not satisfy the plan requirement for future/enabled risk-sensitive paths.
- Existing tests encode the current non-fail-closed behavior: tests/unit/test_gateway_audit_is_durable.py:87-106 asserts a sink failure does not fail the call; :117-129 tests only the installed boolean; :145-193 tests factory wiring and accepts missing compliance manager; :56-64 accepts a sink callback returning None. tests/unit/test_ai_core_surface.py:138-194 tests filtering and prompt redaction, not durable reads or acknowledgement. No committed test covers restart persistence, multi-worker sequence allocation, retention/health metadata, retries/duplicates, partial commit, or a risk-sensitive action blocked by audit outage.
- The current HEAD's changed paths are order-routing fixes only (git show --stat HEAD); no HEAD change updates ai/gateway/audit.py or its acknowledgement semantics. Worktree remains clean at 3da4d1dedd65cc2b544e926f9da76b06d1eeff82.

**Recommended failing-first fix.**
Failing-first: add tests that make a sink return None/False, raise, disappear at startup, fail after a partial DB transaction, and restart/read from another worker; assert the gateway/request raises an explicit AuditUnavailable and no risk-sensitive action is invoked. Then make the sink type return literal True only after durable commit, return _log_audit's bool from ComplianceManager.log_ai_call, reject absent/non-True/exceptional writes in record_call, and remove the best-effort swallow for gated requests. Make the audit sink required for any live/risk-enabled deployment (or make the risk-sensitive action gate explicitly refuse when audit health is false), while retaining the ring only as a clearly labelled cache. Add a small durable status API exposing acknowledged head sequence, retention policy/window, and unavailable/partial states. Add bounded retry/outbox only if duplicate-safe identity is defined; never retry blindly after an ambiguous commit.

**Tests and verification.**
- Existing source tests: tests/unit/test_gateway_audit_is_durable.py::test_a_recorded_call_reaches_the_durable_sink, ::test_the_durable_record_carries_the_fingerprint_and_never_the_prompt, ::test_a_sink_failure_does_not_fail_the_call_but_is_logged_loudly, ::test_a_deployment_reports_whether_a_durable_sink_is_actually_installed, and ::test_a_startup_factory_exists_and_is_registered; these pass only the current best-effort contract and do not prove the plan acceptance criteria.
- Existing source tests: tests/unit/test_ai_core_surface.py::test_an_admin_sees_only_their_own_calls and ::test_no_call_record_carries_a_prompt cover local filtering/redaction only; tests/unit/test_compliance_coverage_ext.py:364-529 cover basic memory/DB-shaped compliance behavior but do not assert log_ai_call's acknowledgement, restart, sequence uniqueness, or outage refusal.
- Required regression tests: successful DB commit returns literal True and sequence survives a fresh manager/worker; absent sink, sink exception, False/None acknowledgement, and DB outage refuse the dependent call; no local-ring entry is reported as durable; duplicate/retried event identity is idempotent; retention/sequence/health endpoints report actual durable state; risk-sensitive action is not called until acknowledgement and is blocked on outage.
- Focused execution was attempted with pytest -q tests/unit/test_gateway_audit_is_durable.py tests/unit/test_ai_core_surface.py tests/unit/test_ai_job_correlation.py and python3 -m pytest with the same files; both were blocked because pytest is not installed (shell: pytest not found; Python: No module named pytest). No live broker, broker, production DB, or external service was run.

**Dependencies.**
- ai/gateway/audit.py and ai/gateway/client.py: typed acknowledged sink contract and call-return gating.
- compliance/compliance_manager.py plus database.models.AuditLogEntry: durable commit result, sequence/hash chain, and explicit unavailable state.
- core/startup_factories.py ComponentRegistry: required/conditional startup policy for live or risk-enabled deployments.
- SQLite coordination exists in compliance/audit_coordination.py; PostgreSQL transaction/sequence coordination needs an owned implementation and runtime proof.
- Owner responsibilities: AI gateway owner for acknowledgement semantics; compliance/storage owner for commit/sequence/retention and retry identity; platform/startup owner for refusing unsafe deployment; execution/risk owner for placing the acknowledgement gate immediately before any risk-sensitive action.

**Blockers and limits.**
- Environment blocker: pytest is absent from the provided sandbox and was not installed because this was a read-only review; focused tests therefore could not be executed.
- Access/production blocker: no production database, broker, live worker, or external service was available or permitted, so restart/multi-worker/real outage durability is source-only evidence.
- No repository access blocker was found for the requested static review; the remaining gap is implementation ownership across gateway, compliance/storage, startup, and execution/risk boundaries.

### kill-switch — Persisted kill switch across API and execution; reset authorization, audit, and reconciliation

**Status:** `fixed` (2026-11-04) · **Review confidence:** `medium`

**Update 2026-11-04 — the halt is persisted, broadcast, and its clearing is
audited.** `KillSwitch` restores its state from a JSON sidecar *before* checking
the environment variable, so a restart after an activation does not silently
resume trading; activation writes the Redis latch and records whether that write
succeeded (`_latch_broadcast_ok`), which `status()` reports, because a pod that
halted without telling the others is a split brain that a log line hides.
Deactivation requires a token (`HOPEFX_KILL_SWITCH_TOKEN`, constant-time
comparison) and is refused outright when no token is configured, and the clear is
audited. Verified: `tests/unit/test_kill_switch_layers_survive_deployment.py` and
`tests/unit/test_kill_switch_clear_is_audited.py` pass in the sweep above, in
addition to the eight other `test_kill_switch_*` files.

**Root cause.**
The repository now has a canonical in-process singleton with JSON/Redis/event propagation and API/pre-trade consumers, but reset remains distributed across KillSwitch.deactivate(), api/nuclear.py, api/superadmin/nuclear_controls.py, and brain/nuclear_supervisor.py. Those paths clear local/distributed state independently, use token/2FA inconsistently, log audit records without durable acknowledgement, and never make broker-position/order-intent reconciliation a prerequisite. The advanced risk monitor is another non-authoritative local state producer.

**Source evidence.**
- Plan requirement remains explicit at docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:108-110: one authoritative persisted state/event must be consumed by API and every execution path; reset requires operator authorization, durable audit, and reconciliation; Monte Carlo/A8 is owner-only.
- Persistence/propagation is materially present: kill_switch.py:121-153 derives a persistent JSON state file and restores it at construction; kill_switch.py:329-360 reads the Redis latch on startup; kill_switch.py:608-663 writes flag, JSON state, and Redis latch on activation; kill_switch.py:773-851 restores active state after restart.
- API order routes use the singleton and fail closed: api/trading.py:73-105 resolves kill_switch.kill_switch and returns 503 when unavailable/active; api/trading.py:1137-1138 invokes the hard kill-switch check before order flow, with additional checks at api/trading.py:1635,1696,1748,1797,1844.
- The direct execution path is also wired to the same state: execution/trade_executor.py:306-345 calls PreTradeGate before broker submission at execution/trade_executor.py:448-453; risk/pre_trade_gate.py:162-183 runs the kill-switch check first and risk/pre_trade_gate.py:332-352 reads the module singleton and raises KILL_SWITCH_ACTIVE; risk/manager.py:2647-2696 resolves the app/module singleton and treats unreadable/unresolvable state as refusal.
- Activation has persistence but not a durable acknowledged audit transaction: kill_switch.py:635-663 publishes an outbox/event best-effort and persists state, while kill_switch.py:773-792 only logs JSON persistence errors; no durable activation/reset audit acknowledgement is required before state transition.
- Reset authorization is incomplete across routes. kill_switch.py:178-225 requires the configured HMAC token and clears files/Redis, but _clear_redis_latch errors are non-fatal at kill_switch.py:519-527 and the method performs no reconciliation or durable-audit acknowledgement. api/nuclear.py:326-348 exposes a separate admin-gated direct deactivate path. api/superadmin/nuclear_controls.py:300-374 clears the local switch and separate Redis keys, then logs; it does not require a token in the route, does not reconcile positions/intents, and can return a non-resumed/partially-cleared state. brain/nuclear_supervisor.py:697-739 deactivates with a token when supplied but resets supervisor flags before authorization and has no reconciliation gate.
- The available audit paths are logging/Redis best effort, not a reset precondition: kill_switch.py:1435-1451 emits logger-only AUDIT lines; api/superadmin/nuclear_controls.py:114-133 swallows audit-store failures, and api/superadmin/nuclear_controls.py:318-353 clears before appending the nuclear log.
- Advanced risk monitoring still has a local-only trigger: core/risk/advanced_engine.py:300-312 stores kill_switch_triggered on the monitor instance and core/risk/advanced_engine.py:347-372 only sets that boolean; it does not activate/persist the canonical switch or publish an event. This is a separate owner-only A8 follow-up; the latent Monte Carlo engine was not changed or removed.
- Current tests cover portions only: tests/unit/test_kill_switch_load.py:218-282 covers token refusal/success and file restart persistence; tests/unit/test_kill_switch_stops_the_ai.py:101-130,138-177 covers active/unreadable refusal and no market order; tests/unit/test_kill_switch_single_instance.py:83-143 covers singleton/API wiring; tests/unit/test_position_reconciler_gates.py covers reconciliation-triggered halts, not reset-before-resume. No current test found that injects durable reset-audit failure, requires reconciliation before reset, or proves all reset routes converge on one authorized operation.

**Recommended failing-first fix.**
Failing-first: add one shared authorized reset operation on the canonical KillSwitch (actor, token/role, durable audit sink, and reconciliation result) and route every API/supervisor reset through it; do not let any route directly delete Redis keys or clear files. Require reconciliation of broker positions and unresolved order intents before reset, require an acknowledged durable reset audit before clearing state, and keep the switch active/return 503 if either fails or distributed-latch clearing cannot be confirmed. Preserve admin/superadmin-2FA plus constant-time token checks. Add a narrow producer adapter for RealTimeRiskMonitor to activate/publish the canonical switch only as a separate owner-approved A8 follow-up; do not alter/remove the Monte Carlo algorithm.

**Tests and verification.**
- Attempted focused suite: pytest -q tests/unit/test_kill_switch_activation_state.py tests/unit/test_kill_switch_integration.py tests/unit/test_kill_switch_redis_latch.py tests/unit/test_kill_switch_layers_survive_deployment.py tests/unit/test_kill_switch_single_instance.py tests/unit/test_kill_switch_stops_the_ai.py tests/unit/test_platform_kill_switch_policy.py tests/unit/test_superadmin_nuclear_controls_resolution.py tests/unit/test_position_reconciler_gates.py — not run because system pytest is unavailable (exit 127, pytest: command not found).
- Retried with .venv/bin/python -m pytest on the same focused suite — not run because the repository virtualenv has no pytest module (exit 1).
- Existing tests that should remain/regress: tests/unit/test_kill_switch_load.py token and restart cases; tests/unit/test_kill_switch_stops_the_ai.py active/unreadable no-order cases; tests/unit/test_kill_switch_single_instance.py singleton/API resolution; tests/unit/test_position_reconciler_gates.py reconciliation halt cases.
- Required new failing-first tests: each reset route (direct API, nuclear resume, supervisor manual_resume) denies wrong/missing operator authorization and leaves persisted state/latches active; injected durable-audit failure leaves the switch active; reconciliation false/unavailable or unresolved broker positions/order intents leaves it active; successful reset requires both reconciliation and audit acknowledgement and is inactive after a fresh-process restore; a fake direct TradeExecutor broker is never called while the canonical switch is active; advanced-monitor breach activates the canonical persisted switch only after the owner-approved adapter is added.

**Dependencies.**
- Existing durable audit/outbox implementation with an acknowledged append contract for KILL_SWITCH_RESET (and ideally activation), not logger-only or best-effort Redis logs.
- Existing broker-position and unresolved-order-intent reconciliation APIs/state store; reset must consume an explicit reconciled/unknown result.
- Redis/event-bus deployment and a persistent flag/state volume for cross-process propagation; integration tests need disposable fakes, not a live broker.
- Canonical API auth roles plus HOPEFX_KILL_SWITCH_TOKEN secret management; all reset routes must use the same policy.
- Owner-approved scope/decision for MASTER_OUTSTANDING §A8 before wiring the local Monte Carlo monitor trigger; algorithm/file remains preserved.

**Blockers and limits.**
- Focused tests could not execute in this sandbox: pytest is absent from both system Python and .venv; dependencies are declared in pyproject.toml but not installed. No pass/fail behavior claim is made from prose or static tests alone.
- Observed repository deviation from the supplied clean-worktree claim: git status reports M uv.lock on branch security/fix-ambiguous-fix-outcomes; it was not edited by this review and no source changes were made.
- No live Redis/Kubernetes/broker or production service was contacted, so cross-pod propagation and reconciliation runtime behavior remain unverified.
- A8 is owner-only; this review does not modify or remove the latent Monte Carlo risk engine.

### drift-reference — ML drift monitoring: reference initialization and missing-percentile handling

**Status:** `fixed` (2026-11-03) · **Review confidence:** `high`

**Fixed 2026-11-03.** The approximation is no longer silent and the empty report
is no longer green. `DriftReport` carries `reference_status`
(`measured`/`approximated`/`unmeasured`) and names the `approximated_features`
instead of counting them; each `FeatureDrift` carries `reference_source`, so a
percentile-based PSI and a mean/std reconstruction are distinguishable in the
report rather than in a debug log. Nothing checked — too few live samples, no
overlapping features, no stats file — now reads `unmeasured`, where it used to
read `green`; that was the reassuring answer produced by never looking. The
Gaussian fallback is retained only because it is deterministic (seeded from the
feature name, `test_gaussian_fallback_is_deterministic_across_runs`), and its
use is now stated in the payload. Tests:
`tests/unit/test_drift_monitor.py::TestReferenceProvenance` and
`TestDriftReport::test_nothing_checked_is_unmeasured_not_green`. Still optional,
and not a defect: `ml/train_advanced.py` persists mean/std only, so percentile
bins would restore a measured reference for the fallback's features; until they
are written, those features report `approximated`. The defensive-intelligence
panel now reads the per-model detector (`ml/drift_detector.py`), which reports
`reference_insufficient` per model rather than a synthetic-reference PSI.

**Root cause.**
The canonical PSI/KS monitor treats summary statistics (mean/std) as sufficient to manufacture a reference sample. Its feature-stats producer persists only mean/std, so missing percentile/reference evidence is routine; the monitor then uses an unseeded Gaussian sample and exposes ordinary green/yellow/red metrics without an unmeasured or approximation/provenance state. ContinuousLearningPipeline's newer real-history initializer correctly refuses insufficient history, but it does not protect the independently reachable DriftMonitor/API path.

**Source evidence.**
- The committed plan explicitly requires at docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:110 that missing percentiles be unmeasured, or that any approximation be deterministic, versioned, seeded, and explicit in the report.
- The source audit still identifies the defect at AI_CONCERNS_AUDIT.md:55: ml/drift_monitor.py:315-351 reconstructs an unseeded synthetic Gaussian reference when percentiles are missing and does not identify the approximation in the report.
- Canonical ml/drift_monitor.py:332-348 uses percentiles when present, otherwise calls np.random.default_rng() with no seed at :347 and rng.normal(...) at :348. The debug log labels the assumption, but logs are not report evidence or a deterministic contract.
- The synthetic reference is immediately used as measured-looking evidence by ml/drift_monitor.py:350-351 for PSI and KS. DriftReport/FeatureDrift fields and to_dict at ml/drift_monitor.py:115-193 contain no reference-status, approximation, seed, version, source, checksum, or measured-at field; _empty_report at :409-421 also has no explicit unmeasured status.
- The canonical writer reinforces reachability: ml/train_advanced.py:935-937 defines feature_stats.json as mean/std only, and :969-975 writes only mean and std. Thus normal generated stats omit percentiles and drive the fallback rather than an exceptional test-only path.
- The production admin route reaches the vulnerable path: api/ml.py:1815-1817 obtains get_drift_monitor(), and :1846-1847 calls monitor.compute(live_features) and returns report.to_dict(). Missing live data is reported as unknown at :1837-1844, but missing reference data is not handled equivalently.
- A separate continuous-learning initialization path is partially remediated: ml/continuous_learning.py:1826-1834 says it builds references from real durable OHLCV and creates no synthetic summary-statistics distribution; :1847-1855 leaves insufficient history unmeasured; :1889-1902 filters finite real feature values and sets measured references only when sufficient; health exposes readiness at :2060-2061.
- Existing tests cover that separate path: tests/unit/test_continuous_learning_drift_reference.py:34-70 verifies real async store/canonical features, and :74-89 verifies insufficient history leaves references empty and readiness false. tests/unit/test_drift_monitor.py:109-113 constructs percentile-bearing stats for most compute tests, but there is no missing-percentile refusal/explicit-approximation regression; its valid-file test at :129-135 actually accepts mean/std-only stats.
- A read-only direct-module behavioral probe against HEAD produced different results on identical input with mean/std-only stats: run1_psi=0.243755 versus run2_psi=0.128682 (same=false), demonstrating nondeterministic evidence. The probe used no broker, service, or external endpoint.
- The six reviewed source/test files compile successfully via Python's in-memory compile probe. The focused pytest command could not run because pytest is absent; uv run --no-sync also failed to spawn pytest. Normal package import is additionally blocked by missing jwt, and scipy is absent (the source fallback at ml/drift_monitor.py:96-109 returns KS p-value 1.0 when scipy is unavailable).

**Recommended failing-first fix.**
Failing-first: add a test using mean/std-only stats that patches or forbids np.random.default_rng and requires an explicit unmeasured/unknown report (and no FeatureDrift/PSI/KS result), then remove the Gaussian fallback. Add an unmeasured-reference field/reason to DriftReport and make overall_status unknown (not green) whenever a required reference is absent; the API must return that refusal state. After the refusal is in place, optionally extend ml/train_advanced.py to persist actual percentile bins plus artifact identity/version/checksum/measured-at so measurement can be restored. Do not retain an approximation unless it is deterministic, versioned, seeded, and its approximation metadata is emitted in the report.

**Tests and verification.**
- Existing source tests: tests/unit/test_continuous_learning_drift_reference.py:34-70 and :74-89 pass the intended real-history/insufficient-history assertions by inspection; they do not cover ml/drift_monitor.py's missing-percentile branch.
- Existing drift-monitor tests: tests/unit/test_drift_monitor.py:109-113,146-160,162-170,172-187 use percentile-bearing stats and therefore do not fail on the vulnerable fallback; :129-135 only checks mean/std file loading.
- Actual read-only probe: identical live DataFrame plus {'mean':0.0,'std':1.0} stats yielded different PSI values across two compute calls (0.243755 vs 0.128682), confirming the finding on HEAD.
- Actual syntax check: in-memory compile passed for ml/drift_monitor.py, ml/continuous_learning.py, ml/train_advanced.py, api/ml.py, tests/unit/test_drift_monitor.py, and tests/unit/test_continuous_learning_drift_reference.py.
- Blocked execution: pytest is not installed (pytest command not found); uv run --no-sync pytest failed to spawn pytest. Importing through the package is blocked by missing PyJWT (jwt), and scipy is unavailable in the environment.

**Dependencies.**
- ML/model-monitoring owner must decide the refusal report schema and whether to restore PSI measurement by writing percentile bins; no named owner was found in the supplied plan/source.
- If measurement is restored, ml/train_advanced.py must write finite training quantiles and immutable artifact provenance, and the retrain/deployment artifact path must carry them to DriftMonitor.from_feature_stats.
- api/ml.py's /drift-report contract and any dashboard consumers must accept unknown/unmeasured instead of interpreting empty/green as stable.
- Focused test execution requires the repository's dev dependencies, at minimum pytest and PyJWT; valid KS tests also require scipy.

**Blockers and limits.**
- The repository was not clean as stated: git status at HEAD 3da4d1dedd65cc2b544e926f9da76b06d1eeff82 shows M uv.lock. No files were edited by this review.
- No owner/access blocker was established for the code review itself, but the repository does not identify a responsible ML drift maintainer; owner assignment is needed before implementation.
- Focused pytest execution is environment-blocked because pytest is absent; package-level execution is additionally blocked by missing jwt, and scipy is absent. These blockers do not affect the decisive static evidence or the direct isolated probe.
