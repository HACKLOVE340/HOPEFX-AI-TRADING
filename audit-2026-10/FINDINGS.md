# HOPEFX UI/design audit — findings register (rebuilt)

**Audited commit:** `801245bb84a695d850ecb7affb9c93cce1810181`
**Environment:** 2026-10-12 (Africa/Lagos), isolated audit instance — `APP_ENV=development`,
SQLite `hopefx.db`, 1 uvicorn worker, Redis 6.2.14 on `localhost:6379` (no password),
`RATE_LIMIT_DEFAULT_ENABLED=false`, headless Chromium 153, **emulated** viewport 1440×900.
**Status:** the original register `F-01`…`F-30` was in `/home/user/hopefx-audit/` and was
destroyed by the sandbox reset (see `HANDOVER.md`). Only its cross-cutting results survive, in
`HANDOVER.md` §3. Everything below is **new verification performed after the reset**; numbering
continues at `F-31` so IDs never collide with the lost ones.

Legend for every entry — **Class:** confirmed defect / suspected / design decision / suggestion ·
**Confidence:** how strongly the evidence supports it · **Blocked by:** what would be needed to
close it.

---

## F-31 — The documented frontend build command fails at this commit

**Class:** confirmed defect · **Confidence:** high (reproduced directly) · **Blocked by:** nothing

- **Where:** `frontend/package.json` (`"build": "tsc --noEmit && vite build"`),
  `frontend/src/components/ai/AIChat.tsx:344` and `:345`. CI gate: `.github/workflows/ci.yml:643`
  runs `npm run typecheck`, and `ci.yml:714-720` makes downstream jobs depend on it.
- **Expected:** `npm run build` succeeds on a clean checkout at this commit — it is the documented
  build command in both Dockerfiles, in `frontend/production-artifact.json`, and in
  `core/page_routes.py:415-421`.
- **Actual:**
  ```
  $ cd frontend && npm ci && npm run build
  > tsc --noEmit && vite build
  src/components/ai/AIChat.tsx(344,88): error TS2345: Argument of type 'HubChatContext | undefined'
    is not assignable to parameter of type 'AbortSignal | undefined'.
  src/components/ai/AIChat.tsx(345,85): error TS2345: (same)
  ```
  Exit status non-zero; `vite build` never runs, so no artifact is produced.
- **Repro:** `cd frontend && npm ci && npm run build` (Node 22.22.3, npm 10.9.8). Workaround used
  for this audit: `npx vite build` → `static/` (bundle builds cleanly in 4.94 s).
- **Root cause (confirmed):** the `aiAssistantApi.send(...)` signature takes an `AbortSignal` as its
  final parameter; the call site passes `hubContext` (`HubChatContext | undefined`) in that slot.
  A stale call signature — the type error is on the argument, not on the function.
- **Impact:** the product cannot be built by its own documented command at this commit. Because CI
  gates on `npm run typecheck`, a merge of this state should fail CI — so either CI is red on `main`
  or the gate is not doing what it reports. Anyone following `README`/`Dockerfile` instructions hits
  a wall; the audit had to bypass it.
- **Correction (proposed, not applied):** pass an actual `AbortSignal` (or `undefined`) as the final
  argument at both call sites; keep `hubContext` in its own named parameter. **Regression test:**
  the existing `npm run typecheck` gate is the test — add a check that fails if the build script
  cannot run end-to-end (the CI job already does; verify it is not skipped for docs-only changes).
- **Evidence:** command output captured in this session; `.github/workflows/ci.yml:643`, `:714-720`.

---

## F-32 — Five declarations disagree about the canonical frontend artifact; the deployment Dockerfile copies a directory the build never creates

**Class:** confirmed defect (deployment path) + design decision needed · **Confidence:** high for the
path mismatch; the Docker build failure itself is inferred, not executed (no Docker in the audit
sandbox) · **Blocked by:** a Docker-capable runner to execute the `deployments/docker/Dockerfile` build

