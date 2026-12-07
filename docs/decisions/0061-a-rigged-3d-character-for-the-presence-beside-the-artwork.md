# 0061. A rigged 3D character for the presence, beside the artwork

- Status: superseded by 0066
- Date: 2026-11-13
- Decided by: **nobody yet.** The owner has stated a wish; the owner has not
  chosen an option. This record sets the options out so the owner can choose.
  It is not accepted and nothing in it is built or switched on.
- Reconciles: ADR 0045 (the presence's face is the picture — the owner's
  artwork) and ADR 0049 (the presence is alive exactly as much as the evidence
  is alive; a 3D avatar rebuild was rejected "for now", to be revisited "only
  as a governed provider track").
- Evidence read: docs/ai/research/2026-11-13/AVATAR_ASSET_AND_TOOLING_EVALUATION.md. An outcome file is added when the owner accepts an option (`adr.py` refuses an outcome for a proposed record).

## Context

The owner wants a real, rigged 3D character for the AI presence that can change
form — a cartoon woman, a cartoon man, a mannequin, a light being — as a
cosmetic choice only. Two accepted records stand in the way of doing that
casually:

- **ADR 0045** made the owner's artwork (`/hub/ai-core-presence.webp`,
  rendered by `frontend/src/hub/PresencePicture.tsx`) the presence's face, and
  measured every overlay onto it.
- **ADR 0049** made liveness evidence-driven: the presence moves exactly as
  much as measured platform evidence moves. It rejected a 3D avatar rebuild
  (three.js head, lip-sync, provider avatars) *for now*, revisitable only as a
  governed provider track.

What the repository has today, read on 2026-11-13:

- `frontend/src/hub/LivePresence3D.tsx` — a full-body figure built from
  **procedural primitives** (pelvis, legs, torso, neck, head, arms), rendered
  with React Three Fiber; joint angles come from `presencePose.ts`, and the
  figure "never decides its own mood: `presence.ts` does, from real inputs".
  It falls back to the 2D core without WebGL and stops animating under reduced
  motion.
- `frontend/src/hub/presence.ts` derives the presence state;
  `frontend/src/hub/speechBus.ts` carries real speech state across pages;
  `api/ai_presence_signals.py` serves the measured signals (ledger refusals,
  learning-loop counts, risk headroom), each with `source` and `at`.
- `frontend/package.json` pins `three` **0.186.1** and `@react-three/fiber`
  **9.8.2**. There is **no glTF loader** in `frontend/src` (no `GLTFLoader`,
  no `useGLTF`) and no VRM library, so loading a rigged character is new code.
- The owner's prototype of a rigged character is **vanilla Three.js**; the
  repository uses **R3F**, so it must be ported, not dropped in.
- The prototype's models (Michelle, Xbot) are **Mixamo-derived**; ADR 0060
  (directive 19) limits them to private review and requires clearly licensed
  replacements before anything ships.

## Options considered

- **(a) A real 3D character replaces the artwork.** The rigged character
  becomes the presence's face; the artwork is retired. Costs: reverses ADR
  0045 outright and its measured overlay geometry; loses the zero-WebGL
  fallback that the picture gives for free; every hotspot and test pinned to
  the print must be re-homed; the presence's look then depends on a licensed
  asset that does not exist yet (the evaluation found no verified
  ship-licensed rigged character with facial blendshapes).
- **(b) A real 3D character beside the artwork, behind a flag, with the
  artwork as the default and the fallback** (recommended by the recording
  agent, not decided). The artwork stays the face by default (0045 kept); the
  character is an opt-in view, off by default, that falls back to the artwork
  when WebGL, the asset or the flag is missing. It honours 0049 by making the
  character's liveness evidence-driven: its states come only from
  `presence.ts`'s derived state, its mouth visemes only from real audio on
  `speechBus.ts`, and its "acting" poses only from measured events in
  `api/ai_presence_signals.py`. Form changes (woman, man, mannequin, light
  being) are cosmetic skins over one rig and one state mapping. Costs: two
  presence renderings to maintain and test; a glTF/VRM loading path and a
  viseme mapping to build in R3F; a licensed asset to source per form; bundle
  weight (lazy-loaded, as `LivePresence3D` already is).
