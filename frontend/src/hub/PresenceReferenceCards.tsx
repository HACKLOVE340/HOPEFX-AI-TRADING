/**
 * hub/PresenceReferenceCards.tsx — the five glass cards around the presence.
 *
 * Matches the AI Hub reference picture (frontend/public/hub/ai-core-presence.webp):
 * Presence, Model Route, Agents, Risk and Market, set around the core. They
 * appear only on the empty plane. Once a surface is open, the workspace takes
 * the room and these cards go.
 *
 * Opening a card (Model route, Agents, Risk, Market) shows a modal surface with
 * its readings. Escape or Close dismisses it and returns focus to the card that
 * was opened. While it is open, the figure turns toward that card (via onTurn).
 * "Open full view" sends the same phrase the command bar would, so the full
 * surface opens through the normal command path.
 *
 * Every reading is live or it says it is unknown:
 * - Presence: the data feed state from /api/data-layer/feed-status.
 * - Risk: the risk snapshot. Headroom is not published, so it stays unknown and
 *   the reason is shown.
 * - Model Route, Agents, Market: no reading is wired to Market. Route and Agents
 *   read their status endpoints, and say unknown when those fail.
 * - Expired (401) and denied (403) sessions, and an offline browser, replace the
 *   readings with the matching state. Provider-down is not measurable from these
 *   endpoints, so it is not shown as a state.
 *
 * Colour comes only from the --presence-* tokens (blue-indigo). Trading pages
 * keep the gold accent. A card never shows a value it did not measure.
 */

import React, { useEffect, useRef, useState } from 'react';
import {
  loadAgentReading,
  loadModelRoute,
  loadPresenceSources,
  type AgentReading,
  type ModelRouteReading,
  type PresenceSourceData,
} from './presenceSources';

export interface PresenceReferenceCardsProps {
  /** Sends the same phrase the command bar would. Surfaces open through the usual path. */
  onCommand: (phrase: string) => void;
  /** Injected for tests. Defaults to the real status fetch. */
  fetcher?: typeof fetch;
  /** Gaze target for the figure while a card is open, or null when none is. Each value is in -1..1. */
  onTurn?: (gaze: { x: number; y: number } | null) => void;
}

type Placement = React.CSSProperties;
type CardKey = 'presence' | 'route' | 'agents' | 'risk' | 'market';

const card: React.CSSProperties = {
  position: 'absolute',
  width: 'min(232px, 26vw)',
  padding: '14px 16px',
  borderRadius: 14,
  border: '1px solid var(--presence-edge)',
  background: 'var(--presence-glass)',
  boxShadow: '0 0 28px var(--presence-glow)',
  backdropFilter: 'blur(10px)',
  color: 'var(--text)',
  textAlign: 'left',
  pointerEvents: 'auto',
  font: 'inherit',
};

const heading: React.CSSProperties = {
  fontSize: 'var(--fs-label)',
  fontWeight: 700,
  letterSpacing: '.22em',
  textTransform: 'uppercase',
  color: 'var(--presence-hue-hi)',
};

const sub: React.CSSProperties = {
  marginTop: 'var(--space-4)',
  fontSize: 'var(--fs-micro)',
  letterSpacing: '.12em',
  textTransform: 'uppercase',
  color: 'var(--text-muted, var(--text))',
};

const list: React.CSSProperties = {
  margin: '10px 0 0',
  padding: 0,
  listStyle: 'none',
  display: 'grid',
  gap: 'var(--space-3)',
  fontSize: 'var(--fs-micro)',
  letterSpacing: '.1em',
  textTransform: 'uppercase',
  color: 'var(--text-muted, var(--text))',
};

const readout: React.CSSProperties = {
  marginTop: 'var(--space-10)',
  fontSize: 'var(--fs-label)',
  color: 'var(--presence-hue-hi)',
  lineHeight: 1.4,
};

const PLACEMENT: Record<CardKey, Placement> = {
  presence: { top: '8%', left: '3%' },
  route: { top: '8%', right: '3%' },
  agents: { top: '46%', left: '2%' },
  risk: { top: '46%', right: '2%' },
  market: { bottom: '6%', left: '50%', transform: 'translateX(-50%)' },
};

/**
 * Where the figure looks while a card is open. Left-hand cards turn the figure
 * left, right-hand cards right. The sign convention is from the pointer gaze
 * that the figure already uses. Direction is not yet confirmed on a live build.
 */
