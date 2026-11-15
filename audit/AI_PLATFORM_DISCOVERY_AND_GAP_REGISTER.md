# HOPEFX AI Platform — Live Discovery, Missing Work, and Gap Register

**Document status:** Live working document — update after every audit, validation run, and implementation checkpoint.

**Created:** 2026-10-26
**Repository:** `HACKLOVE340/HOPEFX-AI-TRADING`
**Branch:** `arena/eeb9ce1b-hopefx-ai-trading`
**Verified code commit:** `3a42a80` (strict static-audit script typing; pushed to the active branch)
**Audit inputs:** uploaded files are absent in this sandbox; `docs/ai/research/REFERENCE_REGISTER_91.md` is used only as the tracked title/status index, not as a replacement for the missing research records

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
| Source branch | Active `arena/eeb9ce1b-hopefx-ai-trading`; validated continuation changes pushed to origin on 2026-10-31 |
| Commit | `3a42a80` adds strict static-audit script coverage alongside capability/graph and security gates; retains security scanner, test-index, vault/Redis, scoped-mypy, risk, acceleration, and tracing fixes; pushed to `origin/arena/eeb9ce1b-hopefx-ai-trading` |
| Local code changes | Existing Presence/risk/ensemble and issue repairs are preserved; this continuation adds page-wide voice playback ownership, a reproducible reference-matrix catalogue fallback, a scoped mypy-configuration correction, targeted CI-strict typing fixes, and current evidence records |
| Reference audit | Reports R-01 through R-91 exist. R-44 through R-91 are explicitly `static-only`; they are not capability implementations or runtime/upstream proof |
| Synthesis matrix | The deterministic R-01–R-91 matrix has 43 substantive reports, 48 static-only reports, and 0 missing report files; the workflow-specific R-38–R-91 synthesis was not generated because the workflow stopped before the reducer |
| Runtime verification | No provider, broker, live model, browser canary, or paper-trading canary has been claimed or executed |
| Test execution | Frontend 257/3,507 passes; dashboard and mobile builds/tests pass. Broad non-live Python: 31,359 passed, 116 skipped, 239 deselected, 2 failures (one known skill-ledger drift; one subprocess timeout later cleared in isolation). Follow-up strict-slice typing gates pass; repository-wide mypy remains failing at 3,657 diagnostics / 623 files / 824 test-path diagnostics. Runtime/provider/browser/broker canaries remain unexecuted |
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
| 2026-10-28 16:19 +01:00 | Unified the complete continuation handoff with this live register. Added the explicit R-44–R-91 capability-promotion mission: registry, contracts, governed adapters, permissions, evidence, persistence, UI truth states, subagent workstreams, and per-reference acceptance gates. The static-only inventory is not being promoted as implementation; the next agent must implement product-relevant capabilities through bounded adapters and preserve all runtime blockers. |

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
- Uploaded reference index and completion plan were not present in this sandbox; the tracked measured register is used only as a local title/status index, not as a substitute for the missing research records.
- Branch: `arena/eeb9ce1b-hopefx-ai-trading`
- Verified code commit: `4211007`; latest local documentation/artifact checkpoint is recorded below.

## 10. Continuation checkpoint — 2026-10-31

### R-44–R-91 product applicability

- Reviewed the 48 generated `static-only` reports against the tracked measured register, current product surfaces/dependencies, and available tests. Per-reference reports were not overwritten; the missing indexed research records remain missing and the stopped workflow `a4f93ea3909f` was not relaunched.
- Recorded individual local adoption decisions and explicit gates in `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md`. This is a local product-applicability review, not an upstream, license, runtime, or production audit.
- R-45 media events, R-46/R-47 local Three.js surfaces, R-61 local read-only MCP boundary, and existing accessibility-related code are partial native capabilities, not named upstream integrations. R-91 voice playback ownership is now partial and test/component verified; see `audit/R91_VOICE_PLAYBACK_OWNERSHIP.md`. The generated R-91 reference report remains `static-only` and its upstream status remains `reference-only`.
- Matrix inventory remains **91 total / 43 substantive reports / 48 static-only reports / 0 missing**. The 48 static-only rows are not promoted by the local decision record.

