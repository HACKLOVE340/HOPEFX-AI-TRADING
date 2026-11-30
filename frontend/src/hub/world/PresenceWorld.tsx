/**
 * hub/world/PresenceWorld.tsx — the AI presence world inside AI Core.
 *
 * Owner directive 49: the 3D presence world replaces the AI presence page in
 * AI Core, superadmin only. It is a port of the approved flow prototype
 * (docs/ai/prototypes/presence-world/), rebuilt small: the look is the
 * prototype's (a chamber with a ring floor, the character at the centre, the
 * department rooms around it, panels floating beside it), the data is not.
 *
 * Everything shown is real and measured (directive 50):
 *  - panels from the signals route (shared poll), chat status, chat notices and
 *    the `agents` / `market` blocks of `GET /api/ai-core/presence`, which AI
 *    Core already reads and passes down;
 *  - rooms from `GET /api/ai-core/departments` (only drawable ones are drawn);
 *  - anything else is "Unavailable: <why>". No plugin roster, no skill lease,
 *    no proposal: they have no runtime and stay hidden.
 *
 * The face is Rose, the CC0 VRM (directive 44, ADR 0066), with the built-in 3D
 * figure as fallback; without WebGL there is no scene at all, only a text
 * status and the text equivalent below, which is also the keyboard and
 * screen-reader path. The world is read-only: it has no control that acts.
 */

import type React from 'react';
import { Suspense, lazy, useEffect, useMemo, useRef, useState } from 'react';

import { useStore } from '../../store';
import { derivePresence, type PresenceAlert } from '../presence';
import { useSpeech } from '../speechBus';
import { useSignalsSnapshot, SIGNALS_URL } from '../presenceSignals';
import { usePrefersReducedMotion } from '../usePrefersReducedMotion';
import { webglAvailable } from '../themeTokens';
import { httpOutcome, toPanels, type Notice, type Reading, type WorldPanels } from '../presenceAdapter';
import { LayoutSwitch } from '../presence/LayoutSwitch';
import type { PresenceLayout } from '../../lib/presenceLayout';
import { asHttpOutcome, useWorldRoutes, type RouteOutcome } from './worldData';
import { LOOK_VIEWS, REFERENCE_PANELS, cameraForView, roomsFromDirectory, type LookView } from './worldLayout';
import { OPEN_COMMAND_PALETTE_EVENT } from '../../components/CommandPalette';
import { agentsReading, panelViews, type PanelView } from './worldPanels';

const WorldScene = lazy(() => import('./WorldScene'));
const PresenceCharacter = lazy(() => import('../character/PresenceCharacter'));
const LivePresence3D = lazy(() => import('../LivePresence3D'));
const PresencePicture = lazy(() => import('../PresencePicture').then((m) => ({ default: m.PresencePicture })));

/** The blocks of `GET /api/ai-core/presence` the world reads. */
export interface WorldSnapshot {
  presence?: { value?: { providers_reachable?: number | null } | null } | null;
  agents?: unknown;
  market?: unknown;
}

export interface PresenceWorldProps {
  snapshot?: WorldSnapshot | null;
  layout: PresenceLayout;
  onLayoutChange: (layout: PresenceLayout) => void;
  /** Test seam: override WebGL detection. */
  webgl?: boolean;
  /**
   * Opens a workspace path from the 2D fallback's hotspots. Without WebGL the
   * Stage shows the approved artwork (PresencePicture) as its 2D fallback
   * (owner correction 2026-12-01; directive 63: the old version stays as the
   * fallback).
   */
  onOpenPath?: (path: string) => void;
}

const WAITING = 'Unavailable: waiting for the first reading';

function waiting(source: string): Reading {
  return { state: 'unavailable', value: null, source, at: null, ttl_s: 0, reason: WAITING };
}

/** Replace a panel's reading with the HTTP outcome when the route did not answer 2xx. */
function routeBody(o: RouteOutcome | undefined, source: string): { body: unknown; override: Reading | null } {
  if (!o) return { body: undefined, override: waiting(source) };
  const failed = httpOutcome(asHttpOutcome(o), source);
  return failed ? { body: undefined, override: failed } : { body: o.body, override: null };
}

function noticeAlert(r: Reading<Notice[]>): PresenceAlert | null {
  if (r.state !== 'live' || !r.value?.length) return null;
  const last = r.value[r.value.length - 1];
  if (!last) return null;
  return { severity: last.level === 'amber' ? 'important' : 'high', text: last.title };
}

