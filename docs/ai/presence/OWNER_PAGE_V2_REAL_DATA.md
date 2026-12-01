# Owner's presence page, v2: real readings instead of mocks (2026-12-01)

Status: BUILT AND RUN 2026-12-01. Owner decision 2026-12-01 ("Yes, do it"): the owner's page may be edited under
these rules:

- the original stays committed unchanged and selectable as the fallback;
- changes go into a NEW pinned version built from `source/proto` with the prototype's own build tools, stored as parts
  under 500 KB;
- the design, layout and every feature are kept, and only the listed changes are made.

## Versions

| Version | Pin (sha256) | Bytes | Stored | Served |
|---|---|---|---|---|
| Owner's original, 2026-11-27 | `e8a5b38680b464216c85b4fe4cffd2bd94789a6602e0472bf188477e03857b91` | 10,148,370 | `built/rebuild-2026-11-27-camera-removed/` (unchanged) | `/api/presence/world/page`; `/ai-core?page=original`; the fallback |
| v2, 2026-12-01, real data | `3a36efdc2f7920ff3c3322d8378da999460b022385c428a83de7773994554429` | see `SHA256SUMS` | `built/v2-2026-12-01-real-data/` (12 parts) | `/api/presence/world/page?v=2026-12-01-real-data`; second in AI Core's order |
| v3, 2026-12-01, v2 + Natural Earth land (`HF_ENHANCEMENTS_BY_PART.md`, globe) | `6103da015c614bb144da9bd28b105d0d3e37d805c1692f0d3a8b714a9d8ab8c9` | 10,174,426 | `built/v3-2026-12-01-globe-land/` (12 parts) | `/api/presence/world/page?v=2026-12-01-globe-land`; AI Core's default |

AI Core opens the newest version first (v3, then v2). If a version cannot load (refused, not worker-controlled, or the page's own load failure), the loader
opens the next, ending with the owner's original, and only if that also fails does the old presence show. The route serves only the
versions listed in `api/presence_world_page.py::VERSIONS`, each only when its bytes match its pin.

## How v2 is built: the owner's source plus an overlay, nothing else

`docs/ai/prototypes/presence-world/tools/rebuild_page.py` runs the prototype's own `build.py` and `mkart.py` steps.
The template and script come from the committed `source/proto`; the private inputs (the picture, the five model
blocks, the roster and skills blocks) come from the pinned original, where they are embedded verbatim.

- With `source/proto` unchanged, it reproduces the original byte for byte.
- With `--overlay source/overlay-v2`, it applies `seams.json` (three replacements in `proto.src.html`, each required
  to match exactly once) and appends `m31_real.js` to the owner's script.
- The owner's `proto.script.js` is not edited: v2's script starts with the original's exact text.

Both facts are tests: `tests/unit/test_presence_world_rebuild_reproduces_the_pin.py`.

`m31_real.js` reassigns the page's own seams (`readingFor`, `drawPanel`, `drawRisk`, `drawTrace`, `drawSources`,
`geoPoll`, `geoState`, `openPanel`, `agentState`). They are function declarations, and so mutable bindings in the
module. It declares no new top-level name.

## What changed (and nothing else)

