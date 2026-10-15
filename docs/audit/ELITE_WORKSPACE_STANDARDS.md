# Elite Workspace Standards — the research corpus, distilled

Owner directive C (2026-10-15): every page must answer three questions before
it ships — *is this how it should work? does this design meet the professional,
comprehensive, institutional workspace standard? is the depth top-tier?* This
file is the evidence base for those answers: what the best platforms in each
category actually do, and what HOPEFX applies from each. It grows as the
research grows (target: 100+ sources across trading terminals, agent consoles,
institutional admin surfaces); every entry names the source class so a claim
can be re-checked.

## 1. Trading workspace layout (sources: TradingView, Bloomberg Terminal, Binance, Kraken Pro, OKX, TradingView Heatmap)

| Pattern | What the best do | HOPEFX application |
|---|---|---|
| Chart-centre workspace | TradingView: chart keeps the largest canvas share at every size; drawing tools a fixed left icon column; timeframe+indicators one top bar; right rail stacks watchlist above symbol detail. Nothing floats, nothing overlaps. | Terminal/Trade pages: fixed three-zone shell (tools · chart · context rail). The right rail carries three zoom levels — list, quote, narrative — in one column. |
| Toolbar permanence | TradingView never hides the toolbar behind a hamburger and never animates it: repeated actions reward muscle memory over tidiness. | No collapsing chrome on hot paths (order ticket, blotter, chart tools). Motion belongs to state transitions, never to repeated-action controls. |
| Institutional hierarchy | Desks arrange Primary → Confirmation → Execution → Macro; everything within two eye movements; no overlapping windows. | Dashboard/Operations: primary P&L + positions first screenful; confirmations (alerts, fills) adjacent; macro strip (DXY, yields, VIX-class) as a persistent thin band. |
| Order-entry safety | OKX: buy and sell side by side, never a toggle — a mis-toggle is a mis-trade. | Order ticket: BUY/SELL always visible as distinct committed surfaces; destructive actions (close-all, kill-switch) physically separated and confirm-gated. |
| Density discipline | Bloomberg: maximum density, monospace data, tabular layouts with no decorative spacing; dynamic window sizes, tabbed panels. | Data tables use tabular-nums mono; density tiers (comfortable/pro/ultra) already shipped — trading surfaces pin Ultra for risk rows by design. |
| Heatmap legibility | Grey neutral midpoint makes extremes readable; labels degrade gracefully (logo+ticker+% → ticker+% → logo). | Any tile/matrix view: neutral midpoint colour, progressive label drop-off, hover for the rest. |
| Colour-blind safety | Red/green alone fails ~8% of men; supplement with arrows/icons/typography. WCAG AA 4.5:1 minimum everywhere. | Already gated (`theme_blind_ink`, Okabe-Ito palette in Accessibility). Keep signs + icons on every gain/loss surface. |

## 2. AI agent console (sources: setproduct 16 agent-UI patterns, AG-UI/CopilotKit ecosystem, LangGraph HITL, Agent UI/AgentOS, bops blueprint)