### Validation and remaining blockers

- Frontend: **257 test files / 3,507 tests passed** after the voice-ownership implementation; TypeScript typecheck and production build passed. The focused voice ownership / `useVoice` / governed-panel selection passed **38/38**; final unsupported-browser status assertions passed in the panel file (**20/20**). ESLint passed on the changed TypeScript files. Existing non-fatal Vite config, chunk-size, ineffective dynamic-import, canvas/jsdom, and query-fixture warnings remain.
- Dashboard: production build passed (1,944 modules). Mobile app: TypeScript typecheck and Jest passed (**7 suites / 30 tests**). Dashboard build output was restored for tracked bundles; its newly hashed output assets remain untracked and are excluded from source commits.
- Broad non-live Python run: **31,359 passed, 116 skipped, 239 deselected, 2 failed** in 41m22s. The known failure is the strategy-skill ledger correctly voiding nine changed strategy source hashes; remeasurement is blocked by malformed OHLC data and no valid approved OOS source. The correction-register subprocess exceeded its 120-second timeout in this loaded broad run; isolated `tests/unit/test_correction_register_gate.py` subsequently passed **25/25** in 187s. Do not claim the broad suite is entirely green.
- Fresh repository-wide Python 3.11 / mypy 2.4.1 scan (`mypy . --show-error-codes --no-error-summary --no-incremental`) remains nonzero: **55,270 diagnostics across 1,987 files**, including **47,264 test-path diagnostics**. No blanket ignores or type-gate weakening was introduced; bounded strict slices recorded earlier still pass.
- The static acceptance validator inventories **15 contracts: 0 pass, 15 unknown** without a runtime base URL. No provider, authenticated browser/device, Safari/iPad/VoiceOver, WebGPU/WebXR, database, Redis, paper-broker, live-broker, or production canary was run. Unknown remains unknown.
- GitHub still lists 14 open issues. #387/#323/#327/#329 source repairs are present on this branch pending integration; #324 repository-wide mypy acceptance remains open; the nine scheduled retrain alerts remain owner/billing/workflow blocked. No Actions workflow was triggered and no PR was created.

The pre-sync safety snapshot remains `stash@{0}` and must be retained. The branch is still `arena/eeb9ce1b-hopefx-ai-trading`; do not delete branches or alter the stopped workflow.


## 11. Generator and branch checkpoint — 2026-10-31

- Fixed the reference-matrix generator's clean-checkout input failure: it still prefers the uploaded catalogue when present, and otherwise parses the primary unique R-01–R-91 table in the tracked measured register. Repeated IDs in its later rights table are excluded; malformed/empty catalogues now fail loudly. The regression file `tests/unit/test_ai_platform_evidence_report.py` passed **5/5**, the generator/test strict mypy slice passed, and `py_compile` passed.
- Regenerated the tracked matrix using the generator's default catalogue resolution: **91 total / 43 substantive / 48 static-only / 0 missing**. Regenerated `audit/ai_acceptance_evidence.json`: **15 unknown / 0 pass** with no runtime base URL. Both JSON artifacts parse.
- The earlier mypy 2.4.1 experiment reported **55,270 diagnostics / 1,987 files / 47,264 test-path diagnostics**. It is superseded for current issue status by the project-supported mypy 1.20.2 run recorded in section 12; neither run passes the repository-wide gate.
- Validated source commits on the required branch: `0326612` (voice owner), `28e4024` (default tracked catalogue and tests), and `4211007` (narrow evidence rows for mypy), followed by the audit/evidence and push-status snapshots. All continuation commits are pushed to `origin/arena/eeb9ce1b-hopefx-ai-trading`. No PR was created.
- New decision/evidence records: `audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md` and `audit/R91_VOICE_PLAYBACK_OWNERSHIP.md`. The generated R-44–R-91 static reports and intentionally absent synthesis file were not edited or recreated.
- Dashboard build's two newly hashed `dashboard/dist/assets/` files are local untracked validation outputs and are excluded from source commits. The safety stash `stash@{0}` remains intact.

