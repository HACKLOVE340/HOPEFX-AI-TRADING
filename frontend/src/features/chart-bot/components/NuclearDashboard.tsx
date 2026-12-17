/**
 * NuclearDashboard.tsx
 * Master nuclear-grade trading dashboard layout.
 *
 * Layout:
 *   ┌─────────────────────────────────────────────────────┐
 *   │  NuclearGeopoliticalBanner (top, full-width)        │
 *   ├──────────────────────────────────┬──────────────────┤
 *   │  NuclearCandleChart (main)       │ NuclearExplain   │
 *   │  (flex-1, live OHLCV + overlays) │ Panel (sidebar)  │
 *   ├──────────────────────────────────┴──────────────────┤
 *   │  NuclearEquityPanel (bottom, full-width)            │
 *   └─────────────────────────────────────────────────────┘
 *
 * Overlays (z-index above chart):
 *   - NuclearAlertOverlay (fixed, severity ≥ 7)
 *
 * Data flow:
 *   useNuclearWS() → /ws/nuclear → useNuclearStore → all components
 */

import React, { memo, useEffect, useCallback, useState } from 'react';
import { useNuclearWS } from '../hooks/useNuclearWS';
import { feedLine, transportLabel, type FeedState } from '../lib/nuclearProtocol';
import { useNuclearStore } from '../store/nuclear-store';
import NuclearGeopoliticalBanner from './NuclearGeopoliticalBanner';
import NuclearCandleChart        from './NuclearCandleChart';
import NuclearExplainPanel       from './NuclearExplainPanel';
import NuclearEquityPanel        from './NuclearEquityPanel';
import NuclearAlertOverlay       from './NuclearAlertOverlay';
import NuclearMobileView         from './NuclearMobileView';
import GeopoliticalPanel         from './GeopoliticalPanel';
import { useStore }              from '../../../store';
import { Brain, Lock } from 'lucide-react';

// ─── Responsive breakpoint hook ───────────────────────────────────────────────

function useIsMobile(breakpoint = 768): boolean {
  const [isMobile, setIsMobile] = useState(() => window.innerWidth < breakpoint);
  useEffect(() => {
    const handler = () => setIsMobile(window.innerWidth < breakpoint);
    window.addEventListener('resize', handler, { passive: true });
    return () => window.removeEventListener('resize', handler);
  }, [breakpoint]);
  return isMobile;
}

// ─── CSS injection ────────────────────────────────────────────────────────────

function injectDashboardCSS() {
  const id = 'nuclear-dashboard-css';
  if (document.getElementById(id)) return;
  const style = document.createElement('style');
  style.id = id;
  style.textContent = `
    @keyframes nuclearGlow {
      0%, 100% { box-shadow: 0 0 0 0 transparent; }
      50%       { box-shadow: 0 0 20px 4px rgb(var(--loss-rgb) / .3); }
    }
    @keyframes statusPulse {
      0%, 100% { opacity: 1; }
      50%       { opacity: 0.5; }
    }
    .nuclear-glow { animation: nuclearGlow 1.5s ease-in-out infinite; }
    .status-pulse { animation: statusPulse 2s ease-in-out infinite; }
  `;
  document.head.appendChild(style);
}

// ─── WS status bar ────────────────────────────────────────────────────────────

const TONE_COLOR: Record<'live' | 'idle' | 'down' | 'warn', string> = {
  live: 'var(--gain)',
  idle: 'var(--warn)',
  warn: 'var(--warn)',
  down: 'var(--bear)',
};

/**
 * The transport bar.
 *
 * It used to say `LIVE` whenever the socket was up — which it was, while every message was being thrown
 * away and the chart stayed empty. The label now comes from `transportLabel`, which will not say LIVE until
 * something has actually arrived to show, and the line underneath says which of the two is missing.
 */
const WsStatusBar = memo(
  ({ feed }: { feed: FeedState }) => {
    const { label, tone } = transportLabel(feed);
    const color = TONE_COLOR[tone];
    const line = feedLine(feed);

    return (
      <div style={s.wsBar}>
        <span
          className={feed.wsStatus === 'connecting' ? 'status-pulse' : ''}
          style={{ ...s.wsDot, background: color, boxShadow: `0 0 6px ${color}` }}
        />
        <span style={{ ...s.wsLabel, color }}>NUCLEAR WS: {label}</span>
        <span style={s.wsNote}>XAU/USD · OANDA · Paper Mode</span>
        {line && (
          <span role="status" style={{ ...s.wsNote, color: tone === 'live' ? 'var(--text-dim)' : 'var(--warn)' }}>
            {line}
          </span>
        )}
      </div>
    );
  },
);

// ─── Protected view banner ────────────────────────────────────────────────────

const ProtectedViewBanner = memo(() => (
  <div className="nuclear-glow" style={s.protectedBanner}>
    <Lock size={16} aria-hidden style={s.protectedIcon} />
    <span style={s.protectedText}>
      PROTECTED VIEW — Nuclear mode active. All trading halted. Awaiting manual resume.
    </span>
  </div>
));

// ─── Main dashboard ───────────────────────────────────────────────────────────

