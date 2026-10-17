/**
 * Overview — the console's first screen.
 *
 * Every figure is a measurement from a named source or an honest absence; the
 * required-controls panel prints the platform's measured state annotated with
 * the operator's own local requirement selections.
 *
 * A required control is now a row you can open: the value is what was measured,
 * and the detail behind it names the endpoint the measurement came from, how the
 * state is derived, and what the operator does when it is not green. A status an
 * operator cannot interrogate is the shape the 2026-10-09 audit complained about.
 */
import React from 'react';
import { RiskTransparencyStrip } from '../../../components/intelligence/RiskTransparencyStrip';
import SourceMesh from '../../../components/intelligence/SourceMesh';
import { MlSafetyStrip } from '../../../components/intelligence/MlSafetyStrip';
import { SignalIntelligenceCard } from '../../../components/intelligence/SignalIntelligenceCard';
import { EmptyState } from '../../../components/EmptyState';
import { SlidersHorizontal } from 'lucide-react';
import {
  DetailPanel, DetailRow, Metric, StatusBadge, label, panel, tone, fmt, isoAge, ageSeconds, SessionChart, useSelection,
} from '../console';
import type { Tone, TickPoint } from '../console';
import type { EngineSignal, MlHealth, SignalAnalyticsReport } from '../../../types';

// ── Overview: measured metrics + real required controls ─────────────────────

type SourceSnapshot<T> = { data?: T; status: string; updatedAt?: number };
type BrainState = { margin_used?: number; equity?: number; account_balance?: number; market_regime?: Record<string, string>; system_state?: string };
type SafeOverview = { paper_mode?: boolean; human_approval_required?: boolean; pending_proposals?: number; capabilities?: Record<string, boolean> };

/** One required control: the measured value, and what stands behind it. */
type ControlRow = {
  name: string;
  value: string;
  tone: Tone;
  source: string;
  measured: string;
  action: string;
};