## 12. Project-supported mypy recheck — 2026-10-31

- Rechecked #324 with Python **3.11.2** and mypy **1.20.2**, satisfying `requirements-dev.txt` (`mypy>=1.14.0,<2.0.0`). The isolated environment had the 250 hash-locked CI distributions plus the declared type stubs; `hdwallet` and `ed25519-blake2b` were excluded because the latter cannot build without unavailable `Python.h`.
- Command: `mypy . --show-error-codes --no-error-summary --no-incremental`. It completes analysis but exits nonzero with **55,296 diagnostics across 1,988 files**, including **47,258 test-path diagnostics**. The leading classes are untyped definitions/calls, missing generic arguments, and real type/contract mismatches. This is not an accepted global gate.
- The two original issue triggers no longer reproduce: Python 3.11 is the configured mypy target; the Redis fixture contains no bare `type: ignore`; and the full scan reports no NumPy Python-3.12 syntax/parser failure. `tests/unit/test_redis_tick_writer.py` passed **35/35**. There are no direct diagnostics for that test file in the repository-wide log, but invoking mypy on it still finds errors in its imported project graph, so it is not a clean isolated mypy pass.
- No `ignore_errors`, broad exclusion, blanket ignore, or relaxed project-module gate was introduced to mask the remaining debt. Issue #324 remains open until the repository-wide diagnostics are genuinely resolved.

## 13. Scoped mypy configuration and CI strict-slice follow-up — 2026-10-31

- Diagnosed that `strict = true` inside the `risk.analytics` / `risk.advanced_analytics` per-module mypy override leaked strict flags into global defaults under supported mypy 1.20.2. Replaced the shortcut with the explicit per-module strict options while retaining the existing untyped-decorator exception. Added `tests/unit/test_mypy_strict_override_is_scoped.py`; its two checks pass, including a standalone untyped-function probe proving default modules are not made strict.
- The exact risk-analytics strict gate passes, and the expanded CI strict slice now passes with **zero diagnostics**. It includes the current data-feed, orchestration, data-layer, core, charting, strategy, broker, disaster-recovery, and strict test targets. CI's typing install now includes `types-aiofiles`; the same package is declared in `requirements-dev.txt`.
- Fixed five discovered strict-slice issues without blanket ignores: a typed Series start for weighted portfolio returns; typed lazy MacroStore access and position-safe macro overlay updates; the MTF store now receives its required timestamped OHLCV `Series`; authorized-scan tick data is converted from DataFrame columns to row mappings; and optional `aiofiles` import state is explicitly typed. Regression tests cover the MTF bar and scan-record contracts.
- Focused Python verification passed **334/334** across the risk-engine, signal-engine, router-registry, disaster-recovery, and signal-engine status/function/market-data suites. The scoped-config regression test passed **2/2**. Ruff and `git diff --check` passed.
- Fresh supported global scan: Python **3.11.2**, mypy **1.20.2**, CI dependency set plus declared stubs; `mypy . --show-error-codes --no-error-summary --no-incremental` exits **1** with **3,750 diagnostics / 658 files / 824 test-path diagnostics**. This is **51,546 fewer diagnostics (~93.2% lower)** than the pre-scope 55,296-error scan, primarily because strictness is now properly scoped; remaining source/test debt is real and is not suppressed. Issue #324 remains open, and no global mypy acceptance is claimed.
- No hosted workflow, PR, runtime/provider call, broker canary, or live trade was initiated. The full global gate remains blocked; the focused strict CI gates and tests are the extent of this validation.

## 14. Risk and utility follow-up — 2026-10-31

