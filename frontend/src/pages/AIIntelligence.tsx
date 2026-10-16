/**
 * AI Command Center — the console root at /intelligence.
 *
 * Rebuilt under the owner's 2026-10-16 directive ("the AI hub face is just a
 * picture — make it real") and split into real routes under directive C ("stop
 * cramming megapages") without losing a single workspace. This module is the
 * composition root: banner, page shell, console provider, chrome. The fourteen
 * workspaces it used to hold in one 985-line page now live in
 * `intelligence/workspaces/*` and render through `<Outlet/>`.
 *
 * Every number on every workspace is one of three things, and nothing else:
 *
 *   1. MEASURED — read from a live authoritative endpoint (/trading/prices,
 *      /trading/brain-state, /ml/health, /safe-platform/*, /backtesting/*,
 *      /signals/*) and stamped with its source and age;
 *   2. HONESTLY ABSENT — "Unavailable", "Unmeasured", "not connected", with
 *      the reason, when no authoritative source provides the value;
 *   3. LOCAL CONFIG — the operator's own saved views and required-control
 *      selections, persisted in this browser and labeled as such.
 *
 * The page this replaced hardcoded a futures price board (GC JUN26 2,381.40),
 * a settlement queue (TRD-20418), strategy gate badges (DRIFT 0.18σ, Walk-forward
 * OOS 1.84 R), a forecast polyline, and a "data 1.2s ago" freshness stamp.
 * Those were theatre: pictures of measurements that were never taken. They are
 * gone, and the retired literals are test-locked so they cannot return.
 *
 * Safety posture is unchanged: this surface READS and runs PAPER experiments.
 * It places no orders, touches no live capital, and every consequential action
 * still routes through the approval-gated surfaces (/ai-operations, /replay).
 */
import React from 'react';
import { PageShell } from '../components/system/PageShell';
import AISurfaceBanner from '../components/ai/AISurfaceBanner';
import { ConsoleProvider } from './intelligence/console';
import ConsoleChrome from './intelligence/ConsoleChrome';

// The evidence-chip helpers are the console's contract with its safety tests;
// they live in the console core now and are re-exported here so every importer
// of this module keeps working unchanged.
export { applyEvidenceChips, filterSignalsByDirection } from './intelligence/console';

const AIIntelligence: React.FC = () => (
  <PageShell title="Command center" width="standard">
    <AISurfaceBanner
      surface="AI Command Center"
      purpose="One console for measured intelligence: live sources, the model's output, and honest absences — never a fabricated number."
    />
    <ConsoleProvider>
      <ConsoleChrome />
    </ConsoleProvider>
  </PageShell>
);

export default AIIntelligence;
export { AIIntelligence };
