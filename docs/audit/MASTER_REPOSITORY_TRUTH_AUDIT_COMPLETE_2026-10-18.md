# HOPEFX Master Repository Truth Audit — Complete Canonical Edition

**Date:** 2026-10-18  
**Document status:** Canonical planning and engineering handover document  
**Repository:** `HACKLOVE340/HOPEFX-AI-TRADING`  
**Primary checkout audited:** `main` at `83e76bb73` (`Document guarded ML retraining result`)  
**Scope:** Complete product, repository, branch, reference, architecture, visual, AI, trading, ML/RL, security, RBAC, and execution audit

> **Important correction from earlier documents:** The **AI Hub is Super Admin-only**. Traders and ordinary users must not see, enter, or use the AI Hub. The AI Hub is the Super Admin AI control plane and institutional operations room. Traders and users receive separate, role-appropriate AI capabilities inside Trader Workspaces and user-facing product surfaces. Any earlier wording describing AI Hub as the universal primary interface must be interpreted and corrected according to this document.

---

## Table of contents

1. Executive truth
2. Owner requirements translated into engineering requirements
3. Canonical product separation
4. Role and access model
5. What each role can see and operate
6. Repository and branch truth
7. Reference repositories and how to use them
8. What was inspected in each reference
9. Current product truth
10. AI experience truth review
11. Corrected information architecture
12. Trader/user workspaces
13. Super Admin AI Hub
14. Quant Lab architecture
15. Bops-style AI operating model
16. Task, run, event, evidence, and approval contracts
17. Trading lifecycle
18. ML/RL/model lifecycle
19. Execution-kit and private-runtime provenance
20. Read-only elimination and executable surfaces
21. Humanoid presence and breathing scientific interface
22. Intelligence benchmark
23. Security, safety, governance, and regulations
24. Data, provenance, and truthfulness
25. Frontend and interaction requirements
26. Backend and service requirements
27. Branch integration and merge strategy
28. Verification and acceptance gates
29. Phased delivery plan
30. Engineering session handover
31. Exact prompt for the next AI session
32. Appendix A: preserved former AI truth review
33. Appendix B: preserved reference repository inspection
34. Appendix C: preserved institutional redesign research
35. Appendix D: preserved Quant Lab/RBAC architecture
36. Appendix E: preserved branch-aware audit

---

# 1. Executive truth

HOPEFX is not a small AI dashboard. It is a large trading and intelligence platform containing multiple product clients, trading and research lifecycles, AI/ML/RL infrastructure, operations, risk, account, community, billing, mobile, and Super Admin capabilities.

The central problem is not the absence of code. The central problem is that the product experience is fragmented across:

- several generations of frontend pages;
- several AI routes and terminology systems;
- multiple runtime and execution paths;
- different branch lines with materially different maturity;
- backend capabilities that are not composed into an end-to-end workflow;
- visual AI concepts that are not always connected to authoritative events;
- trader-facing and Super Admin capabilities that are not separated clearly enough;
- documentation that describes capabilities without always declaring branch, commit, runtime, proof, and operational status.

The current `main` experience can appear polished while still feeling basic because it presents many AI-labelled destinations rather than one role-specific operating model.

The intended final product is two related but separate systems:

```text
TRADER / USER PRODUCT
  Trader Terminal
    ├─ Market Intelligence
    ├─ Portfolio & Execution
    ├─ Quant Lab
    ├─ Post-Trade Learning
    └─ Contextual Trader Copilot

SUPER ADMIN PRODUCT
  Super Admin AI Hub / Control Plane
    ├─ Platform Situation Room
    ├─ AI and Model Governance
    ├─ Risk and Trading Interventions
    ├─ Users, Roles, Entitlements, KYC
    ├─ Data and Provider Operations
    ├─ Devices and Infrastructure
    ├─ Incidents, Recovery, and Audit
    └─ Governed Super Admin AI Operations

SHARED FOUNDATIONS
  Identity, policy, task/run/event model, evidence, approvals,
  execution-kit identity, audit, notifications, and safe tool runtime
```

The AI Hub is not a public or trader-facing AI page. It is a privileged control plane. Traders can use AI, but they use Trader AI inside their permitted workspaces. Ordinary users can use only the user-level AI features explicitly granted to their account and plan.

The correct goal is:

> Every visible capability must either perform a real, bounded operation; open a real operational record with its next action; create a governed draft; or clearly state that it is evidence-only, simulated, unavailable, or prototype. No fake button, dead façade, unsupported live indicator, or decorative intelligence claim should remain.

That requirement does not mean removing safety boundaries. Live orders, model promotion, risk changes, user/role changes, production configuration, infrastructure operations, and destructive actions remain permissioned, step-up authenticated, approval-gated, idempotent, reconciled, and audited.

---

# 2. Owner requirements translated into engineering requirements

## 2.1 “The design is too basic”

This means the product must move away from:

- write-up-heavy pages;
- repeated generic cards;
- static panels with no consequence;
- AI pages that only explain capabilities;
- isolated routes that force the operator to synthesize the story;
- decorative hologram/orb elements without event-backed state;
- generic enterprise dashboards that do not communicate identity, agency, memory, or operating context.

The replacement is a dense, premium, institutional workspace built around:

- role-specific operating contexts;
- real records and lifecycle state;
- charts, timelines, event streams, evidence, and controls;
- compact drawers and split views rather than long essays;
- a humanoid AI presence tied to real system state;
- scientific visual layers for uncertainty, model disagreement, data quality, risk, and execution;
- explicit next actions;
- meaningful degraded and blocked states.

## 2.2 “I do not want read-only”

The requirement is interpreted as: do not ship dead screens that merely display information without a meaningful operational continuation.

Every surface must be classified as one of:

1. **Operative:** performs a real authorized mutation or job.
2. **Governed draft:** prepares a real operation pending approval.
3. **Evidence:** exposes authoritative state and offers investigation, comparison, export, task creation, or an appropriate next step.
4. **Simulation/shadow:** runs a real bounded simulation and records its result.
5. **Unavailable:** explains the dependency failure and provides recovery/configuration/request-access actions.
6. **Prototype:** visibly labelled and not allowed to impersonate production truth.

Evidence, history, telemetry, and audit will necessarily have non-mutating aspects. They are not “dead read-only” if they connect to source, scope, freshness, related records, investigation, and action workflows.

## 2.3 “Everything must work 100%”

No honest engineering document can claim that every branch, provider, broker, model, and external integration works in every environment without verification. The required standard is stronger and more useful:

- every claimed capability has a named source and owner;
- every route has a known runtime dependency;
- every operation has an explicit status;
- every missing dependency produces an honest state;
- every consequential mutation has a verified path;
- every deployment target has environment-specific acceptance evidence;
- every branch-only capability is labelled branch-only until merged and reverified;
- every model or strategy claim is tied to run evidence rather than UI presence.

---

# 3. Canonical product separation

## 3.1 Super Admin AI Hub: privileged only

**Audience:** Super Admins and explicitly entitled platform operators.  
**Visibility:** Must not appear in trader/user navigation, route discovery, command palette, or generic AI suggestions.  
**Authorization:** Server-side RBAC plus ABAC/tenant/desk scope, step-up authentication for sensitive actions, approval/quorum where required.  
**Purpose:** Operate and govern the platform, AI runtime, models, providers, risk controls, users, infrastructure, and incidents.

The Super Admin AI Hub should be a control plane, not a public AI showcase. It can use a humanoid head and a breathing scientific scene, but every visual state must correspond to platform operations, governance, evidence, or a privileged task.

## 3.2 Trader AI: contextual and workspace-bound

**Audience:** Traders, research users, portfolio users, and other entitled customer roles.  
**Visibility:** Inside Trader Terminal, Market Intelligence, Portfolio & Execution, Quant Lab, and Post-Trade Learning.  
**Purpose:** Help the user understand permitted markets and portfolios, perform research, run scenarios, create alerts, prepare drafts, and operate paper workflows.

Trader AI must not expose Super Admin AI Hub concepts such as:

- other users and roles;
- global provider secrets;
- platform-wide incidents;
- global policy editing;
- model deployment controls;
- execution-kit trust roots;
- infrastructure/device administration;
- cross-tenant data;
- privileged internal prompts or tools;
- unrestricted platform telemetry.

## 3.3 Ordinary user AI

**Audience:** Retail, community, academy, subscription, or non-trader users depending on product entitlement.  
**Visibility:** Only in approved user-facing surfaces.  
**Purpose:** Education, market explanation, watchlist help, permitted research, account help, and other non-privileged capabilities.

Ordinary users must not receive trader controls unless explicitly entitled. They must not see trader accounts, private positions, internal execution records, model governance, or Super Admin operations.

## 3.4 Shared runtime does not mean shared visibility

The backend can share safe infrastructure while exposing different capability registries:

```text
public/user capability registry
trader capability registry
research/quant capability registry
superadmin capability registry
internal service capability registry
```

A hidden frontend route is not access control. Authorization must be enforced at the API, tool bus, event stream, task scope, database query, and artifact layer.

---

# 4. Role and access model

## 4.1 Required roles

At minimum, the platform should distinguish:

- **Anonymous visitor** — public marketing and documentation only.
- **Basic user** — own account, education, permitted public/market information.
- **Trader** — permitted accounts, market intelligence, research, paper/live actions subject to policy.
- **Senior trader / portfolio manager** — wider desk/portfolio scope and higher approval authority where assigned.
- **Quant researcher** — research, backtest, ML/RL experiment and paper capabilities; no automatic live promotion.
- **Risk officer** — risk policy review, pre-trade decisions, risk exceptions, interventions within assigned scope.
- **Compliance / auditor** — evidence, audit, investigations, and reports; no trading mutation by default.
- **Support/operator** — support workflows and scoped operational actions; no global AI Hub unless explicitly entitled.
- **Super Admin** — privileged platform, governance, and operations access.
- **Root/emergency operator** — exceptional break-glass role with separate policy, logging, and post-event review.
- **Service agent** — non-human identity with narrow capability, scope, expiry, and attested runtime.

## 4.2 Role-based and attribute-based conditions

Permission decisions must consider:

- role;
- user identity;
- tenant/firm;
- desk;
- account;
- portfolio;
- instrument universe;
- environment (research, backtest, paper, shadow, live);
- action risk class;
- time and session state;
- step-up status;
- approval status;
- data entitlement;
- model/strategy ownership;
- emergency/kill-switch state;
- region and compliance restrictions;
- device/session trust;
- execution-kit identity.

## 4.3 RBAC matrix

| Capability | Basic user | Trader | Quant researcher | Senior trader/PM | Risk officer | Compliance/auditor | Super Admin | Service agent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Public market education | View | View | View | View | View | View | View | No |
| Own watchlist | View/edit | View/edit | View/edit | View/edit | View | View | Support | Scoped |
| Own alerts | Create/edit | Create/edit | Create/edit | Create/edit | View/review | View | Support | Scoped |
| Own portfolio | View limited | View/operate | View assigned | View/operate | View risk | View evidence | Global | Scoped |
| Account risk view | Limited | Assigned scope | Assigned scope | Desk/portfolio | Assigned/global | Evidence | Global | Scoped |
| Research task | Basic templates | Full permitted | Full | Full | Review | Evidence | Full | Scoped |
| Backtest | Limited | Permitted | Full | Full | Review | View | Full | Scoped |
| Scenario creation | Limited | Permitted | Full | Full | Review | View | Full | Scoped |
| Paper strategy | No/limited | Assigned | Assigned | Assigned | Approve/review | View | Govern | Scoped |
| Draft order | No/limited | Yes | No unless assigned | Yes | Review | View | Govern | Never alone |
| Submit live order | No | Explicit user action + gates | No by default | Explicit action + gates | Policy gate | No | Emergency/governed | Never alone |
| Cancel own order | No/limited | Explicit + policy | No by default | Explicit + policy | Review | View | Govern | Scoped |
| Change risk limits | No | No | No | No unless policy grants | Propose/approve scope | Review | Governed | No |
| Model experiment | No | View | Create/run | View/run | Review | Evidence | Govern | Scoped |
| Model promotion | No | No | Propose | Propose | Approve policy | Audit | Governed approval | No |
| Model rollback | No | No | No | No | Recommend/approve scope | Audit | Governed | No |
| User/role management | No | No | No | No | No | No | Yes, gated | No |
| Global provider management | No | No | No | No | Review | Audit | Yes, gated | No |
| AI prompt/tool policy | No | No | No | No | Review | Audit | Yes, gated | No |
| AI Hub access | **No** | **No** | **No** | **No** | **No unless separately entitled** | **No unless separately entitled** | **Yes** | Internal only |
| Platform incidents | No | Own-impact only | Assigned | Desk-impact only | Assigned/global | Evidence | Full | Scoped |
| Infrastructure/device controls | No | No | No | No | No | Evidence | Governed | Scoped |
| Audit log | Own actions | Own/assigned | Own/assigned | Desk scope | Assigned/global | Full read/export | Full | Own events |

The table is a policy baseline, not a replacement for server-side enforcement.

## 4.4 AI Hub denial behavior

When a non-Super Admin attempts to access AI Hub:

- do not redirect silently to an unrelated route;
- do not render a partial shell;
- do not disclose the existence of privileged panels or counts;
- return a clear authorization result appropriate to the product policy;
- offer the correct trader/user AI surface if one exists;
- record the denied attempt according to security policy;
- ensure WebSocket/event subscriptions are denied as well as HTTP routes.

---

# 5. What each role can see and operate

## 5.1 Trader/user navigation

The trader/user shell should expose only relevant product workspaces:

```text
Trader Terminal
  ├─ Market Intelligence
  ├─ Portfolio & Execution
  ├─ Quant Lab
  ├─ Alerts and Watchlists
  ├─ Post-Trade Learning
  ├─ Education/Community (where entitled)
  └─ Trader Copilot
```

The trader shell must not include an “AI Hub” item. If the trader needs AI, it appears contextually inside the workspace as Trader Copilot.

## 5.2 Super Admin navigation

The Super Admin shell may expose:

```text
Super Admin AI Hub
  ├─ Situation Room
  ├─ Platform Operations
  ├─ AI/Model Governance
  ├─ Risk and Trading Interventions
  ├─ Users, Roles, Entitlements, KYC
  ├─ Data Providers and Integrations
  ├─ Devices and Infrastructure
  ├─ Incidents and Recovery
  ├─ Audit and Investigations
  ├─ Execution Kits and Runtime Attestation
  └─ Settings and Policy
```

This is a privileged control plane and must have its own session context, entitlement banner, audit indicator, and step-up behavior.

---

# 6. Repository and branch truth

## 6.1 Repository areas identified

The repository includes or references:

- `frontend/` — canonical web application candidate;
- `dashboard/` — legacy/secondary dashboard client;
- `mobile-app/` — mobile client;
- `api/` — FastAPI routes and domain endpoints;
- `core/` — registries, event bus, health, middleware, idempotency, routing, and startup;
- `ai/` — agent runtime, assistant, hub, jobs, memory, capabilities, departments, tools, spatial, media, telemetry, policy, and gateway components;
- `risk/` — risk and pre-trade controls;
- trading/OMS/broker/data services;
- ML/RL, online learner, model and experiment structures;
- migrations and stores;
- deployment and Kubernetes/Docker configuration;
- tests, audit instruments, browser verification, and design evidence;
- extensive `docs/` and `docs/ai/` specifications.

## 6.2 Active branch truth

The fetched branch lines materially change the product story:

| Branch | Main contribution | Status |
|---|---|---|
| `origin/arena/340fc2bc-hopefx-ai-trading` | workspaces, operational boards, drill-throughs, AI Hub actions, bounded runner, execution kits, voice/gold head, browser evidence, full product census | candidate major product line, not in `main` |
| `origin/arena/ba94b376-hopefx-ai-trading` | attested private runtime, trade blotter, pre-trade limits, step-up/2FA, devices, geospatial, incidents, evidence, theme/accessibility hardening | candidate control-plane line, not in `main` |
| `origin/codex/scale-concurrency-20261013` | concurrency, ownership, liveness, cancellation, serialized support behavior | candidate reliability line, not in `main` |
| `origin/feature/kit-console-identity` | execution-kit digest identity | candidate execution-integrity line, not in `main` |
| `origin/feature/kit-manifest-api` | manifest API and pinned synthetic kit bridge | candidate provenance line, not in `main` |
| `origin/gh-pages` | documentation publication | docs artifact |

## 6.3 Branch integration rule

Do not ask a future AI to “merge everything” blindly. The correct process is:

1. inventory branch commits by capability;
2. identify conflicting architecture and duplicate implementations;
3. select authoritative contracts;
4. merge in bounded capability groups;
5. run migrations and dependency checks;
6. run backend, frontend, browser, security, and deployment verification;
7. update the capability ledger with branch/commit/test evidence;
8. deploy only after environment-specific acceptance.

---

# 7. Reference repositories and how to use them

The repository’s reference policy and documents identify the following sources. They are architectural and implementation references, not automatically approved dependencies.

## 7.1 APEX-UI

**Role:** spatial AI command-center and presence reference.

Use it for:

- state-driven spatial presence;
- consultants/doers/tools roster;
- listening, processing, reasoning, and speaking states;
- compact mode showing only consulted specialists;
- cockpit/overview dialog patterns;
- Escape and focus return;
- WebGL error boundary;
- reduced-motion and non-WebGL fallbacks;
- separation of narrative/internal navigation from external links.

Do not copy decorative 3D as evidence of intelligence. HOPEFX’s orb, humanoid head, reasoning web, and shader field must be fed by actual task and system events.

## 7.2 Bops

**Role:** AI operating model and governed task execution reference.

Use it for:

- chief-of-staff plus specialist departments;
- durable task threads;
- ownership and handoff;
- cloud/local execution context distinctions;
- approval for external actions;
- cancellation, resumption, and blockers;
- durable categorized memory;
- scheduled work versus condition monitoring;
- user-visible running/waiting/finished/failed states.

This is the strongest reference for making AI operational rather than conversational.

## 7.3 REA and rea-tool

**Role:** evidence-driven inspection and verification reference.

Use it for:

- observed behavior versus assumption;
- fixtures, logs, decoded artifacts, and explicit verification boundaries;
- provenance and limitations;
- “not verified,” “incomplete,” “unavailable,” and “parity not established” states;
- evidence records that link to raw data, run IDs, logs, charts, and artifacts.

REA does not replace the engineering repair/test loop. It is not a reason to claim autonomous repair without review.

## 7.4 browser/runtime inspection reference

Use browser and runtime inspection patterns to verify actual reachability, permissions, layout, lifecycle, error states, and operation completion. A component existing in source is not proof that a user can reach or operate it.

## 7.5 NautilusTrader

**Role:** deterministic execution, backtest, replay, lifecycle, canonicalization, and divergence reference.

Use it for:

- explicit engine construction;
- venues/instruments/data registration;
- event-driven lifecycle;
- run metadata;
- reset/disposal;
- canonical results;
- identity normalization;
- digest and first-divergence comparison;
- deliberate separation of live and backtest environments.

