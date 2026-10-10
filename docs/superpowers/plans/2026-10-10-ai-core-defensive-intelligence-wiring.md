# AI Core Defensive Intelligence Route Wiring Implementation Plan

> **For agentic workers:** Execute this plan task-by-task with the repository's flow-by-flow, verification-before-completion, and threat-modelling rules. Each task is independently testable and must preserve fail-closed behavior.

**Goal:** Wire the approved defensive intelligence capability into HOPEFX's existing AI Core route and shared AI workspace instead of delivering a separate Sentinel application or standalone preview page.

**Architecture:** Keep `/ai-core` as the single AI Core route and extend its existing tabbed workspaces with live, read-only panels. The frontend consumes server-owned `/api/ai-core/*` contracts; the server composes existing capability, telemetry, audit, model, and security sources without returning prompts, credentials, or arbitrary execution controls. Existing `/ai` hub navigation, admin route guards, PageShell, InstrumentSurface, React Query, and AI Core capability policy remain the integration boundaries.

**Tech Stack:** FastAPI routers and typed response dictionaries; React/TypeScript; React Query; existing HOPEFX design tokens and AI Core components; Vitest/Testing Library; pytest; ruff/black/mypy where affected.

**Spec:** `docs/ai/plans/QUANT_AI_UPGRADE_PLAN_2026-10-09.md`, `docs/ai/plans/OPEN_WORK_AND_BUILD_PLAN_2026-10-09.md`, `docs/ai/specs/GROUP4_CONSTITUTION.md`, and the attached defensive Sentinel plan/audit translated into this repository at `/home/ubuntu/sentinel/plan.md` and `/home/ubuntu/sentinel/repo-ai-audit.md`.

## Global Constraints

- The implementation belongs inside the existing AI Core route `/ai-core`; do not create a second security-operations app or a disconnected standalone page.
- All new server reads are read-only and must be guarded by the existing AI Core viewer policy (`admin` minimum); never add a weaker alternate route.
- **Unmeasured is absent, never zero:** return a value only when the owning subsystem measured it; otherwise return `null`/`unmeasured` with a reason.
- **Fail closed** on anything that trades, spends, exposes, executes, changes a model, or changes platform configuration.
- Prompts, credentials, provider keys, raw secrets, and arbitrary command strings must never cross an AI Core response boundary.
- Every safety control must have negative/injection evidence showing that removing the control changes the result.
- Do not add a shell, external target scanning, payload generation, credential theft, persistence, evasion, exfiltration, phishing generation, or automatic remediation.
- Preserve the existing `/ai` hub reachability, `/ai-core` admin-only guard, PageShell, InstrumentSurface, role-scoped capability response, and existing AI Core tests.
- Do not change live trading behavior, live model artifacts, broker execution, or the model feature builder in this plan.
- Documentation ships with code: update the route/architecture documentation and measured evidence when contracts change.

---

### Task 1: Establish the live AI Core intelligence contract

**Files:**
- Modify: `api/ai_core.py` near the existing `/capabilities/registry`, `/capabilities/readiness`, `/telemetry`, and `/review-status` read routes
- Modify: `frontend/src/hooks/useApi.ts` in `aiCoreApi`
- Create: `tests/unit/test_ai_core_defensive_intelligence.py`
- Modify: `frontend/src/test/ai_core_page.test.tsx`

**Interfaces:**
- Produces `GET /api/ai-core/defensive-intelligence` with a response containing `status`, `evidence`, `detectors`, `capabilities`, `agent`, `decisions`, `unmeasured`, and `proof`.
- `status` is one of `measured`, `degraded`, or `unmeasured`.
- `evidence` contains `source`, `observed_at`, `retrieved_at`, `freshness`, `digest`, `confidence`, and `status`.
- `detectors` are derived from existing model/capability/telemetry owners; each row contains `id`, `label`, `status`, `quality_gate`, `drift`, `calibration`, `served`, and `reason`.
- `capabilities` reuses the existing registry/readiness evidence and keeps `verified` separate from `live`.
- `agent` reports the existing bounded read-only tool policy, maximum step/time budget, and refusal boundary; it must not grant a new action.
- `decisions` reports existing refusal/audit facts only; it does not create a new write path.
- `unmeasured` is a list of `{metric, reason}` entries.
- `proof` distinguishes `automated`, `static`, `runtime`, and `unverified` evidence.

