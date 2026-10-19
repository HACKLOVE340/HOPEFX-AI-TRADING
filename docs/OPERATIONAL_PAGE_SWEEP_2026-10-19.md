# Arena Operational Page Sweep

**Review date:** 2026-10-19  
**Scope:** Canonical page operation, truthful state handling, route ownership, redirects, guards, and compatibility aliases across the supplied regional audits.  
**Primary authority:** `frontend/src/App.tsx` (runtime route authority), `frontend/src/components/sidebar/navConfig.ts` (discoverability), and the institutional audit.  
**Important limitation:** This is a source-and-test synthesis. No live authenticated browser/backend sweep was executed for this review. Statements that tests passed refer to the focused tests reported by the supplied audits; they are not a claim that this review ran a live environment.

## Executive decision

Arena has a broad, mostly real route surface. The central failure mode is no longer “route points to nothing”; it is **a page that looks empty, unavailable, or successful when a read is still pending or has failed**, plus a small number of **wrong security boundaries** and **summary pages presented as independent workspaces**.

The highest-risk route failures are:

1. **`/news`** — productive component, but publicly mounted without `AuthGuard`/`SubscriptionGate` even though it is advertised with authenticated analytics destinations.
2. **`/upgrade`** — documented as the authenticated in-app upgrade route, but mounted without `AuthGuard`; anonymous direct access is allowed.
3. **`/onboarding`** — publicly registered while its completion flow calls authenticated backtest and paper-trading APIs.
4. **`/mobile-app`** — institutional policy says it should be a compatibility alias to `/mobile`, but it currently mounts a second full page. The mobile canonical decision conflicts with the current API-mount constraint and must be resolved explicitly.
5. **False-empty/error ambiguity** — notably `/bot`, `/portfolio`, `/risk-calculator`, `/tca`, `/transparency`, `/teams`, `/chat`, `/2fa-setup`, `/mobile`, and several admin dashboards.

The route inventory in `audit-2026-10/routes.tsv` is stale: it omits nested intelligence routes and `/mobile-app`, and it does not reliably distinguish current in-place pages from aliases. It must not be used as the denominator for release acceptance until regenerated from `App.tsx` with nested, detail, alias, guard, and policy metadata.

## 1. Exact route classification

Classification follows the supplied standalone route evidence, with the institutional requirement that a page must distinguish loading, successful result, successful empty, error/denied, and (where applicable) not-found states. A route with a productive component but a security-boundary failure is **DEAD/FAIL** for operational acceptance. A route with a useful surface but a material state-honesty or independent-operation gap is **PARTIAL**.

### PRODUCTIVE

These routes have an owned surface, real API-backed read/action behavior or document operation, and the supplied evidence reports meaningful result/loading/empty/error/denied handling. Focused tests cited by the audits passed where noted; this does not imply live backend execution.

**Public/auth and core:**

- `/`
- `/landing`
- `/login`
- `/register`
- `/forgot-password`
- `/reset-password`
- `/pricing`
- `/terms`
- `/risk-disclosure`
- `/privacy`
- `/system-status`
- `/dashboard`

**Execution, records, and portfolio:**

- `/trade`
- `/trading` — in-place compatibility twin, not an alias under the required taxonomy because it does not redirect.
- `/orders`
- `/orders/:id`
- `/positions/:id`
- `/performance`
- `/pnl`
- `/correlation`
- `/prop-firm`
- `/alerts`
- `/alerts/:id`
- `/journal`
- `/journal/:id`

**Markets and research:**

- `/watchlist`
- `/calendar`
- `/indicators`
- `/research`
- `/geopolitical`
- `/replay`
- `/ai-chart`
- `/ai-chart-dashboard`

**AI and strategy:**

