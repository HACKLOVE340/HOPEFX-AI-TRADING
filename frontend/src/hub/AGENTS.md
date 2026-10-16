# AI Core head reference

For any change to the AI Core head, inspect
`audit-2026-10/prototypes/HOPEFX_AI_CORE_REFERENCE.html` first. It preserves the
owner-approved Library prototype. This approval concerns **only the head**;
do not transplant the prototype's layout, navigation, simulated data or controls.

The canonical artwork is `frontend/src/assets/ai-core/library-gold-head.png`.
Keep its original pixels, gold color, proportions and transparency. Do not
redraw, recolor, crop, stretch, replace it with a procedural head, or overlay
operational measurements across the face. Preserve the prototype's gold glow.

The image is a static visual representation. Do not describe it as lip-synced
or animated. Presence state, captions, voice, chat, risk and workspace controls
must continue to derive from their existing real sources and handlers.

The main PresenceStage selects the Library artwork. Other procedural callers
and explicitly selected subject representations retain their existing behavior.
Recheck image identity, captions, missing-data handling, chat cancellation,
layout and existing tests after edits. Any design deviation needs an explicit
owner decision.


## Owner scope update — 16 October 2026

The owner now requests an animated, speech-synchronised, transforming gold head and governed cross-page presence. Preserve the original artwork and gold identity as reference/fallback. The earlier static-only constraint describes the former scope; do not use it to reject this newly authorised development. Follow `docs/ai/ACTIVE_PRESENCE_VOICE_HANDOFF.md` and the required concrete flow-prototype review before major production UI changes. Do not claim the current PNG is animated or mouth-synchronised before that implementation and evidence exist.
