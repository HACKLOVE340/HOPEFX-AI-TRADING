# HOPEFX platform operationalization — current-state evidence and phased plan

**Version:** 1 · **Date:** 2026-10-20 · **Status:** discovery and plan; no product code changed in this pass.
**Branch:** `arena/eeb9ce1b-hopefx-ai-trading` · **Tip verified:** `dd8c5e2a15598d1def56bcb2b5ff1b8382bcf077`.
**Evidence rule:** each claim names a file, route, commit, or command. "Verified" means read in source or run in this pass. "Reported" means taken from a handover without re-checking.

---

## 1. Repository state

| Item | Evidence |
|---|---|
| Remote branch tip | `dd8c5e2` (handover follow-ups), preceded by `9d2edcb` (spatial AI Hub) and `9975187` (remediation, my earlier push), then `f3bd1f1`. |
| Local checkout | Was stale at `83e76bb` with an uncommitted working tree that equalled `9975187` for every tracked file. Backed up to `/home/user/hopefx-work-backup/pre-sync-*.tgz` (256 paths), then moved to `dd8c5e2` with `reset --mixed` and restore. No work was lost. |
| Working tree | Clean at `dd8c5e2`. |
| Upstream | `origin/arena/eeb9ce1b-hopefx-ai-trading`. Local branch has no configured upstream. |
| Package manager | npm (`frontend/`), lockfile present. Dependencies reinstalled with `npm ci` in this pass. |
| Environment | No tool to switch to a different "Fable" environment is available in this runtime; work was done in the workspace above. |

### 1.1 Newer commits since the last handover

| Commit | Scope (verified from `git show --stat`) |
|---|---|
| `9d2edcb` feat(ai-hub) | `/ai` Hub redesigned as an image-led spatial scene: five portals, seven landmarks, Three.js outer and inner scene (lazy-loaded), command search, mobile rail. 16 files, +1,486 / −22. Adds exact-pinned `three` and `@types/three`. Adds D6 to `docs/ai/AI_HUB_DECISIONS.md`. |
| `dd8c5e2` docs | Handover (`docs/ai/AI_HUB_SPATIAL_REDESIGN_HANDOVER.md`), remaining plan, master outstanding, frontend handover. Documentation only. |

### 1.2 Verified in this pass

- ai_hub_scene_interactions.test.tsx (removed 2026-10-23): **8/8 pass** on `dd8c5e2` after `npm ci`.
- Policy consistency: `/ai` is `superAdminOnly` in `frontend/src/App.tsx:586`. The server guard `_hub_operator` in `api/ai_core.py:67–78` requires exact role `superadmin`. `GET /api/ai-core/capabilities/app` (line 510) and `GET /api/ai-core/telemetry` (line 584) use `_hub_operator` with **no TOTP dependency**. This matches D5 and D6. No conflict found.

### 1.3 Reported but not verified

- **GitHub checks on `dd8c5e2`:** one check, `Workers Builds: hopefx-ai-trading`, concluded **failure**. Commit status is **pending**. The project's own CI workflows (`ci.yml`, `tests.yml`) have **no runs** for this branch. The Python suite has not run on the Hub commits in CI.
- **Dependabot:** the handover reports 37 open alerts (4 critical, 17 high, 16 moderate). This integration's token returns **HTTP 403** for the Dependabot alerts API, so the count is **unverified**.
- **Backend Hub tests:** the handover did not run them (no pytest in its sandbox). Not re-run here.
- **Screenshots:** the handover cites `/home/ubuntu/screenshots/*`. Not present in this workspace; not reviewed.

---

## 2. Open PR and branch relationship map

| PR | Head → base | Status | Overlap with this branch (`git diff origin/main...HEAD` ∩ PR files) | Relationship |
|---|---|---|---|---|
| #388 | `feature/kit-manifest-api` → `main` | Draft, UNSTABLE | `.secrets.baseline`, `docs/REGISTRY.toml`, `docs/GATE_EVIDENCE.toml`, `docs/architecture/package-ownership.md`, `package_register.toml` | **Conflicting** on shared registry and gate files. Independent in code (`ai/job_runner_client.py`, runner tests). Needs a registry-merge plan before any merge. |
| #386 | `feature/kit-console-identity` → `main` | Ready, UNSTABLE | `frontend/src/store/index.ts` | **Conflicting** on one file (already known). Adds `GovernedActionPanel` and `useApi` entries that overlap the AI Core work. Requires `flow-prototype` approval (per repo rule). |
| #385 | `codex/scale-concurrency-20261013` → `arena/ba94b376` | Draft, UNSTABLE | `ai/jobs/runner.py`, `api/safe_agent_platform.py`, `docs/GATE_EVIDENCE.toml`, `docs/REGISTRY.toml`, `docs/ai/MASTER_OUTSTANDING.md` | **Blocked and conflicting.** Its base is a different arena branch. Touches the job runner and the generation routes the AI Core workbench calls. Do not merge before the job-lifecycle plan in §6 is decided. |