- `/intelligence`
- `/intelligence/ask`
- `/intelligence/signals`
- `/intelligence/model-health`
- `/intelligence/agents`
- `/intelligence/strategy-lab`
- `/intelligence/markets`
- `/intelligence/visualizations`
- `/intelligence/hologram`
- `/intelligence/vision`
- `/intelligence/operations`
- `/intelligence/capabilities`
- `/intelligence/tools`
- `/intelligence/jobs`
- `/intelligence/memory`
- `/intelligence/usage`
- `/intelligence/actions`
- `/intelligence/evals`
- `/ai-assistant`
- `/ai-strategy`
- `/strategy-builder`
- `/pattern-detector`
- `/backtest`
- `/ab-testing`
- `/nuclear`

**Collaboration and community:**

- `/signals`
- `/copy-trading`
- `/marketplace`
- `/leaderboard`
- `/affiliate`

**Account and customer operations:**

- `/profile`
- `/profile/:id`
- `/wallet`
- `/sub-accounts`
- `/checkout`
- `/settings`
- `/notifications`
- `/support`
- `/kyc`
- `/docs`

**Admin, operations, and governance:**

- `/operations`
- `/observability`
- `/ml-ops`
- `/ai-core`
- `/ai-operations`
- `/support-console`
- `/whitelabel`
- `/master-control`
- `/step-up` — productive as a bounded admin read-only/step-up surface, but its policy mismatch is listed below.
- `/security`
- `/auto-heal`
- `/reliability`
- `/audit`
- `/alerting/fired/:eventId`
- `/alerting/rules/:ruleId/incidents`

### PARTIAL

These routes exist and do useful work, but fail at least one part of the canonical-page contract. Most defects are failed reads rendered as normal empties, not absence of a page.

- `/bot` — no explicit initial status/book loading; null/empty arrays can appear as “no signals/no orders/no book”; partial endpoint failures are not preserved individually.
- `/portfolio` — account/performance/positions hook errors are not surfaced; skeletons, dashes, or empty-looking positions can mask a failed read.
- `/risk-calculator` — history failures (including 403/5xx/network) are collapsed to `[]`, producing a false “No saved calculations”.
- `/tca` — React Query `isError/error` is ignored; failed report/records/alerts/stats reads can become empty records and zero KPI fallbacks.
- `/transparency` — the page is useful and intentionally public, but `Promise.allSettled` only exposes an error when every source fails; an admin-only audit-log 403 can silently appear as an empty audit list. Overall classification is PARTIAL despite an admin audit describing the page as productive.
- `/intelligence/replay` — static governance/replay summary and links; it does not query/run replay or render measured replay results.
- `/intelligence/risk` — policy summary with disabled action; no independent risk/governance operation.
- `/intelligence/approvals` — safe-platform overview/projection; no approval queue retrieval, decision, or inspection operation of its own.
- `/walk-forward` — loads existing latest/run-ID results with retry, but has no walk-forward run/configuration POST; it sends users to `/backtest`.
- `/teams` — list/detail/performance failures are indistinguishable from empty/no-performance states.
- `/chat` — room/message load failures are converted to empty arrays, with no load error or retry.
- `/account` — authenticated hub/directory; its live board is useful but the principal content remains a card directory rather than one independently owned account operation.
- `/2fa-setup` — failed `/2fa/status` defaults to `{enabled:false}`, so a failed read can claim “2FA is DISABLED”.
- `/mobile` — board distinguishes failed sessions, but the lower session panel can still say “No active mobile sessions”; config failure is also not propagated consistently.

The collaboration block’s supplied verdict says “4 PRODUCTIVE, 3 PARTIAL,” while its listed standalone route statuses sum to **5 PRODUCTIVE and 2 PARTIAL** (`/signals`, `/copy-trading`, `/marketplace`, `/leaderboard`, `/affiliate` versus `/teams`, `/chat`). This synthesis uses the route-level standalone evidence and records the count discrepancy rather than inventing a third partial route.

### ALIAS / COMPATIBILITY

These are documented compatibility destinations whose canonical owner is elsewhere. Redirect aliases preserve query/hash where the supplied evidence says `CanonicalRedirect` does so.

