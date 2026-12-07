/**
 * AISupportWidget — a floating LAUNCHER for the assistant, on every
 * authenticated page. Clicking it opens the role's one assistant page
 * (`/assistant`, or `/admin/assistant` for a superadmin).
 *
 * Until 2026-12-07 it opened a second, compact chat with its own "support"
 * session, so a trader had two conversations with two histories. The owner
 * asked for one assistant page per role, so this is now a launcher only.
 * Everything the support chat could do (answer, take an image, name its model)
 * is done by the assistant page.
 *
 * ## It can be moved and parked
 *
 * The launcher sat at a fixed bottom-right corner and overlapped the presence
 * overlay on every authenticated page — two things in one place, neither
 * readable. It can now be dragged up and down the right edge, and pushed *into*
 * the edge, where it parks as a thin accent line. Clicking that line, or
 * dragging it back out, restores it.
 *
 * Position and parked state persist per browser, because a control someone
 * moved out of their way should stay out of their way on the next page.
 *
 * ## Every colour comes from a token
 *
 * This component carried fourteen hex literals inline, and not one of them was
 * the platform's: a blue-to-indigo gradient where `--accent` is cyan, and a
 * slate panel one shade off `--surface`. Inline styles also cannot
 * participate in a cascade — they cannot answer a `[data-theme]` attribute or a
 * media query — which is the direct reason the light/dark toggle changes
 * nothing. The styles now live in `index.css` and read the tokens, so this
 * component follows a theme the moment the tokens gain one.
 * See `scripts/frontend_colour_ratchet.py` for the measurement behind that.
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { MessageSquare } from 'lucide-react';
import { releaseLane, reserveLane, subscribeLanes, readLanes, isRailLane, LANE_GAP_PX } from '../../hub/floatingLanes';
import type { Rect } from '../../hub/spatial';

/** Where the launcher sits when nobody has moved it, measured from the bottom. */
const DEFAULT_BOTTOM = 20;

/** Drop this close to the right edge and it parks. */
const DOCK_THRESHOLD_PX = 40;

/** Pointer movement under this is a click, not a drag. */
const DRAG_SLOP_PX = 5;

interface Placement {
  /** Distance from the bottom of the viewport, in px. */
  bottom: number;
  /** Parked against the right edge as a sliver. */
  docked: boolean;
}

const STORAGE_KEY = 'hopefx.support.launcher';

/** The lane this control claims, so the presence dock can stay out of it. */
const LANE_ID = 'support-launcher';

/* Geometry, mirrored from `.support-launcher` / `.support-sliver` in
   index.css. A rect has to be computed before the element is laid out — the
   presence needs to know where this will be, not where it was last frame — so
   the numbers live here as well as there. `floating_controls_do_not_collide`
   reads the stylesheet and fails if the two ever drift apart. */
export const LAUNCHER_SIZE_PX = 56;
export const LAUNCHER_RIGHT_PX = 20;
export const SLIVER_WIDTH_PX = 6;
export const SLIVER_HEIGHT_PX = 72;

/**
 * Where the launcher will be, given a placement and a viewport.
 *
 * Pure, so the presence dock and a test can both ask without a browser.
 */
export function launcherRect(placement: Placement, viewport: Rect): Rect {
  const width = placement.docked ? SLIVER_WIDTH_PX : LAUNCHER_SIZE_PX;
  const height = placement.docked ? SLIVER_HEIGHT_PX : LAUNCHER_SIZE_PX;
  const right = placement.docked ? 0 : LAUNCHER_RIGHT_PX;
  return {
    x: viewport.x + viewport.width - right - width,
    y: viewport.y + viewport.height - placement.bottom - height,
    width,
    height,
  };
}

const DEFAULT_PLACEMENT: Placement = { bottom: DEFAULT_BOTTOM, docked: false };

/**
 * The smallest `bottom` that puts `own` clear of every lane, or 0 when it is
 * already clear.
 *
 * Lifting is the only move a right-edge control has, so the rule is: keep the
 * placement the operator chose unless it lands on a claimed lane, then climb
 * the smallest distance that clears it. A lane the launcher cannot out-climb
 * (one reaching the top of the viewport) ends in a partial overlap rather
 * than a hidden one — the same honesty `dockFor` applies when every corner
 * collides. Pure, so a test can ask without a browser.
 */