const OverviewWorkspace: React.FC<{
  signals: EngineSignal[];
  analytics?: SignalAnalyticsReport;
  sourceState?: string;
  onConfigureControls?: () => void;
  mlHealth: SourceSnapshot<MlHealth>;
  brain: SourceSnapshot<BrainState>;
  safe: SourceSnapshot<SafeOverview>;
  prices: SourceSnapshot<Record<string, { bid: number; ask: number; last: number; timestamp: number }>>;
  symbol: string;
  chartPoints: TickPoint[];
  lastTickAt?: number;
  requiredControls: Record<string, boolean>;
  now: number;
}> = ({ signals, analytics: _analytics, sourceState = 'authoritative sources loading', onConfigureControls, mlHealth, brain, safe, prices, symbol, chartPoints, lastTickAt, requiredControls, now }) => {
  const control = useSelection<ControlRow>();
  const ml = mlHealth.data;
  const brainData = brain.data;
  const safeData = safe.data;
  const tickAge = ageSeconds(lastTickAt ?? (prices.data?.[symbol]?.timestamp), now);
  const regime = brainData?.market_regime?.[symbol];

  // Required controls: every row is a measured state or an honest absence,
  // annotated with the operator's own local requirement selection. Each row
  // carries its own provenance so the detail panel cannot drift from the value.
  const controlRows: ControlRow[] = [
    {
      name: 'Market data',
      value: prices.status === 'ready' && tickAge !== null ? (tickAge < 60 ? `fresh · ${tickAge}s` : `aging · ${tickAge}s`) : `source ${prices.status}`,
      tone: prices.status === 'ready' && tickAge !== null && tickAge < 60 ? 'green' : prices.status === 'ready' ? 'amber' : 'red',
      source: 'GET /api/trading/prices',
      measured: 'the age of the newest tick for the selected instrument, against a 60-second freshness bound',
      action: 'If it is aging, the feed is late rather than wrong: check the data-source strip on the Markets workspace before acting on any figure on this page.',
    },
    {
      name: 'Model evidence',
      value: ml ? `${ml.status} · OOS ${ml.oos_accuracy !== null ? `${(ml.oos_accuracy * 100).toFixed(1)}%` : 'unmeasured'}` : 'ml health unavailable',
      tone: ml?.status === 'ok' ? 'green' : ml ? 'amber' : 'red',
      source: 'GET /api/ml/health',
      measured: 'the registered model\'s own reported status and its out-of-sample accuracy, or the absence of both',
      action: 'An unmeasured OOS figure is not a zero and not a pass: with no verified measurement the model cannot be treated as evidence for a trade.',
    },
    {
      name: 'Risk policy',
      value: safeData?.paper_mode === true ? 'paper-safe (measured)' : safeData?.paper_mode === false ? 'live-capable (measured)' : 'safe platform unavailable',
      tone: safeData?.paper_mode === true ? 'green' : safeData?.paper_mode === false ? 'red' : 'amber',
      source: 'GET /api/safe-platform/overview',
      measured: 'the platform\'s own paper_mode flag, read from the safety surface rather than inferred from settings',
      action: 'Live-capable is a statement about configuration, not authorisation: placing an order still needs the approval quorum and the pre-trade gate.',
    },
    {
      name: 'Human approval',
      value: safeData ? `${safeData.pending_proposals ?? 0} pending · ${safeData.human_approval_required ? 'required' : 'not required'}` : 'unavailable',
      tone: (safeData?.pending_proposals ?? 0) > 0 ? 'amber' : safeData ? 'green' : 'red',
      source: 'GET /api/safe-platform/overview',
      measured: 'how many proposals are waiting on a human, and whether this deployment requires one at all',
      action: 'Work the queue on the Approvals workspace; a pending proposal is a decision outstanding, not a failure.',
    },
    {
      name: 'Settlement ops',
      value: 'reconciliation source not connected',
      tone: 'muted',
      source: 'no connected source',
      measured: 'nothing — no settlement or reconciliation feed is wired into this deployment, so this row reports that absence rather than a status',
      action: 'Treat settlement as unverified until a reconciliation source is connected. This row will keep saying so.',
    },
    {
      name: 'Live capital',
      value: safeData?.paper_mode === true ? 'locked by paper mode (measured)' : safeData?.paper_mode === false ? 'UNLOCKED — review gates' : 'mode unmeasured',
      tone: safeData?.paper_mode === true ? 'muted' : safeData?.paper_mode === false ? 'red' : 'amber',
      source: 'GET /api/safe-platform/overview',
      measured: 'the same paper_mode flag, read for what it means for capital rather than for what it means for a policy',
      action: 'Unlocked capital is not a defect by itself — it is the state that makes every other gate load-bearing.',
    },
  ];

  return <>
    {/* The opening diagram: every polled source is a record, and each one opens in place. */}
    <div style={{ marginBottom: 12 }}><SourceMesh /></div>
    <div role="status" style={{ ...panel, padding: '8px 12px', marginBottom: 12, color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}>Data state: <strong style={{ color: sourceState === 'authoritative sources ready' ? 'var(--ok)' : 'var(--degraded)' }}>{sourceState}</strong>. Unavailable values are not substituted with mock data.</div>
    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
      <Metric name="Active signals" value={sourceState === 'authoritative sources ready' ? String(signals.length) : 'Unmeasured'} sub="from the active signal source" />
      <Metric name="Model OOS accuracy" value={ml?.oos_accuracy != null ? `${(ml.oos_accuracy * 100).toFixed(1)}%` : 'Unavailable'} sub={ml ? `${ml.model_id ?? 'unregistered model'} · ${ml.feature_count} features` : 'no verified ml-health measurement'} status={ml ? (ml.status === 'ok' ? 'green' : 'amber') : 'muted'} />
      <Metric name="Live exposure" value={brainData?.margin_used != null ? `$${fmt(brainData.margin_used)}` : 'Unavailable'} sub={brainData?.equity != null ? `equity $${fmt(brainData.equity)} · brain state` : 'no verified brain-state measurement'} status={brainData ? 'green' : 'muted'} />
      <Metric name="Model freshness" value={ml?.last_trained_at ? isoAge(ml.last_trained_at, now) : 'Unavailable'} sub={ml?.last_trained_at ? `trained ${ml.last_trained_at.slice(0, 10)} · calibrator ${ml.calibrator_available ? 'available' : 'unavailable'}` : 'no verified training record'} status={ml?.last_trained_at ? (ml.calibrator_available ? 'green' : 'amber') : 'muted'} />
    </div>
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.55fr) minmax(280px, .8fr)', gap: 12, alignItems: 'stretch' }}>
      <section style={{ ...panel, padding: 14 }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}><div><div style={label}>Market intelligence</div><h2 style={{ margin: '4px 0 0', fontSize: 'var(--fs-title)', color: 'var(--text)' }}>{symbol} session surface</h2></div><div style={{ display: 'flex', gap: 5 }}><StatusBadge status={prices.status === 'ready' ? 'green' : 'amber'}>{prices.status === 'ready' ? 'LIVE TICKS' : `SOURCE ${prices.status.toUpperCase()}`}</StatusBadge><StatusBadge status="muted">SOURCE: /TRADING/PRICES</StatusBadge></div></div>
        <SessionChart symbol={symbol} points={chartPoints} regime={regime} lastTickAt={lastTickAt} now={now} />
        <div style={{ display: 'flex', gap: 18, marginTop: 10, color: 'var(--text-muted)', fontSize: 'var(--fs-label)'}}><span><i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 7, backgroundColor: 'var(--link)', marginRight: 5 }} />measured last price</span><span><i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 7, backgroundColor: 'var(--ok)', marginRight: 5 }} />net direction this session</span><span>every point is a real observation — the window starts empty and fills as ticks arrive</span></div>
      </section>
      <section style={{ ...panel, padding: 14 }}><div style={{ ...label, marginBottom: 10 }}>Required controls — measured states</div>
        {controlRows.map(row => <div key={row.name} style={{ borderBottom: '1px solid var(--border)' }}>
          <DetailRow onClick={() => control.select(control.selected?.name === row.name ? null : row)} open={control.selected?.name === row.name} hint={`What "${row.name}" measures and where it comes from`}>
            <span style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 'var(--fs-label)', width: '100%' }}>
              <span style={{ color: 'var(--text-muted)', textAlign: 'left' }}>{row.name}{requiredControls[row.name] === false && <em style={{ display: 'block', fontSize: 'var(--fs-micro)', fontStyle: 'normal', color: 'var(--text-faint)' }}>not required (your local config)</em>}</span>
              <strong style={tone(row.tone)}>{row.value}</strong>
            </span>
          </DetailRow>
          {control.selected?.name === row.name && <DetailPanel
            title={row.name}
            onClose={() => control.select(null)}
            facts={[['Status', row.value], ['Measurement source', row.source], ['How it is measured', row.measured]]}>
            <p style={{ margin: 0 }}>{row.action}</p>
          </DetailPanel>}
        </div>)}
        <button type="button" onClick={onConfigureControls} style={{ marginTop: 12, width: '100%', display: 'flex', justifyContent: 'center', gap: 7, alignItems: 'center', padding: '8px 10px', borderRadius: 7, backgroundColor: 'var(--raised)', border: '1px solid var(--border)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'pointer' }}><SlidersHorizontal size={14} /> Configure required controls</button>
      </section>
    </div>
    <div style={{ marginTop: 12 }}><RiskTransparencyStrip /></div><div style={{ marginTop: 12 }}><MlSafetyStrip /></div>
    <div style={{ ...panel, marginTop: 12, padding: 14 }}><div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}><div><div style={label}>Active signal queue</div><h2 style={{ margin: '4px 0 0', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>What the brain is considering now</h2></div><StatusBadge status={signals.length ? 'green' : 'muted'}>{sourceState === 'authoritative sources ready' ? `${signals.length} ACTIVE` : 'UNMEASURED'}</StatusBadge></div>{signals.length ? <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10 }}>{signals.slice(0, 3).map(signal => <SignalIntelligenceCard key={signal.id} signal={signal} />)}</div> : <EmptyState icon="·" title={sourceState === 'authoritative sources ready' ? 'No active signals' : 'Signal source unavailable'} description={sourceState === 'authoritative sources ready' ? 'No current signals were returned.' : 'The signal source has not provided a usable snapshot.'} links={[]} />}</div>
  </>;
};

export default OverviewWorkspace;
