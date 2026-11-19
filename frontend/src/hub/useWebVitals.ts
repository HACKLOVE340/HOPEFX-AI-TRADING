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
 * The report is fire-and-forget (beacon-style) — it must not block or fail
 * the application if the network is unavailable.
 *
 * Design rules:
 * - Missing measurements are reported as null, never as zero.
 * - The collector is a singleton — one instance per page load.
 * - Reports include the current route and device class for breakdown.
 * - The collector starts automatically when the hook is first used.
 */

import { useEffect, useRef } from 'react';
import type { Metric as VitalsMetric } from 'web-vitals';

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

async function reportMetric(metric: VitalsMetric): Promise<void> {
  const payload = {
    metric: metric.name,
    value: metric.value,
    rating: metric.rating,
    id: metric.id,
    routing: getCurrentRoute(),
    device: detectDeviceClass(),
    connection: getConnectionType(),
    reported_at: Math.round(performance.now() / 1000) + performance.timeOrigin / 1000,
  };

  try {
    // Use sendBeacon when available for fire-and-forget delivery
    // that survives page unload. Fall back to fetch with keepalive.
    const url = '/api/web-vitals/report';
    const body = JSON.stringify(payload);

    if (typeof navigator !== 'undefined' && typeof navigator.sendBeacon === 'function') {
      const blob = new Blob([body], { type: 'application/json' });
      navigator.sendBeacon(url, blob);
      return;
    }

    await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    });
  } catch {
    // Reporting failures must never affect the application.
    // Web Vitals are telemetry, not critical functionality.
  }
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
