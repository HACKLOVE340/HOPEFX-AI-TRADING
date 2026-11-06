# Cross-branch intent review — where the owner's write-ups live

- Date: 2026-11-06
- Branch: `arena/d4139f7a-hopefx-ai-trading` (the working line)
- Trigger: the owner asked that all other branches be consulted — "so you can
  see all my write up on things I have documented … on how I want things to be."

## What each line carries

| Line | Shared history? | Owner write-ups / unique value | Disposition |
|---|---|---|---|
| `eeb9ce1b` | yes (fork `ae801f8`) | gap register §25+, paper-costs research, holdout candidates, arena staging verifier | **Merged** at `52409619e` (additive work in; §25 domain kept as this branch's registered implementation) |
| `340fc2bc` | unrelated | `ACTIVE_PRESENCE_VOICE_HANDOFF.md` under that line's `docs/ai/` (owner presence scope, 2026-10-16), `audit-2026-10/AI-HUB-RECONCILIATION.md`, `AI_HUB_HEAD_VOICE_MEDIA_IMPLEMENTATION_2026-10-13.md`, `HOPEFX_INSTITUTIONAL_AI_HUB_EXPANSION_2026-10-13.md`, `AI_HUB_CAPABILITY_INVENTORY_2026-10-17.md` | **Read, applied, not merged** (see below) |
| `codex/scale-concurrency-20261013` | unrelated | `AGENTS-IMPROVEMENT-SPEC.md`, `manage-local-skills` skill | Read; agent-guidance plan noted |
| `arena/ba94b376` | unrelated | parallel universe (≈7,000 commits) | Not read exhaustively; no presence-specific docs surfaced in index scan |
| `main`, `lifecycle-audit`, `kit-console`, `kit-manifest`, 2026-10-22 groups | unrelated | older snapshots / PR feature work | Not merged |

## Why the unrelated lines were read, not merged

`git merge-base` is empty between this branch and every line above except
`eeb9ce1b`: they are parallel sandbox universes, not ancestors. Merging them
would attempt a tree union across ~7,000 divergent commits each — a
conflict storm that would destroy the verified working line, not a reading
exercise. Their documentation is read with `git show <sha>:<path>` instead;
this file is the durable record of that reading.

## What the owner's presence write-ups demand (340fc2bc handoff, 2026-10-16)

1. An **active** head, not a static image: speech-synchronised movement;
   listening / processing / interruption reactions; contextual
   transformations; summon/move/dismiss everywhere; page-aware explanation
   and governed page actions.
2. **Explicitly coarse reactions** are sanctioned where provider timing is
   unavailable; **precise lip sync must never be invented**.
3. A **reviewed gold rig** is the end-state; "a decorative moving PNG
   described as mouth-synchronised" is forbidden. The approved artwork stays
   as reference/fallback and must not be silently replaced.
4. Truthful state reporting (listening/preparing/speaking/interrupted/muted/
   unavailable/failed); playback-ownership hardening; one utterance identity
   end-to-end.
5. Real-browser/device canaries (handoff §9) — measure first-audio,
   interruption-to-silence, frame time; do not claim device proof from
   desktop mocks.

## Applied on this branch (2026-11-06)

- ADR 0049/0050: evidence-driven life + **measured** voice level (the handoff's
  "actual playback measurements" clause; envelope demoted to the sanctioned
  coarse fallback).
- ADR 0051: whole-figure coarse reaction — body anatomy mapped to evidence
  channels; dark channel dims its limb; voice loudens the spine; legible
  glass chips/captions.
- Requirement 4 (truthful state + playback ownership) was already this
  branch's speechBus/playbackOwnership architecture — confirmed, not rebuilt.

## Still open, by the owner's own handoff

- The **reviewed gold rig** (needs owner-approved asset review before any
  mouth-synchronisation claim).
- **Transformations** into registered forms/artifacts (handoff §6) — separate
  from playback, governed jobs only.
- **Real-device/browser canaries** (handoff §9) — require a deployed build and
  devices; not achievable from unit mocks.