No PR is opened from `arena/eeb9ce1b-hopefx-ai-trading` itself. Nothing was merged or closed in this pass.

**Recommended sequence:** (1) keep this branch as the integration target; (2) rebase or merge #386 onto it after resolving `store/index.ts`; (3) resolve the registry and gate conflicts for #388 in one dedicated change; (4) take #385 only after the job-runner design in Phase 3 is accepted. Do not combine all three at once.

---

## 3. Capability and route inventory

| Measure | Value | Source |
|---|---|---|
| Frontend `<Route>` entries | 96 | `frontend/src/App.tsx` |
| Frontend page files | 77 | `frontend/src/pages/` |
| Backend route decorators under `api/` | 1,023 | grep of `@router.(get\|post\|put\|patch\|delete)(` |
| Mutating decorators (POST/PUT/PATCH/DELETE) | 444 | same |
| Frontend files that describe themselves as read-only | 27 | grep, case-insensitive |

### 3.1 AI Core and AI Operations (traced end to end)

| Surface | Backend | Mutations | Classification |
|---|---|---|---|
| `/ai-core` (AI Core) | `api/ai_core.py`, prefix `/api/ai-core`: **18 GET routes** | None in this file | Read-only, backed by real data sources. `adminOnly` in `App.tsx:688`. |
| AI Core actions | `api/ai_core_actions.py`, mounted via `core/router_registry.py:218–345` | `POST /explanation` (chat budget + admin); `POST /review-tasks` (create); `POST /review-tasks/{id}/decision` (accept/reject/defer, recorded, no external effect); `POST /tools/{tool_name}` (fixed read-only ToolBus allow-list, `approved=False`) | **Authorized and bounded.** The tool endpoint takes no caller arguments and rejects tools outside the allow-list. Good pattern to reuse. |
| Generation workbench | `api/safe_agent_platform.py`: `POST /generate`, `GET /generate/jobs`, `POST /generate/{id}/cancel` | Job submit and cancel | **Consequential.** Defined in §6 gates. Overlaps PR #385. |

### 3.2 Machine-learning operations (`api/ml.py`, `api/ml_ops.py`, `api/superadmin/ml_ai.py`)

| Route | Gate | Real effect | Finding |
|---|---|---|---|
| `POST /api/ml/rl/train` (`api/ml.py`) | `admin` | Runs PPO training **synchronously in the request** on OANDA candles | Real compute, but no job record, no queue, no cancel. Blocks a worker. Medium. |
| `POST /api/ml/retrain` (`api/ml.py`) | `admin` | Background task runs `ml/train_with_macro.py --years 8` | Real background job. **Ignores the requested model name** (script takes no model argument). Post-run digest check exists. |
| `POST /ml/retrain/{model_name}` (`api/superadmin/ml_ai.py`) | `_require_superadmin`, which is an alias of `require_superadmin_2fa` (TOTP, `api/superadmin/_shared.py:55`) | Calls `trigger_retrain(model_name)` with a **string** where a `BackgroundTasks` object is required. `background_tasks.add_task` raises; the broad `except` logs at debug; the route returns `"status": "retrain_queued"`. | **Defect: false success, behind TOTP.** The endpoint never trains and reports success to a TOTP-verified Super Admin. **High.** Fix: bind to a real job, return the real outcome, and remove the swallow. |
| `POST /ml/deploy` (`api/superadmin/ml_ai.py`) | `require_superadmin_2fa` (TOTP) | `registry.promote(body.model)`; `body.version` is **never used** (`DeployModelBody` at `api/superadmin/_shared.py:768`; `promote(self, name)` at `ml/model_registry.py:588`). Response says `"deployed"` with the requested version. | **Defect: the response can name a version that was not promoted.** Consequential. **High.** Fix: bind promotion to a version id and verify the active version before responding. |
| `POST /ml/rollback/{model_name}` (superadmin) | TOTP | Restores only a previously qualified, unchanged model; staging excluded | Good governance pattern. Verify with tests before reuse. |
| `POST /api/mlops/promote/{version_id}` (`api/ml_ops.py:145`) | `admin` (no TOTP) | Promotes a **shadow model to production** through the champion/challenger pipeline | **Governance conflict:** a production promotion path needs only `admin`, while the other deploy path needs TOTP. **Owner decision required** (see §7, Q-A). |

### 3.3 Other pages named as read-only in the prompt

The full per-page disposition table (about 96 routes) is the first deliverable of Phase 1. It requires the subagent audit described in §8 and is not complete in this document. Known starting points from the grep:

