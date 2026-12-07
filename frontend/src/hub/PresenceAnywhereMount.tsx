/**
 * hub/PresenceAnywhereMount.tsx — the live inputs `PresenceAnywhere` needs.
 *
 * `PresenceAnywhere` is a pure render of state it is handed, which is what
 * makes every one of its states reachable in a test without a socket. This is
 * the thin layer that gathers the real thing: the route, the viewport, the
 * motion preference, the presence, and what the platform can do.
 *
 * ## It fails towards absent, never towards wrong
 *
 * An assistant overlay must never be the reason a trading page fails to render,
 * and it must never be the reason an operator believes something false. So:
 *
 * - a thrown hook or a failed fetch leaves the overlay out entirely rather than
 *   rendering a confident "standing by" over a page it cannot see;
 * - a surface it could not load is reported as unloaded, not as an empty one;
 *   a surface the platform REFUSED (403) is loaded and empty, not unloaded —
 *   see the fetch below.
 *   "Nothing on this page is exposed to me" and "I could not find out" are
 *   different sentences, and only one of them is true when a request 500s.
 *
 * ## It reads only
 *
 * One GET to the AI Core's capability surface. Nothing here mutates anything,
 * and anything the operator later asks the AI to *do* goes through
 * `ai/tools/bus.py` with its two gates, exactly as it did before this overlay
 * existed.
 */

import React, { useEffect, useMemo, useState } from 'react';
import { useLocation } from 'react-router-dom';

import { NAV_ITEMS } from '../components/sidebar/navConfig';
import { PresenceAnywhere } from './PresenceAnywhere';
import { surfaceFromResponse, type SurfaceEntry, type SurfaceState } from './pageCapabilities';
import { derivePresence } from './presence';
import { chooseHeadMode, signalsFromPresence } from './headModes';
import { useSpeech } from './speechBus';
import { isPresenceVisible, useSummoned } from './presenceSummons';
import { usePrefersReducedMotion } from './usePrefersReducedMotion';
import { readLanes, subscribeLanes } from './floatingLanes';
import type { Rect } from './spatial';
import { useStore } from '../store';
import { isSuperAdmin } from '../lib/subscription';
import { loadAiCorePresenceEvidence, loadPresenceSources, type PresenceSourceData } from './presenceSources';
import { AiTaskPanel } from './AiTaskPanel';
import { usePresenceRiskHeadroom } from './usePresenceRisk';
import { usePresenceSignals } from './presenceSignals';

const SURFACE_URL = '/api/ai-core/capabilities/app';

