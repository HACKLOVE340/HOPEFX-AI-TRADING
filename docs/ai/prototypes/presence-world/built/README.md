# AI presence world prototype: built page, 2026-11-27 (SUPERSEDED, see rebuild-2026-11-27-camera-removed/)

**Superseded 2026-11-27:** the parts and SHA256SUMS described below were removed after the rebuild in `rebuild-2026-11-27-camera-removed/` round-tripped (sha256 equal after reassembly). The old page still contained the mock camera tiles. The notes below are history.

Status: PROTOTYPE, MOCK DATA, NOT REVIEWED, NOT PRODUCTION. PRIVATE REVIEW ONLY: do not publish or share this
repository or this file. The page embeds Mixamo-derived models (Michelle, Xbot) that may not be redistributed
(owner decision, directive 19, ADR 0060 decision 5) and the owner's picture. The repository
HACKLOVE340/HOPEFX-AI-TRADING was checked PRIVATE on 2026-11-27 with `gh api repos/HACKLOVE340/HOPEFX-AI-TRADING --jq .private`
(returned `true`). If that ever changes, this folder must be removed from the repository first.

## What it is

The single-file Three.js presence prototype (HOPEFX AI Hub, mock data, superadmin only, read-only), built on
2026-11-27 from the corrected sources in `../source/proto/`, so it carries the 2026-11-22 correction (directive 15):
the risk-limit proposal is gone; the act scenario proposes pinning the Route panel (a mock, layout-only action).
Built page: 10,153,624 bytes, ASCII only, sha256 `92546096a6121c573dd52fea5fe92bf4b7b4f282f8c43f147455b48098c5619c`.
Source commit it was built from: `6997dc24c` (tip of `claude/brave-hamilton-f9ih9s` when built); build inputs not in
the repository (picture, model `.b64` files, `roster/skills.min.js`, `vendor/three.module.js`) came from the private
scratch folder.

## Reassemble

    cd docs/ai/prototypes/presence-world/built
    mkdir -p /tmp/presence-page && cat presence-world-page-2026-11-27.tgz.part* | tar xzf - -C /tmp/presence-page
    grep ' presence-world-page-2026-11-27.html$' SHA256SUMS | ( cd /tmp/presence-page && sha256sum -c - )
    sha256sum -c SHA256SUMS --ignore-missing    # also verifies every part

Open `/tmp/presence-page/presence-world-page-2026-11-27.html` in a browser. It loads three.js 0.186.1 from unpkg
(importmap), so it needs network access to unpkg.com.

## Why parts

The page is far over the repository's 500 KB per-file limit (which was not changed), so it is stored as a gzip tar
split into 12 fixed-size parts (11 of 400,000 bytes and one of 140,734; 4,540,734 bytes in total). The unsplit page is not committed.

## Verification (2026-11-27)

Opened headless (Playwright Chromium, software renderer, deviceScaleFactor 1, three.js served from a local copy of the same
version): WebGL true, rendering frames, no console errors, only two three.js deprecation warnings (`THREE.Clock`,
`PCFSoftShadowMap`). The removed phrases ("propose tighter limit", "APPROVE A TIGHTER LIMIT", "per-trade risk 1.0%",
"draft a tighter limit", "lower per-trade risk") occur 0 times; the corrected text ("pin the route panel", "Route panel pinned",
"APPROVE PINNING THIS PANEL") is present. Round trip: reassembled parts hash to the sha256 above.
Not verified: behaviour beyond the first 25 seconds, other viewports, real GPU, any user interaction flow.
