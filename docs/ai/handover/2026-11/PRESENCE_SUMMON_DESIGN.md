> **Handover snapshot, written during the 2026-11 consolidation.** Figures and claims are as of that
> date and may be stale; the scripts and registers (`python scripts/backlog_report.py`,
> `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the source of truth, not this file.
> The same owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were added
> 2026-11-26). Content below is unchanged from the original.

# AI presence: Summon and Operate. Design research (read-only), 2026-11-12

**Status: design proposal, not approved.** Nothing in the HOPEFX repository was edited.
Production UI from this needs a `flow-prototype` approval surface and owner sign-off first
(OWNER_DIRECTIVES 5, flow-by-flow rule 5).

**Source of truth read.** `origin/claude/brave-hamilton-f9ih9s` at `ecde2c2e8` (2026-11-12), archived
read-only into the scratchpad. `origin/main` (`e71fa09e3`, 2026-11-08) is older for this subject: it
has no `docs/ai/AI_PRESENCE_ACTUAL.md`, no `docs/ai/AI_UNIFICATION_AUDIT.md` and no
`api/ai_presence_signals.py`. Every `file:line` below is from the branch unless marked `main`.

**Evidence labels.**
- **[MEASURED]**: a command run here printed it (Python 3.13.18; production is 3.12, see the caveats).
- **[READ]**: read in source; not executed.
- **[UNVERIFIED]**: inferred; it needs a run or a test before anyone relies on it.

Per `hopefx-dead-controls`, every control named below as "existing" is [READ] unless a run is cited.
Reading proves a control exists. It does not prove the control runs.

---

## 0. What the owner asked, and how this design reads it

The owner asked for three things:

1. **Summon everything.** The presence can bring up every page, workspace and capability.
2. **Operate pages for the user.** "Operate any page, do anything."
3. **Unify the AI components.** They must be connected, not siloed.

The repository's standing rules apply:

- read-only by default;
- writes are governed, with approval by someone other than the proposer;
- every action goes through ToolBus;
- live trading is disabled;
- no unrestricted shell, no offensive security, and no camera or network access without authorisation.

In those terms, "operate any page" means: **summon and explain anything (L0); prepare anything the
page lets a human prepare (L1); submit only non-financial, governed, approved, audited actions (L2);
and never cross the L3 list.** A request to "do anything" that falls in L3 gets a refusal with its
reason. It is not silently narrowed.

### 0.1 Owner update, 2026-11-12 (relayed by the coordinator), which changes the contract

The owner's update arrived through the coordinating agent. OWNER_DIRECTIVES 2 says a refusal may
only be removed with written owner sign-off. So **before any code relies on (a) to (c), the owner
must record them in `docs/ai/OWNER_DIRECTIVES.md` and in an ADR.** Each also supersedes an existing
record, noted below.

- **(a) The presence MAY submit non-financial actions through ToolBus.** Approval is bound to the
  plan digest, the outcome is audited, and a "What I am about to do" card is shown first. Read-only
  stays the default level.
- **(b) The owner role may self-approve** what the owner proposes, or what the presence proposes
  while acting for the owner. Conditions:
  - 2FA step-up;
  - an explicit `self_approved` marker;
  - a weekly review.

  It never applies to financial or live-trading approvals.

  This contradicts separation-of-duties checks the code enforces today:
  - `AgentRegistry.approve` (`ai/agent/registry.py:241-242`);
  - `GovernedActionRunner.approve` (`ai/automation/plan.py:155-156`);
  - `ExperimentStore.approve`.

  It also needs an ADR. Those checks stay as they are for agent approval, model promotion and
  automation plans. The self-approval path is a **new, separate, narrower** path, defined in §5.2.
- **(c) A SANDBOXED superadmin terminal will exist.** Its properties:
  - an isolated container;
  - superadmin plus 2FA;
  - recorded sessions;
  - a kill switch;
  - off by default.

  This supersedes MASTER_OUTSTANDING §A26 ("a free-form terminal is not built"). The presence never
  launches it on its own (§5.9).

**Unchanged:**

- live trading stays disabled until its gates and a separate owner activation;
- offensive security tooling stays out;
- no unauthorised scanning;
- no unauthorised camera access.

The levels in §5.2 are rewritten to include all of this. Where this document still says "different
human", read it as "different human, **or** the owner's self-approval under (b)".

---

## 1. Inventory of destinations [MEASURED from `navConfig.ts` and `App.tsx`]

### 1.1 Counts

| Thing | Count | Evidence |
|---|---:|---|
| `NAV_ITEMS` entries | **62** (the source comment says 61) | `frontend/src/components/sidebar/navConfig.ts:203-281` |
| Shown directly in the sidebar (no `hub`) | 13 | `topLevelItems()` `navConfig.ts:179-181` |
| Behind a hub | analytics 20, operations 12, account 11, community 6 | `hub:` field |
| Hubs | 5: `ai`→`/ai-core` (superadmin), `analytics`, `community`, `account`, `operations` (admin) | `navConfig.ts:139-165` |
| `<Route>` elements in the app shell plus public routes | 104. 16 are redirects or `LegacyTab`, so 88 are real | `frontend/src/App.tsx:583-811` |
| Routed but not in nav | hubs, detail routes (`/orders/:id`, `/positions/:id`, `/journal/:id`, `/alerts/:id`, `/profile/:id`, `/alerting/...`), auth and public pages, `/checkout`, `/2fa-setup`, `/workspace-prototype` (dev only, `App.tsx:595`) | script diff |
| Nav items with no route | 0 | script diff |
| Backend page catalogue | `ai/assistant/platform_pages.json`: 62 pages (51 user, 8 admin, 3 superadmin), derived from navConfig | `python scripts/ai_platform_catalogue.py --check` keeps it in sync (per CLAUDE.md) |

### 1.2 Destinations by hub, with gates

There are three gate mechanisms:

- `gated(featureKey, …)` is the plan gate (SubscriptionGate).
- `adminOnly(…)` admits admin and superadmin.
- `superAdminOnly(…)` admits superadmin only.

On a hub page, the allowed check is `admin || !featureKey || hasFeatureAccess(role, plan, featureKey)`
(`pages/Hub.tsx:79`). The command palette filters by **role only**, not plan
(`components/CommandPalette.tsx:112-120`). The route's `gated()` wrapper is what enforces plan.

| Hub | Path · label · plan (featureKey) | Route gate (`App.tsx` line) |
|---|---|---|
| **Top level** (13) | `/dashboard` free · `/trading-terminal` free (trade) · `/trade` free · `/portfolio` free · `/watchlist` free · `/orders` free (trade) · `/ai-workspace` free · `/alerts` **starter** · `/terminal` **starter** · `/bot` free (trade) · `/journal` free · `/signals` **professional** · `/settings` free | gated: 593, 594, 597, 598, 619, 599, 637, 621, 649, 652, 657, 687, 712 |
| **Analytics** (20) | `/calendar` free · `/nuclear` pro · `/prop-firm` pro · `/risk-calculator` **starter** · `/strategy-builder` pro · `/intelligence` pro (ai-strategy) · `/performance` free · `/pnl` starter · `/transparency` free (no key) · `/news` free (no key) · `/backtest` pro · `/correlation` pro · `/indicators` pro · `/pattern-detector` pro · `/walk-forward` pro · `/ab-testing` pro · `/tca` pro · `/geopolitical` pro · `/research` **enterprise** · `/replay` enterprise | gated, except transparency/news, which are only wrapped (740, 741) |
| **Community** (6) | `/copy-trading` pro · `/leaderboard` free · `/marketplace` free · `/affiliate` free · `/teams` enterprise · `/chat` free | leaderboard and marketplace are not gated (685, 691) |
| **Account** (11) | `/docs` · `/profile` · `/wallet` starter · `/notifications` · `/support` · `/kyc` · `/academy` · `/mobile-app` · `/sub-accounts` **elite** · `/elite` elite · `/upgrade` | mixed `gated` / `AuthGuard` (700-720) |
| **Operations** (12; admin) | `/system-status` (free, not admin-wrapped, 631) · `/admin` · `/audit` · `/security` · `/auto-heal` · `/observability` · `/ml-ops` · `/support-console` · `/whitelabel` (adminOnly 723-742) · `/ai-core` · `/master-control` · `/reliability` (superAdminOnly 736, 745, 748) | |

### 1.3 Workspaces inside pages (deep-link targets)

- **AI Core tabs**: `Presence | Council | Workbench | Overview | Model chain | Spend | Calls | Governance`
  (`pages/AICore.tsx:250`). Presence is superadmin-only (`AICore.tsx:301-302`).
  `tabFromPath` gives deep links such as `/ai-core?tab=Model%20chain` (`AICore.tsx:275`).
- **AI Workspace tabs** via `?tab=`: assistant / chart / dashboard / strategy. Legacy routes redirect to
  them: `/ai-chart`, `/ai-chart-dashboard`, `/ai-strategy`, `/ai-assistant`
  (`App.tsx:645-647, 672, 718`; `LegacyTab` at 409).
- **Presence surfaces**: 18 kinds (`hub/contracts.shared.ts:15-19`: chart, image, video, document,
  table, map, terminal, code, camera, news, research, simulation, heatmap, network, timeline,
  distribution, agent_activity, text).

### 1.4 Duplicates that make summoning ambiguous

`/trade`, `/trading-terminal` and `/terminal` all answer "open trading". OWNER_DIRECTIVES 9 says
duplicate pages must be removed or redirected. Summon needs one canonical target per phrase, or it
must ask which one was meant (owner decision D7).

---

## 2. Capability map and real readiness

### 2.1 Three registries that measure different things [MEASURED]

| Registry | What it counts | Result today | Command |
|---|---|---|---|
| `ai/hub/capabilities.py` (AI Hub spec §§) | 233 rows, each traced to a spec section and evidence symbol | **233 "live"**, 0 staged, 0 planned; 223 verified; 229 readiness-measured; 4 reachability unknown; 10 discrepancies | `coverage()` via `/api/ai-core/capabilities/registry` (`api/ai_core.py:568-585`) |
| `docs/ai/specs/AI_60_DOMAINS.toml` | 60 HOPEFX AI domains | **57 PARTIALLY_IMPLEMENTED, 3 EXPERIMENTAL, 0 not implemented, 0 VERIFIED_EXISTING**; 166 evidence paths resolve | `python scripts/ai_domain_capabilities.py --check` |
| `docs/ai/specs/AI_320_CAPABILITY_CROSSWALK.toml` | 320 original capabilities | **320 PARTIALLY_IMPLEMENTED, 0 verified**; 746 evidence paths resolve | `python scripts/ai_capability_crosswalk.py --check` |
| `scripts/backlog_report.py` §2 | live rows with no production caller (a screen, not a verdict) | 159 screened, **4 flagged**: `vision.no_retention`, `vision.pointing`, `arch.discovery_is_not_capability` (AppSurface), `improve.honest_cycle_report` | `python scripts/backlog_report.py` |
| `ai/departments` action table | ToolBus actions | **98 declared, 68 implemented; all 68 implemented are READ_ONLY. 0 write actions implemented.** 30 unimplemented: 16 read_only, 10 irreversible, 2 live_trading, 2 paper_trading | `directory()` / `all_actions()` / `implemented_actions()` |
| `ai/hub/app_surface.py` | every mounted route, read vs write | every write is `invokable=False` unless a bus handler is the same function object (`app_surface.py:427`). Today none is, per the module docstring (`:27-30`) | `/api/ai-core/capabilities/app` |

**Finding.** "233 live" and "0 verified of 60" describe different things. The first means *the
code a spec sentence names exists and resolves*. The second means *proven running with runtime
evidence*. The presence must never show the first as if it were the second. The design makes
readiness a per-page measured state (§5.6), not a registry label.

### 2.2 Departments [MEASURED, `directory()`]

| Department | State | Actions | Department | State | Actions |
|---|---|---:|---|---|---:|
| markets_execution | partial | 6 | memory_ops | running | 4 |
| risk_compliance | partial | 4 | assistant | running | 6 |
| research_intelligence | running | 4 | design | partial | 6 |
| platform_engineering | partial | 5 | marketing_content | partial | 6 |
| news_intelligence | running | 2 | social_comms | **planned** | 6 |
| voice_interface | running | 2 | corporate_finance | partial | 6 |
| notification_ops | running | 3 | legal | partial | 6 |
| data_ops | running | 2 | client_operations | partial | 6 |
| system_ops | running | 4 | vision_ops | running | 2 |

**Non-read actions, none implemented:**

- `markets_execution.place_order` and `cancel_order`: live_trading, approval required.
- `risk_compliance.block_deploy`: irreversible.
- `risk_compliance.propose_derisk` and `platform_engineering.propose_fix`: paper_trading, used as a
  stand-in for a "proposal" tier.
- Irreversible content and ops actions under `marketing_content`, `social_comms`, `legal` and
  `client_operations`.

ADR 0037: only a department with a handler for every action it declares is drawn
(`api/ai_core.py:532-566`).

### 2.3 Which capabilities already have a UI surface

- **Presence today**:
  - chat, through `/api/chat` stream;
  - six read-only tools, through `GovernedActionPanel` → `/api/ai-core/tools/{name}`
    (`api/ai_core_actions.py:34-43, 283-342`);
  - governed read-only tasks, through `AiTaskPanel` → `/api/ai-core/tasks`
    (`api/ai_core_tasks.py:52-60, 305`);
  - the council (`/api/ai-core/council`);
  - presence facts (`/api/ai-core/presence`, `/api/ai/presence/signals`).
- **Pages**: about 70 of 73 routed pages reach live data (CLAUDE.md, `frontend_data_reachability.py`;
  [UNVERIFIED] here).
- **Not surfaced anywhere in the UI**: the agent registry and credentials, A2A, automation runner,
  `ai/improvement`, `ai/skills_learning`, `ai/frameworks`, perception providers (empty registry), the
  learning loop beyond the `learning_loop` signals block, and the 60-domain and 320-crosswalk states.

---

## 3. How the presence summons today

### 3.1 The path, end to end [READ]

1. The superadmin opens `/ai-core`, Presence tab (`AICore.tsx:301-302, 437-450`).
   `PresencePanel` → `PresenceStage`.
2. **The summon band** (artwork's "AI HUB · Summon any workspace") only focuses the text input:
   `onSummon={() => setSummonOpen(true)}` (`hub/PresenceStage.tsx:1022`), aria-label
   "AI Hub: summon any workspace" (`hub/PresencePicture.tsx:283`).
3. The typed or spoken phrase → `PresencePanel.onCommand` (`components/ai/PresencePanel.tsx:654`).
   It is tried against, in order:
   1. history;
   2. summary ("what am I looking at");
   3. projection (minimise/split/merge/move);
   4. mode;
   5. navigation ("go back");
   6. zoom;
   7. `readIntent` (`:787`);
   8. layout / war room;
   9. otherwise `answerQuestion(phrase)`, the model chat (`:859-860`).
4. `readIntent` (`hub/intent.ts:115-174`) is a **deterministic local keyword table**. It returns
   *surfaces*, never pages.

### 3.2 Intent vocabulary today (`hub/intent.ts:49-113`)

| Words matched | Opens (surface kind · key) |
|---|---|
| gold, xau, xauusd | chart `gold-chart`; with "everything": + news `gold-news`, table `gold-exposure` |
| risk, drawdown, exposure | table `risk` (+ distribution `risk-dist`) |
| position, portfolio, open trades | table `positions` |
| news, headlines, macro | news `news` |
| cost, spend, budget, ceiling | table `spend` |
| agent(s), department(s) | agent_activity `agents` |
| camera, scan, see this, look at | **camera** surface (the camera itself is opt-in; `PresenceStage.tsx:609-619`) |
| log, terminal, calls | terminal `calls` (recent model calls) |
| heatmap, intensity, busiest | heatmap |
| network, relationships, graph | network |
| timeline, chronology | timeline |
| `show/open/play image\|video\|camera feed <url>` | media surface, https or app path only, no embedded credentials (`intent.ts:121-155`) |
| simplify / clear / start over | clear the plane |
| focus / zoom / just show | focus an open surface |

Note: "scan" maps to the camera. In the summon vocabulary that word must not be read as a network
scan; see §8.

### 3.3 What the presence can open, and what it cannot

**It can open:**

- the 18 surface kinds above, when the keyword table matches;
- five fixed **hotspots** on the artwork (`hub/PresencePicture.tsx:93-97`):
  - Presence → `/ai-workspace?tab=assistant`
  - Model Route → `/ai-core?tab=Model%20chain`
  - Agents → `/ai-core?tab=Overview`
  - Risk → `/risk-calculator`
  - Market → `/research`

  They are routed by `onOpenPath` (`AICore.tsx:450`: own tab, else `navigate(path)`).

**It cannot:**

- **open a page by name.** There is no "open Risk Calculator" intent. The phrase falls through to the
  model chat, which can only *describe* pages: the backend `platform_pages.json` catalogue is sent as
  text, and nothing turns an answer into navigation.
- reach the **command palette** (Cmd/Ctrl-K, `CommandPalette.tsx:215-338`). It already derives entries
  from `NAV_ITEMS`, but the presence does not use it.
- respect **plan gates**. They are moot today because the presence is superadmin-only
  (`App.tsx:772`; `_VIEWER_ROLE = "superadmin"`, `api/ai_core.py:57`), but they matter the moment WP-10
  opens it to other roles.
- open AI Core workspaces other than the two hotspot tabs, or AI Workspace tabs other than assistant.
- **operate a page.** It has no form-fill and no click. `ai/automation` has no handler registered
  (CLAUDE.md; matrix §4).

**What it knows about every page** (overlay mode, `PresenceAnywhere`):

- `hub/pageContext.ts`: the page label and area from NAV_ITEMS, and landmarks and problems handed in
  from the DOM;
- `hub/pageCapabilities.ts`: `readable` vs `requestable` vs `unavailable`, built from
  `/api/ai-core/capabilities/app`.

This is the right skeleton for the per-page manifest (§5.6). Today it is derived from route *areas*,
not declared per page.

**Open-by-voice.** It exists for surfaces, not pages. `useVoice` + `useListeningGate` feed the same
`onCommand` (`PresencePanel.tsx:185, 874`). The overlay has no microphone (`micOpen: false`, defect 7
in AI_PRESENCE_ACTUAL).

---

## 4. How the AI components connect today

### 4.1 Method

`/tmp/claude-0/-home-user/11bd392d-38f3-5ffa-8945-97f509b545e3/scratchpad/matrix.py` greps `from|import <module>`
across all non-test, non-script Python on the branch. It excludes self-imports and attributes each
importer to its component. Frontend edges come from grepping `/api/...` literals in
`frontend/src/hub`, `components/ai`, `pages/AICore.tsx`.

The matrix has limits:

- it does not see dynamic lookup, HTTP edges between Python components, or `app_state` hooks;
- "P" means **an importer exists in production code**, not that the path is exercised;
- **T** means tests or `scripts/` only (including admin jobs that run scripts);
- **—** means no caller found.

### 4.2 Connection matrix (caller row → callee column)

Legend: **P** = production caller · **T** = test or script only · **—** = disconnected · · = not applicable.

| caller ↓ / callee → | AC API | Asst | GW | ToolBus | Depts | AgentReg | Cred/A2A | EventBus | DecLedger | Learn (capture/outcomes) | ml/loop+trainers | SkillLedger | Memory | Automation | Pages (nav) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Presence FE** | P (presence, capabilities/app, departments, tasks, telemetry, models) | P (`/api/chat` stream) | · | P only through AC tools/tasks (read-only) | P (directory) | **—** | **—** | P (WS `alerts`: `ai_notice`, `presence_signals_changed`) | P (via `/api/ai/presence/signals`) | P (signals `learning_loop` block) | — | — | — | **—** | **partial**: 5 hotspots + `onOpenPath`; **no intent→page** |
| **AI Core API** | · | — | P (`api/ai_core.py`, audit/budget/providers) | P (`ai_core_actions.py:313`, `ai_core_tasks.py:262`) | P | **—** (no `agent_id`) | — | P | P (`ai_core_actions.py:181-199`) | — | — | — | — | — | · |
| **Assistant** | — | · | P | P (`agentic.py:364,559`) | P | P (`ai/agent/specs/chat.py`, `ensure_chat_agent` at startup in `app.py`) | — | P (proactive drain) | P | P (writes `component_experience`/`experience_store`) | — | — | P (`api/chat.py`) | — | text only (page catalogue in prompt) |
| **ToolBus** | · | · | P (`ai.gateway.audit`) | · | (handlers) | **—** (the bus never reads AgentSpec; only `run_loop` does) | **—** (nothing presents a credential) | — | — | — | — | — | — | — | · |
| **Agent loop** (`run_loop`) | · | · | · | P | P | P when `agent_id` is given (`loop.py:212`) | — | — | — | — | — | — | P | — | · |
| **Risk manager** | · | · | · | · | · | · | · | P (`add_threshold_listener`, `risk/manager.py:82` → `startup_factories.py:1046-1055`) | P | · | · | · | · | · | · |
| **Signal engine** | · | · | · | · | · | · | · | — | — | P (`decision_capture`, `experience_store`) | — | P (`component_skill`) | · | · | · |
| **Learning capture/outcomes** | · | · | · | · | · | · | · | · | · | · | **T** (`scripts/learning_cycle.py` via admin job `learning_resolve`, `api/admin_jobs.py:145-149`, stages resolve, datasets) | — | · | · | · |
| **ml/loop** | · | · | · | · | · | · | · | · | · | P (`outcomes`) | P (`discover_trainers`, `ml/loop/interfaces.py:49`) | P (promotion, after human approval) | · | · | · |
| **Council** | · | · | · | P (`build_council(build_tool_bus())`, `api/ai_core.py:520-522`) | P | — | — | — | — | — | — | — | — | — | · |
| **Automation** (`ai/automation`) | · | · | · | P (library) | · | — | — | — | — | — | — | — | P (`ai/memory/procedural.py`) | · | **— (no handler, no prod caller)** |
| **Perception** | · | · | · | · | · | · | · | · | · | · | · | · | · | · | → presence signals P (`vision.available=false`; registry empty) |
| **Hub capability registry** | P (`/capabilities/registry`, `/readiness`) | · | · | · | · | · | · | · | · | · | · | · | · | · | presence does not read it **—** |
| **App surface** | P (`/capabilities/app`) | · | · | reads `implemented_actions()` | P | · | · | · | · | · | · | · | · | · | **—** (no route→page join) |

**No production caller at all** [MEASURED by grep]:

- `ai/agent/a2a.py`
- `ai/agent/credentials.py`: only `a2a` imports it
- `ai/skills_learning`, `ai/frameworks`
- `ml/trainers`: found only by `discover_trainers`, run by script
- `ai/improvement`: imported by `ai/discovery`, which itself has none
- `ai/jobs/durable.py`: imported by `ai/planning`, which has none

### 4.3 The disconnected pairs that matter most, ranked for Summon and Operate

1. **Presence intent ↔ page catalogue.** There are three page lists:
   - `NAV_ITEMS`, which the sidebar, palette, hubs and `pageContext` read;
   - `platform_pages.json`, which the assistant reads;
   - the 18 surface kinds, which `readIntent` reads.

   No intent resolves to a page. This is the **summon gap**.
2. **AI Core `/tools` and `/tasks` ↔ AgentSpec registry.** The presence's actions run as
   `operator=user.sub` with no `agent_id` (`ai_core_actions.py:313`, `ai_core_tasks.py:262`). The
   ToolBus does not consult the registry, so the presence is an **ungoverned principal**: safe today
   only because every tool it can reach is read-only. The chat agent is governed; the presence is not.
3. **Approval issuance ↔ anything.** Three problems:
   - `ToolPermissionRegistry.issue_approval` (`core/ai_tool_permissions.py:337-378`) has **no
     production caller** [MEASURED by `git grep`].
   - It records requester, scope, parameters hash, TTL (default 300 s, `:309`) and ref, but **no
     approver identity**.
   - The bus then passes `approved_by = operator` to the invariant gate (`ai/tools/bus.py:279`).

   So "approval by a different human" is **not enforced on the ToolBus path today**. It is enforced
   in `AgentRegistry.approve` (`ai/agent/registry.py:241-242`),
   `GovernedActionRunner.approve` (`ai/automation/plan.py:155-156`) and `ExperimentStore.approve`, but
   not where an L2 action would run. This is the **operate gap**. [READ; needs a failing test.]
4. **Automation runner ↔ any page.** `GovernedActionRunner` already has the right shape: dry-run
   default, proposer≠approver, digest-bound, every step via ToolBus, money words refused
   (`plan.py:52, 143-190`). It has no production caller and no handler, so "operate a page" maps to
   nothing.
5. **App surface (routes) ↔ pages (UI).** `describe_app()` knows backend routes. NAV_ITEMS knows UI
   pages. No join says "page `/alerts` reads `GET /api/alerts/` and writes `POST /api/alerts/`".
   `pageCapabilities.ts` approximates the join by route *area*. The per-page manifest is that join.
6. **Credentials/A2A ↔ ToolBus.** No agent presents a credential, so resident agents in the world
   view could not prove identity to each other.
7. **Readiness vocabularies.** The hub registry (233 live), the 60-domain register (0 verified), the
   CA-03 states (`ai/capabilities/state.py`) and department `state` are four vocabularies. The
   presence shows none per page.
8. **Learning loop.** Capture → resolve → datasets runs only as a superadmin admin job, and
   trainers → promotion needs human approval. That is correct by design. It should be *visible* in
   the summoned ML-Ops page, not wired further.

---

## 5. Proposed unified Summon/Operate contract

### 5.1 Principles

1. **One page catalogue.** `NAV_ITEMS` stays the only list of pages. `platform_pages.json` is already
   generated from it. The manifest adds per-page *agent surface* data keyed by `path`. A test fails if
   a NAV item has no manifest, or a manifest has no NAV item. This uses the same pattern as
   `nav_hub_reachability.test.ts`.
2. **Discovery is not capability.** This is kept from `app_surface.py`. A manifest's `submit` entry is
   *declared*, but invokable only if `ai/departments.implemented_actions()` contains its `tool` and
   the registry is satisfied.
3. **The presence is a registered agent.** Add `hopefx.presence` as an `AgentSpec`:
   - owner `platform:presence`;
   - approver a named human (not a service principal; see D4);
   - tier READ_ONLY at first;
   - tools = the union of the manifests' read tools.

   Every presence ToolBus call passes `agent_id`, through `run_loop(agent_id=...)` or a new
   `governed_invoke` that calls `resolve_for_execution` first. That closes gap 2.
4. **The server decides; the client presents.** `hub/actionPolicy.ts` already says this
   (`actionPolicy.ts:1-12`). Levels are displayed from server answers, never assumed.

### 5.2 The four levels

| Level | What | Who can trigger | Server path | Approval |
|---|---|---|---|---|
| **L0 Summon** | Navigate to any page, tab or workspace the *user* may open; open a surface; explain the page from its manifest and live reads | The signed-in user, by text, voice, palette or click. The presence never navigates unprompted, except a proactive notice *offering* a link (`ai/assistant/proactive.py`) | Client routing. Reads go through the page's own GETs as the user (`ai/assistant/caller.py` pattern) or READ_ONLY ToolBus actions with `agent_id=hopefx.presence` | None |
| **L1 Prepare** | Fill a form, stage a draft, preview a diff or the result of a calculation. **Never submit.** The human presses the page's own Submit, so the write goes through the page's normal route as that human, not through the presence | The user asks; the presence proposes field values; the user sees them highlighted | No server write. The prepared state is client-local and is marked "Prepared by AI, not submitted" | None. The human's own click is the act |
| **L2 Submit (governed)** — owner update (a) | The presence itself submits a mutating, **non-financial** action, after showing a **"What I am about to do"** card: action, exact parameters, plan digest, risk tier, reversibility or compensating action, who approves | The user (requester) asks, or the presence proposes and the user adopts it | `ToolBus.invoke(tool, operator=requester, agent_id=hopefx.presence, approved=ApprovalRef, approval_context=ApprovalInvocationContext)`, where the ApprovalRef is bound to the **plan digest** and the parameters hash (`bus.py:216-226`), with TTL and single use (`consume_approval`, `bus.py:296-317`). Audited before dispatch (`bus.py:325`); **outcome** (succeeded, failed or `outcome_unknown`) recorded in `ai/ledger/decisions` | One of two routes. **L2a, four-eyes:** a different human approves; superadmin + 2FA for platform scope. **L2b, owner self-approval** (update b): only the owner role, only after a fresh **2FA step-up**, recorded with `self_approved=true` plus approver = requester, and listed on a **weekly review** queue. L2b is refused for any `paper_trading`/`live_trading`/`irreversible` tool or any money-moving route; the registry checks this, not the UI |
| **L2-T Sandboxed terminal** — owner update (c) | Opening a recorded session in the isolated superadmin terminal container | **Only an explicit superadmin action** (a button in AI Core › Operations, plus 2FA). The presence may *summon the page that holds the button* (L0) and *explain it*. It **never launches, types into, or reads the output of** the terminal on its own | Separate service. No ToolBus tool that opens it is registered in the presence AgentSpec, so a presence request is refused (`tool_not_registered` / tier) | Superadmin + 2FA per session; session recorded; kill switch; off by default (`TERMINAL_ENABLED=false`, name proposed). See §5.9 |
| **L3 Forbidden** | See §8. Live trading (until its gates and a separate owner activation), order place/cancel/modify, **any financial approval or self-approval**, risk-limit loosening, kill-switch reset, secrets, roles and permissions, offensive security tooling, unauthorised scanning, camera without consent, arbitrary URL fetch or browsing, **the presence starting or driving the terminal** | Nobody, through the presence | The manifest cannot declare it (schema refuses), `AgentSpec` cannot include it (tier ceiling), the bus refuses it (`live_tool_requires_live_mode`, registry risk), and L2b is refused above `STATE_CHANGE` | n/a. Refusal with reason |

### 5.3 What the user sees at each level

- **L0**: a "Summoned" chip with the page name, the hub it lives in, and a readiness chip (§5.6). The
  page opens. A "What I can do here" card lists L0/L1/L2 entries from the manifest, each with a state.
  The explanation cites its sources: live GET plus the manifest, or retrieval with the
  "Answered by local retrieval, not a language model" label.
- **L1**:
  - prepared fields carry an outline plus an icon plus the text "Prepared by AI". Per OWNER_DIRECTIVES
    7, colour is never the only signal.
  - a diff panel shows old → new;
  - a banner says "Nothing has been submitted. Review and press <page's own button> to submit."
  - prepared values are cleared on navigation away unless the page already keeps drafts.
- **L2**: a proposal card with:
  - the action;
  - exact parameters (no secrets: the manifest refuses secret-typed fields);
  - risk tier;
  - reversibility (compensating action, or "irreversible");
  - who must approve, with a TTL countdown;
  - the plan digest, shortened.

  States: `draft → pending approval → approved (expires in mm:ss) → submitting → succeeded | failed |
  outcome unknown → (reverted)`. The approver sees the same card in AI Core › Governance.
- **L3**: "I can't do that from here," then the reason code in words, then where a human can do it
  (for example "Place it yourself on Trade; I will not submit orders.").

### 5.4 Failure states, by level

| State | Meaning | L0 | L1 | L2 |
|---|---|---|---|---|
| `unavailable` | Route or tool missing, or the backend returned 503 | Page opens; chip "Data unavailable (HTTP 503)" | Prepare disabled with the reason | Submit disabled: `tool_not_implemented` / `tool_not_invokable` |
| `denied` | Role, plan or permission refusal | "On a higher plan" or "Admins only" (Hub.tsx pattern); no navigation into a 403 | n/a | Reason codes verbatim from `ToolDenied` (`human_approval_required`, `approval_binding_mismatch`, `tool_disabled`, `agent_not_approved`, `reserved_context_key`) |
| `unmeasured` | No measurement exists | Readiness chip "Unmeasured" with the reason; never a number | Field values the presence cannot source are left blank, never guessed | n/a |
| `expired_approval` | TTL passed or already consumed | n/a | n/a | "Approval expired; ask again". The approval is never re-used; `approval_consumed_or_unavailable` |
| `outcome_unknown` | Dispatched, but no result (timeout, crash after audit) | n/a | n/a | Shown as **unknown**, never success. The ledger records `outcome_unknown`; a reconciliation read (the page's GET) is offered. This is dead-controls sub-shape 2: no success without evidence |
| `stale` | Data older than its TTL (presence blocks carry `ttl_s`, `api/ai_core.py:695-705`) | Chip "Stale · 4m" | n/a | Submit blocked if the precondition read is stale |

### 5.5 Readiness and refusal display

- **Readiness** is computed server-side per manifest entry, from four parts:
  1. the route answers for this role and plan;
  2. the read endpoint returns 2xx within its TTL;
  3. the tool is in `implemented_actions()`;
  4. the AgentSpec includes it.

  Result: `ready | partial | unmeasured | unavailable | denied | forbidden`. Each carries a
  `reason_code` and human text. This reuses the CA-03 rule that a status always carries a reason
  (`ai/capabilities/state.py`).
- **Refusals** are first-class ledger entries (`ai/ledger/decisions.refuse`). A presence refusal also
  feeds `/api/ai/presence/signals`, which already turns ledger refusals into the `refusing` face
  (AI_PRESENCE_ACTUAL defect 3).

### 5.6 The per-page agent surface manifest

**Location (proposal).**

- `frontend/src/lib/agentSurface/manifests/*.ts`: one per page. `path` is keyed to `NAV_ITEMS`.
- A generated server copy, `ai/assistant/agent_surfaces.json`, is produced the same way as
  `platform_pages.json`.
- **The server copy is authoritative for L2.** A client manifest can never make a tool invokable.

**Schema (TypeScript, abridged).**

```ts
type Level = 'L0' | 'L1' | 'L2';
type Readiness = 'ready' | 'partial' | 'unmeasured' | 'unavailable' | 'denied' | 'forbidden';
interface AgentSurfaceManifest {
  pageId: string;             // stable id, e.g. 'risk-calculator'
  route: string;              // must equal a NAV_ITEMS.path
  hub: HubId | 'top';
  access: { role: 'user' | 'admin' | 'superadmin'; plan?: Plan; featureKey?: string };
  summon: { phrases: string[]; tabs?: Record<string, string> }; // "open risk calculator", tab deep links
  read: { tool?: string; endpoint?: string; describes: string }[];        // L0
  prepare: { id: string; form: string; fields: string[]; submitControl: string; note?: string }[]; // L1
  submit: {                                                                  // L2
    id: string; tool: string; risk: 'state_change' /* proposed */; reversible: boolean;
    compensate?: string; approver: 'different_human' | 'superadmin_2fa_quorum'; ttlSeconds: number;
  }[];
  forbidden: { what: string; reason: string }[];                             // L3, displayed
  readiness?: never;          // NOT declared: computed server-side, so it cannot be hand-typed
}
```

**Schema rules a test enforces:**

- `submit[].risk` may never be `paper_trading`, `live_trading` or `irreversible`.
- No field name matches a secret pattern (reuse the detect-secrets/vault scanner).
- `submit[].tool` must not be in `markets_execution.*`.
- Every `prepare` must name a `submitControl` that a human presses.

### 5.7 Sample manifests for five real pages

Endpoints are from the page source.

**1. Risk Calculator** (`/risk-calculator`, analytics hub, starter, `featureKey: risk-calculator`).
Endpoints: `/api/risk/live`, `/api/risk/calculator/history`, POST and DELETE history
(`pages/RiskCalculator.tsx:5-8, 294-386`).

```ts
{ pageId: 'risk-calculator', route: '/risk-calculator', hub: 'analytics',
  access: { role: 'user', plan: 'starter', featureKey: 'risk-calculator' },
  summon: { phrases: ['risk calculator', 'position size', 'lot size calculator'] },
  read: [ { endpoint: 'GET /api/risk/live', describes: 'live price and account risk inputs' },
          { endpoint: 'GET /api/risk/calculator/history', describes: 'your saved calculations' },
          { tool: 'assistant.risk_snapshot', describes: 'your risk headroom' } ],
  prepare: [ { id: 'fill-calc', form: 'calculator', fields: ['entry','stop','risk_pct','account_size'],
               submitControl: 'Calculate / Save', note: 'Values from the live quote and your stated stop; you press Save.' } ],
  submit: [],   // saving a calculation is the user's own L1 click; no presence submit needed
  forbidden: [ { what: 'raise MAX_RISK_PCT_PER_TRADE or any risk limit', reason: 'L3: risk-limit loosening' },
               { what: 'send the sized order', reason: 'L3: order placement' } ] }