function useViewportRect() {
  const read = () => ({
    x: 0,
    y: 0,
    width: typeof window === 'undefined' ? 0 : window.innerWidth,
    height: typeof window === 'undefined' ? 0 : window.innerHeight,
  });
  const [rect, setRect] = useState(read);
  useEffect(() => {
    const onResize = () => setRect(read());
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);
  return rect;
}

/**
 * The rectangles other persistent floating controls have claimed.
 *
 * `dockFor` has always taken an `avoid` list and always been handed nothing,
 * which is why the presence and the support launcher shared one corner. See
 * `floatingLanes.ts`.
 */
function useReservedLanes(): Rect[] {
  const [lanes, setLanes] = useState<Rect[]>(readLanes);
  useEffect(() => subscribeLanes(() => setLanes(readLanes())), []);
  return lanes;
}

export function PresenceAnywhereMount(): React.ReactElement | null {
  const location = useLocation();
  // The AI Hub is Super Admin only (owner decision 2026-10-18, AI_HUB_DECISIONS D5).
  // Decided here, before any request is made, so a trader's browser never asks the
  // platform for the Hub's inputs. App.tsx also withholds the mount; this is the
  // second line, so a future caller cannot reopen the Hub by mounting it directly.
  const hubOpen = useStore((state) => (state.user ? isSuperAdmin(state.user.role) : false));
  const viewport = useViewportRect();
  const reducedMotion = usePrefersReducedMotion();
  const avoid = useReservedLanes();
  const wsStatus = useStore((state) => state.wsStatus);
  const storeFeedStale = useStore((state) => state.feedStale);
  const jobs = useStore((state) => state.aiJobs);
  const systemAlert = useStore((state) => state.systemAlert);
  const jobCounts = useMemo(() => {
    const current = Object.values(jobs);
    return {
      running: current.filter((job) => job.state === 'running').length,
      queued: current.filter((job) => job.state === 'queued').length,
    };
  }, [jobs]);
  const [sources, setSources] = useState<PresenceSourceData>({
    feedStale: true, providersReachable: null, feedReason: 'Feed status has not been measured.',
    riskHeadroom: null, riskReason: 'Risk headroom has not been measured.',
    feedHttpStatus: null, riskHttpStatus: null,
  });

  // The status snapshot does not publish headroom, so the measured prop-firm
  // constraints are the source here, the same one the AI Core presence reads.
  const measuredHeadroom = usePresenceRiskHeadroom();

  const [surface, setSurface] = useState<SurfaceEntry[]>([]);
  const [surfaceState, setSurfaceState] = useState<SurfaceState>('unloaded');
  const [surfaceReason, setSurfaceReason] = useState('');

  useEffect(() => {
    if (!hubOpen) return;
    let live = true;
    void Promise.all([loadPresenceSources(), loadAiCorePresenceEvidence()]).then(([fallback, serverEvidence]) => {
      // Prefer the joined server snapshot when valid; retain compatibility with
      // older deployments or a temporarily unavailable snapshot.
      if (live) setSources(serverEvidence ?? fallback);
    });
    return () => { live = false; };
  }, [hubOpen]);

  useEffect(() => {
    if (!hubOpen) return;
    let live = true;
    (async () => {
      try {
        const response = await fetch(SURFACE_URL, { credentials: 'include' });
        // A refusal is an answer. `/api/ai-core/capabilities/app` is
        // `Depends(_viewer)` and `_VIEWER_ROLE = "admin"`, while this mount is
        // rendered for EVERY authenticated user (`{isAuth && <PresenceAnywhereMount />}`
        // in App.tsx). So a 403 here is the ordinary case, not an outage, and
        // reporting it as one put a permanent amber "I could not load what I am
        // allowed to do here (Error: HTTP 403)" in front of every non-admin on
        // every page, for something that was working exactly as designed.
        // Verified in Chromium signed in as a trader: /api/auth/me returned 200
        // over the same cookie, so the platform answered, and the answer was
        // "not you". An empty surface is that answer, stated honestly.
        const body = response.ok || response.status === 403 ? await response.json().catch(() => null) : null;
        if (!live) return;
        const parsed = surfaceFromResponse(response.status, body);
        setSurface(parsed.entries);
        setSurfaceState(parsed.state);
        setSurfaceReason(parsed.reason || '');
      } catch (error) {
        if (!live) return;
        // Everything else IS reported, not swallowed into an empty list: an
        // operator told "nothing here is exposed to me" after a timeout or a
        // 500 would believe the platform, not the network.
        setSurface([]);
        setSurfaceState('unknown');
        setSurfaceReason(`I could not load what I am allowed to do here (${String(error)}).`);
      }
    })();
    return () => {
      live = false;
    };
  }, [hubOpen]);

  // Speech is a real measurement now, from the bus that exists for exactly
  // this. It used to be the literal `false` below, so the head's mouth stayed
  // shut while the platform talked -- the defect speechBus.ts was written to
  // fix, still live at this call site because the mount never subscribed.
  const speech = useSpeech();
  const summoned = useSummoned();
  // Refusals and fresh ledger events, measured by GET /api/ai/presence/signals
  // (superadmin only, like this mount). Without it `refusing` and `reaction`
  // were faces no running page could reach.
  const face = usePresenceSignals(hubOpen);

  const presence = useMemo(
    () =>
      derivePresence({
        wsStatus,
        feedStale: storeFeedStale || sources.feedStale,
        micOpen: false,
        speaking: speech.speaking,
        jobsRunning: jobCounts.running,
        jobsQueued: jobCounts.queued,
        riskHeadroom: sources.riskHeadroom ?? measuredHeadroom,
        alert: systemAlert ? { severity: 'important', text: systemAlert.reason } : null,
        providersReachable: sources.providersReachable,
      }),
    [speech.speaking, wsStatus, storeFeedStale, sources, jobCounts, systemAlert, measuredHeadroom],
  );

  // Down unless called, talking, listening, or carrying something urgent.
  // Returning null rather than hiding a rendered node keeps the ~900-quad head
  // off the frame budget entirely on every page that did not ask for it.
  const visible = isPresenceVisible({
    speaking: speech.speaking,
    micOpen: false,
    // Through the same helper PresenceCore uses, so the severity that decides
    // visibility here and the face drawn there cannot come from two readings.
    severity: chooseHeadMode(
      signalsFromPresence(presence, { speaking: speech.speaking, micOpen: false, refused: face.refused, reactedWithinMs: face.reactedWithinMs }),
    ).severity,
  });
  if (!hubOpen || !visible) return null;
  void summoned; // re-render trigger; visibility is read from the bus above.

  return (
    <>
      <PresenceAnywhere
        pathname={location.pathname}
        nav={NAV_ITEMS}
        surface={surface}
        surfaceState={surfaceState}
        surfaceReason={surfaceReason}
        presence={presence}
        viewport={viewport}
        avoid={avoid}
        reducedMotion={reducedMotion}
        faceSignals={face}
      />
      {/* The governed-task panel (ADR 0054): request, progress, cancel,
          restore — read-only end to end, same gate pass as every tool call. */}
      <AiTaskPanel />
    </>
  );
}