export function liftToClearLanes(own: Rect, lanes: Rect[], viewport: Rect): number {
  const intersects = (a: Rect, b: Rect) =>
    a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
  // Rails own a side and sit under this control's z-order — climbing past
  // one would send the launcher off the top of the screen for nothing.
  const yieldable = lanes.filter((lane) => !isRailLane(lane, viewport.height));
  const baseBottom = viewport.y + viewport.height - own.y - own.height;
  let bottom = baseBottom;
  // Each pass settles, or lifts past one more lane. Lanes are a handful, so
  // the loop is bounded by them; the cap keeps a pathological registry from
  // spinning.
  for (let pass = 0; pass <= yieldable.length; pass++) {
    const probe: Rect = {
      x: own.x,
      y: viewport.y + viewport.height - bottom - own.height,
      width: own.width,
      height: own.height,
    };
    const hit = yieldable.find((lane) => intersects(probe, lane));
    if (!hit) break;
    const next = viewport.y + viewport.height - hit.y + LANE_GAP_PX;
    if (next <= bottom) break;
    bottom = next;
  }
  return bottom > baseBottom ? bottom : 0;
}

/**
 * Keep the launcher on screen.
 *
 * A position saved on a tall window would otherwise place it past the bottom of
 * a short one, where it cannot be reached to move it back.
 */
export function clampBottom(bottom: number, viewportHeight: number): number {
  const highest = Math.max(DEFAULT_BOTTOM, viewportHeight - 96);
  return Math.min(Math.max(bottom, DEFAULT_BOTTOM), highest);
}

/** Would a pointer released here park the launcher? */
export function shouldDock(clientX: number, viewportWidth: number): boolean {
  return clientX >= viewportWidth - DOCK_THRESHOLD_PX;
}

export function readPlacement(): Placement {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_PLACEMENT;
    const parsed = JSON.parse(raw) as Partial<Placement>;
    return {
      bottom: typeof parsed.bottom === 'number' && Number.isFinite(parsed.bottom) ? parsed.bottom : DEFAULT_BOTTOM,
      docked: parsed.docked === true,
    };
  } catch {
    // Private windows, cleared site data, a half-written value: the launcher
    // appearing in its default corner is a better outcome than not appearing.
    return DEFAULT_PLACEMENT;
  }
}

function writePlacement(placement: Placement): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(placement));
  } catch {
    // Nothing to do — the launcher still works, it just forgets where it was.
  }
}

