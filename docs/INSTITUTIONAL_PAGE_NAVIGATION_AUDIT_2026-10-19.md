# HOPEFX Institutional Page & Navigation Audit

**Branch:** `arena/340fc2bc-hopefx-ai-trading`  
**Audited commit:** `1af29c0d`  
**Scope:** the complete application route/page surface, not only the sidebar

## Executive diagnosis

The application has a solid route foundation: `App.tsx` contains the live route authority, `NAV_ITEMS` is a single navigation registry with 68 destinations, five hub routes organize 57 destinations, and the main shell supports search, favorites, recents, deep links, detail pages, and guarded routes. The problem is not simply that there are “more than 90 pages.” The problem is that the information architecture and page composition do not yet consistently reflect an institutional trading operating model.

The current hubs are mostly directories. Analytics mixes performance, risk, execution quality, research, market data, and experimentation; Account mixes identity, money, verification, education, mobile, and commercial surfaces; Settings mixes user preferences, desk configuration, administration, and superadmin control; AI mixes trader workflows and staff governance. The strongest existing pattern is the AI Console: a continuous operating context with route-per-workspace pages, persistent state, deep links, and explicit shell context. That pattern should be preserved where it fits, but not generalized to every domain.

The goal of the redesign is therefore: **short, role-aware primary navigation; coherent second-level workspaces; every canonical page independently reachable and independently operable; no accidental redirect-as-page; no security boundary delegated to navigation; and compatibility aliases retained for existing bookmarks and links.**

## Verified current surface

- `frontend/src/App.tsx` is the runtime route authority.
- There are 127 live path registrations plus redirects, parameterized records, nested intelligence workspaces, settings tabs, and public/auth routes.
- `frontend/src/components/sidebar/navConfig.ts` contains 68 navigation destinations: 11 direct items and 57 hub-owned items.
- The sidebar renders approximately 16 rows in normal use: direct daily items plus five hub rows.
- The current committed `audit-2026-10/routes.tsv` is stale: it omits the nested intelligence workspace routes and `/mobile-app`, and records some current in-place pages as redirects.
- Detail routes are intentional and should remain durable: orders, positions, alerts, journal/trades, profiles, and admin alert incidents.
- The AI Console exposes 20 route-per-workspace surfaces under `/intelligence`; these are not one giant page and should remain independently deep-linkable.

## Target sidebar tree

The sidebar should expose bounded, job-oriented primary destinations. Children belong in workspace rails, tabs, contextual links, and search—not as a flat global index.

1. **Dashboard** — `/dashboard`; overview of positions, P&L, risk, signals, and operational summary. `/home` remains a compatibility alias.
2. **Execute** — `/trade` as the canonical order-entry surface, with `/orders` and `/terminal` as the execution workspace/blotter and advanced terminal. Keep `/trading` as a documented compatibility URL if it remains in place.
3. **Portfolio & Risk** — `/portfolio` as the owner for positions, performance/P&L, exposure/correlation, transparency, alerts, risk calculator, prop-firm risk, and related record views. Keep `/positions/:id` durable.
4. **Markets & Research** — `/watchlist` as the market entry point, with calendar, news/sentiment, indicators, research, geopolitics, replay, and market context as workspace destinations.
5. **Strategy & AI** — trader-facing AI assistant, charting, intelligence, strategy builder, pattern detection, model strategy, backtest, walk-forward, A/B testing, and advanced model surfaces. Keep the existing route-per-workspace AI Console pattern.
6. **Collaboration** — signals, copy trading, teams, chat, marketplace, leaderboard, and affiliate/community surfaces.
7. **Account & Security** — user settings, profile, security/2FA, notifications, wallet/funding, KYC, billing/upgrade, broker/integrations, API keys, support, mobile, academy, and documentation. Separate commercial/education links from operational account controls.
8. **Operations & Governance** — staff-only. Admin/superadmin audit, security, observability, ML-Ops, support console, geospatial, reliability, AI governance, whitelabel, step-up, and Master Control.