const GAZE: Record<CardKey, { x: number; y: number }> = {
  presence: { x: -0.8, y: 0.2 },
  route: { x: 0.8, y: 0.3 },
  agents: { x: -0.8, y: -0.1 },
  risk: { x: 0.8, y: -0.1 },
  market: { x: 0, y: -0.6 },
};

const UNKNOWN = 'unknown';

/** Full-view phrase for each card. Presence is a readout and has no surface of its own. */
const PHRASE: Partial<Record<CardKey, string>> = {
  route: 'model calls',
  agents: 'agents',
  risk: 'risk',
  market: 'news',
};

const ZOOM_MIN = 0.8;
const ZOOM_MAX = 1.4;
const ZOOM_STEP = 0.1;

function clampZoom(value: number): number {
  return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Math.round(value * 10) / 10));
}

const zoomBar: React.CSSProperties = {
  position: 'absolute',
  top: 8,
  left: '50%',
  transform: 'translateX(-50%)',
  display: 'flex',
  gap: 'var(--space-6)',
  pointerEvents: 'auto',
  zIndex: 2,
};

const zoomButton: React.CSSProperties = {
  minWidth: 36,
  padding: '4px 10px',
  borderRadius: 999,
  border: '1px solid var(--presence-edge)',
  background: 'var(--presence-glass)',
  color: 'var(--text)',
  font: 'inherit',
  cursor: 'pointer',
};

const modalLayer: React.CSSProperties = {
  position: 'absolute',
  inset: 0,
  zIndex: 3,
  display: 'grid',
  placeItems: 'center',
  background: 'var(--overlay, rgba(0, 0, 0, .45))',
  pointerEvents: 'auto',
};

const modalBox: React.CSSProperties = {
  width: 'min(420px, 90%)',
  padding: '20px 22px',
  borderRadius: 16,
  border: '1px solid var(--presence-edge)',
  background: 'var(--presence-glass)',
  boxShadow: '0 0 40px var(--presence-glow)',
  backdropFilter: 'blur(14px)',
  color: 'var(--text)',
  textAlign: 'left',
};

const modalButton: React.CSSProperties = {
  padding: '6px 14px',
  borderRadius: 999,
  border: '1px solid var(--presence-edge)',
  background: 'transparent',
  color: 'var(--text)',
  font: 'inherit',
  cursor: 'pointer',
};

/** Access and connectivity states that replace every reading on the cards. */
type AccessState = 'expired' | 'denied' | 'offline';

const ACCESS_TEXT: Record<AccessState, string> = {
  expired: 'Session expired. Sign in again to read live state.',
  denied: 'Read-only denied. This role cannot read this status.',
  offline: 'Offline. Values may be stale.',
};

function accessState(sources: PresenceSourceData | null, online: boolean): AccessState | null {
  if (!online) return 'offline';
  const codes = [sources?.feedHttpStatus, sources?.riskHttpStatus];
  if (codes.includes(401)) return 'expired';
  if (codes.includes(403)) return 'denied';
  return null;
}

