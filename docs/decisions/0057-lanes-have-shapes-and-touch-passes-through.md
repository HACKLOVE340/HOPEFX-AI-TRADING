# 0057. Lanes have shapes, and touch passes through

- Status: accepted
- Date: 2026-11-06
- Requires: 0056 (the bottom edge is claimed)
- Reads: the owner's screenshots-as-work-orders rule; the measured-refutation
  pattern of 0056's first cuts.

## Context

0056 left the yield rule as two behaviours — climb a short lane, never
climb a rail — and left the artwork's touch story unmeasured. Both gaps
surfaced the same day, each caught by a measurement rather than a review:

- Opening the **Platform tasks panel** live put the ⌘K chip on the task
  list: the open panel's claim is bottom-anchored and grows upward into a
  ~86%-of-viewport box, which the two-thirds cut classified as a rail and
  ignored. The chip has nowhere honest to go — climbing past the panel
  lands it off-screen or on the panel's own close toggle.
- Driving the hub at **390x844**, Playwright's actionability check refused
  the summon click: `li[data-cognitive-stream]` "intercepts pointer
  events". The recent-conversation hull sits exactly over the artwork's
  summon band, and behind it the explainer aside, and behind both the
  overlay column itself — a transparent div still hit-tests across its
  whole box, so fixing the children alone left the wrapper swallowing
  taps. A phone operator could not open the workspace from the artwork at
  all, and the hover titles the overlays offer in exchange do not exist
  on touch.
- With taps flowing, the next defect surfaced itself: the **mobile nav
  grid** — the phone operator's primary navigation — sat unclaimed
  directly above the strip the floaters climb to, and all three (pill,
  launcher, ⌘K hint) parked partially on top of its buttons.

## Options considered

- **Climb the tall panel like any lane.** Rejected by measurement: the
  next stop is off the top of the screen or on the panel's close toggle.
- **Let panels claim, floaters hide.** Rejected as a special case; the
  shape of the lane, not its identity, decides.
- **Per-child pointer fixes for touch.** Rejected after elements-from-point
  showed the transparent column itself intercepting; a display-only column
  passes the pointer through or it does not.
- **Accepted**: lanes are classified by measured shape; display-only
  overlays over the artwork pass taps through on touch; the mobile nav
  claims its box.

## Decision

- **Three lane shapes**, shared in `floatingLanes` as `RAIL_FRACTION` /
  `TALL_FRACTION` / `isRailLane`: a lane ≥ 90% of the viewport is a rail —
  app chrome under a floater's z-order, nobody yields (the launcher's pure
  lift gains the exclusion it was missing); a short lane sharing the bottom
  edge lifts a floater the smallest distance that clears it; a tall lane
  in the climb path (the opened panel, checked *inside* the loop, because a
  lifted tall claim must end the climb too) is stepped aside from — the
  ⌘K hint sets `visibility: hidden` at its resting spot and returns the
  moment the lane releases. The palette stays reachable via Cmd+K
  throughout.
- **Touch passes through the artwork's overlays**: below 768px, in the
  artwork composition only, the overlay column (conversation hull,
  explainer) sets `pointer-events: none`. It is display-only end to end;
  desktop hover is untouched.
- **The mobile nav claims** its measured box while it renders —
  `display: none` on desktop measures 0x0 and publishes nothing, so one
  effect covers the breakpoint, and every resize re-decides the stack for
  a fold or rotation.

## Consequences

- The corner stack is decided by geometry at every viewport, not by
  whoever mounted last; a fourth control joins by claiming, as before.
- On a phone the transient conversation hull can sit partially behind the
  lifted floaters — recorded, not hidden: the hull is display-only and its
  newest line duplicates the explainer band directly below, which stays
  fully visible; nothing interactive is covered, and the alternative is
  floaters over the artwork's own controls.
- A phone operator can summon the workspace from the artwork again.

## Evidence

```bash
cd frontend && npx vitest run   # 3684/3684 (273 files)
```

Live: at 1440x781 the desktop stack is unchanged (chip y 596–630, zero
overlaps, launcher clear of the Screen button); at 390x844 the summon tap
lands, the dock renders whole, the nav is pristine, and the floaters rest
one gap above it; the hint measures `visibility: hidden` while the panel
is open and returns after.
