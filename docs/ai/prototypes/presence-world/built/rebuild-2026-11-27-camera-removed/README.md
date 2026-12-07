# AI presence world prototype: rebuilt page, camera tiles removed (2026-11-27)

Status: PROTOTYPE, MOCK DATA, NOT REVIEWED, NOT PRODUCTION. PRIVATE REVIEW ONLY: do not publish or share this repository or this
file. The page embeds Mixamo-derived models (Michelle, Xbot), which may not be redistributed (directive 19, ADR 0060 decision 5), and the
owner's picture. The owner confirmed in writing on 2026-11-27 (T0-09) that the first published artifact link is private; the repository
cannot verify that. The repository was checked PRIVATE on 2026-11-27 (`gh api repos/HACKLOVE340/HOPEFX-AI-TRADING --jq .private` returned `true`).

## What it is

The single-file presence prototype rebuilt from the CURRENT sources in `../../source/proto/` (commit `cf4ca6f6b` of
`landing/presence-queue-2026-11-27`), same method as `../README.md` (`build.py` then `FINAL=1 mkart.py`, run in a scratch copy with
`d=` repointed so the scratchpad originals are untouched). It supersedes the 2026-11-27 morning build: the mock camera tiles are gone from
the incident view (directive 23, owner decision T0-06 = B) and replaced by a labelled empty state. Built page: 10,148,370 bytes, ASCII only,
sha256 `e8a5b38680b464216c85b4fe4cffd2bd94789a6602e0472bf188477e03857b91`. Build inputs not in the repository (picture, model `.b64` files, `roster/skills.min.js`, `vendor/three.module.js`) came from private scratch.

## Reassemble

    cd docs/ai/prototypes/presence-world/built/rebuild-2026-11-27-camera-removed
    mkdir -p /tmp/presence-page && cat presence-world-page-2026-11-27-camera-removed.tgz.part* | tar xzf - -C /tmp/presence-page
    grep ' presence-world-page-2026-11-27-camera-removed.html$' SHA256SUMS | ( cd /tmp/presence-page && sha256sum -c - )
    sha256sum -c SHA256SUMS --ignore-missing

It loads three.js 0.186.1 from unpkg (importmap), so it needs network access to unpkg.com. Stored as 12 gzip-tar parts (11 of 400,000 bytes and one of 140,527); the unsplit page is not committed and no file exceeds 500 KB.

## Verification (2026-11-27)

Round trip: the parts reassembled to a file with the sha256 above (equal). Opened headless (Playwright Chromium, software GL, three.js served from a local copy of the same
version through a route intercept): WebGL true, 40 frames rendered, no page errors, no console errors; warnings only the two three.js deprecations
(`THREE.Clock`, `PCFSoftShadowMap`); the page's own error list holds only the expected watchdog notice (loaded machine). Text checks on the built file: 0 occurrences of
"propose tighter limit", "APPROVE A TIGHTER LIMIT", "per-trade risk 1.0%", "draft a tighter limit", "lower per-trade risk", "TEST PATTERN", "MOCK FEED", "camtile", "incTiles";
the corrected text ("pin the route panel", "APPROVE PINNING THIS PANEL") and "No camera connected" are present. Opening the incident view in the page produced 0 camera tiles and the empty state.
Not verified: a real GPU, other viewports, interaction flows beyond the incident view, the driver suite against this exact file (the drivers ran against the equivalent `proto.local.html`).
