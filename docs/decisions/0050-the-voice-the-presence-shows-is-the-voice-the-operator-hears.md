# 0050. The voice the presence shows is the voice the operator hears

- Status: accepted
- Date: 2026-11-06
- Requires: 0049 (the presence is alive exactly as much as the evidence is alive)

## Context

ADR 0049 allowed exactly one synthetic number: the speech envelope that moved
the presence core while the platform talked, because nothing measured the
audio. It was documented, bounded, and gated on a measured speaking flag —
but it was still the engine imagining a voice.

The cloud TTS path owns a real `<audio>` element. An owned element can be
analysed. The excuse was removable, so it had to be removed.

## Options considered

- **Keep the envelope.** Rejected: the whole point of 0049 is that the line
  between presentation and fabrication is a documented line — and this was
  the one fabrication left on the friendly side of it.
- **Analyse the owned element (WebAudio AnalyserNode).** Accepted: real RMS,
  measured while the operator actually hears the utterance.

## Decision

The speech envelope is demoted to a fallback. The hierarchy in the engine is
now explicit and pinned by tests:

**measured level → documented envelope → silence.**

- `hub/voiceLevel.ts` measures the owned element: one AudioContext for the
  app's lifetime (never closed — an element routed to a closed context is
  silent, and a presence that eats the platform's voice is worse than one
  that guesses), a fresh source node per utterance element, RMS scaled and
  clamped to 0..1.
- The level travels on a polled module, not the speech bus: it changes sixty
  times a second and only pixels consume it, so no component re-renders for
  a measurement.
- null is not zero: the Web Speech path, an unsupported browser, or a failed
  attach all publish null, and null falls back to the documented envelope —
  never to a pinned-silent core.
- Failure measures nothing; it never breaks playback. Every step is guarded,
  and the fallback is always "unmeasured".

## Consequences

- The presence core now tracks the voice the operator actually hears, at the
  amplitude the operator actually hears it at.
- The one synthetic number left in the engine is a documented fallback for
  unmeasured browsers, not the primary signal.
- The Web Speech path (no analysable element) keeps the envelope until a
  browser-exposed measurement exists; the contract accepts it as fallback,
  not as truth.

## Evidence

```bash
cd frontend && npx vitest run src/test/presence_life.test.tsx  # voiceLevel + hierarchy tests
npx tsc --noEmit && npx eslint src/hub/voiceLevel.ts src/hooks/useVoice.ts
```