- **(c) Keep the procedural, primitive figure.** `LivePresence3D.tsx` as it
  is, perhaps refined. Costs: does not meet the owner's wish for a real
  character that changes form; no asset licensing risk and no new loader.

## Decision

**None yet — status proposed.** The owner chooses among (a), (b) and (c).
The recording agent recommends (b) because it keeps ADR 0045, keeps a
fallback that needs no WebGL, and satisfies ADR 0049 by tying every visible
behaviour to measured events and real audio.

**Constraints that hold in every option** (not choices):

1. **Superadmin only** (owner decision, 2026-11-13). The presence — the
   artwork, any 3D character, `PresenceAnywhere` and the signals it reads — is
   for the `superadmin` role, not for ordinary users. The single place this is
   set server-side is `PRESENCE_ROLE = "superadmin"` in
   `api/ai_presence_signals.py`; it stays the one constant to change. Recorded
   as owner directive 22.
2. **No fabricated activity.** The avatar never pretends to think, speak or act
   when the system is not doing so. A thinking pose needs a running task; a
   speaking mouth needs real audio on the speech bus; an acting pose needs a
   recorded event. With no evidence, the character is idle.
3. **Form changes are cosmetic.** Changing form changes appearance only — never
   permissions, tools, tone of answers or what the presence may do.
4. **Fallback always exists.** Without WebGL, the asset, or under reduced
   motion, the presence still renders (artwork or 2D core) and stays operable
   by keyboard and screen reader.
5. **Licensed assets only in anything that ships.** Mixamo-derived models stay
   private-review only (directive 19); a shipped character needs a licence
   that permits shipping in a commercial web app, verified and recorded.
6. **Unchanged:** live trading stays disabled; no risk gate, kill switch or
   staleness check changes; the presence's write powers are those of ADR 0059
   and nothing more.
7. **UI needs an approved flow prototype first** (directive 5), ported to R3F.

**Open item recorded alongside (not an option of this record):** the owner
wishes the map and camera views to be bound into one **incident view**,
superadmin only (directive 23). Real camera feeds still need the privacy,
consent and retention design first (directive 20).

## Consequences

If (b) is chosen: ADR 0045 and 0049 stand; a new record (accepting this one)
is needed only to lift 0049's "rejected for now" for the governed track
described here. If (a) is chosen: a new record must supersede 0045, and the
picture tests must be replaced, not deleted. If (c) is chosen: nothing changes
and the owner's wish is declined. In every case the superadmin-only rule and
the no-fabrication rule apply.

## Evidence

Read-only checks on 2026-11-13 (branch claude/brave-hamilton-f9ih9s):

- Presence reachability. `/ai-core` is wrapped in `superAdminOnly(...)` in
  `frontend/src/App.tsx` (AuthGuard + SuperAdminGuard, which renders children
  only when `isSuperAdmin(role)`, i.e. `role === 'superadmin'`, in
  `frontend/src/lib/subscription.ts`). `PresenceAnywhereMount` is rendered only
  when `isAuth && hubUser && isSuperAdmin(hubUser.role)`. Both AI Core entries
  in `frontend/src/components/sidebar/navConfig.ts` carry `superAdminOnly:
  true`. `PresencePanel` is used only by `frontend/src/pages/AICore.tsx`.
  `GET /api/ai/presence/signals` requires `require_role(PRESENCE_ROLE)`.
  **Finding:** roles below superadmin cannot reach the presence through the UI
  today. The frontend guards are display-level; the server gate is verified for
  the signals route only — other endpoints the presence calls (chat, voice)
  were not checked in this pass.
- Dependency versions and the absence of a glTF loader: `frontend/package.json`
  and a search of `frontend/src`.
- Tooling and asset licensing: the evaluation document named above.
- No outcome file yet: `adr.py --check` refuses an outcome for a `proposed`
  record. One is added when the owner accepts an option.