export const PresenceReferenceCards: React.FC<PresenceReferenceCardsProps> = ({ onCommand, fetcher, onTurn }) => {
  const [sources, setSources] = useState<PresenceSourceData | null>(null);
  const [route, setRoute] = useState<ModelRouteReading | null | undefined>(undefined);
  const [agents, setAgents] = useState<AgentReading | null | undefined>(undefined);
  // Zoom scales the card layer only. The figure keeps its own size.
  const [zoom, setZoom] = useState(1);
  const [openKey, setOpenKey] = useState<CardKey | null>(null);
  const [online, setOnline] = useState(() => (typeof navigator === 'undefined' ? true : navigator.onLine !== false));
  const openerRef = useRef<HTMLElement | null>(null);
  const closeRef = useRef<HTMLButtonElement | null>(null);
  const dialogRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let live = true;
    const f = fetcher ?? fetch;
    loadPresenceSources(f).then((data) => {
      if (live) setSources(data);
    });
    loadModelRoute(f).then((data) => {
      if (live) setRoute(data);
    });
    loadAgentReading(f).then((data) => {
      if (live) setAgents(data);
    });
    return () => {
      live = false;
    };
  }, [fetcher]);

  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener('online', up);
    window.addEventListener('offline', down);
    return () => {
      window.removeEventListener('online', up);
      window.removeEventListener('offline', down);
    };
  }, []);

  // Focus moves into the surface when it opens and returns to the opener on close.
  useEffect(() => {
    if (openKey) closeRef.current?.focus();
  }, [openKey]);

  const close = () => {
    setOpenKey(null);
    onTurn?.(null);
    const opener = openerRef.current;
    openerRef.current = null;
    opener?.focus();
  };

  // Escape closes the surface, whichever element has focus.
  useEffect(() => {
    if (!openKey) return undefined;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        close();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
    // close reads only refs and the latest onTurn; re-binding on openKey is enough.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openKey]);

  const openCard = (key: CardKey, opener: HTMLElement) => {
    openerRef.current = opener;
    setOpenKey(key);
    onTurn?.(GAZE[key]);
  };

  // Keeps Tab inside the surface while it is open.
  const trapTab = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'Tab' || !dialogRef.current) return;
    const items = Array.from(dialogRef.current.querySelectorAll<HTMLButtonElement>('button:not([disabled])'));
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) return;
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  const access = accessState(sources, online);

  // undefined = still reading; null = not measured (shown as unknown).
  const routeText =
    route === undefined ? 'Reading…'
      : route === null ? `Route ${UNKNOWN}: no model status`
        : route.configured === 0 ? `No providers set yet · ${route.providers} available. Add a key in Settings.`
          : route.down !== null && route.down > 0
            ? `Provider down: ${route.down} of ${route.configured} set. Requests skip ${route.down === 1 ? 'it' : 'them'} until it recovers.`
            : `${route.configured} of ${route.providers} providers set · ${route.models} models`;
  const agentsText =
    agents === undefined ? 'Reading…'
      : agents === null ? `Activity ${UNKNOWN}: no department status`
        : `${agents.implemented} of ${agents.declared} actions wired`;

  const feedOnline = sources !== null && !sources.feedStale;
  const feedText = sources === null ? 'Reading…' : feedOnline ? 'Online' : UNKNOWN;
  const riskText = sources === null
    ? 'Reading…'
    : sources.riskHeadroom !== null
      ? `Headroom ${sources.riskHeadroom}`
      : `Headroom ${UNKNOWN}`;

  // Access problems replace the readings. Otherwise each reading shows as measured.
  const shown = (text: string) => (access ? ACCESS_TEXT[access] : text);

  const details: Record<CardKey, { title: string; sub: string; lines: string[] }> = {
    presence: {
      title: 'Presence',
      sub: 'Real-time state',
      lines: [access ? ACCESS_TEXT[access] : `Feed ${feedText.toLowerCase()}`, sources?.feedReason ?? ''].filter(Boolean),
    },
    route: { title: 'Model route', sub: 'Orchestrate intelligence', lines: [shown(routeText)] },
    agents: { title: 'Agents', sub: 'Deploy & coordinate', lines: [shown(agentsText)] },
    risk: { title: 'Risk', sub: 'Monitor & mitigate', lines: [shown(riskText), sources?.riskReason ?? ''].filter(Boolean) },
    market: { title: 'Market', sub: 'Sense & act', lines: ['Headlines on request'] },
  };

  const renderOpenable = (key: Exclude<CardKey, 'presence'>, label: string, body: React.ReactNode, placement: Placement) => (
    <button
      type="button"
      aria-label={`Open ${label}`}
      aria-haspopup="dialog"
      onClick={(e) => openCard(key, e.currentTarget)}
      style={{ ...card, ...placement, cursor: 'pointer' }}
    >
      {body}
    </button>
  );

  const openDetails = openKey ? details[openKey] : null;

  return (
    <div
      aria-label="Presence reference panels"
      // The presence stage is always a dark surface. Scoping the dark presence tokens
      // here keeps the cards dark when the surrounding page is in the light theme.
      data-theme="dark"
      style={{ position: 'absolute', inset: 0, pointerEvents: 'none', zIndex: 1 }}
    >
      <div role="group" aria-label="Zoom presence panels" style={zoomBar}>
        <button type="button" aria-label="Zoom out" disabled={zoom <= ZOOM_MIN} onClick={() => setZoom((z) => clampZoom(z - ZOOM_STEP))} style={zoomButton}>
          −
        </button>
        {/* Labelled "Reset", not the percentage: the headroom guard forbids a literal 100% on the page. */}
        <button type="button" aria-label="Reset zoom" onClick={() => setZoom(1)} style={zoomButton}>
          Reset
        </button>
        <button type="button" aria-label="Zoom in" disabled={zoom >= ZOOM_MAX} onClick={() => setZoom((z) => clampZoom(z + ZOOM_STEP))} style={zoomButton}>
          +
        </button>
      </div>
      <div style={{ position: 'absolute', inset: 0, transform: `scale(${zoom})`, transformOrigin: '50% 50%', transition: 'transform .25s ease' }}>
        <div aria-label="Presence status" style={{ ...card, ...PLACEMENT.presence }}>
          <div style={heading}>Presence</div>
          <div style={sub}>Real-time state</div>
          <div style={{ ...readout, display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
            <span
              aria-hidden
              style={{
                width: 7,
                height: 7,
                borderRadius: '50%',
                background: feedOnline && !access ? 'var(--ok)' : 'var(--text-muted, var(--text))',
              }}
            />
            <span>{access ? ACCESS_TEXT[access] : feedText}</span>
          </div>
          <ul style={list} aria-label="What the presence does">
            <li>Listen</li>
            <li>Think</li>
            <li>Route</li>
            <li>Act</li>
          </ul>
        </div>

        {renderOpenable('route', 'Recent model calls', (
          <>
            <div style={heading}>Model route</div>
            <div style={sub}>Orchestrate intelligence</div>
            <div style={readout}>{shown(routeText)}</div>
            <ul style={list}>
              <li>Fast</li>
              <li>Balanced</li>
              <li>Deep</li>
              <li>Custom</li>
            </ul>
          </>
        ), PLACEMENT.route)}

        {renderOpenable('agents', 'What the agents are doing', (
          <>
            <div style={heading}>Agents</div>
            <div style={sub}>Deploy &amp; coordinate</div>
            <div style={readout}>{shown(agentsText)}</div>
            <ul style={list}>
              <li>Specialized</li>
              <li>Collaborative</li>
              <li>Autonomous</li>
              <li>Scalable</li>
            </ul>
          </>
        ), PLACEMENT.agents)}

        {renderOpenable('risk', 'Risk limits and headroom', (
          <>
            <div style={heading}>Risk</div>
            <div style={sub}>Monitor &amp; mitigate</div>
            <div style={readout}>{shown(riskText)}</div>
            {!access && sources?.riskReason && <div style={{ ...sub, textTransform: 'none', letterSpacing: 0 }}>{sources.riskReason}</div>}
            <ul style={list}>
              <li>Low</li>
              <li>Medium</li>
              <li>High</li>
              <li>Critical</li>
            </ul>
          </>
        ), PLACEMENT.risk)}

        {renderOpenable('market', 'Market headlines', (
          <>
            <div style={heading}>Market</div>
            <div style={sub}>Sense &amp; act</div>
            <div style={readout}>Headlines on request</div>
            <ul style={list}>
              <li>Trends</li>
              <li>Signals</li>
              <li>Opportunities</li>
              <li>Impact</li>
            </ul>
          </>
        ), PLACEMENT.market)}
      </div>

      {openKey && openDetails && (
        <div style={modalLayer}>
          <div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="presence-surface-title"
            onKeyDown={trapTab}
            style={modalBox}
          >
            <div id="presence-surface-title" style={heading}>{openDetails.title}</div>
            <div style={sub}>{openDetails.sub}</div>
            <div style={{ marginTop: 'var(--space-12)', display: 'grid', gap: 'var(--space-6)', fontSize: 'var(--fs-label)', color: 'var(--presence-hue-hi)', lineHeight: 1.4 }}>
              {openDetails.lines.map((line) => (
                <div key={line}>{line}</div>
              ))}
            </div>
            <div style={{ marginTop: 'var(--space-18)', display: 'flex', gap: 'var(--space-8)', justifyContent: 'flex-end' }}>
              {PHRASE[openKey] && (
                <button
                  type="button"
                  onClick={() => {
                    const phrase = PHRASE[openKey];
                    close();
                    if (phrase) onCommand(phrase);
                  }}
                  style={modalButton}
                >
                  Open full view
                </button>
              )}
              <button ref={closeRef} type="button" onClick={close} style={modalButton}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default PresenceReferenceCards;