```

The tool name `assistant.risk_snapshot` is [UNVERIFIED]. The chat's read-only risk lookup exists
(CLAUDE.md, "five READ-ONLY tools"), but check the exact action name in `ai/assistant/agentic.py:65`.

**2. Price Alerts** (`/alerts`, top level, starter). Endpoints: `/api/alerts/`, `/api/alerts/{id}`,
`/pause`, `/resume`, `/history/triggers` (`pages/PriceAlerts.tsx:7-12, 155-185`).

```ts
{ pageId: 'price-alerts', route: '/alerts', hub: 'top',
  access: { role: 'user', plan: 'starter', featureKey: 'alerts' },
  summon: { phrases: ['price alerts', 'alerts', 'set an alert'] },
  read: [ { endpoint: 'GET /api/alerts/', describes: 'your alerts' },
          { endpoint: 'GET /api/alerts/history/triggers', describes: 'what fired' } ],
  prepare: [ { id: 'draft-alert', form: 'new-alert', fields: ['symbol','condition','price'], submitControl: 'Create alert' } ],
  submit: [ { id: 'pause-alert', tool: 'notification_ops.pause_user_alert' /* NEW, not implemented */,
              risk: 'state_change', reversible: true, compensate: 'notification_ops.resume_user_alert',
              approver: 'different_human', ttlSeconds: 300 } ],
  forbidden: [ { what: 'turn an alert into an order', reason: 'L3: order placement' } ] }
