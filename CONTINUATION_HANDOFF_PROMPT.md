# HOPEFX AI Trading — Complete Continuation Handoff Prompt

## Purpose

You are taking over an existing HOPEFX AI Trading implementation, audit, integration, and verification task. Your responsibility is to continue from the current repository state, complete every evidence-supported implementation item that can be safely completed, audit every remaining reference, wire missing contracts, run the available validation gates, and maintain an honest record of everything that remains blocked or runtime-unverified.

Do not treat this as a greenfield project. Preserve existing work. Do not reset the repository, discard modifications, switch branches, pull unrelated upstream code, or replace existing behavior without first understanding the current contract and tests.

The governing principle is:

```text
reference → capability → route/adapter → authorization → live provider
→ observable evidence → canary test → truthful UI state
```

A capability is not complete merely because a file, route, button, dependency, environment variable, model name, test definition, mock, visual preview, or native analogue exists.

## Repository and branch

Work in:

```text
/home/ubuntu/HOPEFX-AI-TRADING
```

Current branch:

```text
arena/eeb9ce1b-hopefx-ai-trading
```

Do not change branches.

At the beginning of the task, run:

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING
git branch --show-current
git status --short
git log -1 --oneline
```

The authoritative live working register is:

```text
/home/ubuntu/HOPEFX-AI-TRADING/audit/AI_PLATFORM_DISCOVERY_AND_GAP_REGISTER.md
```

Read it completely before making implementation decisions. Update it after every meaningful audit, validation run, implementation slice, or blocker discovery.

The supplied reference and completion files are:

```text
/home/ubuntu/upload/Pasted_content_07.txt
/home/ubuntu/upload/Pasted_content_08.txt
```

Read both completely when reference context is needed.

## Active workflow — do not duplicate it

A reference-audit workflow has already been approved and started:

```text
Workflow ID: a4f93ea3909f
Task: Audit R-38 through R-91 and synthesize the remaining implementation queue
Requested agent calls: 55
Effective agent limit: 60
```

The workflow produces:

```text
audit/reference-38.md
audit/reference-39.md
...
audit/reference-91.md
audit/REFERENCE_AUDIT_38_91_SYNTHESIS.md
```

Before doing anything that could overlap with those files, inspect the workflow status using the task/job system available to you.

Do not:

- start another R-38–R-91 workflow;
- cancel or reject the approved workflow;
- edit `reference-38.md` through `reference-91.md` while the workflow is producing them;
- overwrite the synthesis file while the reducer is running;
- assume a queued subagent has completed merely because it was registered.

When it finishes, verify every generated file exists and read the synthesis before beginning cross-reference implementation work.

## Existing completed work — preserve it

The current implementation already contains a server-owned Presence evidence integration.

### Frontend Presence evidence

The Presence surface reads:

```text
GET /api/ai-core/presence
```

The adapter validates versioned evidence for:

- model-provider route state;
- risk state and risk headroom;
- market freshness and degradation;
- evidence source;
- observed timestamp;
- age and TTL;
- freshness marker;
- reason codes.

Malformed or unavailable server evidence is rejected rather than converted into a healthy value. The frontend falls back to the older lower-level status reads when the joined snapshot is unavailable, malformed, or absent on an older deployment.

Existing implementation files:

```text
frontend/src/hub/PresenceAnywhereMount.tsx
frontend/src/hub/presenceSources.ts
frontend/src/test/presence_sources.test.ts
```

### Backend Presence contract

The backend implementation is in:

```text
api/ai_core.py
```

The relevant server route is:

```text
/api/ai-core/presence
```

The endpoint returns evidence blocks for model route, agents, risk, market, budget, provider state, approvals, and Presence summary.

The risk contract computes normalized headroom in the range `0..1`, preserves `null` when risk evidence is unavailable, and emits explicit reason codes.

The provider integration exposes provider state without exposing credentials.

### Provider/risk tests already added

The backend integration tests are in:

```text
tests/unit/test_ai_core_surface.py
```

They include coverage for:

- normal Presence evidence;
- no reachable provider;
- unavailable risk sources;
- unknown risk headroom rather than zero;
- provider state reason codes;
- authorization and route registration.

### AI surface hierarchy correction

The AICore source contract includes the hierarchy statement that:

- AI Hub is the primary interface and coordinator;
- AI Core remains the backend capability/model/evidence service;
- the owner remains the ultimate authority over approvals and execution.

The source file is:

```text
frontend/src/pages/AICore.tsx
```

Do not remove or weaken that hierarchy.

### Ensemble unmeasured-value fix

The current branch also closes a concrete ML correctness gap identified in the
authoritative outstanding register. `ml/models/ensemble.py::_combine_predictions`
now returns `EnsemblePrediction.prediction = None` when model members exist but
none has measured history, rather than fabricating numeric `0.0`. The empty-input
sentinel remains unchanged, and measured/mixed-member combinations retain their
numeric behavior. The public array conversion preserves `None` with object dtype.
The regression is covered by:

```text
tests/unit/test_ensemble_unmeasured_model_has_no_weight.py
```

Focused ensemble and adjacent ML validation for this slice passed **219 tests**
with **1 skipped** test. Preserve this fail-closed contract when continuing ML
or prediction work.

### Deterministic reference and acceptance tooling

To conserve agent credits, R-44 through R-91 now have explicit `static-only`
reports generated by:

```bash
python scripts/static_reference_audit.py \
  --repo . --catalogue /home/ubuntu/upload/Pasted_content_07.txt \
  --start 44 --end 91 --overwrite
python scripts/ai_platform_evidence_report.py --repo .
```

The matrix must be read as **43 substantive reports, 48 static-only reports,
and 0 missing reports**. Static-only is not runtime or upstream verification.

The machine-readable acceptance inventory is generated with:

```bash
python scripts/ai_acceptance_evidence.py --repo .
```

It covers 15 canonical AI, Presence, model, capability, budget, calls,
telemetry, data-layer, provider, account, positions, risk, readiness, and
broker contracts. Without `--base-url`, all runtime statuses should remain
`unknown`; do not convert that state into health. A base URL may be supplied
only for read-only runtime probing, and credentials/response bodies must not be
stored in the artifact.

## Current validation state

### Backend environment

A repository-local virtual environment exists:

```text
/home/ubuntu/HOPEFX-AI-TRADING/.venv
```

Activate it with:

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING
. .venv/bin/activate
```

Installed and verified:

```text
Python 3.12.3
pytest 9.1.1
aiosqlite 0.22.1
```

The declared CI requirements were installed from:

```text
requirements-ci.txt
```

System build prerequisites were required for a native dependency:

```text
python3.12-dev
build-essential
```

Do not change dependency declarations merely to hide an environment problem.

### Backend results already obtained

Focused backend suite:

```text
106 passed
```

AI Core surface suite:

```text
64 passed
```

Broad non-live backend run:

```text
30,024 passed
78 skipped
240 deselected
```

The initial 16 failures in the broad run were caused by missing frontend TypeScript dependencies required by frontend shell-ratchet tests. They were not application assertion failures.

### Frontend environment and results