function useNow(periodMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), periodMs);
    return () => window.clearInterval(t);
  }, [periodMs]);
  return now;
}

export default function PresenceWorld({ snapshot, layout, onLayoutChange, webgl, onOpenPath }: PresenceWorldProps) {
  const [canDraw] = useState(() => webgl ?? webglAvailable());
  const [look, setLook] = useState<LookView>('front');
  // Pointer drag adds to the chosen view's yaw (look-around, as in the reference).
  const [drag, setDrag] = useState(0);
  const dragFrom = useRef<number | null>(null);
  const reducedMotion = usePrefersReducedMotion();
  const now = useNow(5_000);
  const signals = useSignalsSnapshot(true);
  const routes = useWorldRoutes(true);
  const speech = useSpeech();
  const wsStatus = useStore((s) => s.wsStatus);
  const feedStale = useStore((s) => s.feedStale);

  const panels: WorldPanels = useMemo(() => {
    const chat = routeBody(routes.chatStatus, 'GET /api/chat/status');
    const notices = routeBody(routes.notices, 'GET /api/chat/notices');
    const p = toPanels({ signals: signals?.body, chat: chat.body, notices: notices.body, market: snapshot?.market }, now);
    const sigFail = !signals
      ? waiting(SIGNALS_URL)
      : httpOutcome(signals.network ? { network: true } : { status: signals.status ?? undefined }, `GET ${SIGNALS_URL}`);
    if (sigFail) {
      p.presence = sigFail; p.refusals = sigFail; p.risk = sigFail; p.learning = sigFail; p.vision = sigFail; p.unrecorded = [];
    }
    if (chat.override) p.route = chat.override as WorldPanels['route'];
    if (notices.override) p.alerts = notices.override as WorldPanels['alerts'];
    return p;
  }, [signals, routes.chatStatus, routes.notices, snapshot?.market, now]);

  const agents = useMemo(() => agentsReading(snapshot?.agents), [snapshot?.agents]);
  const views = useMemo(() => panelViews(panels, agents), [panels, agents]);
  const directory = useMemo(() => {
    const d = routeBody(routes.departments, 'GET /api/ai-core/departments');
    if (d.override) return { rooms: [], all: [], reason: d.override.reason };
    return roomsFromDirectory(d.body);
  }, [routes.departments]);

  const headroom = panels.risk.state === 'live' ? (panels.risk.value as { headroom?: unknown } | null)?.headroom : null;
  const presence = derivePresence({
    wsStatus,
    feedStale,
    micOpen: false,
    speaking: speech.speaking,
    jobsRunning: agents.value?.running ?? 0,
    jobsQueued: agents.value?.queued ?? 0,
    riskHeadroom: typeof headroom === 'number' ? headroom : null,
    alert: noticeAlert(panels.alerts),
    providersReachable: snapshot?.presence?.value?.providers_reachable ?? null,
    // The same measured feed state the Market panel shows (one source).
    feedFreshness: (snapshot?.market as { value?: { freshness?: unknown } } | undefined)?.value?.freshness as string | null | undefined ?? null,
  });

  const status = !canDraw
    ? '3D world unavailable: this browser cannot create a WebGL context. The panels and departments below carry the same information as text.'
    : directory.reason
      ? `3D world drawn without rooms. ${directory.reason}`
      : `3D world: ${directory.rooms.length} rooms drawn from the department directory.`;

  // The five reference panels are drawn as glass panels in the scene (the
  // approved render); the HTML side columns carry the rest, so nothing measured
  // is hidden from a sighted operator. Both read the same PanelView text.
  const inScene = REFERENCE_PANELS.map((id) => views.find((v) => v.id === id)).filter((v): v is PanelView => Boolean(v));
  const others = views.filter((v) => !(REFERENCE_PANELS as readonly string[]).includes(v.id) && v.text);
  const left = others.filter((_, i) => i % 2 === 0).slice(0, 3);
  const right = others.filter((_, i) => i % 2 === 1).slice(0, 3);

  return (
    <section
      aria-label="AI presence world"
      data-testid="presence-world"
      className="flex flex-col"
      style={{ gap: 'var(--space-12)', color: 'var(--plane-ink, var(--text-strong))' }}
    >
      <header className="flex flex-wrap items-center justify-between" style={{ gap: 'var(--space-8)' }}>
        <div>
          <p className="uppercase text-dim" style={{ fontSize: 'var(--fs-micro)', letterSpacing: '0.3em', margin: 0 }}>HOPEFX · AI hub</p>
          <h2 style={{ fontSize: 'var(--fs-title)', margin: 0 }}>AI presence world</h2>
        </div>
        <div className="flex flex-wrap items-center" style={{ gap: 'var(--space-6)' }}>
          <button
            type="button"
            onClick={() => window.dispatchEvent(new Event(OPEN_COMMAND_PALETTE_EVENT))}
            style={pillStyle(false)}
          >
            Summon (Ctrl+K)
          </button>
          <span style={pillStyle(true)}>Super admin only</span>
          <Chip>Read-only</Chip>
          <LayoutSwitch layout={layout} onChange={onLayoutChange} />
        </div>
      </header>

      <p role="status" aria-label="3D world status" className="text-dim" style={{ fontSize: 'var(--fs-caption)', margin: 0 }}>{status}</p>

      {canDraw && (
        <div
          aria-hidden="true"
          onPointerDown={(e) => { dragFrom.current = e.clientX; }}
          onPointerMove={(e) => {
            if (dragFrom.current === null) return;
            const dx = e.clientX - dragFrom.current;
            dragFrom.current = e.clientX;
            setDrag((d) => d + dx * 0.006);
          }}
          onPointerUp={() => { dragFrom.current = null; }}
          onPointerLeave={() => { dragFrom.current = null; }}
          className="relative overflow-hidden"
          style={{
            minHeight: 'clamp(420px, 62vh, 720px)',
            borderRadius: 'var(--r-xl)',
            border: '1px solid var(--plane-chamber-edge, var(--border))',
            background: 'radial-gradient(ellipse at 50% 70%, var(--plane-chamber-mid, var(--raised)), var(--plane-chamber, var(--surface)) 70%)',
          }}
        >
          <Suspense fallback={null}>
            <WorldScene rooms={directory.rooms} reducedMotion={reducedMotion} panels={inScene} yaw={cameraForView(look) + drag} />
          </Suspense>
          <div
            className="absolute inset-0 grid grid-cols-1 md:grid-cols-[minmax(0,20rem)_minmax(0,1fr)_minmax(0,20rem)] items-end"
            style={{ gap: 'var(--space-12)', padding: 'var(--space-16)', pointerEvents: 'none' }}
          >
            <PanelColumn views={left} />
            <div className="flex justify-center self-center" style={{ pointerEvents: 'auto' }}>
              <Suspense fallback={null}>
                <PresenceCharacter
                  presence={presence}
                  reducedMotion={reducedMotion}
                  size={300}
                  fallback={(
                    <Suspense fallback={null}>
                      <LivePresence3D presence={presence} reducedMotion={reducedMotion} size={300} fallback={<p className="text-dim">{presence.reason}</p>} />
                    </Suspense>
                  )}
                />
              </Suspense>
            </div>
            <PanelColumn views={right} />
          </div>
        </div>
      )}

      {canDraw && (
        <div className="flex flex-wrap items-center" style={{ gap: 'var(--space-6)' }}>
          <div role="group" aria-label="Look around" className="flex flex-wrap" style={{ gap: 'var(--space-4)' }}>
            {LOOK_VIEWS.map((v) => (
              <button key={v} type="button" aria-pressed={look === v} onClick={() => { setLook(v); setDrag(0); }} style={pillStyle(look === v)}>
                {v[0]!.toUpperCase() + v.slice(1)}
              </button>
            ))}
            <button type="button" onClick={() => { setLook('front'); setDrag(0); }} style={pillStyle(false)}>Reset view</button>
          </div>
          <p className="text-dim" style={{ fontSize: 'var(--fs-caption)', margin: 0 }}>
            Drag the scene to look around. Every panel and department is also listed below.
          </p>
        </div>
      )}

      {!canDraw && (
        <div aria-label="2D fallback of the presence">
          <Suspense fallback={null}>
            <PresencePicture presence={presence} onOpen={(path) => onOpenPath?.(path)} />
          </Suspense>
        </div>
      )}

      <section aria-label="Text equivalent of the scene" className="grid grid-cols-1 lg:grid-cols-2" style={{ gap: 'var(--space-12)' }}>
        <div>
          <h3 style={{ fontSize: 'var(--fs-label)', margin: '0 0 var(--space-6)' }} className="uppercase text-dim">Panels</h3>
          <ul aria-label="Panels" className="grid grid-cols-1 sm:grid-cols-2" style={{ gap: 'var(--space-6)', listStyle: 'none', margin: 0, padding: 0 }}>
            {views.map((v) => (
              <li key={v.id} style={cardStyle(v)}>
                <strong style={{ fontSize: 'var(--fs-label)' }}>{v.title}</strong>
                <p style={{ margin: 'var(--space-2) 0 0', fontSize: 'var(--fs-body)' }}>{v.text}</p>
                <p className="text-dim" style={{ margin: 'var(--space-2) 0 0', fontSize: 'var(--fs-micro)' }}>Source: {v.source || 'none'}</p>
              </li>
            ))}
            {panels.unrecorded.map((u) => (
              <li key={u.source} style={cardStyle(null)}>
                <strong style={{ fontSize: 'var(--fs-label)' }}>Refusals from {u.source}</strong>
                <p style={{ margin: 'var(--space-2) 0 0', fontSize: 'var(--fs-body)' }}>Not recorded: {u.reason}</p>
              </li>
            ))}
          </ul>
        </div>
        <div>
          <h3 style={{ fontSize: 'var(--fs-label)', margin: '0 0 var(--space-6)' }} className="uppercase text-dim">Departments</h3>
          {directory.reason && <p className="text-dim" style={{ fontSize: 'var(--fs-caption)' }}>{directory.reason}</p>}
          <ul aria-label="Departments" style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 'var(--space-4)' }}>
            {directory.all.map((d) => (
              <li key={d.key} style={cardStyle(null)}>
                <strong style={{ fontSize: 'var(--fs-label)' }}>{d.title}</strong>
                <span className="text-dim" style={{ fontSize: 'var(--fs-caption)' }}>
                  {' · '}{d.drawn ? 'drawn as a room' : 'not drawn'}{' · '}{d.implemented} of {d.declared} actions wired
                </span>
              </li>
            ))}
          </ul>
        </div>
      </section>
    </section>
  );
}

