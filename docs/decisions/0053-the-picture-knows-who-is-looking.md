# 0053. The picture knows who is looking — measured attention, not a camera

- Status: accepted
- Date: 2026-11-06
- Requires: 0051 (body is the interface), 0052 (the figure shows its state)
- Reads: the owner's hub line (`cccfa53c`) — `frontend/src/hub/attention.ts`
  and the 2026-10-13 checkpoint ("Measured panel attention translates the
  artwork within bounded offsets; reduced motion disables translation").

## Context

§18 asks for attention-aware interaction. The owner's own line already
answered the privacy question — *the cheapest way to respect somebody's
privacy is not to need their permission* — with a measured, camera-free
attention module, and promised bounded artwork translation driven by
measured panel attention. This branch had neither; its breath ran the same
for an empty room as for its operator.

## Options considered

- **Webcam gaze tracking.** Expensive, needs consent, and the owner's
  write-up already rejects it. Rejected.
- **Invent idle motion.** Violates the house rule that every motion traces
  to a measured input. Rejected.
- **Port the owner's measured attention and lean toward panel news.**
  Accepted — their module is the documented design; this branch adopts it.

## Decision

- `hub/attention.ts` joins this branch: four states from visible / focused /
  input-recency. **Unknown is not away** — nobody-looked keeps breathing
  rather than appearing dead; **away animates nothing** — an empty room
  gets no frames. `usedCamera` is `false` by construction, stated so any
  caller can prove it.
- The engine's idle breath obeys the measured amplitude: away stills the
  body; present breathes at rest; engaged breathes lightly.
- The artwork leans toward the panel whose evidence last changed — the
  engine's own pulse log is the news input, levels anchor the weight —
  bounded to 12×9 picture pixels by construction, eased, applied to the
  artwork image (so pointer parallax and attention compose). Away rests it
  at centre.
- A labelled harness, `?presenceDemo=1`, seeds the picture with bounded
  deterministic evidence and badges it on its face — **demo evidence — not
  live** — so a sandbox without a broker feed can still show the anatomy
  respond. Without the parameter the module is inert. Demo evidence never
  reaches task authority, trading, or the transcript.

## Consequences

- The picture now answers three audiences: evidence (0051), its own state
  (0052), and its operator's attention (0053) — every motion measured.
- Reduced motion disables the lean and the loop by construction (the frame
  loop never starts; `idleMotion`'s floor is the second lock).
- The demo harness is for observation only; any authority-adjacent use of
  `presenceDemo` would be a dead control wearing artwork and must fail
  review.

## Evidence

```bash
cd frontend && npx vitest run src/test/attention.test.tsx src/test/presence_life.test.tsx src/test/presence_demo.test.tsx
npx tsc --noEmit && npx eslint src/hub/attention.ts src/hub/presenceDemo.ts
```
