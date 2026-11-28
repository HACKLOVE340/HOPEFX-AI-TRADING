# 0045. The presence's face is the picture, and the picture's controls sit on the picture

- Status: superseded by 0066
- Date: 2026-11-06

## Context

On 2026-11-06 the owner sent a screenshot of the live AI presence (`/ai-core`,
Presence tab) next to the approved reference picture, and wrote: the screenshot
"is showing another thing entirely, another user interface, totally different".
The instruction: the approved picture is the presence; the drawn head is to be
removed entirely; the picture is wanted "exactly, without removing anything from
it"; and the work was to stop jumping between tasks and follow a plan.

What the screenshot showed, and why:

1. **The chamber had replaced the picture.** `PresencePanel.tsx` passed
   `composition="command_center"` (since 2026-11-03, per
   `docs/ai/PRESENCE_COMMAND_CENTER.md`), so the idle plane rendered the ambient
   panel-stack — Presence, Model Route, Agents, Risk — with the canvas-drawn
   head (`hub/head.ts`) at its centre. That is a different user interface from
   the approved artwork, and the drawn head is precisely what the owner has now
   excluded twice.
2. **The artwork in the tree was the previous print.**
   `public/hub/ai-core-presence.webp` (1536×864) carried five glass pedestal
   nodes at its base; the owner's current print (2560×1440, same 16:9) replaces
   them with the "AI HUB · SUMMON ANY WORKSPACE" band and two light pillars.
   Every overlay coordinate in `PresencePicture.tsx` — hotspots, sparkline,
   risk lamps, word highlight, masks — was measured on the old print.

Also measured at decision time: the F1 runtime-failure matrix's Trade row had
just been found passing only because the page crashed before rendering — a
reminder that a control that cannot run is not a control — and the same
discipline applies here: whichever composition owns the plane must be the one
the tests assert, not whichever one happens to render when the app boots.

## Options considered

- **Keep the chamber as the default, restyle it toward the picture.** Costs:
  a third design, hand-built, forever chasing a picture the owner already
  approved — and it keeps the drawn head, which the owner has explicitly
  removed from the presence.
- **Render the approved picture and keep the chamber as an alternate
  composition.** Costs: two idles can stack if a caller asks for both, and the
  chamber's ambient panels need a home for their measurements when the picture
  is the face.
- **Make the picture the face, demote the chamber to a caller-selectable
  composition, and re-measure every overlay onto the owner's print.** Costs:
  the overlay geometry must be re-derived whenever the print changes — which is
  a cost on purpose: the old hotspots surviving a new picture is how dead
  controls happen.

## Decision

1. `PresencePanel` passes `composition="stage"` — the picture — by default, and
   exposes `composition` as a documented prop so the ambient field remains
   reachable for callers and tests. `PresenceStage`'s docs say the chamber held
   this seat 2026-11-03 → 2026-11-06 and was reversed by the owner.
2. The artwork file is the owner's 2026-11-06 print, at the same path
   (`/hub/ai-core-presence.webp`), scaled to the SVG space (1536×864). Nothing
   in the print is re-drawn, dropped or added in code.
3. Every overlay sits on the new print, measured (5% grid + pixel scans):
   five panel hotspots; sparkline 403–494 × 198–239; risk lamps x1256, rows
   448/462/476/490; word rows from y187 step 12.7; state dot (271,213); globe
   ring (1201,419); halo/orbit/platform rings re-centred; ONLINE and risk masks
   moved to the printed text.
4. The five pedestal hotspots (Simulation, Model Governance, Transparency,
   Operations, Audit) are retired — the print no longer contains the pedestals,
   and a button over an element that is not in the picture is a dead control.
   The print's own bottom band becomes one real control ("AI Hub: summon any
   workspace"), wired to open the Ask input as an overlay; with no caller-supplied
   summon it stays art, never a button that does nothing.
5. The drawn head (`hub/head.ts`, `PresenceCore`) does not render in the
   picture composition; it remains for the standalone core and the
   command-center composition only.

## Consequences

- Replacing the artwork is now a measured act: the picture test pins the
  hotspot geometry, so a new print ships with new numbers or not at all.
- The chamber's ambient panels (Agents, Market, feed age) lost their default
  stage; the measurements they display still flow through `planeFacts` and are
  pinned by tests that now select the composition explicitly.
- The Ask overlay is the only new chrome over the artwork, and only after the
  operator summons it.
- Any future "make the presence look like X" request resolves against the
  artwork file, not against a procedural reconstruction of it.

## Evidence

```bash
# The print, its size, and the geometry that pins the overlays:
identify frontend/public/hub/ai-core-presence.webp          # 1536x864
cd frontend && npx vitest run src/test/presence_picture.test.tsx
# The composition the app actually wears:
grep -n "composition" frontend/src/components/ai/PresencePanel.tsx
# The full hub/presence surface:
cd frontend && npx vitest run $(ls src/test | grep -E '^(hub_|presence_|ai_core|superadmin)' | sed 's|^|src/test/|')
```
