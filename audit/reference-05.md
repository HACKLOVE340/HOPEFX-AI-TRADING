# R-05 audit — OpenTerminal deep inspection — HOPEFX AI Hub

**Audit scope:** exactly R-05 from `/home/ubuntu/upload/Pasted_content_07.txt` on branch `arena/eeb9ce1b-hopefx-ai-trading`.

**Repository:** `/home/ubuntu/HOPEFX-AI-TRADING`

**Audit mode:** read-only. No code, dependency, configuration, or test files were changed. No dependencies were installed, no live provider was contacted, and no live trade or broker action was executed.

## Reference identity

The supplied reference index identifies:

- **ID:** R-05
- **Title:** `OpenTerminal — deep inspection`
- **Exact local record:** `docs/ai/research/2026-10-17/deep/05-03-open-terminal.md`
- **Upstream sources:**
  - `https://github.com/ErTasselli/OpenTerminal`
  - `https://github.com/ErTasselli/OpenTerminal/tree/aed097c680cd8ec1c391ae06966babe7d6d91fc6`

The identity and URLs are taken from `/home/ubuntu/upload/Pasted_content_07.txt:577-580`; the normalized source table also maps `ErTasselli/OpenTerminal` to R-05 at line 1239. The completion-plan evidence standard is `/home/ubuntu/upload/Pasted_content_08.txt:29-57`: every reference needs a repository-backed disposition, and documentation alone is not proof of implementation.

## Local-record result

The exact local record is **missing from this checkout**. Both `test -e docs/ai/research/2026-10-17/deep/05-03-open-terminal.md` and `git ls-files -- docs/ai/research/2026-10-17/deep/05-03-open-terminal.md` produced no record. Therefore the reference-specific findings, intended adapter boundary, and any local license/rights decision in that named record cannot be independently recovered here. This is a blocker to claiming exact parity with the deep-inspection record.

The repository does contain broader OpenTerminal research, but it is not a substitute for the missing exact record:

- `docs/ai/REFERENCE_RESEARCH.md:27-35` records the pinned revision `aed097c680cd8ec1c391ae06966babe7d6d91fc6`, identifies the patterns as provider adapter isolation, fallback, source attribution, health and latency observability, and records MIT repository licensing with separate provider/data entitlements.
- `docs/ai/research/REFERENCE_REPOSITORIES_2026-10-18.md:16,38` describes OpenTerminal as a provider-backed research/workspace reference and says deep inspection should identify reusable patterns, the license, a local adapter, tests, and readiness.
- `docs/audit/MASTER_REPOSITORY_TRUTH_AUDIT_COMPLETE_2026-10-18.md:466-477,557-560` describes the intended role as reusable widgets, provider boundaries, caching, portfolio-aware context, authenticated data access, question-centered research, and explicit attention to data sources and cache freshness.

## Capability assessed

The R-05 capability is **provider-backed research/workspace composition**, with the OpenTerminal-derived subset explicitly documented as: reusable/resizable widgets, saved layout, command palette, per-widget error isolation, value flash, provider boundaries, fallback, source attribution, authenticated data access, portfolio-aware context, caching/freshness, health, and latency observability. It is a reference pattern, not evidence that OpenTerminal itself is embedded in HOPEFX.

HOPEFX currently implements a narrower native analogue: a read-only AI Core widget workspace with an allowlisted five-widget maximum, saved order and spans, keyboard alternatives, truthful unavailable/default states, per-panel error isolation primitives, a global command palette, and live-source summaries for some widgets. The repository does **not** evidence a direct OpenTerminal dependency/import, copied OpenTerminal code, a provider adapter named for OpenTerminal, or the full provider-backed research surface.

## Repository implementation evidence

### Production widget workspace

