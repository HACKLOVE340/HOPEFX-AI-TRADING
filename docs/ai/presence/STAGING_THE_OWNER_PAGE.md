# Staging the owner's presence world page in AI Core

> 2026-12-01, later: the owner allowed edits as a new pinned version. AI Core now opens v2 first and this page
> (the original) second; see `OWNER_PAGE_V2_REAL_DATA.md`. Everything below about the original still holds.

Status: IMPLEMENTED 2026-12-01. Owner instruction 2026-12-01: the presence world page the owner built and approved
is AI Core's presence page, **exactly as built**, superadmin only. Owner correction the same day (ADR 0066): it is the
WHOLE presence page, not a layout inside the old Stage / Command center switch, with no switch or control added around
it. The old presence components stay in the code as its fallback only.

## The page

- Source of truth: `docs/ai/prototypes/presence-world/built/rebuild-2026-11-27-camera-removed/`, 12 gzip-tar parts
  (the repository refuses files over 500 KB). Reassembled: `presence-world-page-2026-11-27-camera-removed.html`,
  10,148,370 bytes, sha256 `e8a5b38680b464216c85b4fe4cffd2bd94789a6602e0472bf188477e03857b91`.
- One file: an import map, a classic boot script, a 440 KB module script, and data blocks (`text/plain`). The data
  blocks include Mixamo-derived models and the owner's picture, so the page is **private review only** (directive 19,
  ADR 0060 decision 5). It must not be downloadable by anyone but PRESENCE_ROLE.
- It loads `three@0.186.1` from `https://unpkg.com/` through its import map: `build/three.module.js` and six addons.
  The full module closure is 16 files, about 2.3 MB.
- Its README says it shows **mock data**. That conflicts with directive 50 (measured values only). The owner ordered it
  staged as is, so it is staged as is: nothing is overlaid on it, and nothing in it is presented as live.

## Constraints that decided it

| Constraint | Consequence |
|---|---|
| 500 KB per committed file | The page cannot be committed whole; parts must be reassembled somewhere. |
| Bytes unchanged | No rebuild, no injected tags, no rewritten import map. Proof is the sha256 of what the browser receives. |
| three served locally, not from unpkg | Must be done outside the page's bytes. |
| Superadmin only | The bytes must not be a static asset. Admins and traders must get nothing. |
| App CSP | `frame-src 'none'`, `X-Frame-Options: DENY` on every response, and `script-src 'self'` in production. |
| Offline | No network fetch at load. |

## Options compared

**(a) Reassemble at build time into static assets, framed by a sandboxed same-origin iframe.** Vite would join
the parts into `static/`. Rejected: everything in `static/` is served without authentication by the SPA mount, so the
10 MB page, including the Mixamo-derived models and the owner's picture, could be downloaded by anyone who knows the
URL. Making static files role-gated would mean a second auth path in the static mount for one file. It also puts 10 MB
into the public build and the PWA precache.

**(a') Split the page into its own JS/CSS/asset files under 500 KB each, recombined at load.** Rejected: the
document the browser parses would be a different document (a recombiner, then injected parts), so the bytes would not
be the owner's bytes in any testable sense. It is a rebuild by another name.

**(b) Serve it from a superadmin-only backend route.** The route reassembles the committed parts in memory, checks
the sha256 pin, and returns the exact bytes. Auth rides the existing `hopefx_access_token` HttpOnly cookie, which
`get_current_user` accepts for a browser navigation. The page is not a static asset, so the role gate holds. **Chosen**,
with a thin loader in the SPA.

**(c) Mount the page's own modules (`source/proto/`) directly in the React app.** Rejected: that is a rebuild (the
built page is the output of `build.py` + `mkart.py` with inputs not in the repository), so it cannot be byte-identical.
The module also expects to own `document` and globals that React owns, and its inline script needs `'unsafe-inline'`
in the app's own policy.

### Serving three locally without editing the page

The import map is inside the page, and import maps cannot be overridden from outside the document. These ways were
considered:

- **Rewrite the import map or prepend a second one.** That edits the document (and multiple import maps are not
  universally supported). Rejected.
- **A `blob:` or `srcdoc` document built by the loader.** That is a different document, and it inherits the app's
  CSP. Rejected.
- **A service worker scoped to the page.** Chosen. `GET /api/presence/world/sw.js` is registered with scope
  `/api/presence/world/`, which is the longest matching scope, so it controls the framed page and not the app (the
  PWA's workbox worker keeps `/`). It answers each `https://unpkg.com/three@0.186.1/<path>` request with
  `new Response(body, {Content-Type: text/javascript})` built from `GET /api/presence/world/three/<path>`. That keeps
  the response URL the unpkg URL, so the page's CSP check and its relative imports behave as on unpkg. Any other
  unpkg URL gets a 404 and is **never passed through** to the network.

The three route serves only the 16-file closure, from `frontend/node_modules/three` (development). The Docker image has
no `node_modules`, so the `Dockerfile` copies three's build and examples-jsm folders from the frontend build stage into
`frontend/node_modules/three` in the runtime image.

## What was built

- `api/presence_world_page.py`, routes all `require_role(PRESENCE_ROLE)` (superadmin):
  - `GET /api/presence/world/page` returns the bytes with `X-Page-Sha256`, `Cache-Control: private, no-store`, and
    a policy built from the page's own bytes. Its inline scripts are listed by sha256 (`'unsafe-hashes'` covers the one
    `onerror` attribute), `https://unpkg.com/three@0.186.1/` is allowed for scripts, `connect-src` is
    `'self' data: blob:`, and `frame-ancestors 'self'`. There is no `'unsafe-inline'` for scripts. A mismatch with
    the pin returns 409.
  - `GET /api/presence/world/sw.js` and `GET /api/presence/world/three/{path}` are the worker and its files.
- `core/middleware.py`:
  - The app policy's `frame-src` is now `'self'`.
  - Only for exactly `/api/presence/world/page`, and only when the route itself set a policy containing
    `frame-ancestors 'self'` (that is, a 200), the global CSP and `X-Frame-Options` are not overwritten. A 401 or 403
    there keeps the global CSP and `DENY`.