Frontend dependencies were installed with:

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING/frontend
npm ci
```

Verified tool versions:

```text
Node 22.13.0
npm 10.9.2
TypeScript 5.9.3
Vite 8.3.5
Vitest 4.1.12
```

Frontend shell-ratchet suite:

```text
19/19 passed
```

Complete frontend suite:

```text
246 test files passed
3,426 tests passed
```

Frontend typecheck:

```text
passed
```

Frontend production build:

```text
passed
```

Warnings such as jsdom canvas limitations, Three.js deprecation notices, Vite configuration warnings, or expected test stderr must not be misreported as test failures unless the command exits nonzero or the test summary reports failures.

## Required reference-audit protocol

The supplied catalog contains 91 references. Existing reports cover R-01 through R-37. The approved workflow covers R-38 through R-91.

For every reference, use one of these normalized dispositions:

```text
implemented
partial
reference-only
roadmap
blocked
not-applicable
```

For every reference, record:

1. Reference ID and title.
2. Exact local research record, if present.
3. Whether the local research record is missing.
4. What exists in the repository.
5. What exists only as a native analogue.
6. Whether a named upstream dependency or service is actually integrated.
7. Route or adapter evidence.
8. Authorization evidence.
9. Test evidence.
10. Runtime/provider evidence.
11. Browser/device evidence where relevant.
12. Rights/license/credential concerns where relevant.
13. Missing work.
14. One bounded next action if the item is product-required.
15. Explicit reason if it is reference-only, blocked, optional, or not applicable.

Never infer implementation requirements from a title alone.

Never claim a native analogue is the named upstream integration. Examples:

- Native Agent Canvas is not OpenHands SDK integration.
- Native tracing is not AgentOps integration.
- Native widgets are not OpenTerminal integration.
- Browser speech is not OpenAI Realtime or LiveKit Agents.
- Three.js rendering is not evidence that an avatar or model provider is live.
- A chart component is not proof of ECharts, Plotly, Vega-Lite, or D3 integration.
- A configured provider is not proof of network reachability or a successful completion.

## Reference groups to inspect carefully

The remaining R-38–R-91 audit includes speech and audio, browser media APIs, 3D/spatial rendering, agent orchestration, MCP and tool integrations, observability, charting, image/video generation, accessibility, browser/device support, animation runtimes, and voice ownership.

For media, voice, avatar, browser, or device references, distinguish:

- source implementation;
- browser API availability;
- permission state;
- runtime device support;
- provider/session/authentication;
- artifact generation;
- playback ownership;
- cancellation and interruption;
- reduced-motion behavior;
- accessibility;
- privacy and credential boundaries.

For charting and visualization references, distinguish:

- library dependency;
- rendered component;
- data source;
- freshness and unit metadata;
- mobile behavior;
- accessibility;
- performance;
- export/provenance;
- actual production route.

For accessibility references, inspect:

- keyboard navigation;
- focus visibility;
- focus traps;
- dialogs;
- live regions;
- error announcements;
- semantics and labels;
- contrast;
- reduced motion;
- touch target size;
- screen-reader behavior;
- mobile and Safari behavior.

For agent/model/tool references, inspect:

- declaration;
- permission;
- operator and tenant scope;
- read-only/paper-safe mode;
- result envelope;
- audit event;
- refusal path;
- cancellation;
- deadline;
- idempotency;
- retry behavior;
- model/provider selection;
- budget and spend accounting;
- fallback and circuit breaker;
- tool allowlist;
- secret redaction.

## Implementation rules

After the R-38–R91 workflow finishes and the synthesis is available, implement only evidence-supported, repository-relevant gaps.

Prioritize in this order:

1. Broken production route registration.
2. Authorization or tenant-scope defect.
3. Missing server-owned evidence.
4. Missing truthful degraded, unavailable, loading, or refusal state.
5. Missing focused test for an existing contract.
6. Missing persistence or lifecycle integration.
7. Missing operational readiness assertion.
8. Optional upstream adapter only where the product requirement explicitly requires it.

Each implementation slice must be bounded and independently validated.

For every code change:

1. Read the existing implementation and related tests.
2. Identify the current contract.
3. Make the smallest additive fix.
4. Preserve existing routes and authorization.
5. Preserve unknown values as unknown.
6. Add or update focused tests.
7. Run the focused test.
8. Run backend tests if backend code changed.
9. Run frontend tests, typecheck, and build if frontend code changed.
10. Run `git diff --check`.
11. Update the live register immediately.

Do not make unrelated cleanup changes during an integration fix.

Do not install optional upstream libraries only to make a reference appear implemented.

Do not add live-provider calls to unit tests.

Do not weaken a guard, skip a failing test, or replace an error with a healthy fixture.

## Runtime-only gates

The following are not proven by the current source tests and must remain separate:

### Model gateway canary

Requires safe credentials and must verify, without exposing secrets:

- provider discovery;
- model eligibility;
- shared gateway routing;
- correlation ID;
- audit record;
- fallback;
- circuit breaker;
- budget reservation and reconciliation;
- modality eligibility;
- refusal when no provider is usable.

### Agent canary

Must verify:

- declaration;
- authorization;
- operator/tenant scope;
- read-only or paper-safe execution;
- result envelope;
- audit linkage;
- refusal;
- cancellation;
- deadline;
- idempotency;
- retry behavior.

### Database lifecycle

Must verify:

- application initialization;
- schema creation/migration;
- async database lifecycle;
- restart persistence;
- database error visibility;
- account and audit isolation.

### Redis/rate-limit lifecycle

Must verify with Redis or a documented test fixture:

- distributed counters;
- worker-to-worker consistency;
- expiry;
- failure behavior;
- in-process fallback labeling.

Do not call the in-process fallback production-ready.

### Browser and device verification

Requires a real browser/device environment for:

- authenticated route behavior;
- keyboard navigation;
- screen-reader semantics;
- Safari and iPad support;
- WebGL/WebGPU/WebXR behavior;
- microphone permissions;
- audio playback ownership;
- reduced-motion behavior;
- Web Vitals.

### Paper-trading/broker canary

Never enable live trading as a shortcut. A paper-safe canary must verify:

- fresh market data;
- risk admission;
- kill switch;
- idempotent order lifecycle;
- persistence;
- acknowledgement;
- fill/rejection;
- position and P&L;
- audit linkage;
- stale-data refusal;
- close-out.

If broker credentials, services, or a safe paper environment are absent, record the exact blocker.

## Validation commands

### Backend focused suite

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING
. .venv/bin/activate
pytest -q \
  tests/unit/test_ai_core_surface.py \
  tests/unit/test_ai_core_model_discovery_and_directory.py \
  tests/unit/test_ai_core_model_discovery_endpoint.py \
  tests/unit/test_gateway_providers_credentials.py \
  tests/unit/test_account_risk_snapshot_provider.py \
  tests/unit/test_risk_assessment_reports_unmeasured.py \
  tests/unit/test_the_risk_snapshot_never_invents_a_balance.py
```

### Broad non-live backend suite

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING
. .venv/bin/activate
pytest -q -m 'not e2e and not slow and not requires_redis'
```

### Frontend suite

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING/frontend
npm test
npm run typecheck
npm run build
```

