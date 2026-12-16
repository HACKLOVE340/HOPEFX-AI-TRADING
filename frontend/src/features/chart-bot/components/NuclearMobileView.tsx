/**
 * NuclearMobileView.tsx
 * Mobile-responsive nuclear dashboard — stacked single-column layout.
 * Optimised for screens < 768px: touch-friendly, minimal chrome.
 */

import React, { memo, useState } from 'react';
import { useNuclearStore } from '../store/nuclear-store';
import { useNuclearWS } from '../hooks/useNuclearWS';
import { transportLabel, type FeedState } from '../lib/nuclearProtocol';
import { useStore } from '../../../store';
import { fmtPrice, fmtPctRaw, fmtPnl } from '../../../lib/utils';
import { severityColor, severityInk, actionColor } from '../types/nuclear';
import NuclearCandleChart from './NuclearCandleChart';
import NuclearAlertOverlay from './NuclearAlertOverlay';
import { BarChart3, Lock } from 'lucide-react';
import { onColour } from '../../../lib/tokenColor';

// ─── Mobile gauge strip ───────────────────────────────────────────────────────

const MobileGaugeStrip = memo(() => {
  const nuclear = useNuclearStore((s) => s.nuclear);
  const gauge   = useNuclearStore((s) => s.gauge);
  const severity = nuclear?.severity ?? 0;
  const color    = severityColor(severity);
  const isAlert  = severity >= 7;

  return (
    <div style={{
      ...ms.gaugeStrip,
      borderColor: color,
      background: isAlert ? 'rgb(var(--loss-rgb) / .1)' : 'rgb(var(--gain-rgb) / .04)',
    }}>
      <div style={{ ...ms.severityCircle, background: color, color: severityInk(severity), boxShadow: `0 0 10px ${color}` }}>
        {severity}
      </div>
      <div style={ms.gaugeCenter}>
        <div style={ms.gaugeTrack}>
          <div style={{
            ...ms.gaugeFill,
            width: `${(gauge?.score ?? 0)}%`,
            background: `linear-gradient(90deg, var(--gain), ${color})`,
          }} />
        </div>
        <span style={{ ...ms.gaugeLabel, color }}>
          {gauge?.label ?? 'NORMAL'} · {nuclear?.rl_action_label ?? 'NORMAL'}
        </span>
      </div>
      <div style={{ ...ms.actionBadge, borderColor: actionColor(nuclear?.action ?? 'normal'), color: actionColor(nuclear?.action ?? 'normal') }}>
        {(nuclear?.action ?? 'normal').replace(/_/g, ' ').toUpperCase().slice(0, 6)}
      </div>
    </div>
  );
});

// ─── Mobile price bar ─────────────────────────────────────────────────────────

