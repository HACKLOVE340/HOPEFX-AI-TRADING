
# Active gold presence and natural voice — implementation handoff

Owner scope recorded 16 October 2026. Status: requested build, not completed functionality.

## Authorised target

The owner explicitly requests an active gold head rather than a static image: speech-synchronised mouth movement; listening, processing and interruption reactions; many repeatable contextual transformations into objects/scenes/generated explanatory visuals; return to the default gold appearance; summon/move/dismiss across pages; page-aware explanations, navigation and permitted page actions using the same AI Hub context, tasks and tools everywhere.

Preserve recognisable gold appearance, colours and identity. Earlier instructions limiting the head to a static PNG described the earlier approval; the owner's new instruction authorises developing an animated/transformation implementation. It does not approve an unseen final rig or major interaction prototype. Preserve the original asset as reference and fallback; do not silently replace it with a different face. “Billions” expresses breadth, not a measured or unlimited capacity promise.

## Existing code to extend

- `frontend/src/hooks/useVoice.ts`: STT/TTS and speech publication.
- `frontend/src/hub/speechBus.ts`: current utterance, measured playback progress and speaking state.
- `frontend/src/hub/listening.ts` and `conversation.ts`: listening and turn contracts.
- `frontend/src/hub/PresenceCore.tsx` / `PresenceStage.tsx`: current rendering and static gold asset.
- `frontend/src/hub/projection.ts`: existing core/distribution/network/waveform/timeline representations; current concrete backend is canvas2d, not arbitrary 3D/XR.
- `PresenceAnywhere.tsx`, `PresenceAnywhereMount.tsx`, `presenceSummons.ts`, `pageContext.ts`, `pageCapabilities.ts`: existing cross-page presence, summon, context and action availability.
- Existing ToolBus, policy, approvals, jobs, artifact and workspace systems remain canonical. Do not create replacement authority or task systems.

### Mute and shared playback ownership (2026-10-17)

`ConversationTurn` is long-lived for the life of `PresencePanel`, so its mute
preference must be synchronized after construction. `PresencePanel` forwards
each UI toggle through `ConversationTurn.setMuted`; future `say` calls suppress
audio while retaining the same transcript/caption, and unmuting restores
playback. `frontend/src/hooks/playbackOwnership.ts` now grants a shared playback
lease across `useVoice` instances. A newer owner preempts the old one; stale
owners cannot cancel global playback or clear the active speech-bus frame. The
tests cover browser speech, cloud audio, delayed responses, preemption, and
old-owner stop/unmount. This is client-side arbitration only: it does not abort
already-issued provider/backend work or guarantee provider cost cancellation.
No trading or task authority changed.

## Requirements and acceptance

1. Use one coherent conversation/utterance identity across request, synthesis, playback, captions and head state. Report listening, preparing, speaking, interrupted, muted, unavailable and failed truthfully. Audio requested/downloaded is not audio playing.
2. Interruptions stop active playback, invalidate pending audio and late callbacks, and return the head to the correct state. New replies supersede old ones. Cancel/dispose cannot be undone by delayed provider replies or stale completion/error events.
3. Measure speech synchronisation from supported provider phoneme/viseme timing or actual playback measurements. Character position is approximate text progress, not phoneme alignment. Where timing is unavailable, use an explicitly coarse reaction rather than invent precise lip sync. Preserve captions and text when muted.
4. Natural turn-taking must handle pauses, corrections, final/interim recognition, noise, echo, permission denial and unsupported browsers. Acknowledgments are optional, restrained, interruptible and context-sensitive; never loop “mm-hmm”, treat an acknowledgment as authority, or speak over the user's continuing explanation.
5. Provide a reviewed gold rig/animation asset and transitions, not a decorative moving PNG described as mouth-synchronised. Offer reduced-motion/static fallback without removing information.
6. Transform repeatedly among supported registered forms and generated explanatory artifacts. Keep creation jobs separate from playback. Validate assets, source data, time/units and output; show unsupported, generating, failed and cancelled states honestly. Start with several useful forms and a complete return-to-head path; one demonstration is a first proof, not the product limit.
7. Cross-page presence must be summonable, movable by touch and keyboard, dismissible and safe around order tickets/critical controls. Preserve consent and critical-alert semantics. On narrow screens use an accessible suitable interaction container without trapping focus or obscuring necessary controls.
8. Use the same Hub context and task/result identity on every page. Navigate and invoke supported operations through real app handlers and existing server authority. Do not perform arbitrary DOM clicks as a substitute for a governed operation. Visibility of a control is not permission to invoke it. Trading, payments, settings and external actions retain their actual confirmation/approval checks.
9. Test real-browser playback and interruption, delayed probe/TTS responses, rapid replacement, stale callbacks, mute/unmount, cross-page navigation, repeated transformations, inaccessible/failed assets, reduced motion, keyboard/touch, role/scope denial, consent withdrawal and mobile/iPad behavior. Measure first audio, interruption-to-silence, head/audio lag, frame time and resource use; do not invent targets achieved or claim physical-device proof from desktop tests.
10. Keep current avatar state and task authority separate. A transformation or reassuring expression never changes an approval, trade result, risk gate or evidence state.

