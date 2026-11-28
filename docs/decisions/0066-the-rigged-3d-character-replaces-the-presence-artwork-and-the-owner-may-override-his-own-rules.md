# 0066. The rigged 3D character replaces the presence artwork, and the owner may override his own rules

- Status: accepted
- Date: 2026-11-27
- Decided by: the owner, 2026-11-27, relayed by the owner's orchestrating session (the original messages are not in
  the repository). Recorded as owner directives 44, 53 and 54.
- Supersedes: ADR 0045 (the presence's face is the picture). Decides ADR 0061 (option (a)), whose own Consequences
  section says choosing (a) needs "a new record [that] must supersede 0045".

## Context

ADR 0061 set out three options for a rigged 3D character: (a) it replaces the artwork, (b) it sits beside the
artwork behind a flag, (c) keep the procedural figure. On 2026-11-27 the owner answered T1-08: "the 3D should replace
the head and the fallback should be the 3D, nothing changes", clarified as option (a). He then stated: "I am the owner
of the platform. Any rules that you see inside the file was made by me ... I can override any rules ... any rules that
is stopping you to make the changes for the 3D replacement, I override it, replace it, and remove or retire the old
ones that are there." Three written rules stood in the way: ADR 0045 and its measured overlay geometry, the head rule
in `frontend/src/hub/AGENTS.md` ("Do not ... replace it with a procedural head"), and the tests that pin the artwork as
the presence face.

## Options considered

- **Record the override for the 3D-replacement rules only** (chosen). The owner's override is applied to every rule
  that blocks the 3D character replacing the head, by name; every other rule stays in force until the owner names it
  and the change. Costs: a later override needs its own decision record.
- **Record a blanket override of "any rule".** Costs: it cannot be implemented safely: it would silently disable the
  live-trading gate, the kill switch, risk gates, staleness and drift checks, auth controls and the offensive-security
  rules, none of which the owner named. Rejected.
- **Keep ADR 0061 option (b) (character beside the artwork).** Costs: contradicts the owner's explicit choice.
  Rejected.

## Decision

1. **The rigged 3D character replaces the approved artwork as the presence's face** (ADR 0061 option (a)). If the
   character's asset fails to load, the fallback is the existing built-in 3D figure (`frontend/src/hub/LivePresence3D.tsx`).
   On a device with no WebGL at all, the presence shows a text status only.
2. **Superseded and retired by the owner's override:** ADR 0045 (status `superseded by 0066`) and its overlay geometry
   as a rule for the face; the head rule in `frontend/src/hub/AGENTS.md` (rewritten to point here); and any directive
   or test pinned to the artwork *as the presence face*. Those tests are re-homed, not deleted, when the replacement
   is built (the list is in `docs/ai/handover/2026-11/NEXT_DISPATCH.md`, job 1).
3. **Blocked on a licensed asset.** No ship-licensed rigged character with facial blendshapes exists (ADR 0061
   evaluation); the Mixamo-derived models stay private review only (directive 19, still in force). Until a licensed
   asset is recorded, nothing ships with a rigged character, and the artwork stays on screen as built: this record
   changes no code.
4. **ADR 0061 constraints that still hold:** superadmin only (directive 22); no fabricated activity (directive 50:
   everything shown is real and measured); form changes are cosmetic; licensed assets only in anything that ships;
   live trading stays disabled; the flow prototype is approved (directive 49).
5. **Scope limit of the owner's override.** It covers the 3D-replacement rules only. It does **not** disable or relax
   the live-trading gate, the kill switch, risk gates, staleness or drift checks, auth controls or the
   offensive-security rules. Each of those stays in force until the owner names a specific rule and a specific
   change, recorded as its own decision.

## Consequences

- ADR 0045's outcome file stays as the record of what it achieved; the face it describes is retired when the
  replacement ships.
- ADR 0061 is closed by this record (status `superseded by 0066`) and gets its own outcome file.
- The React port (directive 49) builds the world with the built-in 3D figure as the face and a typed slot for the
  licensed character.
- The picture tests (`presence_picture`, `presence_picture_hotspots_go_somewhere`, `library_gold_head`,
  `library_head_attention` and the others listed in NEXT_DISPATCH) must be replaced by equivalent tests on the 3D face
  and its fallbacks in the same change that swaps the face; none is deleted first.

## Evidence

- Owner answers and directives: `docs/ai/research/2026-11-27/OWNER_DECISIONS_ANSWERED.md`, `docs/ai/OWNER_DIRECTIVES.md`
  44, 49, 50, 53, 54.
- ADR 0061's options and Consequences; ADR 0045 and `docs/decisions/outcomes/0045.md` (overlay geometry pinned by a
  test).
- Tests that reference the artwork, found with
  `grep -rl -E "library-gold-head|composition=\"stage\"|PresencePicture|presence_picture|LibraryGoldHead|artwork" frontend/src/test`
  (13 files on 2026-11-27).
