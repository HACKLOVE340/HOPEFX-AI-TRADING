/**
 * hub/floatingLanes.ts — the corners already spoken for.
 *
 * `presenceDock.ts` was written so the presence "never silently covers
 * something": hand `dockFor` an `avoid` list and it tries each corner, takes
 * the first that collides with none of it, and reports the overlap when every
 * corner collides. That is good machinery, and until now nothing filled it in.
 * `PresenceAnywhereMount` never passed `avoid`, so the list was always empty,
 * every corner was always clear, and the dock took `bottom-right` every time —
 * the same corner the support launcher sits in.
 *
 * Measured in Chromium at 1440x1000 on /dashboard: launcher at
 * (1358,924)-(1414,980), presence panel at (1320,880)-(1416,1351). They
 * intersect, and the launcher's z-index of 1200 covers a control at z-40, so
 * part of the presence was not clickable. A guard that cannot open is worse
 * than no guard, because the code reads as though the case is handled.
 *
 * This module is the missing input, and nothing more: a small registry of
 * rectangles that persistent floating controls claim while they are mounted.
 * It deliberately holds no React state — the launcher can move on every pointer
 * event during a drag, and a store that re-rendered the whole presence tree at
 * pointer rate would cost more than the collision it prevents. Subscribers are
 * notified, and it is up to them how often they act.
 */
import type { Rect } from './spatial';

type Listener = () => void;

const lanes = new Map<string, Rect>();
const listeners = new Set<Listener>();

function notify(): void {
  for (const listener of listeners) listener();
}

/**
 * The desktop sidebar's lane.
 *
 * The dock knew about other FLOATING controls and nothing about the app chrome,
 * so having been moved off the support launcher it chose bottom-left — which is
 * the sidebar. Measured in Chromium at 1440x900 on /ai: presence at (24,600)
 * 268x276 against a sidebar occupying x 0-310, covering the navigation and the
 * left edge of the "Where to next" footer.
 *
 * The id is exported rather than typed at both ends because a mismatch would
 * silently reserve a lane nobody avoids — the same class of bug as the empty
 * `avoid` list this module was written to fix.
 */
export const SIDEBAR_LANE = 'app-sidebar';

/**
 * The ask dock's lane.
 *
 * The hub's ask bar is a full-width strip across the bottom edge, and the
 * bottom edge is where every persistent floating control wants to live:
 * measured in Chromium at 1440x781 with the dock up, the support launcher
 * parked at its default bottom of 20 covered 58 of the Screen button's 92
 * pixels, and the ⌘K hint covered the Ask label plus the first 70px of the
 * input. A strip cannot dodge, so it claims; everything that can dodge,
 * avoids. Exported for the same reason as SIDEBAR_LANE: a mismatch would
 * silently claim a lane nobody avoids.
 */
export const ASK_DOCK_LANE = 'hub-ask-dock';

/**
 * The Platform tasks pill's lane.
 *
 * The collapsed governed-task pill is fixed at left 16 / bottom 16 (z 40) —
 * the same left-bottom corner as the ask dock's input and the ⌘K hint.
 * Before it joined this registry the corner stacked three controls blind:
 * the hint (z 8000) sat directly on top of the pill, and both landed on the
 * input's first words. The pill claims where it actually sits — base corner
 * at rest, lifted while a lane is below it — so the hint reads it like any
 * other lane and stacks above it instead of through it.
 */
export const AI_TASKS_LANE = 'ai-tasks-pill';

/**
 * The open support chat's lane.
 *
 * The launcher claims its 56x56 corner always; the 380x560 chat panel that
 * opens above it claimed nothing, so the presence dock chose corners against
 * geometry that did not include the biggest control on the right edge —
 * measured at 1440x800 with the chat open: the presence docked top-right and
 * silently covered ~200px of the panel. Claimed, the dock either finds a
 * genuinely clear corner or says the honest sentence it was built to say.
 */
export const SUPPORT_PANEL_LANE = 'support-panel';

/**
 * The mobile nav's lane.
 *
 * Under 720px the artwork's `.ppic-mobile-nav` is the phone operator's
 * primary navigation (Presence, Model Route, Agents, Risk, Market, Summon),
 * and it sits directly above the bottom-edge strip the floaters climb to —
 * measured at 390x844 with the dock open, the pill, the launcher and the
 * ⌘K hint each parked partially on top of its buttons. The nav claims its
 * measured box while it renders (display:none on desktop publishes nothing)
 * and releases on every resize, so a fold or rotation re-decides the stack.
 */