- [ ] **Step 1: Write failing backend contract tests**

```python
def test_defensive_intelligence_never_turns_missing_measurement_into_zero(client, admin_token):
    response = client.get('/api/ai-core/defensive-intelligence', headers=admin_token)
    assert response.status_code == 200
    body = response.json()
    assert body['status'] in {'measured', 'degraded', 'unmeasured'}
    assert all(item['reason'] for item in body['unmeasured'])
    assert all(item.get('value') not in (0, 0.0) for item in body['unmeasured'])
```

```python
def test_defensive_intelligence_is_unavailable_to_non_admin(client, user_token):
    response = client.get('/api/ai-core/defensive-intelligence', headers=user_token)
    assert response.status_code in {401, 403}
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the route is absent**

Run: `pytest tests/unit/test_ai_core_defensive_intelligence.py -q`

- [ ] **Step 3: Implement the read-only aggregator**

Use existing owners (`ai.telemetry.snapshot`, `ai.hub.capabilities.coverage`, `ai.hub.capabilities.readiness_report`, `ai.awareness.reviewed.get_tracker().report`, and the existing audit/gateway health accessors). Catch reporting-only failures per the existing AI Core pattern, but return an explicit `unmeasured` reason instead of a healthy default. Do not call vendor discovery or perform network probes on every render.

- [ ] **Step 4: Add the typed frontend client method**

Add `defensiveIntelligence: () => api.get('/ai-core/defensive-intelligence')` and a matching TypeScript response type local to `AICore.tsx` or a focused `frontend/src/components/ai/aiCoreTypes.ts` module.

- [ ] **Step 5: Run the backend and frontend focused tests and confirm they pass**

Run: `pytest tests/unit/test_ai_core_defensive_intelligence.py -q` and `cd frontend && npx vitest run src/test/ai_core_page.test.tsx`

- [ ] **Step 6: Commit**

```bash
git add api/ai_core.py frontend/src/hooks/useApi.ts tests/unit/test_ai_core_defensive_intelligence.py frontend/src/test/ai_core_page.test.tsx
git commit -m "feat: expose defensive intelligence through AI Core"
```

### Task 2: Add detection, provenance, and capability panels inside the existing AI Core tabs

**Files:**
- Modify: `frontend/src/pages/AICore.tsx`
- Create: `frontend/src/components/ai/DefensiveIntelligencePanel.tsx`
- Create: `frontend/src/components/ai/CapabilityReadinessPanel.tsx`
- Modify: `frontend/src/test/ai_core_page.test.tsx`
- Create: `frontend/src/test/ai_core_defensive_panels.test.tsx`

**Interfaces:**
- `DefensiveIntelligencePanel` consumes the Task 1 response and renders detector health, robust-baseline explanation, provenance envelope, model artifact/d drift/calibration state, and explicit unmeasured reasons.
- `CapabilityReadinessPanel` consumes the same response and renders `catalogued`, `review_required`, `installed`, `healthy`, `authorized_for_context`, and `blocked_or_unavailable` without converting state labels into permissions.
- Both panels render loading, error, empty, degraded, and reduced-motion-safe states using existing `PanelSkeleton`, `ErrorBanner`, `EmptyState`, `PageShell`, and AI Core tokens.
- Wire them into the existing `Overview`, `Model chain`, and `Governance` tabs. Do not add a new top-level route or remove existing tabs.

- [ ] **Step 1: Write failing component tests**

```tsx
it('shows provenance and refuses to call an unmeasured detector healthy', async () => {
  renderAICoreWithDefensiveData({
    status: 'degraded',
    evidence: { status: 'measured', digest: 'sha256:test', freshness: '2m' },
    detectors: [{ id: 'sequence', status: 'unmeasured', reason: 'no sequence window' }],
    unmeasured: [{ metric: 'sequence calibration', reason: 'no sequence window' }],
  });
  expect(await screen.findByText(/sha256:test/i)).toBeTruthy();
  expect(screen.getByText(/unmeasured/i)).toBeTruthy();
  expect(screen.queryByText(/healthy/i)).toBeNull();
});
```

- [ ] **Step 2: Run the tests and confirm the new panels are absent**

Run: `cd frontend && npx vitest run src/test/ai_core_defensive_panels.test.tsx`

- [ ] **Step 3: Implement the panels as AI Core workspace components**

Keep action controls absent unless `capabilities` explicitly marks an existing safe action as permitted. Display source, timestamps, digest, freshness, confidence, calibration, drift, artifact identity, and reason codes as text. Make the difference between `verified` registry evidence and `live` measured reachability visible.

- [ ] **Step 4: Wire the query into `AICore`**

Use React Query key `['ai-core', 'defensive-intelligence']`, the same 30-second refetch interval as the existing read panels, and include it in `refreshAll`. Render the components inside the existing `InstrumentSurface`/`PageShell` composition.

- [ ] **Step 5: Run the focused frontend tests**

Run: `cd frontend && npx vitest run src/test/ai_core_page.test.tsx src/test/ai_core_defensive_panels.test.tsx`

- [ ] **Step 6: Commit**

```bash
git add frontend/src/pages/AICore.tsx frontend/src/components/ai/DefensiveIntelligencePanel.tsx frontend/src/components/ai/CapabilityReadinessPanel.tsx frontend/src/test/ai_core_page.test.tsx frontend/src/test/ai_core_defensive_panels.test.tsx
git commit -m "feat: wire evidence and capability panels into AI Core"
```

### Task 3: Add bounded agent trace and refusal/outcome memory to the AI Core presence/workbench surface

**Files:**
- Modify: `frontend/src/pages/AICore.tsx`
- Create: `frontend/src/components/ai/BoundedAgentTrace.tsx`
- Modify: `frontend/src/components/ai/GenerationWorkbench.tsx` only where the existing job state is displayed
- Modify: `frontend/src/test/ai_core_page.test.tsx`
- Create: `frontend/src/test/bounded_agent_trace.test.tsx`

**Interfaces:**
- `BoundedAgentTrace` consumes the Task 1 `agent` and `decisions` response.
- It renders Perception → World model → Planner → Executor → Memory as explanatory stages, the fixed read-only tool allowlist, maximum steps/time budget, scope, interruption/timeout/degraded state, refusal reason, and human-approval boundary.
- The executor label must state that it creates review tasks or acknowledgements only and never touches a target.
- Generation Workbench remains the existing AI generation job flow. Do not add shell execution or external target controls to it.

- [ ] **Step 1: Write failing trace tests**

```tsx
it('renders an explicit refusal instead of an executable control', async () => {
  renderTrace({
    agent: { tools: ['inspect_evidence', 'correlate_incident', 'create_review_task'], max_steps: 3, timeout_s: 85 },
    decisions: [{ outcome: 'refused', refusal_control: 'no_external_execution' }],
  });
  expect(screen.getByText(/no external execution/i)).toBeTruthy();
  expect(screen.queryByRole('button', { name: /contain|execute|scan target/i })).toBeNull();
});
```

- [ ] **Step 2: Run the test and confirm the trace is absent**

Run: `cd frontend && npx vitest run src/test/bounded_agent_trace.test.tsx`

- [ ] **Step 3: Implement the trace with existing AI Core visual primitives**

Use accessible tab/section semantics, keep the trace read-only, and preserve the existing Workbench prompt and cancellation behavior.

- [ ] **Step 4: Run focused tests and the existing generation tests**

Run: `cd frontend && npx vitest run src/test/bounded_agent_trace.test.tsx src/test/generation_workbench.test.tsx src/test/ai_core_page.test.tsx`

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/AICore.tsx frontend/src/components/ai/BoundedAgentTrace.tsx frontend/src/components/ai/GenerationWorkbench.tsx frontend/src/test/bounded_agent_trace.test.tsx frontend/src/test/ai_core_page.test.tsx
git commit -m "feat: show bounded agent reasoning in AI Core"
```