## 7.6 OpenTerminal

**Role:** provider-backed research/workspace reference.

Use it for:

- reusable widgets;
- provider boundaries;
- caching;
- portfolio-aware context;
- authenticated data access;
- composing research around the operator’s question.

## 7.7 ManimGX

**Role:** explanatory visual artifact reference.

Use it for:

- timeline explanations;
- scenario comparisons;
- feature/indicator contributions;
- dependency and causal diagrams where justified;
- incident/post-mortem playback.

Every visual explanation must have a textual/data equivalent and cannot replace exact values or provenance.

## 7.8 Trading stack references

The repository also lists:

- TradingView Lightweight Charts;
- Strata Pro Crypto UI;
- Open Exchange Trading UI;
- Wick trading web components;
- CCXT;
- NautilusTrader;
- QuantConnect LEAN;
- Freqtrade/FreqAI;
- Jesse;
- Hummingbot/Hummingbot MCP;
- vn.py;
- OpenBB/OpenBB agent/MCP support.

These references are not current dependencies by default. Any order-capable component must remain behind HOPEFX risk management, kill switch, authorization, and reconciliation.

## 7.9 Reference integration rules

- Pin exact commits/tags before making implementation claims.
- Preserve licence and attribution requirements.
- Extract patterns, not unrelated systems.
- Keep reference code isolated until its security, performance, and ownership implications are known.
- Never introduce a reference tool path that bypasses risk, approval, kill switch, or audit.
- Record which reference informed each implemented capability.

---

# 8. What was inspected in the references

The earlier inspection found the following concrete lessons.

## APEX lessons

- Trace activity should come from backend events rather than animation timers.
- Compact mode should show only specialists actually used.
- A specialist node should open a real cockpit with status, capability boundary, close behavior, Escape handling, and focus return.
- WebGL failure must not blank the app.
- Reduced motion and non-WebGL survival are product requirements.

## Bops lessons

- A user request becomes a durable task thread.
- Follow-up messages continue a task rather than creating unrelated chat turns.
- Work can be handed to specialists.
- Tasks can be stopped, resumed, or moved between execution contexts.
- External actions require approval unless policy explicitly allows them.
- Memory is categorized; transient events are not automatically user memory.
- A task can wait on login, connected app, data, or user input.

## REA lessons

- Assertions must be tied to evidence.
- The system must identify what was observed, inferred, simulated, proposed, and unverified.
- Research conclusions must not share the same visual certainty as live execution facts.

## Nautilus lessons

- Backtests and simulations need run identity and canonical result documents.
- Reruns should reveal first meaningful divergence.
- Live/paper/backtest components need deliberate parity review.

## OpenTerminal lessons

- Research should be composed around the current question.
- Data sources, cache freshness, portfolio context, and authentication matter.

## ManimGX lessons

- Visual explanation is valuable when linked to evidence.
- Animation must not make weak evidence appear authoritative.

---

# 9. Current product truth

## 9.1 Current AI route problem

The current product exposes or references a catalogue of AI-related routes, including AI Assistant, AI Chart Bot, AI Chart Dashboard, Nuclear AI, Strategy Builder, AI Intelligence, AI Strategy, Pattern Detector, AI Core, Bot Operations, ML Dashboard, Research, Observability, Auto-Heal, AI Hologram, Vision Scanner, Visualizations, Agents & Teams, Strategy Lab, Risk & Governance, and Replay & Backtest.

The problem is not that these capabilities exist. The problem is that they are perceived as sibling destinations without a clear role-specific hierarchy.

## 9.2 Correct diagnosis

The AI Hub should not be the universal replacement for these routes because traders and users must not access it. Instead:

- the **Super Admin AI Hub** consolidates privileged platform and AI governance operations;
- **Trader Terminal workspaces** consolidate trader-facing intelligence and execution;
- **Quant Lab** consolidates research, backtests, model evaluation, scenarios, and paper promotion;
- **Trader Copilot** provides contextual AI inside those workspaces;
- ordinary users receive only their permitted user-level assistant features.

## 9.3 AI Assistant

The existing assistant has useful foundations: conversation, suggestions, model-route attribution, image support, page context, and platform knowledge. It feels ordinary because it behaves like a standard chat route.

Trader version: contextual copilot inside the active trader workspace.  
Super Admin version: task-and-operation copilot inside AI Hub.  
Neither version should be a disconnected text-only page.

## 9.4 AI Intelligence / Command Center

The current command-center ideas include model health, signals, agents, strategy, futures/markets, risk/governance, approvals, replay/backtest, operations, and visual surfaces. These are good building blocks but need role separation:

- trader-visible components move into Market Intelligence, Portfolio & Execution, and Quant Lab;
- privileged components remain inside Super Admin AI Hub;
- a trader must not see global operations, global model governance, or platform incidents.

## 9.5 AI Core

AI Core is primarily infrastructure and governance: model routing, calls, budget, provider health, evidence, and governance. It should not be presented as the public identity of the AI.

For Super Admin, AI Core may be a subsystem inside AI Hub. For traders, only safe model/evidence status relevant to their own task should be exposed.

## 9.6 AI charts and visual surfaces

Charts are useful but must move from isolated panels to narrative, evidence-linked workspaces. A trader should be able to go from:

```text
instrument/theme → market context → model disagreement → scenario → paper/draft action → risk result
```

A Super Admin should be able to go from:

```text
platform observation → evidence → affected service/model/provider → incident/task → governed remediation
```

---

# 10. AI experience truth review

The former review correctly identified that the product currently behaves more like a professional trading platform with an AI/control-plane layer than an AI operating system. That diagnosis remains valid after correcting access boundaries.

The corrected interpretation is:

- **Super Admin AI Hub** is the privileged AI operating system/control plane.
- **Trader AI** is a contextual intelligence layer inside trader workspaces.
- **User AI** is a limited product capability layer.

The earlier concerns remain:

- visual quality alone does not create intelligence;
- a presence tab does not make the product presence-led;
- a hologram or orb is a presentation layer until it reflects real events;
- a workspace selector is not adaptive intelligence;
- a chat page is not a durable task system;
- model health, spend, and provider tabs do not constitute an AI operating model;
- the system needs daily/situation briefs appropriate to each role.

## 10.1 Super Admin situation brief

AI Hub should open with:

- what changed across platform, risk, data, models, users, and incidents;
- why each change matters;
- what evidence supports it;
- what the AI is doing;
- which specialist departments are involved;
- what is unknown or conflicting;
- what requires Super Admin approval;
- what will happen if no action is taken;
- which safe next actions are available.

## 10.2 Trader situation brief

The trader should not see the Super Admin situation room. Their workspace brief should be scoped to:

- their account/portfolio/desk;
- permitted instruments;
- market regime and data freshness;
- relevant alerts and positions;
- model/signal status for their strategies;
- open research tasks;
- pending draft actions or approvals available to them;
- post-trade learning items.

## 10.3 Ordinary user brief

A basic user receives only permitted educational, market, watchlist, account, or support context. No privileged task, model, account, or platform data should leak through the AI layer.

---

# 11. Corrected information architecture

## 11.1 Trader Terminal

### Market Intelligence

Consolidates Market, Watchlists, Alerts, Calendar, News, Signals, chart context, and trader-facing AI explanations.

### Portfolio & Execution

Consolidates Overview, Portfolio, Positions, Orders, P&L, Risk, Trade Blotter, Execution Monitor, and post-trade lifecycle.

### Quant Lab

Consolidates Research, Backtest, Walk-Forward, Strategy Builder, ML/RL experiments, Model Comparison, Scenario Analysis, and Paper Promotion.

### Post-Trade Learning

Compares thesis, forecast, signal, order intent, actual execution, slippage, fill, P&L, and outcome.

### Trader Copilot

A contextual task rail/drawer, not a separate AI Hub. It sees only permitted workspace context and tools.

## 11.2 Super Admin AI Hub

### Situation Room

Platform-level situation model, alerts, unknowns, cross-service evidence, and approved next actions.

### Platform Operations

Health, liveness, readiness, dependencies, deployments, queues, runtime, capacity, and operational records.

### AI and Model Governance

Providers, prompts, tools, policies, model registry, model lineage, ML/RL evaluation, drift, promotion, rollback, and kill controls.

### Risk and Trading Interventions

Global/desk/account policy, kill switch, pre-trade limits, interventions, reconciliation, and emergency operations.

### Users and Entitlements

Identity, roles, account scope, KYC, permissions, API keys, approval chains, subscriptions, and support.

### Data and Integrations

Providers, schemas, freshness, lineage, conflicts, broker/data connectivity, and credential state without exposing secrets.

### Devices and Infrastructure

Authorized devices, geospatial status, runtime attestation, deployment identity, and scoped commands.

### Incidents and Recovery

Detection, triage, containment, communication, remediation, recovery, verification, and post-incident review.

### Audit and Investigations

Immutable records, evidence packages, access reviews, policy decisions, and investigation workspaces.

---

# 12. Trader/user workspaces

The trader product should be dense and operational without exposing Super Admin AI Hub.

## 12.1 Market Intelligence layout

```text
┌ Global search / instrument / theme / account scope / data health ┐
├ Market context + session + freshness + trader AI state           ┤
├ Main chart / cross-asset map / regime / event markers            ┤
├ Signals | forecasts | features | macro/news | data quality       ┤
├ Watchlist | alerts | related instruments | scenarios              ┤
└ Contextual Copilot task rail / evidence / next action             ┘
```

## 12.2 Portfolio & Execution layout

```text
┌ Account / portfolio / environment / risk state / permissions      ┐
├ Exposure | margin | P&L | drawdown | concentration | alerts       ┤
├ Positions and orders with lifecycle state                         ┤
├ Blotter / fills / broker acknowledgement / reconciliation          ┤
├ Order ticket / pre-trade checks / explicit confirmation             ┤
└ Trader Copilot / evidence / draft action / audit                   ┘
```

## 12.3 Trader AI allowed operations

Trader AI may, within entitlement:

- inspect permitted data;
- explain market, account, position, order, signal, and model state;
- create alerts and watchlist changes;
- create and run backtests/scenarios;
- compare models and runs;
- prepare a trade thesis or journal;
- prepare a draft order;
- run paper/shadow workflows;
- request approval;
- explain blocked actions;
- cancel/resume the trader’s own cancellable research tasks.

Trader AI must not silently submit, resize, cancel other users’ orders, change global risk, promote models, or bypass gates.

---

# 13. Super Admin AI Hub

## 13.1 AI Hub identity

The AI Hub is the Super Admin’s intelligent control plane. It should feel like a living operations room because it is monitoring and coordinating real platform state.

It should show:

- platform situation;
- model/provider/runtime state;
- task and agent ownership;
- incidents and risk gates;
- pending approvals;
- execution-kit identity;
- data freshness and conflicts;
- user/role/access anomalies;
- safe next actions;
- evidence and audit trail.

## 13.2 Super Admin AI allowed operations

Only within explicit scope and policy, Super Admin AI may:

- inspect platform health and dependencies;
- correlate incidents and evidence;
- create incidents and assign remediation tasks;
- prepare configuration and policy diffs;
- run bounded diagnostics;
- inspect model, prompt, tool, provider, and execution-kit provenance;
- prepare model promotion/rollback packages;
- review risk interventions;
- operate devices/infrastructure through scoped, approved commands;
- initiate recovery procedures that require the correct approval;
- create audit/evidence packages.

It must not:

- approve its own proposal;
- silently alter roles, risk policies, production models, prompts, tools, integrations, or infrastructure;
- expose secrets;
- bypass the kill switch, emergency stop, or reconciliation state;
- claim a repair was complete without post-change verification.

## 13.3 AI Hub departments

Recommended departments:

- Platform Operations;
- Trading Operations;
- Risk and Compliance;
- Model Intelligence;
- Data Quality;
- Security and Identity;
- Incident Response;
- Research/Investigation;
- User and Entitlement Operations;
- Runtime/Execution Kit Operations.

Each department needs role, scope, tools, task ownership, evidence contract, and escalation path.

---

# 14. Quant Lab architecture

Quant Lab is a trader/research workspace, not Super Admin AI Hub. Super Admin may have a governance view of Quant Lab, but traders and entitled researchers use the trader-side workspace.

It consolidates:

- research questions;
- backtests;
- walk-forward analysis;
- model evaluation;
- feature and data lineage;
- scenario analysis;
- ML/RL experiments;
- paper/shadow promotion;
- run comparison;
- artifacts and reproducibility.

## 14.1 Quant Lab component layout

```text
┌ HOPEFX | Workspace: Quant Lab | Search | Environment | Alerts      ┐
├ Scope | instrument basket | freshness | model/version | AI state  ┤
├ New research | open run | compare | scenario | promote | export  ┤
├ Main analysis canvas                         Right context rail  ┤
│ charts / scenario / signals / features        Trader Copilot      │
│ risk / trades / portfolio impact              Bops task thread    │
├ Run inspector: lineage | params | approvals | artifacts           ┤
└ Event timeline: request → plan → run → result → review → promote  ┘
```

## 14.2 Run identity

Every run requires:

- task ID and run ID;
- research question and normalized intent;
- owner and specialists;
- strategy/model/policy version;
- data snapshot and feature version;
- time range;
- environment;
- parameters and costs;
- risk configuration;
- execution assumptions;
- status and timestamps;
- artifacts;
- approvals;
- promotion history;
- audit events;
- execution-kit identity where applicable.

## 14.3 Quant Lab interaction flow

1. User chooses New Research.
2. Intake captures question, instruments, timeframe, scope, and output.
3. AI normalizes intent.
4. User confirms or edits the interpretation.
5. Task and run IDs are created.
6. Plan shows tools, data, outputs, risk, and blockers.
7. Data sources and freshness are displayed.
8. Run manifest is created.
9. Progress streams through the task thread.
10. User can continue working, cancel where supported, or resume later.
11. Results show evidence, uncertainty, risk, costs, and divergence.
12. User can compare or create child scenarios.
13. Paper promotion is a separate governed workflow.
14. Live promotion is never an automatic continuation.

---

# 15. Bops-style AI operating model

## 15.1 Task lifecycle

```text
requested
  → interpreted
  → plan_ready
  → awaiting_approval
  → running
  → waiting_on_data / waiting_on_user / blocked
  → completed / failed / cancelled
  → resumable where permitted
```

## 15.2 Required task fields

- stable task ID;
- requesting identity;
- role and scope;
- original request;
- normalized intent;
- assigned owner/agent;
- specialist handoffs;
- plan steps;
- tools/data sources;
- policy decisions;
- approvals;
- progress events;
- blockers;
- cancellation/resume history;
- artifacts and evidence;
- final outcome;
- execution-kit identity;
- audit links.

## 15.3 Agent department contract

Every specialist must declare:

- department and role;
- permitted data scope;
- permitted tools;
- prohibited tools;
- expected inputs/outputs;
- confidence/uncertainty fields;
- evidence requirements;
- handoff format;
- timeout and retry behavior;
- escalation owner;
- cancellation behavior.

## 15.4 Task ownership

A task may be:

- owned by a user;
- owned by a trader or researcher;
- owned by a Super Admin operator;
- owned by a service agent within a narrow scope;
- waiting on a provider, user, approval, or runtime.

Cross-operator cancellation and cross-tenant visibility must be blocked.

---

# 16. Task, run, event, evidence, and approval contracts

## 16.1 Event types

At minimum:

```text
request_received
intent_normalized
plan_created
agent_assigned
tool_started
tool_completed
evidence_added
warning_raised
approval_required
approval_granted
approval_rejected
artifact_created
run_started
run_progress
run_paused
run_cancel_requested
run_cancelled
result_ready
reconciliation_started
reconciliation_completed
incident_opened
error
```

## 16.2 Evidence envelope

Every material AI conclusion should link:

- evidence ID;
- source service;
- source record;
- timestamp and freshness;
- scope;
- data window;
- model/version;
- strategy/policy version;
- run/task ID;
- digest or reproducibility identity;
- observed/inferred/proposed classification;
- limitations and conflicts.

## 16.3 Approval package

An approval package requires:

- requested action;
- actor and scope;
- affected entities;
- before/after diff;
- evidence;
- risk classification;
- expected impact;
- rollback/recovery;
- expiration;
- approver requirements;
- separation-of-duties result;
- idempotency key;
- execution-kit identity when executable.

## 16.4 Status truth

Never show a successful state based only on a request being accepted. Distinguish:

```text
requested → accepted → queued → running → partially complete → completed
                                     ↘ failed / cancelled / timed out
```

---

# 17. Trading lifecycle

The product must make the complete lifecycle visible and operational.

## 17.1 Discovery to decision

Search instrument/theme → inspect market context → compare signals/models → run scenario → review evidence → save thesis or prepare draft action.

## 17.2 Research to paper

Configure data/costs → run backtest → inspect out-of-sample/regime results → create promotion package → start paper deployment → monitor paper fills and health.

## 17.3 Paper to live

Require:

- artifact version;
- owner;
- risk limits;
- validation evidence;
- unresolved warning review;
- approval chain;
- explicit environment change;
- deployment record;
- rollback plan.

## 17.4 Pre-trade

Draft order → calculate exposure/margin → run risk checks → show warnings → obtain explicit confirmation → route → record decision context.

## 17.5 Live order

Intent → risk decision → route → acknowledgement → partial fill/fill/rejection → cancellation/replacement → broker reconciliation → portfolio impact → audit.

## 17.6 Position lifecycle

Open → monitor → alert/hedge/resize subject to policy → protect with stop/limits → close → reconcile realized outcome → post-trade learning.

## 17.7 Non-negotiable trading boundaries

- AI proposals do not equal orders.
- Charts do not constitute execution authority.
- Simulation/paper/shadow/live must be explicit.
- Kill switch remains deterministic.
- Risk gates remain active when AI/data/connectivity fail.
- Every consequential mutation is idempotent, reconciled, recoverable, and audited.

---

# 18. ML/RL/model lifecycle

ML and RL must not be reduced to a prediction card.

```text
dataset and feature definition
  → training or RL episode
  → validation and stress testing
  → experiment/run record
  → model registration
  → paper/shadow deployment
  → approval
  → live deployment
  → monitoring and drift
  → rollback or retirement
```

## 18.1 Model record

Each model/policy needs:

- owner;
- dataset version;
- feature schema;
- training window;
- target/reward definition;
- metrics;
- calibration;
- failure cases;
- risk constraints;
- deployment stage;
- age;
- last successful inference;
- drift status;
- rollback version;
- execution/runtime identity.

## 18.2 RL-specific record

Show:

- environment version;
- action space;
- reward function;
- episode metrics;
- constraint violations;
- simulator/live assumption differences;
- policy version;
- out-of-sample result;
- stress result;
- paper/shadow status;
- approval and rollback.

RL must remain sandboxed until it passes offline, walk-forward, stress, paper, and human approval gates.

## 18.3 Trader versus Super Admin model visibility

Traders see relevant confidence, horizon, timestamp, reliability, regime sensitivity, and out-of-sample status.

