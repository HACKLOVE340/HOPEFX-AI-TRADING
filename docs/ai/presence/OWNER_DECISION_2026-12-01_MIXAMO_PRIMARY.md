# Owner decision 2026-12-01: the Mixamo-derived character is the primary presence character

Status: **decided by the owner, 2026-12-01.** This record amends the ADR 0060 /
directive 19 note that Mixamo-derived models (Michelle, Xbot) are "private-review
only". The earlier records are left unedited.

## Decision

1. The presence draws the owner's **own local copy** of the Mixamo-derived
   prototype character (Michelle or Xbot, as in the approved reference render)
   as its **primary** character.
2. **Rose** (CC0 VRM, ADR 0066) is the first fallback.
3. The **built-in figure** is the last fallback.
4. This is for the owner's personal superadmin use. Nothing is sold or redistributed.

## How it is enforced (built 2026-12-01)

| Rule | Where |
|---|---|
| Order mixamo → rose → builtin, naming each skipped one and why | `frontend/src/hub/character/characterOrder.ts` (`CHARACTER_ORDER`, `resolveCharacter`, `describeCharacter`) |
| Never committed, never fetched from the internet, never a public file | the owner installs it with `python scripts/fetch_presence_character.py --private <file.glb> [--sha256 <hex>]`, or sets `PRESENCE_CHARACTER_PATH`. It is copied to `.cache/hopefx-presence/` (gitignored by `/.cache/`, and excluded from images by `.dockerignore`), outside `frontend/public`, so no static URL serves it. `PRESENCE_CHARACTER_DIR` overrides the folder |
| Served to the superadmin only | `GET /api/presence/character/private` (`api/presence_character.py`, `require_role(PRESENCE_ROLE)`, `Cache-Control: private, no-store`); `tests/unit/test_private_presence_character_route.py` |
| Pinned by sha256 | `character.json` beside the file: the server refuses bytes that do not match (409), and the browser re-checks them against the `X-Character-Sha256` header. Without `--sha256`, the pin is taken from the file at install time. It then detects later changes, but it does not prove where the file came from |
| Measured motion only | `PrivateCharacterCanvas.tsx`: head tilt/sweep from `chooseHeadMode`, breathing scaled by attention, nothing under reduced motion. The file's own clips (dance or walk) are **not** played. A Mixamo rig has no visemes, so its mouth does not move with speech |
| Which character is in use is shown | the `role="status"` caption under the character |
| Superadmin only | unchanged (`PRESENCE_ROLE`) |

Tests: `frontend/src/test/presence_character_fallback_order.test.ts` (written
first; it failed on the pre-change tree because the module did not exist),
`tests/unit/test_private_presence_character_install.py` (3 of 4 failed before) and
`tests/unit/test_private_presence_character_route.py` (6 of 6 failed before).

## Licence terms: UNVERIFIED

The Mixamo FAQ (`https://helpx.adobe.com/creative-cloud/faq/mixamo-faq.html`) and
Adobe's General Terms (`https://www.adobe.com/legal/terms.html`) could not be read
on 2026-12-01: this session's network proxy refused both hosts with 403. No text,
so no hash. The terms are **UNVERIFIED**, and this record proceeds on the owner's
decision. For context only: the 2026-11-13 evaluation
(`docs/ai/research/2026-11-13/AVATAR_ASSET_AND_TOOLING_EVALUATION.md`) quotes the
Adobe community FAQ: free use in projects, but "the only thing you can't do is
distribute the raw character and animation files". Loading the owner's own file
on the owner's own superadmin page is not distribution of that file. Serving it to
other users would be. That is why it is not a static file and why the route is
superadmin only. Note that every superadmin account can load it. Re-read the terms at the source when a network that allows it is
available, and record the URL, date and sha256 here.

## Not verified

No Mixamo file is on this host, so the full-body render has not been seen
running. Only the fallback path (built-in figure, both reasons named) is tested.