- `/home` → `/dashboard`
- `/status` → `/system-status`
- `/ai-charts` → `/ai-chart`
- `/risk-calc` → `/risk-calculator`
- `/feed` → `/signals`
- `/social` → `/signals`
- `/social-feed` → `/signals`
- `/audit-log` → `/audit`
- `/system-reliability` → `/reliability`
- `/superadmin` → `/master-control` as a documented compatibility wrapper sharing the guarded component; current behavior preserves the incoming URL rather than issuing a URL redirect.

`/trading` is deliberately **not** classified as ALIAS: it mounts `Trade` in place and does not redirect. `/mobile-app` is also not currently an alias; it is classified DEAD/FAIL below because the institutional policy requires it to become one.

### DEAD/FAIL

These routes have a concrete route/security/policy failure even though their rendered component may contain useful behavior.

- `/news` — mounted without `AuthGuard` or `SubscriptionGate`; anonymous direct access can mount the page and issue news API calls.
- `/upgrade` — documented as authenticated in-app upgrade, but mounted as bare `PricingPage`; anonymous direct access is allowed.
- `/onboarding` — publicly mounted while its flow calls authenticated `/backtesting/run` and `/trading/paper/start` operations.
- `/mobile-app` — current duplicate full page violates the institutional canonical policy (`/mobile` owner, `/mobile-app` compatibility alias); route policy and focused-test policy are contradictory.

## 2. Highest-risk broken pages

### P0 — security boundary and wrong-owner failures

1. **`/news`**: this is the clearest concrete exposure. The component’s loading/error/empty logic is not the issue; the route boundary is. Anonymous direct URL access must fail closed before protected reads.
2. **`/upgrade`**: direct anonymous access contradicts the documented authenticated Upgrade Plan contract. Public catalogue behavior belongs at `/pricing`; in-app upgrade belongs at `/upgrade`.
3. **`/onboarding`**: anonymous users can reach a workflow whose mutations are authenticated backtest and paper-trading actions. Guard before the first action and preserve `location.state.from`.
4. **`/mobile-app`**: two browser owners create inconsistent bookmarks, route metadata, tests, and API-boundary assumptions. Do not silently pick an inverse policy; settle the canonical browser/API mount decision first.

### P1 — false empty or false disabled states in loss-, money-, or control-sensitive workflows

- **`/bot`**: false “no signals/no orders/no book” while reads are pending or partially rejected.
- **`/portfolio`**: failed account/performance/positions reads can look like a blank account.
- **`/risk-calculator`** and **`/tca`**: failed history/report reads become normal empty/zero states, undermining risk and execution-quality decisions.
- **`/transparency`**: public metrics/decisions can look complete while the admin audit source is denied or unavailable.
- **`/2fa-setup`**: failed status can report security disabled; this is an unsafe default.
- **`/mobile`**: board and lower panel disagree about failed sessions.
- **`/teams`** and **`/chat`**: collaboration users cannot distinguish outage from no data.

### P1 — advertised operation not actually owned by the canonical route

- **`/intelligence/replay`**, **`/intelligence/risk`**, and **`/intelligence/approvals`** are summaries/directories under names that imply operational work.
- **`/walk-forward`** is read-only despite the page name and the surrounding workflow implying execution.
- **`/account`** is a useful hub but not proof that each account child operation is represented independently.

## 3. Hubs/directories versus productive surfaces

### Explicit hubs/directories

`App.tsx` explicitly mounts one `Hub` component for:

- `/ai`
- `/analytics`
- `/community`
- `/account`
- `/operations`

The institutional audit reports five hub routes organizing 57 destinations. These are orientation surfaces and should not be counted as substitutes for the child pages. `/account` is specifically PARTIAL under this sweep because its live board sits above a principal `SubPageGrid` directory.

### Summary/directory-like canonical pages

The following are not empty or broken, but their names overstate independent operation:

- `/intelligence/replay`: summary/link panel, not replay execution.
- `/intelligence/risk`: static policy/control summary, not risk analysis.
- `/intelligence/approvals`: safe-platform projection, not an approval queue.
- `/walk-forward`: result reader without a run operation.
- `/account`: account hub/directory.

`/operations` is **not** classified as a hub-only failure: its `OperationsConsole` performs live reads and pause/resume controls above the cards. `/master-control` is the canonical superadmin control plane with query-driven sections and actions, not merely a directory.

### Intentional record/detail or contextual navigation

These are not redirect defects and should remain durable:

- List → record: `/orders/:id`, `/positions/:id`, `/alerts/:id`, `/journal/:id`, `/profile/:id`, `/alerting/fired/:eventId`.
- Contextual actions such as Trade, Calendar Plan Trade, chart-to-Trade, Watchlist rows, replay session selection, research notebook selection, and links from transparency to a trade ticket.
- `/settings?tab=...` deep links and `/master-control?section=...` section state.

## 4. Guard, role, plan, and security findings

### Current positive pattern

- Most customer canonical routes use `gated(...)`, which composes `AuthGuard` and `SubscriptionGate`. A plan denial stays on the requested URL as an in-place upgrade wall; a CTA may intentionally navigate to `/pricing`.
- Admin routes use `adminOnly(...)`; superadmin control routes use `superAdminOnly(...)`. The supplied admin evidence reports explicit denied/read-only states rather than page replacement.
- `leaderboard` and `marketplace` are intentionally public read-only previews. `docs`, legal pages, landing, pricing, and public status are also intentionally public.
- `/checkout`, `/2fa-setup`, `/notifications`, `/support`, `/kyc`, `/chat`, `/ai-assistant`, and `/mobile` are explicitly AuthGuard-protected.
- `/profile/:id` supports public/other-trader detail semantics; own-profile behavior is expected to return to the guarded `/profile` surface.

### Concrete guard/policy defects

- **`/news` is unguarded** despite being in the authenticated analytics navigation family.
- **`/upgrade` is unguarded** despite the documented authenticated Upgrade Plan contract; public pricing is `/pricing`.
- **`/onboarding` is unguarded** despite authenticated trading/backtest mutations.
- **`/mobile-app` has no canonical alias implementation**, and route/test/API policy contradict each other.
- **`/transparency` is public while `/audit-log` requires admin**. The product must either document this split and expose per-source denied/unavailable state, or guard analytics appropriately.
- **`/step-up` is admin-open but its challenge/proof APIs are superadmin+2FA**. Decide whether admin read-only policy is intentional or make the route superadmin-only.
- The institutional audit also flags metadata/policy alignment for `/whitelabel`, hub card filtering, role/plan orthogonality, and exact segment-aware active matching. Navigation visibility is not security; backend and route guards remain authoritative.

## 5. Prioritized implementation plan

### Changes safe to implement now

These changes do not require changing the product promise; they make the existing promise truthful and testable.

#### P0 — close known route-boundary failures

1. **Guard `/news`** with the same authenticated route helper used by its analytics siblings. Add a direct anonymous-route test proving `NewsSentiment` does not mount and `newsApi` is not called.
2. **Guard `/upgrade`** with `AuthGuard`; retain `/pricing` as the public catalogue. Add anonymous and authenticated direct-route tests and verify plan CTA destinations.
3. **Guard `/onboarding`** before protected operations. Preserve `location.state.from`; add direct anonymous denial and authenticated step/mutation tests.
4. **Do not count `/mobile-app` as an operational owner** in route acceptance. Add a failing contract test now that states the intended canonical decision and prevents a second owner from silently persisting.

#### P1 — make failed reads distinguishable from empty reads

