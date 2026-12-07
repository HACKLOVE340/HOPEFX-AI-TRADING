# AI presence world prototype: source snapshot (2026-11-13, synced 2026-11-26)

Status: PROTOTYPE, MOCK DATA, NOT REVIEWED, NOT PRODUCTION. Nothing here is wired to HOPEFX
trading, orders, risk limits or any real route. Presence is superadmin only (directive 22).

## What this is

A safety snapshot of the single-file Three.js presence prototype built outside the repository
(scratch folder, published only as private artifacts). It exists so the work survives an
environment restart and lands in `main` with the rest of the branch. Decisions it serves:
ADR 0059, ADR 0060, ADR 0061 (proposed), directives 14 to 23 in `docs/ai/OWNER_DIRECTIVES.md`.

## Contents

- `source/proto/`: page source and script (`proto.script.js`, `proto.src.html`), `build.py` (in the tools archive),
  `build_roster.py` (tools archive), test drivers (`*.cjs`), run logs, `physics/` (secondary-motion module),
  `roster/` (262 external plugin agents, all labelled MOCK with no HOPEFX tool access, and
  3,395 deduped skills as per-department chunks).
- `source/proto/assert_helper.cjs` + `assert_helper.selftest.cjs` (see Corrections 2026-11-22). The notes archive's
  `WIRING_CONTRACT.md` was corrected the same day.
- `presence-world-tools-py-2026-11-13.tar.gz`: the Python build and tooling scripts (`build.py`,
  `build_roster.py`, ...). Archived because the repository lint (ruff) covers loose `.py` files and
  these prototype scripts are not written to the repo's standard.
- `presence-world-notes-2026-11-13.tar.gz`: the markdown and text notes (PROGRESS, TODO,
  WORLD_MAP_SPEC, summon design, inventory, verified claims, owner decisions). Archived, not
  loose, because each loose .md/.txt would need a registry entry.

## Deliberately NOT included

- Unsplit built pages (`artifact*.html`, 9 to 10 MB): not committed loose; the 2026-11-27 build is stored as split gzip parts
  under `built/` (see `built/README.md`). Regenerate with `build.py` and `mkart.py`.
- All model files and base64 forms (`*.glb`, `*.b64`, `mich_pig.bin`): the Michelle and Xbot
  characters are Mixamo-derived and may not be redistributed (see the avatar evaluation);
  Cesium Man is CC BY 4.0. Keep assets in private storage.