- Cleared the remaining direct diagnostics in the `risk/` package in the supported full scan (risk-related files now contribute **zero** global-scan errors). Replaced the circuit breaker's unavailable `redis.Redis` export with a narrow injected-client protocol, removed a stale Sentry ignore, and made missing symbols refuse before correlation checks. FIA self-trade validation now blocks malformed incoming/resting prices and sides; master validation refuses missing symbols rather than indexing intraday positions with `None`.
- Corrected risk propagation to update `RiskConfig.max_position_size_pct`, the canonical field consumed by sizing, instead of mutating the construction-only percent alias and inventing an unused `max_portfolio_risk` attribute. Removed an invalid `deque.pop(0)` after confirming the history deque already enforces `maxlen=200`. A halted factor-scaling path now returns a valid zero-quantity, zero-risk result with the approval token cleared and reason set to `halted`.
- Corrected utility/security issues exposed by typing: `SecurityAuditor.get_events()` now filters a list copy so unfiltered calls are sliceable; disabled audit logging's `None` result is represented in its return type; audit log parent directories are created directly; optional regex groups are handled safely. Config fallback, component status mapping, durable telemetry timestamp, optional module imports, and structured-log context annotations were tightened. Removed stale, narrowly scoped type-ignore comments rather than masking errors.
- Verification: a combined supported mypy check on the changed source modules passed; the focused regression batches passed (risk/FIA/utilities: **194**, circuit breakers: **148**, orchestrator/manager: **98**, position sizing: **182**, security/component status: **34**, telemetry/log context: **25**, durable telemetry: **1**; some batches overlap). Ruff and `git diff --check` passed.
- Fresh full scan after this batch: mypy **1.20.2**, Python 3.11.2; exit **1**, **3,714 diagnostics / 643 files / 824 test-path diagnostics**. This is 36 fewer than the prior 3,750 scan; it remains far from global acceptance. No broad ignores/exclusions were added. The CI strict slices remain as last verified green; no hosted workflow was run.

## 15. Optional acceleration and tracing typing — 2026-10-31

- Removed the stale optional-torch inheritance ignore by using the existing runtime/type-checking base abstraction for `QuantizedTransformer`; its static contract includes the module methods used by inference while preserving the same runtime base (`nn.Module` when torch is available, the fail-closed placeholder otherwise).
- Removed an obsolete Jaeger import ignore and typed the OpenTelemetry sampler through the shared `Sampler` base so both configured sampler implementations are accepted.
- The three changed modules pass focused mypy, Ruff, and diff checks. Acceleration plus tracing regression suites passed **84/84** before the final type-only stub completion; that completion does not change runtime behavior.
- The fresh full scan is still nonzero: **3,711 diagnostics / 640 files / 824 test-path diagnostics**. It clears the three direct diagnostics in these files; no global acceptance is claimed and hosted CI remains untriggered.

## 16. Authorized-scan approval typing and strict CI gate — 2026-10-31

- Added a concrete `ApprovalRecord` mapping contract throughout the one-shot scan approval state machine; typed the external revoke result at its store boundary. `consume()` now explicitly rejects a missing record before mutation, avoiding reliance on a boolean result from `usability()` to narrow an optional value. Added a regression proving a missing approval is refused without persistence.
- Added `security/authorized_scan/approvals.py` to CI's strict mypy gates with the same strict, missing-import, and silent-transitive-import settings used by the other targeted slices.
- The exact new strict mypy command passed; `tests/unit/test_authorized_scan.py` passed **39/39**; Ruff and workflow YAML parsing passed.
- Fresh repository-wide scan: **3,706 diagnostics / 639 files / 824 test-path diagnostics**, exit 1. Five direct approval-module diagnostics were removed; global #324 remains open and no whole-repository acceptance is claimed. Hosted CI was not triggered.

## 17. Authorized-scan runner and anomaly typing — 2026-10-31