export const MOBILE_NAV_LANE = 'ppic-mobile-nav';

/** The ⌘K Search hint (`components/CommandPalette.tsx`), bottom-left. */
export const PALETTE_HINT_LANE = 'palette-hint';

/** A lane whose lower edge is within this distance of the viewport bottom is bottom-anchored. */
export const BOTTOM_ANCHOR_PX = 96;

/** The clearance a control keeps between itself and a lane it avoids, in px. */

/**
 * Lane shapes, measured as fractions of the viewport height.
 *
 * A lane taller than RAIL_FRACTION owns a whole side — app chrome (the
 * sidebar) that sits under a floater's z-order; nobody yields to it. A lane
 * taller than TALL_FRACTION but under the rail line covers a corner
 * floor-to-ceiling-ish (the Platform tasks panel opened spans ~86% at
 * 1440x781) — climbing past it would push a floater off-screen or onto the
 * panel's own close toggle, so the honest move is to step aside and come
 * back when it releases. Anything shorter shares the bottom edge normally:
 * climb the smallest distance that clears it.
 */
export const RAIL_FRACTION = 0.9;
export const TALL_FRACTION = 0.5;

/** The clearance a control keeps between itself and a lane it avoids, in px. */
export const LANE_GAP_PX = 16;

/** True when a lane owns a side (chrome) and floaters must not yield to it. */
export function isRailLane(lane: Rect, viewportHeight: number): boolean {
  return lane.height >= RAIL_FRACTION * viewportHeight;
}

/** Claim a rectangle. Calling again with the same id replaces the claim. */
/**
 * How far up from the viewport bottom the bottom-anchored floating chrome
 * reaches, plus the lane gap: the space a page needs at its end so its last
 * line can be scrolled clear of the chrome. Rails (the sidebar) and tall
 * panels (an opened task panel, dismissible) do not count; neither does a lane
 * that does not sit at the bottom edge.
 */
export function scrollClearance(held: Rect[], viewportHeight: number): number {
  let reach = 0;
  for (const lane of held) {
    if (isRailLane(lane, viewportHeight) || lane.height >= TALL_FRACTION * viewportHeight) continue;
    if (viewportHeight - (lane.y + lane.height) > BOTTOM_ANCHOR_PX) continue;
    reach = Math.max(reach, viewportHeight - lane.y);
  }
  return reach > 0 ? Math.ceil(reach + LANE_GAP_PX) : 0;
}

export function reserveLane(id: string, rect: Rect): void {
  const held = lanes.get(id);
  if (held && held.x === rect.x && held.y === rect.y && held.width === rect.width && held.height === rect.height) {
    // Identical claim: no listener has anything to do, so do not wake them.
    return;
  }
  lanes.set(id, rect);
  notify();
}

/** Give a rectangle back — on unmount, or when the control stops being visible. */
export function releaseLane(id: string): void {
  if (lanes.delete(id)) notify();
}

/**
 * Every claim currently held, in claim order.
 *
 * `excludeId` lets a control read everyone else's lanes without reading its
 * own — the support launcher both claims a lane and avoids everyone else's,
 * and a control that had to avoid itself could never sit still.
 */
export function readLanes(excludeId?: string): Rect[] {
  return [...lanes.entries()].filter(([id]) => id !== excludeId).map(([, rect]) => rect);
}

/**
 * Footprints: boxes a control occupies but asks nobody to avoid. The ⌘K hint
 * yields to every lane, so if it also claimed one the pill and the hint would
 * climb over each other. Only `scrollClearance` callers read footprints.
 */
const footprints = new Map<string, Rect>();

export function reserveFootprint(id: string, rect: Rect): void {
  const held = footprints.get(id);
  if (held && held.x === rect.x && held.y === rect.y && held.width === rect.width && held.height === rect.height) return;
  footprints.set(id, rect);
  notify();
}

export function releaseFootprint(id: string): void {
  if (footprints.delete(id)) notify();
}

export function readFootprints(): Rect[] {
  return [...footprints.values()];
}

export function subscribeLanes(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** Tests only: a module-level registry outlives a render, so it must be reset. */
export function clearLanes(): void {
  lanes.clear();
  footprints.clear();
  notify();
}