const NuclearDashboard = memo(() => {
  const isAuth  = useStore((s) => s.token !== null);
  const isMobile = useIsMobile();

  // Connect to /ws/nuclear — must be called unconditionally (Rules of Hooks)
  const { status, lastAlert } = useNuclearWS(isAuth);

  // All store reads must be unconditional — called before any early return
  const protectedView       = useNuclearStore((s) => s.protectedView);
  const price               = useNuclearStore((s) => s.price);
  const feedReceived        = useNuclearStore((s) => s.feedReceived);
  const feedApplied         = useNuclearStore((s) => s.feedApplied);
  const feedDropped         = useNuclearStore((s) => s.feedDropped);
  const feedLastDiagnosis   = useNuclearStore((s) => s.feedLastDiagnosis);
  const feedConnectedSince  = useNuclearStore((s) => s.feedConnectedSince);
  const feedLastAt          = useNuclearStore((s) => s.feedLastAt);
  // Bars arrive through `setChartState`; reading a length from the store is a primitive, so this can never
  // re-render in a loop (the object-returning selector that broke this page is documented in `lib/timeframeState`).
  const bars1mCount         = useNuclearStore((s) => s.bars1m.length);
  const bars5mCount         = useNuclearStore((s) => s.bars5m.length);
  const bars1hCount         = useNuclearStore((s) => s.bars1h.length);
  const showExplainPanel    = useNuclearStore((s) => s.showExplainPanel);
  const setShowExplainPanel = useNuclearStore((s) => s.setShowExplainPanel);
  const setNuclearAlert     = useNuclearStore((s) => s.setNuclearAlert);

  // The feed's own account of itself: transport, what arrived, and whether anything can be drawn yet.
  const feed: FeedState = {
    wsStatus: status,
    received: feedReceived,
    applied: feedApplied,
    dropped: feedDropped,
    lastDiagnosis: feedLastDiagnosis,
    chartReady: price !== null || bars1mCount + bars5mCount + bars1hCount > 0,
    connectedSince: feedConnectedSince,
    lastMessageAt: feedLastAt,
    now: Date.now(),
  };

  useEffect(() => { injectDashboardCSS(); }, []);

  // Sync lastAlert from hook into store
  useEffect(() => {
    if (lastAlert) setNuclearAlert(lastAlert);
  }, [lastAlert, setNuclearAlert]);

  const handleExplainToggle = useCallback(() => {
    setShowExplainPanel(!showExplainPanel);
  }, [showExplainPanel, setShowExplainPanel]);

  if (isMobile) return <NuclearMobileView />;

  return (
    <div data-surface="ai" style={s.root}>
      {/* Nuclear alert overlay (fixed, above everything) */}
      <NuclearAlertOverlay />

      {/* Protected view banner */}
      {protectedView && <ProtectedViewBanner />}

      {/* WS status bar */}
      <WsStatusBar feed={feed} />

      {/* Geopolitical risk banner */}
      <NuclearGeopoliticalBanner onClickExplain={handleExplainToggle} />

      {/* Explain panel toggle — always visible */}
      <div style={{
        display: 'flex', justifyContent: 'flex-end',
        padding: '4px 12px', borderBottom: '1px solid var(--surface)',
        background: 'var(--sunken)', gap: 'var(--space-8)',
      }}>
        <button
          onClick={handleExplainToggle}
          style={{
            padding: '4px 12px', borderRadius: 4,
            background: showExplainPanel ? 'rgb(var(--ai-model-rgb) / 0.15)' : 'var(--surface-hover)',
            border: `1px solid ${showExplainPanel ? 'var(--accent)' : 'var(--raised)'}`,
            color: showExplainPanel ? 'var(--ai-model)' : 'var(--text-muted)',
            fontSize: 'var(--fs-label)', cursor: 'pointer', fontFamily: 'monospace',
            display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
          }}
        >
          <Brain size="1em" aria-hidden style={{ verticalAlign: '-2px' }} /> AI Explain Panel {showExplainPanel ? '◀ Hide' : '▶ Show'}
        </button>
      </div>

      {/* Main content area */}
      <div style={s.contentArea}>
        {/* Chart + sidebar row */}
        <div style={s.chartRow}>
          <NuclearCandleChart />
          {showExplainPanel && <NuclearExplainPanel />}
          {/* Geopolitical intelligence sidebar — always visible on desktop */}
          <div style={s.geoSidebar}>
            <GeopoliticalPanel />
          </div>
        </div>

        {/* Equity curve bottom panel */}
        <NuclearEquityPanel />
      </div>
    </div>
  );
});

export default NuclearDashboard;

// ─── Styles ───────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  root: {
    display: 'flex', flexDirection: 'column',
    height: '100%', width: '100%',
    background: 'var(--sunken)',
    color: 'var(--text-strong)',
    fontFamily: 'monospace, system-ui, sans-serif',
    overflow: 'hidden',
    position: 'relative',
  },
  wsBar: {
    display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
    padding: '4px 16px',
    background: 'var(--sunken)',
    borderBottom: '1px solid var(--bg)',
    flexShrink: 0,
  },
  wsDot: {
    width: 6, height: 6, borderRadius: '50%', flexShrink: 0,
    transition: 'background 0.3s ease',
  },
  wsLabel: {
    fontSize: 'var(--fs-micro)', fontWeight: 700, letterSpacing: 1.5,
    transition: 'color 0.3s ease',
  },
  wsNote: {
    fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginLeft: 'auto',
  },
  protectedBanner: {
    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
    padding: '8px 20px',
    background: 'rgb(var(--loss-rgb) / .15)',
    borderBottom: '2px solid var(--loss)',
    flexShrink: 0,
  },
  protectedIcon: { fontSize: 'var(--fs-value)'},
  protectedText: {
    fontSize: 'var(--fs-body)', color: 'var(--loss)', fontWeight: 700, letterSpacing: 0.5,
  },
  contentArea: {
    flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0,
  },
  chartRow: {
    flex: 1, display: 'flex', minHeight: 0,
  },
  geoSidebar: {
    width: 260,
    flexShrink: 0,
    overflowY: 'auto',
    borderLeft: '1px solid var(--raised)',
    background: 'var(--solid)',
  },
};
