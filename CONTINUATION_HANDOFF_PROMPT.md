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