5. **Bot operations:** add independent `statusLoading/bookLoading`, loaded flags, per-endpoint errors, partial-success preservation, and retry controls. Render empty copy only after its corresponding read has completed.
6. **Portfolio:** expose account/performance/positions query errors and retry/denied states; preserve successful panels during partial failure.
7. **Risk Calculator:** retain `historyLoadErr`/status rather than catching every history failure as `[]`; distinguish no saved calculations from unavailable/403.
8. **TCA:** consume `isError/error` for all queries; render per-source unavailable/denied states and never substitute zero KPIs for a failed report.
9. **Transparency:** reduce `Promise.allSettled` into named source states; preserve successful metrics/decisions, identify audit-log 403/unavailable, and expose retry per source.
10. **Teams and Chat:** add list/detail/performance and room/message error states with retry; reserve “No teams yet” and “No messages yet” for successful zero-row responses.
11. **2FA:** make `/2fa/status` tri-state (`loading`, `ready`, `error/unknown`); never default a failed status read to disabled, and disable setup/disable actions until status is known.
12. **Mobile:** propagate `sessionsFailed` and config failure into the lower panels, not only the board; show retryable unknown/error state instead of “No active mobile sessions” after a failed read.

#### P1 — harden partial-failure handling in admin/control pages

13. Introduce a shared named-result reducer for `Promise.allSettled` in **AdminPanel, Observability, Transparency, and AutoHealDashboard**. Clear or mark only the failed slice, preserve successful slices, and show endpoint-specific retry/unavailable state.
14. Change **SecurityDashboard** alert loading to return a typed failure instead of `[]`; display alert-panel error independently of overall security metrics.
15. Add the missing direct-route tests for `/alerting/rules/:ruleId/incidents` (success, 404, 403, 503, measured zero) and route-level tests for `/superadmin` compatibility behavior.

#### P2 — repair state honesty and route contracts in productive pages

16. **Custom Indicators:** retain saved-list error, loading, explicit “No saved indicators,” and retry; do not hide provenance behind an empty list.
17. **Research:** surface notebook/template `isError/error` and create mutation failure; keep enterprise denial and superadmin run denial explicit.
18. **Geopolitical:** make reload refetch assessment and world-monitor; add World Monitor retry.
19. **AI Chart Dashboard:** distinguish loading, unavailable/error, and ready for regime/brain-state header data, with retry.
20. **Strategy Builder:** inspect server `success/status`; render HTTP-200 structured refusal as refusal rather than `Deployed ...` fallback. Add a `success:false` regression test.
21. **A/B Testing:** add explicit successful-empty history state. Replace the hardcoded strategy list when a backend registry contract is available; until then, document the limitation.
22. **Marketplace/Social/Copy Trading:** surface auxiliary my-listings/subscription/stats failures; show social mutation/comment errors; consume `?trader=` in Copy Trading to preserve intentional context.
23. **Active matching and links:** switch prefix matching to exact segment-aware matching so `/trade` does not activate `/trading` and `/ai` does not activate `/ai-chart`; canonicalize internal links to `/trade`, `/system-status`, `/master-control`, `/reliability`, `/audit`, etc.

#### P2 — inventory and regression gates

24. Regenerate `audit-2026-10/routes.tsv` from `App.tsx` with nested routes, index routes, details, aliases, canonical target, guard/role/plan, feature key, and source hash.
25. Add a table-driven alias matrix for `/home`, `/status`, `/ai-charts`, `/risk-calc`, `/feed`, `/social`, `/social-feed`, `/audit-log`, and `/system-reliability`, asserting target, replace behavior, guard parity, and query/hash preservation.
26. Add an authenticated route matrix for all scoped canonical paths, mocking guards and APIs to assert direct URL identity, intended action/data load, loading, result, empty, error, denied, and no unexpected `Navigate`. Retain the intentional `/orders` row → `/orders/:id` assertion.
27. Add route metadata tests that ensure hidden staff/superadmin destinations do not leak through hubs/search/favorites/recents and that role predicates match sidebar predicates.

### Changes requiring product or backend decisions