- The scan runner now explicitly refuses a missing approval before reading its fields or creating a run record; regression coverage confirms no run is persisted. Anomaly provider/section contracts now use concrete mapping types, preserve the explicit unmeasured state when no symbols are requested, and avoid untyped closure lambdas. Variance is explicitly materialized as a float before square root.
- Expanded the CI strict mypy gate to cover approval handling, scan runner, and anomaly detection together. The exact strict command passes with zero diagnostics.
- Related suites: authorized scan plus anomaly detector **56/56**; Ruff, workflow YAML parsing, and diff checks pass.
- Latest full scan: **3,697 diagnostics / 637 files / 824 test-path diagnostics**, exit 1. This removes the runner and anomaly-module diagnostics but does not achieve repository-wide typing acceptance. Issue #324 remains open; hosted CI was not triggered.

## 18. Async static-analyzer visitor and strict security gate — 2026-10-31

- Replaced the `visit_AsyncFunctionDef = visit_FunctionDef` alias with a separately typed `ast.AsyncFunctionDef` visitor method, preserving the same empty-body/default-argument checks and recursive traversal while matching `ast.NodeVisitor`'s method contract.
- Added `security/code_analyzer.py` to the strict CI mypy command alongside authorized-scan controls. The exact four-module strict command passes. Analyzer-focused suites passed **68/68**; Ruff and workflow YAML parsing passed.
- Latest full scan: **3,696 diagnostics / 636 files / 824 test-path diagnostics**, exit 1. One direct production diagnostic was removed. Global typing remains incomplete; issue #324 remains open and hosted CI was not triggered.

## 19. Vault key lifecycle and stale security typing — 2026-10-31

- `HSMVault.initialize()` now derives into a local immutable `bytes` value and converts to a mutable `bytearray` only after successful validation, preserving secure erasure. Random master-key persistence now receives the candidate key explicitly rather than depending on partially initialized instance state. Missing YubiKey slot is refused with a clear `RuntimeError`; `_get_kek()` refuses use after key erasure. `KeyManager` now guarantees a non-empty string fallback for the key-store path.
- Removed mypy ignores in optional YARA/ClamAV/AWS/Azure imports and global-fortress imports where current stubs expose the names. No provider calls were made.
- Validation: vault/key-manager/security regression selection passed **94 tests, 1 skipped**; focused mypy, Ruff, and diff checks passed. The 57 collected tests included 57 passed before adding unrelated optional providers; the combined run reported 94 passed / 1 skipped.
- Latest full scan: **3,680 diagnostics / 632 files / 824 test-path diagnostics**, exit 1. Issue #324 remains open; no global typing acceptance or hosted CI run is claimed.

## 20. Synchronous test-scanner Redis and cache validation — 2026-10-31

- Corrected five synchronous test-index/run-history helpers to call `get_sync_redis_client()` rather than the async factory, which returns a coroutine and made the Redis branches unusable. Added an injected fake Redis regression for cache reads/writes, run statistics, and history; no real Redis connection was attempted.
- Added `_decode_index()` to accept cached JSON only when the root is an object, so malformed or wrong-shaped cache data falls back to disk/full scan rather than being trusted as an index. Added the test-index module to the strict security typing command; the exact five-module command passes.
- Validation: related scan/anomaly regression batch passed **57/57**; Ruff and CI YAML parsing passed. Diagnostics and surrounding compatibility tests passed **63/63** in the prior focused batch.
- Latest full scan: **3,670 diagnostics / 629 files / 824 test-path diagnostics**, exit 1. The full count is unchanged from the preceding run; #324 remains open and no whole-repository typing acceptance or hosted CI is claimed.

## 21. Historical-secret scanner typing and branding cleanup — 2026-10-31

- Typed the Git-history secret scanner's path/hit collections and renamed a bytes line buffer to avoid accidental str/bytes variable reuse. Added the history scanner to the strict CI security mypy set. The script itself was deliberately **not executed**: an unfiltered history scan may print real credential context, and no such output should be emitted in this remediation run.
- Removed one obsolete `type: ignore` from `BrandTheme.from_dict()` after current mypy confirmed the dataclass field access is typed. The focused theme tests passed **5/5**.
- Six-file strict security mypy, Ruff, workflow YAML parsing, and diff checks passed. Latest full scan: **3,665 diagnostics / 627 files / 824 test-path diagnostics**, exit 1. Repository-wide typing remains unresolved; #324 remains open; hosted CI was not triggered.

