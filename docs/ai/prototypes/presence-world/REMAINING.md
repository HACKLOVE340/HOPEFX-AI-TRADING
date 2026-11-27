# AI presence world prototype: what remains (measured 2026-11-26; owner decisions of 2026-11-27 applied to six rows)

Status: a dated record (tier T3). Measured against the branch tip `96fd29381` and the prototype snapshot in this
folder. The prototype is a **mock-data design prototype**, not a feature: it calls nothing on HOPEFX, every figure
in it is MOCK or "Unavailable", and nothing in it is wired to trading, orders, risk limits or a real route. Where a
row says UNVERIFIED, the statement was carried over from a source and not re-read or run in this pass.

How to read the evidence column. `WC` is `WIRING_CONTRACT.md`, `WMS` is `WORLD_MAP_SPEC.md`, `UG` is `USER_GUIDE.md`,
`TODO` is `TODO_ENVIRONMENT.md`, `PROG` is `PROGRESS.md`, `M30` is `m30_results.txt`. All five are inside
`presence-world-notes-2026-11-13.tar.gz` (as corrected on 2026-11-22 for `WC`); the newer `PROG`, `TODO` and result files
are in `presence-world-notes-delta-2026-11-26.tar.gz` (see the README). `DEC` is
`docs/ai/handover/2026-11/OWNER_DECISIONS_2026-11-12.md`, `DIR` is `docs/ai/OWNER_DIRECTIVES.md`, `PSD` is
`docs/ai/handover/2026-11/PRESENCE_SUMMON_DESIGN.md`.

## Done and verified (short)

| What | How it was verified |
|---|---|
| Single-file page builds, boots poster-first, survives throttle, delay, zero-size, context loss, missing engine, blocked rAF and no-JS | `M30` first block: each mode listed with its result, page errors empty except the expected watchdog notice. Software GL only. |
| Scenarios explain, display, build, act, refuse, roam, stop, full and reduced motion; four presence forms | `M30` `t2-*` and `form-*` lines, "no console errors". The `act` scenario recorded there is the OLD risk-limit text (see P-12). |
| 19 rooms shot at 1280 (board) and 1700 (room) with 0 errors | `M30` `rooms-board-1280`, `rooms-room-1700`. |
| Roster of 262 external plugin agents plus 3,395 skills counted separately, plus 1 registered agent; send and peer-help routing | `M30` `tm10-roster-full`: total 263, sums match; `tm10-help-*`. All MOCK. |
| 100-cycle leak check, GPU geometries 593 to 594, textures 54 to 55 | `M30` `tm25-leak`. |
| DOM contrast 967 text nodes, 0 failures after fix (3 failures at 1.06:1 first) | `M30` `tm25-contrast` then `tm25-contrast-rerun`. Canvas text NOT measured. |
| 360 look-around, world and rooms at 0/90/180/270 | `M30` `t360-final3` (reduced motion). |
| Superadmin-only marker and mock "role denied" state exist | `M30` `tm24` (6 states, 0 violations). |
| Real signals route exists, superadmin only, absent blocks never zero | `api/ai_presence_signals.py:34` (`PRESENCE_ROLE`), `:42-43` (`_absent`); `tests/unit/test_ai_presence_signals.py` exists on the tip. This is the platform route, not the prototype. |

Everything above ran in a software renderer on the scratch machine, against the page built from the scratch script.
None of it was re-run in this pass.

## Remaining items

Classes: A mock-to-real data, B wiring contract, C access and placement, D camera and incident view, E terminal,
F assets and licences, G performance, H accessibility, I tests and port to React, J roster and leases, K product
notes and geo, L decisions and records, P prototype hygiene.

