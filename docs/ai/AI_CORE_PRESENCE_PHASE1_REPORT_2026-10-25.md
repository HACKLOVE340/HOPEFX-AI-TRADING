# AI Core Presence — Phase 1 Evidence Report

Date: 2026-10-25  
Baseline: latest selected `arena/*` branch in `HACKLOVE340/HOPEFX-AI-TRADING`  
Specification: `/home/ubuntu/upload/Pasted_content_04.txt` (read in full: 1,578 lines)

## Scope

This phase makes the AI Core Presence snapshot server-owned for risk and market evidence. It does not claim that the entire AI Core, every page, every provider, or every capability is complete. The Presence surface now consumes measured risk and market contracts rather than permanent placeholder `unknown` blocks. During final verification, the market reader was corrected to use the repository's canonical `data_layer.quotes.get_display_quote` accessor, and the account-risk path was upgraded to resolve the authenticated user's canonical live account (or isolated paper account) through `core.account_registry` rather than reading the process-wide broker directly.

## Decisions applied from the supplied specification

- Evidence is separated from presentation. The visual Presence scene is not treated as proof that a provider answered, a trade ran, or a risk check passed.
- Every block retains `status`, `value`, `source`, `observed_at`, `age_s`, `ttl_s`, `freshness`, and `reason_codes`.
- Risk headroom is derived only from measured daily-loss and max-drawdown percentages and their positive limits. Missing measurements remain absent; they are not converted to zero or full headroom.
- Market state is read through the data-layer public surface and reports healthy, degraded, or unavailable. A read failure is not reported as healthy and is not hidden behind an empty panel.
- Existing authorization and route names are preserved. The Presence endpoint remains a read-only AI Core capability.
- The frontend reference artwork remains presentation only; live state overlays and the server snapshot are the evidence source.

## Changed implementation

| Area | File | Change | Evidence state |
|---|---|---|---|
| AI Core API | `api/ai_core.py` | Added bounded risk-headroom join and data-layer market freshness reader to `/api/ai-core/presence`. | Implemented and unit-tested |
| AI Core API tests | `tests/unit/test_ai_core_surface.py` | Replaced the old permanent-unknown assertions with measured risk and explicit market outage/degraded assertions. | Passing |
| Presence UI contract test | `frontend/src/test/presence_reference_cards.test.tsx` | Updated a stale source-contract assertion to include the approved reference-artwork gate. | Passing |
| Earlier Presence/UI work | `frontend/src/components/ai/PresencePanel.tsx`, `frontend/src/hooks/useApi.ts`, `frontend/src/hub/PresencePicture.{tsx,css}`, `frontend/src/hub/PresenceStage.tsx`, `frontend/src/pages/AICore.tsx`, `ai/policy/roles.py` | Preserved from the earlier implementation phase; these changes are included in the arena working tree and must be reviewed together before push. | Focused tests passing; full-system status remains partial |

## Data-source and freshness matrix

| Evidence | Canonical source | Presence behavior on success | Failure behavior |
|---|---|---|---|
| Risk limits and drawdown | `/api/risk/prop-firm-status` | Calculates nearest remaining fraction from daily loss and maximum drawdown limits. | `unknown` with `risk_snapshot_unavailable`; no fabricated headroom. |
| Account/risk snapshot | `api.trading.get_account_risk_snapshot()` via `/api/trading/risk` | Resolves the authenticated user's account through `AccountRegistry`, reads live balance/equity/margin/P&L/positions/equity-history/kill-switch state, and records whether the account is isolated. | Explicit degraded/unavailable reason; never falls back from a failed per-user paper account to another user's book. |
| Market freshness | `data_layer.orchestrator.get_feed_outage_status()` plus `data_layer.quotes.get_display_quote("XAUUSD")` | Reports healthy only when the supervisor is healthy and the quote is live; degraded when stale/partial; unavailable during feed outage. | Explicit `unavailable` with `market_snapshot_unavailable`; no silent success. |
| Presentation artwork | `frontend/public/hub/ai-core-presence.webp` | Visual reference only. | Never used as operational evidence. |

## Validation evidence

### Passing

- Backend syntax: `python3 -m py_compile api/ai_core.py tests/unit/test_ai_core_surface.py`
- Backend AI Core surface tests: `python3 -m pytest -q tests/unit/test_ai_core_surface.py` — **62 passed**
- Backend AI Core plus trading E2E: `python3 -m pytest -q tests/unit/test_ai_core_surface.py tests/e2e/test_trading_flow.py` — **74 passed**
- Core account/risk/execution regression suite, including the new live provider: `python3 -m pytest -q tests/unit/test_account_risk_snapshot_provider.py tests/unit/test_ai_core_surface.py tests/unit/test_account_stats_are_nullable.py tests/unit/test_account_read_paths_are_coherent.py tests/unit/test_account_isolation.py tests/unit/test_trading_route_safety_parity.py tests/unit/test_kill_switch_integration.py tests/unit/test_order_gateway_integration.py` — **137 passed**
- Risk/data integration selection: `python3 -m pytest -q tests/integration/test_api_routing.py tests/integration/test_compliance_risk.py tests/e2e/test_trading_flow.py` — **12 passed, 2 skipped**
- Latest broader integration/E2E run: **288 passed, 21 failed, 42 errors, 13 skipped**. The 21 failures are auth-service initialization failures that prevent registration, so dependent billing/trading E2E cases do not reach their target assertions. The 42 errors are repository integration setup failures caused by missing `aiosqlite`.
- Frontend typecheck: `npm run typecheck` — **passed**
- Focused frontend Presence/AI Core suite — **282 passed across 19 files**
- Full frontend Playwright browser suite: `npm run test:e2e` — **45 passed**; API calls were intentionally unavailable in the sandbox, so the specs exercised the UI's unauthenticated/loading fallback paths.
- Frontend production build: `npm run build` — **passed**
- `git diff --check` — **passed**

