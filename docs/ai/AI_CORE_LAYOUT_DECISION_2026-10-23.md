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

Built in production (`frontend/src/hub/PresenceReferenceCards.tsx`, `PresenceStage.tsx`, `LivePresence3D.tsx`):
- Zoom out, reset and zoom in, from 80% to 140% in 10% steps. Zoom scales the card layer only. The figure keeps its size.
- The five cards and their live readings, unchanged.
- **Modal surface with focus return.** A card opens a `role="dialog"` surface. Focus moves into it, Tab is kept inside it, Escape or Close dismisses it, and focus returns to the card that opened it. "Open full view" sends the same phrase the command bar would, so the full surface still opens through the existing command path. This changes the earlier behaviour, where a click sent the phrase directly. The owner approved the prototype's modal, so the change follows that approval. Presence stays a readout with no surface of its own, as its existing test requires.
- **Figure turns toward the open card.** The card layer reports a gaze target (`onTurn`), the stage holds it, and `LivePresence3D` uses it in place of the pointer. The head turns only in the idle and listening states, because the existing pose logic gates gaze on those states. The turn is about 17 degrees at most. The direction is not yet confirmed on a live build.
- **State variants, from real data only:**
  - Loading: "Reading…".
  - Empty / first use: no provider configured.
  - Expired: a 401 from the feed or risk endpoint.
  - Denied (read-only): a 403 from the feed or risk endpoint.
  - Offline: the browser reports it is offline.
  - Provider down: a configured vendor whose circuit breaker is open. The breaker state comes from `ai/gateway/breakers.py` through `/api/ai-core/models`, which now carries a `circuit` value on each vendor row (`closed`, `open`, `half_open`, or `unknown`). `unknown` means no call has been recorded since start-up, so it is never shown as down or as healthy. A half-open breaker is probing and is not counted as down.
  - Unknown: each reading that could not be measured, with its reason.

Not built, and recorded so the gap is visible:
1. **Enlarge layout.** The prototype hid its review panel. Production has no review panel, so this is not applicable.
2. **Provider down: built later in this record's history.** It is shown only from a real open breaker. The earlier note that it could not be measured was wrong: the breaker state already existed and is now exposed.
3. **Browser verification.** Not run. This sandbox has no browser. The tests cover behaviour, not the look. Rendered gaze direction and reduced-motion behaviour are unverified. Under reduced motion the figure uses demand-driven rendering, so a head turn may apply on the next frame rather than at once.

The prototype file at `/home/user/prototypes/ai-core-flow.html` was deleted once items 1 to 3 were built. Its design is kept in this record.