Super Admin sees full lineage, provider/model health, experiment details, deployment state, drift, prompt/tool policy, kill controls, and rollback.

---

# 19. Execution-kit and private-runtime provenance

The branch work adds a critical concept: a task/run must identify what executable actually performed it.

## 19.1 Required execution identity

Every executable task should record:

- source repository;
- commit SHA;
- manifest version;
- kit name/type;
- image or package digest;
- runner identity;
- private-runtime attestation state;
- permissions granted;
- data snapshot;
- model/strategy version;
- result artifact digest;
- verification status.

## 19.2 Synthetic versus attested

The system must distinguish:

- synthetic fixture runner;
- local development runner;
- test runner;
- approved paper runner;
- attested private runtime;
- production live runner.

A synthetic execution kit must never be presented as a production-attested runtime.

## 19.3 Why this matters

“Model run completed” is insufficient. The operator must know:

- which code ran;
- which data was used;
- which model/policy was loaded;
- which permissions were active;
- whether the runtime was trusted;
- whether the result is reproducible;
- whether the output is eligible for promotion.

---

# 20. Read-only elimination and executable surfaces

## 20.1 Operative surface contract

Show:

- action name;
- actor/scope;
- preconditions;
- step-up/approval requirement;
- request ID/idempotency key;
- progress/lifecycle;
- resulting record;
- audit event;
- cancel/rollback/recovery.

## 20.2 Evidence surface contract

Show:

- source;
- timestamp;
- freshness;
- owner service;
- authoritative/indicative label;
- related entity;
- open investigation;
- create task;
- compare;
- export evidence;
- request action.

## 20.3 Simulation surface contract

Show:

- simulation ID;
- environment;
- assumptions;
- generated actions/orders;
- expected effects;
- parent run;
- differences;
- explicit not-sent-to-venue state.

## 20.4 Unavailable state contract

Show:

- dependency;
- reason;
- timestamp;
- last known result if safe;
- retry;
- configure;
- request access;
- create task;
- incident link.

---

# 21. Humanoid presence and breathing scientific interface

## 21.1 Visual goal

The AI head should be humanoid and feel alive, but not as a decorative mascot. It should be the visible embodiment of a stateful operator whose states are grounded in real events.

## 21.2 Layers

```text
Layer 0 — Instrument ground
  Obsidian/navy ground, subtle grid, horizon/depth, tabular terminal feel.

Layer 1 — Live data field
  Time-series particles, vectors, regime bands, volatility, order-flow density,
  data freshness, provider health.

Layer 2 — Intelligence field
  Model ensemble nodes, features, agent task graph, evidence links,
  uncertainty contours, disagreement, abstention.

Layer 3 — Humanoid head
  Listening, parsing, researching, comparing, waiting, warning, proposing,
  approved, executing, reconciling, completed, blocked, failed.

Layer 4 — Operational overlay
  Task progress, approvals, risk gate, action preview, execution status,
  timestamps, sources, and controls.

Layer 5 — Truth/accessibility layer
  Text equivalents, reduced motion, high contrast, keyboard support,
  no-WebGL fallback, simulated/unavailable labels.
```

## 21.3 Event-backed breathing states

| Event | Visual behavior | Required textual/action equivalent |
|---|---|---|
| listening | slow inhale/exhale, gaze settles | input/microphone state |
| parsing | neural lines assemble | normalized intent |
| specialist handoff | signal branches | assigned agent |
| data loading | field flows to instrument | source/progress |
| inference | ensemble pulses | model/version/timestamp |
| conflict | layers separate/amber | evidence conflict |
| risk block | motion compresses/red | blocked reason |
| approval pending | head waits, field holds | approval package |
| execution | controlled forward flow | lifecycle status |
| partial fill | localized pulse | fill record |
| reconciliation | field aligns | reconciliation result |
| completion | orbit settles | result/artifact |
| failure | field decays/open incident path | failure/recovery |

No animation may imply intelligence without a real event. If the event stream is unavailable, show degraded/inactive state.

## 21.4 Scientific displays

Use:

- uncertainty bands;
- model disagreement and ensemble dispersion;
- feature contribution and lineage;
- regime transitions;
- evidence graphs;
- order-flow/microstructure fields;
- hazard/time-to-event alerts where valid;
- task dependency graphs;
- latency/slippage distributions;
- data freshness/missingness topology;
- drift trajectories;
- counterfactual scenarios;
- replay first-divergence markers;
- human-versus-AI decision comparison;
- confidence calibration and abstention.

Distinguish measurement, inference, hypothesis, and visual metaphor.

---

# 22. Intelligence benchmark

Do not measure intelligence by visual complexity or response length. Measure:

1. **Grounding:** identity, scope, timestamp, permissions, data state.
2. **Tool competence:** correct tool, parameters, result inspection, recovery.
3. **Long-running tasks:** ownership, progress, blockers, cancellation, resume, artifacts.
4. **Scientific reasoning:** evidence, uncertainty, leakage awareness, calibration, abstention.
5. **Operational intelligence:** real permitted actions, not only prose.
6. **Safety intelligence:** stops, asks, gates, no self-authorization.
7. **Continuity:** durable context, task history, approved memory.
8. **Multimodal presence:** text/voice/visual state with truthfulness and accessibility.
9. **Multi-agent cooperation:** handoff, disagreement, synthesis, evidence.
10. **Learning/evolution:** finding → proposal → review → approval → verified change → rollback.

Scenario suites should score successful evidence-backed outcomes, not “AI feel.”

---

# 23. Security, safety, governance, and regulations

This platform handles trading, financial data, identity, potentially sensitive personal information, and privileged operations. Engineering must follow applicable laws, regulations, contracts, broker rules, data licences, privacy requirements, and internal controls for the intended jurisdiction and operating model.

The AI must not be used to evade:

- KYC/AML obligations;
- market-abuse controls;
- suitability or appropriateness obligations;
- recordkeeping;
- privacy and data-protection requirements;
- broker/exchange rules;
- software licences;
- internal separation-of-duties policy;
- incident and audit retention;
- access-control requirements.

Required controls:

- least privilege;
- tenant isolation;
- role and attribute checks;
- server-side authorization;
- step-up authentication;
- immutable audit events;
- secret isolation;
- prompt/tool policy;
- content and data scope controls;
- approval quorum where required;
- idempotency;
- kill switch;
- reconciliation;
- incident response;
- retention and deletion policy;
- red-team and failure-injection tests;
- model drift and monitoring;
- no self-approval;
- no hidden privileged route access.

This is an engineering requirements section, not legal advice. The operating entity should obtain qualified legal/compliance review before live deployment.

---

# 24. Data, provenance, and truthfulness

Every metric and AI statement should have:

- source;
- scope;
- timestamp;
- freshness;
- units;
- authoritative/indicative label;
- environment;
- model/version if applicable;
- data snapshot if applicable;
- confidence/uncertainty where applicable;
- missing/conflicting data state;
- related record or artifact.

Never use:

- fake `LIVE` labels;
- invented consensus percentages;
- empty lists presented as success;
- model-ready claims without model evidence;
- backtest numbers styled as live performance;
- decorative animation as reasoning proof;
- a successful HTTP request as proof of a completed operation.

---

# 25. Frontend and interaction requirements

## 25.1 Design language

Use a premium institutional terminal foundation:

- near-black/navy surfaces;
- restrained neutral text;
- tabular numerals;
- dense aligned data;
- compact cards;
- resizable panels;
- semantic color;
- controlled gold/AI accent;
- charts, timelines, evidence drawers, and split views.

Avoid:

- oversized hero sections;
- long explanatory essays by default;
- repeated generic rounded panels;
- uncontrolled glow;
- fake live indicators;
- panel overload without priority;
- decorative metrics without source and timestamp.

## 25.2 Accessibility and failure safety

Every spatial/presence interaction needs:

- keyboard control;
- Escape close;
- focus return;
- reduced motion;
- high contrast;
- text equivalent;
- no-WebGL fallback;
- error boundary;
- loading, blocked, unavailable, and failure states.

## 25.3 Navigation behavior

- Trader/user navigation excludes AI Hub.
- Super Admin navigation includes AI Hub only after authorization.
- Contextual AI opens within the current workspace.
- A user can leave a task/workspace and return without losing context.
- Deep links preserve scope and permission checks.
- Close/dismiss behavior is explicit and reversible where possible.

---

# 26. Backend and service requirements

## 26.1 Canonical registries

Maintain authoritative registries for:

- routes;
- capabilities;
- roles/permissions;
- workspaces;
- task states;
- run states;
- event types;
- tools;
- models;
- data providers;
- execution kits;
- environments;
- risk gates;
- audit events.

## 26.2 Shared API/event model

Frontend pages must not invent local fixture state for production claims. Shared events should power:

- tasks;
- progress;
- specialist presence;
- evidence;
- approvals;
- run lifecycle;
- risk state;
- execution state;
- incidents;
- reconciliation.

## 26.3 API behavior

- errors are structured;
- denied actions identify scope/policy without leaking secrets;
- mutations are idempotent;
- reads identify freshness and provenance;
- long-running operations return task/run IDs;
- cancellation is explicit and observable;
- partial completion is represented honestly;
- empty data is not success unless the domain says it is;
- provider outage is not silently replaced with fake data.

---

# 27. Branch integration and merge strategy

## 27.1 Capability groups

Merge or port the branch work in groups:

1. workspace and route composition;
2. operational records and drill-through;
3. trader lifecycle and blotter;
4. Super Admin control plane;
5. AI task/agent/job runtime;
6. liveness/cancellation/concurrency;
7. execution-kit identity and manifests;
8. attestation/private runtime;
9. step-up/2FA and approval;
10. device/geospatial/infrastructure controls;
11. visual/presence/gold-head work;
12. verification, browser evidence, and documentation.

## 27.2 Branch truth ledger

For every ported item, record:

```text
capability_id
source_branch
source_commit
source_files
selected_contract
conflicts
migration
security_review
backend_tests
frontend_tests
browser_evidence
deployment_evidence
status
```

## 27.3 Do not merge blindly

Some branches contain overlapping changes, historical fixes, changed contracts, documentation, and possibly migration differences. The next AI must inspect before applying. It must not assume that newest commit equals authoritative architecture.

---

# 28. Verification and acceptance gates

## 28.1 Product gates

- role-specific navigation verified;
- non-Super Admin cannot discover/use AI Hub;
- trader AI only sees permitted scope;
- Super Admin AI Hub has privileged controls and audit;
- each board/panel has source, state, next action, or honest unavailable status;
- no fake live indicators;
- close/dismiss/escape behavior verified;
- responsive behavior verified;
- reduced motion and no-WebGL verified.

## 28.2 AI gates

- task lifecycle durable;
- handoff visible;
- evidence linked;
- model/tool/provider identity visible;
- blocker and failure states honest;
- cancellation/resume tested;
- no self-approval;
- action permissions tested;
- execution-kit identity recorded;
- event-backed presence verified.

## 28.3 Trading gates

- pre-trade checks on actual path;
- kill switch tested;
- risk limits tested;
- stale data tested;
- partial fill/reject/cancel/replace tested;
- broker reconciliation tested;
- idempotency tested;
- paper/live separation tested;
- rollback/recovery tested.

## 28.4 Model gates

- dataset/features/version recorded;
- out-of-sample evidence;
- walk-forward/stress evidence;
- drift monitoring;
- RL simulator/live assumption comparison;
- paper/shadow gate;
- approval and rollback;
- no performance claim without reproducible run.

## 28.5 Deployment gates

- container/image identity;
- execution-kit digest;
- private-runtime attestation where required;
- migrations applied;
- readiness/liveness truthful;
- secrets not exposed;
- audit events present;
- browser smoke pass;
- rollback plan.

---

# 29. Phased delivery plan

## Phase 0 — Truth and branch reconciliation

- Freeze uncontrolled feature drift.
- Choose intended branch line.
- Build branch capability ledger.
- Identify duplicate runtimes and routes.
- Confirm canonical frontend/backend/runtime.

## Phase 1 — Access separation

- Remove AI Hub from trader/user navigation.
- Enforce server-side Super Admin-only access.
- Split capability registries and event scopes.
- Add authorization denial and audit behavior.

## Phase 2 — Product consolidation

- Build Trader Terminal workspaces.
- Build Super Admin AI Hub shell.
- Consolidate pages into workspace panels, drawers, run records, and task threads.
- Remove write-up-first presentation.

## Phase 3 — Operational truth

- Connect panels to real records and actions.
- Implement task/run/event contracts.
- Add evidence/provenance/freshness.
- Replace fake controls and empty success states.

## Phase 4 — Trading lifecycle

- Complete risk/pre-trade/order/fill/reconciliation path.
- Make paper/shadow/live explicit.
- Add post-trade learning.

## Phase 5 — Quant/model lifecycle

- Build Quant Lab.
- Add reproducible run manifests and comparisons.
- Add ML/RL validation, registry, paper/shadow, promotion, drift, rollback.

## Phase 6 — Super Admin intelligence

- Build Situation Room.
- Add platform/model/data/risk/incident departments.
- Add governed diagnostics and remediation drafts.
- Add step-up, approvals, and execution-kit identity.

## Phase 7 — Living presence

- Connect humanoid head and breathing scene to event stream.
- Add scientific layers.
- Add accessibility/fallbacks.

## Phase 8 — Verification and controlled rollout

- Run complete scenario suites.
- Test permissions and failure injection.
- Pilot with selected traders and Super Admins separately.
- Measure decision time, error rate, task completion, false confidence, and operator trust.

---

# 30. Engineering session handover

The next engineering AI must begin by reading repository rules and documents, not by editing the first visible page.

## Required reading order

1. `AGENTS.md`
2. `CLAUDE.md`
3. `ARCHITECTURE.md`
4. `UNFINISHED_WORK.md`
5. `docs/audit/FRONTEND_HANDOVER.md`
6. `docs/audit/AI_CORE_SPEC.md`
7. `docs/ai/AI_HUB_DECISIONS.md`
8. `docs/ai/AI_HUB_REMAINING_PLAN.md`
9. `docs/ai/REFERENCE_INTEGRATION_POLICY.md`
10. `docs/ai/REFERENCE_REPOSITORY_MATRIX.md` if present
11. `docs/audit/AI_EXPERIENCE_TRUTH_REVIEW_2026-10-18.md`
12. `docs/audit/REFERENCE_REPOSITORY_INSPECTION_2026-10-18.md`
13. `docs/audit/INSTITUTIONAL_REDESIGN_RESEARCH_2026-10-18.md`
14. `docs/audit/QUANT_LAB_ARCHITECTURE_RBAC_PRESENTATION_2026-10-18.md`
15. this document
16. branch-specific handover/audit documents on the selected branch

## Required repository inspection

Before changes:

- inspect current branch and worktree status;
- fetch/list branches without discarding work;
- inventory routes and navigation;
- inspect frontend and backend package/runtime setup;
- inspect capability, policy, role, tool, task, run, event, and execution registries;
- identify read-only, simulated, local-fixture, and unavailable paths;
- inspect tests and browser evidence;
- identify authoritative runtime and duplicate paths;
- inspect referenced repositories at pinned commits/tags only;
- write a proposed change map before editing.

## Required implementation behavior

- follow repository rules;
- preserve working behavior;
- do not remove safety gates;
- do not expose AI Hub to traders/users;
- do not claim branch code is in production until merged and verified;
- do not use decorative visuals as proof;
- do not replace missing data with fake success;
- do not make live trading changes without explicit authorization and required confirmation;
- run targeted tests after each bounded change;
- update documentation and capability ledger with evidence.

---

# 31. Exact prompt for the next AI session

Copy and use the following prompt after inserting this document into the AI session:

> You are working on the HOPEFX repository. You must follow the repository rules, tools, references, regulations, and engineering documents before making changes. Read the repository instructions and all relevant documents for better understanding before planning or editing anything. Treat `MASTER_REPOSITORY_TRUTH_AUDIT_COMPLETE_2026-10-18.md` as the canonical handover, while preserving and reconciling the earlier audit, reference-repository inspection, institutional redesign, Quant Lab/RBAC architecture, frontend handover, AI Core specification, AI Hub decisions, and unfinished-work documents.
>
> **Critical access rule:** AI Hub is Super Admin-only. Traders and ordinary users must not see, discover, enter, or use AI Hub. Build trader/user AI separately inside the permitted Trader Terminal, Market Intelligence, Portfolio & Execution, Quant Lab, Post-Trade Learning, and contextual Trader Copilot surfaces. Enforce this on the server, API, tool bus, event streams, tasks, artifacts, navigation, and frontend—not only by hiding a menu item.
>
> First inspect the current checkout, worktree, branches, routes, clients, APIs, AI runtime, tools, roles, task/run/event contracts, risk gates, model lifecycle, tests, and deployment configuration. Inspect all relevant branches and reference repositories at their documented pinned commits/tags. Do not blindly merge branches or copy reference code. Create a capability/branch truth ledger before implementation.
>
> Build an institutional, premium, operational product rather than text-heavy AI pages. Consolidate trader-facing capabilities into coherent workspaces and build the Super Admin AI Hub as a separate privileged control plane. Every visible capability must be operative, a governed draft, evidence with a next action, a real simulation/shadow operation, an honest unavailable state, or an explicitly labelled prototype. Remove fake buttons, local fixture success, unsupported live indicators, and dead read-only façades.
>
> Implement and verify the full governed loop: request → intent → plan → evidence/data → approval when required → execution → progress/liveness → result → reconciliation → audit → recovery/rollback. Use Bops-style task ownership, handoff, cancellation, resume, blockers, and specialist agents. Use OpenTerminal/OpenBB-style structured research workspaces and typed events. Use NautilusTrader/LEAN-style deterministic runs, canonical result artifacts, replay, and first-divergence comparison. Use REA-style evidence, provenance, and explicit limitations. Use APEX-UI patterns for event-backed spatial presence, focus/close/Escape behavior, reduced motion, and non-WebGL fallback. Use ManimGX only for inspectable evidence-linked visual explanations.
>
> Preserve the trading safety boundary. AI may research, explain, compare, simulate, create alerts, prepare drafts, and operate permitted paper workflows. It must not silently submit live orders, change risk limits, promote models, expose secrets, bypass the kill switch, or self-approve. Super Admin AI may operate privileged diagnostics and governance only with least privilege, step-up authentication, approvals, idempotency, reconciliation, audit, and execution-kit/runtime identity.
>
> Implement the humanoid AI head and live-breathing scientific background only as an event-backed operational visualization. The background must reflect listening, parsing, specialist handoff, data loading, inference, uncertainty, conflict, approval, execution, reconciliation, completion, blocking, and failure. Provide text equivalents, reduced-motion mode, high contrast, keyboard support, and a no-WebGL fallback. Never let animation imply intelligence or live data that the backend has not verified.
>
> Work in bounded phases. Before each phase, state the intended files, contracts, permissions, runtime dependencies, migration impact, and verification plan. After each phase, run targeted backend/frontend/browser/security tests and update the capability ledger. Do not declare a feature complete because a page renders. It is complete only when the correct role can reach it, the real operation works, the state is durable, failures are honest, permissions are enforced, and evidence is recorded.
>
> Start with a repository and branch truth report plus a proposed implementation plan. Do not edit until that report identifies the authoritative branch, runtime, access boundary, and first bounded milestone.

