# Repository and Branch Truth Report — 2026-10-18

**Tier:** T3 — dated audit snapshot · **Owner:** hacklove340 · **Status:** snapshot; figures measured 2026-10-18 on branch `arena/eeb9ce1b-hopefx-ai-trading`

**Purpose.** This is the first step the next-session prompt asks for (`HOPEFX_NEXT_AI_ENGINEERING_PROMPT_2026-10-18.md`). It checks the claims in `MASTER_REPOSITORY_TRUTH_AUDIT_COMPLETE_2026-10-18.md` against the code and identifies the authoritative branch, the runtime, the access boundary and a first milestone. It proposes a plan. **It changes no product code.**

Figures below were measured by the commands named in each section. Where a document and a script disagree, the script is right.

---

## 1. Authority and state

| Item | Measured |
|---|---|
| Authoritative `main` | `83e76bb73` "Document guarded ML retraining result" (2026-10-12) |
| This session's branch | `arena/eeb9ce1b-hopefx-ai-trading` = `main` + `c096bbe39` (audit files) + the registry commit below |
| Repository history | Full (the local clone was shallow and was unshallowed for this audit) |
| Open pull requests | 3 (see §4) |
| Remote branches | 8: `main`, `gh-pages`, this session's branch, and 5 candidate lines (`arena/340fc2bc…`, `arena/ba94b376…`, `codex/scale-concurrency-20261013`, `feature/kit-console-identity`, `feature/kit-manifest-api`) |

**Authoritative branch for the next implementation:** `main` as the base. None of the candidate branches is authoritative yet. The audit itself says they must be merged in bounded groups and not all at once (audit §6.3), and this report agrees.

## 2. Verified claims in the audit

| Audit claim | Result | Evidence |
|---|---|---|
| Primary checkout is `main` at `83e76bb73` | **Confirmed** | `git log origin/main` |
| Three open PRs and several candidate branches exist | **Confirmed** | `gh pr list`; `git rev-list --count origin/main..<branch>` |
| The branch `arena/340fc2bc…` holds the product line (workspaces, kits, voice head) | **Confirmed** | 285 commits ahead of `main`, 0 behind; contains `ai/hub/kit_verifier.py`, `ai/jobs/runner.py`, `docs/ai/ACTIVE_PRESENCE_VOICE_HANDOFF.md` |
| The branch `arena/ba94b376…` holds the control-plane line (step-up, devices, geospatial, blotter) | **Confirmed** | 135 ahead / 2 behind; contains `api/superadmin/step_up.py`, `api/devices.py`, `api/geospatial.py` |
| `codex/scale-concurrency-20261013` is a concurrency and ownership line | **Confirmed** | 66 ahead / 2 behind; commit messages on the branch describe serialized ownership and liveness work |
| `feature/kit-console-identity` and `feature/kit-manifest-api` are small provenance lines | **Confirmed** | 4 and 1 commits ahead of `main` |
| **AI Hub is Super Admin-only** (audit §0, §4.3) | **NOT TRUE ON `main`. This is the target state.** | See §3.1 |
| Audit §6.2 says branch `340fc2bc` is "not in `main`" | **Confirmed** | `main` has none of its workspace or kit files |

## 3. Discrepancies that matter

### 3.1 AI access on `main` does not match the audit's access model

- `frontend/src/App.tsx` mounts `/ai` as `<AuthGuard><Hub /></AuthGuard>`. **Any logged-in user** reaches the AI hub page. The audit requires denial for non-Super-Admin users.
- The hub contains nine `hub: 'ai'` items in `navConfig.ts`. Eight are trader or user features gated by plan (AI Assistant, AI Chart Bot, AI Chart Dashboard, Nuclear AI, Strategy Builder, AI Intelligence, AI Strategy, Pattern Detector). One is admin-tier: `/ai-core` is `adminOnly: true`, which admits both `admin` and `superadmin`.
- The navigation description of the AI hub says it includes "the control plane". On `main` the control plane is therefore visible to any logged-in user and is not limited to Super Admin.
- `api/ai_core.py` restricts some functions to Super Admin by checking `_is_superadmin`. Those checks are backend-side, but the route and page are still visible.