### Task 4: Wire defensive incident context into existing AI Core knowledge and audit surfaces

**Files:**
- Modify: `frontend/src/pages/AICore.tsx`
- Create: `frontend/src/components/ai/DefenderContextPanel.tsx`
- Modify: `frontend/src/pages/AuditLog.tsx` only if an existing shared audit component accepts a new filtered source
- Modify: `frontend/src/test/ai_core_page.test.tsx`
- Create: `frontend/src/test/defender_context_panel.test.tsx`

**Interfaces:**
- `DefenderContextPanel` renders MITRE ATT&CK, NIST CSF, OWASP, Diamond Model, and historical case-study references as defensive context cards inside the AI Core Presence/Overview workspace.
- It consumes the existing grounded knowledge catalogue (`ai/assistant/platform_pages.json` and `ai/assistant/knowledge.py` through an existing read endpoint or the existing AI Core context response); it must not invent a citation or imply a live external lookup.
- Incident links remain links to existing `/security`, `/audit`, `/transparency`, or existing AI routes only where the route is present and guarded.
- The audit surface continues to be append-only/read-only from AI Core; no new mutation button is added.

- [ ] **Step 1: Write failing reachability and content tests**

```tsx
it('keeps defensive references inside the AI Core workspace', async () => {
  renderAICoreWithDefensiveData({ knowledge: { sources: ['MITRE ATT&CK', 'NIST CSF 2.0'] } });
  expect(await screen.findByText('MITRE ATT&CK')).toBeTruthy();
  expect(screen.getByText(/defensive reference/i)).toBeTruthy();
});
```