## 22. Capability registry and no-code graph typing — 2026-10-31

- Declared the shared no-code node taxonomy as `dict[str, list[dict[str, Any]]]`, matching its actual nested contract and allowing `_index_types()` to key on node ids rather than treating each node as a string sequence.
- Typed capability construction with its exact layer/state literals, removed a now-unnecessary argument ignore, and removed an inaccurate `Final` declaration from the registry binding that is deliberately replaced with consumer evidence during module construction. The registry remains a tuple.
- Added strict CI coverage for `ai/hub/capabilities.py` and `nocode/graph_validation.py`. The exact strict command passed; graph-validation, capability-consumer, and orchestration suites passed **205/205**; Ruff, YAML parsing, and diff checks passed.
- Latest repository scan: **3,660 diagnostics / 625 files / 824 test-path diagnostics**, exit 1. Global acceptance is still blocked; #324 remains open; no hosted CI was triggered.

## 23. Static audit script strict typing — 2026-10-31

- The frontend route-walk script now uses distinct names for regex match objects and route component names, with `Route`/`PageRow` TypedDict contracts preserving its inspection output. The reference-audit catalogue uses a `CatalogueItem` TypedDict so parsed numbers are typed integers rather than unchecked objects.
- Added both scripts to a dedicated strict mypy CI command. The exact command, Ruff, workflow YAML parse, and diff checks passed. These static audit scripts were not run as part of this type-only change.
- Latest full scan: **3,657 diagnostics / 623 files / 824 test-path diagnostics**, exit 1. The diagnostic count remains far from acceptance; #324 remains open and hosted CI was not triggered.

## 24. Open-issue disposition and local acceptance evidence — 2026-10-31

| Issue | Local evidence | Remaining acceptance / disposition |
|---|---|---|
| #323 frontend build token scan | `npm run build` passes (includes `tsc --noEmit` and production Vite build); full Vitest passes **257 files / 3,507 tests**; built `static/**/*.css` contains no `var(${token})` | Fix is validated locally on this branch; leave GitHub issue open until the branch is integrated. Vite emitted non-fatal config/chunk warnings. |
| #387 Replay empty-state/failures | Dedicated Replay empty-state/failure suite passes **7/7**; `pages_enterprise_new.test.tsx` ReplayPage selection passes **13** (16 unrelated cases skipped); the full frontend suite and production build also pass. Existing page shows retry state, form-accessible create failures, and contextual step/run/delete errors. | No real browser/backend/API canary was run; mocked frontend tests are not live integration proof. Leave open pending that evidence and integration. |
| #327 / #329 order-control exceptions | Current executor, router, and OMS already fail closed on authorization/human-approval control exceptions. Focused trade-executor/router/OMS tests pass **94/94**, including no broker call and no order-state transition. | Behavior exists in the working branch; leave the issues open until branch integration and owner review. No live broker calls. |
| #324 repository mypy | Typed SQLAlchemy declarative base/custom enum fields and removed direct diagnostics from `database/models.py`, `database/user_models.py`, and `database/encryption.py`; typed async pool selection/stats and its invalidation event. Focused database-source mypy is clean. Fresh supported full scan exits 1 at **3,536 diagnostics / 622 files / 821 test-path diagnostics** (down 121 from the 3,657 starting point). Database/schema plus retrain-contract tests passed **225/10 skipped** and related database/approval/UI-contract tests passed **246/1 skipped**; async-pool selection passed **25/25**. Ruff and diff checks pass. | Not complete. Repository-wide typing acceptance remains a hard blocker; no broad ignore, blanket exclusion, or relaxed gate. Hosted CI was not triggered. |
| #183, #184, #185, #186, #270, #275, #295, #319, #343 ML retrains | Read-only Actions metadata shows failures in either the full walk-forward retrain step (#270/#275/#295/#319/#343) or model-integrity verification (#183/#184/#185/#186). The dated logs could not be retrieved: one Actions logs endpoint returned EOF and another returned HTTP 410. The local retrain workflow/data-source/OOS/integrity/registry contract tests passed **86/86**; no provider or workflow was executed. | Not safely actionable without the original error output, required historical market data/provider access, and a credit-authorized retrain. No training workflow was rerun; no model artifact was changed or promoted; production model readiness is not claimed. |