Execution, orders, positions, alerts, and risk-sensitive controls must not be hidden behind a generic card directory. Hubs should help with orientation; they must not add unnecessary clicks to loss-sensitive workflows.

## Page ownership contract

Every route-backed surface must declare exactly one ownership class:

- **Desk workspace:** a coherent operating surface with its own filters, data loading, actions, empty/loading/error/denied states, and contextual navigation.
- **Record/detail:** a durable list child such as `/orders/:id`, `/positions/:id`, `/alerts/:id`, or `/journal/:id`. It must work from a direct URL and preserve ownership, not-found, and error semantics.
- **User/desk settings:** a tab or section with a stable query/deep-link contract. User preferences and desk configuration must be separated from platform control-plane operations.
- **Admin/control plane:** staff-only operations with role checks, audit evidence, maker/checker or step-up requirements where appropriate, and no customer-facing discovery.
- **Public/auth utility:** landing, login, registration, legal, pricing, public previews, and other unauthenticated flows.
- **Compatibility alias:** a retained route that resolves to an explicitly documented canonical page. An alias is not a substitute for a missing page implementation.

The future route manifest should record canonical path, aliases, route kind, rendered surface, parent, page class, owning primary/workspace, auth/role/plan policy, feature key, query/deep-link contract, and discoverability.

## Complete page-family mapping

### Execution and records

- `/trade` owns order entry/trading; `/trading` remains a compatibility decision, not a second semantic destination.
- `/orders` owns the order blotter; `/orders/:id` is the durable order record.
- `/portfolio` owns positions and account-level portfolio state; `/positions/:id` is the durable position record.
- `/alerts` owns alert rules/listing; `/alerts/:id` is the durable alert record.
- `/journal` owns the journal; `/journal/:id` remains a durable trade/detail record.
- Contextual links from trade, orders, positions, and portfolio should expose journal, allocation, TCA, risk, performance, and audit context without duplicating those pages in the primary sidebar.

Each list/detail family must have server-scoped loading, empty, error, and not-found states; record pages must produce their own results when opened directly.

### Markets and research

Own this family under Markets & Research: `/watchlist`, `/calendar`, `/news`, `/indicators`, `/research`, `/geopolitical`, and `/replay`. Preserve their URLs as deep links even if the presentation becomes a workspace with tabs or panes. From Watchlist and Terminal, expose contextual calendar, news, indicators, and AI Chart links.

### Risk, performance, and execution quality

Present `/performance`, `/pnl`, `/correlation`, `/tca`, `/transparency`, `/risk-calculator`, and `/prop-firm` as a coherent Portfolio & Risk workspace, with time-scoped/comparative metrics, drill-down, export, saved views, provenance, and links to underlying records. Preserve each canonical route and use tabs/aliases only as presentation changes.

### Strategy and AI

Keep `/intelligence` as the gated AI Console parent with its 20 nested route-per-workspace children. Preserve persistent instrument/filter/source-health/saved-view context and URL-mirrored workspace state. Map trader-facing `/ai-assistant`, `/ai-chart`, `/ai-chart-dashboard`, `/ai-strategy`, `/pattern-detector`, `/strategy-builder`, `/backtest`, `/walk-forward`, `/ab-testing`, and `/nuclear` to Strategy & AI. Map `/ai-operations` and `/ai-core` to staff-only Operations/Governance; they must not leak into the ordinary AI catalog.

### Collaboration

Own `/signals`, `/copy-trading`, `/teams`, `/chat`, `/marketplace`, `/leaderboard`, and `/affiliate` under Collaboration. Keep `/feed`, `/social`, and `/social-feed` as route-only aliases to `/signals` and remove stale duplicate description entries.

### Account and settings

Keep `/settings` as the user-facing entry point, but split its content model into user settings and desk configuration. User settings include profile, security/2FA, notifications, appearance/accessibility, privacy/data export, billing, broker credentials, integrations, and API keys. Desk configuration includes trading defaults, risk limits, allocations, and saved desk views. Platform configuration, model routing, agents, connectors, repairs, audit/config history, and other control-plane functions belong in Operations/Governance.