- `frontend/src/components/ai/WidgetWorkspace.tsx:1-17,19-37` imports `react-grid-layout`, defines the eight-widget catalogue, and documents that the workspace is read-only and that edits remain a draft until a successful save.
- `frontend/src/components/ai/WidgetWorkspace.tsx:94-137` maps widgets to native AI Core sources (`council`, `capabilities`, `defensive`, `review`, `budget`) and explicitly renders unavailable/no-source values as unknown rather than zero. Source failures are shown as unavailable rather than treated as success.
- `frontend/src/components/ai/WidgetWorkspace.tsx:140-230` reads the saved layout, gates editing to `superadmin`, preserves dirty drafts, handles save success, database failure, and session expiry, and keeps failed edits visible for retry/cancel.
- `frontend/src/components/ai/WidgetWorkspace.tsx:240-304` implements add, move, resize, remove, reset, packing, responsive/narrow behavior, and keyboard-oriented state transitions. `:308` onward renders the grid, live region, controls, and notices.
- `frontend/src/pages/AICore.tsx:523-530` mounts `<WidgetWorkspace />` on the AI Core Overview tab and describes it as read-only with unknown values preserved.

### Persistence, validation, and authorization

- `ai/core/widget_layout.py:1-17` defines the fail-closed layout contract: allowlisted unique IDs, a five-widget maximum, allowed spans, invalid stored-layout fallback, and no false saved state.
- `ai/core/widget_layout.py:23-57,64-116` defines the storage key, catalogue, default layout, span validation, and saved/default/invalid source states.
- `api/ai_core_actions.py:244-303` defines `GET /api/ai-core/widget-layout` and `PUT /api/ai-core/widget-layout`, requires the `superadmin` role, reads/writes through `api.db_store`, returns an honest default note, rejects invalid layouts before storage, and returns HTTP 503 with “was not saved” when persistence refuses the write.
- `frontend/src/hooks/useApi.ts:651-656` declares the client calls to `/ai-core/widget-layout` for GET and PUT.
- `core/router_registry.py:219` imports the governed `api.ai_core_actions` router; the exact application registration is through the repository’s central router registry. The endpoint definitions themselves are in `api/ai_core_actions.py:261-303`.

### Related OpenTerminal-inspired primitives

- `frontend/src/components/CommandPalette.tsx:3,213` provides a global command palette; `frontend/src/App.tsx:38,790` mounts it. `frontend/src/test/command_palette_follows_nav.test.tsx` covers its navigation alignment.
- `frontend/src/components/panels/LivePriceTicker.tsx:232-309` provides the live ticker and guarded export; `frontend/src/components/ui/PanelErrorBoundary.tsx:21-...` and `frontend/src/components/ui/withPanelGuard.tsx:3-25` provide per-panel failure isolation. `frontend/src/pages/TradingDashboard.tsx:150-180` wraps the ticker and other panels independently.
- These primitives are native HOPEFX implementations. Repository search found no `OpenTerminal` import, package, adapter, or copied upstream source. The only direct OpenTerminal references are research/decision documents listed above.

## Routes and UI surfaces

- `GET /api/ai-core/widget-layout` — `api/ai_core_actions.py:261-284`, superadmin-only.
- `PUT /api/ai-core/widget-layout` — `api/ai_core_actions.py:287-303`, superadmin-only; persists only validated read-only widget layout metadata.
- `/ai-core` / AI Core Overview — `frontend/src/pages/AICore.tsx:523-530` mounts the workspace. The page’s route and superadmin gating are defined in the surrounding AI Core page/App route configuration; no OpenTerminal-specific route exists.
- Global command palette — mounted by `frontend/src/App.tsx:790` and implemented in `frontend/src/components/CommandPalette.tsx`.
- Trading panel/ticker surfaces — `frontend/src/pages/TradingDashboard.tsx:150-180`, `frontend/src/components/panels/LivePriceTicker.tsx`, and panel-guard files. These are adjacent primitives, not proof of OpenTerminal provider/workspace integration.

## Tests inspected

- `frontend/src/test/widget_workspace.test.tsx:57-77` tests packing, span snapping, and exact order comparison.
- `frontend/src/test/widget_workspace.test.tsx:79-209` tests non-superadmin read-only behavior, honest defaults, unreachable layout service, unknown-not-zero rendering, live source summaries, five-widget limit, remove/reset confirmation, keyboard move/resize/save, database refusal, session expiry, and Escape/focus restoration.
- `tests/unit/test_ai_core_widget_layout.py:1-18,21-83` tests validation, duplicate/unknown/limit refusal, span rules, and stored/default/invalid layout interpretation.
- `tests/unit/test_ai_core_widget_layout.py:85-146` tests GET/PUT route behavior, persistence payload, invalid-input refusal before storage, database refusal, and non-superadmin 403 for both read and write.
- `frontend/src/test/command_palette_follows_nav.test.tsx` covers the command palette’s relationship to navigation; `frontend/src/test/data_age_visible.test.tsx` and related ticker tests cover selected ticker truth behavior; these were inspected as related evidence.
- Test files were **not executed** during this audit. Their presence is test-definition evidence only; it does not establish passing unit, component, integration, browser, or live-canary behavior.