All 14 open issues were enumerated and their available body/run metadata inspected. No issue was closed, no PR created, and no billed/runner-consuming workflow or live provider/broker call was initiated. These are branch-local findings, not claims that the default branch or production has been repaired.

## 25. Paper execution quote provenance and finite risk sizing — 2026-11-06

- Rebased the continuation on the latest `arena/eeb9ce1b-hopefx-ai-trading` tip `ff6813fe901a34c747ae5a5a59039d945f09292a` after the prior sandbox reset; current changes were replayed onto this branch without reverting its newer upstream work.
- Removed the autonomous paper runner's promotion of broker seed/reference prices into synthetic ticks. Without a fresh OANDA observation the runner idles; OANDA quotes must include a timezone-aware provider timestamp, positive finite bid/ask, valid spread ordering, and must pass the configured `PAPER_PRICE_STALE_SECONDS` limit.
- Preserved the provider timestamp and source through tick, signal, and order-request dispatch. The paper FIXRouter now refuses mid-only, invalid, untrusted-source, future, or stale quote evidence; it submits the observation through the broker's timestamp-aware `observe_tick` contract rather than refreshing price freshness at dispatch. Added fail-closed rejection for `NaN` and infinite risk-manager quantities.
- Validation on the current branch: focused paper-runner, FIXRouter, risk-gate, quote-recovery, acceptance-validator and matrix-generator tests passed **117/117** (`pytest --noconftest`, isolated hash-locked CI environment); changed Python modules passed `py_compile`; staged diff passed `git diff --check`. No OANDA provider, Redis/DB service, broker, or live/paper execution was contacted by validation.
- Acceptance remains bounded: this local test batch does not prove provider or production readiness. The prior broad gates remain as recorded above (including unresolved repository-wide mypy, runtime/provider/browser canaries, model-retrain evidence, and other open issues). No claim is made that the overall platform is complete.

## 26. §25 contract ported to `arena/d4139f7a-hopefx-ai-trading` — 2026-11-06

- The paper-execution quote-provenance contract of §25 now also holds on the `arena/d4139f7a` working line, implemented against that branch's own shape: `OandaPricePoll.fetch` requires and returns OANDA's provider timestamp (`_parse_provider_time`; naive/absent → no quote); the runner's `_offline_tick` seed-table promotion is deleted and a quoteless runner idles; the published tick carries the provider time (receive time kept separately as `received_at`); the order request carries `bid`/`ask`/`quote_ts`/`quote_source`; the paper FIXRouter validates the evidence (finite, positive, ordered spread, trusted source, not future, not stale), refuses fail-closed via `PaperQuoteRefused` without halting the router, and prices fills only through the broker's timestamp-aware `observe_tick` gate — `update_market_price` self-pricing removed from the order path; `RiskManager.size_order` refuses non-finite equity/tick/quantity (`nan <= 0` no longer waves through to an approval token).
- Verification on that branch: paper/quote/FIXRouter/acceptance/matrix/risk-sizing selection **1,082 passed, 10 skipped**; ruff clean; the tests that pinned the old behavior (offline tick, mid-only fills) were re-pointed at the new contract, not deleted.

## 27. P0 OMS and financial-safety repair — 2026-11-14

**Branch:** `arena/baccd4c0-hopefx-ai-trading`, commit `79113c4`.

