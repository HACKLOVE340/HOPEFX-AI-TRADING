# HOPEFX — 100-Platform Design Research: Evidence and Integration Findings

**Research date:** 2026-10-12 (Africa/Lagos)
**Status:** Completed documentation-discovery/comparison pass over 100 distinct products. Seven published illustrations inspected; isolated frontend checks and a tested single-flow prototype added. Full competitor runtime benchmarking, HOPEFX backend/preservation verification, and human usability trials remain open.
**Scope:** External research, read-only production repository inspection, isolated frontend fixture checks, and a standalone local prototype. No production source code, deployments, broker settings or original designs were changed.

## 1. Recommendation

Build a connected institutional workspace with linked market panels, a stable execution/risk area, record-level evidence inspectors, portfolio reconciliation, and an AI investigation surface. Keep HOPEFX’s existing identity and domain controls. Combine complementary capabilities through a shared context and panel contract rather than displaying every feature simultaneously.

The most useful anchor references in this pass are Bloomberg/LSEG for workspace organization, TradingView/TC2000 for independent synchronization controls, TWS/Quantower for layout locking and persistence, Jigsaw for combined microstructure context, Murex/Orchestrade for financial drill-down, OpenBB for AI-readable financial widgets, and Kibana/Dynatrace for context-preserving investigation. These are task-specific recommendations inferred from sources; no product has been established as “best in the world.”

## 2. What the research actually establishes

- 100 distinct product records, each containing cited sources, an extracted functional pattern, proposed HOPEFX use, and a limitation.
- 69 finance-related products, including one asset-finance reference explicitly marked adjacent to securities trading; 31 analytics/operations/AI/builder references.
- 213 unique discovery URLs retained before final normalization. Search retries and supplemental searches were needed; search-result slots are not equivalent to validated sources.
- Seven published illustrations across five products were visually inspected (two LSEG guide pages, one CQG guide page, one TWS annotated layout, one TradingView synchronization image, and two Koyfin dashboard images). They are source illustrations, not captures of authenticated sessions.
- A selected page for each product was retrieved. Targeted text was reviewed alongside search highlights and additional focused guides. This is not a claim that every line, linked page, screenshot or video was examined.
- 0 signed-in competitor sessions, 0 normalized competitor screenshots, 0 measured live competitor row/panel densities, and 0 human usability trials. HOPEFX evidence now includes 98 passing targeted frontend tests and 15 isolated fixture-backed route/viewport inspections; this does not establish backend correctness.
- One source-based HOPEFX snapshot was inspected at a pinned remote commit. It establishes source structure and documented behavior, not operational success. The isolated checks below provide separately scoped runtime evidence.

**Evidence codes:** D = official operational documentation; V = vendor product/capability description, untested; H = historical/version-limited documentation. U = not established within examined evidence. No matrix cell means confirmed absent. All competitor runtime cells remain untested.

**Research qualification:** A product page can substantiate that a vendor describes a capability. It cannot prove latency, financial correctness, usability, deployment availability, or exact current screen geometry. Documentation dates and search publication metadata can differ; do not use crawler dates as product release dates.

**Counting corrections:** Front Arena and its renamed FIS Cross-Asset Trading and Risk Platform count once. A mistaken “NEOLOGICA SuperCharts” seed resolved to TradingView and was removed; Nelogica Profit was researched separately. OptionVue had weak historical reseller evidence and was removed from the final 100, replaced with OpenBB Workspace. Alfa was corrected from investment asset management to asset finance. BNY’s current Performance Solutions naming is used instead of asserting a current independent Eagle screen.

## 3. HOPEFX baseline and authority

The current design mandate was read: `HOPEFX_ULTIMATE_VISUAL_DESIGN_RESEARCH_MANDATE_2026-10-10.md`, version 3. It points to `HOPEFX_MASTER_DESIGN_TRUTH_2026-10-11.md` as the existing research source. The master’s current introduction was read at version 43; its embedded findings are pinned to an older main commit and are not silently treated as current.

Current remote listing:
- `arena/ba94b376-hopefx-ai-trading`: `4b41c65b2c9a2723cec41ba4a94f7cdb54a8251a`.
- `main`: `83e76bb73b405c2f90c785f0b1ff2c7394eb3868`.
- `gh-pages`: `2a99555929ad0666a45929ae95fc39e93cd6bc74`.
- `claude/add-new-skills-lys862`: branch request returned “Branch not found.” No substitute branch was selected for editing.