| id | item | why it is open | evidence | owner decision needed | suggested next step |
|---|---|---|---|---|---|
| A-1 | Presence state, refusals, latest event, vision, learning loop, risk panels show MOCK | Route exists; prototype does not call it | `WC` sec 2 row 1; route `api/ai_presence_signals.py:186-188`, mounted `core/router_registry.py:343`; consumer on the tip `frontend/src/hub/presenceSignals.ts` | no | Bind through the `WC` adapter (sec 1c/1d) after the port to React (I-1) |
| A-2 | MODEL ROUTE panel is MOCK | `GET /api/chat/status` exists, any authenticated user | `api/chat.py:688` (tip); `WC` sec 2 | no | Map via adapter `chatStatus()` |
| A-3 | AGENTS panel and the 262-agent roster are MOCK | `GET /api/ai-core/agents` exists (superadmin) but the prototype does not read it; the real registry holds one agent | `api/ai_core.py:1449`; `ai/agent/specs/chat.py:43` (`hopefx.assistant.chat`); `M30` roster head "plus 1 registered" | no | Bind only the registered agents; keep external plugin agents clearly labelled non-HOPEFX or drop them (J-1) |
| A-4 | MARKET panel has no real source | The presence route has no market block; no other presence market route exists. DOES NOT EXIST | `WC` sec 2 "Panels and views with NO real source" (G3); `api/ai_presence_signals.py` collect() keys: refusals, latest_event, vision, learning_loop, risk | yes (whether a presence market feed should exist) | Keep "Unmeasured: No quote has arrived" until decided |
| A-5 | Alerts panel not bound | `GET /api/chat/notices` exists | `api/chat.py:751` (tip); `WC` sec 2 | no | Bind through the adapter |
| A-6 | Attack events and origins on globes are MOCK; real events carry no geo | Recorder writes ip, method, path only; no geo-enrichment found (UNVERIFIED on the tip, from the original notes) | `WC` G1; `WMS` 2.6; route `api/security_dashboard.py:72` is admin only | yes (geo-enrichment approach, see K-2) | Decide G1 first; until then show "Count unavailable" |
| A-7 | Geopolitical events on the map are MOCK | Route exists; auth not found in the signature; empty list cannot prove "no events" | `news/__init__.py:196`; `WC` sec 2 row geopolitical | no | Bind; treat empty as "provider returned nothing" |
| A-8 | Geospatial provider and device positions are MOCK | Providers default NotConfigured (UNVERIFIED on the tip) | `api/geospatial.py:215,248`; `WC` sec 2 | yes (geospatial provider, still open in `DEC` "Still open") | Decide provider; no keys in code |
| A-9 | Department rooms, residents, room ledgers, simulation rows, card boards, skill leases, peer help: no route behind them | Pure fixtures. DOES NOT EXIST as routes | `WC` sec 2 "NO real source" list; `PSD` sec 6.1 maps rooms to `GET /api/ai-core/departments` and residents to registered `AgentSpec` only | no | Rebuild rooms from `/api/ai-core/departments` rows; unregistered residents drawn as empty desks per `PSD` 6.1 |
| A-10 | Device list is a test fixture; the camera tiles were removed on 2026-11-27 (D-4) | Real source would be `api/devices.py` (admin); no video route exists | `WC` sec 2b; `api/devices.py:245` | yes (see D-1..D-4) | Leave mock until D decisions land |
| B-1 | Adapter layer (`PresenceAdapter`, Reading states, ttl) not written | Specification only; no TypeScript exists in the repo for it | `WC` sec 1b; `WC` G8 (route supplies no ttl, staleness thresholds are an adapter decision) | yes (staleness thresholds) | Write adapter with tests for every row of the HTTP-outcome table (`WC` 1d) |
| B-2 | HTTP-outcome mapping 401/403/404/429/5xx not implemented or tested | Section 1d is a rule table only | `WC` 1d; 429 source "not checked" | no | Implement and test |
| B-3 | Superadmin passes `require_role("admin")` is read, never executed | G5 | `WC` sec 0 and G5; `api/auth.py` `_ROLE_RANK` (UNVERIFIED by execution) | no | Write the test; needed because attacks, devices, geospatial routes are admin-gated |
| B-4 | Push frame `presence_signals_changed` not subscribed by the prototype | Prototype calls nothing | `WC` 1b `subscribe`; platform side exists (`docs/ai/AI_PRESENCE_ACTUAL.md` defect 4) | no | Subscribe in the ported component |
| B-5 | Rate limiting: 429 could be recorded as an attack event if polled hard | Share one poll between presence and Security page | `WMS` 6.2 last bullet; `WC` 1d row 429 (not checked) | no | Single shared store |
| B-6 | Whether `/api/news` is public or behind app-level auth was not checked | `WC` "Not checked" in sec 5 | `WC` sec 2 geopolitical row | no | Read middleware, then fix the adapter's role rule |
| B-7 | Wiring contract was read at commit `6a7695977`, not the tip | Routes may have moved | `WC` header; tip line numbers differ (e.g. chat status was `api/chat.py:677`, is `:688` on the tip) | no | Re-read every file:line against the tip before binding |
| C-1 | Gate: the presence is superadmin only | Display-level guards in the UI; server gate verified for the signals route only | ADR 0061 Evidence section; `api/ai_presence_signals.py:34`; directive 22 | no (decided) | Verify each other endpoint the ported presence calls (chat, voice) server-side |
| C-2 | `PRESENCE_ROLE` is one constant; non-superadmin presence (WP-10) still open | Owner decision | `api/ai_presence_signals.py:33` comment "the owner decides (WP-10)"; `PSD` sec 9 WP-10 | yes | Leave superadmin-only |
| C-3 | How the prototype is reached in AI Core: not designed | Owner decided the 3D world lives inside AI Core (directive 18, ADR 0060 item 4); `PSD` 6 proposes a third layout beside Stage and Command center | `DEC` item 4; `PSD` sec 6; existing layouts in `frontend/src/lib/presenceLayout.ts` (per `docs/ai/AI_PRESENCE_ACTUAL.md`) | yes (layout vs tab, approval of the flow prototype first, directive 5) | Run `flow-prototype` approval before any production UI |
| C-4 | Mock "L2" palette (approval by another person or owner self-approval with mock 2FA) has no backend | ToolBus does not enforce "different human"; `ApprovalRef` has no approver field; `issue_approval` has no production caller (read on 2026-11-12, UNVERIFIED on the tip) | `PSD` sec 8 "Gap found"; `WC` G6 | yes (P5 approver binding) | Keep L2 disabled until P5 lands with a failing-first test |
| C-5 | Self-approval identity: superadmin + fresh 2FA lets every superadmin self-approve; one pinned account is recommended, not decided | Owner answered "superadmin + fresh 2FA"; caveat recorded. 2026-11-27 (T1-02): the owner named the pinned owner account `Hopefx`. UNVERIFIED that it exists as a superadmin with a TOTP step-up enrolled; no code reads it yet (ADR 0062 item 6: the build must not default to the first superadmin it finds) | `DEC` item 1; ADR 0060 decision 1; `OWNER_DECISION_LIST.md` T1-02 | no (named; existence UNVERIFIED) | Verify the account exists with TOTP before any build |
| D-1 | Stored consent with revoke for camera: no privacy and retention design exists (policy decided 2026-11-27) | Owner required the design before build. DECIDED 2026-11-27 (owner, T0-06 = B): short evidence retention, 7 days (planning default until counsel and the privacy impact assessment confirm), owner-only, audited, consent until revoked with a revoke button. The design document is written by the PLATFORM agent; the BUILD of any camera storage is gated on the privacy impact assessment. Nothing is built; the 7 days is not a legal conclusion | `DEC` item 8; directive 20; ADR 0060 decision 8; `WC` G7; `docs/ai/research/2026-11-27/OWNER_DECISION_LIST.md` T0-06 | no (policy decided; design approval and the privacy impact assessment still gate the build) | Build nothing until the design and the privacy impact assessment exist; no storage in this prototype |
| D-2 | Hard-coded `consented: true` | Still on the tip at `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx:161`. NOTE the file is under `components/intelligence/`, not `pages/` as the decision text says, and a comment at `:156-160` states it is a client-triage flag and the real gate is the server's `ai/privacy/consent.check` (`ai/privacy/consent.py` exists). Whether the server gate is a stored consent with a revoke button was NOT checked: UNVERIFIED. 2026-11-27: T0-06 = B requires consent until revoked with a revoke button, so a client literal cannot be the consent record; replacing it belongs to the gated camera-storage build. Not changed on the tip by this record; server-side stored consent still UNVERIFIED | grep on the tip; `OWNER_DECISION_LIST.md` T0-06 | no (direction decided under T0-06 = B) | Read `ai/privacy/consent.py`; either remove the literal or record the owner's acceptance; update ADR outcome 0060 item 8 |
| D-3 | No real camera feed in the prototype, by design | Since 2026-11-27 the incident view shows a labelled empty state ("No camera connected. Live view only, consent per session."), no tile and no test pattern | `WC` sec 2b rules; `UG` "Selecting an event ... MOCK camera tiles (test pattern, no video)" | no | Keep; real feeds blocked by D-1 |
| D-4 | Camera tiles conflict with directive 23 (directed 2026-11-27: remove them from the prototype incident view) | Directive 23: until the design exists the incident view may show only map data and non-camera evidence. 2026-11-27: with directive 23 and T0-06 = B, no camera tile may imply a real feed; removal and an honest empty state are item 2 of `docs/ai/handover/2026-11/WORK_QUEUE_PRESENCE.md` | `DIR` directive 23; README "Corrections 2026-11-22" last list; `WC` G7 | no (directed 2026-11-27) | DONE in source 2026-11-27 (work queue item 2): tiles removed, map and incident panel kept, empty state added, `tm29b.cjs` rewritten and passing 14/14 in a scratch build; the built page in `built/` still has the tiles until item 7 rebuilds it |
| D-5 | Repo's real camera paths use `getUserMedia` (hand camera, scanner, voice) but the prototype uses none | The presence stage camera is opt-in (`PresenceStage.tsx:620`); the scanner page requests video at `VisualIntelligenceWorkspaces.tsx:83` | grep `getUserMedia` on the tip | no | Reuse the existing opt-in pattern; do not add a second path |
| D-6 | Incident view is not bound to any event source | Mock events only | `WC` sec 2b table; `M30` `tm29b-*` | no | Bind to `/api/security/attacks` and the ledger after A-6 |
| D-7 | Directive 23 itself: "Not designed or built" | OPEN directive. 2026-11-27: the camera policy half is decided (T0-06 = B); the incident-view design itself is still not approved, directive 23 stands | `DIR` directive 23 | yes (approve the incident-view design; camera policy decided) | Owner to approve a design |
| E-1 | Terminal: separate-VM decision, no host exists | ADR 0060 decision 3: design only until the owner provides a host | `DEC` item 3; ADR 0060 | yes (provide host) | Owner provides VM host |
| E-2 | ADR 0065 supersedes the VM wording: one VM with gVisor (`runsc`) and an owner-stated pinned account; nothing built | Outcome 0065 item 1: no route, gateway, runner unit or flag exists | `docs/decisions/0065-*.md`; `docs/decisions/outcomes/0065.md` (status pending, review by 2027-02-25) | yes (pinned account identifier is owner-stated, unverified; `/dev/kvm` check on the VPS outstanding) | Owner confirms the account; run the `/dev/kvm` check |
| E-3 | gVisor never run anywhere | Classifier denied `runsc` in research | ADR 0065 lines 45-47 | no | Run on the VPS |
| E-4 | Terminal requirements: sandbox, superadmin plus 2FA, recording 1 year, kill switch (any superadmin trips; only owner with fresh 2FA clears), presence L0 only | Recorded as decisions; no code | ADR 0060 decisions 7; `PSD` 5.9; outcome 0059 item 1 | no (decided) | Build per ADR 0065; test that no `AgentSpec` lists a `terminal.*` tool |
| E-5 | Prototype terminal tile is a locked mock | It only says "Locked (L2-T)" | `M30` `tm23-full` | no | Keep locked; the presence must not launch it |
| F-1 | Mixamo-derived models (Michelle, Xbot) are private review only, not redistributable | Directive 19, ADR 0060 decision 5; excluded from this snapshot | README "Deliberately NOT included"; `DEC` item 5 | yes (choose replacement licensed models) | Source clearly licensed models before anything ships; no verified ship-licensed rigged character with facial blendshapes was found (ADR 0061 option (a) costs) |
| F-2 | First published artifact link must be private: owner confirmed in writing 2026-11-27 | Owner confirmed in writing on 2026-11-27 (T0-09 = A) that the first published artifact link showing the Mixamo-derived models is private. The repo cannot verify it: UNVERIFIED by evidence in the repo | `DEC` item 5; `OWNER_DECISION_LIST.md` T0-09 | no (confirmed by the owner; models must still be replaced before anything ships, F-1) | Nothing in the repo to change; keep the private-review warning in every README |
| F-3 | Cesium Man is CC BY 4.0 (attribution) | From README | README "Deliberately NOT included" | no | Attribution if it ships |
| F-4 | Globe land data: Natural Earth (public domain) embedded; no tiles | Licence statement from `UG`; OpenStreetMap tiles are NOT used by the prototype | `UG` "World map, globes"; `WMS` 6.1 | no | Keep embedded; commercial providers only through superadmin settings, never keys in code (`WC` G1) |
| F-5 | App CSP: OSM tiles allowed in `core/middleware.py` but nginx CSP says otherwise; worldmonitor iframe likely blocked | UNVERIFIED in a browser | `WMS` 6.1 | no | Not needed by the prototype; relevant only if the ported map adds tiles |
| F-6 | three.js pinned via importmap to unpkg `three@0.186.1` in the published build; repo pins `three` 0.186.1 and `@react-three/fiber` 9.8.2; no glTF loader in `frontend/src` | Port needs new loader code | ADR 0061 Context; grep for `GLTFLoader`/`useGLTF` on the tip returned nothing | no | Add loader through R3F during the port |
| F-7 | Unlicensed or unknown items in the roster: 262 external plugin agents and 3,395 skills come from third-party plugin text | Licence of that text not checked: UNVERIFIED | `roster/` in the snapshot; README | yes (may third-party agent descriptions be shipped) | Review before any ship |
| G-1 | Real-GPU frame rate and first paint | Only software GL measured (about 0.5 to 1 fps; range 0.15 to 1.72 across runs) | `UG` Known limits; `PROG` M30 "SwiftShader fps varies" | no | Measure on a real GPU |
| G-2 | Mobile device performance and thermal | Phone width checked for overflow only (390) | `M30` `tm25-sizes`; `PROG` M30 | no | Measure on a phone |
| G-3 | Memory beyond the 100-cycle leak check (heap 41.7 to 44.3 MB in software GL) | Not measured on real hardware | `PROG` M30 "Leak" | no | Measure |
| G-4 | Page weight 10,153,466 bytes (9.68 MiB) because models are base64-embedded | A React port must load assets lazily | `PROG` M30; ADR 0061 (lazy-load as `LivePresence3D` does) | no | Lazy-load |
| G-5 | Head surface cache lesson from the repo: per-quad draws gave 3.1 FPS until cached | Applies to any port | CLAUDE.md row "Why is the head's surface cached?" | no | Instanced draws |
| H-1 | Contrast of text drawn inside WebGL is computed from tokens, not measured on screen | Carried | `TODO` Carried list; `UG` | no | Measure on screen |
| H-2 | Keyboard: 0 unnamed controls found in the prototype (software run); screen-reader behaviour not tested with a real reader | UNVERIFIED | `M30` `tm25-keys`; `UG` | no | Test with a reader after the port |
| H-3 | Reduced motion implemented (snap instead of glide; static poses) | Verified in test runs only (reduced variants); not on a real user setting | `M30` `*-reduced` lines | no | Re-test in the app with the OS setting |
| H-4 | The figure draws over the forward world map where they overlap | Known visual defect | `TODO` Carried; `UG` Known limits | no | Fix in the port |
| H-5 | Yellow prop labels clutter some room views; residents small at room scale | Visual check | `PROG` M30 | no | Design pass |
| I-1 | Port from single-file vanilla Three.js to the React app | Repo uses R3F; ADR 0061 says it must be ported, not dropped in | ADR 0061 Context | yes (ADR 0061 option; see L-1) | After the flow-prototype approval |
| I-2 | Automated tests for the prototype: the committed drivers cannot gate anything yet | 52 of 63 `.cjs` files in `source/proto/` still carry "TODO: no assertions yet" and exit 1; 7 drivers plus `assert_helper.cjs` were converted on 2026-11-22 and were NOT re-run against a built page | `grep -l "TODO: no assertions" source/proto/*.cjs` (52); README Corrections item 3 | no | Convert or delete; run against a build. Nothing in `tests/` or CI covers the prototype |
| I-3 | The built page cannot be rebuilt from the repo alone; rebuilt once on 2026-11-27 in a scratch copy with the private inputs | `build.py` needs `picture.b64` (owner picture), 5 model `.b64` files, `roster/skills.min.js` (over 500 KB) and `vendor/three.module.js`, none committed. Rebuild VERIFIED on 2026-11-27 with those private inputs (`build.py` then `FINAL=1 mkart.py`, output 10,153,624 bytes); from the repo alone it still cannot be rebuilt. `build.py` hardcodes the scratch path (patch `d=` first) | `built/README.md`; `build.py` (tools archive) | no | Keep private assets in private storage; the built page is stored in `built/` |
| I-4 | Frontend colour ratchet: the page has its own literal hex tokens (`--bg:#04050a` etc. in `proto.src.html`) | Would count as new debt in the app | `python scripts/frontend_colour_ratchet.py --check`; `docs/FRONTEND_COLOUR_DEBT.json`; `proto.src.html` :root block | no | Use `index.css` tokens, read at runtime for canvas |
| I-5 | Size ratchet: inline pixel font sizes (12px, 13px, 14px in the page and 12-13px consoles) | Density tokens cannot reach literal pixels | `python scripts/frontend_size_ratchet.py --check` | no | Use `--fs-*` roles |
| I-6 | Emoji ratchet: held at 0; page text uses check marks and arrows | Pre-commit blocks any glyph in the role of an icon | CLAUDE.md emoji row; `M30` shows check mark text | no | Use Lucide icons |
| I-7 | PageShell and density: not applicable yet; ported page must sit in `PageShell`/`PageSurface` and honour `data-density`; `/ai-core` has its own presence | The port is a new surface | CLAUDE.md rows "standard page" and "density" | no | Decide placement first (C-3) |
| I-8 | Fake-figure test: ported panels must pass `ai_pages_show_no_fake_live_figures`-style rules | The mock numbers (1.0% risk, quotes) would be rejected | CLAUDE.md row on `aiIntelligenceLive.ts`; `src/test/ai_pages_show_no_fake_live_figures.test.ts` | no | Every figure either from a route or Unavailable |
| I-9 | Documentation rule: every push needs doc updates | This record is one; further ports need more | CLAUDE.md "documentation ships with every push" | no | Per port |
| J-1 | Roster is 262 external plugin agents (all MOCK, no HOPEFX tool access) and 3,395 skills counted separately | Real registry has one registered agent; `AgentSpec` needs owner, tier, tools, budget, timeout, stop condition and approval by someone else | `M30` `tm10-roster-full`; `ai/agent/registry.py` (`AgentRegistryError` etc.); `ai/agent/specs/chat.py:43` | yes (should external agents appear at all) | Show only registered agents; label mock residents as simulation |
| J-2 | Skill leases (one holder per skill; waiters; release) are in-page logic | No real lease store or API exists. DOES NOT EXIST | `PROG` M16/M30; no route in `WC` sec 2 | yes (is a skill-lease concept wanted in HOPEFX) | Decide before designing a store |
| J-3 | Peer help (helper walks to requester; same-department routing) is a simulation | Real agent-to-agent messaging exists as `ai/agent/a2a.py` with no caller and needs credentials | CLAUDE.md A2A row; `PSD` 6.1 "A2A only after credentials are adopted" | yes (D8: provision `AGENT_CREDENTIAL_SIGNING_KEY`) | Keep as labelled simulation |
| J-4 | Simulated activity of mock residents conflicts with "no fake activity" | Pending owner decision | README "What was NOT done" bullet 3; ADR 0061 constraint 2; `PSD` 6.3 | yes | Decide; ported version must animate only on measured events |
| J-5 | Presence principal `hopefx.presence` AgentSpec not created | Plan P2 | `PSD` sec 7 P2 and D4 | yes (who approves it) | Build per P2 |
| K-1 | getLayers.ai (www.getlayers.ai) | Recorded in the owner's words; product NOT verified (not fetched, evaluated or licensed) | `DEC` item 9; directive 24 | yes (adopt or not) | Evaluate via its own pages before any adoption; subject to token layer, PageShell, accessibility, egress policy |
| K-2 | Geo-enrichment gap (G1): attack events lack coordinates | No enrichment step found; a keyless offline geo-IP step or none must be chosen | `WC` G1; `WMS` 2.6 | yes | Decide; no keys in code |
| K-3 | worldmonitor.app iframe vs CSP `frame-src 'none'` | UNVERIFIED in a browser | `WC` G4; `WMS` 6.1 | no | The presence will not embed it |
| K-4 | Real attack data mask and permission: attack layer admin-only; IPs masked | Rule is written, not implemented | `WMS` 6.2; `WC` sec 0 | no | Implement in the adapter |
| L-1 | ADR 0061 (rigged 3D character) is still proposed; no outcome file | Owner has not chosen option (a), (b) or (c); recording agent recommends (b) | `docs/decisions/0061-*.md` Status proposed; `docs/decisions/outcomes/` has no `0061.md` (adr.py refuses an outcome for a proposed record) | yes | Owner picks an option |
| L-2 | Outcomes 0059, 0060 and 0065 are all "pending"; reviews due 2027-02-12 and 2027-02-25 | Nothing built | `docs/decisions/outcomes/0059.md`, `0060.md`, `0065.md` | no | Review at the date |
| L-3 | Outcome 0060 expected item 8 (consented:true gone, stored consent) not met or re-assessed | See D-2 | `docs/decisions/outcomes/0060.md` | yes | Update the outcome after D-2 |
| L-4 | Open owner questions not resolved: AI_ZERO_RETENTION/egress default, geospatial provider, real-time planet name, terminal VM host/egress allowlist | Listed under "Still open" in the decisions record | `DEC` "Still open" | yes | Owner answers |
| L-5 | Weekly review of self-approved actions (list plus digest, unacknowledged week warns) | Decided, not built | ADR 0060 decision 6; outcome 0060 item 6 | no | Build with P5 |
| P-1 | Prototype tests were hand-labelled before 2026-11-22 | Old drivers had no assertion | README Corrections item 3 | no | Re-run converted drivers against a build |
| P-2 | 36 older `proto.script.*.js` copies remain, with the old risk-limit text | Not deleted; not requested | README "What was NOT done" | no | Delete when the owner agrees |
| P-3 | Older `proto.src.*.html` variants (14 files, 17 to 39 KB each) in the scratch folder were NOT synced | Only the current `proto.src.html` was added | README sync section | no | Add only if the owner wants history |
| P-4 | The built page was rebuilt on 2026-11-27 from the corrected script and stored as split gzip parts in `built/` (12 parts, sha256 `92546096...`); the old `artifact_wip.html` (10,153,466 bytes, built before the 2026-11-22 correction) is superseded. The previously published artifact link (if any) was NOT updated or retired: UNVERIFIED | Built page contains 0 occurrences of the removed risk-limit phrases and the pin-the-route-panel text is present (grep, 2026-11-27); opened headless with no console errors | `built/README.md`; `built/SHA256SUMS`; grep of the reassembled page | yes (retire or replace the old published link; directive 15) | Owner replaces or retires the old published page |
| P-5 | Remaining mock proposals that are not financial (rotate a test credential, invoice review note, model-bundle access) | Left in on purpose; owner may want them removed | README Corrections item 1 | yes | Decide |
| P-7 | Owner-picture match is partial: luma 30.8 vs 28.8, corr 0.336, SSIM 0.220 | Visual match target (corr 0.40) was not reached | `PROG` M30 world measure; `TODO` definition of done item 2 | yes (accept the match or ask for more) | Owner view |
| P-8 | Resident quality: articulated but small, low detail at room scale | Visual check only | `PROG` M30 | no | Design pass |