1. **Mobile canonical policy:** choose one coherent contract: institutional decision `/mobile` browser canonical and `/mobile-app` redirect alias, or the inverse if the `/mobile` API mount cannot move. Then update `App.tsx`, `RouteMetadata`, tests, API boundary, and internal links in one change set. Do not leave two page owners.
2. **`/intelligence/replay`:** decide whether the route is a real replay workspace. If yes, add replay regime/history reads, bounded replay/stress mutations, polling, result/refusal/empty/error states, and keep links secondary. If no, rename/relabel it as a governance summary and remove the independent-operation promise.
3. **`/intelligence/risk`:** decide whether to build a risk/governance query and read-only checks or relabel/remove it from the canonical workspace catalogue.
4. **`/intelligence/approvals`:** decide whether approval queue retrieval and decision/inspection belong here. If yes, add the queue/mutation APIs and states; if no, rename it as a safe-platform overview and make `/ai-operations` the explicit lifecycle owner.
5. **`/walk-forward`:** decide whether it owns a walk-forward run. If yes, implement `backtestExtApi.walkForwardRun`, pending polling, result/refusal/empty/error, and optional links to `/backtest`; if no, relabel it as a result viewer.
6. **Transparency access model:** choose public analytics with named admin-audit denial, or make the whole route authenticated/admin-gated. The backend policy and UI contract must agree.
7. **`/step-up` policy:** either make the route superadmin-only to match challenge/proof APIs, or formally approve an admin presence-proof/read-only flow with matching backend policy and metadata.
8. **A/B strategy registry:** agree on a backend registry endpoint and ownership so the UI can stop relying on a client-hardcoded `STRATEGIES` array.
9. **Account hub strategy:** decide whether `/account` remains a navigation hub (and is documented as such) or becomes a true account workspace with owned account actions/results. Do not use its child cards as evidence of independent page ownership.
10. **Route-level product taxonomy:** ratify whether same-component in-place compatibility twins such as `/trading` and `/superadmin` remain supported as non-redirect wrappers, or whether all compatibility destinations must canonical-redirect. The current audit taxonomy treats documented redirect aliases differently from in-place twins.

## Acceptance gates for release

A route is accepted as canonical only when:

- a direct URL mounts the intended owner under the correct auth/role/plan policy;
- the URL remains in place unless the destination is a documented compatibility alias;
- reads distinguish pending, successful empty, successful result, 403/denied, not-found, and generic failure;
- partial failures name the failed source and preserve successful sources;
- actions show pending, success, refusal, and failure without fabricating a result;
- detail routes retain ownership and not-found semantics;
- tests cover direct route entry and the state matrix, not only component happy paths;
- route inventory, navigation metadata, aliases, and internal links agree.

## Bottom line

Arena is closer to an operational product than a route-count audit suggests: most canonical routes are real, guarded surfaces with focused evidence. The release blockers are concentrated and actionable: fix the four wrong-boundary/alias routes first, then eliminate false-empty states in money/risk/security-sensitive pages, then decide which summary pages are truly meant to become independent operations. The safest near-term strategy is to preserve URLs and existing productive surfaces while making state provenance, access policy, and canonical ownership explicit.

## P0 implementation checkpoint — 2026-10-19

The following route-boundary fixes were implemented after the specialist sweep:

- `/news` now mounts behind `AuthGuard` before its authenticated analytics reads.
- `/upgrade` now mounts behind `AuthGuard`; public catalogue behavior remains at `/pricing`.
- `/onboarding` now mounts behind `AuthGuard` before its authenticated backtest and paper-trading mutations.
- `/mobile` is the canonical browser page; `/mobile-app` now uses the query/hash-preserving `CanonicalRedirect` compatibility component and is registered in `RouteMetadata.CANONICAL_ALIASES`.
- Navigation contract tests now assert all four boundaries and mobile ownership.

Validation for this checkpoint: TypeScript typecheck passed, the focused route/guard/mobile suite passed (5 files, 33 tests), production build passed, and `git diff --check` passed. The remaining P1 state-honesty and independent-operation gaps listed above still require page-level implementation work; this checkpoint does not claim a live authenticated backend sweep.
