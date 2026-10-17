# Voice playback ownership — 2026-10-17

## Scope

This note records the bounded correction for the audited global playback race in `frontend/src/hooks/useVoice.ts`. It does not change `PresencePanel`, `conversation.ts`, UI/design/trading paths, provider contracts, or approved-head identity.

## Change

- Added `frontend/src/hooks/playbackOwnership.ts`, a small module singleton that gives each mounted `useVoice` instance a lease over document playback.
- A newer lease synchronously preempts the previous hook, invalidating its existing `speechEpoch`, stopping its per-hook cloud audio, and cancelling document-global Web Speech when applicable.
- Probe, cloud-TTS, fallback, boundary, ended, and error paths now require both the existing epoch and current ownership, so stale async work cannot reclaim playback.
- `cancelSpeak` and unmount only cancel document-global speech or clear the shared speech bus when the calling hook is the current owner. A stale/non-owner hook may clear only its own local state.
- Shared speech-bus publication is ownership-gated; owner cancellation/unmount clears it, while a non-owner cannot erase the active owner’s frame.

## Tests added first

`frontend/src/test/voice_speech_ownership.test.ts` now mounts two hooks and covers:

1. Browser-global owner preemption, old-hook `cancelSpeak`/unmount isolation, and bus cleanup.
2. Delayed cloud response from a preempted hook cannot create playback or reclaim bus state.
3. Active cloud audio is paused on preemption, but later old-hook cancellation/unmount does not pause the new owner.

## Verification

All commands were run from `frontend/` with installed dependencies:

- `npx vitest run src/test/voice_speech_ownership.test.ts --reporter=verbose` — **PASS**, 1 file / 7 tests.
- `npx vitest run src/test/voice_speech_ownership.test.ts src/test/useVoice.test.ts src/test/voice_microphone_filtering.test.ts src/test/presence_voice_submission.test.tsx src/test/voice_conversation.test.ts src/test/hub_voice_conversation.test.ts --reporter=verbose` — **PASS**, 6 files / 83 tests.
- `npm run typecheck` — **PASS** (`tsc --noEmit`).
- `npx eslint src/hooks/useVoice.ts src/hooks/playbackOwnership.ts src/test/voice_speech_ownership.test.ts` — **PASS**.
- `git diff --check` — **PASS**.

## Residual behavior

This is client-side ownership arbitration only. It does **not** abort an already-issued provider/backend request, claim zero provider cost after cancellation, or provide provider-side cancellation. Real-browser/device playback, mobile/iPad behavior, and hosted CI remain unverified here.