### Full-suite result

After installing the declared test dependencies needed for collection, `python3 -m pytest -q` completed with **29,739 passed, 282 failed, 129 collection errors, 84 skipped, and 1 xfailed**. The failed/error set includes broad pre-existing or environment-dependent areas: optional ML providers (`xgboost`, `lightgbm`, `hmmlearn`), telemetry packages, database drivers, GraphQL, migration expectations, and unrelated baseline behavior. The full suite is therefore **not a clean pass** and is not evidence that the whole repository is production-ready.

### Not yet verified in this phase

- A live browser session authenticated against a running backend with real provider credentials; the browser suite itself passed 45/45 against the frontend dev server, but backend proxy calls were refused in this sandbox.
- A real market provider returning a fresh XAUUSD tick through production infrastructure.
- A clean full repository backend suite; the exact non-passing counts are recorded above.
- The generated `ai-core-presence-startup-preview.png` is a deterministic visual mockup, not a live telemetry capture; its healthy labels are illustrative until the Presence endpoint supplies current evidence.

## Classification

- **Verified:** server endpoint shape, measured risk headroom derivation, canonical per-user/live account-risk provider, explicit market outage semantics, focused Presence UI contracts, frontend typecheck, production build, and browser UI fallback paths.
- **Partially verified:** end-to-end live Presence dashboard behavior; current tests exercise the application test client and focused UI contracts, not a credentialed production feed/browser session. The sandbox correctly reports risk as `degraded` when the account snapshot is unavailable and market as `unavailable` during feed outage.
- **Blocked:** production-provider freshness and authenticated browser verification in this sandbox.
- **Failed:** the repository-wide suite is non-green as recorded above; no focused Presence or AI Core failure remains after the quote-accessor correction.
- **Not implemented in this phase:** the remaining AI Core modules/pages and the complete evidence matrix required by the master specification.

## Reference use and rights boundary

No external project code, asset, model, or dependency was copied or installed for the backend evidence join. The visual Presence work uses the user-supplied HOPEFX artwork and existing repository assets. External references remain patterns only; HOPEFX route, authorization, risk, freshness, audit, and trading contracts remain authoritative.

Reference: R-07 — D-ID Agents — deep inspection for HOPEFX AI Hub  
Local evidence: referenced by the supplied index as `docs/ai/research/2026-10-17/deep/07-07.md` (record is not present in this checkout; no D-ID code was used)  
Upstream source: https://github.com/de-id/agents-sdk  
Evidence level: source  
Use in HOPEFX: reject for this backend phase; presentation/agent references do not establish operational evidence  
Rights action: unresolved for this phase; no code or assets redistributed  
HOPEFX validation still required: yes

Reference: R-11 — Three.js — HOPEFX AI Hub deep inspection  
Local evidence: referenced by the supplied index as `docs/ai/research/2026-10-17/deep/11-31.md` (record is not present in this checkout; no new Three.js code was added in this phase)  
Upstream source: https://github.com/mrdoob/three.js/blob/dev/LICENSE  
Evidence level: source  
Use in HOPEFX: bounded dependency / existing UI only; not used as backend truth  
Rights action: license reviewed in the supplied reference index; no new redistribution in this phase  
HOPEFX validation still required: yes

Reference: R-13 — WAI-ARIA Authoring Practices Guide  
Local evidence: referenced by the supplied index as `docs/ai/research/2026-10-17/deep/13-67.md` (record is not present in this checkout; existing dialog/focus behavior was preserved and tested)  
Upstream source: https://github.com/w3c/aria-practices/blob/0f765e4dc33e966026114ac12a8380db1de3b787/content/patterns/dialog-modal/dialog-modal-pattern.html  
Evidence level: accessibility  
Use in HOPEFX: adapt  
Rights action: license reviewed in the supplied reference index; no upstream code copied  
HOPEFX validation still required: yes

## Remaining work before push

1. Finish the full repository validation matrix required by the supplied prompt: lint, full backend suite, full frontend suite, route/guard tests, page-operation tests, and unresolved TODO/placeholder scan.
2. Add live-browser verification where the backend and provider credentials are available; record blocked tests rather than treating skips as passes.
3. Resolve the auth-service initialization and `aiosqlite` environment blockers, then rerun the integration/E2E matrix.
4. Produce the final changed-file list, exact commands, counts of passed/failed/skipped/blocked/unverified tests, and a remaining-risk report. No “everything complete” claim will be made without that evidence.