### Static integrity

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING
. .venv/bin/activate
python -m py_compile api/ai_core.py
python -m py_compile tests/unit/test_ai_core_surface.py
git diff --check
git status --short
```

## Machine-readable evidence work

The deterministic evidence tooling is:

```text
scripts/ai_platform_evidence_report.py
audit/reference_evidence_matrix.json
audit/REFERENCE_EVIDENCE_MATRIX.md
```

It is intentionally conservative. It must not upgrade a missing report, route, asset, configuration value, or native analogue into a runtime capability.

If it needs changes:

- preserve deterministic behavior;
- preserve explicit missing/blocked states;
- rerun the generator;
- validate JSON and Markdown output;
- update the live register.

## Git and file rules

Do not commit unless the user explicitly authorizes a commit.

Do not delete generated audit reports.

Do not overwrite prior reports with invented results.

Do not modify credentials, `.env` secrets, production configuration, or broker settings.

Keep generated test logs outside the repository or in ignored paths.

Before finishing, list changed files and distinguish:

- implementation files;
- test files;
- audit/report files;
- generated artifacts;
- environment-only changes.

## Required final report

At the end of every continuation pass, provide:

1. Exact files changed.
2. Reference IDs audited.
3. Implementation slices completed.
4. Tests passed with exact counts.
5. Tests skipped with exact reasons.
6. Tests blocked with exact reasons.
7. Runtime capabilities not verified.
8. Remaining implementation queue.
9. Exact live-register update.
10. Verification classification for each area:
    - static-only;
    - test-verified;
    - runtime-verified;
    - production-verified.

Use precise language. Do not say “everything is complete” unless all relevant runtime, browser, provider, database, Redis, authorization, paper-trading, and production gates have actually been executed successfully.

## First action for the next agent

Run the following sequence:

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING
cat audit/AI_PLATFORM_DISCOVERY_AND_GAP_REGISTER.md
```

Then inspect the status of workflow `a4f93ea3909f`.

If it is still running, do not duplicate its work.

If it is complete:

```bash
find audit -maxdepth 1 -name 'reference-[3-9][0-9].md' -o -name 'reference-91.md' | sort
sed -n '1,260p' audit/REFERENCE_AUDIT_38_91_SYNTHESIS.md
```

Only after that should you normalize the matrix, select the next bounded implementation slice, and begin code changes.

This document is the continuation contract. Follow it in full and keep the live gap register synchronized with every result.


--- BEGIN CONSOLIDATED LIVE DISCOVERY AND GAP REGISTER ---

# HOPEFX AI Platform — Live Discovery, Missing Work, and Gap Register

**Document status:** Live working document — update after every audit, validation run, and implementation checkpoint.

**Created:** 2026-10-26
**Repository:** `HACKLOVE340/HOPEFX-AI-TRADING`
**Branch:** `arena/eeb9ce1b-hopefx-ai-trading`
**Verified commit:** `08d8eb0aa592334bc9e9e7b7ba83615cdf841838`
**Audit inputs:** `/home/ubuntu/upload/Pasted_content_07.txt`, `/home/ubuntu/upload/Pasted_content_08.txt`

## 1. Purpose

This is the live evidence register for the HOPEFX AI Core, Presence, reference capabilities, routes, providers, tools, agents, market data, risk controls, trading boundaries, observability, and operator experience.

The governing completion chain is:

```text
reference → capability → route/adapter → authorization → live provider → observable evidence → canary test → UI truth state
```

A capability must not be called complete because a file, route, button, visual asset, configured provider, mock, or skipped test exists. Each claim below is classified by the strongest evidence currently available.

## 2. Current execution position

| Area | Current finding |
|---|---|
| Source branch | Confirmed latest remote `arena/eeb9ce1b-hopefx-ai-trading` branch |
| Commit | Confirmed at `08d8eb0aa592334bc9e9e7b7ba83615cdf841838` |
| Local code changes | Presence evidence integration, backend provider/risk tests, AICore hierarchy source contract, continuation handoff, and audit artifacts are present in the worktree and awaiting commit |
| Reference audit | Reports R-01 through R-43 exist. The approved R-38–R-91 workflow generated R-38 through R-43, then stopped with `creditNotEnough`; R-44 through R-91 remain unaudited |
| Synthesis matrix | The deterministic R-01–R-91 matrix artifacts exist; the workflow-specific R-38–R-91 synthesis was not generated because the workflow stopped before the reducer |
| Runtime verification | No provider, broker, live model, browser canary, or paper-trading canary has been claimed or executed |
| Test execution | Backend and frontend environments were restored; focused and broad non-live validation passed as recorded below. Runtime/provider/browser/broker canaries remain unexecuted |
| Safety | No live trades, broker execution, provider calls, or production configuration changes were performed |

The approved workflow `a4f93ea3909f` must not be relaunched as a duplicate. It completed six of its 54 requested reference units (R-38–R-43) before credit exhaustion; those reports are preserved. The next agent may resume R-44–R-91 only with an explicitly approved, credit-available plan, or use bounded deterministic local inspection where independent judgment is not required.

## 3. Confirmed cross-cutting findings

### 3.1 Strong native platform foundation exists, but runtime proof is missing

The repository contains substantial native AI Core, Hub, Presence, workspace, agent orchestration, memory, policy, telemetry, risk, voice, visualization, and trading-related code. This is useful implementation evidence, but most of the completed audits are only static or partial. The repository itself contains many contracts and tests, but no claim of production readiness is justified until the relevant test suites, services, providers, and canaries run successfully.

### 3.2 Reference records are missing from the checkout

The supplied index points to local research records under docs/ai/research/2026-10-17/... (record not in this checkout). Completed audits repeatedly found that the exact indexed record is absent. The missing record means the reference’s detailed comparison, rights analysis, caveats, and pinned source-specific acceptance criteria cannot be treated as present merely because a summary or URL appears elsewhere.

Required treatment:

1. Locate or restore the exact record where it is required.
2. If it cannot be restored, record the missing-evidence reason.
3. Do not infer license, implementation, or runtime requirements from a title alone.
4. Preserve the upstream URL and mark the reference as reference-only, partial, blocked, or roadmap as appropriate.

### 3.3 Native analogues are not upstream integrations

The branch often contains a HOPEFX-native implementation inspired by a reference. This may be valuable, but it does not prove that the named upstream project, SDK, model, provider, or service is integrated.

Examples already confirmed:

- Native AI Hub/Agent Canvas is not OpenHands/OpenHands SDK integration.
- Native observability and tracing is not AgentOps integration.
- Native widget workspace is not OpenTerminal integration.
- Native voice/STT/TTS and browser speech is not OpenAI Realtime, LiveKit, D-ID, HeyGen, Synthesia, Tavus, or Inworld runtime integration.
- Native charts and visualization components are not ECharts, ManimGX, or another named upstream runtime integration.
- A visual avatar, Three.js surface, animation, chart, or Presence preview is not evidence that a model answered or a tool/trade executed.

### 3.4 Test definitions exist, but execution evidence is blocked

The completed reports found frontend and Python test sources, including AI Hub, route, authorization, workspace, voice, generation, agent, risk, and visualization tests. However, the audit environment did not have the required frontend dependencies or `pytest` available for the attempted focused checks. Therefore the current verification level remains static unless an executable validation environment is restored.

### 3.5 Provider configuration is not provider readiness

Environment variable names, generic OpenAI dependencies, model names, or configured feature flags do not prove that a provider is reachable, that the selected model supports the requested modality, that fallback works, that budget accounting works, or that an audit event was written. Every model, voice, avatar, browser, media, and agent capability needs a non-sensitive canary or an explicit actionable blocked state.

## 4. Completed audit breakdowns

The following rows summarize findings from the generated reports. Each detailed report remains in the per-reference files audit/reference-NN.md (one per reference).

