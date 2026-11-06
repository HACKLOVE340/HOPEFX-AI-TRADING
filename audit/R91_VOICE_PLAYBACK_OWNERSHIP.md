# R-91 local capability promotion record — 2026-10-31

## Scope and claim boundary

R-91 is titled **Voice playback ownership**. Its generated reference report,
`audit/reference-91.md`, remains `static-only` / `reference-only`: the indexed
research record is absent, no named upstream package or service is being
integrated, and no browser/provider/device canary was run. This file is a new
HOPEFX implementation-evidence record; it does not replace or recreate the
missing research record and does not promote an upstream-integration claim.

The native product capability is now **partial, unit/component test-verified**.
It is not runtime- or production-verified.

## Implemented boundary

- `frontend/src/hub/voicePlayback.ts` grants one page-wide playback lease. A new
  owner synchronously cancels the previous one; stale leases cannot release or
  reclaim the slot; a throwing cancellation callback cannot block the next
  owner; and a stop request only affects the current owner.
- `frontend/src/hooks/useVoice.ts` claims ownership before asynchronous cloud-TTS
  discovery/request work. Late cloud responses, stale media events, and stale
  Web Speech callbacks are ignored. Browser and cloud audio share the same
  ownership slot; cancel/unmount releases only this hook's playback. Real
  character/time measurements continue to drive the shared speech frame; no
  timer-derived lip-sync progress was added.
- `frontend/src/components/ai/GovernedActionPanel.tsx` uses the same lease
  coordinator rather than calling an unowned global synthesizer. “Speak once” is
  an explicit user gesture even when automatic speech is off. Stop and unmount
  are owner-scoped. Unsupported browser speech disables the controls and is
  named honestly; playback errors are shown to the user.

No provider credentials, external speech calls, live trades, or production
configuration were used or changed.

## Verification

- `frontend/src/test/voicePlayback.test.ts`, `useVoice.test.ts`, and
  `governed_action_panel.test.tsx`: **38/38 focused tests passed**.
- Full frontend suite after the implementation: **257 test files / 3,507 tests
  passed**.
- Frontend `npm run typecheck`, production build, and ESLint on the six changed
  TypeScript files passed.
- The test fixtures exercise deterministic ownership transfer, stale stop,
  unmount, measured shared speech state, explicit one-shot playback, and the
  unsupported-browser UI state. They are not real browser audio evidence.

## Remaining gates

A real browser/device check is still required for playback interruption and
route changes with actual Web Speech and cloud media, autoplay policy, tab
visibility behavior, Safari/iPad/VoiceOver, and user-permission/device behavior.
Cloud-provider availability and error/fallback behavior remain external runtime
gates. Do not describe R-91 as production-ready or as an upstream integration
until those checks and the missing research record are resolved.