## Dependency and configuration findings

- `frontend/package.json:53` declares `react-grid-layout` `^2.3.0`; `frontend/package-lock.json:35,9419` records the resolved package entry. This is the native widget-grid dependency, not an OpenTerminal dependency.
- No tracked manifest or source file contains an OpenTerminal package/import or `ErTasselli/OpenTerminal` runtime adapter. The only repository-wide OpenTerminal matches outside this report are documentation/research references.
- The OpenTerminal research documents record MIT for the upstream repository but also state that provider/data entitlements and terms remain separate (`docs/ai/REFERENCE_RESEARCH.md:34`). No provider entitlement, upstream runtime, OpenTerminal service, or live data canary was verified.
- No new runtime requirement was inferred: the current widget workspace requires the frontend React runtime, `react-grid-layout`, authenticated AI Core API access, superadmin authorization for layout writes, and the configured database store for persistence. Live widget readings additionally require the native AI Core source endpoints/providers they call; missing sources must remain unavailable/unknown.

## Assessment

**Status: `partial`.** The branch contains a production native analogue for the widget-workspace portion of the OpenTerminal reference: `WidgetWorkspace`, saved layout GET/PUT routes, validation, superadmin authorization, truthful failure/default handling, command palette, and panel error-boundary primitives. However, R-05’s documented provider-backed research/workspace scope is broader than this layout feature. There is no direct OpenTerminal integration, provider adapter/fallback implementation identified as OpenTerminal-derived, question-centered research composition, portfolio-aware context, or reference-specific runtime evidence. The exact local R-05 record is also absent.

**Verification level: `static`.** This conclusion is based on source, route, test-definition, manifest, configuration, and documentation inspection. Tests were not run; no browser pass, provider canary, authenticated data-source check, cache-freshness/latency canary, or live runtime evidence exists in this audit.

## Missing work and blockers

1. Restore or supply `docs/ai/research/2026-10-17/deep/05-03-open-terminal.md`; without it, the exact deep-inspection findings and intended adapter boundary cannot be verified locally.
2. Decide whether R-05 is intentionally a patterns-only/native-reimplementation reference or whether HOPEFX requires a bounded provider-backed research adapter. Current repository evidence supports the former only; no OpenTerminal runtime integration is present.
3. If the broader capability is required, add a reviewed adapter boundary for provider selection/fallback, source attribution, authentication/tenant scope, cache freshness, health/latency evidence, portfolio context, and explicit failure states. Keep it read-only and behind existing authorization; do not infer trading or risk authority from research data.
4. Add tests for any adapter and route integration, including provider unavailable/fallback, stale cache, source attribution, unauthorized access, tenant/account scope, timeout, and no-false-success behavior.
5. Execute the focused frontend/Python tests in an environment with already-declared dependencies and record results. No test execution evidence is available from this audit.
6. Run a non-trading provider/data canary only when intentional credentials and infrastructure are supplied; verify source, freshness, latency, fallback, authorization, and failure visibility. No such canary was run.
7. Preserve MIT attribution and separately review any market-data/provider terms before reusing upstream code or provider integrations. No upstream code was copied in this audit.

## Structured row