const AISupportWidget: React.FC = () => {
  // A launcher, not a second chat (owner 2026-12-07: one assistant page per
  // role). It opens the role's assistant page, where the one conversation and
  // its history live; it no longer holds a separate "support" conversation.
  const launcherRef = useRef<HTMLButtonElement | null>(null);
  const [placement, setPlacement] = useState<Placement>(DEFAULT_PLACEMENT);
  const [dragging, setDragging] = useState(false);
  /** The minimum bottom the other lanes demand — 0 when none of them do. */
  const [laneFloor, setLaneFloor] = useState(0);
  const drag = useRef<{ pointerId: number; startX: number; startY: number; startBottom: number; moved: boolean } | null>(
    null,
  );

  // Read the saved placement after mount so server-rendered and first-paint
  // markup agree, and clamp it to the window it is actually opening in.
  useEffect(() => {
    const saved = readPlacement();
    setPlacement({ ...saved, bottom: clampBottom(saved.bottom, window.innerHeight) });
  }, []);

  // Read everyone else's lanes and keep out of them. The placement an operator
  // chose is honoured wherever it honestly fits; a placement that lands on a
  // claimed lane — the launcher's own default sits exactly on the hub's ask
  // dock, measured at 1440x781 — lifts the smallest distance that clears it,
  // and settles back the moment the lane is released. Subscribed, not polled:
  // lanes change when a dock mounts or a drag ends, not per frame.
  useEffect(() => {
    const settle = () => {
      const viewport: Rect = { x: 0, y: 0, width: window.innerWidth, height: window.innerHeight };
      setLaneFloor(liftToClearLanes(launcherRect(placement, viewport), readLanes(LANE_ID), viewport));
    };
    settle();
    const unsubscribe = subscribeLanes(settle);
    window.addEventListener('resize', settle);
    return () => {
      unsubscribe();
      window.removeEventListener('resize', settle);
    };
  }, [placement]);

  // Where the launcher actually sits: the operator's choice, never below a
  // claimed lane. The saved placement is untouched, so clearing the lane (the
  // ask dock unmounting) puts it back exactly where they left it. Memoised:
  // the lane-publish effect below keys on this, and a fresh object every
  // render would re-arm it for nothing.
  const effectiveBottom = clampBottom(
    Math.max(placement.bottom, laneFloor),
    window.innerHeight,
  );
  const effectivePlacement: Placement = useMemo(
    () => ({ bottom: effectiveBottom, docked: placement.docked }),
    [effectiveBottom, placement.docked],
  );

  // Publish the lane so the presence dock can pick another corner. Re-run on
  // every placement change and on resize: the launcher is draggable, and a
  // stale rect would send the presence out of the way of nothing.
  useEffect(() => {
    const publish = () => {
      reserveLane(
        LANE_ID,
        launcherRect(effectivePlacement, { x: 0, y: 0, width: window.innerWidth, height: window.innerHeight }),
      );
    };
    publish();
    window.addEventListener('resize', publish);
    return () => {
      window.removeEventListener('resize', publish);
      releaseLane(LANE_ID);
    };
  }, [effectivePlacement]);

  const commit = useCallback((next: Placement) => {
    setPlacement(next);
    writePlacement(next);
  }, []);

  const onPointerDown = (event: React.PointerEvent<HTMLButtonElement>) => {
    drag.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      startBottom: placement.bottom,
      moved: false,
    };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onPointerMove = (event: React.PointerEvent<HTMLButtonElement>) => {
    const state = drag.current;
    if (!state || state.pointerId !== event.pointerId) return;

    const dx = event.clientX - state.startX;
    const dy = event.clientY - state.startY;
    if (!state.moved && Math.hypot(dx, dy) < DRAG_SLOP_PX) return;

    state.moved = true;
    setDragging(true);
    // Dragging up increases the distance from the bottom.
    setPlacement((current) => ({ ...current, bottom: clampBottom(state.startBottom - dy, window.innerHeight) }));
  };

  const endDrag = (event: React.PointerEvent<HTMLButtonElement>, wasDocked: boolean) => {
    const state = drag.current;
    drag.current = null;
    setDragging(false);
    if (!state || state.pointerId !== event.pointerId) return;

    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }

    if (!state.moved) {
      // A click, not a drag.
      if (wasDocked) {
        commit({ ...placement, docked: false });
      } else {
        // The shell, which is inside the router, navigates (App.tsx). The
        // launcher stays router-free so it can be mounted and tested alone.
        window.dispatchEvent(new CustomEvent(OPEN_ASSISTANT_EVENT));
      }
      return;
    }

    const bottom = clampBottom(state.startBottom - (event.clientY - state.startY), window.innerHeight);
    const docked = wasDocked
      ? // Parked already: dragging left by more than the slop pulls it back out.
        !(state.startX - event.clientX > DRAG_SLOP_PX)
      : shouldDock(event.clientX, window.innerWidth);

    commit({ bottom, docked });
  };

  if (placement.docked) {
    return (
      <button
        type="button"
        className="support-sliver"
        style={{ bottom: effectivePlacement.bottom }}
        aria-label="Show the assistant launcher"
        title="Assistant launcher — click or drag out"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={(event) => endDrag(event, true)}
        onPointerCancel={(event) => endDrag(event, true)}
      />
    );
  }

  return (
    <>
      <button
        type="button"
        ref={launcherRef}
        className="support-launcher"
        data-dragging={dragging}
        style={{ bottom: effectivePlacement.bottom }}
        aria-label="Open the assistant"
        title="Assistant — drag to move, push to the edge to park"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={(event) => endDrag(event, false)}
        onPointerCancel={(event) => endDrag(event, false)}
      >
        {/* Lucide, not emoji: an emoji renders in the reader's emoji font, so
            it cannot inherit currentColor and ignores the launcher's hover,
            focus and parked states — and a screen reader announces it by its
            Unicode name. The button's accessible name is on aria-label above. */}
        <MessageSquare size={20} strokeWidth={2} aria-hidden="true" />
      </button>

    </>
  );
};

/** Fired by the launcher; App.tsx's shell answers it by opening the page. */
export const OPEN_ASSISTANT_EVENT = 'hopefx:open-assistant';

/** The one assistant page for a role (standard: one conversation UI per role). */
export function assistantPathFor(role: string | undefined): string {
  return role === 'superadmin' ? '/admin/assistant' : '/assistant';
}

export default AISupportWidget;