function pillStyle(on: boolean): React.CSSProperties {
  return {
    minHeight: 32,
    padding: 'var(--space-2) var(--space-8)',
    borderRadius: 'var(--r-pill)',
    border: `1px solid ${on ? 'var(--accent)' : 'var(--plane-edge, var(--border))'}`,
    background: on ? 'var(--accent-soft)' : 'transparent',
    color: on ? 'var(--accent)' : 'var(--plane-ink, var(--text-strong))',
    fontSize: 'var(--fs-caption)',
    cursor: 'pointer',
  };
}

function Chip({ children }: { children: string }) {
  return (
    <span
      style={{
        padding: 'var(--space-2) var(--space-8)',
        borderRadius: 'var(--r-pill)',
        border: '1px solid var(--accent)',
        color: 'var(--accent)',
        fontSize: 'var(--fs-caption)',
      }}
    >
      {children}
    </span>
  );
}

function cardStyle(v: PanelView | null): React.CSSProperties {
  const ok = v && (v.state === 'live');
  return {
    padding: 'var(--space-8)',
    borderRadius: 'var(--r-md)',
    border: `1px solid ${ok ? 'var(--plane-chamber-edge, var(--border))' : 'var(--border)'}`,
    background: 'var(--plane-chamber, var(--surface))',
  };
}

function PanelColumn({ views }: { views: PanelView[] }) {
  return (
    <div className="hidden md:flex flex-col" style={{ gap: 'var(--space-8)' }}>
      {views.map((v) => (
        <div
          key={v.id}
          style={{
            ...cardStyle(v),
            backdropFilter: 'blur(6px)',
            background: 'color-mix(in srgb, var(--plane-chamber, var(--surface)) 72%, transparent)',
          }}
        >
          <p className="uppercase" style={{ margin: 0, fontSize: 'var(--fs-micro)', letterSpacing: '0.2em', color: 'var(--accent)' }}>{v.title}</p>
          <p style={{ margin: 'var(--space-2) 0 0', fontSize: 'var(--fs-caption)' }}>{v.text}</p>
        </div>
      ))}
    </div>
  );
}
