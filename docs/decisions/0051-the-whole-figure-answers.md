# 0051. The whole figure answers — the body is the interface

- Status: accepted
- Date: 2026-11-06
- Requires: 0049 (life = evidence), 0050 (measured voice)
- Reads: `ACTIVE_PRESENCE_VOICE_HANDOFF.md` as recorded on the
  `340fc2bc` line (under its `docs/ai/`) (owner scope, 2026-10-16): an active head, not a static
  image; explicitly coarse reactions where timing is unavailable; no invented
  lip sync; no unseen rig; the approved artwork preserved as reference.

## Context

The fresh live screenshot showed a figure whose chest and halo moved while
the body stood frozen — and captions that washed out against the panels.
0049 lit the scene's furniture; the figure itself still answered with only
its heart. The owner's 2026-10-16 handoff already specified this: listening,
processing and interruption reactions on the figure itself.

## Options considered

- **Fake lip sync / a moving PNG.** Forbidden outright by the handoff (§3, §5).
- **Wait for a reviewed gold rig asset.** The honest end-state, but it needs
  an asset review the owner must approve; the body cannot wait frozen.
- **Body-tracked evidence light** — coarse, honest, whole-figure reaction
  drawn over the approved artwork. Accepted: this is exactly the handoff's
  "explicitly coarse reaction" sanction, extended to the whole body.

## Decision

The figure gains an energy anatomy, measured on the print, with every path
running extremity → core → mind so flowing light moves *toward the head* —
data rising into the mind is the picture's grammar. Each region answers to
one evidence channel, so the body is the interface:

- **spine** (pelvis→crown) ← presence — the nervous system itself;
- **arms** (hands→heart) ← agents — the hands are the work;
- **legs** (feet→hips) ← market — grounded in the feed;
- **halo** ← model route — the mind, already lit by state sparks.

A dark channel visibly dims its region — the body loses the limb in front of
the operator. The measured voice (0050) loudens and widens the spine only:
speech is spoken by the whole trunk, not gesticulated by the arms. Breath
still modulates everything.

Legibility: the status/risk chips and the reason/budget captions become
self-dark glass (blurred, near-black ground, fallback chained) so they stay
readable over the brightest artwork even where `--bg` resolves light — the
live screenshot showed washed-out chips.

## Consequences

- The whole figure now reacts: breath, voice, channel news, and regional
  evidence — every motion traceable to a measured input, per 0049's rule.
- The reviewed gold rig remains the owner's requested end-state (handoff §5);
  this decision does not claim it. Transformations (handoff §6) and
  real-browser device canaries (handoff §9) remain open governed work.
- The body map is declared, tested, and honest about which limb carries which
  evidence — an operator can learn the body's language because the language
  is pinned.

## Evidence

```bash
cd frontend && npx vitest run src/test/presence_life.test.tsx   # body-region tests
npx tsc --noEmit && npx eslint src/hub/presenceLife.ts
```