| Reference | Current disposition | What exists | What is missing / required next |
|---|---|---|---|
| R-01 OpenHands / Agent Canvas | Partial, static | Native typed Hub/Agent Canvas contracts, workspace engine, orchestration, guarded AI Core routes, frontend workspace and Presence surfaces, route and test definitions | Exact local record; decision whether upstream OpenHands is required; bounded adapter only if required; runtime/provider evidence; websocket/lifecycle canary; executable tests |
| R-02 LangGraph | Audit report exists; status requires normalization | Repository contains graph/orchestration-related native structures according to the report | Normalize structured status; verify exact local record, dependency/adapter, route, authorization, runtime canary, and tests |
| R-03 React Flow | Audit report exists; status requires normalization | Native graph/canvas-related implementation and tests were inspected | Normalize status; confirm whether direct React Flow dependency is required; test accessibility, performance, mobile behavior, and runtime route evidence |
| R-04 AgentOps | Partial, static | Native model-call audit, tracing, telemetry, and observability patterns | No AgentOps dependency/adapter/configuration/runtime evidence; exact local record missing; inspect and mount any unmounted tracing router; execute telemetry tests |
| R-05 OpenTerminal | Partial, static | Native widget workspace, saved layout routes, validation, authorization, command palette, failure/default handling | No direct OpenTerminal integration or full research-workspace capability; exact local record missing; add only a bounded adapter if product-required; run authenticated UI/API checks |
| R-06 APEX-UI | Partial, static | APEX-inspired local surface, guarded route, live-read surfaces | Exact local record missing; focused tests and browser/visual runtime checks not executed; verify accessibility and mobile behavior |
| R-07 D-ID Agents | Reference/adapter gap | Local avatar/voice-adjacent surfaces exist but are not D-ID | No D-ID SDK/adapter, credential/configuration, route, authorization contract, provider evidence, or canary; decide reference-only versus bounded integration |
| R-08 OpenAI Realtime API | Reference-only/adjacent voice only | Browser voice, bounded TTS/STT, local voice conversation state | No Realtime session, WebRTC/session-token route, provider event stream, interruption canary, or live provider evidence; preserve voice as read-only until authorization/tool boundaries are verified |
| R-09 LiveKit Agents | Reference/adapter gap | Internal agent and voice scaffolding only | No LiveKit room/token/session, dispatch, webhook, media route, dependency, or runtime canary |
| R-10 Apache ECharts | Adjacent visualization only | Native chart/market surfaces and visualization contracts | No proven ECharts adapter/runtime evidence; validate chart source, freshness, accessibility, performance, and actual route behavior |
| R-11 Three.js | Native spatial/adjacent capability | Three.js/spatial-related surfaces and native spatial contracts | Distinguish actual dependency and runtime evidence from custom spatial code; run browser/WebGL/mobile checks and reduced-motion behavior |
| R-12 WCAG 2.2 | Accessibility reference | Accessibility-oriented tests and UI contracts exist | Full accessibility execution, keyboard/screen-reader checks, contrast/focus validation, mobile checks, and documented exceptions are still required |
| R-13 WAI-ARIA APG | Accessibility reference | ARIA-oriented component patterns/tests exist | Execute component and browser accessibility checks; verify dialogs, live regions, focus traps, and error states on productive pages |
| R-14 prefers-reduced-motion | Accessibility/performance reference | Reduced-motion research and related UI concerns exist | Verify every animated Presence/spatial surface responds correctly; add automated and device/browser evidence |
| R-15 Web Vitals | Performance reference | Web-vitals-related research/telemetry direction exists | Run production browser measurement on key routes; record thresholds, devices, network conditions, and regressions |
| R-16 APEX-UI | Partial, static | Related local UI implementation | Missing exact record and executable verification; clarify duplicate reference treatment with R-06 |
| R-17 REA | Reference/adapter gap | Browser-observation-adjacent concepts | No proven REA integration; define safe browser observation contract only if product-required, with authorization, privacy, audit, and canary |
| R-18 OpenTerminal | Partial, component/static | Workspace implementation and component coverage | No direct upstream integration; execute API, persistence, authorization, failure, and browser checks |
| R-19 NautilusTrader | Partial, static | Adjacent trading/backtesting/analysis structures | No proven NautilusTrader runtime integration; verify paper-trading boundary, data truth, risk, idempotency, and broker-independent canary |
| R-20 ManimGX | Partial, static | Evidence explanation panel and generic visualization/timeline surfaces | No ManimGX dependency/adapter/render route/artifact store/visual QA; exact record missing; implement only if required with provenance-linked deterministic artifacts |
| R-21 Bops | Partial, static | Native mascot/interface concepts and AI surfaces | No direct Bops reuse/integration; review license/trademark/asset rights and validate truthful Presence behavior |
| R-22 D-ID Agents | Reference-only, static | Adjacent avatar/voice concepts | No provider implementation or canary; preserve rights and credential boundaries |
| R-23 Synthesia | Reference-only, static | Adjacent media/avatar concepts | No Synthesia integration, credentials, route, authorization, or runtime evidence |
| R-24 HeyGen/LiveAvatar | Reference-only, static | Adjacent avatar concepts | No HeyGen/LiveAvatar integration, session/auth route, provider evidence, or canary |
| R-25 Tavus CVI | Reference-only, unverified | Reference and adjacent presentation concepts | Exact local record/provider evidence and executable verification missing; decide whether optional or required |
| R-26 NVIDIA ACE | Audit report exists; status requires normalization | Adjacent voice/avatar/3D concepts | Normalize status; no runtime ACE adapter or canary should be assumed |
| R-27 MetaHuman | Audit report exists; status requires normalization | Adjacent 3D/avatar concepts | Normalize status; no Unreal/OpenRigLogic production integration should be assumed |
| R-28 Inworld AI | Adjacent only | Voice/agent-adjacent local capability | No proven Inworld dependency/provider/session evidence |
| R-29 Convai | Adjacent only | Character-interaction-adjacent local capability | No Convai SDK/provider/runtime canary evidence |
| R-30 LiveKit Agents | Audit report exists; status requires normalization | Adjacent agent/voice work | No direct LiveKit runtime proof; normalize and document exact gaps |
| R-31 OpenVoice | Audit report exists; status requires normalization | Adjacent voice capability | No direct OpenVoice provider/model/artifact evidence; normalize and document rights/runtime requirements |
| R-32 Wav2Lip | Audit report exists; status requires normalization | Adjacent lip-sync/media concepts | No direct model/runtime/artifact canary evidence |
| R-33 MuseTalk | Audit report exists; status requires normalization | Adjacent avatar/media concepts | No direct model/runtime/artifact canary evidence |
| R-34 SadTalker | Audit report exists; status requires normalization | Adjacent avatar/media concepts | No direct model/runtime/artifact canary evidence |
| R-35 Rhubarb Lip Sync | Audit report exists; status requires normalization | Adjacent media/audio concepts | No direct toolchain/artifact/rights/runtime evidence |
| R-36 Web Speech API | Audit report exists; status requires normalization | Browser speech-related code exists | Verify browser/device permissions, fallback truth states, privacy, reduced-motion, and no false provider claims |
| R-37 OpenAI Realtime API | Reference-only, static | Bounded HTTP TTS/STT and browser/local voice state | No Realtime session, WebRTC, live provider route, interruption streaming, or canary; exact record missing |

**Normalization note:** Some reports use narrative dispositions such as `adjacent` or have structured fields that a simple parser could not extract. Those rows must be normalized into the official statuses: `implemented`, `partial`, `reference-only`, `roadmap`, `blocked`, or `not-applicable`, without upgrading their evidence level.

## 5. Highest-priority missing platform capabilities

These are the most important gaps because they affect the whole product rather than one optional reference:

1. **Executable validation environment:** restore frontend dependencies, Python test tooling, declared `aiosqlite`, database test lifecycle, Redis/test service fixture, and reproducible commands.
2. **Auth lifecycle readiness:** initialize the auth service in the application/integration test lifecycle and add a readiness assertion so initialization failures are visible.
3. **Database/schema integration:** run DB integration tests after collection is restored and repair migration/schema mismatches.
4. **Distributed rate limiting:** run Redis or a documented fixture and verify distributed behavior; do not call the in-process fallback production-ready.
5. **Machine-readable acceptance validator:** collect AI Core, Presence, model, capability, budget, calls, telemetry, data-layer, account, positions, risk, readiness, provider, and broker evidence with status, HTTP result, latency, timestamp, freshness, source, and failure reason.
6. **Model gateway canary:** verify discovery, shared gateway routing, correlation/audit, fallback, circuit breaker, budget reconciliation, and modality eligibility without exposing secrets.
7. **Agent canary:** verify declaration, permission, read-only/paper-safe execution, result envelope, audit, refusal, cancellation, deadline, idempotency, tenant/operator scope, and retry behavior.
8. **Paper trading canary:** verify fresh market data, risk admission, kill switch, idempotent order lifecycle, persistence, acknowledgement, fill/rejection, position/P&L, audit linkage, stale-data refusal, and close-out.
9. **Presence truth wiring:** replace static healthy preview labels with server-owned evidence showing status, value/unit, source, age/freshness, reason code, retry, and drill-down.
10. **Reference matrix completion:** finish R-38 through R-91 using deterministic inspection and explicit dispositions; do not spend another 91-agent budget.
11. **Route and permission evidence:** verify every sidebar destination, canonical route, alias, role guard, plan guard, productive in-place action, denial state, and error state.
12. **Audit and observability closure:** ensure request/correlation ID, user/account/tenant, route, capability, model/provider, prompt version, tool, duration, token/cost, retries, approval, execution, and final result state are recorded without secrets.

## 6. What must not be done

- Do not enable live trading as a test shortcut.
- Do not treat a passing unit test, configured provider, visual asset, or route as runtime proof.
- Do not add fake data or convert unknown values to zero.
- Do not silently replace missing local research records with moving upstream branches.
- Do not claim a named upstream integration when only a native analogue exists.
- Do not remove a failing guard, permission, or test to make the suite pass.
- Do not hide provider, database, auth, market, risk, broker, or audit outages behind a healthy preview.
- Do not copy credentials into reports or telemetry.

## 7. Next economical execution plan

To preserve credits, work will continue in this order:

1. Use deterministic scripts to normalize the 37 existing reports and generate a partial machine-readable matrix.
2. Audit R-38 through R-91 with local repository searches and focused file inspection, not one agent per reference.
3. Build the acceptance validator and evidence report as ordinary repository code/scripts.
4. Repair the declared environment blockers in one focused implementation pass.
5. Run available tests and record exact pass/fail/blocked results.
6. Implement the highest-leverage runtime contracts and Presence evidence wiring.
7. Run paper-safe canaries only where the required services and credentials exist; otherwise record actionable blockers.
8. Update this document after every step and never promote a status without stronger evidence.

## 8. Update log

| Date/time | Update |
|---|---|
| 2026-10-26 | Created live gap register. Confirmed latest arena branch commit. Recorded 37 generated audit reports and 54 missing reports after the credit-limited workflow stopped. No implementation changes or live operations performed. |
| 2026-10-26 20:03 +01:00 | Added `scripts/ai_platform_evidence_report.py`, a deterministic no-provider/no-trade matrix generator. It produced 91 rows: 37 report files present and 54 references not yet audited. `py_compile` and matrix assertions passed. |
| 2026-10-26 20:03 +01:00 | Static route inventory confirmed the declared prefixes `/api/ai-core`, `/api/data-layer`, and `/api/trading`. AI Core source decorators include summary, presence, chain, models, departments, capabilities, registry, budget, calls, and telemetry; data-layer includes feed-status; trading includes account, positions, and risk. This is route-source evidence only, not runtime/readiness evidence. |
| 2026-10-26 20:12 +01:00 | Wired the existing authenticated `GET /api/ai-core/presence` snapshot into the Super Admin Presence mount. Added typed validation for model-route, risk, and market evidence; valid server evidence now drives provider count, risk headroom, market degradation, source reason text, and HTTP status, with the previous lower-level reads retained as a safe fallback. Added malformed-evidence refusal tests. `py_compile` and `git diff --check` passed; frontend and pytest execution remain blocked by missing local dependencies/tooling. Verification: static-only. |
| 2026-10-26 20:18 +01:00 | Created isolated `.venv` and installed declared `requirements-ci.txt` after installing `python3.12-dev` and `build-essential` for the `ed25519-blake2b` build. Verified Python 3.12.3, pytest 9.1.1, and aiosqlite 0.22.1. The focused backend suite passed **106/106** tests across AI Core, model discovery, provider credential handling, account risk snapshots, risk evidence, and no-invented-balance checks. |
| 2026-10-26 20:19 +01:00 | Added backend integration coverage for the next model-provider/risk slice: no reachable provider produces `unavailable` model/provider evidence with explicit reason codes; failed risk sources produce `unknown` headroom rather than zero or healthy. `tests/unit/test_ai_core_surface.py` passed **64/64** including the new cases. |
| 2026-10-27 06:16 +01:00 | Completion validation: the non-live backend run reached **30,024 passed, 78 skipped, 240 deselected**; its only 16 failures were frontend shell-ratchet checks blocked by missing `frontend/node_modules/typescript`. Installed the frontend lockfile with `npm ci`; the shell-ratchet file then passed **19/19**, frontend typecheck passed, production build passed, and the complete frontend suite passed **246 files / 3,426 tests**. Restored the missing AI surface hierarchy source statement in `frontend/src/pages/AICore.tsx`. No known deterministic test failures remain in the validated non-live scope. |
| 2026-10-28 15:18 +01:00 | Implemented the remaining local fail-closed ensemble defect identified in `docs/ai/MASTER_OUTSTANDING.md`: `ml/models/ensemble.py::_combine_predictions` now returns `prediction=None` when model members exist but all confidence/history values are unmeasured, instead of fabricating numeric `0.0`; measured and empty-input behavior remain unchanged. Added the regression assertion in `tests/unit/test_ensemble_unmeasured_model_has_no_weight.py`. Focused ensemble/ML validation: **219 passed, 1 skipped**. |

## 8.2 First implementation slice

Changed files:

- `frontend/src/hub/presenceSources.ts`
- `frontend/src/hub/PresenceAnywhereMount.tsx`
- `frontend/src/test/presence_sources.test.ts`

The backend contract was independently checked in `api/ai_core.py:771-831`. It returns versioned evidence blocks for `model_route`, `risk`, and `market`, including status, value, source, observed time, TTL, freshness, and reason codes. The frontend refuses malformed evidence and falls back to the existing source reads rather than fabricating a healthy state.

This slice does **not** establish live runtime readiness. It still requires frontend dependency installation in an approved environment, component test execution, authenticated browser verification, and fault-injection checks against the running service.

## 8.3 Backend testing environment and provider/risk integration

