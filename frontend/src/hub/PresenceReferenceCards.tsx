/**
 * hub/PresenceReferenceCards.tsx — the five glass cards around the presence.
 *
 * Matches the AI Hub reference picture (frontend/public/hub/ai-core-presence.webp):
 * Presence, Model Route, Agents, Risk and Market, set around the core. They
 * appear only on the empty plane. Once a surface is open, the workspace takes
 * the room and these cards go.
 *
 * Every reading is live or it says it is unknown:
 * - Presence: the data feed state from /api/data-layer/feed-status.
 * - Risk: the risk snapshot. Headroom is not published, so it stays unknown and
 *   the reason is shown.
 * - Model Route, Agents, Market: no reading is wired to these cards. They show
 *   "unknown" and open their surface through the same command path as typing.
 *
 * Colour comes only from the --presence-* tokens (blue-indigo). Trading pages
 * keep the gold accent. A card never shows a value it did not measure.
 */

import React, { useEffect, useState } from 'react';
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
}

type Placement = React.CSSProperties;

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
  marginTop: 4,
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
  gap: 3,
  fontSize: 'var(--fs-micro)',
  letterSpacing: '.1em',
  textTransform: 'uppercase',
  color: 'var(--text-muted, var(--text))',
};

const readout: React.CSSProperties = {
  marginTop: 10,
  fontSize: 'var(--fs-label)',
  color: 'var(--presence-hue-hi)',
  lineHeight: 1.4,
};

const PLACEMENT: Record<'presence' | 'route' | 'agents' | 'risk' | 'market', Placement> = {
  presence: { top: '8%', left: '3%' },
  route: { top: '8%', right: '3%' },
  agents: { top: '46%', left: '2%' },
  risk: { top: '46%', right: '2%' },
  market: { bottom: '6%', left: '50%', transform: 'translateX(-50%)' },
};

const UNKNOWN = 'unknown';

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
  gap: 6,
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

export const PresenceReferenceCards: React.FC<PresenceReferenceCardsProps> = ({ onCommand, fetcher }) => {
  const [sources, setSources] = useState<PresenceSourceData | null>(null);
  const [route, setRoute] = useState<ModelRouteReading | null | undefined>(undefined);
  const [agents, setAgents] = useState<AgentReading | null | undefined>(undefined);
  // Zoom scales the card layer only. The figure keeps its own size.
  const [zoom, setZoom] = useState(1);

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

  // undefined = still reading; null = not measured (shown as unknown).
  const routeText =
    route === undefined ? 'Reading…'
      : route === null ? `Route ${UNKNOWN}: no model status`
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
        <div style={{ ...readout, display: 'flex', alignItems: 'center', gap: 8 }}>
          <span
            aria-hidden
            style={{
              width: 7,
              height: 7,
              borderRadius: '50%',
              background: feedOnline ? 'var(--ok)' : 'var(--text-muted, var(--text))',
            }}
          />
          <span>{feedText}</span>
        </div>
        <ul style={list} aria-label="What the presence does">
          <li>Listen</li>
          <li>Think</li>
          <li>Route</li>
          <li>Act</li>
        </ul>
      </div>

      <button
        type="button"
        aria-label="Open Recent model calls"
        onClick={() => onCommand('model calls')}
        style={{ ...card, ...PLACEMENT.route, cursor: 'pointer' }}
      >
        <div style={heading}>Model route</div>
        <div style={sub}>Orchestrate intelligence</div>
        <div style={readout}>{routeText}</div>
        <ul style={list}>
          <li>Fast</li>
          <li>Balanced</li>
          <li>Deep</li>
          <li>Custom</li>
        </ul>
      </button>

      <button
        type="button"
        aria-label="Open What the agents are doing"
        onClick={() => onCommand('agents')}
        style={{ ...card, ...PLACEMENT.agents, cursor: 'pointer' }}
      >
        <div style={heading}>Agents</div>
        <div style={sub}>Deploy &amp; coordinate</div>
        <div style={readout}>{agentsText}</div>
        <ul style={list}>
          <li>Specialized</li>
          <li>Collaborative</li>
          <li>Autonomous</li>
          <li>Scalable</li>
        </ul>
      </button>

      <button
        type="button"
        aria-label="Open Risk limits and headroom"
        onClick={() => onCommand('risk')}
        style={{ ...card, ...PLACEMENT.risk, cursor: 'pointer' }}
      >
        <div style={heading}>Risk</div>
        <div style={sub}>Monitor &amp; mitigate</div>
        <div style={readout}>{riskText}</div>
        {sources?.riskReason && <div style={{ ...sub, textTransform: 'none', letterSpacing: 0 }}>{sources.riskReason}</div>}
        <ul style={list}>
          <li>Low</li>
          <li>Medium</li>
          <li>High</li>
          <li>Critical</li>
        </ul>
      </button>

      <button
        type="button"
        aria-label="Open Market headlines"
        onClick={() => onCommand('news')}
        style={{ ...card, ...PLACEMENT.market, cursor: 'pointer' }}
      >
        <div style={heading}>Market</div>
        <div style={sub}>Sense &amp; act</div>
        <div style={readout}>Headlines on request</div>
        <ul style={list}>
          <li>Trends</li>
          <li>Signals</li>
          <li>Opportunities</li>
          <li>Impact</li>
        </ul>
      </button>
      </div>
    </div>
  );
};

export default PresenceReferenceCards;