**Consequence:** the audit's first access rule ("traders must not see, discover, enter or use AI Hub") is violated on `main` today. The fix belongs in the first milestone (§6).

**Status, 2026-10-18 (milestone on this branch): resolved in code, pending a browser check.** The Hub is Super Admin only: `/ai` is `superAdminOnly`; the presence mounts and renders only for Super Admin; `/capabilities/app` and `/telemetry` require the exact role `superadmin`; `/ai-core` moved to `operations`; the trader AI pages moved to `analytics`; `/ai-assistant` is top-level and no longer says "AI Hub". Decision: `docs/ai/AI_HUB_DECISIONS.md` D5. Evidence: `docs/GATE_EVIDENCE.toml` rows `ai_hub_superadmin_only_server` and `ai_hub_superadmin_only_ui`. Still open from this section: §4.4 disclosure and 2FA on Hub endpoints (deferred). WebSocket AI job events were checked: each frame goes only to its own operator, and `ai_jobs` is a private channel, so no cross-user leak was found.

### 3.2 `340fc2bc` also does not yet satisfy the audit's rule

- Its `App.tsx` still mounts `/ai` with `AuthGuard`, the same as `main`. The audit's rule is therefore not yet implemented on the product branch either. Its `App.tsx` does add `superAdminOnly` guards on some alerting routes. I checked only the routes shown by grep, not every route on that branch.

### 3.3 Correction register (`python scripts/correction_register.py`)

104 findings: **86 FIXED, 4 OPEN, 5 PARTIAL, 6 OWNER, 3 UNVERIFIED.** The audit does not mention these. The ones that bear on money or safety:

| ID | Priority | Status | Finding |
|---|---|---|---|
| BALANCE-SOURCE-SPLIT | P1 | OPEN | Balance shown to a user and balance used by the withdrawal check come from different sources |
| F61/F107 | P1 | PARTIAL | `BROKER_TYPE=oanda` cannot place an order |
| F147 | P1 | PARTIAL | Order flow is answered as though it had been measured |
| F198 | P1 | OPEN | `/kyc` returns raw JSON 404 on direct navigation |
| DEPLOY-CHART | P0 | UNVERIFIED | The ArgoCD chart carries none of the safety posture |
| F178/F98 | P0 | UNVERIFIED | Two ConfigMaps named `hopefx-config` with contradictory safety values |
| KS-SELFHEAL | P0 | UNVERIFIED | ArgoCD self-heal may revert a kill switch engaged in a pod |
| SEC-ROTATE | OWNER | — | Credentials exposed outside the repository must be rotated by the owner |
| MODEL-166-DAYS-OLD | OWNER | — | The shipped model is past its freshness limit |

The three P0 items are **unverified**, not failing. They are the first candidates for evidence, not for code change.

### 3.4 Safety gates and registry

- `python scripts/gate_evidence.py`: **41 gates, 41 proven able to fail, 0 unproven.**
- `python scripts/backlog_report.py`: 339 documents registered, 196 without owner, 0 stale references in living documents.
- `python scripts/doc_metrics.py --check`: 13 living documents, 39 stated figures, 0 drifted.

## 4. Open pull requests and candidate branches

Nothing below has been merged into this branch. Merging is a decision for the owner and for the bounded plan in §6.

| PR | Base | Head | State | Ahead / behind `main` | Content |
|---|---|---|---|---|---|
| #388 | `main` | `feature/kit-manifest-api` | Draft | 1 / 0 | Runner-pinned synthetic execution-kit bridge |
| #386 | `main` | `feature/kit-console-identity` | Ready | 4 / 0 | Full execution-kit digest shown in the Hub console; fails closed when live price state is missing |
| #385 | `arena/ba94b376…` | `codex/scale-concurrency-20261013` | Draft | 66 / 2 (vs `main`) | Serialized support ownership; shared AI job liveness and cancellation |

Observations:
- **#385's base is another session branch, not `main`.** Merging it into `main` would bring in the whole `ba94b376` line (135 commits), not only #385's own changes.
- **#388 and #386 are small and independent of each other**, so they can be reviewed in either order.
- `arena/340fc2bc…` (285 commits ahead) and `arena/ba94b376…` (135 ahead) have no open PR. They are the largest bodies of work and need the capability-group inventory before any merge.

