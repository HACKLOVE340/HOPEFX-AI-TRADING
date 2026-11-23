/**
 * AISupportWidget — floating AI support chat, available on every authenticated
 * page. A launcher in the bottom-right corner opens a compact support assistant.
 *
 * Uses the shared <AIChat> core with a dedicated "support" session so its
 * history stays separate from the full-page assistant. Backed by POST /api/chat
 * (the gateway chain configured on AI Core — hosted or local Ollama — with an
 * offline fallback that answers from the platform reference), so it always
 * responds, can take an attached image, and names the model that answered.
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
import { Headphones, MessageSquare, X } from 'lucide-react';
import AIChat from './AIChat';
import { releaseLane, reserveLane, subscribeLanes, readLanes, isRailLane, SUPPORT_PANEL_LANE, LANE_GAP_PX } from '../../hub/floatingLanes';
import type { Rect } from '../../hub/spatial';

const SUPPORT_INTRO =
  '**HOPEFX Support.** I can help with logging in, subscriptions and billing, ' +
  'connecting a broker, KYC, deposits/withdrawals, and finding features. How can I help?';

const SUPPORT_SUGGESTIONS = [
  'How do I connect my broker account?',
  'How do I upgrade my plan?',
  'Where do I complete KYC verification?',
  'How do deposits and withdrawals work?',
];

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

/* Geometry of the open chat panel, mirrored from `.support-panel` in
   index.css the same way. */
export const PANEL_WIDTH_PX = 380;
export const PANEL_HEIGHT_PX = 560;
export const PANEL_RIGHT_PX = 20;
/** The panel sits this much above its launcher (inline style, component). */
export const PANEL_ABOVE_LAUNCHER_PX = 68;

/**
 * Where the open chat panel will be, given a placement and a viewport.
 *
 * Pure, like `launcherRect`: the presence dock needs the panel's box before
 * the browser has laid it out. The min() mirrors the stylesheet's
 * `width: min(380px, calc(100vw - 40px))` and
 * `height: min(560px, calc(100vh - 130px))`.
 */
export function panelRect(placement: Placement, viewport: Rect): Rect {
  const width = Math.min(PANEL_WIDTH_PX, viewport.width - 2 * PANEL_RIGHT_PX);
  const height = Math.min(PANEL_HEIGHT_PX, viewport.height - 130);
  const panelBottom = placement.bottom + PANEL_ABOVE_LAUNCHER_PX;
  return {
    x: viewport.x + viewport.width - PANEL_RIGHT_PX - width,
    y: viewport.y + viewport.height - panelBottom - height,
    width,
    height,
  };
}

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
  const [open, setOpen] = useState(false);
  const launcherRef = useRef<HTMLButtonElement | null>(null);
  // Closing the panel from inside it returns focus to the launcher, so a
  // keyboard user is not dropped at the top of the page (plan 1.3, row 9).
  const closePanel = useCallback(() => {
    setOpen(false);
    requestAnimationFrame(() => launcherRef.current?.focus());
  }, []);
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

  // The open chat claims its own box. Measured at 1440x800 with the chat
  // open: the presence docked top-right against a launcher-sized lane and
  // silently covered ~200px of the panel — the dock's own contract says a
  // control this size is "what the operator is currently using", and the
  // honest-cover sentence it renders when no corner is clear cannot fire
  // for a control nobody told it about. The closed chat releases instantly,
  // so a dock recompute (drag, resize, summon) drops the lane.
  useEffect(() => {
    if (!open) {
      releaseLane(SUPPORT_PANEL_LANE);
      return;
    }
    const publish = () => {
      reserveLane(
        SUPPORT_PANEL_LANE,
        panelRect(effectivePlacement, { x: 0, y: 0, width: window.innerWidth, height: window.innerHeight }),
      );
    };
    publish();
    window.addEventListener('resize', publish);
    return () => {
      window.removeEventListener('resize', publish);
      releaseLane(SUPPORT_PANEL_LANE);
    };
  }, [open, effectivePlacement]);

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
        setOpen((o) => !o);
      }
      return;
    }

    const bottom = clampBottom(state.startBottom - (event.clientY - state.startY), window.innerHeight);
    const docked = wasDocked
      ? // Parked already: dragging left by more than the slop pulls it back out.
        !(state.startX - event.clientX > DRAG_SLOP_PX)
      : shouldDock(event.clientX, window.innerWidth);

    if (docked && open) setOpen(false);
    commit({ bottom, docked });
  };

  if (placement.docked) {
    return (
      <button
        type="button"
        className="support-sliver"
        style={{ bottom: effectivePlacement.bottom }}
        aria-label="Show support chat"
        title="Support — click or drag out"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={(event) => endDrag(event, true)}
        onPointerCancel={(event) => endDrag(event, true)}
      />
    );
  }

  const panelBottom = effectivePlacement.bottom + 68;

  return (
    <>
      <button
        type="button"
        ref={launcherRef}
        className="support-launcher"
        data-open={open}
        data-dragging={dragging}
        style={{ bottom: effectivePlacement.bottom }}
        aria-label={open ? 'Close support chat' : 'Open support chat'}
        title="Support — drag to move, push to the edge to park"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={(event) => endDrag(event, false)}
        onPointerCancel={(event) => endDrag(event, false)}
      >
        {/* Lucide, not emoji: an emoji renders in the reader's emoji font, so
            it cannot inherit currentColor and ignores the launcher's hover,
            focus and parked states — and a screen reader announces it by its
            Unicode name. The button's accessible name is on aria-label above. */}
        {open
          ? <X size={20} strokeWidth={2} aria-hidden="true" />
          : <MessageSquare size={20} strokeWidth={2} aria-hidden="true" />}
      </button>

      {open && (
        <div className="support-panel" style={{ bottom: panelBottom }} role="dialog" aria-label="AI Support"
          onKeyDown={(event) => { if (event.key === 'Escape') { event.stopPropagation(); closePanel(); } }}>
          <div className="support-panel-head">
            <Headphones size={18} strokeWidth={1.75} aria-hidden="true" />
            <div style={{ flex: 1 }}>
              <div className="support-panel-title">AI Support</div>
              <div className="support-panel-sub">Typically replies instantly</div>
            </div>
            <button type="button" className="support-panel-close" onClick={closePanel} aria-label="Close">
              <X size={16} strokeWidth={2} aria-hidden="true" />
            </button>
          </div>
          <div className="support-panel-body">
            <AIChat
              sessionId="support"
              intro={SUPPORT_INTRO}
              suggestions={SUPPORT_SUGGESTIONS}
              placeholder="Ask support…"
              compact
            />
          </div>
        </div>
      )}
    </>
  );
};

export default AISupportWidget;