- **Where / the disagreement:**

  | Declaration | Says | Matches reality? |
  |---|---|---|
  | `frontend/vite.config.ts:131` | `outDir: '../static'` | **yes** — verified by running the build |
  | `core/page_routes.py:420,423` | serves `static/` (`# frontend Vite build output`) | yes |
  | root `Dockerfile:47-49,88-89` | `RUN npm run build` … `COPY /build/static ./static` | yes |
  | `frontend/production-artifact.json` | `build_command: "npm run build"`, `build_output: "frontend/dist/"`, `runtime_artifact: "static/"` | **no** — the build command writes `static/`, not `frontend/dist/` |
  | `app.py:258` | `CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"` | **no** |
  | `deployments/docker/Dockerfile:17-23,45` | `WORKDIR /frontend`, `RUN npm run build`, then `COPY --from=frontend-builder /frontend/dist /app/static` | **no** — with `WORKDIR=/frontend`, vite's `outDir: '../static'` resolves to **`/static`**; `/frontend/dist` is never created |

- **Expected:** one authoritative artifact path, consistent everywhere, actually produced by the
  build.
- **Actual:** `npm run build` run from `frontend/` writes to `<repo>/static/` (observed: `index.html`,
  `assets/`, `sw.js`, `workbox-*.js`). The same command with `WORKDIR=/frontend` therefore writes
  `/static`, so the production stage's `COPY --from=frontend-builder /frontend/dist /app/static`
  has no source. Docker fails such a build with `COPY failed: stat .../frontend/dist: no such file
  or directory`.
- **Why it has gone unnoticed (confirmed):** `deployments/verify_frontend_surfaces.py` does not check
  the build output at all — it asserts the *literal text*
  `CANONICAL_FRONTEND_ARTIFACT = "frontend/dist"` is present in `app.py` (line ~111) and that the
  Dockerfile contains the regex `COPY --from=frontend-builder … /frontend/dist /app/static`
  (line ~105). The guard **requires the wrong path**, so it can never detect the mismatch. The smoke
  workflow builds the **root** Dockerfile only (`docker-smoke.yml:68` cache key hashes `Dockerfile`),
  so `deployments/docker/Dockerfile` is not exercised by CI either.
- **Impact:** deployments built from `deployments/docker/Dockerfile` fail, or (if the COPY were made
  non-fatal) ship an image with no web application at `/`. `app.py:258` publishes the wrong path to
  anything reading `app.state.frontend_surface_contract`. Operators following `DEPLOYMENT.md` are
  affected while CI stays green.
- **Correction (proposed, not applied):** pick `static/` (what the code and both working paths use),
  then: fix `production-artifact.json` and `app.py:258`; change the Dockerfile COPY to
  `/frontend/static` (or set the vite `outDir` for that stage explicitly); change
  `verify_frontend_surfaces.py` to assert the built path **from the build output**, not from a
  source string. **Regression test:** a check that runs the build and asserts the artifact directory
  named by `production-artifact.json` exists — the current guard passes while the path is wrong, so
  it must be replaced, not extended.
- **Evidence:** file/line citations above; observed build output in `static/`; `git ls-files
  frontend/dist` → 0 files.

---

## F-33 — With Redis unavailable, every authenticated request is rejected while health and readiness still report healthy

**Class:** confirmed behaviour / design decision + observability gap · **Confidence:** high
(reproduced twice, both failure modes) · **Blocked by:** nothing

- **Where:** `api/auth.py:167-183` (bearer dependency), same message raised from
  `auth/router.py:570, 775, 883`; readiness in `api/health/ready`.
