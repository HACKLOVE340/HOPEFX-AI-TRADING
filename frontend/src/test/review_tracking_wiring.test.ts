import { describe, expect, it, vi } from 'vitest';

import {
  REVIEWABLE_SURFACE_IDS,
  markFocusedReviewableSurface,
  reviewableIdForSurface,
} from '../hub/reviewTracking';

describe('AI Hub review tracking wiring', () => {
  it('recognises only exact declared review keys', () => {
    expect(reviewableIdForSurface({ key: 'model_drift' })).toBe('model_drift');
    expect(reviewableIdForSurface({ key: 'risk' })).toBeNull();
    expect(reviewableIdForSurface({ key: 'Model drift report' })).toBeNull();
    expect(reviewableIdForSurface({ key: '' })).toBeNull();
  });

  it('keeps the mirrored registry explicit and duplicate-free', () => {
    expect(new Set(REVIEWABLE_SURFACE_IDS).size).toBe(REVIEWABLE_SURFACE_IDS.length);
    expect(REVIEWABLE_SURFACE_IDS).toContain('open_positions');
    expect(REVIEWABLE_SURFACE_IDS).toContain('decision_ledger');
  });

  it('posts the exact review endpoint for an eligible focused surface', async () => {
    const post = vi.fn(async () => ({ ok: true }));
    await expect(markFocusedReviewableSurface({ key: 'feed_status' }, post)).resolves.toBe(true);
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith('/ai-notifications/reviewed/feed_status');
  });

  it('does not make a request for an unrelated generated panel', async () => {
    const post = vi.fn(async () => ({ ok: true }));
    await expect(markFocusedReviewableSurface({ key: 'gold-chart' }, post)).resolves.toBe(false);
    expect(post).not.toHaveBeenCalled();
  });

  it('fails soft when review bookkeeping is unavailable', async () => {
    const post = vi.fn(async () => {
      throw new Error('offline');
    });
    await expect(markFocusedReviewableSurface({ key: 'audit_log' }, post)).resolves.toBe(false);
  });
});
