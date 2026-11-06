# 0049. The presence is alive exactly as much as the evidence is alive

- Status: accepted
- Date: 2026-11-06
- Requires: 0045 (the picture is the scene), 0046 (price it or refuse it), and the presence truth chain (`hub/presence.ts`)

## Context

The owner put the live Presence screenshot beside the intent and named the gap:
the picture does not *behave* like the references it was built from — it does
not come to life, react in real time, or read as a Jarvis-class interface. The
screen had truth (state derived from real inputs, hotspots over the panels)
but no *life*: thin static traces, no reaction to data, no reaction to voice,
no parallax, nothing that moved because the system moved.

The repository's own rule (§5.9 of the gap register; the `HologramPanel`
defect `presence.ts` was written to kill) is that a presence which invents its
own mood lies. So "come to life" had to be specified behaviourally before it
was drawn.

## Options considered

- **Decorative ambience** — a loop of glows and particles on a timer. Rejected:
  it is the `HologramPanel` defect at scale, animating analysis that never
  happened; an outage would look identical to a working day.
- **A 3D avatar rebuild** (three.js head, lip-sync, provider avatars). Rejected
  for now: 0045 fixed the face as the owner's artwork, and the reference
  integrations (D-ID, ACE, LiveKit) need credentials and runtime canaries the
  deployment does not have. Revisit only as a governed provider track.
- **Evidence-driven life over the approved artwork** — canvas light whose every
  motion is a function of measured inputs. Accepted.

## Decision

The picture gains a fourth layer — the **life layer** (canvas 2D, no new
dependencies, `aria-hidden`, pointer-events none) — governed by five rules:

1. **Five channels, one derivation.** `channelLevels(inputs)` in
   `hub/presence.ts` reads the *same* inputs `derivePresence` reads and
   classifies each panel's evidence as flowing (1), present-but-still (0.5),
   or dark (0). A light filament flows panel→core only while that channel
   flows; still draws still; dark draws nothing.
2. **News travels.** When a channel's level *changes*, a pulse rides the
   filament into the core and the core flares — recovery arrives bright, loss
   arrives in the current tone. The interface reacts because the system
   changed, never on a timer. The first reading is arrival, not news.
3. **The figure breathes with the derivation.** Aura, core, and motes track
   `presence.intensity`; the speech envelope runs only while `speaking` is a
   measured true (the one decorative number, bounded, and it stops the moment
   speech stops); thinking/listening orbit sparks come from the state the
   derivation chose.
4. **Dead means still.** An offline/dead presence empties the canvas — the
   picture returns to being a picture. No amount of code may keep it moving
   through an outage.
5. **Motion respects the operator.** Under `prefers-reduced-motion` the loop
   never starts and the summon beacon is still; a hidden tab does no work; the
   parallax moves the whole frame as one (hotspots cannot drift), only for
   `pointer: fine`, and by millimetres.

Colours resolve at runtime from the theme's CSS variables — no literal colour
in the engine — so the scene follows the theme and an unreadable variable
degrades to less light, never a wrong colour.

## Consequences

- The Presence tab now visibly *is* the system: kill the feed and the market
  filament dies in front of the operator; lose the last provider and the model
  route goes dark; risk measured becomes risk seen.
- The one synthetic number (the speech envelope) is documented, bounded, and
  gated on a measured flag — the line between presentation and fabrication is
  written down and testable.
- Future voice work (WebAudio analyser on the owned TTS element) can replace
  the envelope with measured amplitude without touching the engine's contract.

## Evidence

```bash
cd frontend && npx vitest run src/test/presence_life.test.tsx \
    src/test/presence_picture.test.tsx   # 10 new + 15 existing pins
.venv/bin/python -m pytest tests/unit/test_frontend_colour_ratchet.py \
    tests/unit/test_frontend_size_ratchet.py -q
```
