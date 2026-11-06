/**
 * useChartCoverage — what this deployment can chart, fetched once and shared.
 *
 * `GET /api/data-layer/history-coverage` reads the approved export directory and
 * answers which symbols and timeframes have bundled history. The pickers used to
 * hardcode both lists, and both had drifted from reality in opposite directions
 * (six symbols where eight are tradable; three sub-hourly timeframes the exports
 * cannot serve, and neither of the two long ones they can).
 *
 * Deliberately not a TanStack query. The AI Chart Dashboard mounts one chart per
 * symbol — eight of them — and a `useQuery` per panel would be eight identical
 * requests for one static directory listing. A module-level promise means the
 * listing is read once per page load whichever panel asks first.
 *
 * It also means the pickers do not require a `QueryClientProvider`. They are
 * rendered in several places that have no query client (and in tests that mock
 * it away), and a metadata call failing is not a reason for a chart picker to
 * throw.
 *
 * The hook never throws and never returns `undefined`: an older deployment
 * without the endpoint falls back to `FALLBACK_COVERAGE`, which is the corrected
 * form of the list the pickers used to hardcode. The chart below the picker
 * already refuses honestly when a chosen timeframe has no bars.
 */

import { useEffect, useState } from 'react';
import { dataLayerApi } from './useApi';
import {
  FALLBACK_COVERAGE,
  normalizeCoverage,
  type HistoryCoverage,
} from '../lib/chartCoverage';

let cached: HistoryCoverage | null = null;
let inflight: Promise<HistoryCoverage> | null = null;

async function loadCoverage(): Promise<HistoryCoverage> {
  try {
    // Optional-call on purpose: several test suites mock this module with a
    // subset of its exports, and a picker must not crash because a mock omitted
    // a method that did not exist when the mock was written.
    const fetchCoverage = (dataLayerApi as { historyCoverage?: () => Promise<{ data: unknown }> })
      ?.historyCoverage;
    if (typeof fetchCoverage !== 'function') return FALLBACK_COVERAGE;
    const response = await fetchCoverage();
    return normalizeCoverage(response?.data) ?? FALLBACK_COVERAGE;
  } catch {
    // Documented above: degrade to the fallback rather than to an empty picker.
    if (typeof console !== 'undefined') {
      console.debug('history-coverage unavailable — using the bundled default');
    }
    return FALLBACK_COVERAGE;
  }
}

function coveragePromise(): Promise<HistoryCoverage> {
  if (cached) return Promise.resolve(cached);
  if (!inflight) {
    inflight = loadCoverage().then((coverage) => {
      cached = coverage;
      inflight = null;
      return coverage;
    });
  }
  return inflight;
}

/** Tests only: forget what was read, so the next mount re-reads it. */
export function resetChartCoverageCache(): void {
  cached = null;
  inflight = null;
}

export function useChartCoverage(): HistoryCoverage {
  const [coverage, setCoverage] = useState<HistoryCoverage>(() => cached ?? FALLBACK_COVERAGE);

  useEffect(() => {
    let alive = true;
    coveragePromise().then((next) => {
      if (alive) setCoverage(next);
    });
    return () => { alive = false; };
  }, []);

  return coverage;
}