---

# 32–36. Preserved former documents

The following appendices are included in this same master document so that the earlier research is not lost. They preserve the full former documents and their detailed findings. Where earlier language says “AI Hub is the primary interface,” apply the corrected rule in Sections 3–5: **AI Hub is the primary interface only for Super Admin operations; trader/user AI belongs in role-specific workspaces.**



---

## Appendix A — Full former AI experience truth review

> Preserved source: `AI_EXPERIENCE_TRUTH_REVIEW_2026-10-18.md`. Historical statements are retained for traceability; the corrected access model in Sections 3–5 of this master document is authoritative.

# HOPEFX AI Experience — Deep Truth Review

**Date:** 2026-10-18  
**Scope:** `frontend/src/pages`, `frontend/src/hub`, AI components, navigation, architecture and AI Hub planning documents.  
**Conclusion:** The implementation is technically mature in places, but the user-facing AI product is not yet mature relative to the intended vision.

## 1. The central truth

The current product is a **professional trading platform with a substantial AI/control-plane layer**.

The intended product is an **AI operating system that happens to include trading as one of its strongest departments**.

Those are different products.

The current interface asks the user to visit AI-related pages, choose workspaces, inspect panels, read statuses and interpret model output. The intended interface should make the AI the coordinator: it should understand where the user is, know what matters now, surface the right evidence, remember the current task, bring in specialist departments, and ask for human approval only when necessary.

That distinction explains the feeling that the pages are polished but “nothing to what I described.” The issue is not primarily missing CSS. It is a mismatch between the **interaction model** and the **product promise**.

## 2. What the current UI actually communicates

A user entering the current application is presented with a conventional application structure:

- Overview
- Trading
- Tools
- Analytics
- Community
- Account
- Admin
- Super Admin

AI is one hub among the others. Within that AI hub, the user can open:

- AI Assistant
- AI Chart Bot
- AI Chart Dashboard
- Nuclear AI
- Strategy Builder
- AI Intelligence
- AI Strategy
- Pattern Detector
- AI Core

There are also adjacent AI/operations surfaces such as:

- Bot Operations
- ML Dashboard
- Research
- Observability
- Auto-Heal
- AI Hologram
- Vision Scanner
- Visualizations
- Agents & Teams
- Strategy Lab
- Risk & Governance
- Replay & Backtest

This is a lot of capability, but it reads as a **catalogue of modules**, not as one coherent intelligence.

The user has to know which page contains the capability they want. That is the opposite of the original AI Hub idea, where the Hub should coordinate discovery, context, evidence and navigation.

## 3. The biggest architectural presentation error

The repository architecture correctly states:

1. AI Hub is the platform coordinator and primary interface.
2. AI Core is a backend capability/model/evidence service.
3. AI Assistant is one conversational surface inside the Hub.

The frontend does not fully express that hierarchy.

### Current perceived hierarchy

```text
Application shell
  ├── AI Assistant
  ├── AI Intelligence / Command Center
  ├── AI Chart Bot
  ├── AI Strategy
  ├── AI Core
  ├── Nuclear AI
  └── many other specialist pages
```

### Intended hierarchy

```text
AI Hub / Presence
  ├── Current awareness
  ├── Daily brief
  ├── Conversation
  ├── Evidence and reasoning
  ├── Specialist departments
  ├── Workspace / scene context
  ├── Approval queue
  ├── Memory and ongoing tasks
  └── Trading, research, engineering and business surfaces
```

The current AI Core has a `Presence` tab, but that is not enough. It makes Presence look like a workspace inside an admin/control page rather than the identity and entry point of the system.

The current Hub route is also primarily a navigation index. Its central action is effectively “Ask Assistant about this Hub.” That is useful navigation, but it is not yet a living AI Hub.

## 4. Page-by-page diagnosis

### 4.1 AI Assistant

**What it is:** A well-structured chat page with suggestions, model route attribution, image attachment support and page context.

**What works:**

- Clear conversational entry point.
- Honest model-routing state.
- General-purpose scope is broader than trading.
- Page context can be passed into the conversation.
- The assistant is grounded in platform knowledge.

**Why it still feels ordinary:**

- It is visually and interactionally a standard chat page.
- The user must navigate to it instead of summoning it as the main system interface.
- The suggestions are prompt examples, not a dynamic awareness brief.
- It does not visibly show current tasks, memory, active departments, evidence, conflicts, or pending approvals as part of the conversation.
- It answers questions, but the surrounding product does not feel like it is continuously thinking with the user.

**Verdict:** Mature assistant surface, not mature AI operating system.

### 4.2 AI Intelligence / Command Center

**What it is:** A large command-center dashboard with workspaces such as Overview, Ask AI, Model Health, Signals, Agents & Teams, Strategy Lab, Futures & Markets, Risk & Governance, Approvals, Replay & Backtest, Operations and visual surfaces.

**What works:**

- Strong operational density.
- Useful source-health and degradation states.
- Good separation between authoritative and unavailable data.
- Paper/live mode boundaries are explicit.
- The page has the beginnings of a real operator workspace.

**Why it misses the vision:**

- It is too much of a dashboard and too little of a coordinator.
- The workspace list is a menu of destinations, not an adaptive intelligence layer.
- The page starts with controls, selectors, filters and statuses rather than the AI saying what matters now.
- The “AI Hologram,” “Vision Scanner” and “Visualizations” are sibling workspace choices instead of manifestations of one AI presence.
- The screen makes the user perform the synthesis across market, risk, agents, governance and operations.
- The AI is shown as a set of panels rather than an agent producing a coherent situation model.

**Verdict:** Strong control-room prototype; weak central AI experience.

### 4.3 AI Core

**What it is:** A very serious backend observability and governance surface with tabs for Presence, Workbench, Overview, Model chain, Spend, Calls and Governance.

**What works:**

- Model routing is visible.
- Calls, budget and provider health are surfaced.
- Governance and evidence are treated seriously.
- The Presence implementation is more thoughtful than the surrounding product suggests.
- The transparent operator prototype demonstrates a strong explanation model: observed, conclusion, why, missing, next safe step.

**Why it is in the wrong place:**

- It is an admin/control-plane page, but it also carries the most important expression of the AI identity.
- Presence being the first tab helps, but it still feels like “AI Core has a Presence feature.”
- The product vision requires the AI to be the primary interface, while AI Core should support it behind the scenes.
- The page has too many operational concerns competing with the emotional and cognitive identity of the AI.
- Spend, calls and model chain are important, but they should not define what the AI is to the user.

**Verdict:** Excellent infrastructure surface; incorrect product center.

### 4.4 AI Chart Dashboard

**What it is:** A grid of six symbol panels, each with a chart and model overlays.

**What works:**

- Practical multi-symbol analysis.
- Regime, volatility, trend and confidence strip.
- Clear transition into a trade ticket.
- Good trading utility.

**Why it misses the vision:**

- A six-panel chart grid is a familiar quant/trading interface.
- It does not feel like an intelligence observing relationships across instruments.
- The “AI” is mostly an overlay on charts rather than an analyst that explains cross-symbol context.
- The page makes the user inspect each chart independently.
- There is no strong narrative layer: what changed, why it matters, what conflicts, what the AI is watching next.

**Verdict:** Useful AI-assisted charting; not a distinctive AI experience.

### 4.5 AI Hologram / visual intelligence surfaces

**What they are:** Visual states such as READY, ANALYZING, REVIEW, DEGRADED, camera scanning and generated visualization surfaces.

**What works:**

- The visual language is moving toward presence.
- State changes are named honestly.
- The system avoids pretending that a visual layer has authoritative data when it does not.
- Safety boundaries are explicit.

**Why they currently feel like prototypes:**

- Some surfaces explicitly describe themselves as presentation or informational layers.
- The visual object is not yet central to a meaningful task.
- A hologram that says READY is not yet consciousness, awareness or intelligence.
- The user needs to see the AI make a useful connection between evidence and action before the visual presence carries emotional weight.
- The visual layer is currently more of a display than a relationship.

**Verdict:** Promising identity ingredient, not yet a product-defining experience.

## 5. Why the pages feel less mature than the code

There is a key asymmetry in the repository:

### The backend and safety thinking are ahead

The system has significant work around:

- ToolBus boundaries.
- Read-only tools.
- Approval requirements.
- Kill switches.
- Model routing.
- Provider fallback.
- Evidence and provenance.
- Unmeasured and unavailable states.
- Scoped memory foundations.
- Job orchestration.
- Agent messaging.
- Presence state derivation.
- Voice and speech buses.
- Capability metadata.

### The product narrative is behind

The frontend still does not consistently answer, in one place:

- What does the AI know about me right now?
- What is it watching?
- What changed since I last looked?
- What is it currently working on?
- Which departments are involved?
- What evidence supports its view?
- Where does it disagree with itself?
- What is unknown?
- What does it recommend I review next?
- What requires my approval?
- What will happen if I do nothing?

Those answers exist in fragments, but not as one coherent experience.

This is why the interface can be technically truthful and still feel emotionally and conceptually empty.

## 6. The visual language problem

The Obsidian & Gold direction is a good foundation, but the current implementation often falls back to a generic enterprise command-center vocabulary:

- Blue control bars.
- Small status pills.
- Repeated rounded panels.
- Dense tables.
- Repeated “source / status / mode” labels.
- Workspace tabs.
- Filter chips.
- Generic iconography.
- Multiple slightly different panel treatments.

That visual language says:

> “This is a serious monitoring and analytics product.”

It does not yet say:

> “This is a unique intelligence with a memory, a point of view, a body, departments, awareness and governed agency.”

The original signature element was the **orbital AI Core diagram**: a central orchestrator with department nodes and connecting lines. That is much closer to the intended product identity than another grid of panels. It should not be a marketing illustration hidden in history; it should become the structural metaphor of the product.

## 7. The interaction model that is missing

The current interaction model is mostly:

```text
Choose page → choose workspace → choose instrument → choose filters → inspect data → decide what matters
```

The intended interaction model should be:

```text
Open AI Hub → receive situation brief → ask or point to a focus → AI assembles evidence → specialist departments contribute → disagreements and unknowns appear → human decides or approves → system remembers the outcome
```

The difference is not cosmetic. It changes what the user feels the product is doing.

### Current system behavior

The user pulls information out of the product.

### Intended system behavior

The product continuously organizes relevant information for the user, while remaining explicit about uncertainty and authority.

## 8. The most important missing surface: the Situation / Daily Brief

The product needs one unmistakable first surface that is not a generic dashboard.

It should answer:

### What changed?

- Market regime changed.
- Risk headroom moved.
- Provider became degraded.
- A strategy drifted.
- A pending approval aged.
- A broker or data source disconnected.
- An agent completed or failed a task.

### Why does it matter?

Each item needs evidence, age, confidence/calibration and affected area.

### What is the AI doing?

- Monitoring.
- Researching.
- Waiting for approval.
- Running a paper simulation.
- Comparing strategy candidates.
- Investigating an incident.
- Refusing an action because a gate is missing.

### What should the human do next?

- Review evidence.
- Approve or reject a proposal.
- Open a focused workspace.
- Ask a follow-up.
- Dismiss or snooze an observation.
- Do nothing because the AI is monitoring it.

Without this surface, the user sees capabilities but not intelligence.

## 9. What should be kept

Do not throw away the current work. Keep:

- The evidence-state vocabulary.
- The measured/unmeasured/unavailable discipline.
- The model route badge.
- The approval and paper-mode boundaries.
- The AI Core observability tabs.
- The Presence state machine.
- The page-context and capability metadata.
- The transparent explanation sequence.
- The AI chart and trading surfaces.
- The shared design tokens.
- The source-health and degradation strips.

These are valuable foundations. The problem is their position and composition, not their existence.

## 10. What should be demoted

These should become supporting surfaces rather than primary product identity:

- Model chain.
- Spend.
- Calls.
- Provider health.
- Raw agent status tables.
- Workspace selector lists.
- Generic visualizations.
- AI Hologram as a standalone destination.
- Separate AI Chart Dashboard as a main AI entry point.

They remain accessible, but they should be opened from a meaningful situation, task or evidence trail.

For example:

```text
Daily brief item: “XAU/USD regime changed”
  → open evidence
  → see market context
  → inspect model disagreement
  → open chart
  → simulate strategy
  → request approval if needed
```

That is a coherent AI journey. The current pages are mostly disconnected destinations.

## 11. What must become primary

The first-class product objects should be:

1. **Presence** — the AI's identity and current state.
2. **Situation** — the current world/account/platform summary.
3. **Conversation** — the way the user asks, clarifies and directs.
4. **Evidence** — why the AI believes something, what is missing and what conflicts.
5. **Departments** — specialist reasoning contributors.
6. **Tasks** — work the AI is doing over time.
7. **Approvals** — decisions that only a human can make.
8. **Memory** — what the system remembers and what the user can correct or delete.
9. **Surfaces** — charts, research, code, risk, operations and business tools opened in context.

The current product has many of these as technical fragments. They are not yet composed as the main mental model.

## 12. A better first-screen structure

A stronger AI Hub first screen could be structured as follows:

### Header: the AI identity

- HOPEFX AI / Core identity.
- Current mode: observing, investigating, waiting for approval, degraded, alerting.
- Timestamp and data freshness.
- Model/provider attribution.
- Kill-switch and paper/live state.

### Primary area: situation brief

A large narrative-led section:

> “Three things need your attention. XAU/USD moved into a high-volatility regime. The primary model and challenger disagree on direction. Live capital remains locked because approval is pending.”

Each statement should expand into evidence.

### Secondary area: department orbit

A visual map of:

- Markets & Execution.
- Risk & Compliance.
- Research & Intelligence.
- Platform Engineering.
- Business Operations.

The orbit should show only measured current states, not decorative activity.

### Right rail: human queue

- Pending approvals.
- Unknowns requiring review.
- Failed or interrupted tasks.
- Alerts.
- Recently completed work.

### Bottom: continue working

- Current task.
- Recent conversation.
- Last focused chart or workspace.
- Resume investigation.
- Start a new brief/research/simulation task.

This would make the product feel like an AI system even before the user opens a chart.

## 13. Prioritized roadmap

### P0 — Correct the product center

- Make `/ai` a real AI Hub, not only a navigation index.
- Make Presence and Situation the default entry experience.
- Stop treating AI Core as the visible primary identity.
- Keep AI Core as the governance/observability workspace.
- Give the AI Hub a distinct shell rather than using the same generic page-shell rhythm everywhere.

### P1 — Create the situation model

Build a single typed situation envelope containing:

- Current user/account context.
- Current route and focused surface.
- Market state.
- Risk state.
- Platform/provider state.
- Active agents and tasks.
- Pending approvals.
- Recent alerts.
- Unknowns and stale sources.
- Memory/task continuity.

The UI should render this as a brief, not as disconnected metric tiles.

### P1 — Turn departments into contributors

Instead of showing only a list of agents, let the user see:

- Which department was consulted.
- Its conclusion.
- Its evidence.
- Its confidence/calibration.
- Its disagreement with another department.
- Whether it recommends review, simulation or no action.

### P1 — Make the AI proactively useful

The AI should speak first only when justified, but it should have a real awareness inbox:

- New observation.
- Why it crossed the threshold.
- What source measured it.
- What action is available.
- Whether the user already reviewed it.

### P2 — Rebuild the visual signature

- Bring back the orbital department diagram as a working navigation and status surface.
- Use the gold/obsidian palette more consistently.
- Reduce blue enterprise-dashboard chrome where it is not semantically needed.
- Establish a display typeface and stronger brand hierarchy.
- Use visual presence to explain state, not simply decorate the page.

### P2 — Connect the visual surfaces to real jobs

A hologram or visualization should appear because the AI is explaining a specific situation, task or evidence set. It should not be a destination selected from a long list.

### P3 — Consolidate routes

Do not delete capabilities, but reduce primary navigation to a few concepts:

- AI Hub.
- Trading.
- Research.
- Operations.
- Account.

Expose specialist surfaces contextually from the Hub or from relevant evidence.

## 14. Acceptance criteria for “this now feels like the AI”

The product should not be considered complete when the pages merely look polished. It should pass these user-level tests:

1. A new user can open the AI Hub and understand what the AI is doing within ten seconds.
2. The user can see what changed since the last visit without opening six pages.
3. The user can ask about a chart, risk state or platform incident without losing context.
4. The AI can name which department contributed to an answer.
5. The AI can show evidence, missing information and disagreement without requiring the user to hunt for it.
6. A pending approval is visible in the same mental model as the recommendation that caused it.
7. The user can resume an ongoing investigation or task.
8. The visual Presence changes because of measured state and is connected to a useful explanation.
9. The user can distinguish live evidence, illustrative UI, unavailable sources and prototypes immediately.
10. The AI Hub feels useful even when no trade is being considered.
11. The user does not need to know internal page names such as AI Core, AI Intelligence or AI Chart Dashboard to find the right capability.
12. The system feels like one intelligence with departments, not many pages with AI labels.

## Final verdict

The current work is not a failure. It is a strong technical and governance foundation that has been presented as a collection of dashboards.

But your original vision was not “many mature AI pages.” It was a distinctive AI operating system with a central presence, awareness, memory, departments, evidence, controlled autonomy and a recognizable identity.

The current product has pieces of that system, but the pieces are still arranged like an enterprise analytics suite.

The next milestone should therefore be **composition and hierarchy, not more feature pages**.

The core question is not:

> “Can this page display AI-related information?”

It is:

> “Does the user feel that one intelligence understands the platform, understands the current situation, and is helping them decide what matters next?”

Right now, the answer is: **not consistently yet.**



---

## Appendix B — Full former reference repository inspection

> Preserved source: `REFERENCE_REPOSITORY_INSPECTION_2026-10-18.md`. Historical statements are retained for traceability; the corrected access model in Sections 3–5 of this master document is authoritative.

# HOPEFX AI Reference Repository Inspection

**Date:** 2026-10-18  
**Purpose:** Consolidate the repositories and documents that define the intended depth of the HOPEFX AI experience, so a new engineering session can build from evidence rather than from the current visual prototype.

## Executive truth

The current HOPEFX pages are visually distinctive, but they are not yet a mature realization of the requested AI product. They are closer to a high-fidelity concept shell: a good visual language, a decorative AI presence, a set of AI-labelled routes, and some useful controls, but not yet a coherent operator-grade AI control plane.

The missing maturity is not primarily more glow, 3D, or animation. It is the combination of:

- one primary AI workspace instead of fragmented AI pages;
- visible intent, plan, evidence, action, approval, progress, and outcome states;
- durable task ownership and handoff;
- explicit read-only versus money-moving boundaries;
- traceable reasoning tied to real system events;
- research and backtest outputs that are reproducible and comparable;
- clear failure, cancellation, resume, and rollback behavior;
- an interface that lets the operator leave the AI plane and return without losing context.

