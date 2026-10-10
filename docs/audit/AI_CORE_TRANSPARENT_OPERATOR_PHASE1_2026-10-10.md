# AI Core Transparent Operator — Phase 1 delivery evidence

## Decision

The owner approved the Phase 0 interaction model on 2026-10-10. The production AI Core now absorbs the low-risk, evidence-preserving behaviors without enabling the prototype query surface in production.

## Delivered

- Production Presence header exposes three presentation forms: Robot operator, Human guide, and Neutral text.
- The selected form persists locally and is announced using the existing ConversationTurn/voice boundary.
- The active register is named beside the existing AI mode; form choice changes presentation language, never the evidence.
- A live explanation card appears when the AI is speaking or has a measured focus target. It shows the utterance, current form, and measured focus-target meaning.
- Existing target highlighting, speech progress, transcript, stop, mute, and Escape exit remain intact.
- The prototype remains development-only at `/ai-core?prototype=transparent-operator` for comparison and is not used as a production data source.

## Proof

- `npm run typecheck` passes.
- Focused AI Core/Presence suite: 26 tests pass across the prototype, AI Core page, Presence entry, and speech-highlight wiring.
- Production build passes.
- `git diff --check`, documentation registry check, and metrics check pass.
- Existing unrelated `hub_spatial_reaches_the_plane` jsdom canvas tests remain baseline failures; no prototype or Phase 1 test introduced those failures.

## Deferred / not claimed

Native speech-provider integration, backend explanation schemas, persistent review decisions, real panel-coordinate animation, human avatar assets, haptics, and production viewport/performance evidence are not claimed by this phase. The implementation remains read-only with local preference state and no external tool execution.