The backend test environment is now reproducible in the repository-local `.venv` using the declared CI dependency file:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-ci.txt
pytest -q tests/unit/test_ai_core_surface.py
```

The provider/risk integration is currently verified at the FastAPI test-client level. It proves that the server-owned Presence contract joins provider route state and risk headroom, and that degraded/unavailable inputs remain truthful. It does not yet prove network reachability to a live model vendor, live model completion, Redis availability, database persistence, or broker readiness.

## 8.4 Consolidated completion status

Validated in this sandbox:

- Backend CI environment installed and usable.
- Focused AI Core/provider/risk suite: 106/106 passed.
- AI Core surface suite with provider/risk degradation coverage: 64/64 passed.
- Broad non-live backend scope: 30,024 passed, 78 skipped, 240 deselected; the only observed failures were dependency-gated frontend shell-ratchet checks, subsequently cleared.
- Frontend shell-ratchet: 19/19 passed after `npm ci`.
- Frontend unit suite: 246 test files and 3,426 tests passed.
- Frontend TypeScript typecheck: passed.
- Frontend production build: passed.

Not promoted to “runtime ready” because these require external services or credentials not invoked here: live model-provider completion and fallback/circuit canary, live Redis/distributed rate-limit verification, production database restart/migration verification, authenticated browser verification, and paper-trading/broker canaries. These remain explicit gates rather than being represented as passed by source or unit tests.

## 8.1 Generated evidence artifacts

- Machine-readable matrix: `audit/reference_evidence_matrix.json`
- Human-readable matrix: `audit/REFERENCE_EVIDENCE_MATRIX.md`
- Generator: `scripts/ai_platform_evidence_report.py`
- Static reference inventory: `scripts/static_reference_audit.py`
- Machine-readable acceptance evidence: `audit/ai_acceptance_evidence.json`
- Acceptance validator: `scripts/ai_acceptance_evidence.py`

The generators are deliberately conservative. The matrix now distinguishes 43
substantive reports from 48 `static-only` reports. The acceptance validator
inventories 15 canonical AI/data/trading/readiness/provider/broker contracts;
in static mode all 15 are explicitly `unknown` for runtime state, not healthy.
It does not promote missing reports, configuration, routes, visual assets, or
native analogues into runtime capability claims.

## 8.5 R-44–R-91 deterministic static checkpoint

The approved workflow `a4f93ea3909f` stopped on 2026-10-27 with `creditNotEnough` after six child audits completed and 48 child calls failed. Rather than spending another agent budget, `scripts/static_reference_audit.py` generated explicit `static-only` reports for R-44–R-91. These reports inventory catalogue/local-record presence and checkout mentions; they do not claim upstream integration, runtime readiness, or licensing approval.

- `audit/reference-38.md`
- `audit/reference-39.md`
- `audit/reference-40.md`
- `audit/reference-41.md`
- `audit/reference-42.md`
- `audit/reference-43.md`

No workflow reducer output was produced, so audit/REFERENCE_AUDIT_38_91_SYNTHESIS.md remains intentionally absent. The matrix is now complete as an evidence inventory (43 substantive, 48 static-only, 0 missing), while the 48 static-only rows remain open for deeper source/runtime verification.

## 9. Evidence locations

- Per-reference reports: `audit/reference-01.md` through `audit/reference-91.md` (R-44–R-91 are explicitly `static-only`)
- Supplied reference index: `/home/ubuntu/upload/Pasted_content_07.txt`
- Supplied completion plan: `/home/ubuntu/upload/Pasted_content_08.txt`
- Branch: `arena/eeb9ce1b-hopefx-ai-trading`
- Commit: `08d8eb0aa592334bc9e9e7b7ba83615cdf841838`


--- END CONSOLIDATED LIVE DISCOVERY AND GAP REGISTER ---


# Consolidation Amendment — Current Mission: Promote R-44–R-91 Capabilities

## Why this amendment exists

The preceding sections preserve the original continuation handoff and the complete live discovery/gap register. They contain historical checkpoints, including earlier statements that R-44–R-91 were pending. Those historical statements must not be deleted because they explain how the work evolved. The latest truth is recorded here and overrides earlier operational assumptions when there is a conflict.

The repository now has static-only reports for R-44–R-91 and a machine-readable evidence matrix. That is **not** the same as implementing the capabilities. The next agent's primary mission is to promote the useful, product-relevant capabilities represented by R-44–R-91 into HOPEFX through governed adapters, registries, routes, permissions, evidence, UI surfaces, and tests. Do not copy entire external projects into the repository and do not claim that a native analogue is the named upstream integration.

## Latest source-of-truth checkpoint

- Repository: `/home/ubuntu/HOPEFX-AI-TRADING`
- Branch: `arena/eeb9ce1b-hopefx-ai-trading`
- Latest pushed implementation commit at the time this amendment was written: `4d5b96b8e90b2f107fa72764726b088ea8c1d4c7`
- R-01–R-43: substantive report files exist, but each status must remain bounded by its report evidence.
- R-44–R-91: 48 explicit `static-only` reports exist. They inventory the catalogue, local-record presence, and repository mentions; they do not prove implementation, upstream integration, runtime readiness, licensing approval, or device support.
- Matrix: `43 substantive`, `48 static-only`, `0 missing` report files.
- Acceptance inventory: 15 canonical contracts; static mode correctly reports all 15 runtime states as `unknown`, with zero false healthy results.
- The approved workflow `a4f93ea3909f` stopped with `creditNotEnough`; do not launch a duplicate workflow merely to recreate static reports.
- The workflow reducer file audit/REFERENCE_AUDIT_38_91_SYNTHESIS.md is absent and must not be invented.
- Existing local validation includes the prior broad backend/frontend results and the later affected implementation suite: `266 passed in 30.24s`.
- Live model-provider, Redis, production database, authenticated browser, paper-broker, and production deployment canaries remain unexecuted and must remain explicitly unverified.

## Non-negotiable mission statement for the next agent

Implement every R-44–R-91 capability that is product-relevant and safely implementable in the repository, using a governed adapter architecture. For each reference, make an explicit decision:

1. `implemented` — HOPEFX has a working adapter/capability with route, permission, evidence, tests, and the strongest available runtime proof.
2. `partial` — a meaningful local capability exists, but one or more integration/evidence gates remain open.
3. `reference-only` — the reference is documented but no implementation is justified or required.
4. `roadmap` — implementation is approved in principle but requires a future dependency, design, or owner decision.
5. `blocked` — implementation cannot proceed without an external credential, service, license, device, or owner decision.
6. `not-applicable` — the reference does not belong in this product or layer.

Never mark a reference `implemented` because a package is installed, a route exists, a mock passes, a native analogue resembles it, or a static report was generated.

## R-44–R-91 capability map and promotion targets

### Audio, media, and voice playback: R-44, R-45, R-78, R-79, R-91

- **R-44 AudioWorklet:** promote a browser audio-processing adapter only where low-latency analysis or playback is required. Define worklet lifecycle, cancellation, permission, CPU limits, fallback, and cleanup. Do not claim microphone or provider readiness from an AudioWorklet module alone.
- **R-45 HTMLMediaElement playback events:** implement a truthful playback state machine for play, pause, ended, stalled, waiting, error, interruption, and ownership transfer. Add accessibility labels and user-gesture handling.
- **R-78 WaveSurfer.js:** use only if product requirements need waveform visualization or region selection. Provide a data-source/provenance envelope, mobile fallback, reduced-motion behavior, and export/cleanup tests.
- **R-79 Audacity:** treat as a desktop/reference workflow unless a bounded import/export or preprocessing contract is explicitly needed. Do not embed Audacity. If promoted, create a job adapter around an approved file format and preserve provenance.
- **R-91 Voice playback ownership:** establish one authoritative voice-playback owner. It must handle queueing, interruption, cancellation, tab visibility, route changes, user gesture, source/provider, error state, and release of audio resources. Add a test that two surfaces cannot both own playback.

Required shared contract: `AudioCapabilityResult` with `status`, `source`, `artifact_id` or `null`, `duration_ms` or `null`, `observed_at`, `reason_code`, `permissions`, and `owner_id`. Unknown audio/device/provider values remain `null` or `unknown`.

### 3D, spatial, WebGPU, and XR: R-46, R-47, R-48, R-49, R-50, R-51, R-52, R-84

- **R-46 Three.js and R-47 React Three Fiber:** use only through a bounded frontend spatial adapter. Do not let render state become AI or trading state. Add error boundaries, disposal, performance budgets, reduced-motion behavior, keyboard fallback, and mobile fallback.
- **R-48 Babylon.js:** keep reference-only unless a concrete engine capability is required. Do not introduce two competing 3D engines without an explicit layer boundary.
- **R-49 WebGPU:** add capability detection and a WebGL/DOM fallback. Never report WebGPU as available until the browser/device probe succeeds.
- **R-50 Theatre.js:** use only for authored animation timelines. Timelines must not imply trade execution, model completion, or provider readiness.
- **R-51 WebXR Device API and R-52 Mozilla Hubs:** keep optional and isolated behind permissions and feature flags. Add explicit unsupported-device states and privacy boundaries. Do not add immersive access to the default trading workflow.
- **R-84 Khronos WebGL best practices:** convert relevant practices into performance/resource tests and documentation, not a copied runtime dependency.

Required shared contract: `SpatialCapabilityState` with `renderer`, `device_support`, `permission`, `fallback`, `reduced_motion`, `resource_budget`, `status`, `reason_code`, and `observed_at`.

### Workflow graphs, agents, coding, browser, MCP, and observability: R-53–R-64

- **R-53 React Flow:** promote a governed visual workflow editor only if the product needs user-authored workflows. Every node must have an allowlisted capability, input/output schema, timeout, cancellation, retry policy, and permission requirement.
- **R-54 LangGraph, R-55 AutoGen, R-56 CrewAI:** do not copy their full runtimes. Create a HOPEFX workflow adapter with explicit graph state, durable step records, human approval, idempotency, deadlines, refusal, and audit linkage. Select one canonical execution model rather than combining three competing orchestrators.
- **R-57 OpenHands, R-58 Browser Use, R-59 BrowserGym, R-60 SWE-agent:** keep shell, browser, and coding actions disabled by default. If promoted, expose them only as sandboxed, read-only or paper-safe jobs with tenant/operator scope, tool allowlists, network restrictions, secret redaction, cancellation, artifact provenance, and explicit approval.
- **R-61 MCP:** use the existing AI Core/MCP boundary as the canonical tool protocol. Add typed tool manifests, schema validation, capability IDs, permission checks, audit events, timeout, cancellation, and secret-free result envelopes.
- **R-62 Composio:** treat as an optional connector adapter, not a core dependency. Require connector ownership, least privilege, OAuth/token isolation, action allowlists, revocation, and tenant scoping.
- **R-63 AgentOps:** do not claim AgentOps integration from native tracing. Either implement a real bounded export adapter or mark it reference-only. Never send secrets, raw prompts, payment data, or credentials to external telemetry.
- **R-64 OpenTelemetry GenAI semantic conventions:** normalize HOPEFX spans/events for model, provider, tool, agent, workflow, approval, retry, duration, tokens, cost, and final status. Redact prompts and secrets according to policy. Keep correlation IDs consistent from request through final evidence.

Required shared contract: `GovernedExecutionEnvelope` with `execution_id`, `capability_id`, `tenant_id`, `operator_id`, `mode`, `input_schema_version`, `approval_state`, `deadline`, `idempotency_key`, `audit_event_id`, `status`, `result`, `error`, and `redacted_provenance`.

### Data visualization and diagrams: R-65–R-71

- **R-65 D3.js, R-66 Observable Plot, R-67 Apache ECharts, R-68 Plotly.js, R-69 Vega-Lite:** do not add all five as uncontrolled dependencies. Select the minimum implementation needed by the existing frontend. Build one chart adapter interface that carries values, units, source, freshness, timezone, missing values, confidence, accessibility description, and export provenance.
- **R-70 Cytoscape.js:** promote only if graph/network visualization is product-required. Keep graph data separate from execution authority and sanitize labels/HTML.
- **R-71 Mermaid:** promote as a deterministic text-to-diagram artifact path with sanitized input, size limits, accessibility text, provenance, and a fallback code block when rendering fails.

Every visualization adapter must prove that it does not turn stale, missing, or unknown market/risk values into a healthy visual. Add responsive, keyboard, reduced-motion, and export tests.

### Generative media and rendering jobs: R-72–R-77

- **R-72 ComfyUI and R-73 InvokeAI:** expose only through asynchronous, permissioned job adapters. Store job state, model/provider, prompt version, cost/budget reservation, artifact ID, content policy result, and failure reason. Do not invoke arbitrary local or remote nodes from a request handler.
- **R-74 Blender and R-75 Manim Community:** use worker/job boundaries with resource limits, deterministic inputs where possible, cancellation, output validation, license/provenance metadata, and artifact retention policy.
- **R-76 Remotion and R-77 FFmpeg:** create a safe media pipeline adapter with input validation, no shell interpolation, bounded duration/size, cancellation, output inspection, and provenance. Use the existing video/media capability only when the user-authorized product path requires it.

Required shared contract: `MediaJobEnvelope` with `job_id`, `kind`, `status`, `owner`, `input_artifacts`, `tool_version`, `model/provider`, `budget`, `created_at`, `started_at`, `finished_at`, `output_artifacts`, `failure_reason`, and `provenance`.

### Accessibility, browser, device, and product standards: R-80–R-88

- **R-80 Excalidraw:** keep reference-only unless a diagram editing surface is required; if promoted, use sanitized, versioned documents and export provenance.
- **R-81 WCAG 2.2 and R-82 WAI-ARIA APG:** convert requirements into route-level acceptance tests for keyboard navigation, focus, dialogs, live regions, labels, contrast, errors, and touch targets.
- **R-83 prefers-reduced-motion:** centralize motion preference detection and ensure spatial, audio, chart, loading, and notification animations honor it.
- **R-84 WebGL practices:** enforce disposal and performance/resource budgets in spatial surfaces.
- **R-85 Web Vitals:** define measurement routes, thresholds, device/network context, and regression storage for the production build.
- **R-86 WebKit Safari, R-87 Apple VoiceOver on iPad, and R-88 Apple HIG:** treat as device/browser acceptance gates. Add fallback states and test scripts; do not claim completion from a Chromium-only test.

Accessibility work must be implemented in the actual productive pages, not only in a demo component. Every denial, loading, error, empty, stale, and degraded state must have accessible text and focus behavior.

### Animation runtimes: R-89 and R-90

- **R-89 Rive WASM:** use only through an isolated animation adapter with WASM loading failure, reduced-motion, disposal, and fallback handling.
- **R-90 Lottie web player:** same boundary; animation state must never be treated as evidence of AI completion, trade execution, or provider health.

## Required architecture to implement

Create or extend the following repository-owned layers rather than scattering reference-specific logic through route handlers:

1. `capabilities/registry` — canonical capability IDs, reference IDs, layer, status, version, owner, permissions, dependencies, feature flag, and evidence level.
2. `capabilities/contracts` — typed result envelopes for execution, audio, spatial, visualization, and media jobs.
3. `capabilities/adapters` — one bounded adapter per promoted capability family; adapters must be replaceable and testable without live providers.
4. `capabilities/policy` — tenant/operator scope, plan/quota, approval, read-only/paper/live mode, tool allowlist, secret redaction, and refusal rules.
5. `capabilities/evidence` — status/value/unit/source/observed_at/age/TTL/reason code/correlation ID and provenance.
6. `api/ai_core` integration — expose only approved capability catalog, readiness, execution, cancellation, and evidence routes. Preserve existing authorization and route ownership.
7. Frontend AI Hub integration — show capability status and controls truthfully, with accessible loading/error/denied/unsupported states.
8. Persistence/job lifecycle — store execution and artifact metadata durably where the capability requires it; do not use an in-memory success flag as production evidence.

Before adding new top-level packages, inspect existing modules and extend the closest established boundary. Avoid duplicate registries, duplicate execution envelopes, or competing playback owners.

## Required subagent/workstream plan

Use subagents when available, with one bounded responsibility per workstream and separate output files or clearly separated changes. Do not let subagents make live external changes. The parent agent remains responsible for synthesis, conflict resolution, tests, commits, and the live register.

Suggested workstreams:

- **Workstream A — Capability registry and contracts:** inventory existing AI Core/tool/job/policy types; design IDs and schemas for all R-44–R-91; implement registry and contract tests.
- **Workstream B — MCP, execution governance, and OpenTelemetry:** inspect current MCP/tool permission/audit/telemetry surfaces; implement missing typed manifests, execution envelopes, correlation, redaction, refusal, and evidence wiring.
- **Workstream C — Workflow/agent adapters:** evaluate React Flow/LangGraph/AutoGen/CrewAI/OpenHands/Browser Use/BrowserGym/SWE-agent references; implement one governed workflow adapter and mark non-selected runtimes explicitly reference-only or roadmap.
- **Workstream D — Audio/voice/playback:** implement and test the single playback owner, AudioWorklet/media state boundaries, waveform/audio fallback, interruption, permissions, and ownership.
- **Workstream E — Visualization/3D/spatial:** implement one chart adapter and one optional spatial adapter with source/freshness metadata, reduced-motion, accessibility, performance budgets, and fallback.
- **Workstream F — Media job adapters:** design safe asynchronous adapters for media/rendering tools; implement only the repository-relevant paths with artifact provenance and resource limits.
- **Workstream G — Accessibility/device acceptance:** audit productive routes against WCAG/ARIA/reduced-motion/Web Vitals and define Safari/iPad/VoiceOver/WebGL/WebGPU/WebXR test evidence without falsely claiming device completion.
- **Workstream H — Runtime/readiness/persistence:** strengthen auth lifecycle, database/schema lifecycle, Redis/rate-limit fixture, job persistence, and the acceptance validator. Keep external canaries blocked until services exist.

Each subagent must return: files changed, contracts added, tests run, exact results, unresolved blockers, reference IDs affected, and whether the result is static, test-verified, runtime-verified, or production-verified. The parent agent must reject any result that silently upgrades evidence or copies an upstream project without a bounded product need.

If subagents cannot be used because of credit limits, execute the same workstreams sequentially with deterministic local inspection and record that limitation. Do not create fake subagent reports.

## Promotion acceptance gate for every reference

A reference can be promoted from static-only only when the following checklist is complete for the selected scope:

- [ ] Product requirement explicitly names the capability.
- [ ] Exact reference/local record and authoritative source are identified.
- [ ] License, trademark, credential, and data-boundary concerns are recorded.
- [ ] Capability ID and registry entry exist.
- [ ] Adapter/contract exists at the correct platform layer.
- [ ] Feature flag and safe default exist.
- [ ] Authentication, authorization, tenant/operator scope, and plan/quota are enforced.
- [ ] Read-only/paper-safe/live mode is explicit.
- [ ] Unknown, unavailable, stale, denied, loading, error, and unsupported states are represented.
- [ ] Result envelope includes provenance, correlation, source, observed time, and reason code.
- [ ] Cancellation, deadline, idempotency, retry, and failure behavior are defined.
- [ ] Secrets and sensitive prompts/results are redacted.
- [ ] Focused unit/contract tests pass.
- [ ] Integration tests pass where local services are available.
- [ ] Browser/device tests pass where the capability requires them.
- [ ] Runtime provider/service canary passes, or the item remains blocked/unverified.
- [ ] Live register and reference report are updated with exact evidence.

## Required implementation order

1. Stabilize the capability registry, contracts, policy, evidence, and execution envelope.
2. Promote R-61 MCP and R-64 OpenTelemetry foundations; treat R-62 Composio and R-63 AgentOps as optional governed adapters.
3. Promote one canonical workflow/agent execution path from R-53–R-60; keep competing runtimes reference-only until a product decision exists.
4. Promote visualization and Mermaid from R-65–R-71 with truthful data/freshness/accessibility envelopes.
5. Promote audio/playback ownership from R-44–R-45 and R-78–R-91.
6. Promote optional media job adapters from R-72–R-77.
7. Promote optional 3D/spatial/XR surfaces from R-46–R-52 and R-84.
8. Complete accessibility/browser/device acceptance from R-80–R-88.
9. Run staging acceptance, model/provider, agent, database, Redis, browser, and paper-broker canaries only when safe services and credentials are available.
10. Update all evidence and push bounded commits to the arena branch.

## Required commands for this mission

At the beginning of every slice:

```bash
cd /home/ubuntu/HOPEFX-AI-TRADING
git branch --show-current
git status --short
git log -1 --oneline
sed -n '1,260p' CONTINUATION_HANDOFF_PROMPT.md
sed -n '1,260p' audit/AI_PLATFORM_DISCOVERY_AND_GAP_REGISTER.md
```

After each slice:

```bash
. .venv/bin/activate
python -m py_compile <changed-python-files>
pytest -q <focused-tests>
git diff --check
python scripts/ai_acceptance_evidence.py --repo .
python scripts/ai_platform_evidence_report.py --repo .
git status --short
```

For frontend changes:

```bash
cd frontend
npm test
npm run typecheck
npm run build
```

For reference inventory refresh:

```bash
python scripts/static_reference_audit.py \
  --repo . --catalogue /home/ubuntu/upload/Pasted_content_07.txt \
  --start 44 --end 91 --overwrite
python scripts/ai_platform_evidence_report.py --repo .
```

## Final delivery required from the next agent

The next agent must finish with one complete report containing:

1. Exact branch and commit.
2. Exact files changed, grouped into implementation, tests, reports, generated artifacts, and environment-only changes.
3. Every R-44–R-91 disposition and the capability promoted, rejected, deferred, or blocked.
4. Every adapter, registry, route, permission, evidence, UI, persistence, and job lifecycle change.
5. Exact tests passed, skipped, blocked, or failed, with reasons.
6. Exact runtime/provider/browser/database/Redis/broker canaries executed or not executed.
7. Current acceptance-validator JSON summary.
8. Current matrix counts: substantive, static-only, and missing reports.
9. Remaining owner decisions and external-service blockers.
10. Exact live-register and handoff updates.
11. Verification classification for each promoted capability: static-only, test-verified, runtime-verified, or production-verified.

The final report must never say that all R-44–R-91 capabilities are implemented unless every promoted capability has passed its applicable gates. The honest outcome may contain many `partial`, `roadmap`, `blocked`, or `reference-only` references. That is correct if the evidence supports it.

--- END CURRENT CAPABILITY-PROMOTION MISSION ---