| Defect | Root cause | Fix | Tests |
|---|---|---|---|
| P0-A: Broker failure as empty account | 11 broker connectors returned `[]` on disconnect/request failure, indistinguishable from a genuinely flat account. `PositionManager._reconcile_with_broker` dropped every persisted position as "closed while down." | Added `BrokerUnavailableError(RuntimeError)` to `brokers/base.py`. Updated `get_positions()`/`get_open_positions()` across 11 connectors (OANDA x3, IBKR x3, Alpaca, MT5 x2, InteractiveBrokers, CMEComex) to raise on disconnect/exception; `[]` only on confirmed empty. | 11 test files updated to assert `BrokerUnavailableError`. 593 OMS/broker tests pass. |
| P0-B: Broker-only position adoption | Already handled — `_parse_broker_position()` requires positive finite side/quantity/entry_price; unadopted positions recorded with CRITICAL log. | No change needed. | Verified. |
| P0-C: REST bypasses durable journal | `api/trading.py::place_order()` submitted through broker adapter directly, bypassing `TradeExecutor._journal_intent()` (S7-02). A crash between broker ack and position tracking left untracked live orders. | Added `_journal_write_order_intent()` helper mirroring the executor's write-ahead pattern. REST order route now journals intent before broker submission. | 593 OMS/broker tests pass. |
| P0-D: Idempotency degradation | `core/idempotency.py` fell back to per-worker in-process store when Redis unavailable. Multi-worker deployments could each admit one copy of the same order. | Added `redis_available()` helper. `place_order()` fails closed with 503 for live brokers when durable store unavailable. Paper trading still works with fallback. | Idempotency tests pass. |
| Partial-fill lifecycle | REST `_record_fill()` returned fill result without recording position in `PositionManager`. Partial fills left live, untracked positions. Metrics always labeled "filled" even for partial. | REST path now records fill in `position_manager.add_position()` with actual filled quantity. Partial-fill remainder surfaced with CRITICAL log. Metrics distinguish "partial" from "filled". | OMS tests pass. |
| Wallet internal transfer ref collisions | `transfer_between_wallets()` used static reference strings (`"Transfer to {to_wallet}"`, etc.) — multiple transfers between same wallet types collided. | Each transfer now generates unique `transfer-{uuid4}` reference ID; all three legs (debit, credit, rollback) carry the same ID. | Wallet ledger tests pass. |
| AML-UNREACHED | Affiliate commission withdrawal path (`monetization/affiliate.py::request_withdrawal`) bypassed AML gate entirely. | Added AML screening with fail-closed error handling before settlement. | Affiliation tests pass. |
| OANDA get_order failure-as-None | `OANDAConnector.get_order()` and `OandaBroker.get_order()` returned `None` on disconnect/exception, indistinguishable from "order not found." | Both now raise `BrokerUnavailableError` on disconnect/HTTP failure; `None` only on confirmed 404. | OANDA broker tests pass. |
| ML model OOS 0.573 vs 0.600 threshold | `ml/__init__.py` logged a warning but activated the model anyway when OOS accuracy was below 0.60. A 0.573-OOS model would serve live signals with no gate. | Model activation now fails closed: `_macro_xgb` set to `None`, `_model_version` set to `"none"`, ERROR logged. | ML model tests pass. |
| SELL gate (S-81) | Already fixed 2026-10-06 — short conviction computed as `1 - P(up)`, thresholds symmetric. | No change needed. | Verified. |
| MonteCarloRiskEngine copula (A8) | Already resolved — `add_asset()` refits copula on recorded return history. | No change needed. | Verified. |
| CI runner allocation | GitHub-hosted runners never start (`runner_id: 0`). Self-hosted workflow (`gates-self-hosted.yml`) configured with `hopefx` label; runbook exists at `docs/runbooks/ci-self-hosted-runner.md`. Requires operator to register a runner machine — operational, not code. | Workflow already configured; runbook present. | N/A (operational). |

**Verification:** 593 OMS/broker/idempotency tests pass; 667 broader broker/position/execution tests pass. Ruff clean on all modified files. Mypy clean on all modified files (14 pre-existing errors in unrelated sklearn/simplefix files). No live trading enabled; all release gates remain NO-GO pending infrastructure runtime proof.
