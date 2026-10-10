/**
 * hub/gestures.ts — the half of §18's gesture and pointing rows that is real.
 *
 * §18 asks for gesture recognition and for "pointing and object reference".
 * Both, read as camera capabilities, need hand or body landmarks — and this
 * repository has no landmark source. Building a recogniser that nothing feeds
 * would be `hopefx-dead-controls` wearing a camera: a component that exists,
 * reads correctly, and never runs.
 *
 * Pointer gestures remain the zero-consent fallback, and object reference is
 * still a hit test against the measured scene graph. The camera half later
 * gained a real caller through `useHandGestures`/`HandDetector` and executable
 * Chromium proof, so the corresponding registry rows are now `live`; this
 * module does not infer that status from pointer support alone.
 *
 * ## Null rather than the nearest gesture
 *
 * A movement that is not clearly one thing returns null. On a trading screen a
 * wrongly-recognised swipe moves a panel somebody was reading, and the cost of
 * guessing is higher than the cost of the operator repeating themselves.
 */

import type { SceneGraph } from './sceneGraph';

export type Gesture = 'swipe_left' | 'swipe_right' | 'swipe_up' | 'swipe_down' | 'long_press';

export interface TrackPoint {
  x: number;
  y: number;
  /** Milliseconds since the gesture started. */
  t: number;
}

/** Minimum travel for a swipe. Below this it is a tap with a shaky hand. */
const SWIPE_DISTANCE = 80;
/** A swipe slower than this is a drag, and a drag means something else. */
const SWIPE_MAX_MS = 600;
/** How much longer the dominant axis must be, so a diagonal is not a swipe. */
const AXIS_DOMINANCE = 2;

/** A press must be still for this long. */
const LONG_PRESS_MS = 500;
/** And must not have wandered more than this. */
const LONG_PRESS_SLOP = 12;

/**
 * The most points a single gesture keeps.
 *
 * A pointer held down emits a move event per frame, so an unbounded track is a
 * user-driven allocation with no ceiling on the heaviest screen this app draws
 * — and `recogniseGesture` reads only the first point and the last one, so
 * every point in between was being kept for nothing.
 */
export const MAX_TRACK_POINTS = 64;

/**
 * Add a point to a track, bounded.
 *
 * Once the cap is reached the newest point REPLACES the newest, rather than
 * dropping the oldest: the first point is what a swipe is measured from and
 * what `pointingAt` hit-tests, so losing it would silently change which panel
 * a gesture meant. Mutates and returns the same array — this runs on every
 * pointermove.
 */
export function appendPoint(points: TrackPoint[], point: TrackPoint): TrackPoint[] {
  if (points.length >= MAX_TRACK_POINTS) points[points.length - 1] = point;
  else points.push(point);
  return points;
}

export function recogniseGesture(points: readonly TrackPoint[]): Gesture | null {
  if (points.length < 2) return null;

  const first = points[0];
  const last = points[points.length - 1];
  if (first === undefined || last === undefined) return null;

  const dx = last.x - first.x;
  const dy = last.y - first.y;
  const dt = last.t - first.t;
  const absX = Math.abs(dx);
  const absY = Math.abs(dy);

  if (dt >= LONG_PRESS_MS && absX <= LONG_PRESS_SLOP && absY <= LONG_PRESS_SLOP) {
    return 'long_press';
  }

  if (dt > SWIPE_MAX_MS) return null;

  if (absX >= SWIPE_DISTANCE && absX > absY * AXIS_DOMINANCE) {
    return dx < 0 ? 'swipe_left' : 'swipe_right';
  }
  if (absY >= SWIPE_DISTANCE && absY > absX * AXIS_DOMINANCE) {
    return dy < 0 ? 'swipe_up' : 'swipe_down';
  }

  // Not clearly anything. On a trading screen a wrong guess moves a panel
  // somebody was reading.
  return null;
}

/**
 * What is under `(x, y)` — the object-reference half of §18's pointing row.
 *
 * Topmost by z, so an overlapping panel answers for the one behind it. Null on
 * empty space rather than the nearest panel: "I am pointing at nothing" is an
 * answer, and the nearest panel to a point in the margin is not what was meant.
 */
export function pointingAt(graph: SceneGraph, x: number, y: number): string | null {
  let best: { id: string; z: number } | null = null;
  for (const id of graph.ids()) {
    const rect = graph.rectOf(id);
    const inside = x >= rect.x && x < rect.x + rect.width && y >= rect.y && y < rect.y + rect.height;
    if (!inside) continue;
    const z = graph.zOf(id);
    if (best === null || z >= best.z) best = { id, z };
  }
  return best === null ? null : best.id;
}
