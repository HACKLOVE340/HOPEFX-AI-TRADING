/**
 * §19 review tracking — frontend half.
 *
 * The backend owns the reviewable-surface registry. The browser mirrors only
 * its stable ids so it can decide whether a workspace key is eligible to be
 * reported. We deliberately do NOT infer from a panel title/meaning: "risk"
 * could mean a dozen different things, and recording the wrong surface as
 * reviewed would make the cadence system lie to the operator later.
 */

import { api } from '../hooks/useApi';
import type { Surface } from './workspace';

export const REVIEWABLE_SURFACE_IDS = [
  'model_drift',
  'calibration',
  'risk_limits',
  'feed_status',
  'improve_queue',
  'audit_log',
  'decision_ledger',
  'open_positions',
] as const;

export type ReviewableSurfaceId = (typeof REVIEWABLE_SURFACE_IDS)[number];

const REVIEWABLE = new Set<string>(REVIEWABLE_SURFACE_IDS);

export function reviewableIdForSurface(surface: Pick<Surface, 'key'>): ReviewableSurfaceId | null {
  return REVIEWABLE.has(surface.key) ? (surface.key as ReviewableSurfaceId) : null;
}

export async function markFocusedReviewableSurface(
  surface: Pick<Surface, 'key'>,
  post: (url: string) => Promise<unknown> = (url) => api.post(url),
): Promise<boolean> {
  const id = reviewableIdForSurface(surface);
  if (id === null) return false;

  try {
    await post(`/ai-notifications/reviewed/${encodeURIComponent(id)}`);
    return true;
  } catch {
    // Review bookkeeping is useful context, never an availability dependency.
    // The backend/store will remain stale/unknown and can truthfully report that.
    return false;
  }
}