### Operations and superadmin control plane

Use `/operations` as the staff landing page. Use `/master-control` as the sole superadmin control-plane shell, with query-driven sections and compatibility wrappers for legacy standalone pages. Retain `/superadmin`, `/security`, `/auto-heal`, `/ml-ops`, `/whitelabel`, `/reliability`, and related URLs until a documented deprecation window ends. Keep admin read-only/support functions separate from superadmin tenant-changing operations.

### Public/auth and compatibility

Keep landing, login, registration, pricing, legal, public Leaderboard/Marketplace, and another-trader `/profile/:id` in the public/auth classification. Keep `/pricing` public and `/upgrade` authenticated. Preserve the special own-profile behavior: another trader’s profile can be public, but an own-profile URL must return through the guarded `/profile` surface. Preserve the `/mobile` API boundary and make `/mobile` the canonical browser page with `/mobile-app` as an explicit compatibility alias.

Retain and test: `/home` → `/dashboard`, `/status` → `/system-status`, `/ai-charts` → `/ai-chart`, `/risk-calc` → `/risk-calculator`, `/feed|/social|/social-feed` → `/signals`, `/audit-log` → `/audit`, and `/system-reliability` → `/reliability`. Internal links should always use canonical targets.

## Visibility policy

| Persona | Open | Locked/discoverable | Hidden |
|---|---|---|---|
| Anonymous | Public/auth/legal/pricing and intentionally public previews | Optional public-safe product catalog, if approved | Authenticated paid routes and all staff/control-plane names |
| Free authenticated | Free customer workspaces and records | Paid customer features with explicit upgrade destination | Admin/superadmin operations |
| Starter | Free plus starter features such as configured alerts, terminal, risk calculator, wallet | Professional/enterprise/elite customer features | Staff operations |
| Professional | Free/starter plus professional AI, strategy, research, execution-quality, and collaboration features | Enterprise/elite customer features | Staff operations |
| Enterprise | Professional plus enterprise research, teams, replay, and configured features | Elite-only features | Staff operations |
| Elite | All plan-eligible customer features | None for customer plans, subject to active subscription | Staff operations unless role is also staff |
| Admin | All customer plan gates plus admin Operations | Superadmin-only surfaces must not be shown until policy is resolved | Superadmin-only controls |
| Superadmin | All customer/admin surfaces and Master Control | Consequential actions may still require 2FA/step-up | None except intentionally restricted controls |

**Open** means the user can see and use the link, but route and backend guards remain authoritative. **Locked** is only for authenticated customer features where an upgrade explanation is useful. **Hidden** is for staff-only, sensitive, or inappropriate destinations and must exclude sidebar, hubs, search, command palette, favorites, recents, and related links. **Direct-URL-denied** means a typed/external URL still fails closed with AuthGuard, role guard, plan gate, or a clear server-backed denial; hidden navigation is never security.

## Immediate policy corrections

1. Make `/step-up` metadata match its actual superadmin-only route/API policy, unless product owners explicitly approve an admin presence-proof flow.
2. Make `/whitelabel` metadata match its superadmin-only API policy, or split read-only admin support from superadmin tenant management.
3. Make Hub card filtering use the same role predicate as Sidebar so AI Core, AI Operations, Master Control, Reliability, and other staff destinations cannot appear for lower roles.
4. Treat roles and plans as orthogonal. Backend `starter` must not remain ambiguous with the commercial starter plan.
5. Canonicalize the System Status nav item to `/system-status` while retaining `/status` as an alias.
6. Replace prefix-only active matching with exact/segment-aware matching so `/trade` does not activate `/trading` and `/ai` does not activate `/ai-chart`.
7. Migrate persisted favorites, recent paths, and collapsed groups through the canonical alias map.

## Implementation phases

### Phase 0 — inventory and freeze

Generate a current route/alias/guard inventory from `App.tsx` that understands nested intelligence routes, detail routes, settings tabs, superadmin sections, public/auth routes, and the `/mobile` API boundary. Replace the stale `audit-2026-10/routes.tsv` denominator and record source commit/hash.