```json
{"id":"R-05","title":"OpenTerminal — deep inspection","local_record":"docs/ai/research/2026-10-17/deep/05-03-open-terminal.md (missing from checkout; not tracked)","upstream_sources":["https://github.com/ErTasselli/OpenTerminal","https://github.com/ErTasselli/OpenTerminal/tree/aed097c680cd8ec1c391ae06966babe7d6d91fc6"],"capability":"Provider-backed research/workspace composition: reusable/resizable widgets, saved layout, command palette, per-widget error isolation, value freshness/source attribution, provider boundaries and fallback, authenticated data access, portfolio-aware context, caching, health, and latency observability. HOPEFX currently provides a narrower native read-only AI Core widget workspace and related UI primitives, not OpenTerminal integration.","implementation_paths":["frontend/src/components/ai/WidgetWorkspace.tsx:1-17,19-37,94-137,140-230,240-304","ai/core/widget_layout.py:1-17,23-116","api/ai_core_actions.py:244-303","frontend/src/pages/AICore.tsx:523-530","frontend/src/components/CommandPalette.tsx:3,213","frontend/src/components/panels/LivePriceTicker.tsx:232-309","frontend/src/components/ui/PanelErrorBoundary.tsx","frontend/src/components/ui/withPanelGuard.tsx","docs/ai/REFERENCE_RESEARCH.md:27-35","docs/ai/research/PINNED_REFERENCE_GAP_MAP_2026-10-23.md:93-100"],"routes":["GET /api/ai-core/widget-layout — api/ai_core_actions.py:261-284, superadmin-only","PUT /api/ai-core/widget-layout — api/ai_core_actions.py:287-303, superadmin-only","AI Core Overview /ai-core — frontend/src/pages/AICore.tsx:523-530","Global command palette mounted at frontend/src/App.tsx:790","No OpenTerminal-specific route or adapter route was found"],"tests":["frontend/src/test/widget_workspace.test.tsx:57-209 — layout helpers, role gating, default/error/unknown states, live summaries, add/remove/reset, save refusal, session expiry, keyboard/focus behavior","tests/unit/test_ai_core_widget_layout.py:1-146 — validation, persistence, route responses, refusal-before-storage, database failure, and 403 authorization","frontend/src/test/command_palette_follows_nav.test.tsx — command palette/navigation relationship","frontend/src/test/data_age_visible.test.tsx and related ticker tests — adjacent ticker truth behavior","Tests were inspected but not executed; no passing runtime result is claimed"],"runtime_requirements":["Frontend React runtime with react-grid-layout ^2.3.0 declared in frontend/package.json:53 and resolved in frontend/package-lock.json:35,9419","Authenticated AI Core API access; superadmin role required for layout read/write by api/ai_core_actions.py:252,261-303","Database/configuration store reachable for saved layout persistence via api.db_store.db_get/db_set","Native AI Core source endpoints/providers reachable for live widget readings; absent sources remain unknown/unavailable per WidgetWorkspace.tsx:117-137","For the broader OpenTerminal capability: intentional provider/data credentials and entitlement review, cache/freshness/latency observability, and a non-trading canary are still required; none is evidenced"],"status":"partial","verification_level":"static","missing_work":["Restore the exact local R-05 record and its intended capability/license decision","Decide whether patterns-only native reimplementation is sufficient or a bounded provider-backed adapter is required","If required, implement provider isolation/fallback, source attribution, authenticated tenant/account scope, cache freshness, health/latency evidence, and read-only research composition","Add and run adapter/route/integration tests plus provider failure, stale-cache, authorization, and no-false-success coverage","Run a browser pass and non-trading provider canary when infrastructure and credentials are intentionally available","Complete MIT attribution and provider/data entitlement review before any upstream reuse"],"blockers":["Exact local record docs/ai/research/2026-10-17/deep/05-03-open-terminal.md is missing","No direct OpenTerminal dependency, import, adapter, or runtime/provider evidence exists","Focused tests were inspected but not executed","No browser, provider, cache-freshness, latency, or live-canary evidence exists"],"evidence_summary":"R-05 is partially represented by a native, read-only AI Core widget workspace with saved layout persistence, strict allowlist/size validation, superadmin authorization, truthful default/unavailable/database/session failure states, command palette, and panel error boundaries. Evidence: frontend/src/components/ai/WidgetWorkspace.tsx; ai/core/widget_layout.py; api/ai_core_actions.py:244-303; frontend/src/pages/AICore.tsx:523-530; frontend/src/test/widget_workspace.test.tsx; tests/unit/test_ai_core_widget_layout.py. The repository’s own OpenTerminal research defines a broader provider-backed research/workspace pattern (docs/ai/REFERENCE_RESEARCH.md:34; docs/audit/MASTER_REPOSITORY_TRUTH_AUDIT_COMPLETE_2026-10-18.md:466-477,557-560), but no direct OpenTerminal integration or provider canary is present, and the exact local record is absent. Therefore status is partial and verification is static; no runtime or trading capability is claimed."}
```