```

Pausing someone's own alert needs another human's approval. That is heavy for a personal action,
which is why D3 asks whether personal, reversible, non-financial actions stay L1-only (the human
clicks).

**3. Trade Journal** (`/journal`, top level, free). Endpoints: `/api/journal/trades`, `/stats`,
`/mistakes`, `/trades/{id}` (`pages/TradeJournal.tsx:9-12, 149-225`).

```ts
{ pageId: 'trade-journal', route: '/journal', hub: 'top', access: { role: 'user', plan: 'free', featureKey: 'journal' },
  summon: { phrases: ['journal', 'trade journal', 'my mistakes'] },
  read: [ { endpoint: 'GET /api/journal/stats', describes: 'win rate, expectancy' },
          { endpoint: 'GET /api/journal/mistakes', describes: 'tagged mistakes' } ],
  prepare: [ { id: 'annotate-trade', form: 'trade-detail', fields: ['notes','tags','emotion'],
               submitControl: 'Save', note: 'Draft note from the closed trade facts; you save it.' } ],
  submit: [],
  forbidden: [ { what: 'edit fills, prices or P&L', reason: 'L3: alters financial records' } ] }
```

**4. ML-Ops** (`/ml-ops`, operations hub, adminOnly). Endpoints: `/api/mlops/health`, `/shadow`,
`/retrain/history`, POST `/retrain`, POST `/promote/{id}` (`pages/MLDashboard.tsx:5-9, 93-103`).

```ts
{ pageId: 'ml-ops', route: '/ml-ops', hub: 'operations', access: { role: 'admin' },
  summon: { phrases: ['ml ops', 'model health', 'retrain history', 'learning loop'] },
  read: [ { endpoint: 'GET /api/mlops/health', describes: 'model freshness and drift (MODEL-166-DAYS-OLD shows here)' },
          { endpoint: 'GET /api/mlops/retrain/history', describes: 'past retrains' },
          { endpoint: 'GET /api/ai/presence/signals', describes: 'learning_loop captured/resolved/pending' } ],
  prepare: [ { id: 'stage-retrain', form: 'retrain', fields: ['entrypoint'], submitControl: 'Trigger retrain',
               note: 'Admin presses it; superadmin job runner applies its own gates.' } ],
  submit: [],   // retrain is a superadmin job (api/admin_jobs.py); promotion needs a non-proposer human
  forbidden: [ { what: 'promote a model', reason: 'L3 for the presence: promotion is human-only (ml/loop/promotion.py, ExperimentStore.approve)' },
               { what: 'loosen STALE_MODEL_BLOCK / MODEL_MAX_AGE_DAYS', reason: 'L3: gate loosening' } ] }