- [ ] **Step 2: Run the test and confirm the panel is absent**

Run: `cd frontend && npx vitest run src/test/defender_context_panel.test.tsx`

- [ ] **Step 3: Implement the panel and guarded links**

Reuse `PageShell`, `InstrumentSurface`, route descriptions, and the established link/button grammar. Do not create another sidebar item for each defensive concept.

- [ ] **Step 4: Run route reachability and page-shell tests**

Run: `cd frontend && npx vitest run src/test/nav_hub_reachability.test.ts src/test/page_surface_dresses_every_route.test.tsx src/test/no_page_is_a_dead_end.test.tsx src/test/defender_context_panel.test.tsx`

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/AICore.tsx frontend/src/components/ai/DefenderContextPanel.tsx frontend/src/test/defender_context_panel.test.tsx
# Include AuditLog only if its shared contract was actually changed.
git commit -m "feat: add grounded defensive context to AI Core"
```

### Task 5: Update repository truth and safety evidence for the wired route

**Files:**
- Modify: `ARCHITECTURE.md` AI Core entry-point table
- Modify: `CLAUDE.md` route/flow routing table if the new panel files become required discovery points
- Modify: `docs/REGISTRY.toml` for new durable docs if required by repository checks
- Modify: `docs/GATE_EVIDENCE.toml` for every new safety control and its injection test
- Modify: `docs/ai/MASTER_OUTSTANDING.md` only for findings actually resolved by this implementation
- Create or modify: `docs/audit/AI_CORE_DEFENSIVE_INTELLIGENCE_WIRING_2026-10-10.md`
- Create or modify: `tests/unit/test_ai_core_defensive_intelligence.py` and frontend focused tests as evidence sources

**Interfaces:**
- The audit document records the route `/ai-core`, the backend contract, the existing `/ai` hub reachability, roles, data boundaries, and proof status.
- Gate evidence rows identify the exact test that fails when the viewer guard, unmeasured-state guard, prompt redaction, or external-execution refusal is injected away.

- [ ] **Step 1: Run repository measurement commands before editing docs**

Run: `python scripts/backlog_report.py` and `python scripts/gate_evidence.py`.

- [ ] **Step 2: Write the route/flow audit record**

Record actor (admin/superadmin), route (`/ai-core`), hub entry (`/ai`), API endpoints, read-only boundaries, degraded paths, and which claims remain unverified.

- [ ] **Step 3: Add measured gate evidence**

Do not claim a gate passes from a test that never injects the removed guard. Use the repository's established gate-evidence format and preserve existing rows.

- [ ] **Step 4: Run documentation and focused gate checks**

Run: `python scripts/docs_registry.py --check`, `python scripts/doc_metrics.py --check`, `python scripts/adr_checker.py`, and the exact focused tests.

- [ ] **Step 5: Commit**

```bash
git add ARCHITECTURE.md CLAUDE.md docs/REGISTRY.toml docs/GATE_EVIDENCE.toml docs/ai/MASTER_OUTSTANDING.md docs/audit/AI_CORE_DEFENSIVE_INTELLIGENCE_WIRING_2026-10-10.md tests/unit/test_ai_core_defensive_intelligence.py
# Add only files whose measured contents changed.
git commit -m "docs: record AI Core defensive intelligence wiring evidence"
```

### Task 6: Run the full affected-flow verification and push the active branch

**Files:**
- No new product files; use all files from Tasks 1–5.

**Flow to verify:** Admin enters `/ai` → opens the AI Core card → route guard admits admin/superadmin only → `/ai-core` loads existing Presence/Workbench/Overview tabs → new defensive panels query `/api/ai-core/defensive-intelligence` → each panel reports measured/degraded/unmeasured honestly → agent refusal stays visible → existing generation, audit, capability, and route behavior remains unchanged.

- [ ] **Step 1: Run backend focused tests**

Run: `pytest tests/unit/test_ai_core_defensive_intelligence.py tests/unit/test_ai_core.py -q` (use the repository's actual existing AI Core test path if it differs).

- [ ] **Step 2: Run frontend focused tests**

Run: `cd frontend && npx tsc --noEmit && npx vitest run src/test/ai_core_page.test.tsx src/test/ai_core_defensive_panels.test.tsx src/test/bounded_agent_trace.test.tsx src/test/defender_context_panel.test.tsx src/test/nav_hub_reachability.test.ts src/test/route_guards.test.tsx`.

- [ ] **Step 3: Run repository ratchets and formatting/lint checks**

Run: `python scripts/frontend_page_shell_ratchet.py --check`, `python scripts/frontend_colour_ratchet.py --check`, `python scripts/frontend_emoji_ratchet.py --check`, `python scripts/frontend_size_ratchet.py --check`, `cd frontend && npm run lint`, and affected Python `ruff`/`black`/`mypy` checks.

- [ ] **Step 4: Run security inspection**

Confirm the changed route and components contain no arbitrary command execution, external-target network calls, secret collection, payload generation, auto-remediation, or model-promotion path.

- [ ] **Step 5: Check the final working tree and commit graph**

Run: `git diff --check`, `git status --short --branch`, and `git log --oneline --decorate -8`. Confirm documentation and code commits are present and no unrelated user changes were overwritten.

- [ ] **Step 6: Push only the prescribed active branch**

```bash
git push origin arena/79d3ab22-hopefx-ai-trading
```

Do not force-push, do not bypass hooks, and do not claim production behavior from static tests. Report the pushed commit, affected route, evidence status, and any residual unverified claims.

## Self-review and coverage

The plan preserves the existing single AI Core route and maps every approved capability to a component and a server-owned source. It does not add a standalone page, shell, or external execution capability. The explicit residuals are production deployment behavior, live provider latency, real-world detector usefulness, multi-worker durability beyond the existing repo evidence, and any future model promotion. These remain unverified rather than being presented as healthy.
