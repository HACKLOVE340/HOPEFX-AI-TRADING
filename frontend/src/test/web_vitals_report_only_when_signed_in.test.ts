/**
 * POST /api/web-vitals/report requires a signed-in user (owner decision
 * 2026-11-23, "Require login"). The sender must therefore:
 *
 *  - send nothing while signed out, so public pages never produce a 401;
 *  - send the access token as a Bearer header (which also satisfies the CSRF
 *    check), and so never use navigator.sendBeacon, which cannot set headers;
 *  - keep what was measured before a token existed, bounded, and send it once
 *    one does (TTFB and FCP fire before the silent refresh after a reload).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Metric } from 'web-vitals';
import { useStore } from '../store';
import { _pendingCountForTests, reportMetric } from '../hub/useWebVitals';

function metric(name: Metric['name'], value: number): Metric {
  return {
    name,
    value,
    rating: 'good',
    delta: value,
    id: `${name}-${value}`,
    entries: [],
    navigationType: 'navigate',
  } as Metric;
}

describe('web vitals reporting needs a signed-in user', () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  let beaconMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn().mockResolvedValue(new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', fetchMock);
    beaconMock = vi.fn().mockReturnValue(true);
    Object.defineProperty(navigator, 'sendBeacon', { value: beaconMock, configurable: true });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    useStore.setState({ token: null });
  });

  it('sends nothing while signed out, and queues the measurement', async () => {
    useStore.setState({ token: null });
    const before = _pendingCountForTests();

    await reportMetric(metric('TTFB', 80));

    expect(fetchMock).not.toHaveBeenCalled();
    expect(beaconMock).not.toHaveBeenCalled();
    expect(_pendingCountForTests()).toBe(before + 1);
  });

  it('sends with the bearer token once signed in, flushing the queue first', async () => {
    useStore.setState({ token: null });
    await reportMetric(metric('FCP', 300));
    const queued = _pendingCountForTests();
    expect(queued).toBeGreaterThan(0);

    useStore.setState({ token: 'tok-123' });
    await reportMetric(metric('LCP', 1200));

    expect(beaconMock).not.toHaveBeenCalled();
    expect(fetchMock).toHaveBeenCalledTimes(queued + 1);
    for (const [url, init] of fetchMock.mock.calls) {
      expect(url).toBe('/api/web-vitals/report');
      const headers = (init as RequestInit).headers as Record<string, string>;
      expect(headers.Authorization).toBe('Bearer tok-123');
    }
    expect(_pendingCountForTests()).toBe(0);
  });

  it('bounds the queue while signed out', async () => {
    useStore.setState({ token: null });
    for (let i = 0; i < 50; i += 1) {
      await reportMetric(metric('CLS', i / 100));
    }
    expect(_pendingCountForTests()).toBeLessThanOrEqual(20);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