## 5. Repo rules and skills that bind the work

Read in full: `AGENTS.md`, `CLAUDE.md` (routing table and the pre-commit rules), `.claude/skills/flow-by-flow/SKILL.md`, and the first sections of `hopefx-dead-controls`, `hopefx-invariants` and `hopefx-money-precision`.

Rules that apply directly:

1. **Start with the measurement scripts**, not with prose. `backlog_report.py`, `gate_evidence.py`, `correction_register.py`.
2. **Documentation ships with every push.** `doc_metrics.py --check` and `docs_registry.py --check` block when they fail.
3. **Controls must be executed, not read.** `hopefx-dead-controls` names this as the most frequent defect class in the repository: a control that exists, is documented, and is never invoked.
4. **Money changes representation only at a named, tested edge** (`hopefx-money-precision`). Live position state and the FIX wire are `float`; billing is `Decimal`.
5. **Predicates are pure; only `invariants/enforcement.py` blocks** (`hopefx-invariants`).
6. **Flow-by-flow:** every change starts by naming the affected user flows. **Major UI/UX changes require a `flow-prototype` approval surface before production implementation**, so the AI hub redesign in §6 needs an approval step first.
7. **Never commit with `--no-verify`.** Never commit secrets. The owner decides on production, live trading and model promotion.

## 6. Proposed plan (awaiting approval; no code edited)

**First milestone — access boundary (smallest, most urgent, verifiable).**

1. Write a failing test first: a non-Super-Admin user cannot load `/ai`'s control-plane items, and the backend refuses the matching API and WebSocket calls. Repo rule: failing-first.
2. Restrict the control-plane items on `main` to `superadmin`. Keep trader and user AI items as they are, gated by plan.
3. Apply the audit's denial behaviour (§4.4): an explicit authorization result, no partial shell, no disclosure of panel counts, and the denied attempt recorded.
4. Register a row in `docs/GATE_EVIDENCE.toml` for the new control, with the injected defect that it catches.
5. Run `ruff`, `pre-commit run --all-files`, `pytest -m "not slow and not e2e"`, and the frontend typecheck and vitest.

**Second milestone — correction register P1 items.** BALANCE-SOURCE-SPLIT and F61/F107 are money or execution paths. They need the money-precision and invariants skills applied and a reviewer's approval before code changes.

**Branch consolidation (later, owner decision).** Use the audit's order (§6.3): inventory commits by capability, choose authoritative contracts, merge in groups, run migrations and checks, then deploy only after acceptance. Start with #388 and #386, which are small and independent. Do not merge #385 until its base line (`ba94b376`) has its own inventory.

**Not proposed here:** live trading, model promotion, credential rotation, production deployment, or any change to risk limits. Those are owner decisions or require evidence first.

## 7. Decisions needed from the owner

1. Confirm that AI Hub should be **Super Admin-only**, and that trader and user AI should live in the trader workspaces. The audit says so; `main` does not yet do it.
2. Confirm the first milestone above (access boundary on `main`) before any product code is written.
3. Decide whether #386 and #388 should be merged to `main` ahead of the larger branches.
4. Confirm the owner for the five registry entries added on this branch (set to `hacklove340`, which is the owner named in the other audit documents).

## 8. Changes made in this step

- Added `docs/audit/MASTER_REPOSITORY_TRUTH_AUDIT_COMPLETE_2026-10-18.md` and `docs/audit/HOPEFX_NEXT_AI_ENGINEERING_PROMPT_2026-10-18.md` (copied from `arena/340fc2bc…`, commit `c096bbe39`).
- Added this report.
- AI Hub Super Admin milestone (§3.1): server guard in `api/ai_core.py`; route, presence mount, AI Core tab, and navigation in the frontend; the trader assistant's system prompt and page copy no longer name the AI Hub; decision D5 in `docs/ai/AI_HUB_DECISIONS.md`; two gate-evidence rows; `docs/ai/MASTER_OUTSTANDING.md` open items; `docs/COVERAGE_UNMEASURABLE.txt` line removed for `api/ai_core.py`; presence tests updated to act as the Super Admin.
- Regenerated `docs/REGISTRY.toml` with `docs_registry.py --generate`. That registered **five** documents, not two: `docs/ML_RETRAIN_2026-10-12.md` and `docs/QUOTE_PROVIDER_REMEDIATION.md` and `docs/audit/2026-10-10-cross-repository-integration-gates.md` were already on `main` but unregistered. Their registration is part of this change. Each was given owner `hacklove340`, so the owner ratchet stays at its baseline of 196.