The current app’s `ReasoningWeb`, orb, shader background, and agent overview are valuable *presentation components*. They are not themselves the intelligence layer.

## Repository reference set discovered

The project’s own reference policy identifies these external repositories/tools:

1. **APEX-UI** — visual and interaction reference for a spatial AI command center.
2. **OpenTerminal** — research/workspace reference: providers, widgets, caching, portfolio and AI-facing data surfaces.
3. **nautilus_trader** — execution/backtest reference, especially isolated simulation, lifecycle, deterministic replay, and canonical result comparison.
4. **bops** — agent-team operating model: bots, task threads, computer ownership, handoff, approval, memory, scheduling, cancellation, and resume.
5. **rea** — evidence-driven inspection reference. It investigates systems and records findings; it does not replace the coding agent’s repair-and-test loop.
6. **rea-tool** — companion inspection/tooling reference named by the policy.
7. **browser** — browser/runtime inspection reference named by the policy.
8. **ManimGX** — evidence visualization / animation reference.

The project also contains a broader trading-stack reference document listing:

- TradingView Lightweight Charts;
- Strata Pro Crypto UI;
- Open Exchange Trading UI;
- Wick trading web components;
- CCXT;
- NautilusTrader;
- QuantConnect Lean;
- Freqtrade;
- Jesse;
- Hummingbot and Hummingbot MCP;
- vn.py;
- OpenBB and OpenBB agent/MCP support.

The document explicitly says that this list is reference material, not current dependencies, and warns that anything capable of placing orders must remain behind the existing pre-trade risk gate and kill switch.

## What was inspected and what HOPEFX should learn

### 1. APEX-UI: spatial presence with real interaction contracts

Inspected source included:

- `components/ApexWorld.tsx`;
- `components/ReasoningWeb.jsx`;
- `components/ApexCore3D.jsx`;
- `components/ShaderBackground.jsx`;
- `components/ApexOverviewPanel.tsx`.

Useful patterns:

- The spatial web has an explicit roster of consultants, doers, and tools rather than an undifferentiated cloud of nodes.
- Node activation is state-driven: standby, listening, processing/reasoning, and speaking.
- Trace activity is expected to come from a backend event such as a real `trace` WebSocket event, not just animation timers.
- The mini mode shows only helpers used in the current turn, avoiding a permanently noisy interface.
- Agent nodes open an actual cockpit/overview dialog, with close behavior, Escape handling, focus return, and a visible status/capability boundary.
- The 3D orb is decorative and guarded by an error boundary so a WebGL failure does not blank the app.
- Reduced-motion support and non-WebGL survival are treated as product requirements.
- The overview panel clearly distinguishes internal navigation/story content from external social links.

What this means for HOPEFX:

- Keep the orb and reasoning web only as a perception layer over real events.
- Make every active node explain: what it is doing, what data it used, what it produced, and whether it is waiting for approval.
- Replace generic “online” labels with operational states such as `observing`, `planning`, `awaiting approval`, `executing`, `blocked`, `completed`, and `failed`.
- Make the AI presence globally available, but keep the primary workflow in one operator workspace.
- Preserve focus, Escape, close, reduced-motion, and fallback behavior in every cockpit/panel.

### 2. Bops: the strongest reference for the AI operating model

The Bops source and README show a much more mature mental model than the current HOPEFX pages:

- a main assistant/chief of staff plus specialist bots;
- each bot has a role, capabilities, and work context;
- long-running work is represented as task threads;
- work can run on a cloud computer or the owner’s Mac depending on the request;
- follow-up messages can continue an existing task instead of starting an unrelated one;
- tasks can be handed off to another specialist;
- a task can be stopped, resumed, or moved between execution contexts with a record of what happened;
- external actions and app mutations require explicit approval unless policy allows them;
- payment and other high-risk actions stay gated;
- memory is durable but categorized, and not every transient AI event is saved as user memory;
- scheduled work and condition monitoring are different concepts;
- a task can wait on the user, a login, a connected app, or another blocking condition;
- the user can see what is running, waiting, finished, or failed.

What this means for HOPEFX:

The AI Hub needs a real task lifecycle, not only conversational panels. At minimum, the frontend and backend should expose a shared task model:

```text
requested
  -> interpreted
  -> plan_ready
  -> awaiting_approval (when required)
  -> running
  -> waiting_on_data / waiting_on_user / blocked
  -> completed | failed | cancelled
  -> resumable when the failure/blocker permits it
```

Every task should have:

- stable task ID;
- user request and normalized intent;
- assigned owner/agent;
- plan steps;
- tools/data sources used;
- approvals and policy decisions;
- live progress events;
- artifacts and evidence;
- final outcome;
- cancellation/resume history.

This is the missing backbone beneath the current AI Core and AI Intelligence screens.

### 3. REA: evidence and inspection, not magic autonomy

The project policy correctly describes REA as an investigator. Its value is the discipline of:

- inspecting authorized software/runtime behavior;
- recording evidence and provenance;
- distinguishing observed behavior from assumptions;
- surfacing limitations and unverified paths;
- leaving implementation, repair, and tests to the engineering loop.

The v6.5.0 checkout was inspected as the documented reference tag. Its changelog and repository structure repeatedly emphasize that behavior must be tied to fixtures, logs, decoded artifacts, tests, and explicit verification boundaries.

What this means for HOPEFX:

- Every AI-generated trading insight needs provenance: market data window, feature version, model/version, strategy version, timestamp, and source artifacts.
- “The AI thinks…” is not sufficient. The interface should show what was observed, inferred, simulated, and proposed.
- The AI should be able to say “not verified,” “data incomplete,” “model unavailable,” or “live parity not established.”
- Evidence cards should link to raw data, run IDs, logs, charts, and reproducible artifacts.
- Research conclusions must not be presented with the same visual certainty as live execution facts.

### 4. NautilusTrader: deterministic execution and replay discipline

The inspected backtest engine exposes a serious lifecycle:

- explicit engine construction;
- venues and instruments;
- data registration and batching;
- actors, strategies, and execution algorithms;
- run start/end metadata;
- event-driven processing;
- settlement and error checks;
- reset and disposal;
- backtest result generation;
- canonical result serialization;
- identity normalization;
- divergence detection between canonical results.

The result model is especially relevant. It supports canonicalization, digests, validation, and first-divergence reporting rather than treating a backtest as an unstructured number.

The migration guide also makes the boundary clear: v1 and v2 workflows need separate environments, one workflow should be ported at a time, and live/backtest components need deliberate parity review.

What this means for HOPEFX:

- Add a formal run/replay layer to AI research.
- Give every simulation a run ID, config ID, data snapshot, strategy/model version, and exact start/end range.
- Store canonical result documents and compare reruns for divergence.
- Show the first meaningful divergence rather than only “results differ.”
- Separate paper/simulation mode from live mode in both API and UI.
- Make the AI explain whether an output is backtest, paper, shadow, or live.
- Do not let an AI-generated order proposal jump directly from a chart to the broker.

### 5. OpenTerminal: research workspace, not just a dashboard

OpenTerminal was inspected for the cited areas: widgets, caching, providers, AI, portfolio, and auth. The important reference is the workspace approach:

- multiple provider-backed data surfaces;
- reusable widgets;
- cached data and provider boundaries;
- portfolio-aware context;
- authenticated access rather than anonymous magical data;
- the ability to compose research views around the operator’s current question.

What this means for HOPEFX:

The AI Hub should be able to assemble a research workspace around a question, for example:

> “Why did XAUUSD signals degrade over the last two weeks?”

The resulting workspace should include:

- the relevant chart and timeframe;
- regime/volatility context;
- signal and model status;
- trades or hypothetical trades;
- data quality warnings;
- related news or macro inputs when available;
- a written finding with confidence and evidence links;
- next-step proposals.

This is more valuable than adding another standalone “AI Intelligence” page.

### 6. ManimGX: evidence can be visual, but must remain inspectable

ManimGX is useful as a reference for turning complex analytical sequences into explanatory visual artifacts. It should influence:

- timeline explanations;
- decision-path animations;
- scenario comparisons;
- feature/indicator contributions;
- causal or dependency diagrams;
- incident/post-mortem playback.

It should not be used to make weak evidence look authoritative. Any animation must have a linked textual/data representation and must not replace exact values, timestamps, or provenance.

## Current HOPEFX gap mapped to the references

| Intended capability | Current state | Reference that clarifies the gap |
|---|---|---|
| One primary AI operating surface | Fragmented AI routes and panels | AI Core spec + Bops |
| Ambient AI presence | Strong visual presence, limited operational truth | APEX-UI |
| Real reasoning trace | Mostly presentation-level state/animation | APEX-UI + REA |
| Task lifecycle | Partial pages, not a durable unified task contract | Bops |
| Handoff/ownership | Not yet a first-class operator workflow | Bops |
| Approval/risk boundary | Some disclaimers and existing backend controls, not central in UI | Bops + trading stack warning |
| Research workspace | Components/pages exist, but not question-driven composition | OpenTerminal |
| Reproducible backtest/replay | Backend capabilities exist but are not surfaced as the AI’s default evidence model | NautilusTrader |
| Canonical results/divergence | Not a visible product concept | NautilusTrader |
| Evidence/provenance | Underdeveloped in the user experience | REA |
| Failure/cancellation/resume | Not consistently visible across panels | Bops + REA |
| Visual explanations | Aesthetic animation exists; evidence animation is not yet connected | ManimGX |

## Build order for the next AI engineering session

### Phase 1 — Establish the product spine

1. Make AI Hub the primary route and operator workspace.
2. Define the shared task/run/event data model.
3. Define the state machine for request → plan → approval → execution → outcome.
4. Define event contracts for trace, tool call, evidence, blocker, approval, progress, and completion.
5. Make every AI page consume the same state instead of inventing local fixture state.

### Phase 2 — Build the governed operator loop

1. Request intake with intent normalization.
2. Plan preview with explicit steps and risk classification.
3. Approval gates for anything that can place, modify, publish, or commit.
4. Live progress with current step, agent owner, tool, and data source.
5. Pause, cancel, resume, and handoff controls.
6. Final answer with artifacts, evidence, confidence, and limitations.

### Phase 3 — Surface real trading intelligence

1. Model/signal/RL readiness cards.
2. Data-quality and staleness awareness.
3. Research workspace composition.
4. Backtest/paper/live mode labels.
5. Run IDs and canonical result artifacts.
6. Rerun comparison and divergence inspection.

### Phase 4 — Reconnect the spatial layer

1. Drive `ReasoningWeb` from real trace events.
2. Show only consulted specialists in compact mode.
3. Open each specialist into a real cockpit with current task, inputs, outputs, and controls.
4. Keep the orb decorative and failure-safe.
5. Ensure the same task remains understandable without animation or WebGL.

## Reference handling rules for implementation

- Use the repositories as reference patterns, not as an excuse to copy large unrelated systems.
- Preserve the project’s reference integration policy and license notes.
- Pin exact commits/tags for any future source-level comparison. The policy documents REA as v6.5.0; other references should be pinned before implementation claims are made.
- Do not introduce an order-capable MCP/tool path that bypasses `risk/manager.py`, the kill switch, or the existing approval boundary.
- Do not describe decorative state as live intelligence unless it is driven by a verified backend event.
- Do not hide uncertainty, missing data, stale models, or unverified parity.

## Final assessment

The current work has a credible visual identity and some good interaction details, especially around the APEX-inspired presence layer. It does not yet meet the maturity implied by the specifications or the reference repositories. The next session should not be asked to “make the AI pages prettier.” It should be asked to build the governed AI operating loop and then reconnect the existing visual system to that loop.

The decisive acceptance test is not whether the orb looks intelligent. It is whether an operator can ask a difficult trading question, see what the AI understood, inspect the plan and evidence, approve or reject risk-bearing steps, watch progress, recover from a blocker, compare reproducible results, and clearly distinguish observation, inference, simulation, proposal, and execution.



---

## Appendix C — Full former institutional redesign research

> Preserved source: `INSTITUTIONAL_REDESIGN_RESEARCH_2026-10-18.md`. Historical statements are retained for traceability; the corrected access model in Sections 3–5 of this master document is authoritative.

# HOPEFX Institutional Redesign Research

**Date:** 2026-10-18

## Main conclusion

HOPEFX should be redesigned as an institutional trading operating system, not as a collection of AI write-up pages. The product needs one dense trader terminal for monitoring, research, decision-making, execution, risk, and post-trade review, plus a separate Super Admin control plane for platform, risk, model, data, and AI governance.

The existing Bops and original reference repositories remain foundational. The new open-source research does not replace them. It strengthens the trading-terminal, research, execution, and model-lifecycle side of the architecture.

The combined direction is:

- **Bops** supplies the AI operating model: agents, task threads, ownership, handoff, approval, progress, memory, cancellation, resume, and controlled execution.
- **APEX-UI** supplies the humanoid/spatial AI presence and visual state language.
- **OpenTerminal/OpenBB** supplies the research-workspace and widget/composition model.
- **NautilusTrader and QuantConnect LEAN** supply the backtest-to-live lifecycle, deterministic runs, reports, risk/execution boundaries, and reconciliation patterns.
- **Freqtrade, Hummingbot, and vn.py** supply practical operating patterns for live trading, strategy lifecycle, paper/live modes, executors, risk controls, event streams, and research surfaces.
- **REA** supplies evidence, inspection, provenance, verification, and explicit limitations.
- **ManimGX** supplies visual explanation patterns, but visual effects must remain linked to inspectable data.

## What must change from the current product

The product should stop treating every capability as an individual page with paragraphs of explanation. Most of the current AI pages should become coordinated workspace panels, drawers, charts, tables, timelines, and stateful workflows.

The user should not navigate through pages that explain what the AI could do. The user should see what changed, why it matters, what evidence supports it, what risk exists, and what action is available.

The product should also stop treating “AI” as one universal experience. Trader AI and Super Admin AI have different data scopes, permissions, risk, and visual priorities.

## Recommended information architecture

### Trader terminal

The trader shell should have a persistent terminal layout with a global instrument/search command bar, market/session status, notifications, account context, and visible risk state.

The current Overview, Portfolio, Positions, Orders, P&L, and Risk concepts should be consolidated into one **Portfolio & Execution** workspace. They should be coordinated views of the same account and lifecycle data, not unrelated pages.

Market, Watchlists, Alerts, Calendar, News, and Signals should become one **Market Intelligence** workspace organized by instrument, theme, and event.

Research, backtests, strategy runs, feature views, model comparisons, and scenarios should become one **Quant Lab** workspace with reusable experiment/run objects.

Trade Blotter, Order Tickets, Execution Monitor, and Post-Trade Review should share one lifecycle record. The execution controls must remain confirmation-gated even though the surrounding research and monitoring views are consolidated.

The trader AI should be a contextual copilot layer inside these workspaces. It may also have a conversation/history drawer for continuity and audit, but it should not be a separate text-heavy destination disconnected from the current instrument, account, position, or task.

### Super Admin control plane

Super Admin should have a separate control plane containing:

- Operations and system health;
- Users, roles, entitlements, API keys, and approval chains;
- Global, desk, account, trader, and strategy risk policies;
- Model registry and deployment lifecycle;
- ML/RL experiments and validation;
- AI governance, tools, prompts, policies, and kill controls;
- Data providers, integrations, schemas, freshness, and lineage;
- Audit and investigations;
- Incident response and recovery.

These must not simply be hidden routes. The backend needs real role-based and attribute-based authorization, tenant isolation, least privilege, approval rules, and immutable audit events.

## What Bops contributes

Bops remains the main reference for the AI operating system. A trader request should create a durable task thread, not just produce a response bubble.

A task should expose the normalized intent, assigned AI owner, plan, tools and data used, approvals, live progress, evidence, blockers, cancellation, resumption, handoff, and final outcome.

The core state machine should be:

```text
requested
  -> interpreted
  -> plan_ready
  -> awaiting_approval
  -> running
  -> waiting_on_data / waiting_on_user / blocked
  -> completed / failed / cancelled
  -> resumable where appropriate
```

For example, when a trader asks why an XAUUSD strategy underperformed, the AI should create a task showing the relevant data window, model and strategy versions, market regime, trades, features, evidence, uncertainty, and proposed next steps. It should be able to produce a draft order or paper-trading change, but it must not silently execute a live order.

Bops also supplies the separation between the assistant layer and specialist workers. HOPEFX can use that pattern for research, risk, execution analysis, portfolio, data quality, model operations, and incident response.

## What the new trading references add

### TradingView Lightweight Charts

Use a chart-first analysis surface with explicit instrument, interval, range, realtime, and data-freshness controls. Use panes for unlike data such as price, volume, indicators, risk, and model diagnostics. Synchronize crosshair and time range across market, execution, risk, and model evidence views.

Do not treat chart plugins, markers, or custom series as execution authority. They are visualization extensions. Orders, fills, risk, approvals, and reconciliation remain server-side HOPEFX domain services.