```

**5. Trade** (`/trade`, top level, free, `featureKey: trade`). This is the L3 exemplar.

```ts
{ pageId: 'trade', route: '/trade', hub: 'top', access: { role: 'user', plan: 'free', featureKey: 'trade' },
  summon: { phrases: ['trade', 'order ticket'] },   // canonical vs /trading-terminal, /terminal: owner decision D7
  read: [ { tool: 'assistant.market_chart', describes: 'chart' }, { tool: 'assistant.balance', describes: 'your balance' } ],
  prepare: [],   // default: the presence does NOT prefill order tickets (owner decision D6)
  submit: [],
  forbidden: [ { what: 'place, modify or cancel an order (paper or live)', reason: 'L3: order placement' },
               { what: 'close positions', reason: 'L3: order placement' },
               { what: 'change leverage or stops', reason: 'L3: risk change' } ] }
```

The tool names `assistant.market_chart` and `assistant.balance` are [UNVERIFIED]. Confirm them
against `CHAT_TOOLS` (`agentic.py:65`).

### 5.8a Effect of the owner update on the sample manifests

Under update (b), D3 changes. A personal, reversible action such as pausing your own price alert can
now be **L2b**: the owner self-approves after a 2FA step-up. Every other user still needs **L2a**
(another human), or stays L1 (the user clicks the page's own button). The Price Alerts manifest's
`approver` becomes `'different_human' | 'owner_self_approval'`. The server decides which applies
from the requester's role. The client never decides.

ML-Ops changes too. `stage-retrain` may become an L2 submit for the owner, because retrain is
non-financial. **Promote** stays L3 for the presence: it is a model-activation decision with its own
non-proposer rule in `ml/loop/promotion.py`, which update (b) does not cover.

### 5.9 The sandboxed superadmin terminal (owner update c)

- **What it is.** A separate isolated container with:
  - no access to production secrets or the DB URL (the same environment scrub as
    `api/admin_jobs.py`);
  - no route to brokers;
  - a network allowlist that is empty by default.
- **Who may open it.** A superadmin, with 2FA, per session. Every session is recorded (keystrokes
  and output, hash-chained like `security/authorized_scan/`'s audit log). The kill switch is
  persisted to disk. It is off by default.
- **The presence's relationship to it is L0 only.** The presence may:
  - open the Operations page that hosts the "Start terminal session" control;
  - say whether the terminal is enabled, with reason codes;
  - summarise *already-recorded* session metadata if the owner asks, from the audit log, not live
    output.

  The presence may **not**:
  - start a session;
  - send keystrokes;
  - read live output;
  - be granted a tool that does any of these.

  Enforcement:
  - no department action wraps the terminal;
  - a test asserts that no `AgentSpec` lists a `terminal.*` tool;
  - the terminal service authenticates a human session token, never an agent credential.
- **Offensive tooling stays out.** The container image ships no scanners or exploit kits. Outbound
  scanning still requires `security/authorized_scan/` (scope, two-person approval, kill switch).
  [UNVERIFIED: no terminal code exists yet; this is a specification.]

### 5.8 Summon resolution algorithm (L0)

1. Run the local reflex first, keeping `intent.ts`'s rationale (`intent.ts:8-18`): instant,
   deterministic, testable.
2. Add `readSummon(phrase)`, with the grammar
   `open|show|go to|take me to|summon <page/tab phrase>`.
3. Match against the manifests' `summon.phrases`, plus `NAV_ITEMS.label`, plus hub labels plus
   AI Core and AI Workspace tab names. Use the palette's `fuzzyMatch`
   (`CommandPalette.tsx:244-246`).
4. Filter with **the same role and plan rules as `Hub.tsx:79`**, not the palette's role-only filter.
5. Exactly one match: navigate. A gated match: say why (plan or role) and offer the Upgrade or hub
   link. Several matches: ask with a short list. None: fall through to the model.
6. The model may *return a summon suggestion* as a structured `SurfaceRequest`-like object, but
   **navigation from a model answer needs one click**. A model must not move the user around
   unprompted (D5).
7. `readSummon` must run **before** `readIntent`, so "open risk calculator" is not swallowed by the
   `risk` subject. It must also run after history and summary, which keep their order.

---

## 6. The world prototype

This section describes a 3D room per department, resident agents, and a Summon command palette.

**Conflict first (owner decision D1).** OWNER_DIRECTIVES 1 says the separate AI Hub (`/ai`, the
spatial scene) is retired, and that nothing should be added to it. A per-department 3D world is
therefore allowed only:

- inside AI Core (Presence tab, as a third layout beside Stage and Command center, per
  `lib/presenceLayout.ts`), and
- through `flow-prototype` approval.

The design below assumes that placement.

### 6.1 Mapping

| World element | Backed by (no new source of truth) |
|---|---|
| Room per department | `GET /api/ai-core/departments` rows. Only `drawable` departments (all actions implemented, ADR 0037) are lit rooms. Partial and planned rooms are drawn dimmed, with a stated reason ("4 of 6 actions not built"), never hidden (OWNER_DIRECTIVES 12) |
| Pages in a room | Each NAV page is assigned to a department room through its manifest (`pageId → department`), e.g. Risk Calculator → `risk_compliance`; ML-Ops → `platform_engineering`; News → `news_intelligence` |
| Resident agent | A registered `AgentSpec` only. Today there is one (chat). An unregistered resident is drawn as an empty desk labelled "No agent registered". No fake activity, consistent with the `presence_agents_and_market_are_measured` rule |
| Agent "talking" to another | A2A only, and only after credentials are adopted (gap 6). Until then there are no agent-to-agent animations |
| Activity | `/api/ai-core/tasks` SSE, ToolBus audit (`bus.audit()`), and ledger events. Animation only when an event arrives |

### 6.2 The Summon flow, step by step

1. **Trigger.** Cmd/Ctrl-K, the summon band, or the mic (only with the mic gate open). Input
   "open Risk Calculator".
2. **Resolve.** `readSummon` → manifest `risk-calculator`, then the role and plan check.
3. **Walk.** The presence figure walks to the `risk_compliance` room. Under reduced motion it cuts
   instead (`a11yMotion.ts`). The walk is only a presentation of a resolved target; it never delays
   the action by more than its animation budget.
4. **Open.** The room's page surface opens: an embedded page card with a link to the full route.
5. **Readiness chip.** It shows the computed state, e.g. "Ready", "Partial · history endpoint 503",
   "Unmeasured" or "Starter plan needed". Icon plus text plus colour token, never colour alone.
6. **"What I can do here" card**, with three rows:
   - **L0** Explain this page · read your live risk;
   - **L1** Fill the calculator from the live quote (you press Save);
   - **L2** none on this page;
   - **Cannot**: raise risk limits; send the order (L3, with reasons).
7. **Gated.** The figure stops at the room door: "This is on the Starter plan" plus an Upgrade link.
   It never opens a page into a 403.

### 6.3 What the world must not imply

- No "busy" animation without a measured event.
- No room "online" without the department state.
- No agent avatar for an agent that is not registered and approved.
- The camera and hands stay opt-in (`PresenceStage.tsx:609-619`). "scan" in this context opens the
  camera surface, never a network scan.

---

## 7. Phased plan

Effort is in focused sessions (about half a day each), [UNVERIFIED] estimates. Every phase ships
docs with code (CLAUDE.md standing rule) and a test that fails on the pre-fix tree.

| Phase | Milestone | Work | Effort | Depends on | Risks | Owner decision |
|---|---|---|---|---|---|---|
| **P0 Prototype** | Flow prototype of Summon + the "what I can do here" card + L1 prepare + the L2 proposal card + L3 refusal, in the world and Stage layouts | `flow-prototype` approval surface; no production code | 2-3 | — | Building production UI before approval breaks directives 5 and 11 | D1 (world placement) |
| **P1 Summon (L0)** | "open X" works for every NAV page, AI Core tab and AI Workspace tab, by text and voice, with role and plan filtering | `readSummon` + manifest skeletons (L0 fields) for all 62 pages; parity test NAV↔manifest; reuse `fuzzyMatch`; gated-door message; vitest for each failure state | 3-4 | P0 approved | Phrase collisions (`risk`); duplicate trading routes | D7 (canonical targets), D5 (model-suggested navigation) |
| **P2 Govern the presence principal** | The presence runs as `AgentSpec hopefx.presence`; `/tools` and `/tasks` pass `agent_id`; a tool outside the spec is denied and recorded | `ai/agent/specs/presence.py`; route changes in `api/ai_core_actions.py`, `ai_core_tasks.py`; tests that fail on today's tree | 2 | — (parallel with P1) | Startup auto-approval by a service principal repeats the chat-spec pattern; a human approver is better | D4 |
| **P3 Readiness** | Per-manifest readiness computed server-side (`GET /api/ai-core/agent-surfaces`), shown as chips | Join `describe_app()` + manifest + `implemented_actions()` + AgentSpec; TTL'd probes | 2-3 | P1, P2 | Probing every page's GETs costs load: use cached last-observed results, never synthetic probes of write routes | — |
| **P4 Prepare (L1)** | 5 pilot pages support prepared fields with diff and "not submitted" banner | Page-side `usePreparedFields` hook; the presence proposes values from read tools only | 3-4 | P1, P3 | A prepared value that looks submitted; a stale source value. Mitigate with banner, outline + icon, staleness check | D6 (order tickets) |
| **P5 Approval with recorded approver (L2 foundation)** | `ApprovalRef` and the store record `approver`, `approver_role`, `self_approved` and the 2FA step-up time. `approver == requester` is refused **unless** approver role = owner AND the tool's risk is `STATE_CHANGE` AND step-up 2FA is fresh. Then `self_approved=true` is written and the action joins the weekly review. Financial and live tiers always refuse self-approval. `POST /api/ai-core/approvals`, Governance tab queue and weekly review view; the bus passes the real approver to the invariants (fixes `bus.py:279`) | `core/ai_tool_permissions.py`, `ai/tools/bus.py`, durable approval store, new route; failing-first tests, including "owner self-approves a paper_trading tool → refused" | 5-6 | P2 | Touches a gate. Every change needs an injection test (`docs/GATE_EVIDENCE.toml`). The self-approval path must not leak into agent, promotion or automation approvals, which keep proposer≠approver | **D2 (new tier)**; ADR recording update (b) |
| **P5-T Sandboxed terminal** | Isolated container, superadmin + 2FA, recorded sessions, kill switch, off by default; presence L0 only | New service + Operations control; ADR superseding §A26 | 6-10 | ADR | Container escape; secrets leak into the image; a presence path to it. Test that no AgentSpec or tool reaches it | D9 |
| **P6 First L2 actions** | 1-2 non-financial, reversible tools (e.g. pause/resume a price alert; create a review task) implemented as department actions with compensating actions; outcome-unknown reconciliation | `ai/departments/notification_ops.py` + `GovernedActionRunner` adoption as the multi-step path | 3-4 | P5 | "Reversible" claimed but not tested: require a compensate test | D2, D3 |
| **P7 World** | Department rooms, resident agents (registered only), walk-to-room summon | Third presence layout; reads departments, tasks and the ledger only | 5-8 | P0-P3 | Fake liveness; frame budget (see `PresenceCore` cache notes) | D1 |
| **P8 Unification follow-ups** | Credentials adopted by the presence and chat agents; A2A only between registered agents; readiness vocabularies unified into one per-page state | `ai/agent/credentials.py` key provisioning (`AGENT_CREDENTIAL_SIGNING_KEY`, no default) | 3-5 | P2 | Key management in deployment | D8 |

The critical path is **P0 → P1 → P3**. Summon is useful on its own. **P5 gates everything in L2.**

---

## 8. What the presence must NEVER do, and how code enforces it

Every row should get a test that **injects the forbidden request and watches it be refused**. Per
`hopefx-dead-controls`, a control that has never refused anything proves nothing.

| Never | Existing enforcement [READ] | Added by this design |
|---|---|---|
| Place, modify or cancel orders, paper or live | `markets_execution.place_order` and `cancel_order` are `LIVE_TRADING` and unimplemented (MEASURED); the registry refuses live tools when `live_mode=False` (`core/ai_tool_permissions.py:545-546`); AI Core builds the bus with `live_mode=False` (`ai_core_actions.py:310`); `run_loop` admits READ_ONLY only (`ai/agent/loop.py:149`); `ai/automation/plan.py:52` refuses order/trade/broker/execution/withdraw/transfer/kill-switch/risk/position words | The presence AgentSpec tier is READ_ONLY (P2) and at most `state_change` later. The tier ceiling refuses anything above (`registry.py:225-227`). The manifest schema test refuses `markets_execution.*` |
| Loosen risk limits, kill switch, staleness or drift gates | No risk-limit write tool exists; the CLAUDE.md rule; `risk_compliance.block_deploy` is irreversible and unimplemented | Manifest `forbidden` rows; a vocabulary test refusing `risk_limit\|kill_switch\|stale\|drift\|leverage` in any `submit.tool` |
| Read or write secrets | Vault floor (`ai/vault/`); `app_surface` carries no request bodies (`app_surface.py:35-40`); memory and chat secret scanner | Manifest field-name secret scan; the presence never receives env or config values |
| Change roles, permissions or approvals | `ai/improvement` refuses permission/policy/approval proposals; bus `_RESERVED_CONTEXT_KEYS` (`bus.py:145-147, 262-271`); AgentSpec separation of duties (`registry.py:241-242`) | `issue_approval` refuses approver == requester (P5); the presence can never be the approver principal |
| Offensive security, or scanning hosts it was not authorised to scan | `security/authorized_scan/` needs scope, two-person approval, kill switch, and `require_superadmin_2fa` (CLAUDE.md) | No presence tool reaches `/api/superadmin/scans`; "scan" maps only to the camera surface; a test asserts that |
| Turn on the camera without consent | Hands and camera are opt-in and off by default (`PresenceStage.tsx:609-619`); facial expression needs explicit consent (`ai/perception/contract.py`); perception registry empty | A summon phrase can only *offer* the camera surface; the operator must press enable |
| Fetch arbitrary URLs or browse | Media intents allow only https or an app path, with no credentials (`intent.ts:121-155`); automation browser steps are https and allowlist-only, and an empty allowlist means none (`plan.py:22-23, 116-119`); hosted egress stays blocked until a superadmin saves the policy (§A22) | No browser handler is registered (keep it so); the presence AgentSpec has no fetch tool |
| Run shell or arbitrary code, or start or drive the terminal | Admin jobs are fixed argv (`api/admin_jobs.py`); `draft_improvement` writes a draft only (ADR 0022). §A26's "no terminal" is superseded by owner update (c), but only for a human superadmin | No presence tool reaches admin jobs or the terminal; the terminal accepts human session tokens only; a test asserts that no AgentSpec lists a `terminal.*` tool (§5.9) |
| Self-approve a financial or live-trading action, or self-approve as a non-owner | Nothing yet: the bus has no approver field (gap below) | P5: self-approval only for the owner role, `STATE_CHANGE` tier, fresh 2FA step-up, `self_approved=true`, weekly review; refused for every other tier |
| Act as an unregistered or unapproved agent | `resolve_for_execution` refuses unapproved agents (`registry.py:272`); credentials refuse impersonation, expiry and revocation (`credentials.py:261-278`) | P2: every presence call carries `agent_id`; P8: credentials |
| Report success it did not observe | Bus audits before dispatch, and a durable-audit outage refuses (`bus.py:320-325, 388`) | `outcome_unknown` state; success only from the handler's returned result plus a reconciling read |
| Re-use an approval | `consume_approval` is single-use and atomic, with mandatory `expires_at` (`ai_tool_permissions.py:107-121, 427`; `bus.py:296-317`) | Expired or consumed approvals are shown as such, never retried silently |

**Gap found while writing this table** [READ; needs a failing test]: the "different human" property
is not enforced on the ToolBus path. Three facts:

1. `ApprovalRef` has no approver field.
2. `issue_approval` has no production caller.
3. `bus.py:279` hands the requester to the invariants as `approved_by`.

Until P5 lands, **no L2 action may be enabled**. This is the single most important constraint in
this document.

---

## 9. Owner decisions

| # | Decision | Recommended default (OWNER_DIRECTIVES 11) |
|---|---|---|
| **D1** | Where does the world (3D department rooms) live, given that directive 1 retired the `/ai` spatial hub? | Inside AI Core › Presence as a third layout, behind flow-prototype approval |
| **D2** | Add a non-financial mutating tier to `ToolRisk` (e.g. `STATE_CHANGE`, ranked between READ_ONLY and PAPER_TRADING), or keep overloading `PAPER_TRADING` for proposals (`propose_fix`, `propose_derisk`)? | Add `STATE_CHANGE` through an ADR. Overloading the paper-trading tier makes "non-financial" impossible to state in code |
| **D3** | Partly decided by update (b): the owner may self-approve. Open: for **non-owner** users' own reversible data, is it L2a (another human) or L1-only? Also: does "owner" mean exactly the superadmin role, and who runs the weekly review of `self_approved` actions (a second person, or the owner reviewing themselves)? | Non-owners: L1-only for personal data. The weekly review is read by someone other than the owner where one exists |
| **D9** | Terminal (update c): network allowlist, image contents, retention of recorded sessions, and who may read recordings | Empty allowlist; no scanners in the image; 90-day retention; superadmin-only reading |
| **D10** | Record updates (a) to (c) in writing (OWNER_DIRECTIVES and an ADR) before implementation, as directive 2 requires | Yes, before P5 |
| **D4** | Who approves the `hopefx.presence` AgentSpec: a named human, or a service principal like the chat spec's `platform:agent-governance`? | A named human. Startup auto-approval by a service principal is approval by code |
| **D5** | May a model answer navigate, or only suggest? | Suggest with one click; local `readSummon` navigates directly |
| **D6** | May the presence prefill an order ticket (L1 on `/trade`), even paper-only? | No (L0 only on trading pages) |
| **D7** | Canonical targets for duplicates (`/trade`, `/trading-terminal`, `/terminal`) | Ask the user which one until directive 9 resolves the duplicates |
| **D8** | Provision `AGENT_CREDENTIAL_SIGNING_KEY` and adopt credentials/A2A, or defer? | Defer until P2 and P5 are proven |
| **WP-10** | Presence for non-superadmins (still open per AI_UNIFICATION_AUDIT) | Superadmin-only until P3 readiness makes plan and role gating visible |

---

## 10. Caveats and what was not verified

- Python ran on 3.13.18 without `aiohttp`. `coverage()` logged import fallbacks for the risk
  orchestrator. Ten hub capability rows are unmeasured here (`backlog_report` §1).
- The matrix finds static imports only. HTTP-mediated, `app_state`-hook and dynamic edges were
  checked by hand only where named.
- Exact `CHAT_TOOLS` action names used in the sample manifests are [UNVERIFIED].
- The `outcome_unknown` behaviour of current routes was not exercised.
- No browser run was made. The presence behaviour cited relies on AI_PRESENCE_ACTUAL (2026-11-09
  Chromium evidence) plus source reading.
- The ToolBus "different human" gap is from reading. Write the failing test before acting on it:
  issue an approval as requester A, then invoke as A; it should be refused once P5 lands, and today
  the expectation is that nothing checks it.