- `frontend/src/pages/AIIntelligence.tsx`, `BotOperations.tsx`, `settings/ProfessionalControlPlane.tsx`, `superadmin/AutoHealingSection.tsx`, `settings/BillingSection.tsx`, `components/intelligence/*` (`ModelHealthWorkspace`, `MlSafetyStrip`, `RiskTransparencyStrip`, `SignalDistribution`): each self-describes as read-only. Each needs the trace in §8.

---

## 4. The AI Hub (`/ai`) — current state and gaps

**Real and verified:**
- Route guard: `superAdminOnly` on `/ai` (`App.tsx:586`). Server guard exact-role (`api/ai_core.py:67–78`).
- Five portals and seven landmarks are **accessible DOM controls** (AIHubScene.tsx (removed 2026-10-23, see `docs/ai/OWNER_DIRECTIVES.md`), `PORTALS` line 59, `LANDMARKS` line 87). The canvas is `aria-hidden`.
- Interaction tests: 8/8 pass.

**Gaps against the product requirement:**
1. **Not data-driven.** Portals and landmarks are hard-coded arrays in one component. The requirement is an extensible, schema-driven scene with stable IDs from a registry. **Gap G-H1.**
2. **Concept copy is presented in the scene.** "ONLINE", "LOW · MEDIUM · HIGH · CRITICAL" are labelled as concept art, but they are visible and could be read as state. The rule is to show no fabricated status. Keep the labels inert (no operational meaning) or bind them to real status. **Gap G-H2.**
3. **Only navigation.** Each portal opens an existing route. Nothing in the Hub is a workflow step with an inspect, simulate, or approve action. The requirement asks for real drill-down and workflow. **Gap G-H3.**
4. **No persistence or provenance.** No user-created or AI-generated scene object, no versioning, no moderation. Explicitly out of scope for now; required before any user-generated 3D content. **Gap G-H4.**
5. **3D depth.** The city and citadel are a static WebP. The Three.js layer is procedural. The handover states this. **Gap G-H5.**
6. **Performance evidence.** The static precache is 4.86 MiB. Mobile and offline behaviour is unmeasured. **Gap G-H6.**

---

## 5. RL/ML lifecycle map

| Stage | What exists (file evidence) | Support status |
|---|---|---|
| Data, feature, provenance | `ml/feature_set.py`, `ml/features*.py`, `ml/model_artifact_integrity.py` (digest checks) | **Partial.** Feature versioning and dataset lineage are not evidenced as a unified registry. |
| Experiment | `ml/experiment_lineage.py`, `ml/experiments/` | **Partial.** Lineage exists; no end-to-end experiment record linked to a model version was traced. |
| Training | `ml/train_advanced.py`, `ml/run_training.py`, `ml/rl_agent.py` (PPO), `/api/ml/rl/train`, `/api/ml/retrain` | **Real, but fragile.** Synchronous RL training in a request; retrain route in superadmin is a false success (D-1). |
| Evaluation and out-of-sample | `ml/leakage_safe_evaluation.py`, `ml/oos_skill.py`, `ml/ab_testing.py`, `ml/research_validation_gate.py` | **Real.** Gate M passes on the leakage-safe split. |
| Risk and approval | `ml/model_quality_gate.py`, `ml/model_eligibility.py`, approval tables (migration `d1e2f3a4b5c6`) | **Partial.** Approval state exists; the promotion path (`/promote`) skips TOTP (§3.2). |
| Registry and version | `ml/model_registry.py` (`promote`, `rollback`, `verify_active`) | **Real**, but promotion is by name, not version (D-2). |
| Deployment, canary, rollback | `/ml/deploy`, `/ml/rollback`. **No canary traffic-split workflow was found.** "canary" appears only as an eval flag in `ai/evals/` and `api/ai_core.py`. | **Deploy and rollback exist. Canary is missing.** |
| Monitoring, drift, retrain | `ml/drift_detector.py`, `ml/drift_monitor.py`, `ml/performance_monitor.py`, surfaced in `api/superadmin/ml_ai.py` | **Monitoring exists. Automatic retrain-on-drift loop not evidenced.** |

**Governance rule for the plan:** model and agent outputs remain proposals until they pass the stages above. The UI must show each stage's real status and never imply a stage that is absent.

---

## 6. Consequential operations: gates before any new mutation

No new consequential action is added until all of these exist for it:

1. A real API with a named permission (role and, where needed, TOTP) that matches the server.
2. An explicit approval step that records who approved, what version, and when.
3. Idempotency key and a recovery or rollback path.
4. An audit record written in the same transaction.
5. Tests for denial, retry, failure, and audit.
6. A truthful UI state for loading, denied, unknown, success, partial, and failure.

