# AI Core presence layout: decision record

**Date:** 23 October 2026. **Decision:** approved by the owner (`approve`, "Approve as-is" for the prototype).
**Process:** `.claude/skills/flow-prototype`. Brief and state map from `references/flow-ui.md`.

## Winner

The presence figure in the centre, with five glass cards around it (Presence, Model route, Agents, Risk, Market). Zoom in and out, and an enlarge toggle. Opening a card shows a modal surface, and the figure turns toward that card. Focus returns to the card on close.

## Why

- It matches the owner's reference picture: a single figure at the centre, with panels in 3D space around it, and live readings inside each panel.
- Every reading is live or says unknown, with the reason shown.
- Reduced motion stops the breathing and the figure turn. Focus is kept and returned on close, and Escape closes the surface.

## Brief (eight lines)

```text
Goal: an operator reads AI state across the platform, opens any part, and sees what is unknown.
Human and feel: a trader-operator; calm, instrument-grade.
Entry and exit: AI Core presence; close returns focus to the card that was opened.
System: presence tokens (--presence-hue, --presence-hue-hi, --presence-glass); no colour literals.
Signature: the figure turns its head toward the panel you open.
Feedback: no haptics on web. Motion only where it explains a change.
Rejecting: an interchangeable card grid; a figure whose colour reports a mood instead of the presence.
Variants: phone and tablet use the 820px breakpoint layout.
```

## What the prototype proved

The prototype covered the states in the map: ready, loading, empty and first use, provider down, offline, read-only denied, and session expired. It also covered zoom, enlarge, the surface with focus return, reduced motion and the decision controls. Its reference was a standalone HTML file, which is now deleted. This record keeps its design, not the file.

## Not proven by the prototype

- It was not run in a browser in this sandbox. The inline script was syntax-checked with Node only.
- Native haptics: not applicable on web, and unverified on device.
- Real backend behaviour: all readings were mocks.

## Absorbed into production

The production layer is `frontend/src/hub/PresenceReferenceCards.tsx` and its stage in `PresenceStage.tsx`. Readings come from the same live loaders as before. The prototype's mock data and review controls are not part of production.

## Built so far, and what is still open against the approved prototype

Built in production (`frontend/src/hub/PresenceReferenceCards.tsx`):
- Zoom out, reset and zoom in, from 80% to 140% in 10% steps. Zoom scales the card layer only. The figure keeps its size.
- The five cards and their live readings, unchanged.

Not yet built, and recorded so the gap is visible:
1. **Enlarge layout.** The prototype hid the review panel. Production has no review panel, so this is not applicable yet.
2. **The modal surface with focus return.** Production opens a card through the existing command path (`onCommand`), as the code's own comment says, rather than a second modal. This differs from the approved prototype. Either the owner approves the command path as the production container, or a modal is built. It is an open decision.
3. **The figure turning toward the open card.** Not built. It needs a hook from the card state into the figure's head rotation in `LivePresence3D.tsx`.
4. **The seven state variants** in the prototype (loading, empty, provider down, offline, denied, expired) are mapped to existing readings. Only "unknown" and "reading" are wired today. The others are not.
5. **Browser verification.** Not run. This sandbox has no browser. The tests cover behaviour, not the look.

The prototype file is kept outside the repository at `/home/user/prototypes/ai-core-flow.html` as the reference for items 2 to 4. It is deleted once those are built, or once the owner decides they are out of scope.