- `frontend/src/hub/stage/OwnerPageStage.tsx`, the whole Presence tab of AI Core:
  - It registers the worker and waits until it is **activated** (`navigator.serviceWorker.ready` never resolves
    here, because the app is outside the worker's scope).
  - Then it portals a full-viewport `<iframe sandbox="allow-scripts allow-same-origin">` to `<body>`. While the page
    is shown, the root's overflow and `scrollbar-gutter` are released so the frame is the full window. It sits above
    the app's support launcher (`--z-support + 1`).
  - It adds no switch, and exactly one control: "Back to AI Core" (and Esc), owner decision 2026-12-01.
  - With no WebGL, no service worker, or a refused registration, it draws no frame, says why, and renders the old
    presence (`PresencePanel` with its Stage / Command center switch) as the fallback.
  - After the frame loads, `judgeFrame` checks what actually loaded, and repeats the check until the page boots. The
    frame is dropped for the same fallback if the document is not HTML (a 403, a 404 because the parts are missing,
    or a 409 for a wrong pin), if no worker controls it (it would then fetch three from unpkg), or if the page shows
    its own reload button (its 3D engine did not load, for example a local 503). A refusal keeps the global
    `frame-ancestors 'none'`, so the browser blocks that document outright and the frame cannot be read; that also
    counts as refused.

## What the sandbox does and does not do

`allow-scripts allow-same-origin` is needed: a sandboxed frame without `allow-same-origin` has an opaque origin, and
a service worker cannot control it. With both flags, **the sandbox does not isolate the page's script from the app**:
script in the frame could reach the parent. The control is the **sha256 pin**: the route serves only the owner's exact
bytes, which were reviewed (no `fetch`, `XMLHttpRequest`, `WebSocket`, worker, `eval`, `window.parent` or `top`
reference was found in the page on 2026-12-01). The sandbox still blocks top-level navigation, pop-ups, forms and
modal dialogs.

## Proof, 2026-12-01 (run, not read)

Recorded in `docs/audit/evidence/owner-page-staged-2026-12-01/capture.json`, produced by
`frontend/scripts/owner_page_staged_capture.cjs`.

- **Setup.** The real API ran on :8000 (`python run.py --mode api --broker paper`, Redis with the `.env` password)
  and served the **built** app. That matters: Vite's dev server sends no CSP, so only the built app exercises
  `frame-src`.
- **Browser.** Chromium (Playwright, `--use-gl=swiftshader`) with `unpkg.com` resolved to `0.0.0.0`. The page
  booted (`__protoBooted`), so three cannot have come from the network. Every unpkg response reported
  `fromServiceWorker: true`.
- **Superadmin, signed in through the login form with TOTP.**
  - Results: frame box 1390x2000, frame controlled by the worker, 0 CSP violations in the frame and in the app,
    0 page errors, no "Presence layout" group on the page.
  - Hash: the served bytes hash to `e8a5b386…57b91`, equal to the pin, and `X-Page-Sha256` agrees.
  - Visual: the framed capture and the page opened directly at the same viewport are visually the same. Mean
    per-pixel difference is 1.8 of 255, and 1.6% of pixels differ by more than 32. The scene animates between the two
    captures; the corner where the app's support launcher used to show through is identical.
- **Refusal, reproduced.** With the API started with `PRESENCE_WORLD_PAGE_DIR` pointing at an empty folder, the
  route answered 404, no frame was drawn, the status read "The owner page route refused (or its frame cannot be
  read), so it is not shown. The presence below is the fallback.", and the old presence's layout group was shown.
  Evidence: `capture-refused.json` and `ai-core-presence-refused-fallback-1390x2000.png`.
- **Admin.** `/ai-core` shows the app's existing "Page not found" (AI Core is superadmin only), there is no Presence
  tab and no frame, and both `/api/presence/world/page` and `/sw.js` answer 403.
- **Unit tests.** `tests/unit/test_owner_presence_page_is_staged_unchanged.py` covers the role gate, the bytes against
  the pin, the policy, 409 on a wrong pin, the closure allowlist, the worker never passing through, the middleware
  exception holding only on a 200, and `frame-src 'self'`.
  `frontend/src/test/owner_page_is_the_stage.test.tsx` covers the frame only after activation, no control around
  it, and the fallback without WebGL, without a worker, on refusal, and on a redundant worker.

The PNGs are quantised to 256 colours (the refused capture to 128) to stay under the repository's 500 KB limit. The
pixel comparison above was made on the unquantised captures.

## For the owner to decide

- ~~**No way out of the page inside AI Core.**~~ Decided 2026-12-01 ("Yes, do it"): the loader adds one small
  "Back to AI Core" button in the bottom-right corner (empty in the page) and Esc **from the app document**; both
  return to AI Core's Overview tab. The page is not edited. Esc pressed **inside** the page is left to the page,
  because the page already uses Esc to close its own palette, focused card, incident view, room interior and map. An
  in-frame exit was tried and withdrawn the same day for that reason. App-level Esc is ignored when something else
  claims it (already handled, typed in a field such as the app's own Ctrl+K palette, or inside a dialog). Run
  2026-12-01 (`capture.json`): with focus in the page, Ctrl+K opened the page's palette, Esc closed it, and the frame
  stayed (`page_escape`); with focus in the app, Esc and a click on the button each left to Overview (`exit`).
- **Mock data.** The page shows mock data by design (its README), against directive 50. It is staged as is.

Not verified: a real GPU, Safari and Firefox, a deployed HTTPS host, the Docker image (not built here), and offline use
after a cold start with the API unreachable (the page is served by the API, so offline means the API host is reachable
but the internet is not).