const MobilePriceBar = memo(() => {
  const price = useNuclearStore((s) => s.price);
  if (!price) return null;
  const chg = price.change_pct ?? 0;
  return (
    <div style={ms.priceBar}>
      <span style={ms.symbol}>XAU/USD</span>
      <span style={ms.price}>{fmtPrice(price.mid)}</span>
      <span style={{ ...ms.change, color: chg >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
        {fmtPctRaw(chg * 100, 3)}
      </span>
    </div>
  );
});

// ─── Mobile explain accordion ─────────────────────────────────────────────────

const MobileExplainAccordion = memo(() => {
  const [open, setOpen] = useState(false);
  const nuclear = useNuclearStore((s) => s.nuclear);
  const risk    = useNuclearStore((s) => s.risk);

  if (!nuclear) return null;

  return (
    <div style={ms.accordion}>
      <button style={ms.accordionBtn} onClick={() => setOpen((o) => !o)}>
        <span style={ms.accordionTitle}>AI EXPLANATION</span>
        <span style={ms.accordionChevron}>{open ? '▲' : '▼'}</span>
      </button>
      {open && (
        <div style={ms.accordionBody}>
          <p style={ms.explainText}>{nuclear.explanation}</p>
          {nuclear.historical_analog && (
            <div style={ms.analogBox}>
              <span style={ms.analogLabel}><BarChart3 size={11} aria-hidden style={{ verticalAlign: '-1px' }} /> HISTORICAL ANALOG</span>
              <p style={ms.analogText}>{nuclear.historical_analog}</p>
            </div>
          )}
          {risk && (
            <div style={ms.riskGrid}>
              <MobileRiskCell label="CVaR 95%" value={fmtPctRaw(risk.cvar_95 * 100, 2)} />
              <MobileRiskCell label="Exposure" value={fmtPctRaw(risk.exposure * 100, 1)} />
              <MobileRiskCell label="Drawdown" value={fmtPctRaw(risk.drawdown_pct, 2)} />
              <MobileRiskCell label="Daily P&L" value={fmtPnl(risk.daily_pnl)} />
            </div>
          )}
        </div>
      )}
    </div>
  );
});

const MobileRiskCell = memo(({ label, value }: { label: string; value: string }) => (
  <div style={ms.riskCell}>
    <span style={ms.riskLabel}>{label}</span>
    <span style={ms.riskValue}>{value}</span>
  </div>
));

// ─── Mobile signal list ───────────────────────────────────────────────────────

const MobileSignalList = memo(() => {
  const signals = useNuclearStore((s) => s.signals).slice(0, 3);
  if (!signals.length) return null;

  return (
    <div style={ms.signalList}>
      <div style={ms.sectionTitle}>SIGNALS</div>
      {signals.map((sig) => (
        <div key={sig.id} style={ms.signalRow}>
          <span style={{
            ...ms.signalDir,
            color: sig.direction === 'long' ? 'var(--gain)' : sig.direction === 'short' ? 'var(--loss)' : 'var(--text-muted)',
          }}>
            {sig.direction.toUpperCase()}
          </span>
          <span style={ms.signalModel}>{sig.model}</span>
          <span style={ms.signalConf}>{(sig.confidence * 100).toFixed(0)}%</span>
          <span style={ms.signalEntry}>{sig.entry.toFixed(2)}</span>
        </div>
      ))}
    </div>
  );
});

// ─── Main mobile view ─────────────────────────────────────────────────────────

const NuclearMobileView = memo(() => {
  const isAuth = useStore((s) => s.token !== null);
  const { status } = useNuclearWS(isAuth);
  const protectedView = useNuclearStore((s) => s.protectedView);
  const price         = useNuclearStore((s) => s.price);
  const feedReceived  = useNuclearStore((s) => s.feedReceived);
  const feedApplied   = useNuclearStore((s) => s.feedApplied);
  const feedDropped   = useNuclearStore((s) => s.feedDropped);
  const feedLastAt    = useNuclearStore((s) => s.feedLastAt);
  const feedDiagnosis = useNuclearStore((s) => s.feedLastDiagnosis);
  const bars1mCount   = useNuclearStore((s) => s.bars1m.length);
  const bars5mCount   = useNuclearStore((s) => s.bars5m.length);
  const bars1hCount   = useNuclearStore((s) => s.bars1h.length);
  const connectedSince = useNuclearStore((s) => s.feedConnectedSince);

  // Same rule as the desktop bar: a live socket is not a reading (lib/nuclearProtocol.ts).
  const feed: FeedState = {
    wsStatus: status,
    received: feedReceived,
    applied: feedApplied,
    dropped: feedDropped,
    lastDiagnosis: feedDiagnosis,
    chartReady: price !== null || bars1mCount + bars5mCount + bars1hCount > 0,
    connectedSince,
    lastMessageAt: feedLastAt,
    now: Date.now(),
  };
  const transport = transportLabel(feed);

  return (
    <div style={ms.root}>
      <NuclearAlertOverlay />

      {/* Status dot */}
      <div style={ms.statusBar}>
        <span style={{
          ...ms.statusDot,
          background: transport.tone === 'live' ? 'var(--gain)' : transport.tone === 'down' ? 'var(--loss)' : 'var(--warn)',
        }} />
        <span style={ms.statusText}>{transport.label}</span>
        <span style={ms.statusNote}>HOPEFX Nuclear · Paper</span>
      </div>

      {protectedView && (
        <div style={ms.protectedBar}>
          <Lock size={12} aria-hidden style={{ verticalAlign: '-1px' }} /> PROTECTED VIEW — Trading halted
        </div>
      )}

      <MobileGaugeStrip />
      <MobilePriceBar />

      {/* Chart — fixed height on mobile */}
      <div style={ms.chartWrap}>
        <NuclearCandleChart />
      </div>

      <MobileExplainAccordion />
      <MobileSignalList />
    </div>
  );
});

export default NuclearMobileView;

// ─── Styles ───────────────────────────────────────────────────────────────────

const ms: Record<string, React.CSSProperties> = {
  root: {
    display: 'flex', flexDirection: 'column',
    height: '100%', width: '100%',
    background: 'var(--sunken)', color: 'var(--text-strong)',
    fontFamily: 'monospace, system-ui', overflow: 'hidden',
  },
  statusBar: {
    display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
    padding: '4px 12px', background: 'var(--sunken)',
    borderBottom: '1px solid var(--bg)', flexShrink: 0,
  },
  statusDot: { width: 6, height: 6, borderRadius: '50%' },
  statusText: { fontSize: 'var(--fs-micro)', fontWeight: 700, letterSpacing: 1 },
  statusNote: { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginLeft: 'auto' },
  protectedBar: {
    padding: '6px 12px', background: 'rgb(var(--loss-rgb) / .15)',
    borderBottom: '1px solid var(--loss)',
    fontSize: 'var(--fs-label)', color: 'var(--loss)', fontWeight: 700, flexShrink: 0,
  },
  gaugeStrip: {
    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
    padding: '8px 12px', borderBottom: '2px solid',
    flexShrink: 0, transition: 'all 0.4s ease',
  },
  severityCircle: {
    width: 36, height: 36, borderRadius: '50%',
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    fontSize: 'var(--fs-value)', fontWeight: 900, flexShrink: 0,
  },
  gaugeCenter: { flex: 1, display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' },
  gaugeTrack: { height: 4, background: 'var(--raised)', borderRadius: 2, overflow: 'hidden' },
  gaugeFill: { height: '100%', borderRadius: 2, transition: 'width 0.6s ease' },
  gaugeLabel: { fontSize: 'var(--fs-micro)', fontWeight: 700, letterSpacing: 1 },
  actionBadge: {
    fontSize: 'var(--fs-micro)', fontWeight: 800, padding: '3px 6px',
    border: '1px solid', borderRadius: 3, flexShrink: 0,
  },
  priceBar: {
    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
    padding: '8px 12px', borderBottom: '1px solid var(--bg)', flexShrink: 0,
  },
  symbol: { fontSize: 'var(--fs-body)', fontWeight: 800, color: 'var(--warn)' },
  price:  { fontSize: 'var(--fs-head)', fontWeight: 900, color: 'var(--text-strong)', flex: 1 },
  change: { fontSize: 'var(--fs-body)', fontWeight: 700 },
  chartWrap: { height: 280, flexShrink: 0, position: 'relative' },
  accordion: {
    borderBottom: '1px solid var(--bg)', flexShrink: 0,
  },
  accordionBtn: {
    width: '100%', display: 'flex', justifyContent: 'space-between',
    alignItems: 'center', padding: '10px 12px',
    background: 'transparent', border: 'none', color: 'var(--text-dim)',
    cursor: 'pointer', fontSize: 'var(--fs-label)', fontWeight: 700, letterSpacing: 1.5,
  },
  accordionTitle: { letterSpacing: 2 },
  accordionChevron: { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' },
  accordionBody: { padding: '0 12px 12px', display: 'flex', flexDirection: 'column', gap: 'var(--space-10)' },
  explainText: { fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.7, margin: 0 },
  analogBox: {
    background: 'rgb(var(--warn-rgb) / 0.06)', border: '1px solid rgb(var(--warn-rgb) / 0.2)',
    borderRadius: 6, padding: '8px 10px',
  },
  analogLabel: { fontSize: 'var(--fs-micro)', color: 'var(--warn)', letterSpacing: 2, fontWeight: 700, display: 'block', marginBottom: 'var(--space-4)' },
  analogText: { fontSize: 'var(--fs-label)', color: 'var(--text-dim)', lineHeight: 1.6, margin: 0 },
  riskGrid: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-8)' },
  riskCell: { display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' },
  riskLabel: { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', letterSpacing: 1 },
  riskValue: { fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', fontFamily: 'monospace' },
  signalList: { padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' },
  sectionTitle: { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', letterSpacing: 2, fontWeight: 700, marginBottom: 'var(--space-4)' },
  signalRow: {
    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
    padding: '6px 0', borderBottom: '1px solid var(--bg)',
  },
  signalDir:   { fontSize: 'var(--fs-label)', fontWeight: 800, width: 40 },
  signalModel: { fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', flex: 1 },
  signalConf:  { fontSize: 'var(--fs-label)', fontFamily: 'monospace', color: 'var(--text-dim)' },
  signalEntry: { fontSize: 'var(--fs-label)', fontFamily: 'monospace', color: 'var(--text-strong)' },
};