| Pattern | What the best do | HOPEFX application |
|---|---|---|
| Live step ledger | Vertical steps with status glyphs (pending ○, running ◌ animated, done ✓, failed ✗); collapsed to one line; running step pinned into view. No percent bars when total is unknown — elapsed time + completed steps. | AI job console (blueprint slice 1): the governed action panel streams exactly this from durable job state. |
| Tool-call cards | Every external action = a card: tool name, input, truncated expandable output, duration, status. Identical consecutive calls collapse with a count. | Chat tool results + runner execution attempts render as cards, never prose. |
| Plan-and-execute preview | Show the editable plan BEFORE anything runs; users grant autonomy more readily after reviewing a plan. | Agent proposes typed manifest → user sees steps → approves → runner executes (already the bops-parity lifecycle). |
| Tiered approvals | read / write / destructive tiers with distinct icons; batch same-tier approvals in one checklist surface; destructive items surface ALONE. | Capability registry maps each capability to a tier; batch approval for same-tier; live-trading actions always single, always additionally gated by safety kernel + live-trading gate. |
| Streaming tool output | Highest-value trust improvement cited across 2025-26 agent deployments — stream invocations live, not just final answers. | SSE/WS status streaming from the runner; UI shows the attempt as it runs. |
| Structured errors | 3-part surface: what happened / why / next action. | Every AI failure state renders all three; refusals say which policy refused and what would satisfy it. |
| Progressive delegation | Autonomy envelope expands with trust; veterans auto-approve more but interrupt more. | Per-user approval memory ("allow for this session") without ever weakening live-trading gates. |
| Shared state, not sidebar chat | The agent reads what the user is looking at and updates the real UI; a disconnected chat box is not enough (CopilotKit's critique of sidebar AI). | AI assistant context includes the active page/symbol/selection; assistant actions land in the app's own surfaces. |
| Truthful capability status | Never imply a feature from an import; label measured / configured / available / not available. | Blueprint mandate — applies to every AI status surface. |

## 3. Identity and wayfinding (owner directive C: "if you click on AI pages, let it be known that this is an AI page")

- Every page announces its domain in the first screenful: page header with
  domain glyph + one-line purpose + live status strip (what is connected,
  what is degraded). An AI page reads as AI immediately (model/route badge,
  capability status), an ops page as ops, a legal page as legal.
- The assistant recognises the user: greeting uses the authenticated
  identity and role (trader / admin / superadmin) and adapts what it offers
  to that role's entitlements — never offering actions the role cannot take.
- Redirects are wayfinding, not pages: a route that only redirects is fine as
  an alias, but every destination must DO its job on arrival (owner: "a page
  that does the work it's meant to do is the golden").

## 4. Motion (owner directive C: "we need some animation design… in some place")

- Motion marks STATE CHANGE: page enters (short fade+rise, ≤180 ms), alert
  arrival (pulse ring), job status transitions (glyph morph), drawer/sheet
  movement. Nothing on hot paths (TradingView lesson).
- Respect `prefers-reduced-motion` everywhere (gate it like a11y gates).
- Duration vocabulary: micro 80–120 ms (press states), standard 150–200 ms
  (theme of most UI), emphasised 250–350 ms (page/sheet transitions). Ease-out
  for enters, ease-in for exits.

## 5. Light/dark completeness (owner directive C, hardest rule)

- When light is on, NO surface may remain dark-theme coloured — and dark mode
  keeps its own coherence. Mechanism (shipped `1707e3a3`): ThemeContext is the
  single authority (preference dark|light|system under `hopefx-theme`,
  synchronous `data-theme` application, token-cache invalidation, OS-follow
  subscription). Nothing else writes `data-theme` or the themed ground/ink
  tokens.
- Canvas surfaces (charts, maps, QR) resolve paint through
  `lib/tokenColor`/`resolvePaint` and repaint on theme change (theme in
  effect deps).
- The ratchets enforce decay: colour literals may only decrease
  (`scripts/frontend_colour_ratchet.py`, baseline 425/74 as of this
  checkpoint), pinned dark surfaces must re-justify or retire
  (`audit-2026-10/codemod_dark_grounds.py` + `theme_literals.test.ts` PINNED).

## 6. Reference platforms studied so far (corpus index — grows toward 100+)

Trading workspaces: TradingView (chart workspace, heatmap), Bloomberg Terminal
(density, tabbed panels, UX history), Binance (live-region density), Kraken Pro
(detachable panels), OKX (order-entry safety), BB-Terminal (amber-on-black
terminal + signals rules engine), OpenBB Workspace (agentic financial
workspace: React18+TS+Vite / FastAPI; archived 2026-10 but architecture
instructive), Vault (retail portfolio vs benchmark, light theme).
Agent consoles: setproduct's 16 agent-UI patterns, CopilotKit/AG-UI (shared
state, generative UI, HITL approvals), LangGraph interrupt-based approval
gates, Microsoft Agent Framework `approval_mode`, Agent UI/AgentOS (tool-call
visualisation, streaming), bops (OrgoAI — the parity blueprint: action
lifecycle, capability grants, execution kits, three-repo trust boundary).
Institutional admin/design systems: Bloomberg UX practice (conceal
complexity), Lollypop trading-app guide (hierarchy, WCAG, colour-blind
semantics), Reddit r/TraderTools institutional-workspace guide (multi-screen
hierarchy Primary→Confirmation→Execution→Macro).

*Next research targets: Interactive Brokers TWS/worksheet model, FactSet/
Refinitiv Eikon panel systems, Grafana/Datadog observability layouts (ops
pages), Linear/Vercel/Stripe dashboard craft (settings + billing), Superhuman
keyboard-first flows, shadcn/admin panel kits, freqtrade/Hummingbot/Jesse UIs
(bot pages), cTrader/ATAS (order flow), Notion/AI memory surfaces (blueprint
memory product), Kibana/Airflow (job/run history consoles).*