## Conversation lifecycle and playback-ownership corrections

A speech epoch invalidates pending availability probes, cloud responses and old playback callbacks when speech is cancelled/replaced or the hook unmounts. Shared `useVoice` ownership prevents an older hook from stopping a newer Web Speech or cloud playback. `ConversationTurn` additionally guards each completion with an utterance generation, so a late completion cannot settle a newer turn. Mute updates synchronously at the control event and stops current speech immediately while preserving its transcript. Ended cloud audio detaches its handlers, releases its lease and revokes its URL; a failed `Audio` construction also revokes the created URL.

This is playback ownership hardening, not a full realtime voice backend. It does not abort a provider request already in flight or establish zero provider cost after cancellation. Actual browser/device playback, microphone-driven interruption on real devices, and final live approved-head synchronisation still require runtime proof.

Validation updated 2026-10-17: clean npm-lock installation; the security-patch subset passed 787/787; the complete frontend suite passed (318 files, 4,805 passed, 27 skipped); typecheck, changed-file ESLint and production build passed. Focused regressions passed 3 files / 29 tests, covering multi-hook preemption, stale probes/TTS/completions, immediate mute, ended audio cleanup, construction-failure URL revocation and old-owner stop/unmount isolation. This remains automated browser-mock evidence, not real speaker/microphone, mobile/iPad, provider-abort or live approved-head proof.

A fresh independent read-only review of the final lifecycle diff found no actionable defects; it specifically confirmed each of the four earlier review findings has a code guard and regression test.

## Directions for the continuing agents

1. Re-fetch the owner-designated Arena branch, preserve newer commits and inspect this diff before proceeding. Read repository/nested instructions and relevant flow-by-flow, testing, accessibility and security skills.
2. In an environment with dependency access, use the existing frontend lockfile and documented install workflow. Run `npx vitest run src/test/voice_speech_ownership.test.ts src/test/useVoice.test.ts src/test/voice_microphone_filtering.test.ts src/test/presence_voice_submission.test.tsx src/test/voice_conversation.test.ts src/test/hub_voice_conversation.test.ts`, then relevant typecheck, build and lint. Inspect failures; do not assume the four new tests pass.
3. Prepare the read-only flow prototype required by `.claude/skills/flow-prototype/SKILL.md`: gold-head animation design, speech/interruption states, several transformations and return, cross-page summon/move/action review, responsive/reduced-motion and failure branches. Include real reference artwork; label mock audio, data, permissions and generated assets. Obtain the owner's explicit review of that concrete prototype before production major UI changes.
4. Implement in slices using existing owners: audio/turn lifecycle first, measured head synchronisation next, then repeatable transformations and governed cross-page actions. Demonstrate each slice through actual callers; preserve all remaining requirements.
5. Provision/configure voice or generation providers only through approved account, egress, consent, budget and credential flows. If a provider or device is unavailable, give the exact setup/run instructions and mark its proof open instead of fabricating assets or claiming success.
6. Register new safety controls in `docs/GATE_EVIDENCE.toml` with meaningful failing/injected cases; update affected capability/backlog/routing/architecture state. Complete independent review and real-browser/mobile evidence. Commit code/tests/docs to the same branch with measured results and explicit gaps.

Related: `docs/ai/MANIMGX_AGENT_HANDOFF.md` and `docs/ai/BOPS_CAPABILITY_MAP_2026-10-16.md`. These workstreams remain in scope; this document does not claim to finish or replace them.