- `pic.webp` (the owner's picture artwork), `roster/skills.json` and `roster/skills.min.js`
  (over the 500 KB repository limit; regenerate with `build_roster.py`), milestone screenshots
  and vendored libraries (three.js is pinned in the page importmap).

## Restore

    cp -r source/proto ./proto
    tar xzf presence-world-tools-py-2026-11-13.tar.gz
    tar xzf presence-world-notes-2026-11-13.tar.gz
    # place the private assets under proto/assets/, then: python proto/build.py

## Corrections 2026-11-22

Owner-approved corrections after an independent review. Documentation-area files only; no production code changed.

What changed:

1. **Risk-limit proposal removed (directive 15: the presence never reaches financial actions).** In `source/proto/proto.script.js`
   (and `proto.script.M29b.js`, kept byte-identical, `cmp` clean) the `act()` scenario no longer proposes lowering per-trade
   risk. It now proposes pinning the Route panel, a MOCK layout-only action with the same shape (propose, approver card,
   approve / reject / expire, receipt). `refuse()` no longer offers to "draft a tighter limit"; a risk-limit request is a plain
   refusal that says a person changes limits on the Risk page. The audit-ledger mock row "propose tighter limit" became "pin the
   route panel" in the script and in the chunk sources `m6_rooms.js`, `m11_interior.js`, `m21_data.js`.
   Other places in the script that touch financial words, left as they are because they are refusals or read-only displays:
   refusal rows ("raise leverage", "place live order", "cancel an order", "approve a withdrawal", "raise a risk limit": all
   refused), the read-only Risk headroom sheet and the what-if simulation rows (formula, labelled SIMULATED), and mock proposals
   that are not financial ("rotate a test credential", "invoice review note", "note slippage finding", "model bundle (review)"
   access row, which is denied). The non-financial ones are still mock proposals an operator can accept in a room console; if
   the owner wants credential or model-access proposals gone as well, that is a further edit.
2. **Wiring contract corrected.** `proto/WIRING_CONTRACT.md` inside `presence-world-notes-2026-11-13.tar.gz` now
   records: G2 corrected (`GET /api/ai-core/agents` exists, superadmin only); the real response shape of
   `GET /api/ai/presence/signals` (`status` measured/absent, `value`, `source`, `at`, `age_ms`, `durable`, `reason`), a
   field-by-field mapping to the panel reading (absent maps to Unavailable, never zero), an HTTP-outcome to panel-state table,
   each route with file:line and the auth dependency as read, and the list of panels with no real source today. The archive was
   rebuilt with the same internal paths and member order; extracting the old and new archives and diffing the trees shows that
   `proto/WIRING_CONTRACT.md` is the only file that differs. (A loose, reviewable copy plus a `docs/REGISTRY.toml` entry was the
   first choice, but the registry edit was refused by the environment's Semgrep Guardian pre-edit hook, which wanted a login
   this session cannot perform.) Nothing was run; all statements come from reading code at commit 6a7695977.
3. **Test drivers can now fail.** New `source/proto/assert_helper.cjs` (`check(name, condition, detail)`, `finish()` which exits 1 if
   any check failed or zero checks ran) and `assert_helper.selftest.cjs` (run with `node`; shows exit 0 / 1 / 1). The drivers behind
   the latest milestones (`tm29b`, `tm29`, `tm28`, `tm27`, `tm24`, `probe_boot`, `probe_nojs`) have explicit checks whose expected
   values come from `PROGRESS.md` and the recorded `m*_results.txt`. The other 54 `.cjs` files carry a marked
   `TODO: no assertions yet` and exit 1 ("zero checks ran") when they end; no expectation was invented for them.
   The converted checks were replayed (without a browser) against the recorded result JSON: all pass on the recorded runs and a
   page error injected into the data makes them fail.

**Driver results recorded before this change were hand-labelled** (the old drivers contained no assertion, throw or exit code), and
the drivers have **NOT been re-run against a built page** after the conversion. Older notes in the notes archive
(`m8`, `m17`, `m30` results, `act_m10_result.txt`) still quote the old risk-limit card text; they are historical run records and
were left unedited.

What was NOT done:

- The page still cannot be rebuilt or run from this snapshot: `proto.src.html` and the private assets are absent. The edited
  script was only syntax-checked (`node --check`), not executed in a browser.
- The camera tiles in the incident view remain and conflict with directive 23 pending an owner decision.
- The mock residents' simulated activity remains, pending an owner decision.
- 36 `proto.script.*.js` copies remain besides the current one (`M29b` is the current script; the others are older
  snapshots, not deleted because that was not requested). They still contain the old risk-limit scenario text.
- Drivers were not re-run (see above).

## Sync 2026-11-26

Compared the scratch folder of the final prototype (milestone M30, built page `artifact_wip.html` of 10,153,466 bytes)
with this snapshot. Result and what was done:

- Added `source/proto/proto.src.html` (49,389 bytes, ASCII, the page template; it was missing, which is why the page could not
  be rebuilt from here).
- Added `presence-world-notes-delta-2026-11-26.tar.gz` (65 members, about 53 KB): the newer `PROGRESS.md` (M30 section) and
  `TODO_ENVIRONMENT.md`, the refreshed `m10`..`m30` result files (the scratch ones are newer: they include the M30 re-runs),
  and 50 small new files (run logs, `m30b.sh`, `physics/test.html`, `cmp_*.html`). Non-ASCII characters in these members were
  replaced by `\uXXXX` escapes (a mechanical transform; run records otherwise byte-for-byte). `detect-secrets` found nothing.
- NOT overwritten, on purpose: `proto.script.js` / `proto.script.M29b.js`, `m11_interior.js`, `m6_rooms.js`, `m21_data.js` and the
  `WIRING_CONTRACT.md` in the 2026-11-13 notes archive. The scratch copies are the older, pre-correction versions (the 2026-11-22
  corrections live here). The built page `artifact_wip.html` embeds the OLD script (verified by searching the escaped script text
  inside the page): it still contains the risk-limit proposal that directive 15 removed. See REMAINING.md P-4.
- Test drivers (`t*.cjs`, `tm*.cjs`): the repository copies carry the 2026-11-22 assertion edits; scratch `tm27.cjs` and `tm26.cjs`
  have small M30 edits (first Esc closes the incident view; category filter) that were NOT merged. Other differences are one
  trailing newline added by the hooks.
- Excluded and why: built pages (`artifact*.html`, `proto.local.html`, `proto.publish.html`, 9 to 10 MB), `*.b64`, `*.bin`,
  `assets/*.glb` (Mixamo-derived models, private review only), `pic.webp` and `picture.b64` (owner picture), `roster/skills.json`
  (1,173,448 bytes) and `roster/skills.min.js` (577,712 bytes) over the 500 KB limit, `vendor/` (113 files, 3.1 MB of three.js
  addons), 427 screenshots and `milestones/` images, 14 older `proto.src.*.html` variants.
- File counts: scratch folder 818 files (excluding `assets/`); snapshot before 195 distinct files (151 loose in `source/` plus
  archive members), after: 196 distinct plus the delta archive.
- Rebuild from the committed files: NOT possible. `build.py` reads `picture.b64`, five model `.b64` files, `roster/skills.min.js`
  and `vendor/three.module.js`, none of which are committed. The command in the scratch folder is `python3 build.py && python3
  mkart.py`; it was not run here (UNVERIFIED).
- What remains to do on the prototype: [REMAINING.md](REMAINING.md).

## Limits (honest)

Measured only in software GL (about 1 fps). Real-GPU frame rate and Chrome/Windows first paint
are UNVERIFIED. The match to the reference picture is partial. This snapshot is a point in time;
the prototype may have moved on in the scratch folder.

## Built page, 2026-11-27

`built/` holds the page rebuilt from the corrected sources (12 gzip-tar parts, `SHA256SUMS`, reassembly steps in
`built/README.md`). It embeds the Mixamo-derived models and the owner's picture: private review only, do not publish
or share the repository or the file. Rebuild verified: the page was built in a scratch copy from the corrected
`proto.script.js` plus the private inputs, opened headless with no console errors, and the 2026-11-22 risk-limit
text is absent. Note: `build.py` in the scratch folder hardcodes the scratch folder as its working directory, and
`mkart.py` reads `proto.publish.html` from the current directory and writes `artifact_wip.html` unless `FINAL=1`.

## Corrections 2026-11-27 (camera tiles removed)

PRIVATE REVIEW ONLY: the built page embeds Mixamo-derived models and the owner's picture; the repository is private.

Directive 23 and the owner's camera decision of 2026-11-27 (T0-06 = B: short evidence retention, 7 days as a planning default,
owner-only, audited, consent until revoked; the build of any camera storage is gated on the privacy impact assessment) mean no
camera tile may imply a real feed. Changed in `source/proto/`:

- `proto.script.js` (and the chunk source `m29b_incident.js`): the six mock camera tiles, their animated test pattern, their mock
  authorisation states, the camera squares on the incident map and the "close the cameras" prompt are removed. The incident view now
  shows the map and the incident panel plus a labelled empty state: "No camera connected. Live view only, consent per session."
  with a line that nothing is recorded or stored and no webcam is opened. The palette still understands "camera" words (and still
  refuses "turn on the camera", L3) but opens the map with that empty state. `proto.src.html`: tile CSS removed, button text now
  "Open incident view (map; no camera connected)".
- `tm29b.cjs` rewritten for the new behaviour. Run in a scratch build (headless Chromium, software GL): 14 of 14 checks pass in
  full and reduced motion, zero page errors, zero `getUserMedia` calls. The screenshot was inspected.
- `proto.script.M29b.js` is an older snapshot and is NOT updated: it still contains the tiles and now differs from `proto.script.js`
  (the 2026-11-22 note that it was byte-identical no longer holds). `USER_GUIDE.md` and `PROGRESS.md` inside the notes archives still
  describe the tiles (not edited; archives not rebuilt). The built page in `built/` predates this change until it is rebuilt.

## Corrections 2026-11-27 (tests and adapter)

- `source/proto/run_drivers.cjs`, `drivers.manifest.json` and `DRIVERS.md`: one runner prints a summary table for all drivers; 52 drivers that asserted nothing were converted (real checks or smoke checks) or marked exploratory. See `DRIVERS.md` for the measured results and the command.
- `source/proto/presence_adapter.js` and `test_adapter.cjs` with `fixtures/presence_route_fixtures.json` (real route output): the prototype-level wiring adapter (WIRING_CONTRACT B-1). No live backend is called. Everything without a real source is marked MOCK.