## Counts by class

A 10, B 7, C 5, D 7, E 5, F 7, G 5, H 5, I 9, J 5, K 4, L 5, P 7: **81** rows in total, of which 27 need an owner decision.

## Decisions only the owner can make

1. ADR 0061: option (a), (b) or (c) for the rigged 3D character (L-1).
2. Camera: DECIDED 2026-11-27 (T0-06 = B, 7 days planning default). Still open: approve the design document and
   the privacy impact assessment before any storage is built (D-1, D-7).
3. ~~Incident view: keep or remove the mock camera tiles~~ directed 2026-11-27: remove (D-4, work queue item 2).
4. Geo-enrichment approach and geospatial provider (K-2, A-8).
5. Whether to rebuild and republish the page from the corrected script (P-4), and whether the remaining mock
   proposals and mock resident activity stay (P-5, J-4).
6. Whether third-party plugin agents appear in a HOPEFX UI, and whether a skill-lease concept is wanted (J-1, J-2, F-7).
7. Replacement licensed 3D models (F-1). The link-private confirmation was given in writing 2026-11-27 (F-2, UNVERIFIED in the repo).
8. Terminal: provide the VM host, confirm the pinned account, run the `/dev/kvm` check (E-1, E-2).
9. Self-approval: the pinned account is named `Hopefx` (C-5, UNVERIFIED that it exists); approver binding before any L2 (C-4).
10. getLayers.ai: adopt or not (K-1).
11. Whether the presence ever gets a market feed (A-4).

## Not verified in this pass

Every route and line number in `WC` is from the 2026-11-22 reading at commit `6a7695977` except those marked "tip"
above, which were re-read on `96fd29381`. The prototype was not run or rebuilt in this pass. No browser, GPU or
device measurement was taken.