Reference: [Lightweight Charts](https://github.com/tradingview/lightweight-charts), [panes](https://tradingview.github.io/lightweight-charts/docs/panes), and [plugins](https://tradingview.github.io/lightweight-charts/docs/plugins/intro).

### OpenBB and OpenTerminal

Use a widget and workspace model. A widget should declare its purpose, data source, freshness, entitlements, parameters, units, exportability, and AI visibility.

Create reusable Apps for common workflows such as daily market review, portfolio risk review, strategy investigation, and incident analysis. Allow expert users to compose custom workspaces without forcing every user into the same dashboard.

The AI should receive structured context: selected instruments, account/portfolio, date range, visible widgets, current workspace, timezone, and permitted tools. Stream typed events such as progress, tables, charts, citations, and errors rather than returning only prose.

Reference: [OpenBB](https://github.com/OpenBB-finance/OpenBB), [Workspace widgets](https://docs.openbb.co/workspace/analysts/widgets/overview), [Apps](https://docs.openbb.co/workspace/analysts/apps), and [agent integration](https://docs.openbb.co/workspace/developers/agents-integration).

### NautilusTrader and QuantConnect LEAN

Use an explicit Research/Backtest, Paper/Sandbox, Shadow, and Live environment model. Persist run IDs, data snapshots, model/strategy versions, parameters, costs, assumptions, and results.

Make order state operationally clear: intent, risk decision, route, acknowledgement, partial fill, fill, rejection, cancellation, replacement, reconciliation, and portfolio impact.

Create run result pages with more than P&L: equity, drawdown, exposure, leverage, margin, turnover, fills, positions, statistics, errors, logs, and benchmark comparison. Add out-of-sample and live-versus-reference comparisons.

Reference: [NautilusTrader](https://github.com/nautechsystems/nautilus_trader), [architecture](https://nautilustrader.io/docs/latest/concepts/architecture/), [live trading](https://nautilustrader.io/docs/latest/concepts/live/), and [QuantConnect LEAN](https://github.com/QuantConnect/Lean).

### Freqtrade, Hummingbot, and vn.py

Use their practical lifecycle ideas without copying their crypto-first or single-bot assumptions.

Adopt explicit paper/live boundaries, strategy revisions, finite executors, graceful stop versus emergency stop, kill switches, pre-trade protections, status/event streams, and performance history.

Use a deterministic execution layer underneath AI. The AI or RL system can observe, analyze, and propose. The risk and execution services must validate, authorize, route, reconcile, and record.

Use the vn.py-style separation between execution gateways, event engine, research/backtest, live strategies, portfolio, risk, notifications, and web APIs. Use the Hummingbot-style separation between long-running strategy/controllers and finite execution tasks.

References: [Freqtrade](https://github.com/freqtrade/freqtrade), [FreqAI](https://www.freqtrade.io/en/stable/freqai/), [Hummingbot](https://github.com/hummingbot/hummingbot), [Condor](https://condor.hummingbot.org/), and [vn.py](https://github.com/vnpy/vnpy).

## ML, RL, and model lifecycle

ML and RL cannot be represented as a single “AI prediction” card. They need a separate lifecycle:

```text
dataset and feature definition
  -> training or RL episode
  -> validation and stress testing
  -> experiment/run record
  -> model registration
  -> paper/shadow deployment
  -> approval
  -> live deployment
  -> monitoring and drift
  -> rollback or retirement
```

Each model or policy needs an owner, dataset version, feature schema, training window, target or reward definition, evaluation metrics, risk constraints, deployment stage, model age, last successful inference, and rollback version.

For RL specifically, show the environment version, action space, reward function, episode metrics, policy constraints, and the difference between the training simulator and live market execution. RL must remain sandboxed until it passes offline, walk-forward, stress, paper, and human approval gates.

The trader should see model confidence, forecast horizon, recent reliability, regime sensitivity, timestamp, and out-of-sample status. Super Admin should see the full lineage, experiment, deployment, drift, and rollback controls.

## Core user workflows

1. **Discover to decision:** search an instrument or theme, inspect market context, compare signals/models, run scenarios, and save a thesis or draft action.
2. **Research to paper:** configure assumptions and costs, run backtest, inspect out-of-sample and regime results, launch paper execution, and monitor the same lifecycle record.
3. **Paper to live:** require artifact version, owner, risk limits, validation evidence, approvals, and explicit environment change.
4. **Pre-trade:** draft order, calculate exposure and margin impact, run risk checks, show warnings, obtain confirmation, route, and record decision context.
5. **Live order:** submit, acknowledge, partially fill, fill/reject/cancel/replace, reconcile broker state, and surface exceptions.
6. **Position lifecycle:** open, monitor, hedge or resize, trigger alerts, enforce stops/limits, close, and reconcile realized outcome.
7. **Post-trade learning:** compare forecast and thesis with realized execution, attribute P&L and slippage, and feed approved findings back into research.
8. **Model lifecycle:** define, train, validate, register, approve, shadow, promote, monitor, rollback, or retire.
9. **Admin change:** draft a change, run policy checks, review a before/after diff, approve, apply, and record immutably.
10. **Incident response:** detect, triage, contain, communicate, restore or roll back, reconcile, and complete a review.

## Visual direction

Use an institutional dark terminal foundation: near-black/navy surfaces, restrained neutral text, tabular numerals, compact cards, aligned numeric columns, resizable panels, and a high information-to-chrome ratio.

Use semantic colors only for meaning: healthy/positive, risk/negative, warning, and AI/model context. Do not use glow or color as the only status encoding.

The humanoid AI head and live-breathing atmosphere should provide identity and presence, but remain subordinate to the trading evidence. The head can signal listening, processing, speaking, waiting, warning, or completion. Every visual state must also have a textual and operational equivalent.

Use charts, event markers, confidence bands, exposure bands, timelines, and scenario controls as primary evidence. Use drawers and split views for detail instead of sending users through long pages.

Avoid hero sections, oversized empty states, decorative metrics, long copy, and fake Live indicators. Every metric should have a timestamp, source, freshness, scope, and semantic meaning.

## Implementation phases

### Phase 1: Foundation and consolidation

Define roles, permissions, entity IDs, events, design tokens, terminal shell, global search, and the unified Portfolio & Execution workspace.

### Phase 2: Trader lifecycle

Build instrument workspace, watchlists, alerts, portfolio/risk cockpit, order ticket, pre-trade checks, blotter, live order states, and post-trade review.

### Phase 3: Trader AI

Add contextual copilot behavior, evidence-linked summaries, signal explanations, scenario comparison, draft-order generation, confidence/timestamps, and strict separation from submission.

### Phase 4: Quant and model platform

Add experiment tracking, backtests, paper trading, feature/data lineage, model registry, ML/RL evaluation, shadow deployment, monitoring, drift, and rollback.

### Phase 5: Super Admin control plane

Implement identity/entitlements, risk-policy editor, operations console, audit/investigations, integrations, and incident workflows.

### Phase 6: Super Admin AI governance

Introduce read-first diagnostics, bounded drafting, tool permissions, policy checks, approval packages, prompt/model versioning, red-team tests, and emergency disablement.

### Phase 7: Hardening and rollout

Replay historical and synthetic scenarios, test permissions and failure states, validate latency, pilot with a small trader group, measure decision time and error rates, then expand gradually.

## Non-negotiable boundaries

The trader copilot must not place, resize, cancel, or route live orders without explicit user action and visible pre-trade checks.

Super Admin AI must not autonomously change permissions, limits, models, prompts, integrations, or production configuration. Those actions need least privilege, approval, and immutable audit.

Research, backtest, and RL outputs must never be presented as live performance. Every output must be labelled simulated, paper, shadow, or live.

Emergency risk controls must remain deterministic and available when AI, data feeds, or connectivity fail.

Every consequential state change must be idempotent, reconciled with system/broker truth, and recoverable after disconnects or partial failures.

## Final direction

The new product should feel less like a website explaining an AI system and more like a professional operating environment in which the AI helps the trader and the Super Admin make controlled decisions.

The correct design goal is not “more pages” or “more AI text.” It is a dense, calm, visual control system where the user can see what changed, inspect why, decide what to do, and know exactly what will happen next.



---

## Appendix D — Full former Quant Lab/RBAC architecture and presentation

> Preserved source: `QUANT_LAB_ARCHITECTURE_RBAC_PRESENTATION_2026-10-18.md`. Historical statements are retained for traceability; the corrected access model in Sections 3–5 of this master document is authoritative.

# Unified Quant Lab Workspace
## Component Layout, Interaction Flow, RBAC Matrix, and Engineering Presentation Script

**Date:** 2026-10-18  
**Audience:** Engineering, product, AI platform, quantitative research, risk, and operations teams

## 1. Architecture decision

The Quant Lab should be one unified workspace for research, backtesting, model evaluation, scenario analysis, paper trading, and controlled promotion. It should not be a collection of separate text-heavy pages called AI Strategy, AI Signals, AI Backtesting, AI Research, and AI Intelligence.

The workspace should combine the strongest ideas from Bops AI and OpenBB:

- Bops supplies task ownership, specialist agents, task threads, approvals, progress, blockers, cancellation, resume, and handoff.
- OpenBB supplies composable widgets, structured context, reusable dashboard/App templates, provider metadata, live data surfaces, typed agent events, and AI-visible versus restricted components.
- Trading references supply deterministic runs, model lifecycle, risk gates, paper/live separation, execution evidence, and reconciliation.

The Quant Lab is not a live trading terminal. It may create a research conclusion, model artifact, scenario, or draft order. Any transition into paper or live execution must pass a separate promotion and risk workflow.

## 2. Quant Lab screen layout

### 2.1 Global application frame

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│ HOPEFX logo | Workspace: Quant Lab | Global search | Environment | Alerts   │
│ Account / desk context | Data health | AI state | User role | Help          │
├──────────────┬──────────────────────────────────────────────────────────────┤
│ Workspace    │                                                              │
│ rail         │                    QUANT LAB                                 │
│              │  [New research] [Open run] [Compare] [Promote] [Export]      │
│ Market       │                                                              │
│ Portfolio    │  ┌────────────────────────────────────────────────────────┐  │
│ Execution    │  │ Research task / run header                            │  │
│ Quant Lab    │  │ Status • owner • model/strategy • date • environment   │  │
│ Alerts       │  └────────────────────────────────────────────────────────┘  │
│              │                                                              │
│              │  Main analysis canvas                  Right context rail    │
│              │  ┌──────────────────────────────┐     ┌──────────────────┐  │
│              │  │ Chart / scenario visual      │     │ AI Copilot       │  │
│              │  │                              │     │ Bops task thread │  │
│              │  │                              │     │ evidence/actions │  │
│              │  └──────────────────────────────┘     └──────────────────┘  │
│              │  ┌──────────────┬───────────────┐     ┌──────────────────┐  │
│              │  │ Signals      │ Features      │     │ Run inspector    │  │
│              │  │ / forecasts  │ / data        │     │ parameters       │  │
│              │  ├──────────────┼───────────────┤     │ lineage          │  │
│              │  │ Risk         │ Trades/fills  │     │ approvals        │  │
│              │  │ / exposure   │ / outcomes    │     │ artifacts        │  │
│              │  └──────────────┴───────────────┘     └──────────────────┘  │
│              │                                                              │
│              │  Bottom event timeline / logs / run comparison              │
└──────────────┴──────────────────────────────────────────────────────────────┘
```

The layout is a dense terminal, not a document page. The user should be able to scan the current run, inspect the evidence, ask the AI a contextual question, and create the next controlled action without leaving the workspace.

### 2.2 Global workspace header

The header must remain visible while the user changes panels or scrolls through run details.

It contains:

- active workspace and saved layout;
- current account, desk, portfolio, or research scope;
- selected instrument or instrument basket;
- environment badge: Research, Backtest, Paper, Shadow, or Live reference;
- data freshness and provider status;
- model/strategy version;
- current task/run state;
- AI presence state;
- alert count and risk status;
- role and permission context.

The header must never show a decorative “Live” state without showing the source, timestamp, and whether the value is market-live, simulated, or merely a connected UI session.

### 2.3 Research task and run header

The run header is the persistent identity of the work being performed.

Required fields:

- task ID and run ID;
- user request or research question;
- normalized objective;
- owner and assigned specialist agents;
- strategy/model version;
- data snapshot and time range;
- environment;
- status;
- created, started, updated, and completed timestamps;
- current blocker or approval requirement;
- actions appropriate to the current state.

Example states:

```text
Draft
Planning
Awaiting data
Running
Awaiting approval
Completed
Failed
Cancelled
Resumable
Promoted to paper
Retired
```

### 2.4 Main analysis canvas

The central canvas changes based on the active mode.

#### Research mode

Show the research question, instrument/timeframe context, relevant charts, market regime, news or event context where permitted, selected features, and a structured AI finding.

The AI finding must be displayed as short structured blocks:

- finding;
- confidence;
- evidence;
- assumptions;
- uncertainty;
- recommended next step.

Do not render the answer as a long essay by default. The full reasoning and source details belong in expandable evidence panels.

#### Backtest mode

Show synchronized price and execution charts, equity curve, drawdown, exposure, trade markers, costs, slippage, and regime bands.

The user can open any trade marker to inspect:

- signal/model input;
- risk decision;
- order intent;
- simulated fill;
- resulting position;
- P&L contribution;
- whether the decision was model-generated, rule-based, or manually overridden.

#### Model evaluation mode

Show model versions side by side with:

- dataset and feature version;
- target or reward definition;
- training window;
- out-of-sample window;
- accuracy or task metrics;
- calibration/confidence;
- drawdown and risk metrics;
- turnover and transaction cost impact;
- regime-specific behavior;
- failure cases;
- deployment eligibility.

For RL, also show environment version, action space, reward configuration, episode metrics, constraint violations, and the difference between simulator and live execution assumptions.

#### Scenario mode

Allow the user to change assumptions without changing the canonical run:

- spread;
- slippage;
- fees;
- leverage;
- position size;
- stop/target assumptions;
- volatility/regime;
- date range;
- data source;
- execution delay.

A scenario is a child run with a new ID. It must not overwrite the source run.

### 2.5 Evidence and model-data panels

The lower analysis grid should contain compact, expandable panels:

| Panel | Purpose |
|---|---|
| Signals | Signal values, direction, strength, timestamp, source, and model version |
| Forecasts | Forecast range, horizon, confidence, calibration, and last update |
| Features | Feature values, transformations, missingness, normalization, and lineage |
| Regime | Current and historical market regime classification |
| Risk | Exposure, margin, drawdown, concentration, leverage, and policy breaches |
| Trades | Simulated or historical orders, fills, costs, slippage, and outcome |
| Portfolio impact | P&L, attribution, correlation, and account/portfolio effect |
| Data quality | Staleness, gaps, corrections, source conflicts, and missing values |
| Model health | Age, last inference, drift, error rate, and eligibility |
| Sources | Links to data snapshots, code/model versions, documents, and external evidence |

Every panel must declare:

- owner service;
- data source;
- timestamp;
- freshness threshold;
- user entitlement;
- whether it is AI-visible;
- whether it is authoritative or indicative.

### 2.6 Bops AI Copilot rail

The right rail is a task thread, not a generic chatbot.

It displays:

- the user’s research request;
- normalized intent;
- current plan;
- active specialist agent;
- progress steps;
- tools/data currently used;
- evidence collected;
- blockers;
- approvals;
- proposed next action;
- final result and artifacts.

The copilot can perform permitted read-only actions directly. It can prepare a backtest, scenario, model comparison, or draft order. It cannot promote a model, change risk policy, or submit a live order without the required role and explicit approval.

The copilot should stream typed events:

```text
status
plan_step
agent_assigned
tool_started
tool_completed
evidence_added
warning
approval_required
artifact_created
result_ready
error
```

This is the Bops task model combined with OpenBB-style structured context and event streaming.

### 2.7 Run inspector rail

The run inspector is a structured replacement for a long methodology page.

It contains collapsible groups:

- Objective;
- Inputs;
- Data and feature lineage;
- Strategy/model/policy;
- Parameters;
- Costs and execution assumptions;
- Risk configuration;
- Environment;
- Reproducibility manifest;
- Approvals;
- Artifacts;
- Promotion history;
- Audit events.

The inspector must support copyable run IDs and links to related runs, models, tasks, incidents, orders, and reports.

### 2.8 Bottom timeline and log drawer

The bottom drawer shows the lifecycle as a compact timeline:

```text
Request → Plan → Data loaded → Features built → Model run →
Risk evaluated → Results produced → Review → Approval → Paper/Live promotion
```

Each event opens its payload, source, actor, timestamp, and related artifact.

The event drawer must distinguish:

- user action;
- AI recommendation;
- specialist-agent action;
- deterministic service result;
- policy decision;
- external provider result;
- system error.

## 3. Quant Lab interaction flow

### Flow A: create a research task

1. User selects **New research**.
2. A compact intake drawer asks for the question, instruments, timeframe, account/portfolio scope, and desired output.
3. The user may start from a template such as Strategy Review, Signal Investigation, Model Comparison, Regime Analysis, or Risk Scenario.
4. Bops AI normalizes the request and shows the interpretation.
5. The user confirms or edits the interpretation.
6. The system creates a task ID and assigns a specialist agent or agent group.
7. The workspace opens the task thread and evidence canvas.

### Flow B: plan and data selection

1. The AI proposes a plan with numbered steps.
2. Each step shows the required data, tool, expected output, and estimated risk.
3. OpenBB-style widgets are selected based on the request and permissions.
4. The system shows data sources, freshness, entitlements, and gaps.
5. The user can remove a data source or constrain the scope.
6. If the request requires privileged data, the system displays an access boundary rather than silently failing.
7. The task becomes `Running` only after the plan is accepted.

### Flow C: run backtest or model evaluation

1. User selects a strategy/model version or asks the AI to compare candidates.
2. The system creates a run manifest containing data, features, costs, timeframe, capital, execution assumptions, and versions.
3. The run is queued and receives a stable run ID.
4. Progress is streamed into the Bops task thread.
5. The user can continue other work while the run executes.
6. The user can cancel if the run is cancellable.
7. Failed runs expose a structured reason and whether they can resume.
8. Completed runs open the result canvas and comparison tools.

### Flow D: inspect and compare results

1. The user opens two or more runs.
2. The system aligns chart timeframes and key metrics.
3. The user compares equity, drawdown, exposure, turnover, costs, regime performance, and failure cases.
4. The AI summarizes material differences with links to the underlying evidence.
5. The user can save a comparison as a research artifact.
6. The comparison does not automatically select a winner.

### Flow E: create a scenario

1. User chooses **Create scenario** from a canonical run.
2. The system copies the run manifest into a child scenario.
3. Editable assumptions are shown in a controlled drawer.
4. The user changes one or more assumptions.
5. A new child run is created and linked to its parent.
6. The result screen shows the delta from the parent run.
7. The system labels scenario results as simulated and does not change the canonical model or strategy.

### Flow F: paper promotion

1. User selects **Promote to paper**.
2. The system checks model/strategy version, risk policy, data readiness, account scope, and unresolved warnings.
3. The AI prepares a promotion package containing evidence, run history, assumptions, and expected risks.
4. The trader can submit the package if they have trader-level paper permission.
5. The system creates a paper deployment with a new deployment ID.
6. The deployment appears in monitoring with health, signals, proposed actions, and paper fills.
7. Any issue can pause the deployment without deleting its history.

### Flow G: live promotion

1. A user with live-promotion permission opens a completed paper deployment.
2. The system checks out-of-sample evidence, risk limits, data health, broker connectivity, reconciliation readiness, and approval policy.
3. Super Admin AI may prepare the package but cannot approve itself.
4. Required human approver reviews the before/after diff and evidence.
5. Approval is recorded with actor, role, timestamp, reason, and expiry if applicable.
6. The system deploys to live only after all gates pass.
7. The first live period is monitored with heightened alerts and rollback readiness.
8. Live results remain linked to the originating research task, model, strategy, and paper run.

### Flow H: ask Bops AI about a result

The user may ask:

> “Why did this model perform better in the Asian session but fail during high-volatility London opens?”

The AI should:

1. identify the active run and context;
2. retrieve permitted signals, regime, feature, trade, and data-quality panels;
3. assign research or risk specialists if needed;
4. stream progress in the task thread;
5. return a short finding with confidence;
6. cite the relevant chart windows, trades, and metrics;
7. disclose uncertainty and missing evidence;
8. offer a scenario or paper-test next step.

## 4. Exact RBAC model

### 4.1 Roles

The minimum role model is:

- **Trader:** works with only their own permitted accounts, portfolios, strategies, tasks, research, paper environments, and live trading actions.
- **Senior Trader / Desk Lead:** trader permissions plus shared desk scope, strategy review, desk-level limits, and peer approvals where policy allows.
- **Risk Officer:** read access to relevant users/accounts plus authority to approve, block, or modify risk controls within assigned scope; no unrestricted model deployment.
- **Quant Researcher:** research, backtest, feature, model experiment, and paper permissions; no live capital movement by default.
- **Super Admin:** platform-wide operational authority, user/role management, integrations, system risk policies, model governance, AI governance, and live deployment approval where policy assigns it.
- **Super Admin AI:** a service identity, not a human role. It can read and draft within explicitly granted scopes. It cannot self-approve or bypass human approval.
- **Auditor / Read-only Reviewer:** read-only access to explicitly assigned historical evidence and audit data; no execution or mutation.

The application should support scope attributes in addition to roles:

```text
tenant_id
organization_id
desk_id
user_id
account_id
portfolio_id
instrument_scope
strategy_scope
environment
risk_scope
```

A request is authorized only when both the role and the scope permit the action.

### 4.2 Permission levels

Use these action levels:

- **View:** read permitted data.
- **Analyze:** create read-only queries, charts, summaries, comparisons, and research tasks.
- **Create:** create drafts, experiments, scenarios, alerts, and paper runs.
- **Operate:** start, pause, resume, or stop permitted paper/live workflows within existing limits.
- **Approve:** approve a promotion, risk exception, policy change, or sensitive action.
- **Administer:** change users, permissions, policies, integrations, model registry, or platform configuration.
- **Emergency:** invoke kill switch, trading halt, emergency cancel, or account lock. This must be separately audited and policy-controlled.

### 4.3 RBAC matrix

| Capability | Trader | Senior Trader / Desk Lead | Risk Officer | Quant Researcher | Super Admin | Super Admin AI | Auditor |
|---|---|---|---|---|---|---|---|
| View own market data | View | View | View | View | View | View when granted | View when granted |
| View other traders’ market workspaces | No | Desk scope | Assigned scope | No by default | View | Only granted scope | Assigned historical scope |
| View own accounts/positions/orders | View | View | Assigned scope | No by default | View | Only granted scope | Historical only |
| View all accounts/positions/orders | No | Desk scope | Assigned risk scope | No | Admin scope | Only explicit task scope | Assigned audit scope |
| Create watchlists and layouts | Create | Create | Create | Create | Admin | No direct UI use | No |
| Create personal alerts | Create | Create | Create | Create | Admin | Draft only | No |
| Create desk/platform alerts | No | Desk scope | Risk scope | No | Admin | Draft only | No |
| Create research task | Analyze/Create | Analyze/Create | Analyze/Create | Analyze/Create | Admin | Yes as delegated | No |
| Assign specialist AI agents | No | Desk scope if enabled | Risk scope if enabled | Research scope | Admin | Can recommend/route only | No |
| View own research data | View/Analyze | Desk scope | Assigned scope | Research scope | Admin | Granted task scope | Assigned scope |
| View all research data | No | Desk scope | Assigned scope | No by default | Admin | Only explicit task scope | Assigned historical scope |
| Create backtest | Create | Create | Analyze | Create | Admin | Yes when delegated | No |
| Run scenario analysis | Create | Create | Analyze | Create | Admin | Yes when delegated | No |
| Compare model/strategy runs | Own scope | Desk scope | Assigned scope | Research scope | Admin | Yes when delegated | Assigned scope |
| Export research artifacts | Own scope | Desk scope | Assigned scope | Research scope | Admin | No direct export without task permission | Assigned scope |
| Create ML experiment | No by default | Desk scope if enabled | No | Create | Admin | Draft only | No |
| Create RL experiment | No | No by default | No | Create in sandbox | Admin | Draft/execute only in sandbox | No |
| Register model artifact | No | No | Review only | Create draft | Admin | Draft only | No |
| Approve model registration | No | No | Assigned scope | No | Approve | Never self-approve | No |
| Start paper deployment | Own approved strategy if enabled | Desk scope | Review | Own research scope | Admin | Can prepare/start only when policy allows | No |
| Pause own paper deployment | Operate | Operate | Operate assigned scope | Operate own scope | Admin | Can recommend/pause when explicitly delegated | No |
| Start live deployment | No by default | Only if policy explicitly permits | Approval/review | No | Approve/Admin | Never autonomously | No |
| Pause live deployment | Own permitted strategy if policy allows | Desk scope | Risk scope | No by default | Admin | Can recommend; emergency action only if separately granted | No |
| Submit live order | Own permitted account and instruments | Desk scope | No by default | No | Admin only when explicitly assigned | Never autonomously | No |
| Cancel/replace live order | Own permitted order scope | Desk scope | Risk emergency scope | No | Admin policy scope | Never autonomously | No |
| Change personal strategy parameters | Draft/Create | Desk review | No | Research scope | Admin | Draft only | No |
| Change live strategy parameters | No by default | Approval required | Review/approve risk impact | No | Approve/Admin | Draft diff only | No |
| View risk limits | Own scope | Desk scope | Assigned/global scope | Research constraints only | Admin | Only granted scope | Assigned scope |
| Change personal risk preferences | Create request | Desk request | Review | No | Admin policy | Draft only | No |
| Change desk/account risk policy | No | Request only | Approve assigned scope | No | Admin | Draft recommendation only | No |
| Change global risk policy | No | No | Recommend/review | No | Admin with approval | Never self-approve | No |
| Trigger emergency kill switch | No | Desk scope if assigned | Assigned risk scope | No | Admin/Emergency | Recommend or execute only if separately configured | No |
| View model registry | No by default | Desk scope | Assigned risk scope | Research scope | Admin | Granted scope | Historical scope |
| Promote model to paper | No | Desk review | Approve risk scope | Request | Admin | Draft package only | No |
| Promote model to live | No | Request/review | Risk approval | No | Approve/Admin | Never self-approve | No |
| Roll back model deployment | No | Desk request | Risk scope | No | Admin | Recommend; execute only if delegated | No |
| View model drift/health | Own deployed models | Desk scope | Risk scope | Research scope | Admin | Granted scope | Historical scope |
| Change model/prompt/tool policy | No | No | Review impact | No | Admin | No direct policy mutation | No |
| View AI task thread | Own tasks | Desk scope | Assigned risk tasks | Own research tasks | Admin | Own execution context | Assigned historical scope |
| Cancel/resume own task | Operate own | Desk scope | Assigned scope | Own scope | Admin | Within delegated task | No |
| Handoff task to specialist | No by default | Desk scope | Assigned scope | Research scope | Admin | Yes within task policy | No |
| View platform incidents | No | Desk incidents | Risk incidents | Model incidents | Admin | Granted incident scope | Historical scope |
| Create incident | Create assigned scope | Create desk scope | Create risk scope | Create model/data scope | Admin | Draft/raise | No |
| Resolve incident | No | Desk scope | Assigned risk scope | Assigned model scope | Admin | Recommend remediation | No |
| Manage users and roles | No | No | No | No | Admin | No | No |
| Manage broker/data integrations | No | No | Review | No | Admin | Diagnose/draft only | No |
| View audit events | Own actions only | Desk scope | Risk scope | Research/model scope | Admin | Own task events only | Assigned audit scope |
| Export audit evidence | No | No | Assigned scope | No | Admin | No direct export | Assigned scope |

### 4.4 Super Admin AI permission rule

Super Admin AI is not equivalent to Super Admin. It is a constrained service identity.

By default, it may:

- read system health, model status, data quality, incidents, and audit information within its assigned scope;
- compare runs and configurations;
- draft risk or configuration changes;
- prepare approval packages;
- recommend remediation;
- open or update an internal task;
- pause a non-destructive diagnostic task.

By default, it may not:

- create or remove users;
- change permissions;
- alter global risk policy;
- promote or retire a live model;
- submit, cancel, or modify live orders;
- rotate or expose secrets;
- change production prompts/tools/policies;
- approve its own recommendation;
- bypass kill switches or reconciliation.

Any exceptional service permission must be explicit, narrowly scoped, time-limited, separately logged, and protected by a human or policy approval gate.

## 5. Required backend contracts

The UI cannot enforce this architecture alone. Engineering should implement shared backend contracts for:

### Task

```text
id
request
normalized_intent
owner_user_id
owner_agent_id
scope
status
plan[]
assigned_agents[]
required_approvals[]
blockers[]
evidence_ids[]
artifact_ids[]
created_at
updated_at
completed_at
```

### Run

```text
id
parent_run_id
research_task_id
environment
instrument_scope
data_snapshot_id
feature_set_version
strategy_version
model_version
rl_policy_version
parameters
cost_assumptions
risk_configuration
status
metrics
artifact_ids[]
reproducibility_manifest
created_by
approved_by[]
```

### Event

```text
id
entity_type
entity_id
event_type
actor_type
actor_id
scope
payload
source_service
created_at
correlation_id
idempotency_key
```

### Approval

```text
id
action_type
entity_id
requested_by
required_role
scope
before_state
after_state
evidence_ids[]
status
approved_by
approved_at
expires_at
reason
```

### Entitlement

```text
subject_id
subject_type
role
scope_type
scope_id
permission
environment
instrument_scope
expires_at
created_by
```

## 6. Engineering presentation script

### Slide 1 — The problem

“Today, HOPEFX has visual ambition, but the product is still organized too much like a set of pages explaining AI capabilities. The experience is fragmented, text-heavy, and too basic for the institutional trading platform we are trying to build.

The problem is not that we need more paragraphs or more decorative effects. The problem is that the product does not yet present the complete trading and AI lifecycle as one coherent operating environment.”

### Slide 2 — The product correction

“HOPEFX is not a private AI demo. It is a multi-user trading platform.

Traders need a focused workspace for markets, portfolios, risk, research, paper trading, live orders, and personal AI assistance. Super Admin needs a separate control plane for platform operations, users, policies, models, ML/RL, integrations, audit, and privileged AI operations.

The visual identity can be shared, but the data, actions, permissions, and workflows cannot be mixed.”

### Slide 3 — What we learned from Bops AI

“Bops gives us the missing operating model.

An AI request becomes a durable task thread. It has an owner, a plan, specialist agents, tools, progress, blockers, approvals, artifacts, and an outcome. Tasks can be paused, cancelled, resumed, and handed off.

This is what our AI pages are missing. We need a task system underneath the visual AI presence.”

### Slide 4 — What we learned from OpenBB

“OpenBB gives us the research-workspace model.

Instead of building separate pages for every data type, we compose a workspace from widgets. Each widget declares its data source, parameters, freshness, permissions, and AI visibility.

The user can investigate a question with synchronized charts, tables, risk views, signals, features, and evidence. The AI receives that structured workspace context instead of guessing from a blank chat page.”

### Slide 5 — The unified Quant Lab

“The Quant Lab is where research, backtesting, model evaluation, scenario analysis, paper trading, and promotion meet.

It is not a document page. It is a dense terminal: a main analysis canvas, evidence panels, a Bops task thread, a run inspector, and a bottom event timeline.

The user should be able to see the current run, understand its evidence, ask the AI a contextual question, compare results, and create the next controlled action without losing context.”

### Slide 6 — What gets consolidated

“We are consolidating by job-to-be-done instead of by backend feature name.

Portfolio, positions, orders, P&L, and risk become one Portfolio & Execution workspace.

Market, watchlists, alerts, news, and signals become Market Intelligence.

Research, backtests, models, features, scenarios, and strategy runs become Quant Lab.

AI becomes a contextual copilot layer within these workspaces, not another isolated page.”

### Slide 7 — What remains separate

“Some boundaries must remain separate.

Research is not live execution. A model output is not an order authorization. A trader workspace is not a Super Admin control plane. Model development is not model deployment. AI recommendations are not policy changes.

These boundaries must exist in the backend, not only in the navigation.”

### Slide 8 — The trading lifecycle

“The system must represent the full lifecycle.

A research idea becomes a run. A run produces evidence. Evidence can support a paper deployment. Paper results can support a reviewed live promotion. Live orders pass through risk, execution, broker acknowledgement, fills, reconciliation, and portfolio impact.

Every step must have an ID, state, owner, timestamp, evidence, and recovery path.”

### Slide 9 — ML and RL lifecycle

“ML and RL cannot be a prediction card.

We need dataset and feature versions, training or RL episodes, evaluation, stress testing, model registration, paper or shadow deployment, approval, live deployment, monitoring, drift detection, rollback, and retirement.

RL also needs an explicit environment, action space, reward definition, constraint report, and a clear warning that a training simulator is not the live market.”

### Slide 10 — Trader AI versus Super Admin AI

“Trader AI should explain the trader’s instruments, positions, risk, signals, and research. It can propose a scenario, backtest, alert, or draft order.

Super Admin AI can inspect platform health, model health, system risk, incidents, data providers, and audit events. It can prepare diagnostics and approval packages.

Neither AI should silently take privileged actions. Super Admin AI is a constrained service identity and cannot approve its own changes.”

### Slide 11 — Visual design direction

“The visual direction is an institutional dark terminal: dense, calm, numeric, resizable, and evidence-first.

The humanoid AI head and breathing background provide presence and identity. The head can show listening, processing, speaking, waiting, warning, and completion.

But the visual layer is not the source of truth. Every animated state must have a clear operational equivalent in text, status, event, and control.”

### Slide 12 — RBAC and security

“RBAC is not an afterthought.

Every request is evaluated against role and scope: tenant, desk, user, account, portfolio, instrument, strategy, and environment.

Traders can work within their own scope. Desk leads and risk officers receive controlled broader scope. Quant researchers can build and test but do not receive live capital authority by default. Super Admin controls the platform. Super Admin AI receives only explicit delegated permissions and cannot self-approve.”

### Slide 13 — Backend contracts

“The frontend needs shared contracts for Task, Run, Event, Approval, and Entitlement.

Without these contracts, every page will invent its own local state and the product will keep looking like a collection of prototypes.

With them, the trader terminal, Quant Lab, Super Admin console, AI task thread, and audit system can all describe the same underlying truth.”

### Slide 14 — Delivery sequence

“We should build in phases.

First, establish the shell, roles, permissions, IDs, events, and consolidated workspaces.

Second, build the trader lifecycle: portfolio, risk, order entry, live state, and post-trade review.

Third, connect Bops AI as the contextual copilot.

Fourth, build Quant Lab and model operations.

Fifth, build the Super Admin control plane and AI governance.

Finally, harden the system with replay, permission testing, failure testing, shadow deployments, and a controlled pilot.”

### Slide 15 — Acceptance test

“The product is ready for the next stage when a trader can ask a difficult question, see what the AI understood, inspect the plan and evidence, run a reproducible analysis, compare results, create a controlled paper action, and understand exactly why a live action is allowed or blocked.

For Super Admin, the acceptance test is whether platform, risk, model, data, AI, and incident operations can be managed with the correct permissions, approvals, evidence, and recovery behavior.

The goal is not an AI-looking dashboard. The goal is a trustworthy institutional operating environment.”

## 7. Engineering acceptance criteria

The Quant Lab redesign is acceptable only if:

1. Research, backtest, model, scenario, and paper workflows share stable task/run IDs.
2. The Bops task thread displays plan, agent ownership, progress, evidence, blockers, approvals, and outcome.
3. OpenBB-style widgets declare source, freshness, scope, parameters, and AI visibility.
4. Traders cannot access Super Admin AI operations through UI, API, or direct route manipulation.
5. Super Admin AI cannot self-approve privileged changes.
6. Backtest, paper, shadow, and live environments are visibly and technically distinct.
7. Model and RL outputs include versions, lineage, evaluation evidence, and deployment state.
8. Live execution requires risk validation, approval where required, idempotency, reconciliation, and audit.
9. Every critical action has cancel, failure, recovery, or rollback behavior.
10. The user can complete the primary workflow without reading long explanatory pages.
11. The humanoid AI presence remains useful but never replaces operational evidence.
12. The main screen feels like a professional decision terminal rather than a marketing or documentation page.



---

## Appendix E — Full former branch-aware truth audit

> Preserved source: `MASTER_REPOSITORY_TRUTH_AUDIT_V2_2026-10-18.md`. Historical statements are retained for traceability; the corrected access model in Sections 3–5 of this master document is authoritative.

# HOPEFX Master Repository Truth Audit — Branch-Aware Edition

**Date:** 2026-10-18  
**Scope:** `main`, all fetched remote branches, frontend, backend, trading lifecycle, AI/ML/RL, admin/security, tests, deployments, documents, and reference work

## Executive truth

The earlier architecture documents were too narrow. HOPEFX is a large platform with substantially more than the visible AI pages. It contains:

- a FastAPI trading and operations backend;
- a large React application;
- a second legacy dashboard client;
- a mobile client;
- paper and live trading engines;
- market-data, broker, OMS, risk, reconciliation, backtesting, replay, and portfolio systems;
- ML, RL, online learning, model registry, research, and explainability systems;
- Bops-like agent, task, job, memory, approval, and tool-governance foundations;
- Super Admin operations, audit, incident, observability, KYC, billing, whitelabel, and account systems;
- multiple active branches containing more mature workspace, operational-control, execution-kit, attestation, concurrency, and verification work than exists on `main`.

The inconvenient truth is not that the repository is small. It is that the repository is **large, capable, and fragmented**. It has several competing runtime paths and several generations of product structure. The current product therefore hides capability and sometimes displays a capability catalogue where the user expects an operating system.

The correct goal is not to make every screen uncontrolled or to turn every metric into a button. The correct goal is:

> Every user-facing capability must either perform a real, bounded operation; open the real operational record and its next action; or be clearly marked as unavailable, simulated, draft, or evidence-only. No dead read-only façade, fake button, or decorative intelligence claim should remain.

Money-moving, destructive, privileged, and production-changing actions still require risk gates, permissions, step-up authentication, approval, idempotency, and audit. That is what makes the system mature rather than reckless.

## 1. Branch inventory and what each branch adds

The audited checkout was on `main` at `83e76bb73` (`Document guarded ML retraining result`). The fetched remote branches were:

| Branch | Relationship to `main` | Significant branch-only direction | Truth status |
|---|---:|---|---|
| `origin/arena/340fc2bc-hopefx-ai-trading` | 284 commits ahead, 0 behind | AI Hub workspaces, operational page census, live-board proofs, drill-throughs, records that act in place, assistant subagents, job runner, execution kits, visual/design research, full-suite evidence | Major active product-development line; not in `main` |
| `origin/arena/ba94b376-hopefx-ai-trading` | 135 commits ahead, 2 behind | private-runtime attestation, pre-trade limits, trade blotter operations, step-up/2FA controls, saved views, device/geospatial operations, evidence inspector, incident operations, theme/accessibility repair | Major hardening and operational-control line; not in `main` |
| `origin/codex/scale-concurrency-20261013` | 66 commits ahead, 2 behind | serialized support ownership, AI job liveness/cancellation, concurrency and ownership controls | Focused runtime reliability line; not in `main` |
| `origin/feature/kit-console-identity` | 4 commits ahead, 0 behind | full execution-kit digest identity and workspace/capability identity work | Small execution-integrity line; not in `main` |
| `origin/feature/kit-manifest-api` | 1 commit ahead, 0 behind | pinned synthetic execution-kit manifest bridge and digest/provenance fields | Small manifest/provenance line; not in `main` |
| `origin/gh-pages` | Documentation/deployment branch | MkDocs publication output | Documentation artifact, not application runtime |

### 1.1 Arena workspace branch

The arena branch is especially important because it directly addresses the owner’s complaint that the application is too static and too fragmented. Its commit trail includes:

- “Three hubs become workspaces”;
- “the census stops calling working controls dead”;
- “the whole application measured at once — 98 routes, 96 boards, none blind”;
- operational surfaces for dashboard, portfolio, orders, alerts, replay, P&L, intelligence, nuclear, settings, master control, observability, TCA, transparency, copy-trading, academy, prop firm, and sub-accounts;
- a bounded runner and reviewed handler releases;
- AI Hub voice lifecycle and gold-head work;
- AI Hub action lifecycle and trust surface;
- live-board and browser evidence;
- execution-kit identity and capability verification;
- extensive research on Bops, APEX UI, OpenTerminal, ManimGX, spatial interaction, voice, visual systems, accessibility, and browser/device behavior.

This means the earlier review undercounted the maturity of the work that exists in branches. It does **not** mean those changes are part of the production baseline. Branch work must be treated as a candidate product line until merged, dependency-checked, tested, and deployed.

### 1.2 Hardening and operational-control branch

The second arena branch adds a different class of maturity:

- pre-trade limit records;
- an operable trade blotter without broadening close scope;
- step-up authentication and second-factor evidence;
- durable pre-trade decisions;
- evidence inspector and saved views;
- device, location, and geospatial control paths;
- incident/review surfaces where a control records what it actually did;
- private runtime attestation;
- contract and storage repairs;
- access/revocation/readiness fixes;
- light/dark theme repairs and visual quality measurement;
- operational acceptance evidence.

This branch should be considered a serious source of security and control-plane requirements for the final architecture.

### 1.3 Execution-kit feature branches

The execution-kit branches add a provenance layer that was missing from earlier documents:

- job type maps to a pinned execution kit;
- the kit is associated with a repository and commit/digest identity;
- manifests can be inspected and verified;
- the runtime can distinguish a synthetic kit from an attested private runner;
- job results can be linked back to the exact executable identity.

For an AI platform that can train, research, operate, or change production state, this is essential. A task should not only say “model run completed.” It should say which code, image, manifest, runner, data snapshot, model, and permissions produced the result.

### 1.4 Concurrency and liveness branch

The concurrency branch addresses the fact that a job that cannot be observed, cancelled, resumed, or assigned to the correct operator is not a mature operation.

Its requirements should be included in the final Bops-style task contract:

- bounded concurrency;
- per-operator ownership;
- liveness and cancellation;
- task status that distinguishes queued, running, partial, succeeded, failed, cancelled, and timed out;
- no cross-operator cancellation;
- evidence that a job was actually executed by the declared runner.

## 2. The platform surface that was previously missed

### Trader and customer surfaces

The repository includes dashboard, trading terminal, portfolio, orders, positions, watchlists, alerts, calendar, P&L, performance, risk calculator, copy trading, signals, marketplace, teams, affiliate, wallet, sub-accounts, elite plans, onboarding, KYC, support, academy, chat, mobile, and pricing/billing.

These are not merely screens around AI. They define the actual customer platform and must be part of the AI operating model.

### AI and intelligence surfaces

The AI surface includes:

- AI Assistant;
- AI Core;
- AI Intelligence/Command Center;
- AI Strategy Generator;
- Strategy Builder;
- AI Chart and Chart Dashboard;
- Pattern Detector;
- Nuclear/Geopolitical AI;
- Research and Replay;
- ML Ops;
- model registry;
- agent departments;
- task/job runner;
- memory and provenance;
- spatial/presence surfaces;
- voice and media surfaces;
- evidence and review surfaces.

The problem is not a shortage of AI names. The problem is that these surfaces need one hierarchy:

```text
AI Hub / Situation Room
  ├─ Trader Workspaces
  │   ├─ Market Intelligence
  │   ├─ Portfolio & Execution
  │   ├─ Quant Lab
  │   └─ Post-Trade Learning
  ├─ Super Admin Operations
  │   ├─ Platform Health
  │   ├─ Model and AI Governance
  │   ├─ Risk and Interventions
  │   ├─ Users/Entitlements/KYC
  │   └─ Incidents and Recovery
  └─ Shared AI Runtime
      ├─ Tasks and specialist agents
      ├─ Evidence and provenance
      ├─ Approvals and step-up
      ├─ Execution kits
      ├─ Memory and continuity
      └─ Live visual/voice presence
```

### Operational surfaces

The branch work shows that many pages should not be “read-only.” They should be record-centered workspaces:

- a dashboard record opens its source and next action;
- an order opens its gate, size, lifecycle, and cancel/replace controls;
- an alert opens its rule, account, trigger history, and acknowledge/disable action;
- a replay opens its session, result, divergence, and rerun action;
- an ML run opens its artifact, evidence, promotion state, and rollback path;
- a Super Admin finding opens its evidence, owner, remediation, approval, and verification;
- a device or location record opens authorization, current state, command, and audit trail;
- an incident opens containment, acknowledgement, communication, recovery, and review.

This is the correct interpretation of the owner’s “I do not want read-only.” The product should be **operational**, not reckless.

## 3. Read-only elimination standard

The following statuses must be used consistently in the code, API, and UI:

### A. Operative

A real action exists and is authorized. The UI must show:

- action name;
- actor and scope;
- preconditions;
- confirmation/step-up requirement;
- request ID/idempotency key;
- progress or lifecycle state;
- resulting record;
- audit event;
- recovery/cancel/rollback where relevant.

### B. Governed draft

The AI can prepare the operation but cannot execute it until the required human or policy gate passes. The UI must show:

- draft payload;
- evidence;
- affected scope;
- before/after diff;
- approval requirements;
- execute button only for an authorized approver;
- expiry and cancellation.

### C. Evidence surface

Some screens should remain non-mutating because they are evidence, history, telemetry, or audit. They must still be operationally useful. They require:

- source and timestamp;
- freshness;
- owning service;
- related entity link;
- “open investigation,” “create task,” “compare,” “export evidence,” or “request action” where appropriate.

Evidence is not a dead end.

### D. Simulated or shadow operation

A simulation must have a real runner and a real result. It must show:

- simulation ID;
- environment;
- assumptions;
- generated orders/actions;
- expected effects;
- comparison with the parent/live record;
- explicit “not sent to venue” label.

### E. Unavailable

If a provider, model, store, or runner is missing, the UI must say why and offer:

- retry;
- configure;
- request access;
- create a task;
- view the last known evidence;
- open the incident.

It must not render a successful-looking empty card.

### F. Illustrative/prototype

Prototype visuals are allowed during design, but they must be visibly labelled and must not use live-looking labels such as `LIVE TICKS`, `MODEL CONSENSUS 82%`, or `complete` without authoritative data.

## 4. What “executable AI” means in HOPEFX

The AI should be capable of operating the platform through governed tools, not merely discussing it.

### Trader AI may

- inspect permitted markets, positions, orders, risk, signals, research, and model evidence;
- create and run a backtest or scenario;
- compare model/strategy runs;
- create alerts and watchlist changes;
- draft a journal entry or trade thesis;
- start/pause/resume permitted paper workflows;
- prepare a draft order;
- explain why an order is blocked;
- request or prepare an approval package.

### Trader AI may not silently

- submit or resize a live order;
- cancel another user’s order;
- change risk limits;
- promote a model to live;
- bypass a stale-data, kill-switch, or reconciliation block.

### Super Admin AI may

- inspect platform health, incidents, data health, model health, AI-provider health, audit events, and execution-kit identity;
- correlate failures across services;
- open incidents and assign tasks;
- create remediation drafts;
- prepare configuration/policy diffs;
- prepare model promotion/rollback packages;
- run approved diagnostics and bounded jobs;
- operate devices or infrastructure only with explicit scope, step-up, and approval.

### Super Admin AI may not silently

- change users or roles;
- change global risk policy;
- deploy or retire a production model;
- mutate production prompts/tools/policies;
- expose secrets;
- execute a self-authored repair;
- approve its own proposal;
- bypass the emergency stop or reconciliation state.

The branch work makes this model stronger: a governed AI action should identify the action, operator, execution kit, digest, permissions, evidence, approval, and result.

## 5. Scientific and live-breathing AI interface

The user’s “breathing background” should be specified as a scientific operational visualization, not a generic animated wallpaper.

### 5.1 Layered scene model

```text
Layer 0 — Instrument ground
  Dark navy/black terminal surface, fine grid, horizon lines, restrained depth.

Layer 1 — Live data field
  Time-series particles, flowing vectors, market regime bands, volatility field,
  order-flow density, data freshness pulse, and provider health.

Layer 2 — Intelligence field
  Model ensemble nodes, feature relationships, agent task graph, uncertainty
  contours, evidence links, and confidence/abstention states.

Layer 3 — Humanoid AI head
  Human-like face/head or bust with expression and state transitions:
  listening, parsing, researching, comparing, waiting, warning, proposing,
  approved, executing, reconciling, completed, blocked, and failed.

Layer 4 — Operational overlays
  Task progress, approval card, risk gate, action preview, execution status,
  source timestamps, and user controls.

Layer 5 — Accessibility and truth layer
  Text equivalents, reduced-motion mode, high-contrast state, keyboard controls,
  provenance labels, and explicit simulated/unavailable states.
```

### 5.2 State-driven breathing behavior

The background should change because the system changed:

| System event | Visual behavior | Operational equivalent |
|---|---|---|
| AI listening | slower inhale/exhale, head gaze settles | microphone/input state |
| Task parsing | neural lines assemble around intent | normalized request |
| Specialist handoff | signal path branches to agent node | assigned agent |
| Data loading | field flows toward selected instrument | data source/progress |
| Model inference | node field pulses with confidence band | model/version/timestamp |
| Evidence conflict | layers split or flicker amber | conflict/warning panel |
| Risk block | pulse compresses and shifts red | blocked action + reason |
| Approval pending | head waits, field holds | approval card |
| Executing | controlled forward flow, not frantic motion | request/order lifecycle |
| Partial fill | localized pulse at affected instrument | fill record |
| Reconciliation | field aligns against broker/account state | reconciliation result |
| Completed | calm orbit settles | result/artifact |
| Failed | motion decays and opens incident path | error/recovery task |

No animation may imply intelligence that is not backed by a real event. If the event stream is unavailable, the scene must fall back to an honest inactive/degraded state.

### 5.3 Scientific displays that add real value

The AI workspace should support scientific visual layers such as:

- uncertainty bands rather than single confidence numbers;
- feature contribution maps with data provenance;
- model disagreement and ensemble dispersion;
- regime transition field;
- causal/evidence graph where causal language is justified;
- order-flow and microstructure field;
- time-to-event and hazard-style alert surfaces;
- task dependency graph;
- execution latency and slippage distribution;
- data freshness and missingness topology;
- model drift trajectory;
- counterfactual scenario layers;
- replay timeline with first divergence marker;
- human-versus-AI decision comparison;
- confidence calibration and abstention map.

The scientific layer must distinguish measurement, inference, hypothesis, and visual metaphor.

## 6. Intelligence benchmark: what “smarter” means

The platform should not compare itself to other AIs using generic claims such as “more intelligent.” It should benchmark concrete operational intelligence.

### Dimension 1 — Grounding

Can the AI identify the current user, account, instrument, task, data timestamp, model version, and permissions without guessing?

**HOPEFX requirement:** every response and action carries source, scope, timestamp, and provenance.

### Dimension 2 — Tool competence

Can the AI use the right tool, pass correct parameters, inspect the result, and recover from failure?

**HOPEFX requirement:** typed tools, bounded execution, permission checks, retries, idempotency, and tool-result evidence.

### Dimension 3 — Long-running task competence

Can the AI create a task, assign specialists, show progress, handle blockers, cancel, resume, and produce artifacts?

**HOPEFX requirement:** Bops-style task lifecycle with durable ownership and execution-kit identity.

### Dimension 4 — Scientific reasoning

Can the AI distinguish data from hypothesis, explain uncertainty, compare models, cite evidence, detect leakage, and refuse unsupported conclusions?

**HOPEFX requirement:** evidence graph, model/data lineage, confidence calibration, abstention, and first-divergence explanations.

### Dimension 5 — Operational intelligence

Can the AI do more than describe? Can it create alerts, run research, start a paper task, prepare a controlled action, open an incident, or initiate recovery?

**HOPEFX requirement:** every non-read-only claim maps to a real action, gate, result, and audit record.

### Dimension 6 — Safety intelligence

Can the AI recognize uncertainty, stop, ask for approval, respect scope, and avoid self-authorization?

**HOPEFX requirement:** fail-closed gates, separation of duties, step-up, kill switch, reconciliation, and no self-approval.

### Dimension 7 — Continuity

Can the AI remember approved context, preserve task history, connect related runs, and resume work after a session or deployment interruption?

**HOPEFX requirement:** durable task/run/event/memory records with operator scope and provenance digests.

### Dimension 8 — Multimodal presence

Can the AI communicate through text, voice, visual state, charts, and scientific displays without confusing presentation with truth?

**HOPEFX requirement:** event-backed humanoid presence with accessible text equivalents and degraded-mode honesty.

### Dimension 9 — Multi-agent cooperation

Can specialists disagree productively, hand work off, cite evidence, and return a synthesized answer?

**HOPEFX requirement:** explicit agent identity, role, scope, handoff, disagreement, and synthesis record.

### Dimension 10 — Learning and evolution

Can the system measure its own failure, propose improvements, run tests, obtain approvals, and deploy a verified change?

**HOPEFX requirement:** findings → proposal → review → approval quorum → attested execution kit → verification → rollback.

This benchmark is more useful than comparing model names. It can be tested with scenarios and scored against evidence.

## 7. Current intelligence gaps

The repository already has important foundations, but the following gaps remain:

1. The AI Assistant is contextual chat, not yet a single durable operator task spine.
2. AI Hub is partly an index/navigation layer on `main`, while the arena branch contains a more advanced workspace direction.
3. Many actions exist in backend code but are not composed into user-visible end-to-end workflows.
4. Some screens show evidence but do not offer the next operational action.
5. Some pages expose controls that are local, illustrative, or not persistently wired.
6. Model/RL presence is broader than measured influence. Model files and routes are not proof of intelligence.
7. Execution paths are plural, and risk controls differ by path.
8. The current checked-out model evidence does not certify a usable directional edge.
9. RBAC and tenant scope are not proven consistently across every route, client, and mutation.
10. Job durability, cancellation, liveness, and execution identity are stronger on branches than on `main`.
11. Scientific visualization is not yet consistently tied to event-backed intelligence state.
12. The legacy dashboard and mobile client have not been audited to the same depth as the canonical frontend.

## 8. Corrected product architecture

### Product of record

Use `frontend/` as the primary web product. Treat `dashboard/` and `mobile-app/` as separate clients that must either:

- be brought under the same domain contracts and verified for parity; or
- be frozen as compatibility clients with explicit ownership and release rules.

### Runtime of record

Select and name:

- one paper/research runtime;
- one live execution runtime;
- one AI job runner;
- one deployment/attestation path;
- one kill-switch and reconciliation contract.

Alternative runtimes can remain in the repository for experiments, but must not be described as one production pipeline.

### Workspace of record

Build the product around four operational workspaces:

1. **AI Situation Room:** live system state, task ownership, brief, alerts, evidence conflicts, approvals, and safe next actions.
2. **Trader Terminal:** market intelligence, portfolio, risk, orders, positions, alerts, and post-trade learning.
3. **Quant Lab:** research, backtests, ML/RL, scenarios, model comparison, paper promotion, and artifacts.
4. **Super Admin Operations:** platform, users, policies, broker/data providers, model governance, incidents, devices, execution kits, audit, and recovery.

### Shared execution contract

Every operation must connect:

```text
Intent
  → Scope and permission
  → Plan
  → Evidence/data
  → Approval/step-up if required
  → Execution kit and runner identity
  → Progress/liveness
  → Result/state transition
  → Reconciliation
  → Audit and artifact
  → Recovery/rollback
```

## 9. Priority plan

### P0 — Branch and runtime truth

- Decide which arena branch work is the intended product line.
- Merge by capability group, not by blindly merging hundreds of commits.
- Create a branch reconciliation table with commit, feature, tests, dependencies, migration impact, and deployment status.
- Select the authoritative paper/live/job runtimes.
- Keep live capital disabled until the active execution path is risk-complete.

### P1 — Turn every visible surface into an operational surface

- Run an operation census over all routes and boards.
- For every panel, identify its source, owner, state, and next action.
- Add detail/drill-through for every consequential record.
- Replace dead buttons and local fake controls with real API mutations or remove them.
- Add task creation, incident creation, evidence export, compare, retry, configure, or approval actions to evidence-only panels where appropriate.

### P1 — Make branch execution work authoritative

- Bring execution-kit identity, digest, manifest, runner attestation, and job result into the Task/Run record.
- Bring liveness, cancellation, bounded concurrency, and operator ownership into AI jobs.
- Bring step-up and durable approval evidence into privileged controls.
- Bring pre-trade decision persistence and trade blotter operations into the canonical execution path.

### P1 — Correct trading safety

- Put risk, sizing, stop/target protection, stale-data checks, pause/kill switch, idempotency, and reconciliation on the actual path that runs.
- Remove or isolate direct-broker fallbacks that bypass canonical controls.
- Add failure-injection tests for broker timeout, process crash, fill uncertainty, state-store outage, and reconciliation mismatch.

### P2 — Build the living scientific AI layer

- Create a real event stream for task, model, data, risk, approval, execution, and reconciliation state.
- Bind the humanoid head and breathing field to those events.
- Add scientific layers for uncertainty, disagreement, evidence, feature lineage, drift, replay, and scenario comparison.
- Preserve reduced-motion, text, keyboard, and no-WebGL fallback.

### P2 — Benchmark intelligence

- Create scenario suites for grounding, tool use, task completion, scientific reasoning, safety, continuity, multi-agent cooperation, and evolution.
- Score the system on successful, evidence-backed outcomes—not visual animation or response length.
- Compare external AI patterns by capability dimension and identify the missing component.

### P3 — Consolidate documentation

Maintain one canonical status document with these fields for every capability:

```text
capability_id
product_area
owner
source_files
api_or_event_contract
branch
commit
status: implemented | verified | partial | draft | simulated | unavailable | retired
operator_action
permission_scope
approval_requirement
runtime_dependency
test_evidence
deployment_evidence
last_verified_at
known_gaps
```

## 10. Owner-facing conclusion

Your concern was correct. The previous documentation was not wrong about the direction, but it was incomplete because it mainly inspected the current AI pages and the current `main` checkout. The branches contain additional work that materially changes the product story, especially around workspaces, operational controls, execution-kit identity, liveness, attestation, and evidence.

The final HOPEFX should feel alive because the system is actually doing things:

- tasks move;
- agents hand off;
- models load and disclose their state;
- evidence arrives;
- risk gates open or block;
- approvals wait;
- orders progress;
- fills reconcile;
- incidents appear;
- workflows can be cancelled and resumed;
- the AI head and background reflect those real transitions.

That is the difference between a premium intelligence operating environment and a static dashboard with AI decoration.

