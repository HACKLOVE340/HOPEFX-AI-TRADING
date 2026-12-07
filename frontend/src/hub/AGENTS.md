# AI Core head reference

For any change to the AI Core head, inspect
`audit-2026-10/prototypes/HOPEFX_AI_CORE_REFERENCE.html` first. It preserves the
owner-approved Library prototype. This approval concerns **only the head**;
do not transplant the prototype's layout, navigation, simulated data or controls.

**Owner decision 2026-11-27 (ADR 0066, directives 44 and 53): the rigged 3D
character REPLACES this artwork as the presence's face.** If the character's asset
fails to load, the fallback is the built-in 3D figure (`LivePresence3D.tsx`); with
no WebGL at all, a text status only. The former rule here ("do not ... replace it
with a procedural head") is retired by the owner. The replacement is blocked until
a ship-licensed rigged character with facial blendshapes is recorded (directive 19:
Mixamo-derived models are private review only), so the artwork stays on screen
until then; when it is swapped, re-home the picture tests in the same change
(list in `docs/ai/handover/2026-11/NEXT_DISPATCH.md`, job 1), do not delete them.

**Owner instruction + correction 2026-12-01 (ADR 0066): AI Core's Presence tab IS
the owner's own presence world page, exactly as built** — framed full size by
`hub/stage/OwnerPageStage.tsx`, served byte for byte by
`api/presence_world_page.py` (superadmin only, sha256 pin). Do not redesign it,
wrap it in a switch, or add controls around it beyond the exit ("Back to
AI Core" + Esc) and the Voice toggle (owner decisions 2026-12-01); any adjustment is the owner's
call. The old presence (PresencePanel: Stage / Command center) is only its
fallback when the page cannot load (no WebGL, no service worker, a refused
route). The agents' 3D scene that used to live in `hub/world/` is retired by
owner decision (git history keeps it). See
`docs/ai/presence/STAGING_THE_OWNER_PAGE.md`.

Until the swap, the canonical artwork is
`frontend/src/assets/ai-core/library-gold-head.png`. Keep its original pixels, gold
color, proportions and transparency. Do not overlay operational measurements
across the face. Preserve the prototype's gold glow.

The image is a static visual representation. Do not describe it as lip-synced
or animated. Presence state, captions, voice, chat, risk and workspace controls
must continue to derive from their existing real sources and handlers.

The main PresenceStage selects the Library artwork. Other procedural callers
and explicitly selected subject representations retain their existing behavior.
Recheck image identity, captions, missing-data handling, chat cancellation,
layout and existing tests after edits. Any design deviation needs an explicit
owner decision. The override in ADR 0066 covers the 3D-replacement rules only;
every other rule (and every risk, auth and trading control) stays in force.
