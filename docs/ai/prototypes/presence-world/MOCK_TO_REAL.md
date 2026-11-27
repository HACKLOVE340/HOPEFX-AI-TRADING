# Presence world prototype: mock value to real source map (2026-11-27)

PRIVATE REVIEW ONLY: the built page embeds Mixamo-derived models and the owner's picture; the repository is private.

Status: a dated record (tier T3), port-plan input, no code. The prototype is a MOCK-data design prototype. Every file and line below
was read on the branch tip (`56ca36d93` plus this branch's commits) on 2026-11-27 with grep and sed; nothing was run except where a
row says so. `adapter` means `source/proto/presence_adapter.js` (queue item 4), which maps the real response shapes of the
signals, chat status and chat notices routes and marks the rest MOCK. Access rule for all rows: the presence is superadmin only
(`PRESENCE_ROLE`, `api/ai_presence_signals.py:33`).

Legend: EXISTS = a real route or module supplies it; PARTIAL = something real exists but not the whole value; DOES NOT EXIST = no source
on the tip; NOT CHECKED = not read in this pass.

| Mock value in the prototype | Real source that should feed it | Where (file:line on the tip) | Status | Gap or note |
|---|---|---|---|---|
| Presence state, refusals, latest event | `GET /api/ai/presence/signals` blocks `refusals`, `latest_event` from `ai.ledger.decisions` | route `api/ai_presence_signals.py` (`@router.get("/signals")`, `require_role(PRESENCE_ROLE)`); `ai/ledger/decisions.py:304` `refuse`, `:376` `entries`; mounted `core/router_registry.py:343` | EXISTS, adapter written | Ledger is process-local unless durable (`durable` flag in the block). Guardrail and red-team refusals are listed as unrecorded, not zero. |
| Vision availability | signals block `vision` from `ai.perception.contract.process_registry` | same route | EXISTS | Measured fact is "no provider" today. |
| Learning loop counts | signals block `learning_loop` from `ai.learning.decision_capture.learning_loop_status` | `ai/learning/decision_capture.py:363` | EXISTS | Absent until a signal-engine decision is captured. No measured-shape fixture captured: UNVERIFIED. |
| RISK headroom | signals block `risk` via `api/ai_core.py` `_read_presence_risk` | `api/ai_core.py:741` | EXISTS | Absent when headroom is unmeasured. |
| MODEL ROUTE | `GET /api/chat/status` | `api/chat.py:688` | EXISTS, adapter written | Any authenticated user. Probes local runtime, no paid call. |
| Alerts panel | `GET /api/chat/notices` (risk manager amber and halt notices) | `api/chat.py:751`; producer `ai/assistant/proactive.py` `post` | EXISTS, adapter written | Only two notice kinds exist today. |
| AGENTS panel, registered agents | `GET /api/ai-core/agents` over `ai.agent.registry.get_agent_registry()` | `api/ai_core.py:1449`; `ai/agent/registry.py:345`; one registered agent `hopefx.assistant.chat`, `ai/agent/specs/chat.py:43` | EXISTS, no adapter | Superadmin (`_viewer`). The registry holds ONE agent. |
| Roster of 262 external plugin agents and 3,395 skills | none | prototype `roster/` only | DOES NOT EXIST | GAP: no registry holds them; licence of the text is UNVERIFIED (REMAINING F-7, J-1). A port must show only registered agents. |
| Department rooms (19 houses), boards, rows | `GET /api/ai-core/departments` (directory of Cluster A departments and what is wired) | `api/ai_core.py:532`; actions `ai/departments/__init__.py:2748` `all_actions` | PARTIAL | Boards, residents, simulation rows, room ledgers are pure fixtures. Unregistered residents would be empty desks. |
| Residents' simulated activity, peer help, skill leases | none (`ai/agent/a2a.py` exists with no caller) | CLAUDE.md A2A row | DOES NOT EXIST | GAP: no lease store or API; simulation must stay labelled (REMAINING J-2, J-3, J-4). |
| MARKET panel (quote symbol), AGENTS active count | `GET /api/ai-core/presence` blocks `market` and agents (job pool count, feed symbol) | `api/ai_core.py:907` route, `:980` market block, `:795` `_presence_market_symbols`; read by `frontend/src/hub/presence/panelField.ts` and tested by `frontend/src/test/presence_agents_and_market_are_measured.test.tsx` | EXISTS in the shipped presence, NOT in the signals route | CORRECTION of REMAINING A-4 and WIRING_CONTRACT G3, which said no presence market source exists: the existing AI Core presence already reads a measured market symbol from `/api/ai-core/presence` (superadmin `_viewer`). The signals route has no market block, so the prototype adapter keeps MARKET `mock`; a port should read `/api/ai-core/presence` as the shipped presence does. Not executed here: UNVERIFIED. Also `GET /api/trading/prices` (`api/trading.py:5501`) exists. |
| NEWS card (headlines) | `GET /api/news/...` | `news/__init__.py` router prefix `/api/news` | NOT CHECKED here | Auth of the news router was not read (REMAINING B-6). |
| Geopolitical events on the map | `GET /api/news/geopolitical/events` | `news/__init__.py:196` | EXISTS, no adapter | An empty list cannot prove "no events". |
| Attack events on the globes | `GET /api/security/attacks` | `api/security_dashboard.py:72`, `require_role("admin")`, mounted `core/router_registry.py:709` | EXISTS, no adapter | Body carries `feed_status`; "unknown" must show "Count unavailable". |
| Attack origins (lat, lon) | geo lookup exists in the fortress, not the route | `security/global_fortress.py:286` and `:307` `_geo_lookup` (comment at `:12` says ip-api.com) | PARTIAL | GAP (geo enrichment): a lookup exists inside `global_fortress.py` and calls an external service; whether `/api/security/attacks` returns its geo is UNVERIFIED. Decision needed (REMAINING K-2): a keyless offline step, the existing lookup, or none. No coordinates in code. |
| Geospatial provider state, device positions | `GET /api/geospatial/surface`, `/layers` | `api/geospatial.py:215`, `:248`, `_admin` | EXISTS, no adapter | Providers default to not configured (UNVERIFIED). |
| Camera tiles | none (removed 2026-11-27) | `api/devices.py:245` is the device inventory only; no video route | DOES NOT EXIST | Camera storage design is the PLATFORM agent's; build gated on the privacy impact assessment (T0-06 = B). |
| Camera consent | `ai/privacy/consent.py` (default store is process memory `_STORE`, `:108`) | `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx:161` still passes `consented: true` | PARTIAL | Durable consent with a revoke button is not built (REMAINING D-1, D-2). |
| L2 approval card, "other person" approver, owner self-approval (mock 2FA) | `ToolBus` approvals, `ApprovalRef` | NOT RE-READ in this pass | DOES NOT EXIST for approver binding | Per `PRESENCE_SUMMON_DESIGN.md` section 8 and REMAINING C-4. Pinned account `Hopefx` is UNVERIFIED (T1-02). |
| Terminal tile | none | ADR 0065 outcome pending | DOES NOT EXIST | Locked mock; nothing built (REMAINING E-1 to E-5). |
| Page catalogue (62 pages, houses) | `ai/assistant/platform_pages.json` derived from navConfig | `scripts/ai_platform_catalogue.py:41` | EXISTS | Snapshot; the prototype embeds a copy as `data/pages.json`. |
| Site-copy slots and admin editor | none read | not checked | NOT CHECKED | Mock admin with a mock audit line. |
| World map land | Natural Earth 1:110m embedded (`data/land.json`) | prototype data, no tiles | n/a (static data, public domain) | Not a platform value. |
| Reduced-motion, density, theme | `frontend/src/lib/densityPref.ts`, `index.css` tokens | see PORT_PLAN.md | n/a | Port concern. |

## Gaps that need a decision before a port binds anything

1. MARKET: bind to the `/api/ai-core/presence` market block the shipped presence already reads (no new decision needed unless a quote, not a symbol, is wanted) (A-4).
2. Geo enrichment of attack events: use, replace or drop the fortress lookup, which names an external service (K-2).
3. Roster: whether third-party agents appear at all; the registry holds one agent (J-1, F-7).
4. Skill leases, peer help and resident activity: whether the concept is wanted (J-2 to J-4).
5. Approver binding for L2 and the pinned owner account (C-4, T1-02).

## Not verified here

Route behaviour was read, not executed, except `/api/ai/presence/signals`, `/api/chat/status` and `/api/chat/notices`, whose real
outputs were captured as fixtures. Superadmin passing `require_role("admin")` is still read only (REMAINING B-3). The news router auth is
not read (B-6).