### Phase 1 — canonicalization without page deletion

Add typed destination metadata and canonical/legacy maps. Keep URLs stable. Update internal links to canonical targets. Add alias matrix tests for direct GET, expected target, query/hash/state preservation, and guard parity.

### Phase 2 — shared access policy

Add one `canSeeDestination`/`canOpenDestination` policy used by Sidebar, Hub cards, Command Palette, favorites, recents, related links, and page-level directories. Role denial must outrank plan locking. Backend role/plan/2FA dependencies remain the enforcement boundary.

### Phase 3 — institutional navigation metadata

Reorder and relabel `navConfig.ts`, `navDescriptions.ts`, and hub metadata around the target tree. Do not delete pages. Keep high-frequency/loss-sensitive destinations direct; move contextual tools into workspace rails and related links.

### Phase 4 — page composition

Upgrade Analytics/Risk/Research from generic card directories into real workspaces with tabs/panes, shared filters, data ownership, metrics, drill-down, export, saved views, provenance, and explicit loading/empty/error/denied states. Preserve every canonical deep link.

### Phase 5 — settings/control-plane split

Separate user settings and desk configuration from admin and superadmin control. Consolidate superadmin presentation in Master Control while preserving guarded compatibility wrappers and query-section deep links.

### Phase 6 — generators and regression gates

Harden route extraction and generated page-read tooling, regenerate artifacts, fix stale absolute paths, and run focused Vitest/Python suites, typecheck, lint, build, and desktop/tablet/mobile smoke walks after dependencies are installed.

## Acceptance criteria

- No canonical route is deleted without an explicit deprecation decision.
- Every page works from a direct URL and has its own correct data, results, loading, empty, error, and denied states.
- Redirects exist only for documented compatibility aliases, not to conceal missing implementations.
- Every navigation destination has exactly one owner: primary, workspace, nested workspace, settings tab, detail parent, public/auth utility, or alias.
- No user sees actionable staff/control-plane cards outside the authorized role.
- Plan locks are explicit upgrade states; role denial is hidden in discovery and enforced on direct access.
- Existing bookmarks, query parameters, hash/state, favorites, recents, and collapsed-group preferences survive canonicalization.
- Direct page GETs return the SPA shell while API and `/mobile/api/v2/*` paths remain API responses.
- Nested AI workspaces remain route-per-workspace and preserve ConsoleChrome context.
- Generated route/page-read artifacts match the live source.
- Focused tests, typecheck, lint, build, and responsive smoke walks pass before merge.

## Decisions required before higher-risk consolidation

- Confirm whether `/step-up` remains superadmin-only or gains a limited admin flow.
- Confirm whether `/whitelabel` is superadmin-only or split into read-only admin plus mutating superadmin.
- Choose canonical customer trading URL: `/trade` or `/trading`.
- Decide whether Journal is a daily primary or contextual from records.
- Decide the first analytics families to unify visually while retaining deep links.
- Decide whether Master Control becomes the sole superadmin shell.
- Normalize backend role vocabulary versus commercial plan vocabulary.
- Decide whether anonymous users receive a public product catalog.
- Decide where Upgrade, Academy, Mobile, Elite Hub, Documentation, Affiliate, and Support sit within Account & Security.

## Product decisions confirmed on 2026-10-19

These decisions supersede the open-decision list above:

- **Step-Up:** Admin and Superadmin are both recognized personas, but the admin experience must be limited and non-escalating. The current backend endpoints are protected by `require_superadmin_2fa`; that security boundary must not be weakened. The implementation should add an explicitly read-only/admin-safe status surface or a separate bounded admin flow, while only Superadmin remains able to authorize superadmin trading interventions. The page must never show an admin a control that the backend will deterministically refuse.
- **Whitelabel:** Superadmin only. There is no read-only admin split in the first implementation. Navigation and route/API policy must all agree.
- **Canonical trading URL:** `/trade` is canonical because it is already the sidebar, feature-gate, and primary order-entry identity. `/trading` remains a compatible independently-rendered legacy route for existing links, but new internal links, documentation, analytics, and support runbooks use `/trade`.
- **Journal:** both primary and contextual. Keep Journal available as a direct daily destination, and also link to it contextually from orders, positions, portfolio, and trade records.
- **Analytics standard:** unify presentation by operating workflow while retaining every deep link:
  - **Performance & P&L** — returns, drawdown, attribution, realized/unrealized P&L.
  - **Exposure & Correlation** — positions, concentration, factor/asset relationships, scenario context.
  - **Risk & Controls** — risk calculator, limits, prop-firm constraints, transparency, and alerts.
  - **Execution Quality** — TCA, slippage, spread, venue/broker and order-lifecycle evidence.
  - **Research & Market Context** — calendar, news/sentiment, indicators, geopolitical research, replay.
  - **Strategy Validation** — backtest, walk-forward, A/B testing, and research evidence.
  Each family should be a real workspace or tab set with shared time/instrument filters, drill-down, export, saved views, provenance, and explicit loading/empty/error states. Existing URLs remain canonical deep links into the relevant family.
- **Master Control:** becomes the sole Superadmin shell. `/superadmin` remains a compatibility in-place route for bookmarks, while overlapping superadmin Settings tabs and standalone control pages become section links or guarded compatibility wrappers into Master Control.
- **Role/plan vocabulary:** normalize roles and commercial plans as separate dimensions. Roles are `user`, `trader`, `admin`, and `superadmin`; plans are `free`, `starter`, `professional`, `enterprise`, and `elite`. The backend `starter` role must not be confused with the commercial Starter plan; legacy tokens need explicit normalization at the auth boundary.
- **Anonymous catalog:** yes, anonymous users receive a public-safe product catalog. It can describe customer-facing paid features and send visitors to `/pricing`, but it must not enumerate staff-only Operations, Superadmin, Step-Up, Whitelabel, or other privileged control surfaces.
- **Account placement:** `/settings` remains the authenticated settings entry. User settings contain Profile, Security/2FA, Notifications, Appearance/Accessibility, Privacy/Data, Billing/Upgrade, Broker, Integrations, and API Keys. Account-level pages contain Wallet/Funding, KYC, Mobile, Support, Academy, Documentation, and Elite support. Affiliate belongs to Collaboration/Account commercial context, not security settings. Desk configuration is separated from personal settings. Platform/admin/superadmin controls remain in Operations/Master Control.

## Implementation checkpoint: route ownership and metadata

The current Arena branch now has a reproducible route inventory generated from `App.tsx`. The inventory contains 127 route paths from 128 Route tags, including the nested Intelligence workspace pages and seven parameterized record routes. It records 44 feature-gated paths and nine compatibility redirects. Index routes are represented by their parent canonical page rather than counted as duplicate URLs.

Sensitive route policy is executable: Whitelabel is guarded as Superadmin-only in both navigation metadata and `App.tsx`; Step-Up is visible to Admin and Superadmin, but the Admin presentation is read-only while challenge, proof, enrolment, and intervention APIs remain Superadmin plus 2FA protected. A regression test now checks this parity.

Deep-link metadata is now route-aware. Compatibility aliases advertise their canonical owners, authenticated and staff routes are marked `noindex, nofollow`, and public routes retain indexable metadata. The metadata controller also updates the browser title and Open Graph URL for each route. This prevents every SPA page from claiming the landing page as its canonical URL.

## Implementation checkpoint: control-plane ownership

Superadmin Settings query tabs remain backward-compatible, but the Settings page no longer renders duplicate Superadmin control panels. Existing `?tab=sa-*` links resolve to an explicit ownership notice with a direct link to the matching Master Control section. The Settings sidebar hides the duplicated SA groups for Superadmin users, while account, preference, trading-desk, and bounded Admin settings remain in Settings. This makes Master Control the sole authoritative Superadmin shell without breaking saved links.