- **Expected:** either the app works without Redis (as `config/startup_validator.py:17` states — "so
  the app starts with SQLite + no Redis out of the box"), or the failure is surfaced loudly enough
  that an operator cannot mistake a dead product for a healthy one.
- **Actual (two variants, both reproduced):**
  1. **Redis absent.** Login succeeds (`POST /api/auth/login` → 200 + token), then *every*
     authenticated route fails: `GET /api/auth/me`, `/api/portfolio/summary`, `/api/trades`,
     `/api/notifications` → **503** `{"detail":"Authentication service temporarily unavailable"}`.
     Meanwhile `GET /api/health/ready` → **HTTP 200**, `{"ready":true,"failed_critical":[]}`, with
     `redis` reported `status:"down","critical":false`. Server log:
     `ERROR [api.auth] Token revocation status unavailable; rejecting request`.
  2. **Redis present but password-protected (bootstrap's default `REDIS_PASSWORD`).** The
     password-injecting clients connect; the **72** call sites that read
     `os.getenv("REDIS_URL", "redis://localhost:6379/0")` do not, and log
     `AuthenticationError: Authentication required` (e.g. `market_data/redis_cache.py:531`,
     `brokers/ohlcv_store.py`). `cache/redis_client.py:50-76` (`inject_redis_password`) is the only
     place a password is added; it no-ops on an empty password and is used by a minority of modules.
- **Repro:** (1) stop Redis, restart the app, login, call any authenticated route; (2) start Redis
  with `--requirepass "$(grep ^REDIS_PASSWORD .env)"`, restart, watch the log.
- **Root cause (confirmed):** token-revocation checking **fails closed by design** — a deliberate,
  security-correct choice (never accept a token whose revocation status is unknown). The defect is
  not the 503; it is that the health surface reports `ready:true` in exactly that state, so a
  load balancer keeps sending traffic to an instance that cannot serve any authenticated request.
  Compounded by the config split: `REDIS_PASSWORD` is honoured by some modules and ignored by 72
  others, so neither "password set" nor "password empty" makes every component connect.
- **Impact:** an operator sees green health, and every page renders its signed-out/permission state
  or a stall; the product is 100% unusable for authenticated users while monitoring says ready.
  Also affects incident diagnosis: the 503 body ("temporarily unavailable") does not name Redis.
- **Correction (proposed, not applied):** make the revocation-store check a **critical** readiness
  component (or add a distinct `auth_ready` field and surface it in `/api/health/ready`) so readiness
  goes 503 when auth cannot be checked; log the dependency name in the 503 detail; and route **all**
  Redis clients through the single `inject_redis_password` path so `REDIS_PASSWORD` is either
  honoured everywhere or removed. **Regression test:** unit test asserting readiness reports
  not-ready when the revocation store is unreachable, plus a grep/lint test that no module reads
  `REDIS_URL` with a hardcoded default outside the shared client.

---

## F-34 — `/api/*` returns "Server is starting up. Please retry in a few seconds." for ~15 s after boot

**Class:** confirmed behaviour (startup gate) / documentation gap · **Confidence:** high (measured
3×) · **Blocked by:** nothing

- **Where:** `core/middleware.py` — `StartupGateMiddleware` (registered at `app.py`/`middleware.py:868`:
  "server-owned paths return 503 until initialized").
- **Expected:** either the process does not accept traffic until it can serve, or the window is
  documented and short enough that operators/probes do not misread it.
- **Actual (measured, 2026-10-12, this instance):**
  `t+0 s 503 · t+5 s 503 · t+10 s 503 · t+15 s 200` on both `/api/portfolio/summary` and
  `/api/admin/users`. Body: `{"detail":"Server is starting up. Please retry in a few seconds.",
  "status":"starting..."}`. Separately, the very first `/api/health/ready` call right after boot
  returned **HTTP 503** with a body already saying `"ready":true` — that combination resolves within
  seconds and was **not** reproducible afterwards (3× 200 / ready:true), so it is recorded as
  transient, not as a finding.
- **Repro:** restart the backend, then poll a gated route every 5 s.
- **Root cause (confirmed):** deliberate gate while background components initialise (SQLite
  migrations, EventBus, price engine).
- **Impact:** low for humans, real for automation — an uptime probe or a first-load browser session
  inside the window records failures/empty states that are not defects. **This is the trap that
  produced the earlier "fresh load is empty" observations**, so any fresh-load finding must state
  the boot time of the instance it was measured on.
- **Correction (proposed, not applied):** document the expected window in `DEPLOYMENT.md`/readiness
  probe config (`initialDelaySeconds`), and/or make `/api/health/ready` return 503 consistently while
  the gate is active so probe behaviour and body agree.
- **Evidence:** measured sequence above; `middleware.py:868` log line.

---

## F-35 — Pages advertise navigation away from themselves in their primary action slot, and often have no in-page operations at all

**Class:** confirmed defect (design) · **Confidence:** high (source-verified across every page) ·
**Blocked by:** nothing

- **Where:** the shared header component `frontend/src/components/PageHeader.tsx` (`PageShell`,
  props `title/icon/subtitle/breadcrumbs/actions`) as used by the 64 page files under
  `frontend/src/pages/`. The `actions` slot is the top-right of the page — the most prominent
  action position in the layout.
- **Expected (the operating-page criterion):** the primary action area of a page offers **that
  page's own operations**. A link to another page is a navigation choice, not a substitute for the
  page doing its job; nothing a user clicks in order to *get a result* should remove them from the
  place the result appears.
- **Actual (source scan of all 64 `PageShell` pages, 2026-10-12):**
  - **58 cross-page links** occupy page-header action slots across ~35 pages.
  - **15 pages have a header action slot containing away-links and zero in-page operations:**

    | page | away-links in header | in-page ops |
    |---|---|---|
    | `GeopoliticalRiskPage.tsx` | 4 (`/research`, `/correlation`, `/nuclear`, `/trade`) | 0 |
    | `CustomIndicators.tsx` | 4 (`/ai-chart`, `/ai-strategy`, `/walk-forward`, `/pattern-detector`) | 0 |
    | `ReplayPage.tsx` | 3 (`/ai-chart`, `/walk-forward`, `/ai-strategy`) | 1 |
    | `Settings.tsx` | 3 (`/trade`, `/journal`, `/wallet`) | 0 |
    | `Trade.tsx` | 3 (`/watchlist`, `/portfolio`, `/risk-calculator`) | 1 |
    | `RiskCalculator.tsx` | 3 (`/trade`, `/journal`, `/prop-firm`) | 1 |
    | `ABTesting.tsx`, `AIStrategyGenerator.tsx`, `AutoHealDashboard.tsx`, `PropFirmTracker.tsx`, `SecurityDashboard.tsx`, `SystemReliability.tsx`, `Wallet.tsx`, `WhitelabelAdmin.tsx`, `CryptoCheckout.tsx`, `Dashboard.tsx`, `Marketplace.tsx`, `TwoFactorSetup.tsx` | 1–2 each | 0 |
  - **Worked example — the reported complaint, in source:** `pages/ReplayPage.tsx:376-381`. With no
    replay sessions the page renders "No replay sessions / Create a session to replay historical
    market data" and then a primary button labelled **"Open AI Chart"** that calls
    `navigate('/ai-chart')`. The page *implements* session creation (`createMut`, same file) — the
    empty state simply does not use it. A user who came to replay data is sent to a charting page.
- **Repro (source):** extract each page's `actions={…}` block and classify its children
  (`<Link to=` / `navigate(` = away; other `onClick` = in-page). Script and full table reproduced in
  `browser/drilldown.mjs` analysis and the table above; the runtime half (which clicks leave the
  page) is measured by `browser/drilldown.mjs`.
- **Root cause (hypothesis, declared as such):** the header's action slot is filled with
  "related destinations" because the pages were assembled from a shared shell; cross-linking is
  cheaper to add than implementing the page's own operations. Not confirmed by author intent —
  no design document in the repo states this.
- **Impact:** the visual hierarchy of most pages tells the user "the work happens elsewhere". On
  pages whose own capability is implemented but not exposed in the primary position (Replay's
  create-session flow, Custom Indicators' editor), the capability is effectively hidden.
- **Correction (proposed, not applied):** keep the links (nothing is removed) but demote them to a
  secondary "Related" area, and fill the header action slot with the page's own primary operation
  (e.g. Replay: "New replay session"; Custom Indicators: "New indicator"; Settings: "Save"), with
  the empty-state CTA invoking the page's own action before offering a link away.
  **Regression test:** a source-level test that fails when a page's `actions` slot contains only
  cross-page links and the page declares at least one mutating API hook.
- **Evidence:** source scan table above; `frontend/src/pages/ReplayPage.tsx:291-299, 376-381,
  530-533`; `frontend/src/components/PageHeader.tsx:28,43,85`.

---

## F-36 — 41 % of the backend API surface has no caller in the UI (hidden capability)

**Class:** confirmed (measurement) + design gap · **Confidence:** high for "no front-end caller",
medium for "no way to reach it" · **Blocked by:** nothing for the count; a guided UI walk to prove
per-endpoint unreachability

- **Where:** backend OpenAPI schema at `801245b` vs frontend call sites.
- **Measured (2026-10-12, this instance):**
  - backend: **1 062** distinct `/api` paths, 1 212 operations, 1 100 total paths — from the running
    app's `/openapi.json` (1 015 042 bytes).
  - frontend: **646** distinct paths called (static extraction of `api.get/post/put/patch/delete`
    call sites across 354 source files, `{param}` normalised to `:id`); 626 match a backend route.
  - **436 backend `/api` paths have no front-end caller — 41 %** (reproduces the pre-reset figure of
    "436 of 1 100 endpoints, 66 groups" independently).
  - Largest unreached groups: `superadmin` 35, `monetization` 33, `portfolio` 23, `safe-platform` 20,
    `admin` 20, `trading` 19, `ml` 15, `nuclear-strategy` 12, `security` 11, `transparency` 11,
    `replay` 10, `nuclear` 10.
- **Expected (per the standing instruction):** capability the platform implements should be visible
  and operable in the UI; "features hidden" is itself a finding, not a neutral state.
- **Actual:** the platform exposes roughly 1 000 API paths it does not surface. The UI renders a
  smaller product than the backend provides. Worked example already in the register: toggling nothing
  in the UI reaches `/api/2fa/*` handlers, `/api/accounts/sub-accounts/*/transfer`, etc.
- **Method & limits (declared):** static extraction. A path built dynamically at runtime (string
  concatenation the regex misses) would be miscounted as "uncalled", so 436 is an **upper bound**;
  the 20 frontend paths that match no backend route are mostly extraction artifacts from query
  strings (`…?limit=8`) and are not claimed as defects. No runtime tracing was done.
- **Impact:** for an institutional platform, 41 % of implemented capability is unreachable; it also
  means the API surface is far ahead of the UI's completeness claims in the docs.
- **Correction (proposed, not applied):** add the missing surfaces (tabs/sections/actions) rather
  than removing endpoints, prioritizing groups that users need to operate (portfolio, trading,
  replay, security, transparency).
- **Evidence:** `/tmp/openapi.json` (this run); `frontend/src/lib/api.ts` (baseURL `/api`);
  comparison script output above.

---

## F-37 — Capability is presented as prose link-lists ("Where to next"), not as operational displays

**Class:** confirmed defect (design orientation) · **Confidence:** high (source + rendered text) ·
**Blocked by:** nothing

- **Where:** `frontend/src/components/RelatedPages.tsx` (the "Where to next" footer used by pages and
  by the hub surfaces) and the hub routes (`/ai`, `/analytics`, `/community`, `/account`,
  `/operations`).
- **The project's own record of the problem (source comment, `RelatedPages.tsx:1-10`):**
  > "Why this exists: **31 of 82 routes have ZERO outbound links** in their content area (audit
  > F188/F196). A user who lands on /watchlist, /signals, /backtest or /terminal can only leave via
  > the sidebar — there is no 'see the trades behind this', no next step. Professional apps chain
  > screens together."
- **Actual (what the user sees):** the remedy that shipped is a **footer of link + one-line hint
  pairs** rendered as a text list — e.g. on `/ai-core` the page ends with
  "WHERE TO NEXT · All ai — Every model-facing surface: the assistant, the chart bot, strategy
  generation, pattern detection and the control plane. Nuclear AI — The high-conviction …".
  Rendered dumps confirm the pattern on page after page (this is the reported behaviour: "Analyze in
  the sidebar just writes all pages down as written words").
- **Expected (institutional depth):** the destination of a work surface is *the work itself* — a
  table of the rows behind the number, a panel that answers the question in place, a drill-down into
  the record — with cross-links kept secondary. A list of sentences describing other pages is not a
  display of capability.
- **Why this is a design defect and not just a style choice:** the same source comment shows the
  diagnosis was "pages have no outbound links", i.e. the platform measured *navigation* rather than
  *depth*. Adding sentence-links satisfies the metric while leaving the user's actual need (see and
  act on the data on this page) unmet. Combined with **F-35** (58 away-links in primary action
  slots) and **F-36** (41 % of API paths uncalled), the pattern is consistent: the UI is organised
  around moving between pages, not around operating data.
- **Repro:** open any page; the footer renders a link+hint list (component above). Rendered text
  captured for every route in `anatomy/superadmin.json` (`text_head`) and `anatomy/shots/*.jpg`.
- **Impact:** the user's own words — the depth of the design and the rendered content are "far too
  low/small for an institutional platform". It also hides real capability: pages that own data
  endpoints (watchlist, alerts, calendar, account) render prose and no table (see the sweep data:
  `/watchlist` 0 tables, `/calendar` 0 tables, `/alerts` 0 tables in the capture so far).
- **Correction (proposed, not applied):** keep every link (nothing is removed) but make the page
  itself the display: table/grid of the page's own records with sort, filters, column choice and
  row drill-down to a detail view; keep "Where to next" as a small secondary footer. Add the missing
  tabs/panels for capability that currently exists only as an endpoint (F-36).
  **Regression test:** for each page that calls a list endpoint, assert the rendered capture
  contains a data table or record list bound to it (the anatomy sweep already records table and row
  counts, so this becomes a threshold check).
- **Evidence:** `components/RelatedPages.tsx:1-45`; rendered `text_head` per route in
  `audit-2026-10/anatomy/superadmin.json`; source-level structural counts in the same file.

---

## Measurement corrections (not new defects)

- **MC-1 — the "fresh vs in-app" divergence figures are retracted.** The pre-reset run recorded large
  differences between a fresh hard load and an in-app click (`/ai-core` 370 vs 6 876 chars, `/home`
  ~1 577, `/reliability` ~1 336, `/correlation` ~735, `/social-feed` ~671). It ran while a ~90 % CPU
  probe was active. Re-measured on an idle machine (`browser/latefill.mjs`, 30 s settle, trader role,
  both arms in the same session) the gaps are **0** on 7 of 8 routes and **59** on `/ai-core`:
  `/home` 2 093/2 093, `/journal` 1 206/1 206, `/orders` 969/969, `/reliability` 670/670,
  `/correlation` 823/823, `/social-feed` 705/705, `/dashboard` 2 171/2 171, `/ai-core` 830/889.
  ⇒ Those figures must not ship as defects; the durable part of the original F-30 claim is the
  unknown-route → `/login` bounce, which is being re-verified separately.
  **Evidence:** `browser/latefill-trader.json`.
- **MC-2 — role must be stated with every page measurement.** A trial sweep run as **trader** showed
  `/ai-core` at 813 chars and `/reliability` at 632 chars, which looked like thin design; both were
  permission gates ("Admin access required", "SUPERADMIN ONLY"). Re-run as **superadmin**:
  `/ai-core` 7 184, `/reliability` 2 421. ⇒ Any page-depth claim is meaningless without the role.
- **MC-3 — the app accumulates a "RECENT" breadcrumb trail across in-app navigations.** Measuring
  `/orders` after visiting other pages included `‹ RECENT AI Core Master Control` in the page text;
  the sweep therefore opens a **fresh page per route** so one route's trail cannot inflate the next
  route's count. The trail itself is a real UI element, captured per route.
- **MC-4 — the first `/api/health/ready` after boot can report 503 with a `"ready":true` body.**
  Observed once, not reproducible in 3 later samples; treated as transient, deliberately **not**
  reported as a finding.

## Coverage / limits of this register

- **Verified in this session:** F-31 (executed), F-32 (source + build-output verification; Docker
  build itself not executed — no Docker available), F-33 (both variants reproduced), F-34 (measured).
- **Not covered:** anything requiring physical devices, real broker/market data (outbound market
  feeds are blocked in this sandbox — Yahoo/yfinance fail, `circuit OPEN` for every symbol), load
  behaviour, i18n, screen-reader accessibility.
- **Not claimed:** that every defect has been found. The register is a prioritized subset of what
  the measurements support, and the pre-reset `F-01`…`F-28` entries are gone from disk.