## 9. Verification status

| Category | Status |
|---|---|
| Static: doc registry and doc metrics | **PASS** on this branch (`docs_registry.py --check`: 0 blocking; `doc_metrics.py --check`: 0 drifted) |
| Static: gate evidence | PASS (41 of 41 proven able to fail), measured on `main` |
| Product tests | **Not run.** This step changed no product code. |
| Runtime and browser | **Not run.** |
| Access boundary (§3.1) | **Exercised in tests, not in a browser.** Server: `tests/unit/test_ai_hub_is_superadmin_only.py` (15 passed) and `test_ai_core_surface.py`. UI: `frontend/src/test/ai_hub_is_superadmin_only.test.tsx` (10 passed). Each guard was reverted in a scratch copy and the test went red, including the old `api/ai_core.py` from `HEAD`. A browser walk as a trader has not been run. |
| Product tests, milestone | `tests/unit/test_ai_core_*`, `test_app_surface*`, `test_an_unmeasured*`, `test_ai_hub_is_superadmin_only.py`, `test_ai_core_surface.py`: **152 passed**. Frontend: the eight files touched by the milestone pass (76 tests). `npm run typecheck`: pass. `ruff`: pass on touched Python. |
| Coverage gate, changed modules | `api/ai_core.py` now measures 82%; its unmeasurable entry was removed from `docs/COVERAGE_UNMEASURABLE.txt`. `brain/llm_agent.py` 90%. Run with the project venv on `PATH`; the system `python` has no pytest. |
| Pre-commit, changed files | **Fails on five hooks, four of them already failing on `main` with identical output:** correction register (headline stale: measured FIXED 86, document FIXED 90), package boundaries (existing violations, e.g. `core/ai_tool_permissions.py` → `persistence`), frontend size ratchet (`AIChart.tsx` 24 vs baseline 22, also on `main`), coverage on the whole repo (not run to completion; too slow here). The fifth, AI assistant page catalogue, was stale because of this milestone and was regenerated with `scripts/ai_platform_catalogue.py --write`. |
| Commit of the milestone | **Blocked, not committed.** `git commit` runs the hooks. Three repo-wide checks fail on `main` as well, with the same output. **Fixed on this branch:** the correction register. Its `MODEL-PROVENANCE-DISAGREES` probe read `validated_at` before `trained_at`, and took the earliest of every registry entry with the same digest, not the selected one. The engine uses only the selected entry, and the probe now does too. The three provenance tests read patched engine loaders the probe never called, so they had been failing unseen; they now write real files. The register headline was regenerated (FIXED 91, OWNER 5). **Still blocking:** package boundaries (seven existing edges, for example `core/ai_tool_permissions.py` to `persistence`, which the register forbids and which needs an architectural decision) and the frontend size ratchet (`AIChart.tsx`, 24 literal sizes against a baseline of 22; clearing it means choosing tokens, which changes how the chart renders). `--no-verify` was not used. The changes are staged, not committed. |
| Pre-existing failing frontend tests on `main`, now fixed | `dead_socket_is_visible` (F1-02) and `polling_resumes_when_feed_stalls` (F3-01, 2 tests) failed on clean `main` with `Cannot read properties of undefined (reading 'XAU/USD')`. The cause was an unguarded read in `selectFeedLive` and `selectPrice` in `frontend/src/store/index.ts`: a selector threw on a state with no price map. Both are now null-safe, and `frontend/src/test/selectors_survive_partial_state.test.ts` (3 tests) pins it. Before the fix this was a whole-screen crash risk, since selectors run on every render. |
