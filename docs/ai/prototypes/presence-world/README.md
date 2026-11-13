# AI presence world prototype: source snapshot (2026-11-13)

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
- `presence-world-tools-py-2026-11-13.tar.gz`: the Python build and tooling scripts (`build.py`,
  `build_roster.py`, ...). Archived because the repository lint (ruff) covers loose `.py` files and
  these prototype scripts are not written to the repo's standard.
- `presence-world-notes-2026-11-13.tar.gz`: the markdown and text notes (PROGRESS, TODO,
  WORLD_MAP_SPEC, summon design, inventory, verified claims, owner decisions). Archived, not
  loose, because each loose .md/.txt would need a registry entry.

## Deliberately NOT included

- Built pages (`artifact*.html`, 9 to 10 MB): regenerate with `build.py`.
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

## Limits (honest)

Measured only in software GL (about 1 fps). Real-GPU frame rate and Chrome/Windows first paint
are UNVERIFIED. The match to the reference picture is partial. This snapshot is a point in time;
the prototype may have moved on in the scratch folder.
