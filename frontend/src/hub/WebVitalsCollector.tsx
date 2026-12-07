/**
 * hub/WebVitalsCollector.tsx
 *
 * Renders nothing. Mounts the Web Vitals collector (R-15) once the
 * application is loaded, ensuring browser performance metrics are
 * collected from the earliest possible point.
 *
 * The collector uses the `web-vitals` library to observe LCP, INP, CLS,
 * TTFB and FCP, and reports each measurement to the backend, signed in as
 * the current user (nothing is sent while signed out). Reporting failures
 * never affect the application.
 */

import React, { useEffect } from 'react';
import { startCollector } from './useWebVitals';

const WebVitalsCollector: React.FC = () => {
  useEffect(() => {
    // Start the collector on mount. It persists across route changes —
    // Web Vitals are session-level metrics, not route-level.
    startCollector();
  }, []);

  // Renders nothing — this is a side-effect-only component.
  return null;
};

export { WebVitalsCollector };
