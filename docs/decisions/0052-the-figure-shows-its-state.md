# 0052. The figure shows its state — listening stills, thinking climbs, the cut flares

- Status: accepted
- Date: 2026-11-06
- Requires: 0051 (body is the interface), 0050 (measured voice)
- Reads: the owner's presence handoff on the `cccfa53c` line — listening,
  processing and interruption reactions are named requirements, with
  explicitly coarse reactions sanctioned where precise timing is unavailable.

## Context

0051 gave the body evidence channels, but the figure did not yet answer its
own state. The handoff names three: listening, processing, interruption.
The presence store already owns the words — and already documents the one
honest interruption signal: "listening beats speaking, because if both are
true the user has interrupted and the presence follows the user."

## Options considered

- **Wait for precise provider timing events.** The handoff already answers
  this: timing is often unavailable, and coarse reactions are explicitly
  sanctioned. Waiting would freeze the body through exactly the states the
  handoff names.
- **Invent interruption signals (timers, synthetic events).** Forbidden by
  the house rule: every motion traces to a measured input. Rejected.
- **Measure the store's own documented precedence** — speech sounding one
  frame, `listening` the next — and let the engine read the cut from that.
  Accepted: the signal already existed in `presence.ts`; the engine only
  measures what the store already asserts.

## Decision

Three state reactions, each read off a measured input — the engine measures
the transition, it does not invent an event:

- **listening** — the body stills and leans in: breath modulation narrows
  (a calmer chest), the arms attune (+0.05 alpha). The operator is heard.
- **thinking** — a crest climbs the spine, pelvis to crown (period ~2.7 s),
  the spine stroked per segment so the rising brightness can be pointed at.
  Data rising into the mind, made visible.
- **barge-in** — speech sounding one frame, the microphone owning the next:
  the whole body flares once (alpha +55%, width +20%) and decays with a
  0.4 s time constant, exposed as `interruptGlow`. Listening that was never
  speaking is attention, not interruption — the flare fires only on the cut.

Risk, the one channel with no body region, gains the **guard** — the
shoulder yoke. The figure carries risk on its shoulders: sized, gated,
honest. Reduced motion is safe by construction: the loop never starts.

## Consequences

- Every handoff-named state now has a whole-figure answer; all coarse, all
  traceable to a measured transition or a measured channel.
- `interruptGlow` is public: UI copy or tests can read the same envelope the
  body displays, so the flare cannot drift from the truth.
- Still open by the handoff: the reviewed gold rig, precise lip sync (never
  to be invented), transformations, and real-device canaries.

## Evidence

```bash
cd frontend && npx vitest run src/test/presence_life.test.tsx   # 23/23
npx tsc --noEmit && npx eslint src/hub/presenceLife.ts
```