The arena commit was used only as a read-only inspection target. Its presence does not establish owner authorization to commit there. [Branch listing](https://api.github.com/repos/HACKLOVE340/HOPEFX-AI-TRADING/branches?per_page=100).

Read `CLAUDE.md`, `AGENTS.md`, and the flow-by-flow skill with orchestration, delivery and audit references. This packet is an external comparison companion, not a replacement for the existing master or an approval of implementation.

| Existing foundation | Source-level finding | Consequence for proposed work |
|---|---|---|
| `frontend/src/hub/workspace.ts` | Priority ordering, spans, keyed deduplication, pinning, focus, capacity and snapshot/restore exist. Default capacity is 12. | Extend and verify callers; do not propose a new workspace engine solely because a competitor has one. |
| `frontend/src/hub/workspaceStore.ts` | Schema versioning, retained surface metadata and explicit dropped-entry reasons exist. | Test full restoration of instrument/account/time context, data references, pinning and geometry before claiming persistence parity. |
| `frontend/src/hub/panelSchema.ts` | Panel descriptors include accessible label/role, fields, renderability and empty/missing-data behavior. | Add or map permission, provenance, freshness and subscription contracts where missing; confirm existing integration first. |
| `frontend/src/hub/layoutStrategy.ts` | Grid/stack geometry selects by viewport and rejects unknown strategies. | Assess docking/resize integration and responsive behavior around the existing strategy boundary. |
| `frontend/src/lib/densityPref.ts`, `PageSurface.tsx` | Names are comfortable/promax/ultra. Data routes enforce ultra before user preference. | Preserve current names and floor. Comfortable/compact/expert terminology in earlier prompts must be mapped as proposals, not silently renamed. |
| `frontend/src/index.css` | Dark background #0e1013, surface #14171b, accent #c9a96a; theme and density overrides exist. | Preserve semantic gold identity and use tokens; do not replace it with competitor palettes. |
| `frontend/src/App.tsx` | Current source contains explicit routes plus redirects and nested guards. | Route declarations do not prove reachability or data wiring; run authenticated flow inventory separately. |

**Source-review candidates, not proven defects:** workspace engine snapshots and stored-session interfaces carry different fields; trace actual adapters/callers before judging data loss. Pinned surfaces can exceed a capacity ceiling by design; test resource budgeting and visibility policy rather than assuming the ceiling is strict. The selected `Hub.tsx` is an overview surface, so its existence does not prove that every workspace engine is wired there.

## 4. Complementary strengths and limitations

| Pair/cluster | Contribution A | Contribution B | Proposed combination |
|---|---|---|---|
| Bloomberg + TradingView + TC2000 | Workflow views and linked monitor context | Independent symbol/timeframe/crosshair/range controls | Typed link groups with per-parameter scope and visible membership. |
| TWS + Quantower + Saxo | Locking and aligned windows | Persistence, named layouts and session recovery | Locked execution layouts, explicit edits, save history, recoverable restore. |
| TT + Jigsaw + Optuma | Execution widgets and order management | Depth/tape combination and chart-context depth | Account-scoped execution core with optional sourced microstructure overlays. |
| Murex + Orchestrade + BNY | Exposure/P&L drill-down | Accounting/performance decomposition and audit | Metric → contributing positions → order/fills/fees → calculation receipt. |
| OpenBB + Dataiku + Palantir | Source/parameter metadata understood by AI | Permissioned artifacts and model lifecycle | AI queries permissioned panel contracts and cites exact run/data records. |
| Kibana + Dynatrace + Splunk | Retained filters/time/selection | Compatible intent targets and in-view detail | Context-preserving inspector plus durable entity routes. |
| PagerDuty + Sentinel + CrowdStrike | Investigation context and timeline | Related entities and shared evidence graph | Incident/task workspace with evidence shelf, chronology and authorized recovery. |
| Databricks + DataRobot + W&B | Run/parameter comparison | Compatible models, lineage and trajectory evaluations | Separate predictive-model evidence from agent-quality scorecards. |
| DAS + NinjaTrader | Background layouts can continue work | Hidden-workspace resource cost is documented | Explicit subscription ownership, visible resource budgets and safe suspension. |
| Tableau + Power BI + Retool | Selection/filter actions | Different dashboard/report semantics and server pagination caveats | Define scope, clearing behavior and server-side query filters explicitly. |

This table describes complementary *evidenced behaviors*, not exclusive features or confirmed deficiencies in the other products. B lacking A’s evidence in this packet is U, not “B cannot do it.”

## 5. Canonical capability and integration register

All entries below are proposed dispositions pending current-flow verification. Existing behavior wins unless a demonstrated defect or approved design decision justifies change.

| ID | Capability | Reference anchors | Proposed disposition | Dependencies and acceptance |
|---|---|---|---|---|
| C01 | Named task workspaces, panels and nested groups | P001/P002/P013/P034 | Extend existing workspace/layout modules | Save/restore same panels, context and geometry; report unsupported versions. |
| C02 | Link instrument, account, strategy and time independently | P006/P015/P017/P066/P100 | Map existing context stores; extend verified gaps | A symbol change updates opted-in panels only; order submission never occurs. |
| C03 | Layout lock, edit/undo and recovery | P011/P012/P013 | Configurable addition if absent | Locked execution controls remain stable; recovery does not activate trading. |
| C04 | Dock/resize/maximize with device-aware minimums | P005/P007/P034/P100 | Preserve/extend available containers | Keyboard/touch equivalent; no overlap or lost critical action at zoom. |
| C05 | Column templates, filter groups and saved views | P005/P065/P066/P070/P098 | Improve existing tables | Filter account/time on server; counts and totals use the same scope. |
| C06 | Multi-timeframe chart grids and synchronized cursor | P006/P058/P067 | Extend existing chart renderer | Preserve independent timeframes and source timestamps; missing bars stay missing. |
| C07 | Depth/tape/profile and contextual liquidity | P008/P025/P035 | Optional, data-dependent native workflow | Only display actual provider depth; distinguish futures from OTC quotes. |
| C08 | Order/fill/position blotter plus event history | P007/P030/P031/P048 | Reconcile current execution workflows | Stable IDs, partial-fill/rejection/retry evidence; no duplicate commands. |
| C09 | Portfolio P&L, attribution and cash reconciliation | P045/P050/P051/P052 | Preserve and prove authoritative accounting | Display equations, contract multipliers, fees, mark source and snapshot. |
| C10 | Scenario and risk contribution drill-down | P039/P042/P043/P044/P046 | Surface verified backend capability | Risk rejection links to inputs/limits/version; unavailable analysis stays unavailable. |
| C11 | Evidence inspector with durable route and return state | P071/P072/P073/P078 | Cross-workspace extension | Preserve selection, filters, time, scroll and focus; enforce object permissions. |
| C12 | AI-readable widget metadata and source controls | P086/P100 | Extend panelSchema/context with reviewed contract | Allowlisted data/tool access; server authorization; response cites real source/run. |
| C13 | Agent timeline, tool results and evaluation receipts | P079/P089/P090/P091/P092 | Connect existing task/runtime stores | Actual lifecycle, latency, cost and errors; redacted tool inputs/outputs; cancellation proof. |
| C14 | Model-run comparison and lineage | P084/P085/P087/P088 | Map existing ML dashboard before adding | Same target, split and horizon; provenance, uncertainty and promotion gates visible. |
| C15 | Alert-to-incident-to-trace investigation | P069/P075/P076/P080/P081 | Integrate current observability | Probe/time/source context preserved; empty telemetry is not success. |
| C16 | Historical replay/debug with retained workflow version | P015/P062/P099 | Isolated research operation | No external execution side effects; replay uses retained input and version. |
| C17 | Density, accessibility and responsive focus | P011/P034/P063/P067 | Preserve existing density tokens/floor | Task accuracy, keyboard/touch, zoom and critical-state recognition measured. |
| C18 | Resource-aware 5/10/20 content arrangements | P022/P033/P100 | Device-specific configuration | Profile render/subscription/memory budgets; critical backend monitors continue. |

**External dependencies:** exchange depth, broker connectivity, vendor data, TCA models, licensed embedded charts, GPU/video capacity and notification delivery must be separately authorized and costed. Adopting a functional pattern does not entitle HOPEFX to another vendor’s data or software.

## 6. Proposed page composition

| Workspace / current destinations | Primary visible content | Secondary connected content | Drill-down outcome |
|---|---|---|---|
| Master Control / master-control, reliability | Account/mode/risk/freshness rail; incident/exception list; health grid | Worker/model/feed panels; recent authoritative events | Probe → trace/log/task evidence and recovery receipt. |
| Market / terminal, watchlist, ai-chart | Watchlist, linked chart grid, market timeline | News, economic events, supported depth/tape | Instrument/time observation → raw sourced record. |
| Execution / trade, orders, portfolio | Stable paper/live/account identity; order ticket; risk preview; blotter | Positions, fills, margin and reconciliation | Order → risk decision → fills/fees → position/P&L. |
| Portfolio / performance, pnl, tca | Equity/P&L attribution and position contribution table | Cash/margin, benchmark and execution cost | Total → contribution → ledger/calculation version. |
| Risk / risk-calculator, prop-firm, nuclear | Limits, exposures, scenario differences and rejection queue | Stress factors, volatility inputs and decision history | Risk result → exact assumptions and gate record. |
| Research / backtest, replay, walk-forward | Strategy editor/configuration; chart and run list | Parameters, costs, equity/drawdown and comparable evaluations | Run → dataset/split/code version → simulated trades. |
| ML / ml-ops, intelligence, ab-testing | Candidate comparison, OOS evidence, drift/staleness | Feature statistics, lineage and artifacts | Prediction → approved model/data snapshot and evaluation. |
| AI Hub / ai-core, ai-assistant, chat | Conversation, task board, evidence shelf and user-selected content | Agent/tool trace; research documents; permitted media | Answer → source/tool/run; reviewed action → server receipt. |
| Events / news, calendar, alerts, notifications | Time-ordered news/events and scoped inbox | Linked instrument/portfolio impact and source attribution | Event → original item → linked alert/incident. |
| Operations / observability, security, audit | Exception queues, traces/logs and evidence timeline | Feed health, deploy/release and agent/runtime context | Incident → causal candidates → tests and recovery evidence. |
| Administration / settings, sub-accounts, whitelabel | Roles, integrations, preferences and audit-visible configuration | Account/integration health and permitted resource settings | Change → authorization → persisted receipt/version. |

These are composition proposals, not claims that every target page or backend feature works. Existing public, community, education, support, billing and identity workflows remain in the preservation inventory; moving them into task navigation must not delete them.

## 7. Density geometry and device strategy

“More density” has three independent axes: visible information, functional breadth and evidence depth. A system can retain full breadth while exposing focused evidence when needed. A large backend does not establish browser capacity.

Keep current comfortable/promax/ultra token names and the current data-route ultra floor. Treat font sizes, spacing and touch overrides as measured component decisions, not as permission to reduce every control.

**Illustrative geometry only — no rendered layout or hardware benchmark was run:**

| Scenario | Assumed usable canvas | Grid | Approximate cell before gutters | Consequence |
|---|---:|---:|---:|---|
| Large desktop overview | 2400×1040 px | 5 columns × 4 rows | 480×260 px | 20 monitoring tiles may fit; not twenty full execution interfaces. |
| Laptop overview | 1320×720 px | 5×4 | 264×180 px | Only compact summaries; most rich charts/tickets need focus, tabs or fewer panels. |
| Laptop analysis | 1320×720 px | 3×2 | 440×360 px | Six analysis panels is a geometry candidate, not a proven usability limit. |
| Tablet landscape | 1120×720 px | 2×2 | 560×360 px | Four primary regions plus tabs is a candidate; test actual touch/browser behavior. |
| Mobile | 360×640 px | 1 primary region | Device-sized focus view | Preserve access with tabs/stack/inspectors, not twenty tiny simultaneous controls. |

Gutters, navigation, browser chrome, safe areas, headers, virtual keyboard and zoom reduce these areas. Panel count limits must be tied to minimum size, data workload and measurements. Monitor configuration and active versus passive content must be visible.

**Resource design:** one owned subscription per equivalent data stream; fan-out to opted-in panels; bounded event buffers; batched updates; virtualization; suspension of nonessential hidden rendering; controlled media decoders; cancellation on changed context. Never suspend risk/alerts merely because their panel is hidden.

**Proposed tests:** 5/10/20 content configurations with representative market updates, active charts, tables and video counts disclosed. Measure event-to-visible delay, p95 interaction latency, render frame cost, memory after repeated open/close/restore, subscription count and reconnect behavior. Agree budgets against supported devices before claiming capacity.

## 8. Evidence-first interaction contract

For each panel carry: immutable panel/type ID; title and user purpose; account/instrument/strategy/time context; permission; source/dataset; source and received timestamps; live/paper/demo/delayed/stale/unavailable state; calculation or model version; refresh/subscription ownership; minimum dimensions; empty/error recovery; accessible label; and related entity IDs.

Overview selection opens a scoped collection. Row selection opens a record inspector. A calculation opens contributing records and assumptions. A trace opens related spans/logs. Returning restores context. Long or resumable investigations get durable routes; brief local detail may use a drawer. Keyboard/touch entry points must match pointer capabilities.

Order actions require an authoritative command and receipt; link-group updates are view changes. Restore layout/context must not submit orders or enable strategies. Research replay must be isolated from external execution.

## 9. Priority and verification roadmap

| Order | Work item | Evidence needed before implementation claim |
|---|---|---|
| 1 | Reconstruct current route/capability preservation matrix | Pinned checkout, installed rules, actual callers, role and data dependencies. |
| 2 | Verify accounting/mode/freshness and paper vertical slice | Known quote/fill fixtures, fees/multipliers, risk rejection, restart and reconciled page values. |
| 3 | Trace existing workspace/session/context wiring | Snapshot round-trip, account isolation, pin/restore behavior, unknown-schema handling. |
| 4 | Prototype linked chart/order/risk/position/evidence composition | Material states, keyboard/touch, device/zoom, explicit owner design review. |
| 5 | Extend table/link/inspector foundations | Server-scoped filtering, object authorization, retained selection and focus. |
| 6 | Add AI widget/evidence contract and model/agent comparison | Permissioned tool/query data, citations, actual traces/evaluations, cancellation. |
| 7 | Validate density and resource profiles | Real devices or named representative hardware, disclosed workload, measurements. |
| 8 | Deepen competitor visual benchmark | Versioned official screenshots/public demos, normalized geometry, evidence timestamps and task trials. |

Full research acceptance is **not yet met**: no normalized screenshot corpus, no measured cross-product density, no comprehensive current HOPEFX preservation/runtime proof, and no human usability trials. A reviewable, browser-tested single-flow prototype is now supplied; it does not close the backend or full-product verification gaps. Some product pages remain vendor-level or historical. Do not claim all 100 products were exhaustively interface-audited.

## 10. Visual evidence pass — source illustrations

| Reference | Visually observed composition | Boundary and HOPEFX implication |
|---|---|---|
| LSEG quick-start, September 2023, pages 2 and 7 | Compact global search/tab/action strip above a table; layout chooser depicts 3/4/5/6/8/10-panel presets. | Historical cropped illustrations, not a tested capacity limit. Use clear layout presets and global context; do not infer twenty rich panels from these images. |
| CQG quick reference, copyright 2009, page 2 | Toolbar/menu opens analysis/trading tools; preferences expose execution methods and price-scale behavior. | Shows configuration rather than a populated dense workspace. Preserve explicit interaction-mode controls; do not use it as current UI-density proof. |
| TWS Mosaic annotated illustration | Six content regions: order entry, quote detail, chart, news, portfolio monitor and activity. Layout-lock, type-size and link controls are visible. | Legacy image, 1194×675 pixels. The composition supports connected task regions; tiny labels and pointer-first controls need tablet/keyboard testing. |
| TradingView synchronization illustration | Two chart regions; an open layout menu shows multiple arrangements and separate symbol/interval/crosshair/time/range switches. | Original image 3424×1955 pixels, not a normalized browser viewport. Menu visibility does not prove subscription access or performance for every arrangement. |

| Koyfin My Dashboards, two official images | Three main content regions: a watchlist at left, price-target chart at upper right, and scatter plot below. The populated watchlist illustration shows 20 data rows and five analytic columns (ticker/name/price/sparkline/P-S), plus selection controls. Saved views and groups are visible. | Assets are 2000×1249 and 2000×1250 pixels. This is a count within a published image, not a measured live viewport. Useful density depends on legible rows, columns and task relationships as well as panel count. |

Illustrations were downloaded from public official documentation and inspected locally. Pixel dimensions identify the assets, not actual viewport/CSS-pixel density. LSEG/CQG are PDF page renders; whitespace and document scaling prevent valid direct comparison to application screenshot dimensions. Jigsaw's screenshot download failed with HTTP 502; Quantower's direct HTML request returned 403. Their text evidence remains available, but image inspection is unverified.

Source links: [LSEG guide](https://www.lseg.com/content/dam/lseg/learning-centre/documents/workspace-quick-start-guide.pdf), [CQG guide](https://www.cqg.com/sites/default/files/archive/docs/CQGQuickRef.pdf), [TWS guide](https://www.interactivebrokers.co.uk/en/software/tws.bak/usersguidebook/mosaic/the_mosaic_interface.htm), [TradingView synchronization](https://www.tradingview.com/support/solutions/43000629992-how-to-sync-the-charts-of-my-layout/), [Koyfin My Dashboards](https://www.koyfin.com/help/mydashboards-myd/), [Koyfin dashboard image](https://www.koyfin.com/help/content/images/2024/06/myd-header.png), [Koyfin table image](https://www.koyfin.com/help/content/images/2024/05/dahboard-table.png).

## 10A. Isolated frontend verification and reviewable prototype

### Verification boundary

The 617 frontend files were materialized from arena commit `4b41c65b2c9a2723cec41ba4a94f7cdb54a8251a`, with their Git blob hashes verified. Dependencies and execution were confined to the isolated snapshot. No production code was edited or pushed. The stack at this commit is React 19.2.6, Vite 8.1 and TypeScript 5.9; older React 18 descriptions must not be treated as current.

| Check | Observed result | What it establishes / does not establish |
|---|---|---|
| `npm ci --ignore-scripts --no-audit --no-fund` | Succeeded; 732 packages installed | Dependency installation succeeded in this isolated environment. |
| `npm run build` | Failed, exit 2 | TypeScript reports TS2345 in `AIChat.tsx` at lines 344 and 345. The production build did not complete. |
| Ten selected Vitest files | 98 passed, 0 failed, 0 pending | Selected workspace, density, accessibility wiring, order-state and position-measurement contracts passed. This is not the full test suite. |
| Original frontend dev runtime | 5 routes × 3 widths = 15 views reached their requested paths; no horizontal document overflow or uncaught page errors observed | Route/render evidence with local synthetic auth/account/position fixtures. Backend authorization, broker integration and financial correctness remain unverified. |
| Standalone prototype browser checks | 11 named interaction outcomes passed; 18 layout combinations passed; 0 uncaught page errors | Synthetic single-flow UI behavior and geometry, not production integration. |

The route inspection covered `/dashboard`, `/portfolio`, `/orders`, `/trade`, and `/ai-core` at widths 1440, 834 and 390 CSS pixels. All API requests were intercepted: local fixtures supplied identity/account/positions; unsupported endpoints returned 503. Navigation issued mock auth refresh POSTs; no trading or broker command was observed. This is not proof of actual login, role enforcement, server-side risk or network safety. The app's dev server can render despite the production TypeScript failure.

Selected test files: `workspace_engine.test.ts`, `hub_layout.test.ts`, `hub_staged_contracts_reach_plane.test.tsx`, `hub_multi_display_reaches_plane.test.tsx`, `density_is_not_a_dead_control.test.ts`, `density_is_the_users_choice.test.ts`, `hub_a11y_reaches_the_plane.test.tsx`, `orders_truthful_state.test.tsx`, `position_money_is_measured_not_assumed.test.ts`, and `order_outcome_unknown.test.tsx`.

### Concrete findings and proposed acceptance checks

| Finding | Reproduction evidence | Proposed acceptance |
|---|---|---|
| **Production build blocker: non-stream AI chat call contract** | `AIChat.tsx` passes `HubChatContext` as the fifth argument to `aiAssistantApi.send`; `useApi.ts` defines that argument as `AbortSignal`. TypeScript rejects both call branches. Stream and non-stream signatures differ. | Align the non-stream call and API contract while preserving both context and cancellation. Production build must pass; test outgoing context and abort behavior. No fix is applied by this research packet. |
| **Light-theme financial values have low contrast** | Portfolio balance/equity text computes to `rgb(232,230,225)` on opaque white cards, opacity 1: approximately **1.25:1** contrast. Visually confirmed in the fixture runtime. | Use theme-aware semantic text tokens and verify normal/large text contrast in both themes. The computed card samples substantiate this finding; the heading has transparent ancestors and was not assigned a fabricated background ratio. |
| **Unavailable performance becomes zero** | Performance request returns 503 in the fixture inspection; Portfolio displays zero-valued performance fields. Source `Portfolio.tsx` uses `perf?.total_return_pct ?? 0`, `sharpe_ratio ?? 0`, and `profit_factor ?? 0`. | Missing/error/loading states remain explicitly unavailable. Render 0 only when an authoritative successful measurement is actually zero. |
| **Small shared controls need accessibility review** | Visible dismiss button rectangle about 19×13 CSS pixels; desktop/tablet search about 167×19.5; mobile checkbox about 11×11. | Measure effective target area, spacing and applicable exceptions, then verify keyboard/touch interaction. These rectangles are review flags, not an automatic claim that every control violates WCAG. |
| **Broker guidance needs mode-aware wording** | Shared banner advises connecting a broker while the fixture account is in paper mode (`App.tsx` lines 343/346 at this commit). | Distinguish paper fixtures, disconnected live feeds and live execution readiness. Do not imply that connecting a broker alone makes live trading authorized. |

The fixture contains few rows. Its row counts do not demonstrate sustained dense-table usability or competitor parity. A 97-route source inventory likewise does not establish that all routes work.

### Prototype flow and review scope

Open `HOPEFX_Institutional_Workspace_Prototype.html` in a browser. It is a self-contained local artifact with synthetic data and no external services. The demonstrated path is:

1. Select XAUUSD, XAGUSD or EURUSD; linked panels update without placing an order.
2. Draft side, quantity and stop; review deterministic local risk against a $100 fixture ceiling.
3. Explicitly confirm a simulated fill; inspect position, fee and mark-to-market values.
4. Open the evidence dialog to inspect linked order/risk/fill/position IDs; Escape restores focus.

The fixture uses unit multiplier 1, opening fee $0.25 per unit and initial balance $100,000. Its illustrative chart is not market history. Review controls exercise loading/cancellation, empty/stale/offline/error/expired states, trader/viewer roles, quote movement, interruption/resume, theme and local review notes. A recorded local approval is not authorization to implement, deploy or trade. Other workspace navigation entries are disabled and explicitly remain proposals. Additional 10/20-panel layouts include unmeasured placeholders rather than invented AI/feed/risk results.

The browser audit exercised widths **320, 390, 834, 1194, 1440 and 2560**, each with **5, 10 and 20 panels**. At these 18 combinations, document horizontal overflow stayed within 1 CSS pixel, each panel was at least 180 CSS pixels wide, chart labels remained at least 11 effective pixels, and no visible controls lacked accessible names under the audit's query. Eleven interaction outcomes passed, including stale/role/oversize rejection and dialog focus restoration. Reduced-motion media state was exercised. Native touch, haptics, screen-reader usability, browser diversity, high zoom and human task speed are not established by this run.

During prototype verification, narrow-screen implicit grid columns and shrinking SVG label sizes were found and corrected in the standalone prototype. They are not asserted as production HOPEFX defects. Current light-theme desktop and mobile prototype renders were inspected locally.

### Next verification required

The build blocker and truthful missing-value/theme issues should be resolved in a separately authorized implementation pass. Then run a real backend paper flow with quote/fill/fee/multiplier evidence, reload reconciliation, actual roles and permission failures. Extend route preservation coverage beyond these five views. Benchmark meaningful table workloads and linked subscriptions on named devices. Complete normalized competitor visual/task comparisons where access permits. Neither the 100-product documentation pass nor this local prototype proves full institutional production readiness.

## 11. Product records and capability matrix

Matrix columns encode evidenced patterns only: W workspace/layout organization; L linking; C chart-specific analysis; T table/filter/view behavior; E execution/order/depth; B blotter/order lifecycle; P portfolio/performance; R risk/scenarios; A AI-specific workflow; J alerts/monitoring notification workflow; Q quantitative research/model/run/workflow testing; O operations/trace/log investigation; D drill-down.

A marked cell uses the record’s evidence class. A dash means **U/not established in examined evidence**, never confirmed absence. Each record’s scope and cited sources qualify its cells. AI and ordinary alerts have separate columns. A dash in either column means unknown in this review. Machine-readable records distinguish exact pattern wording.

| ID | Platform | W | L | C | T | E | B | P | R | A | J | Q | O | D |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| P001 | Bloomberg Launchpad | D | D | — | — | — | — | — | — | — | D | — | — | — |
| P002 | LSEG Workspace | H | — | — | — | — | — | — | — | — | — | — | — | — |
| P003 | FactSet Workstation | V | — | — | — | — | — | V | — | V | V | — | — | — |
| P004 | S&P Capital IQ Pro | V | — | V | — | — | — | — | — | — | — | — | — | — |
| P005 | Koyfin | D | — | D | D | — | — | — | — | — | — | — | — | — |
| P006 | TradingView | D | D | D | — | — | — | — | — | — | — | — | — | — |
| P007 | Trading Technologies TT | D | — | — | — | D | D | — | — | — | — | — | — | — |
| P008 | CQG Integrated Client | V | — | V | — | V | V | — | — | — | — | — | — | — |
| P009 | CME Direct | — | — | — | D | D | — | — | — | — | — | — | — | — |
| P010 | ICE Connect | V | — | V | V | — | — | — | — | — | V | — | — | — |
| P011 | Interactive Brokers TWS Mosaic | H | H | — | H | H | — | — | — | — | — | — | — | — |
| P012 | SaxoTraderPRO | D | D | — | — | — | — | — | — | — | — | — | — | — |
| P013 | Quantower | D | — | — | — | — | — | — | — | — | — | — | — | — |
| P014 | Bookmap | D | — | D | — | — | — | — | — | — | — | — | — | — |
| P015 | MotiveWave | — | D | D | — | D | — | — | — | — | — | — | — | — |
| P016 | MultiCharts | D | — | D | — | D | — | — | — | — | — | — | — | — |
| P017 | TradeStation | D | D | — | — | — | — | — | — | — | — | — | — | — |
| P018 | cTrader | D | D | D | — | — | — | — | — | — | D | — | — | — |
| P019 | MetaTrader 5 | D | — | D | D | D | — | — | — | — | D | — | — | — |
| P020 | QuantConnect LEAN cloud platform | — | — | — | — | — | — | — | — | — | — | D | D | — |
| P021 | thinkorswim | D | — | D | — | D | — | — | — | — | — | — | — | — |
| P022 | NinjaTrader | D | — | — | — | — | — | — | — | — | — | — | — | — |
| P023 | Sierra Chart | D | — | D | — | D | — | — | — | — | — | — | — | — |
| P024 | ATAS | D | — | D | — | D | — | — | — | — | — | — | — | — |
| P025 | Jigsaw daytradr | D | — | — | — | D | — | — | — | — | — | — | — | — |
| P026 | Rithmic R Trader Pro | — | — | — | — | D | D | D | — | — | — | — | — | — |
| P027 | Iress Pro | — | — | V | — | — | — | V | — | — | — | — | — | — |
| P028 | FlexTrade FlexTRADER EMS | — | — | — | — | V | V | — | — | — | — | — | — | — |
| P029 | ION Fidessa | — | — | — | V | V | — | — | — | — | V | — | — | — |
| P030 | LSEG REDI EMS | V | — | — | — | V | V | V | — | — | — | — | — | — |
| P031 | TORA OEMS | — | — | — | — | V | V | V | — | — | — | — | — | — |
| P032 | Sterling Trader Pro | D | D | — | — | D | — | — | — | — | — | — | — | — |
| P033 | DAS Trader Pro | D | — | — | — | D | — | — | — | — | — | — | — | — |
| P034 | EdgeProX | D | — | D | — | D | — | — | — | — | — | D | — | — |
| P035 | Optuma | — | — | D | — | D | — | — | — | — | — | — | — | — |
| P036 | eSignal | H | — | H | — | — | — | — | — | — | — | — | — | — |
| P037 | BlackRock Aladdin | — | — | — | — | — | — | V | V | — | — | — | — | — |
| P038 | SimCorp One | — | — | — | — | — | — | V | V | V | — | — | — | — |
| P039 | Charles River IMS | — | — | — | — | V | — | V | V | — | — | — | — | — |
| P040 | Bloomberg AIM | V | — | — | — | V | — | V | V | — | — | — | — | — |
| P041 | SS&C Eze Investment Suite | — | — | — | — | V | — | V | — | — | — | — | — | — |
| P042 | MSCI BarraOne | — | — | — | — | — | — | V | V | — | — | — | — | — |
| P043 | Axioma Risk | — | — | — | — | — | — | V | V | — | — | — | — | — |
| P044 | Bloomberg MARS | — | — | — | — | — | — | V | V | — | — | — | — | — |
| P045 | Orchestrade | — | — | — | — | — | — | V | V | — | — | — | — | — |
| P046 | Murex MX.3 | — | — | — | — | — | — | V | V | — | — | — | — | — |
| P047 | Nasdaq Calypso | V | — | — | — | V | — | V | V | — | — | — | — | — |
| P048 | FIS Cross-Asset Trading and Risk Platform | — | — | — | — | V | — | V | V | — | — | — | — | — |
| P049 | SS&C Advent APX | — | — | — | — | — | — | V | — | — | — | — | — | — |
| P050 | SS&C Geneva | — | — | — | — | — | — | V | — | — | — | — | — | — |
| P051 | Enfusion | — | — | — | — | V | — | V | V | — | — | — | — | — |
| P052 | BNY Performance Solutions (Eagle lineage) | — | — | — | — | — | — | V | V | — | — | — | — | — |
| P053 | Alfa Systems (asset finance) | — | — | — | V | — | — | — | — | — | — | — | — | — |
| P054 | Kyriba | — | — | — | V | — | — | — | V | — | — | — | — | — |
| P055 | ION Reval | V | — | — | — | — | — | — | V | — | V | — | — | — |
| P056 | Wind Financial Terminal | — | — | V | — | — | — | V | — | — | — | — | — | — |
| P057 | Eastmoney Choice Financial Terminal | D | — | D | — | — | — | — | — | D | — | — | — | — |
| P058 | ProRealTime | — | — | D | — | D | — | — | — | — | — | D | — | — |
| P059 | AmiBroker | D | — | D | — | — | — | — | — | — | — | D | — | — |
| P060 | Nelogica Profit trading platform | — | — | D | — | — | — | — | — | — | — | D | — | — |
| P061 | Wealth-Lab | — | — | — | — | — | — | — | — | — | — | H | — | — |
| P062 | Trading Blox | — | — | D | — | — | — | — | — | — | — | D | — | — |
| P063 | OptionNet Explorer | — | — | — | — | — | — | D | — | — | — | D | — | — |
| P064 | TrendSpider | D | D | D | — | — | — | — | — | — | D | — | — | — |
| P065 | Scanz | — | — | D | D | — | — | — | — | — | D | — | — | — |
| P066 | TC2000 | — | D | D | — | — | — | — | — | — | — | — | — | — |
| P067 | StockCharts ACP | D | D | D | — | — | — | — | — | — | — | — | — | — |
| P068 | VectorVest | H | — | — | H | — | — | — | — | — | H | — | — | — |
| P069 | Grafana | — | — | — | — | — | — | — | — | — | — | — | D | — |
| P070 | Datadog | D | — | — | D | — | — | — | — | — | — | — | D | — |
| P071 | Splunk Enterprise | — | — | — | — | — | — | — | — | — | — | — | D | D |
| P072 | Elastic Kibana | — | — | — | — | — | — | — | — | — | — | — | D | D |
| P073 | Dynatrace | — | — | — | — | — | — | — | — | — | — | — | D | D |
| P074 | New Relic | — | — | — | D | — | — | — | — | — | — | — | D | — |
| P075 | Honeycomb | D | — | — | — | — | — | — | — | — | — | — | D | — |
| P076 | Sentry | — | — | — | — | — | — | — | — | — | — | — | D | D |
| P077 | Chronosphere | — | — | — | — | — | — | — | — | — | — | — | D | D |
| P078 | OpenSearch Dashboards | — | — | — | — | — | — | — | — | — | — | — | D | D |
| P079 | PagerDuty | — | — | — | — | — | — | — | — | D | — | — | D | D |
| P080 | ServiceNow ITOM Service Operations Workspace | H | — | — | — | — | — | — | — | — | — | — | H | — |
| P081 | Microsoft Sentinel | — | — | — | — | — | — | — | — | — | — | — | H | H |
| P082 | CrowdStrike Falcon | — | — | — | — | — | — | — | — | — | — | — | V | V |
| P083 | Palo Alto Cortex XSIAM | D | — | — | D | — | — | — | — | D | — | — | D | — |
| P084 | Palantir Foundry | — | — | — | — | — | — | — | — | D | — | D | — | — |
| P085 | Databricks | — | — | — | D | — | — | — | — | — | — | D | — | — |
| P086 | Dataiku DSS | D | — | — | — | — | — | — | — | D | — | D | — | — |
| P087 | DataRobot | — | — | — | — | — | — | — | — | — | — | D | — | D |
| P088 | Domino Data Lab | — | — | — | — | — | — | — | — | — | — | D | D | — |
| P089 | Weights & Biases | — | — | — | — | — | — | — | — | D | — | D | D | — |
| P090 | Arize AX | — | — | — | — | — | — | — | — | D | — | D | D | — |
| P091 | LangSmith | — | — | — | — | — | — | — | — | D | — | — | D | — |
| P092 | Langfuse | — | — | — | — | — | — | — | — | D | — | — | D | — |
| P093 | Dify | — | — | — | — | — | — | — | — | D | — | D | — | — |
| P094 | Tableau | — | D | — | — | — | — | — | — | — | — | — | — | D |
| P095 | Microsoft Power BI | — | — | — | D | — | — | — | — | — | — | — | — | D |
| P096 | Qlik Sense | — | — | — | D | — | — | — | — | — | — | — | — | D |
| P097 | Apache Superset | — | — | — | D | — | — | — | — | — | — | — | — | D |
| P098 | Retool | — | — | — | D | — | — | — | — | — | — | — | — | — |
| P099 | n8n | — | — | — | — | — | — | — | — | — | — | D | D | — |
| P100 | OpenBB Workspace | D | D | D | D | — | — | — | — | D | — | — | — | — |

## 12. Detailed product records

Every proposed adaptation is inference/design work. No record implies a verified HOPEFX implementation, vendor exclusivity or measured superiority.

### P001 — Bloomberg Launchpad

- **Category / evidence / user:** terminal; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Linked market monitors, charts and news; reusable views.
- **HOPEFX proposal:** Link instrument context across market, news and research panels.
- **Limits and next verification:** Detailed linking guide is vendor-authored but university-hosted; authenticated behavior not tested. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.bloomberg.com/professional/insights/technology/bloomberg-terminal-essentials-ib-worksheets-launchpad/) · [2](https://my.lerner.udel.edu/wp-content/uploads/BB-Getting-Started-in-Launchpad.pdf)

### P002 — LSEG Workspace

- **Category / evidence / user:** terminal; H; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Layouts containing multiple apps, panels and workflow sheets; job-tailored navigation.
- **HOPEFX proposal:** Provide workflow sheets and versioned saved layouts.
- **Limits and next verification:** Quick-start guide is dated September 2023. Device parity and single-session restriction must be rechecked against the deployed version. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.lseg.com/content/dam/lseg/learning-centre/documents/workspace-quick-start-guide.pdf) · [2](https://thesource.lseg.com/TheSource/getfile/download/e3c972e1-0610-499f-a292-15c8739db94c)

### P003 — FactSet Workstation

- **Category / evidence / user:** terminal; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Integrated screening, alerting, research and portfolio analytics with configurable workflows.
- **HOPEFX proposal:** Connect research results to portfolio context and notifications.
- **Limits and next verification:** Product page describes vendor capabilities; exact panel geometry remains unknown. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.factset.com/marketplace/catalog/product/factset-workstation) · [2](https://www.factset.com/solutions/portfolio-analytics)

### P004 — S&P Capital IQ Pro

- **Category / evidence / user:** terminal; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Custom dashboard widgets, technical charting and geographic analysis.
- **HOPEFX proposal:** Combine company, macro and geographic context without hiding source data.
- **Limits and next verification:** Capital IQ legacy guide is not automatically evidence of Pro behavior. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.spglobal.com/market-intelligence/en/solutions/products/sp-capital-iq-pro) · [2](https://www.cbs.dk/sites/default/files/2025-11/sp_capital_iq_-_user_guide.pdf)

### P005 — Koyfin

- **Category / evidence / user:** terminal; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Resizable dashboard widgets and reusable watchlist column/group/sort templates.
- **HOPEFX proposal:** Save table-view templates independently from workspace layout.
- **Limits and next verification:** Template changes and autosave policies must be explicit. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.koyfin.com/help/mydashboards-myd/) · [2](https://www.koyfin.com/help/charts-and-graphs/)

### P006 — TradingView

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Chart synchronization can separately include symbol, crosshair, interval, time and range.
- **HOPEFX proposal:** Offer per-parameter link controls with clear group membership.
- **Limits and next verification:** Drawing synchronization applies to charts sharing a symbol. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.tradingview.com/support/solutions/43000629992-how-to-sync-the-charts-of-my-layout/) · [2](https://www.tradingview.com/support/solutions/43000761094-how-to-sync-selected-charts/)

### P007 — Trading Technologies TT

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Widget catalog includes account selection, order management, fills and ladder execution.
- **HOPEFX proposal:** Organize account-scoped execution widgets inside multi-window workspaces.
- **Limits and next verification:** Widget availability depends on environment; trading access requires entitlement. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://library.tradingtechnologies.com/trade/overview/widgets/description-widgets/available-widgets/) · [2](https://library.tradingtechnologies.com/trade/overview/tt-desktop/description-tt-desktop/workspaces-in-tt-desktop/)

### P008 — CQG Integrated Client

- **Category / evidence / user:** execution; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Portfolio monitor combines routing, expandable depth and multi-interval studies.
- **HOPEFX proposal:** Put related depth, chart studies and order/position state together.
- **Limits and next verification:** Exchange order types and supported data depend on connectivity. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.cqg.com/products/cqg-integrated-client) · [2](https://www.cqg.com/sites/default/files/archive/docs/CQGQuickRef.pdf)

### P009 — CME Direct

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Watch/strategy grids, quick filters and side-by-side listed and OTC markets.
- **HOPEFX proposal:** Use product-specific grid presets and visible venue identity.
- **Limits and next verification:** Broker/trader permissions and relationships constrain available markets. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](http://www.cmegroup.com/trading/cme-direct/cme-direct-overview.html) · [2](https://www.cmegroup.com/tools-information/webhelp/cme-direct/cme-direct-trader-broker/Content/GettingStarted.html)

### P010 — ICE Connect

- **Category / evidence / user:** terminal; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Watchlists feed other widgets; grid/tile/streaming views, charts, alerts and news.
- **HOPEFX proposal:** Allow multiple presentations of the same instrument collection.
- **Limits and next verification:** ICE Connect Web differs from desktop; entitlements and delay status matter. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.ice.com/fixed-income-data-services/access-and-delivery/desktop-web-platforms/ice-connect) · [2](https://www.ice.com/fixed-income-data-services/access-and-delivery/ice-connect-web)

### P011 — Interactive Brokers TWS Mosaic

- **Category / evidence / user:** execution; H; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Drag-and-snap workspace, colored link groups and deliberate layout unlocking.
- **HOPEFX proposal:** Add layout lock and visible links around a stable execution core.
- **Limits and next verification:** Archived guide path; current QuickStart corroborates linking, geometry needs verification. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.interactivebrokers.co.uk/en/software/tws.bak/usersguidebook/mosaic/the_mosaic_interface.htm) · [2](https://www.interactivebrokers.com/en/trading/tws-quickstart.php/1000)

### P012 — SaxoTraderPRO

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Modules can be added, duplicated and linked; workspaces save and can revert.
- **HOPEFX proposal:** Offer named layouts, session-start recovery and explicit reset.
- **Limits and next verification:** Current desktop naming and older SaxoTraderPRO guide span different dates. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.help.saxo/hc/en-gb/articles/360032966071-Setting-up-your-workspace-in-SaxoTrader-for-desktop) · [2](https://www.help.saxo/hc/en-hk/articles/360001278266-Saving-and-managing-Workspaces-in-SaxoTraderPRO)

### P013 — Quantower

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Workspaces organize panels and groups; lock plus autosave and manual save.
- **HOPEFX proposal:** Build persistent, recoverable workspace presets.
- **Limits and next verification:** Saved-layout compatibility and runtime serialization require tests. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.quantower.com/quantower/general-settings/workspaces-binds-groups) · [2](https://help.quantower.com/quantower/general-settings/standalone-panels)

### P014 — Bookmap

- **Category / evidence / user:** microstructure; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Instrument tabs detach into windows; workspace stores subscribed symbols and display settings.
- **HOPEFX proposal:** Separate instrument workspaces while retaining data-subscription ownership.
- **Limits and next verification:** Loading a workspace can restore subscriptions; it must not imply trading authorization. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://bookmap.com/knowledgebase/docs/KB-GettingStarted-OpenMainWindow) · [2](https://bookmap.com/knowledgebase/docs/KB-SettingUpAndOperating-ExportImportBookmapFiles)

### P015 — MotiveWave

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Link modes distinguish symbol, bar size and replay groups across chart, DOM and tape.
- **HOPEFX proposal:** Support replay-scoped synchronization independently of live context.
- **Limits and next verification:** Template synchronization and replay behavior need independent scope controls. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.motivewave.com/user-guide/charts-1/linking-charts) · [2](https://docs.motivewave.com/user-guide/console-1/docking-framework-guide/introduction)

### P016 — MultiCharts

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Current interface adds command field, collapsible actions, workspace tabs and broker-profile panel.
- **HOPEFX proposal:** Use keyboard commands and compact action surfaces while preserving discoverability.
- **Limits and next verification:** Old work-area page explicitly predates version 16; use current guide. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.multicharts.com/trading-software/index.php?title=MultiCharts_Interface%3A_Working_With_the_Main_Window) · [2](https://www.multicharts.com/traders-blog/multicharts-16-0-release/) · [3](https://www.multicharts.com/trading-software/index.php?title=MultiCharts_Work_Area)

### P017 — TradeStation

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Symbol and interval links can be local to a workspace or global across workspaces.
- **HOPEFX proposal:** Let users choose workspace-local versus cross-workspace links.
- **Limits and next verification:** Global scope can unexpectedly change other views; show scope visibly. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.tradestation.com/10_00/eng/TradeStationHelp/window_linking/window_linking.htm) · [2](https://help.tradestation.com/10_00/eng/TradeStationHelp/desktop/about_workspaces.htm)

### P018 — cTrader

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Cloud workspaces save charts, quick-trade parameters, lists and appearance; chart linking.
- **HOPEFX proposal:** Separate reusable layout from account-specific execution state.
- **Limits and next verification:** Web and desktop workspaces are explicitly not interchangeable. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.ctrader.com/ctrader/interface/workspaces/) · [2](https://help.ctrader.com/ctrader/charts/linked-charts/)

### P019 — MetaTrader 5

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Customizable toolbars, market watch, charts and multifunction toolbox for trades and logs.
- **HOPEFX proposal:** Keep order state, account history and diagnostics accessible from one shell.
- **Limits and next verification:** Profile restoration and algorithm behavior need safe isolated tests. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.metatrader5.com/en/terminal/help/startworking/interface) · [2](https://www.metatrader5.com/en/terminal/help/charts_analysis/charts)

### P020 — QuantConnect LEAN cloud platform

- **Category / evidence / user:** quant; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Browser IDE combines split editors, research notebooks, resource nodes and algorithm logs.
- **HOPEFX proposal:** Build research workbench with experiment/resource/log context.
- **Limits and next verification:** Multiple editing browser tabs can create synchronization conflicts. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.quantconnect.com/docs/v2/cloud-platform/projects/ide) · [2](https://www.quantconnect.com/lean/15905/desktop-charting-with-lean/)

### P021 — thinkorswim

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Task-specific workspaces combine sidebar gadgets, trade/analyze pages and flexible chart grids.
- **HOPEFX proposal:** Provide task presets for monitoring, active trading and longer-horizon analysis.
- **Limits and next verification:** Preset descriptions do not establish arbitrary panel counts or tablet usability. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://toslc.thinkorswim.com/center/howToTos/thinkManual/Getting-Started/Workspaces) · [2](https://toslc.thinkorswim.com/center/howToTos/thinkManual/charts)

### P022 — NinjaTrader

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Desktop workspaces retain monitor geometry; hidden workspaces can keep calculations active.
- **HOPEFX proposal:** Show which layouts are open, visible or still consuming resources.
- **Limits and next verification:** Desktop layouts do not sync to web/mobile; closing windows before save can lose layout. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://support.ninjatrader.com/s/article/Workspaces-NinjaTrader-Desktop) · [2](https://support.ninjatrader.com/eu/s/article/Modules-Web?language=en_US)

### P023 — Sierra Chart

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Chartbooks collect charts, DOM, tape and spreadsheets with tile/cascade and tab navigation.
- **HOPEFX proposal:** Maintain instrument workbooks and rapid workspace switching.
- **Limits and next verification:** Desktop-specific conventions need adaptation for touch and browsers. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.sierrachart.com/index.php?page=doc%2FChartbooks.html) · [2](https://www.sierrachart.com/index.php?page=doc%2FGettingStarted.php)

### P024 — ATAS

- **Category / evidence / user:** microstructure; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Layout groups/layers collect charts and DOM; named workspaces organize the set.
- **HOPEFX proposal:** Use task layers and stable layout navigation for many instruments.
- **Limits and next verification:** Workspace and layout are distinct organizational levels. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.atas.net/en/support/solutions/articles/72000602557-layout-settings) · [2](https://help.atas.net/en/support/solutions/articles/72000602516-workspace-setting)

### P025 — Jigsaw daytradr

- **Category / evidence / user:** microstructure; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Depth & Sales combines depth, executed trades, profile and pulling/stacking; workspaces share files.
- **HOPEFX proposal:** Combine related microstructure evidence in one inspectable panel.
- **Limits and next verification:** Depth is limited by actual provider data; futures evidence is not OTC XAUUSD depth. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://daytradr.jigsawtrading.com/workspaces.html) · [2](https://daytradr.jigsawtrading.com/dands.html)

### P026 — Rithmic R Trader Pro

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Front end exposes quotes, depth, orders, positions, performance and risk limits; plugin connection mode.
- **HOPEFX proposal:** Display execution and risk state while sharing an owned data connection.
- **Limits and next verification:** Parallel direct connections can disconnect the first; plugin gateway must remain running. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.rithmic.com/platforms/guides) · [2](https://www.rithmic.com/r-trader-pro)

### P027 — Iress Pro

- **Category / evidence / user:** terminal; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Configurable market-data interface integrates news, charts and portfolio/trading systems.
- **HOPEFX proposal:** Bring news and company/instrument details into linked analysis.
- **Limits and next verification:** Product/factsheet claims; layout measurements and licensed feeds remain unknown. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.iress.com/software/trading-and-market-data/pro/) · [2](https://www.iress.com/media/documents/2026_Iress_Pro_Factsheet_v1_1.pdf)

### P028 — FlexTrade FlexTRADER EMS

- **Category / evidence / user:** execution; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Customizable broker-neutral EMS connects execution, automation and TCA feedback.
- **HOPEFX proposal:** Show execution cost evidence beside routing decisions.
- **Limits and next verification:** API-first product claims do not prove HOPEFX has matching backend workflows. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://flextrade.com/products/flextrader-execution-management-system/) · [2](https://flextrade.com/products/automation-analytics/)

### P029 — ION Fidessa

- **Category / evidence / user:** execution; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Configurable desktop menus, order tags, search, alerts and exception-focused workflow.
- **HOPEFX proposal:** Create exception-first blotter with tags and scoped search.
- **Limits and next verification:** Marketing overview; live screen behavior and density need a demo. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://iongroup.com/resource-center/markets/fidessa-desktop/) · [2](https://iongroup.com/products/markets/fidessa/)

### P030 — LSEG REDI EMS

- **Category / evidence / user:** execution; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Workspace-embedded order blotter and position/P&L/NAV/exposure monitoring.
- **HOPEFX proposal:** Connect research to orders and reconciled portfolio state.
- **Limits and next verification:** Distinct execution product inside Workspace; brokerage and trading entitlements apply. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.lseg.com/en/data-analytics/products/workspace/redi-on-workspace-oems) · [2](https://www.lseg.com/en/data-analytics/products/workspace/redi-on-workspace-oems/extend-workspace-into-trading-workflow/connect-workspace-workflows-to-redi)

### P031 — TORA OEMS

- **Category / evidence / user:** execution; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** OEMS presents lifecycle TCA, ranked breakdowns and analytics in blotters or reporting dashboards.
- **HOPEFX proposal:** Inspect broker/venue execution quality from the originating order.
- **Limits and next verification:** TCA models and recommendations are external capabilities until implemented and verified. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.lseg.com/en/data-analytics/trading-solutions/multi-asset-trading/tora) · [2](https://server-api.docs.tora.com/)

### P032 — Sterling Trader Pro

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Saved layouts, window linking/snapping and coordinated window movement.
- **HOPEFX proposal:** Keep stable linked trading window clusters.
- **Limits and next verification:** Startup window restoration is a display action; distinguish it from order execution. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://portal.sterlingtradingtech.com/product-tutorials/sterling-trader-pro) · [2](https://portal.sterlingtradingtech.com/product-tutorials/sterling-trader-pro/adding-windows)

### P033 — DAS Trader Pro

- **Category / evidence / user:** execution; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Tabs or hotkeys switch desktops; background tabs can keep streaming data.
- **HOPEFX proposal:** Offer resource-aware layout switching and visible subscription budgets.
- **Limits and next verification:** Documented bandwidth difference between tabbed layouts and separate desktops. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://mirror.dastrader.com/docs/das-trader-pro-using-multiple-layouts/) · [2](https://mirror.dastrader.com/docs/download-das-trader-pro-layout-files/)

### P034 — EdgeProX

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Pages can mix charts, accounts, positions, scanners and optimization panels.
- **HOPEFX proposal:** Let research and trading panels coexist within task presets.
- **Limits and next verification:** Page types describe intent rather than restricting every panel type. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://support.edgeclear.com/portal/en/kb/articles/create-a-new-p) · [2](https://support.edgeclear.com/portal/en/kb/edgeprox/charting)

### P035 — Optuma

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Depth can be shown on the chart price scale with hover details.
- **HOPEFX proposal:** Offer contextual depth overlay with a dedicated detail view.
- **Limits and next verification:** Requires compatible Level II data; do not infer universal depth availability. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.optuma.com/kb/settings/workspace/charts/) · [2](https://www.optuma.com/kb/data/live-data-functions/depth-on-price-scale/)

### P036 — eSignal

- **Category / evidence / user:** terminal; H; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Retrieved Connect/legacy help describes quote strips, pages and linked windows.
- **HOPEFX proposal:** Study compact quote rails and saved-page recovery as historical references.
- **Limits and next verification:** Product/version match to current eSignal is unresolved; source-limited, not current UI proof. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://download.esignal.com/products/da/help/navigation/workspaces_and_pages/workspaces_-_general/workspace_layout.htm) · [2](https://download.esignal.com/products/da/help/navigation/workspaces_and_pages/about_workspaces.htm) · [3](https://kb.esignal.com/hc/en-us/articles/6362135885211-eSignal-10-6-Market-Depth-Window-Basics)

### P037 — BlackRock Aladdin

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Shared portfolio/risk framework covers public/private assets and investment lifecycle.
- **HOPEFX proposal:** Unify exposure, returns and risk through common data identities.
- **Limits and next verification:** Vendor overview; operational latency and current screen layout not measured. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.blackrock.com/aladdin/home) · [2](https://www.blackrock.com/aladdin/platforms/products/aladdin-risk)

### P038 — SimCorp One

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Shared live data foundation connects positions, cash, risk and accounting; conversational layer prepares reviewed outputs.
- **HOPEFX proposal:** Keep AI assistance grounded in the same portfolio dataset.
- **Limits and next verification:** Real-time and AI claims are vendor-documented; autonomous execution is not established. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.simcorp.com/solutions/simcorp-one) · [2](https://www.simcorp.com/solutions/simcorp-one/simcorp-one-neo)

### P039 — Charles River IMS

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Filter/pivot portfolio views, what-if sandbox, risk/compliance impact and trade-through-settlement tracking.
- **HOPEFX proposal:** Make scenario comparison and trade lifecycle drill-down first-class.
- **Limits and next verification:** Product descriptions need runtime verification before financial correctness claims. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.crd.com/solutions/portfolio-management) · [2](https://www.crd.com/wp-content/uploads/2026/01/CRD_Charles-River-IMS.pdf)

### P040 — Bloomberg AIM

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Customizable workspace connects portfolio decisions, order/execution management and compliance.
- **HOPEFX proposal:** Tie scenario decisions to orders with explicit risk checks.
- **Limits and next verification:** Separate enterprise AIM workflow from general Terminal/Launchpad configuration. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://professional.bloomberg.com/products/trading/order-management-system/aim/) · [2](https://professional.bloomberg.com/products/bloomberg-terminal/portfolio-analytics/)

### P041 — SS&C Eze Investment Suite

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Suite supports central-fund oversight alongside independent manager workflows.
- **HOPEFX proposal:** Offer pod-level views with fund-level reconciliation and shared definitions.
- **Limits and next verification:** Overview provides organizational behavior, not detailed UI measurements. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://info.ezesoft.com/eze-investment-suite-multi-managers-overview) · [2](https://sscmarketplace.ezesoftcloud.com/insights/blog/what-eze-investment-suite)

### P042 — MSCI BarraOne

- **Category / evidence / user:** risk; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Holdings-based risk, return attribution, stress tests and interactive reporting.
- **HOPEFX proposal:** Build consistent risk-to-performance drill-down by holdings and factor.
- **Limits and next verification:** Public capability page; calculation model/version must accompany any adopted pattern. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.msci.com/data-and-analytics/portfolio-management/barra-one) · [2](https://developer.msci.com/apis/barraone-developers-toolkit-interactive-bdti)

### P043 — Axioma Risk

- **Category / evidence / user:** risk; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Interactive and batch multi-asset risk with decomposition by grouping and time.
- **HOPEFX proposal:** Compare risk changes across snapshots and attribution dimensions.
- **Limits and next verification:** Risk and Portfolio Analytics are distinct modules; combined availability not assumed. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.simcorp.com/solutions/axioma-solutions/axioma-risk) · [2](https://www.simcorp.com/solutions/axioma-solutions/axioma-portfolio-optimizer/axioma-portfolio-analytics)

### P044 — Bloomberg MARS

- **Category / evidence / user:** risk; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Consolidated cross-product risk, scenario analysis and snapshot-consistent calculations.
- **HOPEFX proposal:** Bind every risk view to a known market-data snapshot.
- **Limits and next verification:** Terminal/API delivery and vendor pricing models are external dependencies. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://professional.bloomberg.com/products/risk/mars/) · [2](https://data.bloomberglp.com/professional/sites/10/MARS-Market-Risk-Brochure.pdf)

### P045 — Orchestrade

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Dashboard combines positions/P&L/risk with drill-down by position, grouping and factor.
- **HOPEFX proposal:** Make every exposure total open its contributing records.
- **Limits and next verification:** Client GUI, reporting and web portal maturity vary; no browser parity claim. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.orchestrade.com/hedge-funds/) · [2](https://www.orchestrade.com/technology/)

### P046 — Murex MX.3

- **Category / evidence / user:** risk; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Exposure drill-down from global position to individual trades; P&L and sensitivity views.
- **HOPEFX proposal:** Use portfolio → factor/currency → position → trade paths.
- **Limits and next verification:** Specific FX-options screen evidence is not universal across asset classes. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.murex.com/en/insights/brochure/mx3-risk-control) · [2](https://www.murex.com/en/insights/article/murex-fx-options-product-spotlight-real-time-portfolio-management)

### P047 — Nasdaq Calypso

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Configurable workstations show live positions/risk/P&L with centralized compliance and order generation.
- **HOPEFX proposal:** Combine portfolio decision context with pre-trade checks.
- **Limits and next verification:** Client configuration and asset-class dashboards differ. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.nasdaq.com/solutions/fintech/nasdaq-calypso/front-office) · [2](https://www.nasdaq.com/products/fintech/calypso/front-office)

### P048 — FIS Cross-Asset Trading and Risk Platform

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Front-to-back trading, order management, P&L and positions with risk controls.
- **HOPEFX proposal:** Align execution, ledger and risk over one authoritative lifecycle.
- **Limits and next verification:** Former Front Arena counted once; no claim of same current layout across installations. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.fisglobal.com/products/fis-cross-asset-trading-and-risk-platform) · [2](https://www.fisglobal.com/-/media/fisglobal/files/pdf/brochure/cm_cross_asset_trading_and_risk_platform_buy_side_brochure.pdf)

### P049 — SS&C Advent APX

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Portfolio/client records and cloud-accessible Data Lens dashboards/reporting.
- **HOPEFX proposal:** Connect reporting to account identity and source lineage.
- **Limits and next verification:** Client relationship workflows are adjacent; not all belong in trading execution. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.advent.com/solutions/advent-portfolio-exchange/) · [2](https://www.advent.com/resources/all-resources/brief-portfolio-management-and-trading/)

### P050 — SS&C Geneva

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Multi-currency portfolio/accounting with reconciliation and exception governance.
- **HOPEFX proposal:** Add accounting-level reconciliation behind performance summaries.
- **Limits and next verification:** Investment accounting conventions need mapping to leveraged gold contracts. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.advent.com/geneva/) · [2](https://www.advent.com/resources/all-resources/product-preview-geneva/)

### P051 — Enfusion

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Unified positions/P&L/cash connected to OEMS and inline compliance.
- **HOPEFX proposal:** Show portfolio and execution views from the same account state.
- **Limits and next verification:** Vendor real-time claims are not measured latency or correctness evidence. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://cwan.com/products/enfusion/) · [2](https://cms.enfusion.com/wp-content/uploads/2024/01/Portfolio-Workbench-One-Pager_112423.pdf)

### P052 — BNY Performance Solutions (Eagle lineage)

- **Category / evidence / user:** portfolio; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Performance book of record, return attribution and drill-through analytics with audit/version control.
- **HOPEFX proposal:** Version performance calculations and trace totals to underlying records.
- **Limits and next verification:** Current source is BNY Performance Solutions; historical Eagle name retained as alias. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.bny.com/corporate/global/en/solutions/data-and-analytics/performance-measurement.html) · [2](https://digitalacademy.bny.com/courses/how-to-navigate-in-the-eagle-product-suite)

### P053 — Alfa Systems (asset finance)

- **Category / evidence / user:** treasury; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Asset-finance operational data store supports custom dashboards, reporting and snapshots.
- **HOPEFX proposal:** Reuse data-lineage/reconciliation patterns for operations reporting.
- **Limits and next verification:** Asset finance, not securities portfolio management; initially misidentified category corrected. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.alfasystems.com/en-us/product/article/business-intelligence) · [2](https://www.alfasystems.com/product)

### P054 — Kyriba

- **Category / evidence / user:** treasury; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Interactive treasury dashboards cover liquidity, cash, payments and drill-down KPIs.
- **HOPEFX proposal:** Add liquidity/cash views sharing authoritative account scope.
- **Limits and next verification:** Treasury BI does not supply trading margin or fill accounting. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.kyriba.com/use-cases/treasury-data-analytics/) · [2](https://www.kyriba.com/resources/fact-sheets/kyriba-analytics)

### P055 — ION Reval

- **Category / evidence / user:** treasury; V; Portfolio, risk, accounting or treasury professional. Accessed 2026-10-12.
- **Published pattern:** Role-tailored dashboards foreground metrics, exceptions and risk alerts.
- **HOPEFX proposal:** Prioritize exceptions per operational role without hiding raw records.
- **Limits and next verification:** Vendor forecasting/fraud claims require evidence before analogous AI features. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://iongroup.com/products/treasury/reval/) · [2](https://iongroup.com/solutions/treasury/risk-management/)

### P056 — Wind Financial Terminal

- **Category / evidence / user:** terminal; V; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Cross-asset Chinese/global data with portfolio graphics, risk/P&L and mobile extension.
- **HOPEFX proposal:** Add geographic/macro workflows with explicit source and market coverage.
- **Limits and next verification:** Documented coverage is not permission to redistribute data. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.wind.com.cn/portal/en/WFT/index.html) · [2](https://guides.nyu.edu/windguide/user-manuals)

### P057 — Eastmoney Choice Financial Terminal

- **Category / evidence / user:** terminal; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Chinese-language guide covers keyboard commands, markets, AI, API and portfolio tools.
- **HOPEFX proposal:** Pair keyboard navigation with integrated research and quote workflows.
- **Limits and next verification:** Guide says actual functionality depends on permission; translation and version need review. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://choice.eastmoney.com/choicewebfile/UserGuide.pdf) · [2](https://choice.eastmoney.com/terminal)

### P058 — ProRealTime

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Lists, charts and configurable order books connect to code editor, scanners and backtests.
- **HOPEFX proposal:** Link research charts to simulated trade markers and detailed results.
- **Limits and next verification:** Order-book variants and broker integrations need asset/data compatibility checks. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.prorealtime.com/en/help-manual/quick-tour) · [2](https://www.prorealtime.com/en/help-manual/display-charts)

### P059 — AmiBroker

- **Category / evidence / user:** quant; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Tutorial catalog covers chart layouts/layers, analysis, batch work and AFL tooling.
- **HOPEFX proposal:** Provide research layouts with reproducible batch analysis.
- **Limits and next verification:** Catalog proves documented topics; current screen anatomy needs deeper inspection. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.amibroker.com/guide/tutorial.html) · [2](http://www.amibroker.com/bin/UsersGuide.pdf)

### P060 — Nelogica Profit trading platform

- **Category / evidence / user:** quant; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Strategy editor combines NTSL code, debug chart, execution parameters and backtest statistics.
- **HOPEFX proposal:** Keep code, simulated decisions and evaluation results in one research context.
- **Limits and next verification:** Portuguese source; slippage/contract assumptions must be exposed. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://ajuda.nelogica.com.br/hc/pt-br/articles/9165042993691-Editor-de-Estrat%C3%A9gias-Crie-estrat%C3%A9gias-pr%C3%B3prias-atrav%C3%A9s-do-Profit) · [2](https://ajuda.nelogica.com.br/hc/pt-br/articles/12742147789851-Atualiza%C3%A7%C3%B5es-no-Backtest-do-Profit)

### P061 — Wealth-Lab

- **Category / evidence / user:** quant; H; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Strategy lifecycle supports code or building blocks with synchronized portfolio backtests.
- **HOPEFX proposal:** Expose reproducible strategy/run lifecycle and underlying metrics.
- **Limits and next verification:** Retrieved current-family article was updated 2022; latest UI version unverified. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://wealth-lab.com/blog/anatomy-of-a-wl7-strategy) · [2](https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/WLP_User_Guide.pdf) · [3](https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/WLP_Quickstart.pdf)

### P062 — Trading Blox

- **Category / evidence / user:** quant; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Suites separate strategy tests from chart-only viewing; results can include non-traded markets.
- **HOPEFX proposal:** Allow chart/data inspection without accidentally creating trades.
- **Limits and next verification:** New/legacy documentation differs; record source version before adoption. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.tradingblox.com/docs/users-guide/02-using-trading-blox/operating-overview/) · [2](https://www.tradingblox.com/docs/users-guide/14-test-results/)

### P063 — OptionNet Explorer

- **Category / evidence / user:** quant; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Dense interface is divided into seven purposeful regions for time, underlying and position analysis.
- **HOPEFX proposal:** Use explicit regions and a visible historical-time context for simulation.
- **Limits and next verification:** Historical data/model assumptions need provenance; dense is not measured usability. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.optionnetexplorer.com/documents_one_tour.htm) · [2](https://help.optionnetexplorer.com/documents_overview.htm)

### P064 — TrendSpider

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Named dashboard sections group charts, lists, alerts, bots, events and maps; symbol context links per section.
- **HOPEFX proposal:** Use section-scoped linking for simultaneous independent market questions.
- **Limits and next verification:** Layout width is documented in watchlist units; not a measured universal panel limit. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.trendspider.com/kb/dashboards/dashboards) · [2](https://help.trendspider.com/kb/charting/workspace-layout-switcher)

### P065 — Scanz

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Top feature navigation, discoverable scan templates, quick filters and configurable results columns.
- **HOPEFX proposal:** Build scanner → selected instrument → chart/news workflow.
- **Limits and next verification:** Current web documentation should not be mixed with older desktop layouts. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://scanz.com/docs/01-web-interface/) · [2](https://scanz.com/docs/)

### P066 — TC2000

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Symbol and timeframe links are independent; groups can span layouts and monitors.
- **HOPEFX proposal:** Provide independent symbol/timeframe linking, including unlinked views.
- **Limits and next verification:** Default symbol linking is broad; require explicit labels and isolation. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.tc2000.com/m/69401/l/312314-how-symbol-linking-works) · [2](https://help.tc2000.com/m/69401/l/327472-how-timeframe-linking-works) · [3](https://help.tc2000.com/m/69401)

### P067 — StockCharts ACP

- **Category / evidence / user:** charting; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Multi-chart templates can save layout/style with or without symbols; bulk settings and sync.
- **HOPEFX proposal:** Separate geometry/style presets from instrument bindings.
- **Limits and next verification:** Membership controls multi-chart access; up to twelve panels is documented, not tested here. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.stockcharts.com/charts-and-tools/stockchartsacp/multi-chart-layouts-in-stockchartsacp) · [2](https://help.stockcharts.com/finding-your-way-around/members-dashboard) · [3](https://help.stockcharts.com/charts-and-tools/stockchartsacp)

### P068 — VectorVest

- **Category / evidence / user:** charting; H; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Persistent gadget strip and configurable table fields/fonts/layout restoration.
- **HOPEFX proposal:** Keep compact monitoring context while users move through pages.
- **Limits and next verification:** Retrieved RealTime help is historical/version-unverified; three-gadget limit is scope-specific. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](http://www.vectorvest.com/realtime/training/help/Dashboard.htm) · [2](http://www.vectorvest.com/realtime/training/help/Customizing_Viewer_Layouts.htm)

### P069 — Grafana

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Trace panel follows a request using trace-ID context inside dashboards.
- **HOPEFX proposal:** Link service alert to trace, spans and related evidence.
- **Limits and next verification:** Instrumentation/data source required; a drawn trace panel alone proves nothing. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/traces/) · [2](https://grafana.com/docs/grafana-cloud/learn-and-build/telemetry-signals/use-signals-together/navigation-between-signals/)

### P070 — Datadog

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Template variables filter/group selected widgets and support saved views and URL state.
- **HOPEFX proposal:** Persist shared service/account/time filters across operational panels.
- **Limits and next verification:** Widget query types and regional/product availability require checking. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.datadoghq.com/dashboards/template_variables/) · [2](https://docs.datadoghq.com/dashboards/querying/)

### P071 — Splunk Enterprise

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Drill-down uses clicked rows/marks and tokens to open searches, views or contextual panels.
- **HOPEFX proposal:** Pass exact record identity and time/filter context to investigators.
- **Limits and next verification:** Retrieved example is Simple XML; do not apply its mechanics to every dashboard editor. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.4/drilldown-and-dashboard-interactivity/use-drilldown-for-dashboard-interactivity) · [2](https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.2/make-dashboards-dynamic-and-interactive/tokens)

### P072 — Elastic Kibana

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Drilldowns preserve selection, filters and time into dashboards, URLs or Discover.
- **HOPEFX proposal:** Make operational drill-down preserve scope and return context.
- **Limits and next verification:** Some calculated fields cannot drive indexed-field drill-downs. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.elastic.co/docs/explore-analyze/dashboards/drilldowns) · [2](https://www.elastic.co/docs/explore-analyze/dashboards/create-url-drilldown)

### P073 — Dynatrace

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Intent-based Open with and URL drilldowns pass entity/time context across apps.
- **HOPEFX proposal:** Use capability-aware destinations rather than generic links.
- **Limits and next verification:** Available intent actions depend on installed apps and compatible data fields. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.dynatrace.com/docs/analyze-explore-automate/dashboards-and-notebooks/drilldowns-and-navigation) · [2](https://docs.dynatrace.com/docs/analyze-explore-automate/dashboards-and-notebooks/dashboards-new/components/dashboard-component-variable)

### P074 — New Relic

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Logs UI combines query/filter exploration, time selection, log detail and dashboard export.
- **HOPEFX proposal:** Connect alerts to filtered logs with sensitive-data redaction.
- **Limits and next verification:** Logging/drop rules affect evidence retention; define operational ownership. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.newrelic.com/docs/logs/ui-data/use-logs-ui/) · [2](https://docs.newrelic.com/docs/distributed-tracing/ui-data/understand-use-distributed-tracing-ui/)

### P075 — Honeycomb

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Home health snapshot and workspaces lead into trace/log/event investigation and outlier analysis.
- **HOPEFX proposal:** Connect summary health to an investigation workspace with reusable queries.
- **Limits and next verification:** AI-assisted diagnostics are documented, not verified causal conclusions. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.honeycomb.io/investigate) · [2](https://docs.honeycomb.io/investigate/observe/honeycomb-home)

### P076 — Sentry

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Filtered dashboards lead to transaction summaries, traces, errors and release context.
- **HOPEFX proposal:** Trace frontend slowness to backend spans and release changes.
- **Limits and next verification:** Tracing must be enabled; missing telemetry cannot appear healthy. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.sentry.io/product/dashboards/sentry-dashboards/) · [2](https://docs.sentry.io/product/logs/)

### P077 — Chronosphere

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Trace Explorer compares tag/value distributions for suspicious behavior and related traces.
- **HOPEFX proposal:** Use before/after or baseline/failure comparisons for operational diagnosis.
- **Limits and next verification:** Correlation identifies candidates, not demonstrated root cause. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.chronosphere.io/investigate/analyze/differential-diagnosis/traces) · [2](https://docs.chronosphere.io/investigate/querying/traces/features) · [3](https://docs.chronosphere.io/investigate/querying/traces)

### P078 — OpenSearch Dashboards

- **Category / evidence / user:** observability; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Discover Traces correlates traces to filtered logs while retaining context.
- **HOPEFX proposal:** Unify service investigation with logs tied to trace IDs.
- **Limits and next verification:** Dataset naming/correlation configuration and feature flags matter. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.opensearch.org/latest/observing-your-data/exploring-observability-data/discover-traces/) · [2](https://observability.opensearch.org/docs/investigate/)

### P079 — PagerDuty

- **Category / evidence / user:** operations; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Workbench joins contextual references/artifacts, incident timeline, topology and reviewed AI actions.
- **HOPEFX proposal:** Give AI Hub an evidence shelf and incident/task timeline beside chat.
- **Limits and next verification:** PD Labs status and availability apply; do not equate preview documentation with general availability. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.pagerduty.com/ai-automation/pd-labs/workbench-user-guide) · [2](https://support.pagerduty.com/main/docs/navigate-the-incidents-page)

### P080 — ServiceNow ITOM Service Operations Workspace

- **Category / evidence / user:** operations; H; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Incident workspace separates overview, investigation and contextual remedial playbook.
- **HOPEFX proposal:** Use summary → investigation → permitted recovery actions with retained record context.
- **Limits and next verification:** Retrieved Washingtondc release is 2024; current-release differences remain unknown. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.servicenow.com/docs/r/washingtondc/it-service-management/service-operations-workspace/customize-the-incident-record-page.html) · [2](https://www.servicenow.com/docs/r/it-service-management/service-operations-workspace/sow-landing-page.html)

### P081 — Microsoft Sentinel

- **Category / evidence / user:** security; H; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Incidents provide alert chronology, entity context, similar incidents and investigation logs.
- **HOPEFX proposal:** Add evidence timeline and related incident/entity navigation.
- **Limits and next verification:** Azure-portal source is transitional; current portal destination must be rechecked. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://learn.microsoft.com/en-us/azure/sentinel/incident-investigation) · [2](https://learn.microsoft.com/en-us/azure/sentinel/investigate-incidents)

### P082 — CrowdStrike Falcon

- **Category / evidence / user:** security; V; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Workbench graph maps hosts/files with annotations and shared evidence; case API versions records.
- **HOPEFX proposal:** Model related entities and investigation receipts rather than generic status tiles.
- **Limits and next verification:** Vendor console claims and API contract are different evidence types; no UI runtime test. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://www.crowdstrike.com/en-us/platform/endpoint-security/ai-powered-investigation/) · [2](https://www.crowdstrike.com/en-us/platform/threat-graph/) · [3](https://developer.crowdstrike.com/falcon-mcp/modules/cases/)

### P083 — Palo Alto Cortex XSIAM

- **Category / evidence / user:** security; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Centralized workspace supports case tables, saved filters, widget library and agent assistant.
- **HOPEFX proposal:** Use exception queues with saved views and in-context help.
- **Limits and next verification:** Version 3.x documentation; agents and modules need entitlement and permission review. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs-cortex.paloaltonetworks.com/r/Cortex-XSIAM/Cortex-XSIAM-3.x-Documentation/Use-the-interface) · [2](https://docs-cortex.paloaltonetworks.com/r/Cortex-XSIAM/Cortex-XSIAM-3.x-Documentation/Start-case-analysis)

### P084 — Palantir Foundry

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Model catalog separates discovery from model entity playground and lifecycle status.
- **HOPEFX proposal:** Give model selection provenance, capability and lifecycle context.
- **Limits and next verification:** Benchmarks/comparison tools described as upcoming must not be counted as available. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://palantir.com/docs/foundry/model-catalog/overview/) · [2](https://palantir.com/docs/foundry/model-integration/objectives/)

### P085 — Databricks

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** MLflow UI supports selected-run comparison, parameter filtering and charts including parallel coordinates.
- **HOPEFX proposal:** Compare model runs with shared target/data/time scope.
- **Limits and next verification:** Managed Databricks and standalone MLflow are not interchangeable products. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.databricks.com/aws/en/mlflow/visualize-runs) · [2](https://docs.databricks.com/aws/en/mlflow/experiments)

### P086 — Dataiku DSS

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Workspaces distribute permissioned applications/data/wiki; run views expose metrics, parameters and artifacts.
- **HOPEFX proposal:** Connect research artifacts to user roles and experimental provenance.
- **Limits and next verification:** Shared workspace access and deployment permissions are separate concerns. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://doc.dataiku.com/dss/latest/workspaces/index.html) · [2](https://doc.dataiku.com/dss/latest/mlops/experiment-tracking/viewing.html)

### P087 — DataRobot

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Side-by-side comparison retains selected models and includes lineage and compatible-target constraints.
- **HOPEFX proposal:** Compare model evidence while warning when a pinned model falls outside current filters.
- **Limits and next verification:** Documented comparison accepts up to three compatible models. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.datarobot.com/en/docs/workbench/nxt-workbench/experiments/manage-experiments/compare-models.html) · [2](https://docs.datarobot.com/en/docs/workbench/nxt-workbench/experiments/manage-experiments/index.html.md)

### P088 — Domino Data Lab

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Experiment manager stores parameters, metrics/artifacts and trace/evaluation data.
- **HOPEFX proposal:** Populate model workbench only from actual logged runs and retained artifacts.
- **Limits and next verification:** Experiments appear after logged runs; absence must show an honest empty state. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.dominodatalab.com/en/cloud/user_guide/da707d/track-and-monitor-experiments/) · [2](https://docs.dominodatalab.com/en/latest/user_guide/bce571/experiment-manager/)

### P089 — Weights & Biases

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Weave traces multi-turn agent trajectories and compares evaluated agent versions.
- **HOPEFX proposal:** Evaluate complete tool/use trajectories and versioned scorecards.
- **Limits and next verification:** Evaluation infrastructure does not run or sandbox the agent itself. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.wandb.ai/weave/agent-evals) · [2](https://docs.wandb.ai/weave/concepts/what-is-weave)

### P090 — Arize AX

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Production traces feed ranked recurring issues, evaluators and controlled experiments.
- **HOPEFX proposal:** Turn observed AI failure into reproducible evaluation and repair evidence.
- **Limits and next verification:** Automated diagnosis is a hypothesis until verified against traces and experiments. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://arize.com/docs/ax) · [2](https://arize.com/docs/ax/core-workflows)

### P091 — LangSmith

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Monitoring dashboards expose trace/model/tool latency, failures and token/cost metrics.
- **HOPEFX proposal:** Show per-agent and per-tool health with trace drill-down.
- **Limits and next verification:** Custom dashboard experiences vary by region and deployment backend. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.langchain.com/langsmith/dashboards) · [2](https://docs.langchain.com/langsmith/view-traces)

### P092 — Langfuse

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Traces capture prompts, outputs, tool/retrieval steps and causal timing; dashboards track cost/quality.
- **HOPEFX proposal:** Bind AI conversation turns to auditable tool/run evidence.
- **Limits and next verification:** Instrumentation and redaction are prerequisites; self-hosting needs operations. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://langfuse.com/docs/tracing) · [2](https://langfuse.com/docs/observability/features/agent-graphs)

### P093 — Dify

- **Category / evidence / user:** AI; D; Researcher, ML engineer or AI operator. Accessed 2026-10-12.
- **Published pattern:** Agent node configures tools, iteration/memory bounds and returns status/tool results/logs.
- **HOPEFX proposal:** Make task configuration and tool boundaries inspectable.
- **Limits and next verification:** Current page describes beta workflow-only behavior alongside older node details. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.dify.ai/en/cloud/use-dify/nodes/agent) · [2](https://docs.dify.ai/en/cloud/use-dify/monitor/integrations/integrate-weave)

### P094 — Tableau

- **Category / evidence / user:** BI; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Filter actions connect source selections to target worksheets with explicit clearing behavior.
- **HOPEFX proposal:** Specify selection, clear and reset semantics for linked analytic panels.
- **Limits and next verification:** Hover triggers are unsuitable defaults for touch or financial actions. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.tableau.com/current/pro/desktop/en-us/actions_filter.htm) · [2](https://help.tableau.com/current/pro/desktop/en-us/actions_dashboards.htm)

### P095 — Microsoft Power BI

- **Category / evidence / user:** BI; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Dashboard tiles lead to source reports; dashboards and reports have different filtering semantics.
- **HOPEFX proposal:** Separate overview tiles from detail reports while retaining provenance.
- **Limits and next verification:** Dashboard canvas does not support report-style slicing; Q&A is version-sensitive. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://learn.microsoft.com/en-us/power-bi/explore-reports/end-user-dashboards) · [2](https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-drillthrough)

### P096 — Qlik Sense

- **Category / evidence / user:** BI; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Detailed tables support precise values, drill-down dimensions and configurable sort priority.
- **HOPEFX proposal:** Use exact-value tables and hierarchical breakdowns for accounting.
- **Limits and next verification:** Legacy Table is being replaced by Straight table; current component choice matters. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://help.qlik.com/en-US/sense/May2026/Subsystems/Hub/Content/Sense_Hub/Visualizations/Table/table.htm) · [2](https://help.qlik.com/en-US/sense/May2026/Subsystems/Hub/Content/Sense_Hub/Visualizations/FilterPane/filter-pane.htm)

### P097 — Apache Superset

- **Category / evidence / user:** BI; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Explore and SQL Lab lead into dashboards; interactive tables support full-dataset server filtering.
- **HOPEFX proposal:** Use server-scoped filtering for large operational datasets.
- **Limits and next verification:** Embedding modes and grid feature availability depend on version. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://superset.apache.org/user-docs/using-superset/creating-your-first-dashboard) · [2](https://github.com/apache/superset/discussions/37095)

### P098 — Retool

- **Category / evidence / user:** builder; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Tables have filter-rule groups, defaults, search and reset controls.
- **HOPEFX proposal:** Provide inspectable filter builder for audit/order collections.
- **Limits and next verification:** With server pagination, filtering must be implemented in the resource query. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.retool.com/apps/guides/data/table/filters) · [2](https://docs.retool.com/apps/reference/components/table)

### P099 — n8n

- **Category / evidence / user:** automation; D; Operations, security or analytics user. Accessed 2026-10-12.
- **Published pattern:** Execution history filters failed/running/waiting/success and supports editor debugging/retry.
- **HOPEFX proposal:** Offer replayable task debugging from retained input and workflow version.
- **Limits and next verification:** Re-running trading workflows can duplicate side effects; require isolated replay/idempotency. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.n8n.io/build/understand-workflows/understand-executions/debug-executions) · [2](https://docs.n8n.io/build/understand-workflows/understand-executions/view-executions-for-a-single-workflow)

### P100 — OpenBB Workspace

- **Category / evidence / user:** terminal; D; Trader or market/research analyst. Accessed 2026-10-12.
- **Published pattern:** Widgets carry source/parameters/visual metadata, linked dashboards and AI-readable access controls.
- **HOPEFX proposal:** Use permissioned panel metadata to join AI reasoning and financial views.
- **Limits and next verification:** Commercial Workspace availability differs from archived open-source snapshot; no free-hosting claim. Current visual density and authenticated runtime were not measured.
- **Sources:** [1](https://docs.openbb.co/workspace) · [2](https://docs.openbb.co/workspace/analysts/dashboards) · [3](https://docs.openbb.co/workspace/analysts/widgets/overview)

## 13. Machine-readable companion data

The following JSON is the structured register underlying this report. Source inspection labels distinguish retrieved targeted text from search-highlight-only evidence. It contains no copied page bodies, secrets, proprietary UI assets or invented measurements.

```json
[
  {
    "name": "Bloomberg Launchpad",
    "id": "P001",
    "category": "terminal",
    "pattern": "Linked market monitors, charts and news; reusable views.",
    "hopefx_proposal": "Link instrument context across market, news and research panels.",
    "limitations": "Detailed linking guide is vendor-authored but university-hosted; authenticated behavior not tested.",
    "capabilities": "W L J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.bloomberg.com/professional/insights/technology/bloomberg-terminal-essentials-ib-worksheets-launchpad/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://my.lerner.udel.edu/wp-content/uploads/BB-Getting-Started-in-Launchpad.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "LSEG Workspace",
    "id": "P002",
    "category": "terminal",
    "pattern": "Layouts containing multiple apps, panels and workflow sheets; job-tailored navigation.",
    "hopefx_proposal": "Provide workflow sheets and versioned saved layouts.",
    "limitations": "Quick-start guide is dated September 2023. Device parity and single-session restriction must be rechecked against the deployed version.",
    "capabilities": "W",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "H",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.lseg.com/content/dam/lseg/learning-centre/documents/workspace-quick-start-guide.pdf",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://thesource.lseg.com/TheSource/getfile/download/e3c972e1-0610-499f-a292-15c8739db94c",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "FactSet Workstation",
    "id": "P003",
    "category": "terminal",
    "pattern": "Integrated screening, alerting, research and portfolio analytics with configurable workflows.",
    "hopefx_proposal": "Connect research results to portfolio context and notifications.",
    "limitations": "Product page describes vendor capabilities; exact panel geometry remains unknown.",
    "capabilities": "W P A J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.factset.com/marketplace/catalog/product/factset-workstation",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.factset.com/solutions/portfolio-analytics",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "S&P Capital IQ Pro",
    "id": "P004",
    "category": "terminal",
    "pattern": "Custom dashboard widgets, technical charting and geographic analysis.",
    "hopefx_proposal": "Combine company, macro and geographic context without hiding source data.",
    "limitations": "Capital IQ legacy guide is not automatically evidence of Pro behavior.",
    "capabilities": "W C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.spglobal.com/market-intelligence/en/solutions/products/sp-capital-iq-pro",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.cbs.dk/sites/default/files/2025-11/sp_capital_iq_-_user_guide.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Koyfin",
    "id": "P005",
    "category": "terminal",
    "pattern": "Resizable dashboard widgets and reusable watchlist column/group/sort templates.",
    "hopefx_proposal": "Save table-view templates independently from workspace layout.",
    "limitations": "Template changes and autosave policies must be explicit.",
    "capabilities": "W C T",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.koyfin.com/help/mydashboards-myd/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.koyfin.com/help/charts-and-graphs/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "TradingView",
    "id": "P006",
    "category": "charting",
    "pattern": "Chart synchronization can separately include symbol, crosshair, interval, time and range.",
    "hopefx_proposal": "Offer per-parameter link controls with clear group membership.",
    "limitations": "Drawing synchronization applies to charts sharing a symbol.",
    "capabilities": "W L C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.tradingview.com/support/solutions/43000629992-how-to-sync-the-charts-of-my-layout/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.tradingview.com/support/solutions/43000761094-how-to-sync-selected-charts/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Trading Technologies TT",
    "id": "P007",
    "category": "execution",
    "pattern": "Widget catalog includes account selection, order management, fills and ladder execution.",
    "hopefx_proposal": "Organize account-scoped execution widgets inside multi-window workspaces.",
    "limitations": "Widget availability depends on environment; trading access requires entitlement.",
    "capabilities": "W E B",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://library.tradingtechnologies.com/trade/overview/widgets/description-widgets/available-widgets/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://library.tradingtechnologies.com/trade/overview/tt-desktop/description-tt-desktop/workspaces-in-tt-desktop/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "CQG Integrated Client",
    "id": "P008",
    "category": "execution",
    "pattern": "Portfolio monitor combines routing, expandable depth and multi-interval studies.",
    "hopefx_proposal": "Put related depth, chart studies and order/position state together.",
    "limitations": "Exchange order types and supported data depend on connectivity.",
    "capabilities": "W C E B",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.cqg.com/products/cqg-integrated-client",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.cqg.com/sites/default/files/archive/docs/CQGQuickRef.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "CME Direct",
    "id": "P009",
    "category": "execution",
    "pattern": "Watch/strategy grids, quick filters and side-by-side listed and OTC markets.",
    "hopefx_proposal": "Use product-specific grid presets and visible venue identity.",
    "limitations": "Broker/trader permissions and relationships constrain available markets.",
    "capabilities": "T E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "http://www.cmegroup.com/trading/cme-direct/cme-direct-overview.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.cmegroup.com/tools-information/webhelp/cme-direct/cme-direct-trader-broker/Content/GettingStarted.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "ICE Connect",
    "id": "P010",
    "category": "terminal",
    "pattern": "Watchlists feed other widgets; grid/tile/streaming views, charts, alerts and news.",
    "hopefx_proposal": "Allow multiple presentations of the same instrument collection.",
    "limitations": "ICE Connect Web differs from desktop; entitlements and delay status matter.",
    "capabilities": "W C T J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.ice.com/fixed-income-data-services/access-and-delivery/desktop-web-platforms/ice-connect",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.ice.com/fixed-income-data-services/access-and-delivery/ice-connect-web",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Interactive Brokers TWS Mosaic",
    "id": "P011",
    "category": "execution",
    "pattern": "Drag-and-snap workspace, colored link groups and deliberate layout unlocking.",
    "hopefx_proposal": "Add layout lock and visible links around a stable execution core.",
    "limitations": "Archived guide path; current QuickStart corroborates linking, geometry needs verification.",
    "capabilities": "W L E T",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "H",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.interactivebrokers.co.uk/en/software/tws.bak/usersguidebook/mosaic/the_mosaic_interface.htm",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.interactivebrokers.com/en/trading/tws-quickstart.php/1000",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "SaxoTraderPRO",
    "id": "P012",
    "category": "execution",
    "pattern": "Modules can be added, duplicated and linked; workspaces save and can revert.",
    "hopefx_proposal": "Offer named layouts, session-start recovery and explicit reset.",
    "limitations": "Current desktop naming and older SaxoTraderPRO guide span different dates.",
    "capabilities": "W L",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.help.saxo/hc/en-gb/articles/360032966071-Setting-up-your-workspace-in-SaxoTrader-for-desktop",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.help.saxo/hc/en-hk/articles/360001278266-Saving-and-managing-Workspaces-in-SaxoTraderPRO",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Quantower",
    "id": "P013",
    "category": "execution",
    "pattern": "Workspaces organize panels and groups; lock plus autosave and manual save.",
    "hopefx_proposal": "Build persistent, recoverable workspace presets.",
    "limitations": "Saved-layout compatibility and runtime serialization require tests.",
    "capabilities": "W",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.quantower.com/quantower/general-settings/workspaces-binds-groups",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.quantower.com/quantower/general-settings/standalone-panels",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Bookmap",
    "id": "P014",
    "category": "microstructure",
    "pattern": "Instrument tabs detach into windows; workspace stores subscribed symbols and display settings.",
    "hopefx_proposal": "Separate instrument workspaces while retaining data-subscription ownership.",
    "limitations": "Loading a workspace can restore subscriptions; it must not imply trading authorization.",
    "capabilities": "W C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://bookmap.com/knowledgebase/docs/KB-GettingStarted-OpenMainWindow",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://bookmap.com/knowledgebase/docs/KB-SettingUpAndOperating-ExportImportBookmapFiles",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "MotiveWave",
    "id": "P015",
    "category": "charting",
    "pattern": "Link modes distinguish symbol, bar size and replay groups across chart, DOM and tape.",
    "hopefx_proposal": "Support replay-scoped synchronization independently of live context.",
    "limitations": "Template synchronization and replay behavior need independent scope controls.",
    "capabilities": "L C E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.motivewave.com/user-guide/charts-1/linking-charts",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.motivewave.com/user-guide/console-1/docking-framework-guide/introduction",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "MultiCharts",
    "id": "P016",
    "category": "charting",
    "pattern": "Current interface adds command field, collapsible actions, workspace tabs and broker-profile panel.",
    "hopefx_proposal": "Use keyboard commands and compact action surfaces while preserving discoverability.",
    "limitations": "Old work-area page explicitly predates version 16; use current guide.",
    "capabilities": "W C E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.multicharts.com/trading-software/index.php?title=MultiCharts_Interface%3A_Working_With_the_Main_Window",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.multicharts.com/traders-blog/multicharts-16-0-release/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://www.multicharts.com/trading-software/index.php?title=MultiCharts_Work_Area",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.multicharts.com/trading-software/index.php?title=Status_Line",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "TradeStation",
    "id": "P017",
    "category": "charting",
    "pattern": "Symbol and interval links can be local to a workspace or global across workspaces.",
    "hopefx_proposal": "Let users choose workspace-local versus cross-workspace links.",
    "limitations": "Global scope can unexpectedly change other views; show scope visibly.",
    "capabilities": "W L",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.tradestation.com/10_00/eng/TradeStationHelp/window_linking/window_linking.htm",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.tradestation.com/10_00/eng/TradeStationHelp/desktop/about_workspaces.htm",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "cTrader",
    "id": "P018",
    "category": "execution",
    "pattern": "Cloud workspaces save charts, quick-trade parameters, lists and appearance; chart linking.",
    "hopefx_proposal": "Separate reusable layout from account-specific execution state.",
    "limitations": "Web and desktop workspaces are explicitly not interchangeable.",
    "capabilities": "W L C J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.ctrader.com/ctrader/interface/workspaces/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.ctrader.com/ctrader/charts/linked-charts/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "MetaTrader 5",
    "id": "P019",
    "category": "execution",
    "pattern": "Customizable toolbars, market watch, charts and multifunction toolbox for trades and logs.",
    "hopefx_proposal": "Keep order state, account history and diagnostics accessible from one shell.",
    "limitations": "Profile restoration and algorithm behavior need safe isolated tests.",
    "capabilities": "W C E T J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.metatrader5.com/en/terminal/help/startworking/interface",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.metatrader5.com/en/terminal/help/charts_analysis/charts",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "QuantConnect LEAN cloud platform",
    "id": "P020",
    "category": "quant",
    "pattern": "Browser IDE combines split editors, research notebooks, resource nodes and algorithm logs.",
    "hopefx_proposal": "Build research workbench with experiment/resource/log context.",
    "limitations": "Multiple editing browser tabs can create synchronization conflicts.",
    "capabilities": "Q O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.quantconnect.com/docs/v2/cloud-platform/projects/ide",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.quantconnect.com/lean/15905/desktop-charting-with-lean/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "thinkorswim",
    "id": "P021",
    "category": "execution",
    "pattern": "Task-specific workspaces combine sidebar gadgets, trade/analyze pages and flexible chart grids.",
    "hopefx_proposal": "Provide task presets for monitoring, active trading and longer-horizon analysis.",
    "limitations": "Preset descriptions do not establish arbitrary panel counts or tablet usability.",
    "capabilities": "W C E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://toslc.thinkorswim.com/center/howToTos/thinkManual/Getting-Started/Workspaces",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://toslc.thinkorswim.com/center/howToTos/thinkManual/charts",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "NinjaTrader",
    "id": "P022",
    "category": "execution",
    "pattern": "Desktop workspaces retain monitor geometry; hidden workspaces can keep calculations active.",
    "hopefx_proposal": "Show which layouts are open, visible or still consuming resources.",
    "limitations": "Desktop layouts do not sync to web/mobile; closing windows before save can lose layout.",
    "capabilities": "W",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://support.ninjatrader.com/s/article/Workspaces-NinjaTrader-Desktop",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://support.ninjatrader.com/eu/s/article/Modules-Web?language=en_US",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Sierra Chart",
    "id": "P023",
    "category": "charting",
    "pattern": "Chartbooks collect charts, DOM, tape and spreadsheets with tile/cascade and tab navigation.",
    "hopefx_proposal": "Maintain instrument workbooks and rapid workspace switching.",
    "limitations": "Desktop-specific conventions need adaptation for touch and browsers.",
    "capabilities": "W C E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.sierrachart.com/index.php?page=doc%2FChartbooks.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.sierrachart.com/index.php?page=doc%2FGettingStarted.php",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "ATAS",
    "id": "P024",
    "category": "microstructure",
    "pattern": "Layout groups/layers collect charts and DOM; named workspaces organize the set.",
    "hopefx_proposal": "Use task layers and stable layout navigation for many instruments.",
    "limitations": "Workspace and layout are distinct organizational levels.",
    "capabilities": "W C E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.atas.net/en/support/solutions/articles/72000602557-layout-settings",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.atas.net/en/support/solutions/articles/72000602516-workspace-setting",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Jigsaw daytradr",
    "id": "P025",
    "category": "microstructure",
    "pattern": "Depth & Sales combines depth, executed trades, profile and pulling/stacking; workspaces share files.",
    "hopefx_proposal": "Combine related microstructure evidence in one inspectable panel.",
    "limitations": "Depth is limited by actual provider data; futures evidence is not OTC XAUUSD depth.",
    "capabilities": "W E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://daytradr.jigsawtrading.com/workspaces.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://daytradr.jigsawtrading.com/dands.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Rithmic R Trader Pro",
    "id": "P026",
    "category": "execution",
    "pattern": "Front end exposes quotes, depth, orders, positions, performance and risk limits; plugin connection mode.",
    "hopefx_proposal": "Display execution and risk state while sharing an owned data connection.",
    "limitations": "Parallel direct connections can disconnect the first; plugin gateway must remain running.",
    "capabilities": "E B P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.rithmic.com/platforms/guides",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.rithmic.com/r-trader-pro",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Iress Pro",
    "id": "P027",
    "category": "terminal",
    "pattern": "Configurable market-data interface integrates news, charts and portfolio/trading systems.",
    "hopefx_proposal": "Bring news and company/instrument details into linked analysis.",
    "limitations": "Product/factsheet claims; layout measurements and licensed feeds remain unknown.",
    "capabilities": "C P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.iress.com/software/trading-and-market-data/pro/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.iress.com/media/documents/2026_Iress_Pro_Factsheet_v1_1.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "FlexTrade FlexTRADER EMS",
    "id": "P028",
    "category": "execution",
    "pattern": "Customizable broker-neutral EMS connects execution, automation and TCA feedback.",
    "hopefx_proposal": "Show execution cost evidence beside routing decisions.",
    "limitations": "API-first product claims do not prove HOPEFX has matching backend workflows.",
    "capabilities": "E B",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://flextrade.com/products/flextrader-execution-management-system/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://flextrade.com/products/automation-analytics/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "ION Fidessa",
    "id": "P029",
    "category": "execution",
    "pattern": "Configurable desktop menus, order tags, search, alerts and exception-focused workflow.",
    "hopefx_proposal": "Create exception-first blotter with tags and scoped search.",
    "limitations": "Marketing overview; live screen behavior and density need a demo.",
    "capabilities": "E T J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://iongroup.com/resource-center/markets/fidessa-desktop/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://iongroup.com/products/markets/fidessa/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "LSEG REDI EMS",
    "id": "P030",
    "category": "execution",
    "pattern": "Workspace-embedded order blotter and position/P&L/NAV/exposure monitoring.",
    "hopefx_proposal": "Connect research to orders and reconciled portfolio state.",
    "limitations": "Distinct execution product inside Workspace; brokerage and trading entitlements apply.",
    "capabilities": "W E B P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.lseg.com/en/data-analytics/products/workspace/redi-on-workspace-oems",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.lseg.com/en/data-analytics/products/workspace/redi-on-workspace-oems/extend-workspace-into-trading-workflow/connect-workspace-workflows-to-redi",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "TORA OEMS",
    "id": "P031",
    "category": "execution",
    "pattern": "OEMS presents lifecycle TCA, ranked breakdowns and analytics in blotters or reporting dashboards.",
    "hopefx_proposal": "Inspect broker/venue execution quality from the originating order.",
    "limitations": "TCA models and recommendations are external capabilities until implemented and verified.",
    "capabilities": "E B P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.lseg.com/en/data-analytics/trading-solutions/multi-asset-trading/tora",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://server-api.docs.tora.com/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Sterling Trader Pro",
    "id": "P032",
    "category": "execution",
    "pattern": "Saved layouts, window linking/snapping and coordinated window movement.",
    "hopefx_proposal": "Keep stable linked trading window clusters.",
    "limitations": "Startup window restoration is a display action; distinguish it from order execution.",
    "capabilities": "W L E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://portal.sterlingtradingtech.com/product-tutorials/sterling-trader-pro",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://portal.sterlingtradingtech.com/product-tutorials/sterling-trader-pro/adding-windows",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "DAS Trader Pro",
    "id": "P033",
    "category": "execution",
    "pattern": "Tabs or hotkeys switch desktops; background tabs can keep streaming data.",
    "hopefx_proposal": "Offer resource-aware layout switching and visible subscription budgets.",
    "limitations": "Documented bandwidth difference between tabbed layouts and separate desktops.",
    "capabilities": "W E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://mirror.dastrader.com/docs/das-trader-pro-using-multiple-layouts/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://mirror.dastrader.com/docs/download-das-trader-pro-layout-files/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "EdgeProX",
    "id": "P034",
    "category": "charting",
    "pattern": "Pages can mix charts, accounts, positions, scanners and optimization panels.",
    "hopefx_proposal": "Let research and trading panels coexist within task presets.",
    "limitations": "Page types describe intent rather than restricting every panel type.",
    "capabilities": "W C E Q",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://support.edgeclear.com/portal/en/kb/articles/create-a-new-p",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://support.edgeclear.com/portal/en/kb/edgeprox/charting",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Optuma",
    "id": "P035",
    "category": "charting",
    "pattern": "Depth can be shown on the chart price scale with hover details.",
    "hopefx_proposal": "Offer contextual depth overlay with a dedicated detail view.",
    "limitations": "Requires compatible Level II data; do not infer universal depth availability.",
    "capabilities": "C E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.optuma.com/kb/settings/workspace/charts/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.optuma.com/kb/data/live-data-functions/depth-on-price-scale/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "eSignal",
    "id": "P036",
    "category": "terminal",
    "pattern": "Retrieved Connect/legacy help describes quote strips, pages and linked windows.",
    "hopefx_proposal": "Study compact quote rails and saved-page recovery as historical references.",
    "limitations": "Product/version match to current eSignal is unresolved; source-limited, not current UI proof.",
    "capabilities": "W C",
    "access_date": "2026-10-12",
    "evidence_status": "documented_with_version_limit",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "H",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://download.esignal.com/products/da/help/navigation/workspaces_and_pages/workspaces_-_general/workspace_layout.htm",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://download.esignal.com/products/da/help/navigation/workspaces_and_pages/about_workspaces.htm",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://kb.esignal.com/hc/en-us/articles/6362135885211-eSignal-10-6-Market-Depth-Window-Basics",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "BlackRock Aladdin",
    "id": "P037",
    "category": "portfolio",
    "pattern": "Shared portfolio/risk framework covers public/private assets and investment lifecycle.",
    "hopefx_proposal": "Unify exposure, returns and risk through common data identities.",
    "limitations": "Vendor overview; operational latency and current screen layout not measured.",
    "capabilities": "P R",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.blackrock.com/aladdin/home",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.blackrock.com/aladdin/platforms/products/aladdin-risk",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "SimCorp One",
    "id": "P038",
    "category": "portfolio",
    "pattern": "Shared live data foundation connects positions, cash, risk and accounting; conversational layer prepares reviewed outputs.",
    "hopefx_proposal": "Keep AI assistance grounded in the same portfolio dataset.",
    "limitations": "Real-time and AI claims are vendor-documented; autonomous execution is not established.",
    "capabilities": "P R A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.simcorp.com/solutions/simcorp-one",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.simcorp.com/solutions/simcorp-one/simcorp-one-neo",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Charles River IMS",
    "id": "P039",
    "category": "portfolio",
    "pattern": "Filter/pivot portfolio views, what-if sandbox, risk/compliance impact and trade-through-settlement tracking.",
    "hopefx_proposal": "Make scenario comparison and trade lifecycle drill-down first-class.",
    "limitations": "Product descriptions need runtime verification before financial correctness claims.",
    "capabilities": "P R E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.crd.com/solutions/portfolio-management",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.crd.com/wp-content/uploads/2026/01/CRD_Charles-River-IMS.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Bloomberg AIM",
    "id": "P040",
    "category": "portfolio",
    "pattern": "Customizable workspace connects portfolio decisions, order/execution management and compliance.",
    "hopefx_proposal": "Tie scenario decisions to orders with explicit risk checks.",
    "limitations": "Separate enterprise AIM workflow from general Terminal/Launchpad configuration.",
    "capabilities": "W P R E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://professional.bloomberg.com/products/trading/order-management-system/aim/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://professional.bloomberg.com/products/bloomberg-terminal/portfolio-analytics/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "SS&C Eze Investment Suite",
    "id": "P041",
    "category": "portfolio",
    "pattern": "Suite supports central-fund oversight alongside independent manager workflows.",
    "hopefx_proposal": "Offer pod-level views with fund-level reconciliation and shared definitions.",
    "limitations": "Overview provides organizational behavior, not detailed UI measurements.",
    "capabilities": "P E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://info.ezesoft.com/eze-investment-suite-multi-managers-overview",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://sscmarketplace.ezesoftcloud.com/insights/blog/what-eze-investment-suite",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "MSCI BarraOne",
    "id": "P042",
    "category": "risk",
    "pattern": "Holdings-based risk, return attribution, stress tests and interactive reporting.",
    "hopefx_proposal": "Build consistent risk-to-performance drill-down by holdings and factor.",
    "limitations": "Public capability page; calculation model/version must accompany any adopted pattern.",
    "capabilities": "P R",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.msci.com/data-and-analytics/portfolio-management/barra-one",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://developer.msci.com/apis/barraone-developers-toolkit-interactive-bdti",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Axioma Risk",
    "id": "P043",
    "category": "risk",
    "pattern": "Interactive and batch multi-asset risk with decomposition by grouping and time.",
    "hopefx_proposal": "Compare risk changes across snapshots and attribution dimensions.",
    "limitations": "Risk and Portfolio Analytics are distinct modules; combined availability not assumed.",
    "capabilities": "R P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.simcorp.com/solutions/axioma-solutions/axioma-risk",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.simcorp.com/solutions/axioma-solutions/axioma-portfolio-optimizer/axioma-portfolio-analytics",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Bloomberg MARS",
    "id": "P044",
    "category": "risk",
    "pattern": "Consolidated cross-product risk, scenario analysis and snapshot-consistent calculations.",
    "hopefx_proposal": "Bind every risk view to a known market-data snapshot.",
    "limitations": "Terminal/API delivery and vendor pricing models are external dependencies.",
    "capabilities": "R P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://professional.bloomberg.com/products/risk/mars/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://data.bloomberglp.com/professional/sites/10/MARS-Market-Risk-Brochure.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Orchestrade",
    "id": "P045",
    "category": "portfolio",
    "pattern": "Dashboard combines positions/P&L/risk with drill-down by position, grouping and factor.",
    "hopefx_proposal": "Make every exposure total open its contributing records.",
    "limitations": "Client GUI, reporting and web portal maturity vary; no browser parity claim.",
    "capabilities": "P R",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.orchestrade.com/hedge-funds/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.orchestrade.com/technology/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Murex MX.3",
    "id": "P046",
    "category": "risk",
    "pattern": "Exposure drill-down from global position to individual trades; P&L and sensitivity views.",
    "hopefx_proposal": "Use portfolio → factor/currency → position → trade paths.",
    "limitations": "Specific FX-options screen evidence is not universal across asset classes.",
    "capabilities": "P R",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.murex.com/en/insights/brochure/mx3-risk-control",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.murex.com/en/insights/article/murex-fx-options-product-spotlight-real-time-portfolio-management",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Nasdaq Calypso",
    "id": "P047",
    "category": "portfolio",
    "pattern": "Configurable workstations show live positions/risk/P&L with centralized compliance and order generation.",
    "hopefx_proposal": "Combine portfolio decision context with pre-trade checks.",
    "limitations": "Client configuration and asset-class dashboards differ.",
    "capabilities": "W P R E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.nasdaq.com/solutions/fintech/nasdaq-calypso/front-office",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.nasdaq.com/products/fintech/calypso/front-office",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "FIS Cross-Asset Trading and Risk Platform",
    "id": "P048",
    "category": "portfolio",
    "pattern": "Front-to-back trading, order management, P&L and positions with risk controls.",
    "hopefx_proposal": "Align execution, ledger and risk over one authoritative lifecycle.",
    "limitations": "Former Front Arena counted once; no claim of same current layout across installations.",
    "capabilities": "P R E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.fisglobal.com/products/fis-cross-asset-trading-and-risk-platform",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.fisglobal.com/-/media/fisglobal/files/pdf/brochure/cm_cross_asset_trading_and_risk_platform_buy_side_brochure.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "SS&C Advent APX",
    "id": "P049",
    "category": "portfolio",
    "pattern": "Portfolio/client records and cloud-accessible Data Lens dashboards/reporting.",
    "hopefx_proposal": "Connect reporting to account identity and source lineage.",
    "limitations": "Client relationship workflows are adjacent; not all belong in trading execution.",
    "capabilities": "P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.advent.com/solutions/advent-portfolio-exchange/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.advent.com/resources/all-resources/brief-portfolio-management-and-trading/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "SS&C Geneva",
    "id": "P050",
    "category": "portfolio",
    "pattern": "Multi-currency portfolio/accounting with reconciliation and exception governance.",
    "hopefx_proposal": "Add accounting-level reconciliation behind performance summaries.",
    "limitations": "Investment accounting conventions need mapping to leveraged gold contracts.",
    "capabilities": "P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.advent.com/geneva/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.advent.com/resources/all-resources/product-preview-geneva/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Enfusion",
    "id": "P051",
    "category": "portfolio",
    "pattern": "Unified positions/P&L/cash connected to OEMS and inline compliance.",
    "hopefx_proposal": "Show portfolio and execution views from the same account state.",
    "limitations": "Vendor real-time claims are not measured latency or correctness evidence.",
    "capabilities": "P R E",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://cwan.com/products/enfusion/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://cms.enfusion.com/wp-content/uploads/2024/01/Portfolio-Workbench-One-Pager_112423.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "BNY Performance Solutions (Eagle lineage)",
    "id": "P052",
    "category": "portfolio",
    "pattern": "Performance book of record, return attribution and drill-through analytics with audit/version control.",
    "hopefx_proposal": "Version performance calculations and trace totals to underlying records.",
    "limitations": "Current source is BNY Performance Solutions; historical Eagle name retained as alias.",
    "capabilities": "P R",
    "access_date": "2026-10-12",
    "evidence_status": "documented_with_version_limit",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.bny.com/corporate/global/en/solutions/data-and-analytics/performance-measurement.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://digitalacademy.bny.com/courses/how-to-navigate-in-the-eagle-product-suite",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Alfa Systems (asset finance)",
    "id": "P053",
    "category": "treasury",
    "pattern": "Asset-finance operational data store supports custom dashboards, reporting and snapshots.",
    "hopefx_proposal": "Reuse data-lineage/reconciliation patterns for operations reporting.",
    "limitations": "Asset finance, not securities portfolio management; initially misidentified category corrected.",
    "capabilities": "T",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.alfasystems.com/en-us/product/article/business-intelligence",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.alfasystems.com/product",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Kyriba",
    "id": "P054",
    "category": "treasury",
    "pattern": "Interactive treasury dashboards cover liquidity, cash, payments and drill-down KPIs.",
    "hopefx_proposal": "Add liquidity/cash views sharing authoritative account scope.",
    "limitations": "Treasury BI does not supply trading margin or fill accounting.",
    "capabilities": "T R",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.kyriba.com/use-cases/treasury-data-analytics/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.kyriba.com/resources/fact-sheets/kyriba-analytics",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "ION Reval",
    "id": "P055",
    "category": "treasury",
    "pattern": "Role-tailored dashboards foreground metrics, exceptions and risk alerts.",
    "hopefx_proposal": "Prioritize exceptions per operational role without hiding raw records.",
    "limitations": "Vendor forecasting/fraud claims require evidence before analogous AI features.",
    "capabilities": "W R J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://iongroup.com/products/treasury/reval/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://iongroup.com/solutions/treasury/risk-management/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Portfolio, risk, accounting or treasury professional",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Wind Financial Terminal",
    "id": "P056",
    "category": "terminal",
    "pattern": "Cross-asset Chinese/global data with portfolio graphics, risk/P&L and mobile extension.",
    "hopefx_proposal": "Add geographic/macro workflows with explicit source and market coverage.",
    "limitations": "Documented coverage is not permission to redistribute data.",
    "capabilities": "P C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.wind.com.cn/portal/en/WFT/index.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://guides.nyu.edu/windguide/user-manuals",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Eastmoney Choice Financial Terminal",
    "id": "P057",
    "category": "terminal",
    "pattern": "Chinese-language guide covers keyboard commands, markets, AI, API and portfolio tools.",
    "hopefx_proposal": "Pair keyboard navigation with integrated research and quote workflows.",
    "limitations": "Guide says actual functionality depends on permission; translation and version need review.",
    "capabilities": "W C A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://choice.eastmoney.com/choicewebfile/UserGuide.pdf",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://choice.eastmoney.com/terminal",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "ProRealTime",
    "id": "P058",
    "category": "charting",
    "pattern": "Lists, charts and configurable order books connect to code editor, scanners and backtests.",
    "hopefx_proposal": "Link research charts to simulated trade markers and detailed results.",
    "limitations": "Order-book variants and broker integrations need asset/data compatibility checks.",
    "capabilities": "C E Q",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.prorealtime.com/en/help-manual/quick-tour",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.prorealtime.com/en/help-manual/display-charts",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "AmiBroker",
    "id": "P059",
    "category": "quant",
    "pattern": "Tutorial catalog covers chart layouts/layers, analysis, batch work and AFL tooling.",
    "hopefx_proposal": "Provide research layouts with reproducible batch analysis.",
    "limitations": "Catalog proves documented topics; current screen anatomy needs deeper inspection.",
    "capabilities": "W Q C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.amibroker.com/guide/tutorial.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "http://www.amibroker.com/bin/UsersGuide.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Nelogica Profit trading platform",
    "id": "P060",
    "category": "quant",
    "pattern": "Strategy editor combines NTSL code, debug chart, execution parameters and backtest statistics.",
    "hopefx_proposal": "Keep code, simulated decisions and evaluation results in one research context.",
    "limitations": "Portuguese source; slippage/contract assumptions must be exposed.",
    "capabilities": "Q C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://ajuda.nelogica.com.br/hc/pt-br/articles/9165042993691-Editor-de-Estrat%C3%A9gias-Crie-estrat%C3%A9gias-pr%C3%B3prias-atrav%C3%A9s-do-Profit",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://ajuda.nelogica.com.br/hc/pt-br/articles/12742147789851-Atualiza%C3%A7%C3%B5es-no-Backtest-do-Profit",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Wealth-Lab",
    "id": "P061",
    "category": "quant",
    "pattern": "Strategy lifecycle supports code or building blocks with synchronized portfolio backtests.",
    "hopefx_proposal": "Expose reproducible strategy/run lifecycle and underlying metrics.",
    "limitations": "Retrieved current-family article was updated 2022; latest UI version unverified.",
    "capabilities": "Q",
    "access_date": "2026-10-12",
    "evidence_status": "documented_with_version_limit",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "H",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://wealth-lab.com/blog/anatomy-of-a-wl7-strategy",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/WLP_User_Guide.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/WLP_Quickstart.pdf",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "http://www2.wealth-lab.com/wl5wiki/TASCMay2019.ashx",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Trading Blox",
    "id": "P062",
    "category": "quant",
    "pattern": "Suites separate strategy tests from chart-only viewing; results can include non-traded markets.",
    "hopefx_proposal": "Allow chart/data inspection without accidentally creating trades.",
    "limitations": "New/legacy documentation differs; record source version before adoption.",
    "capabilities": "Q C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.tradingblox.com/docs/users-guide/02-using-trading-blox/operating-overview/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.tradingblox.com/docs/users-guide/14-test-results/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "OptionNet Explorer",
    "id": "P063",
    "category": "quant",
    "pattern": "Dense interface is divided into seven purposeful regions for time, underlying and position analysis.",
    "hopefx_proposal": "Use explicit regions and a visible historical-time context for simulation.",
    "limitations": "Historical data/model assumptions need provenance; dense is not measured usability.",
    "capabilities": "Q P",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.optionnetexplorer.com/documents_one_tour.htm",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.optionnetexplorer.com/documents_overview.htm",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "TrendSpider",
    "id": "P064",
    "category": "charting",
    "pattern": "Named dashboard sections group charts, lists, alerts, bots, events and maps; symbol context links per section.",
    "hopefx_proposal": "Use section-scoped linking for simultaneous independent market questions.",
    "limitations": "Layout width is documented in watchlist units; not a measured universal panel limit.",
    "capabilities": "W L C J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.trendspider.com/kb/dashboards/dashboards",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.trendspider.com/kb/charting/workspace-layout-switcher",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Scanz",
    "id": "P065",
    "category": "charting",
    "pattern": "Top feature navigation, discoverable scan templates, quick filters and configurable results columns.",
    "hopefx_proposal": "Build scanner → selected instrument → chart/news workflow.",
    "limitations": "Current web documentation should not be mixed with older desktop layouts.",
    "capabilities": "T C J",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://scanz.com/docs/01-web-interface/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://scanz.com/docs/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "TC2000",
    "id": "P066",
    "category": "charting",
    "pattern": "Symbol and timeframe links are independent; groups can span layouts and monitors.",
    "hopefx_proposal": "Provide independent symbol/timeframe linking, including unlinked views.",
    "limitations": "Default symbol linking is broad; require explicit labels and isolation.",
    "capabilities": "L C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.tc2000.com/m/69401/l/312314-how-symbol-linking-works",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://help.tc2000.com/m/69401/l/327472-how-timeframe-linking-works",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://help.tc2000.com/m/69401",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.tc2000.com/m/69401/l/747245-how-to-understand-commonly-used-terms",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "StockCharts ACP",
    "id": "P067",
    "category": "charting",
    "pattern": "Multi-chart templates can save layout/style with or without symbols; bulk settings and sync.",
    "hopefx_proposal": "Separate geometry/style presets from instrument bindings.",
    "limitations": "Membership controls multi-chart access; up to twelve panels is documented, not tested here.",
    "capabilities": "W L C",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.stockcharts.com/charts-and-tools/stockchartsacp/multi-chart-layouts-in-stockchartsacp",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.stockcharts.com/finding-your-way-around/members-dashboard",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://help.stockcharts.com/charts-and-tools/stockchartsacp",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "VectorVest",
    "id": "P068",
    "category": "charting",
    "pattern": "Persistent gadget strip and configurable table fields/fonts/layout restoration.",
    "hopefx_proposal": "Keep compact monitoring context while users move through pages.",
    "limitations": "Retrieved RealTime help is historical/version-unverified; three-gadget limit is scope-specific.",
    "capabilities": "W T J",
    "access_date": "2026-10-12",
    "evidence_status": "documented_with_version_limit",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "H",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "http://www.vectorvest.com/realtime/training/help/Dashboard.htm",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "http://www.vectorvest.com/realtime/training/help/Customizing_Viewer_Layouts.htm",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Grafana",
    "id": "P069",
    "category": "observability",
    "pattern": "Trace panel follows a request using trace-ID context inside dashboards.",
    "hopefx_proposal": "Link service alert to trace, spans and related evidence.",
    "limitations": "Instrumentation/data source required; a drawn trace panel alone proves nothing.",
    "capabilities": "O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/traces/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://grafana.com/docs/grafana-cloud/learn-and-build/telemetry-signals/use-signals-together/navigation-between-signals/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Datadog",
    "id": "P070",
    "category": "observability",
    "pattern": "Template variables filter/group selected widgets and support saved views and URL state.",
    "hopefx_proposal": "Persist shared service/account/time filters across operational panels.",
    "limitations": "Widget query types and regional/product availability require checking.",
    "capabilities": "W T O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.datadoghq.com/dashboards/template_variables/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.datadoghq.com/dashboards/querying/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Splunk Enterprise",
    "id": "P071",
    "category": "observability",
    "pattern": "Drill-down uses clicked rows/marks and tokens to open searches, views or contextual panels.",
    "hopefx_proposal": "Pass exact record identity and time/filter context to investigators.",
    "limitations": "Retrieved example is Simple XML; do not apply its mechanics to every dashboard editor.",
    "capabilities": "D O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/simple-xml-dashboards/10.4/drilldown-and-dashboard-interactivity/use-drilldown-for-dashboard-interactivity",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.2/make-dashboards-dynamic-and-interactive/tokens",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Elastic Kibana",
    "id": "P072",
    "category": "observability",
    "pattern": "Drilldowns preserve selection, filters and time into dashboards, URLs or Discover.",
    "hopefx_proposal": "Make operational drill-down preserve scope and return context.",
    "limitations": "Some calculated fields cannot drive indexed-field drill-downs.",
    "capabilities": "D O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.elastic.co/docs/explore-analyze/dashboards/drilldowns",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.elastic.co/docs/explore-analyze/dashboards/create-url-drilldown",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Dynatrace",
    "id": "P073",
    "category": "observability",
    "pattern": "Intent-based Open with and URL drilldowns pass entity/time context across apps.",
    "hopefx_proposal": "Use capability-aware destinations rather than generic links.",
    "limitations": "Available intent actions depend on installed apps and compatible data fields.",
    "capabilities": "D O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.dynatrace.com/docs/analyze-explore-automate/dashboards-and-notebooks/drilldowns-and-navigation",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.dynatrace.com/docs/analyze-explore-automate/dashboards-and-notebooks/dashboards-new/components/dashboard-component-variable",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "New Relic",
    "id": "P074",
    "category": "observability",
    "pattern": "Logs UI combines query/filter exploration, time selection, log detail and dashboard export.",
    "hopefx_proposal": "Connect alerts to filtered logs with sensitive-data redaction.",
    "limitations": "Logging/drop rules affect evidence retention; define operational ownership.",
    "capabilities": "O T",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.newrelic.com/docs/logs/ui-data/use-logs-ui/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.newrelic.com/docs/distributed-tracing/ui-data/understand-use-distributed-tracing-ui/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Honeycomb",
    "id": "P075",
    "category": "observability",
    "pattern": "Home health snapshot and workspaces lead into trace/log/event investigation and outlier analysis.",
    "hopefx_proposal": "Connect summary health to an investigation workspace with reusable queries.",
    "limitations": "AI-assisted diagnostics are documented, not verified causal conclusions.",
    "capabilities": "W O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.honeycomb.io/investigate",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.honeycomb.io/investigate/observe/honeycomb-home",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Sentry",
    "id": "P076",
    "category": "observability",
    "pattern": "Filtered dashboards lead to transaction summaries, traces, errors and release context.",
    "hopefx_proposal": "Trace frontend slowness to backend spans and release changes.",
    "limitations": "Tracing must be enabled; missing telemetry cannot appear healthy.",
    "capabilities": "O D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.sentry.io/product/dashboards/sentry-dashboards/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.sentry.io/product/logs/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Chronosphere",
    "id": "P077",
    "category": "observability",
    "pattern": "Trace Explorer compares tag/value distributions for suspicious behavior and related traces.",
    "hopefx_proposal": "Use before/after or baseline/failure comparisons for operational diagnosis.",
    "limitations": "Correlation identifies candidates, not demonstrated root cause.",
    "capabilities": "O D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.chronosphere.io/investigate/analyze/differential-diagnosis/traces",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://docs.chronosphere.io/investigate/querying/traces/features",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://docs.chronosphere.io/investigate/querying/traces",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.chronosphere.io/observe/dashboards/query-traces",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "OpenSearch Dashboards",
    "id": "P078",
    "category": "observability",
    "pattern": "Discover Traces correlates traces to filtered logs while retaining context.",
    "hopefx_proposal": "Unify service investigation with logs tied to trace IDs.",
    "limitations": "Dataset naming/correlation configuration and feature flags matter.",
    "capabilities": "O D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.opensearch.org/latest/observing-your-data/exploring-observability-data/discover-traces/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://observability.opensearch.org/docs/investigate/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "PagerDuty",
    "id": "P079",
    "category": "operations",
    "pattern": "Workbench joins contextual references/artifacts, incident timeline, topology and reviewed AI actions.",
    "hopefx_proposal": "Give AI Hub an evidence shelf and incident/task timeline beside chat.",
    "limitations": "PD Labs status and availability apply; do not equate preview documentation with general availability.",
    "capabilities": "O D A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.pagerduty.com/ai-automation/pd-labs/workbench-user-guide",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://support.pagerduty.com/main/docs/navigate-the-incidents-page",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "ServiceNow ITOM Service Operations Workspace",
    "id": "P080",
    "category": "operations",
    "pattern": "Incident workspace separates overview, investigation and contextual remedial playbook.",
    "hopefx_proposal": "Use summary → investigation → permitted recovery actions with retained record context.",
    "limitations": "Retrieved Washingtondc release is 2024; current-release differences remain unknown.",
    "capabilities": "W O",
    "access_date": "2026-10-12",
    "evidence_status": "documented_with_version_limit",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "H",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.servicenow.com/docs/r/washingtondc/it-service-management/service-operations-workspace/customize-the-incident-record-page.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://www.servicenow.com/docs/r/it-service-management/service-operations-workspace/sow-landing-page.html",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Microsoft Sentinel",
    "id": "P081",
    "category": "security",
    "pattern": "Incidents provide alert chronology, entity context, similar incidents and investigation logs.",
    "hopefx_proposal": "Add evidence timeline and related incident/entity navigation.",
    "limitations": "Azure-portal source is transitional; current portal destination must be rechecked.",
    "capabilities": "O D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "H",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://learn.microsoft.com/en-us/azure/sentinel/incident-investigation",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://learn.microsoft.com/en-us/azure/sentinel/investigate-incidents",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "CrowdStrike Falcon",
    "id": "P082",
    "category": "security",
    "pattern": "Workbench graph maps hosts/files with annotations and shared evidence; case API versions records.",
    "hopefx_proposal": "Model related entities and investigation receipts rather than generic status tiles.",
    "limitations": "Vendor console claims and API contract are different evidence types; no UI runtime test.",
    "capabilities": "O D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "V",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://www.crowdstrike.com/en-us/platform/endpoint-security/ai-powered-investigation/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://www.crowdstrike.com/en-us/platform/threat-graph/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://developer.crowdstrike.com/falcon-mcp/modules/cases/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://developer.crowdstrike.com/foundry/experience-capabilities/ui-extensions/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Palo Alto Cortex XSIAM",
    "id": "P083",
    "category": "security",
    "pattern": "Centralized workspace supports case tables, saved filters, widget library and agent assistant.",
    "hopefx_proposal": "Use exception queues with saved views and in-context help.",
    "limitations": "Version 3.x documentation; agents and modules need entitlement and permission review.",
    "capabilities": "W T O A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs-cortex.paloaltonetworks.com/r/Cortex-XSIAM/Cortex-XSIAM-3.x-Documentation/Use-the-interface",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs-cortex.paloaltonetworks.com/r/Cortex-XSIAM/Cortex-XSIAM-3.x-Documentation/Start-case-analysis",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Palantir Foundry",
    "id": "P084",
    "category": "AI",
    "pattern": "Model catalog separates discovery from model entity playground and lifecycle status.",
    "hopefx_proposal": "Give model selection provenance, capability and lifecycle context.",
    "limitations": "Benchmarks/comparison tools described as upcoming must not be counted as available.",
    "capabilities": "Q A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://palantir.com/docs/foundry/model-catalog/overview/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://palantir.com/docs/foundry/model-integration/objectives/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Databricks",
    "id": "P085",
    "category": "AI",
    "pattern": "MLflow UI supports selected-run comparison, parameter filtering and charts including parallel coordinates.",
    "hopefx_proposal": "Compare model runs with shared target/data/time scope.",
    "limitations": "Managed Databricks and standalone MLflow are not interchangeable products.",
    "capabilities": "Q T",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.databricks.com/aws/en/mlflow/visualize-runs",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.databricks.com/aws/en/mlflow/experiments",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Dataiku DSS",
    "id": "P086",
    "category": "AI",
    "pattern": "Workspaces distribute permissioned applications/data/wiki; run views expose metrics, parameters and artifacts.",
    "hopefx_proposal": "Connect research artifacts to user roles and experimental provenance.",
    "limitations": "Shared workspace access and deployment permissions are separate concerns.",
    "capabilities": "W Q A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://doc.dataiku.com/dss/latest/workspaces/index.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://doc.dataiku.com/dss/latest/mlops/experiment-tracking/viewing.html",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "DataRobot",
    "id": "P087",
    "category": "AI",
    "pattern": "Side-by-side comparison retains selected models and includes lineage and compatible-target constraints.",
    "hopefx_proposal": "Compare model evidence while warning when a pinned model falls outside current filters.",
    "limitations": "Documented comparison accepts up to three compatible models.",
    "capabilities": "Q D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.datarobot.com/en/docs/workbench/nxt-workbench/experiments/manage-experiments/compare-models.html",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.datarobot.com/en/docs/workbench/nxt-workbench/experiments/manage-experiments/index.html.md",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Domino Data Lab",
    "id": "P088",
    "category": "AI",
    "pattern": "Experiment manager stores parameters, metrics/artifacts and trace/evaluation data.",
    "hopefx_proposal": "Populate model workbench only from actual logged runs and retained artifacts.",
    "limitations": "Experiments appear after logged runs; absence must show an honest empty state.",
    "capabilities": "Q O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.dominodatalab.com/en/cloud/user_guide/da707d/track-and-monitor-experiments/",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.dominodatalab.com/en/latest/user_guide/bce571/experiment-manager/",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Weights & Biases",
    "id": "P089",
    "category": "AI",
    "pattern": "Weave traces multi-turn agent trajectories and compares evaluated agent versions.",
    "hopefx_proposal": "Evaluate complete tool/use trajectories and versioned scorecards.",
    "limitations": "Evaluation infrastructure does not run or sandbox the agent itself.",
    "capabilities": "Q O A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.wandb.ai/weave/agent-evals",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.wandb.ai/weave/concepts/what-is-weave",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Arize AX",
    "id": "P090",
    "category": "AI",
    "pattern": "Production traces feed ranked recurring issues, evaluators and controlled experiments.",
    "hopefx_proposal": "Turn observed AI failure into reproducible evaluation and repair evidence.",
    "limitations": "Automated diagnosis is a hypothesis until verified against traces and experiments.",
    "capabilities": "Q O A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://arize.com/docs/ax",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://arize.com/docs/ax/core-workflows",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "LangSmith",
    "id": "P091",
    "category": "AI",
    "pattern": "Monitoring dashboards expose trace/model/tool latency, failures and token/cost metrics.",
    "hopefx_proposal": "Show per-agent and per-tool health with trace drill-down.",
    "limitations": "Custom dashboard experiences vary by region and deployment backend.",
    "capabilities": "O A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.langchain.com/langsmith/dashboards",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.langchain.com/langsmith/view-traces",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Langfuse",
    "id": "P092",
    "category": "AI",
    "pattern": "Traces capture prompts, outputs, tool/retrieval steps and causal timing; dashboards track cost/quality.",
    "hopefx_proposal": "Bind AI conversation turns to auditable tool/run evidence.",
    "limitations": "Instrumentation and redaction are prerequisites; self-hosting needs operations.",
    "capabilities": "O A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://langfuse.com/docs/tracing",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://langfuse.com/docs/observability/features/agent-graphs",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Dify",
    "id": "P093",
    "category": "AI",
    "pattern": "Agent node configures tools, iteration/memory bounds and returns status/tool results/logs.",
    "hopefx_proposal": "Make task configuration and tool boundaries inspectable.",
    "limitations": "Current page describes beta workflow-only behavior alongside older node details.",
    "capabilities": "Q A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.dify.ai/en/cloud/use-dify/nodes/agent",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.dify.ai/en/cloud/use-dify/monitor/integrations/integrate-weave",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Researcher, ML engineer or AI operator",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Tableau",
    "id": "P094",
    "category": "BI",
    "pattern": "Filter actions connect source selections to target worksheets with explicit clearing behavior.",
    "hopefx_proposal": "Specify selection, clear and reset semantics for linked analytic panels.",
    "limitations": "Hover triggers are unsuitable defaults for touch or financial actions.",
    "capabilities": "L D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.tableau.com/current/pro/desktop/en-us/actions_filter.htm",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.tableau.com/current/pro/desktop/en-us/actions_dashboards.htm",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Microsoft Power BI",
    "id": "P095",
    "category": "BI",
    "pattern": "Dashboard tiles lead to source reports; dashboards and reports have different filtering semantics.",
    "hopefx_proposal": "Separate overview tiles from detail reports while retaining provenance.",
    "limitations": "Dashboard canvas does not support report-style slicing; Q&A is version-sensitive.",
    "capabilities": "D T",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://learn.microsoft.com/en-us/power-bi/explore-reports/end-user-dashboards",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-drillthrough",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Qlik Sense",
    "id": "P096",
    "category": "BI",
    "pattern": "Detailed tables support precise values, drill-down dimensions and configurable sort priority.",
    "hopefx_proposal": "Use exact-value tables and hierarchical breakdowns for accounting.",
    "limitations": "Legacy Table is being replaced by Straight table; current component choice matters.",
    "capabilities": "T D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://help.qlik.com/en-US/sense/May2026/Subsystems/Hub/Content/Sense_Hub/Visualizations/Table/table.htm",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://help.qlik.com/en-US/sense/May2026/Subsystems/Hub/Content/Sense_Hub/Visualizations/FilterPane/filter-pane.htm",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Apache Superset",
    "id": "P097",
    "category": "BI",
    "pattern": "Explore and SQL Lab lead into dashboards; interactive tables support full-dataset server filtering.",
    "hopefx_proposal": "Use server-scoped filtering for large operational datasets.",
    "limitations": "Embedding modes and grid feature availability depend on version.",
    "capabilities": "T D",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://superset.apache.org/user-docs/using-superset/creating-your-first-dashboard",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://github.com/apache/superset/discussions/37095",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "Retool",
    "id": "P098",
    "category": "builder",
    "pattern": "Tables have filter-rule groups, defaults, search and reset controls.",
    "hopefx_proposal": "Provide inspectable filter builder for audit/order collections.",
    "limitations": "With server pagination, filtering must be implemented in the resource query.",
    "capabilities": "T",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.retool.com/apps/guides/data/table/filters",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.retool.com/apps/reference/components/table",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "n8n",
    "id": "P099",
    "category": "automation",
    "pattern": "Execution history filters failed/running/waiting/success and supports editor debugging/retry.",
    "hopefx_proposal": "Offer replayable task debugging from retained input and workflow version.",
    "limitations": "Re-running trading workflows can duplicate side effects; require isolated replay/idempotency.",
    "capabilities": "Q O",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.n8n.io/build/understand-workflows/understand-executions/debug-executions",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.n8n.io/build/understand-workflows/understand-executions/view-executions-for-a-single-workflow",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      }
    ],
    "intended_user": "Operations, security or analytics user",
    "device_scope": "See sources; no device-specific runtime validation"
  },
  {
    "name": "OpenBB Workspace",
    "id": "P100",
    "category": "terminal",
    "pattern": "Widgets carry source/parameters/visual metadata, linked dashboards and AI-readable access controls.",
    "hopefx_proposal": "Use permissioned panel metadata to join AI reasoning and financial views.",
    "limitations": "Commercial Workspace availability differs from archived open-source snapshot; no free-hosting claim.",
    "capabilities": "W L T C A",
    "access_date": "2026-10-12",
    "evidence_status": "official_documentation_or_vendor_description",
    "visual_measurement": "not_measured",
    "runtime_verification": "not_tested",
    "hopefx_equivalence": "requires_flow_verification",
    "evidence_class": "D",
    "version_or_date": "See cited source; unspecified unless record limitation names a version/date",
    "sources": [
      {
        "url": "https://docs.openbb.co/workspace",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      },
      {
        "url": "https://docs.openbb.co/workspace/analysts/dashboards",
        "access_date": "2026-10-12",
        "inspection": "search_highlights_reviewed"
      },
      {
        "url": "https://docs.openbb.co/workspace/analysts/widgets/overview",
        "access_date": "2026-10-12",
        "inspection": "retrieved_page_with_targeted_text_review"
      }
    ],
    "intended_user": "Trader or market/research analyst",
    "device_scope": "See sources; no device-specific runtime validation"
  }
]
```