Applies to job submit and cancel, model deploy and promote, retrain, and any broker or account action. **Live trading stays off.** Nothing in this plan changes that.

---

## 7. Owner decisions needed

| ID | Question | Why it matters | Default if no decision |
|---|---|---|---|
| **Q-A** | Should `POST /api/mlops/promote/{version_id}` (production promotion of a shadow model) require TOTP like `/ml/deploy`? | Two production promotion paths have different gates: `/ml/deploy` (TOTP) and `/api/mlops/promote` (role only). | Treat as a gap; do not change the gate without a decision. |
| **Q-B** | Confirm that the superadmin `/ml/retrain` route should be **fixed to run a real job** (not removed). | D-1 is a false success. | Fix to a real job; keep the route. |
| **Q-C** | Is the `SuperAdminGuard` route-disclosure question (open in the handover) to be resolved now? | Affects what an admin can see about Super Admin routes. | Leave open. |
| **Q-D** | Accept the handover's Dependabot count only after verification with a token that can read alerts? | 403 blocks verification. | Verify when a suitable token is available. |
| **Q-E** | Approve PR #385's job-runner design direction before it merges? | Overlaps the generation and cancel paths. | Hold. |

Existing D5 (Hub GET endpoints not TOTP-gated) is **not** in question. It is recorded and consistent with the code.

---

## 8. Phased work plan

Each phase has acceptance criteria, verification gates, and a rollback. Phases are ordered by dependency and risk.

**Phase 0 — Stabilize (no product change).** *Done in this pass:* branch synced, working-tree backup taken, Hub test verified, PR overlaps mapped.
- Remaining: resolve the `Workers Builds` failure on `dd8c5e2`; get CI running on the branch; verify Dependabot with a suitable token.

**Phase 1 — Full inventory (parallel audits).** Four bounded audits: (a) frontend routes and pages, (b) backend APIs by permission, (c) ML and RL lifecycle, (d) PR and branch overlap. Each returns path, route, role, data source, mutation, tests, status. Output: a complete per-page disposition table.
- Acceptance: every one of the 96 routes has a classification in §3.2's taxonomy.

**Phase 2 — Fix verified defects (highest risk first).** D-1 (retrain false success), D-2 (deploy version binding). Each with tests for: correct bind to version, failure surfaced, audit written, denial preserved.
- Gate: `pytest` for the touched modules; backend gates A–M; no weakening of TOTP or role gates.
- Rollback: revert the commit; no schema change expected.

**Phase 3 — Job lifecycle.** Introduce one job model for RL training, retrain, and generation: queued, running, succeeded, failed, cancelled, with idempotency and recovery. Decide Q-E before this phase touches `ai/jobs/`.

**Phase 4 — Hub as a workflow surface.** Data-driven scene registry (G-H1); inert concept labels (G-H2); each portal and landmark gains an inspect and a safe action or a labelled request-access path (G-H3). No persistence of user objects yet (G-H4).
- Gate: keyboard and screen-reader tests; no-WebGL and reduced-motion fallbacks; mobile check on a real viewport; bundle budget.

**Phase 5 — Remaining pages, route by route.** Each read-only page gets one of: authorized operation, safe simulation labelled as non-executing, or a labelled boundary with a next action. Done route by route, not all at once.

**Phase 6 — Canary and drift loop (ML).** Only after Phase 2. Define a canary traffic split or state explicitly that none exists. Decide whether drift triggers retrain automatically (owner decision).

**Phase 7 — Governance and release.** Dependabot triage; PR consolidation (#388, #386, #385 in the order of §2); deployment only through the existing digest-gated workflow and only with explicit authorization.

### Honest status

| Area | Status |
|---|---|
| Hub access policy (D5/D6) | Real, verified in source, consistent. |
| Hub interaction (portals, search, routes) | Real, 8/8 tests pass. |
| Hub data and 3D depth | Gaps G-H1 to G-H6. |
| AI Core reads | Real, 18 GET routes, admin-gated. |
| AI Core actions (explanation, review, tool allow-list) | Real and bounded. |
| ML training and retrain | Partial; retrain is a false success (D-1). |
| ML deploy | Partial; version not bound (D-2). |
| ML canary | Missing. |
| CI on this branch | Not running; external Workers build failing. |
| Dependabot | Unverified (403). |
| Platform production-ready | **Not supported by this evidence.** |

---

## 9. Not run in this pass

- Full backend pytest suite on `dd8c5e2`.
- Full frontend `npm test` (only the Hub scene file was run).
- `npm run build` and the PWA precache check on `dd8c5e2`.
- Browser and visual checks, including mobile.
- The Postgres-backed tests (no database in this environment).
- Authenticated end-to-end role checks (no staging credentials, and none will be used).
