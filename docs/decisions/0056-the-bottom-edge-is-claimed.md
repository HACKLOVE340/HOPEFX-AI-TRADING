# 0056. The bottom edge is claimed

- Status: accepted
- Date: 2026-11-06
- Requires: 0054 (the hub the ask dock belongs to); the floating-lane
  registry and `dockFor` (support launcher / sidebar coordination)
- Reads: the owner's screenshots-as-work-orders rule — a defect found in a
  render is fixed in code, never explained away.

## Context

Three persistent controls share the viewport's bottom edge with the hub's
ask dock, and none of them read the registry that already existed for
exactly this problem. Measured in Chromium at 1440x781 with the ask bar
summoned:

- the support launcher, parked at its default bottom of 20, covered 58 of
  the Screen button's 92 pixels — and its z-index of 1200 took the clicks;
- the ⌘K hint (fixed, bottom 24, left 24, z 8000) covered the Ask label and
  the first 70px of the input — hiding the start of the very sentence that
  invites the first command;
- the Platform tasks pill (fixed, left 16, bottom 16, z 40) sat *under* the
  hint, invisible until the fixed screenshot was magnified — the third
  occupant, found only because the first fix revealed it.

`floatingLanes` was built so floating controls never land on each other;
only the presence panel ever consumed it. The ask dock — a full-width strip
that cannot move — never claimed anything.

## Options considered

- **Move the dock's input right of the floaters.** Rejected: the strip is
  full-width by decision (the way to make something appear is never hidden
  behind a menu); indenting it to dodge every current and future floater
  re-creates the pile-up one control at a time.
- **Raise the dock's z-index above the floaters.** Rejected: it converts
  "covered" into "covering" — the launcher becomes unclickable instead, and
  the next floater re-arms the bug.
- **The strip claims a lane; everything that can dodge, avoids.** Accepted.

## Decision

- **`ASK_DOCK_LANE`**: while the ask bar is up, `PresenceStage` reserves the
  strip it occupies (measured box, re-published on resize and height
  change) and releases it the moment the bar is not.
- **The launcher yields**: `liftToClearLanes` (pure, tested) lifts it the
  smallest distance that clears every lane, one gap. The operator's saved
  placement is never written over — the lift is an `effectivePlacement`
  for rendering and publishing, so the launcher settles back the moment
  the dock unmounts. A lane it cannot out-climb ends in a partial overlap
  rather than a hidden one, the same honesty `dockFor` applies when every
  corner collides.
- **The ⌘K hint yields, but only to corner occupants**: it probes from its
  base of 24 on every lane change and climbs above a lane that shares the
  bottom edge. The first cut climbed *any* lane and live measurement
  refuted it: the sidebar's lane spans nearly the whole viewport (top ~32
  of 781), and "clearing" it put the hint off the top of the screen
  (bottom style 764.5px, rect y −17.3). A rail that owns a side is app
  chrome under the hint's z-order; lanes with their top below two-thirds
  of the viewport are the ones it makes room for. Both the climb and the
  rail are held by tests.
- **The pill joins the registry** with the same two duties: avoid claimed
  bottom-edge lanes (the same two-thirds rule), and claim where it
  actually sits — resting corner at rest, lifted lane while a lane is
  below it — so the hint stacks above it instead of rendering through it.
  The claim re-publishes when the open panel changes the section's height.

## Consequences

- The bottom edge stacks by measurement: dock (top 706), pill (one gap
  above), hint (one gap above that), launcher clear on the right — verified
  live in both summon states, then read back in magnified screenshots.
- The corner scales: a fourth persistent control joins by claiming, and
  every existing floater dodges it without code changes.
- The registry stays session-scoped and recomputed on mount — positions
  are geometry, not preferences, and nothing persists that the next
  viewport must honour.

## Evidence

```bash
cd frontend && npx vitest run src/test/floating_controls_do_not_collide.test.tsx  # 17/17
cd frontend && npx vitest run src/test/floating_controls_do_not_collide.test.tsx \
  src/test/support_widget_docks.test.tsx src/test/command_palette_follows_nav.test.tsx \
  src/test/hub_camera_toggle_is_off_by_default.test.tsx                            # 48/48
```

Live: state A (summon open) and state B (gold surfaces) both measure
`chipOverlaps: false`, `launcher/Screen overlap: false`; magnified crops of
both corners show the full placeholder text, the whole Screen button, and
the stacked pill/hint.