| Part | Original (mock) | v2 |
|---|---|---|
| PRESENCE panel | the reviewer's data-state switch, "(mock)" | `GET /api/ai/presence/signals`: the ledger's latest event and refusal count, or "Unmeasured: <reason>" |
| MODEL ROUTE panel | mock | `GET /api/chat/status` readiness plus providers reachable from `GET /api/ai-core/presence`, or "Unavailable: no model is ready…" |
| AGENTS panel | mock | `GET /api/ai-core/agents`: registered HOPEFX agents only, approved count, job pool running and queued |
| RISK panel and the risk sheet | mock rows (0.4% of 2.0%, …) | signals risk headroom; the sheet draws daily loss, open risk and drawdown against their limits from the risk block of `GET /api/ai-core/presence` |
| MARKET panel | mock mountain | the market block of `GET /api/ai-core/presence` (symbol and feed state), or "Unavailable: market feed <state>…". The mountain was a mock shape and is not drawn |
| Panel charts | decorative shapes drawn as if they were data | not drawn; the panel shows the value or the reason there is none. No word of the four is lit, because nothing measures which applies |
| Decision trace sheet | mock checks marked PASS | "Unavailable: no decision trace is recorded for the presence yet" |
| Sources sheet | mock ages | the real source of each reading and the time since it was read |
| Geospatial events on the globes and map | MOCK fixtures | `GET /api/news/geopolitical/events`, but only events from a live source. On 2026-12-01 every event had `source: "static_fallback"` (a curated list stamped with the request time), so the globe reads "Unavailable: no live geopolitical feed…" and draws none. The mock poll is stopped |
| Roster and residents | 262 third-party plugin agents plus 1 HOPEFX agent, with a simulated day | the registered HOPEFX agent only; the 262 plugin agents stay in the data, hidden. The agent's state reads "no activity is measured for agents yet" |
| Skill leases and peer help | MOCK, built on the plugin agents | hidden (not deleted), with a one-line reason |
| Day clock | simulated (one hour every 15 s) | the simulated day is stopped; the real local time is shown |
| Text equivalent and panel dialog | static or mock | the same readings as the canvas |
| Banner | "Every reading is a mock…" | names which readings are live right now, and says that anything else reads Unavailable or Unmeasured |
| Reviewer controls (left and right prototype panels, Approve/Revise/Reject) | shown | hidden unless the address ends in `#review` (hidden, not deleted). The left panel also holds the card-slot controls and the geospatial events table, so those are reachable through `#review` only |
| The character's state (`S.data`) | the reviewer's switch | derived from the real readings: `denied` if every route refuses, `offline` if none answers, otherwise `online` |

Read-only: every request v2 makes is a same-origin `GET` with the signed-in cookie. No order, limit or setting can
change (directive 15).

## Proof, run 2026-12-01 (`docs/audit/evidence/owner-page-v2-2026-12-01/`)

Setup: the real API on :8000 serving the built app; Chromium with software GL, and `unpkg.com` mapped to `0.0.0.0`.
Capture scripts: `frontend/scripts/owner_page_versions_capture.cjs` and `frontend/scripts/owner_page_mock_scan.cjs`.

- **Side by side**, original left and v2 right: `side-by-side-1390x2000.png` (downscaled ×0.5) and
  `side-by-side-phone-390x844.png`.
- **Both versions at both viewports** (`versions.json`):
  - booted and worker-controlled;
  - 0 CSP violations and 0 page errors;
  - every same-origin request a `GET` on the allowlist;
  - all 16 unpkg imports answered by the worker;
  - served sha256 equal to each pin.
- **v2 readings, as measured** (this host has no model, no market feed and no live geopolitical feed):
  - PRESENCE unmeasured (no decision recorded);
  - RISK live, headroom 100% (healthy);
  - MODEL ROUTE unavailable (0 of 12 providers reachable);
  - AGENTS live, 1 registered, 1 approved, 0 running;
  - MARKET unavailable (feed outage);
  - geo unavailable (static fallback only).
- **Visible text containing "MOCK" after boot** (`visible-mock-text.json`): original 67, v2 **0**. This scans only
  what is on screen at boot. Room interiors, dialogs and the `#review` panels were not scanned.
- **AI Core** (`ai-core-default-1390x2000.png`, `ai-core-original-1390x2000.png`): the default frames v2,
  `?page=original` frames the original, each 1390×2000 with the one exit button.
- **Admin**: 403 on both versions; no frame (`admin-ai-core-denied-1390x2000.png`).

## Not done or not verified

- **Scripted captions.** The page's scripted captions still carry prototype words: for example, the explain behaviour says "The route is BALANCED" while the measured route is unavailable. v2 replaced the panels and sheets, not the scripted lines. Found by the voice run (`OWNER_PAGE_VOICE.md`).

- **Room interiors.** Boards, rows and the summon dialog still carry their own MOCK labels; these render on demand
  and were not scanned. They are labelled, not presented as live.
- **Pause day clock button.** It still shows, although the day it paused is stopped.
- **Alerts.** v2 does not read `/api/chat/notices`: the page has no alerts panel to put them in.
- **Not bound.** Attack events (`/api/security/attacks`), geospatial provider state, devices and the L2 card were not
  bound; they remain as the page had them, or hidden in `#review`.
- **Token expiry.** Reading after the 15-minute token expiry, while the page covers the app, was not tested.
- **Not measured.** A real GPU, Safari and Firefox.
