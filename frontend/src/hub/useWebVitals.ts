/**
 * hub/useWebVitals.ts
 *
 * Browser Web Vitals collection and reporting pipeline (R-15).
 *
 * Uses the `web-vitals` library to measure:
 * - LCP  (Largest Contentful Paint)
 * - INP  (Interaction to Next Paint)
 * - CLS  (Cumulative Layout Shift)
 * - TTFB (Time to First Byte)
 * - FCP  (First Contentful Paint)
 *
 * Each measurement is reported to the backend via POST /api/web-vitals/report.
 * The report is fire-and-forget — it must not block or fail the application
 * if the network is unavailable.
 *
 * Reporting requires a signed-in user (owner decision 2026-11-23, "Require
 * login"). The access token is sent as a Bearer header, which also satisfies
 * the CSRF check, so `navigator.sendBeacon` (which cannot set headers) is not
 * used. With no token — a signed-out visitor, or the moment after a hard
 * reload before the silent refresh has run — a measurement waits in a small
 * bounded queue and is sent once a token appears; nothing is sent while
 * signed out, so public pages never produce a 401. The raw `fetch` is
 * deliberate: the shared axios instance's 401 interceptor refreshes and can
 * log the user out, and telemetry must never do either.
 *
 * Design rules:
 * - Missing measurements are reported as null, never as zero.
 * - The collector is a singleton — one instance per page load.
 * - Reports include the current route and device class for breakdown.
 * - The collector starts automatically when the hook is first used.
 */

import { useEffect, useRef } from 'react';
import type { Metric as VitalsMetric } from 'web-vitals';
import { useStore } from '../store';

// ---------------------------------------------------------------------------
// Device detection
// ---------------------------------------------------------------------------

type DeviceClass = 'mobile' | 'tablet' | 'desktop';

function detectDeviceClass(): DeviceClass {
  if (typeof navigator === 'undefined') return 'desktop';
  const ua = navigator.userAgent || '';
  // iPad detection (iPadOS 13+ reports as Mac but has touch + resolution)
  if (
    /iPad|Tablet|PlayBook|Silk/i.test(ua) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
  ) {
    return 'tablet';
  }
  if (/Mobi|Android|iPhone|iPod/i.test(ua)) {
    return 'mobile';
  }
  return 'desktop';
}

// ---------------------------------------------------------------------------
// Route detection
// ---------------------------------------------------------------------------

function getCurrentRoute(): string {
  if (typeof window === 'undefined') return 'unknown';
  // Use pathname + search for a meaningful route identity
  return window.location.pathname + window.location.search;
}

// ---------------------------------------------------------------------------
// Connection type detection
// ---------------------------------------------------------------------------

function getConnectionType(): string | null {
  if (typeof navigator === 'undefined') return null;
  const conn = (navigator as unknown as { connection?: { effectiveType?: string } })
    .connection;
  return conn?.effectiveType ?? null;
}

// ---------------------------------------------------------------------------
// Reporting
// ---------------------------------------------------------------------------

const REPORT_URL = '/api/web-vitals/report';

/** Measurements waiting for a token. Bounded: five vitals, a few updates each. */
const MAX_PENDING = 20;
let pending: Array<Record<string, unknown>> = [];

function buildPayload(metric: VitalsMetric): Record<string, unknown> {
  return {
    metric: metric.name,
    value: metric.value,
    rating: metric.rating,
    id: metric.id,
    routing: getCurrentRoute(),
    device: detectDeviceClass(),
    connection: getConnectionType(),
    reported_at: Math.round(performance.now() / 1000) + performance.timeOrigin / 1000,
  };
}

async function send(payload: Record<string, unknown>, token: string): Promise<void> {
  try {
    await fetch(REPORT_URL, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
        // Same fallback header the axios instance sends, for proxies that
        // strip Authorization.
        'X-Access-Token': token,
      },
      body: JSON.stringify(payload),
      credentials: 'same-origin',
      keepalive: true,
    });
  } catch {
    // Reporting failures must never affect the application.
    // Web Vitals are telemetry, not critical functionality.
  }
}

/** Send everything queued while there was no token. */
function flushPending(token: string): void {
  if (pending.length === 0) return;
  const queued = pending;
  pending = [];
  for (const payload of queued) {
    void send(payload, token);
  }
}

async function reportMetric(metric: VitalsMetric): Promise<void> {
  const payload = buildPayload(metric);
  const token = useStore.getState().token;
  if (!token) {
    // Signed out, or not yet refreshed after a reload: hold it, never send
    // it anonymously (the endpoint refuses that with 401).
    if (pending.length >= MAX_PENDING) pending.shift();
    pending.push(payload);
    return;
  }
  flushPending(token);
  await send(payload, token);
}

// ---------------------------------------------------------------------------
// Collector singleton
// ---------------------------------------------------------------------------

let collectorStarted = false;

function startCollector(): void {
  if (collectorStarted) return;
  if (typeof window === 'undefined') return;
  // Skip in test environments (jsdom doesn't support web-vitals)
  if (typeof window.matchMedia !== 'function' && !window.performance) return;

  collectorStarted = true;

  // Send what was measured before a token existed, as soon as one does.
  useStore.subscribe((state) => {
    if (state.token) flushPending(state.token);
  });

  // Lazy-load web-vitals to avoid bundling overhead for users who
  // never view the performance dashboard.
  import('web-vitals')
    .then(({ onLCP, onINP, onCLS, onTTFB, onFCP }) => {
      const report = (metric: VitalsMetric) => {
        reportMetric(metric);
      };

      // Observe all five core Web Vitals
      onLCP(report);
      onINP(report);
      onCLS(report);
      onTTFB(report);
      onFCP(report);
    })
    .catch(() => {
      // web-vitals failed to load — collector is disabled, not crashed.
      collectorStarted = false;
    });
}

// ---------------------------------------------------------------------------
// React hook
// ---------------------------------------------------------------------------

export interface UseWebVitalsResult {
  /** Whether the collector is currently active. */
  active: boolean;
}

export function useWebVitals(): UseWebVitalsResult {
  const activeRef = useRef(false);

  useEffect(() => {
    startCollector();
    activeRef.current = true;
    return () => {
      // Collector persists across route changes — it measures page-level
      // metrics that should span the full session. No cleanup needed.
    };
  }, []);

  return { active: activeRef.current };
}

// Export for direct use outside React
export { startCollector, reportMetric, detectDeviceClass, getCurrentRoute };

/** Test-only: how many measurements are waiting for a token. */
export function _pendingCountForTests(): number {
  return pending.length;
}
