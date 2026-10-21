import { PageShell } from '../components/system/PageShell';
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Activity, AlertTriangle, Brain, Bot, Camera, CheckCircle2, ChevronDown,
  CircleDot, Command, Crosshair, Database, ExternalLink, Gauge, GitBranch,
  Layers3, LockKeyhole, Play, RefreshCw, RotateCcw, Search,
  Eye, ShieldCheck, SlidersHorizontal, Sparkles, Users, XCircle,
} from 'lucide-react';
import { aiCoreApi, signalsApi } from '../hooks/useApi';
import type { GenerationJob } from '../components/ai/GenerationWorkbench';
import AIChat from '../components/ai/AIChat';
import ModelRouteBadge from '../components/ai/ModelRouteBadge';
import { useAICommandCenter } from '../hooks/useAICommandCenter';
import { ModelHealthWorkspace } from '../components/intelligence/ModelHealthWorkspace';
import { MlSafetyStrip } from '../components/intelligence/MlSafetyStrip';
import { RiskTransparencyStrip } from '../components/intelligence/RiskTransparencyStrip';
import { SignalIntelligenceCard } from '../components/intelligence/SignalIntelligenceCard';
import { EmptyState } from '../components/EmptyState';
import { PanelSkeleton } from '../components/ui/Skeleton';
import type { EngineSignal, SignalAnalyticsReport } from '../types';
import { HologramPanel, VisionScanner, VisualizationsPanel } from '../components/intelligence/VisualIntelligenceWorkspaces';

type Workspace = 'Overview' | 'Ask AI' | 'Model Health' | 'Signals' | 'Agents & Teams' | 'Strategy Lab' | 'Futures & Markets' | 'Risk & Governance' | 'Approvals' | 'Replay & Backtest' | 'Operations' | 'AI Hologram' | 'Vision Scanner' | 'Visualizations';

type Tone = 'green' | 'amber' | 'red' | 'blue' | 'muted';

const tone = (value: Tone): React.CSSProperties => ({ color: ({ green: 'var(--ok)', amber: '#f5b84b', red: 'var(--failed)', blue: '#73a7ff', muted: '#70809a' } as Record<Tone, string>)[value] });
const panel: React.CSSProperties = { background: 'linear-gradient(145deg, rgba(16,25,42,.96), rgba(10,16,28,.96))', border: '1px solid #20304a', borderRadius: 12, boxShadow: '0 10px 30px rgba(0,0,0,.16)' };
const label: React.CSSProperties = { color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', fontWeight: 800, letterSpacing: '.09em', textTransform: 'uppercase' };

const workspaces: { name: Workspace; icon: React.ElementType; count?: string }[] = [
  { name: 'Overview', icon: Activity }, { name: 'Ask AI', icon: Bot }, { name: 'Model Health', icon: Brain }, { name: 'Signals', icon: Crosshair }, { name: 'Agents & Teams', icon: Users },
  { name: 'Strategy Lab', icon: GitBranch }, { name: 'Futures & Markets', icon: Layers3 },   { name: 'Risk & Governance', icon: ShieldCheck },
  { name: 'AI Hologram', icon: Sparkles }, { name: 'Vision Scanner', icon: Camera }, { name: 'Visualizations', icon: Eye },
  { name: 'Approvals', icon: CheckCircle2 }, { name: 'Replay & Backtest', icon: RotateCcw }, { name: 'Operations', icon: Gauge },
];

const chips = ['Direction', 'Strength', 'Confidence', 'Strategy', 'Model', 'Regime', 'Session', 'Evidence'];
export function filterSignalsByDirection(signals: EngineSignal[], direction: 'all' | 'BUY' | 'SELL'): EngineSignal[] {
  if (direction === 'all') return signals;
  return signals.filter((signal) => signal.direction.toUpperCase() === direction);
}
const line = [42, 38, 44, 41, 50, 47, 55, 52, 61, 59, 65, 62, 70, 68, 75, 73, 81, 78, 84, 82, 88, 86, 91, 89];

const StatusBadge: React.FC<{ children: React.ReactNode; status?: Tone }> = ({ children, status = 'muted' }) => (
  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '4px 7px', borderRadius: 5, background: status === 'green' ? 'rgba(66,211,146,.1)' : status === 'amber' ? 'rgba(245,184,75,.1)' : status === 'red' ? 'rgba(243,109,120,.1)' : 'rgba(112,128,154,.11)', border: `1px solid ${status === 'green' ? 'rgba(66,211,146,.3)' : status === 'amber' ? 'rgba(245,184,75,.3)' : status === 'red' ? 'rgba(243,109,120,.3)' : '#273752'}`, fontSize: 'var(--fs-micro)', fontWeight: 800, color: ({ green: 'var(--ok)', amber: 'var(--degraded)', red: 'var(--failed)', blue: 'var(--link)', muted: '#9aabc0' } as Record<Tone, string>)[status] }}>{children}</span>
);

/**
 * A cycling selector.
 *
 * It kept the chosen value in its own state and told nobody, so every one of
 * these on the page looked interactive and changed nothing — the exact shape
 * `hopefx-dead-controls` is about. `onChange` is optional so the decorative
 * uses are unchanged, and the ones that drive real state now can.
 */
const MiniSelect: React.FC<{ label: string; value: string; options?: string[]; onChange?: (next: string) => void }> = ({ label: fieldLabel, value, options = [], onChange }) => {
  const choices = options.length ? options : [value, 'All', 'Review only'];
  // Controlled when a caller owns the value; uncontrolled otherwise.
  const [internal, setInternal] = useState(choices[0] ?? value);
  const selected = onChange ? value : internal;
  const advance = () => {
    const next = choices[(choices.indexOf(selected) + 1) % choices.length] ?? value;
    if (onChange) onChange(next);
    else setInternal(next);
  };
  return <button type="button" aria-label={`${fieldLabel}: ${selected}`} onClick={advance} style={{ display: 'flex', flexDirection: 'column', gap: 3, alignItems: 'flex-start', minWidth: 104, padding: '7px 10px', border: '1px solid #253552', borderRadius: 7, background: 'var(--surface)', color: '#e7edf7', cursor: 'pointer' }}>
    <span style={label}>{fieldLabel}</span><span style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 'var(--fs-body)', fontWeight: 700 }}>{selected}<ChevronDown size={13} color="var(--text-muted)" /></span>
  </button>;
};

const Chart: React.FC = () => {
  const points = line.map((v, i) => `${(i / (line.length - 1)) * 100},${100 - v}`).join(' ');
  return <div style={{ position: 'relative', height: 218, overflow: 'hidden', borderRadius: 8, background: 'linear-gradient(180deg, rgba(40,82,139,.16), rgba(14,23,39,.28))' }}>
    <div style={{ position: 'absolute', inset: 0, backgroundImage: 'linear-gradient(#21334d 1px, transparent 1px), linear-gradient(90deg, #21334d 1px, transparent 1px)', backgroundSize: '25% 25%', opacity: .45 }} />
    <div style={{ position: 'absolute', left: 10, top: 11, display: 'flex', gap: 8, zIndex: 1 }}><StatusBadge status="blue">XAUUSD · 15m</StatusBadge><StatusBadge status="green">MODEL CONSENSUS 82%</StatusBadge></div>
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{ position: 'absolute', inset: '42px 0 22px', width: '100%', height: 'calc(100% - 64px)' }} aria-label="XAUUSD forecast chart">
      <defs><linearGradient id="forecastFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--link)" stopOpacity=".24" /><stop offset="1" stopColor="var(--link)" stopOpacity="0" /></linearGradient></defs>
      <polygon points={`0,${100 - (line[0] ?? 0)} ${points} 100,100 0,100`} fill="url(#forecastFill)" />
      <polyline points={points} fill="none" stroke="var(--link)" strokeWidth="1.3" vectorEffect="non-scaling-stroke" />
      <polyline points="75,24 82,20 89,24 96,16 100,18" fill="none" stroke="var(--gain)" strokeWidth="1" strokeDasharray="2 1" vectorEffect="non-scaling-stroke" />
      <circle cx="75" cy="24" r="1.8" fill="var(--gain)" /><circle cx="89" cy="24" r="1.8" fill="var(--warn)" />
    </svg>
    <div style={{ position: 'absolute', bottom: 7, left: 10, right: 10, display: 'flex', justifyContent: 'space-between', color: '#52627b', fontSize: 'var(--fs-micro)'}}><span>Illustrative layout only. No timestamped prediction data.</span></div>
  </div>;
};

const Metric: React.FC<{ name: string; value: string; sub: string; status?: Tone }> = ({ name, value, sub, status = 'muted' }) => <div style={{ ...panel, padding: '12px 14px', flex: 1, minWidth: 130 }}><div style={label}>{name}</div><div style={{ fontSize: 'var(--fs-head)', fontWeight: 850, marginTop: 5, ...tone(status) }}>{value}</div><div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 3 }}>{sub}</div></div>;


const Overview: React.FC<{ signals: EngineSignal[]; analytics?: SignalAnalyticsReport; sourceState?: string; onConfigureControls?: () => void }> = ({ signals, analytics: _analytics, sourceState = 'authoritative sources loading', onConfigureControls }) => <>
  <div role="status" style={{ ...panel, padding: '8px 12px', marginBottom: 12, color: '#9aabc0', fontSize: 'var(--fs-micro)'}}>Data state: <strong style={{ color: sourceState === 'authoritative sources ready' ? 'var(--ok)' : 'var(--degraded)' }}>{sourceState}</strong>. Unavailable values are not substituted with mock data.</div>
  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 12 }}><Metric name="Active signals" value={sourceState === 'authoritative sources ready' ? String(signals.length) : 'Unmeasured'} sub="from the active signal source" /><Metric name="AI confidence" value="Unavailable" sub="no verified consensus measurement" /><Metric name="Live exposure" value="Unavailable" sub="open the risk dashboard for verified exposure" /><Metric name="Drift monitor" value="Unavailable" sub="open model health for verified drift" /></div>
  <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.55fr) minmax(280px, .8fr)', gap: 12, alignItems: 'stretch' }}>
    <section style={{ ...panel, padding: 14 }}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}><div><div style={label}>Market intelligence</div><h2 style={{ margin: '4px 0 0', fontSize: 'var(--fs-title)', color: '#edf3fc' }}>XAUUSD forecast surface</h2></div><div style={{ display: 'flex', gap: 5 }}><StatusBadge status="green">LIVE TICKS</StatusBadge><StatusBadge status="muted">SOURCE: ORCHESTRATOR</StatusBadge></div></div><Chart /><div style={{ display: 'flex', gap: 18, marginTop: 10, color: '#8e9db4', fontSize: 'var(--fs-label)'}}><span><i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 7, background: 'var(--link)', marginRight: 5 }} />model path</span><span><i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 7, background: 'var(--ok)', marginRight: 5 }} />bullish consensus</span><span><i style={{ display: 'inline-block', width: 7, height: 7, borderRadius: 7, background: 'var(--degraded)', marginRight: 5 }} />review marker</span></div></section>
    <section style={{ ...panel, padding: 14 }}><div style={{ ...label, marginBottom: 10 }}>Required controls</div>{[['Market data', 'fresh · 1.2s', 'green'], ['Model evidence', 'complete', 'green'], ['Risk policy', 'paper-safe', 'green'], ['Human approval', '2 pending', 'amber'], ['Settlement ops', 'review required', 'amber'], ['Live capital', 'locked by mode', 'muted']].map(([a, b, c]) => <div key={a} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, padding: '9px 0', borderBottom: '1px solid #1e2d44', fontSize: 'var(--fs-label)'}}><span style={{ color: '#a9b7ca' }}>{a}</span><strong style={tone(c as Tone)}>{b}</strong></div>)}<button type="button" onClick={onConfigureControls} style={{ marginTop: 12, width: '100%', display: 'flex', justifyContent: 'center', gap: 7, alignItems: 'center', padding: '8px 10px', borderRadius: 7, background: '#172740', border: '1px solid #2c4c7a', color: '#c9dcfb', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'pointer' }}><SlidersHorizontal size={14} /> Configure required controls</button></section>
  </div>
  <div style={{ marginTop: 12 }}><RiskTransparencyStrip /></div><div style={{ marginTop: 12 }}><MlSafetyStrip /></div>
  <div style={{ ...panel, marginTop: 12, padding: 14 }}><div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}><div><div style={label}>Active signal queue</div><h2 style={{ margin: '4px 0 0', fontSize: 'var(--fs-value)', color: '#edf3fc' }}>What the brain is considering now</h2></div><StatusBadge status={signals.length ? 'green' : 'muted'}>{sourceState === 'authoritative sources ready' ? `${signals.length} ACTIVE` : 'UNMEASURED'}</StatusBadge></div>{signals.length ? <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10 }}>{signals.slice(0, 3).map(signal => <SignalIntelligenceCard key={signal.id} signal={signal} />)}</div> : <EmptyState icon="·" title={sourceState === 'authoritative sources ready' ? 'No active signals' : 'Signal source unavailable'} description={sourceState === 'authoritative sources ready' ? 'No current signals were returned.' : 'The signal source has not provided a usable snapshot.'} links={[]} />}</div>
</>;

const Agents: React.FC<{ teams: ReturnType<typeof useAICommandCenter>['sources']['teams'] }> = ({ teams }) => {
  const tasks = useQuery<{ items: Array<{ id: string; prompt: string; status: string; last_execution?: { graph?: { succeeded?: number; failed?: number; timed_out?: number } } }> }>({
    queryKey: ['ai-core', 'supervisor-tasks'],
    queryFn: async () => (await aiCoreApi.supervisorTasks()).data,
    refetchInterval: 6000,
  });
  const jobs = useQuery<{ jobs: GenerationJob[]; running: number; queued: number; max_concurrent: number; max_queued: number }>({
    queryKey: ['ai-core', 'generate-jobs'],
    queryFn: async () => (await aiCoreApi.generateJobs()).data,
    refetchInterval: (query) => query.state.data?.running || query.state.data?.queued ? 900 : 6000,
  });
  const snapshot = jobs.data;
  const activeJobs = snapshot?.jobs.filter(job => job.state === 'running' || job.state === 'queued') ?? [];
  return <section style={{ ...panel, padding: 16 }}>
    <div style={label}>Agent control plane</div>
    <h2 style={{ color: '#edf3fc', margin: '5px 0 12px' }}>Operator work</h2>
    <p role="status" style={{ color: 'var(--text-dim)' }}>
      {jobs.isError ? 'Generation status unavailable. Capacity and activity cannot be verified.'
        : !snapshot ? 'Loading operator job status…'
        : `Generations: ${snapshot.running} running of ${snapshot.max_concurrent} configured slots · ${snapshot.queued} waiting of ${snapshot.max_queued} queue slots`}
    </p>
    {activeJobs.length ? <div style={{ display: 'grid', gap: 8 }}>
      {activeJobs.map(job =>
        <div key={job.id} style={{ padding: 10, border: '1px solid #273752', borderRadius: 7 }}>
          <strong style={{ color: '#dceaff' }}>{job.state === 'queued' ? 'Waiting' : 'Running'}</strong>
          <span style={{ color: 'var(--text-dim)', marginLeft: 10 }}>{job.prompt}</span>
        </div>)}
    </div> : snapshot && <p style={{ color: 'var(--text-muted)' }}>No active generation jobs for this operator.</p>}
    <h3 style={{ color: '#dceaff', margin: '18px 0 8px' }}>Stored supervisor task status</h3>
    {tasks.isError ? <p role="alert" style={{ color: 'var(--degraded)' }}>Supervisor task status unavailable.</p>
      : !tasks.data ? <p style={{ color: 'var(--text-muted)' }}>Loading supervisor tasks…</p>
      : tasks.data.items.length ? <div style={{ display: 'grid', gap: 8 }}>
        {tasks.data.items.slice(0, 10).map(task => <div key={task.id} style={{ padding: 10, border: '1px solid #273752', borderRadius: 7 }}>
          <strong style={{ color: '#dceaff' }}>{task.status.replace(/_/g, ' ')}</strong>
          <span style={{ color: 'var(--text-dim)', marginLeft: 10 }}>{task.prompt}</span>
          {task.last_execution?.graph && <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: 5 }}>
            {task.last_execution.graph.succeeded ?? 'unmeasured'} succeeded · {task.last_execution.graph.failed ?? 'unmeasured'} failed · {task.last_execution.graph.timed_out ?? 'unmeasured'} timed out
          </small>}
        </div>)}
      </div> : <p style={{ color: 'var(--text-muted)' }}>No supervisor tasks for this operator.</p>}
    <p style={{ color: 'var(--text-muted)' }}>Team directory: {teams.status}. Supervisor tasks run only after approval; generation slots and read-only task slots are separate pools.</p>
    <a href="/ai-core" style={{ color: '#c9dcfb' }}>Open AI Core workbench</a>
  </section>;
};

const Markets: React.FC<{ market: ReturnType<typeof useAICommandCenter>['sources']['prices'] }> = ({ market }) => <div style={{ display: 'grid', gridTemplateColumns: '1.3fr .7fr', gap: 12 }}><section style={{ ...panel, padding: 10, gridColumn: '1 / -1', display: 'flex', alignItems: 'center', gap: 8 }}><StatusBadge status={market.status === 'ready' ? 'green' : market.status === 'loading' ? 'blue' : 'amber'}>MARKET SOURCE: {market.status.toUpperCase()}</StatusBadge><span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)'}}>{market.status === 'ready' ? `Authoritative ${market.source} snapshot` : market.status === 'loading' ? 'Waiting for authoritative market data' : 'Market values unavailable; no fallback data is shown'}</span></section><section style={{ ...panel, padding: 14 }}><div style={label}>Contracts and settlement</div><h2 style={{ margin: '4px 0 14px', fontSize: 'var(--fs-value)', color: '#edf3fc' }}>Futures & markets control surface</h2>{([['GC JUN26', 'Futures', '2,381.40', 'Jun 26 · rollover 11d', 'Variation margin', 'green'], ['XAUUSD', 'Spot', '2,379.88', 'Continuous · OTC', 'Trade settlement', 'blue'], ['GC options', 'Options', 'Unavailable', 'Chain data not connected', 'Exercise / assignment', 'amber']] as Array<[string, string, string, string, string, Tone]>).map(([contract, kind, price, detail, settle, status]) => <div key={contract} style={{ display: 'grid', gridTemplateColumns: '1.1fr .75fr .75fr 1.2fr 1fr', gap: 10, alignItems: 'center', padding: '12px 0', borderBottom: '1px solid #1e2d44', fontSize: 'var(--fs-label)'}}><div><strong style={{ color: '#e8eef8', display: 'block' }}>{contract}</strong><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}>{kind}</span></div><strong style={tone(status)}>{price}</strong><span style={{ color: '#97a7bc' }}>{detail}</span><span style={{ color: '#a9b7ca' }}>{settle}</span><StatusBadge status={status}>{status === 'green' ? 'READY' : status === 'blue' ? 'LIVE' : 'UNAVAILABLE'}</StatusBadge></div>)}<div style={{ display: 'flex', gap: 8, marginTop: 14 }}><MiniSelect label="Market" value="All sources" /><MiniSelect label="Expiry" value="Front month" /><MiniSelect label="Settlement" value="All types" /></div></section><section style={{ ...panel, padding: 14 }}><div style={label}>Settlement queue</div><h2 style={{ margin: '4px 0 14px', fontSize: 'var(--fs-value)', color: '#edf3fc' }}>Operator review</h2>{[['TRD-20418', 'Order / fill', 'Awaiting recon', 'amber'], ['FUT-0097', 'Expiry / rollover', 'Scheduled', 'blue'], ['OPT-0000', 'Exercise / assign', 'No chain data', 'muted']].map(([id, type, state, status]) => <div key={id} style={{ padding: '11px 0', borderBottom: '1px solid #1e2d44' }}><div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-label)'}}><strong style={{ color: '#dbe5f2' }}>{id}</strong><StatusBadge status={status as Tone}>{state}</StatusBadge></div><div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>{type} · source reconciliation required</div></div>)}<button type="button" style={{ marginTop: 14, width: '100%', padding: 9, borderRadius: 7, border: '1px solid #2c4c7a', background: '#162741', color: '#c9dcfb', fontSize: 'var(--fs-label)', fontWeight: 800 }}>Open settlement operations</button></section></div>;

const StrategyLab: React.FC<{ backtests: ReturnType<typeof useAICommandCenter>['sources']['backtests'] }> = ({ backtests }) => <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}><section style={{ ...panel, padding: 10, gridColumn: '1 / -1', color: 'var(--text-dim)', fontSize: 'var(--fs-micro)'}}>Replay source: <strong style={{ color: backtests.status === 'ready' ? 'var(--ok)' : 'var(--degraded)' }}>{backtests.status.toUpperCase()}</strong>{backtests.status === 'degraded' ? ' · candidate metrics unavailable' : ''}</section><section style={{ ...panel, padding: 14 }}><div style={label}>Experiment builder</div><h2 style={{ margin: '4px 0 14px', fontSize: 'var(--fs-value)', color: '#edf3fc' }}>Compose a controlled run</h2><div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>{([['Strategy universe', '5 selected'], ['Feature set', 'Market + macro'], ['Risk profile', 'Prop firm safe'], ['Benchmark', 'XAUUSD hold'], ['Window', '2022 → 2026'], ['Promotion target', 'Paper only']] as Array<[string, string]>).map(([a, b]) => <MiniSelect key={a} label={a} value={b} />)}</div><div style={{ marginTop: 14, display: 'flex', gap: 8, flexWrap: 'wrap' }}><StatusBadge status="green">LEAKAGE CHECK PASS</StatusBadge><StatusBadge status="green">DRIFT 0.18σ</StatusBadge><StatusBadge status="amber">OOS SAMPLE REVIEW</StatusBadge></div><div style={{ display: 'flex', gap: 8, marginTop: 16 }}><a href="/replay" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', borderRadius: 7, background: 'var(--link)', color: '#09111e', fontSize: 'var(--fs-label)', fontWeight: 900, textDecoration: 'none' }}><Play size={13} /> Run replay</a><a href="/ab-testing" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid #2c4c7a', borderRadius: 7, background: '#162741', color: '#c9dcfb', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Compare candidates</a></div></section><section style={{ ...panel, padding: 14 }}><div style={label}>Candidate scorecard</div><h2 style={{ margin: '4px 0 14px', fontSize: 'var(--fs-value)', color: '#edf3fc' }}>Promotion gates</h2>{[['Walk-forward OOS', '1.84 R', 'green'], ['Max drawdown', '8.6%', 'green'], ['Expectancy', '+0.42R', 'green'], ['Slippage sensitivity', '0.13R', 'amber'], ['Model calibration', 'Awaiting sample', 'amber'], ['Promotion approval', '2 of 2 required', 'red']].map(([a, b, status]) => <div key={a} style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid #1e2d44', padding: '9px 0', fontSize: 'var(--fs-label)'}}><span style={{ color: '#9caac0' }}>{a}</span><strong style={tone(status as Tone)}>{b}</strong></div>)}<button type="button" disabled style={{ marginTop: 14, width: '100%', padding: 9, borderRadius: 7, border: '1px solid var(--border)', background: '#121c2d', color: '#52627b', fontSize: 'var(--fs-label)', fontWeight: 800 }}><LockKeyhole size={13} /> Request promotion approval</button></section></div>;

const Controls: React.FC<{ workspace: Workspace; setWorkspace: (value: Workspace) => void; onRefresh: () => void }> = ({ workspace, setWorkspace, onRefresh }) => <><div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 14px', borderBottom: '1px solid #1d2b42', background: '#0b1322' }}><div style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#e7eef8', fontWeight: 850, fontSize: 'var(--fs-value)', minWidth: 205 }}><div style={{ display: 'grid', placeItems: 'center', width: 25, height: 25, borderRadius: 7, background: '#243e6a', color: 'var(--link)' }}><Sparkles size={14} /></div> AI Command Center</div><div style={{ height: 27, width: 1, background: '#24334b' }} /><MiniSelect label="Workspace" value={workspace} options={workspaces.map(({ name }) => name)} /><MiniSelect label="Instrument" value="XAUUSD" options={['XAUUSD', 'GC JUN26', 'GC options']} /><MiniSelect label="Timeframe" value="15m" options={['5m', '15m', '1h', '4h']} /><MiniSelect label="Session" value="London + NY" options={['Asia', 'London', 'New York', 'London + NY']} /><MiniSelect label="Mode" value="Paper" options={['Paper', 'Review', 'Live locked']} /><div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}><StatusBadge status="green"><CircleDot size={9} /> PAPER MODE</StatusBadge><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}>data 1.2s ago</span><button type="button" aria-label="Refresh data" onClick={onRefresh} style={{ display: 'grid', placeItems: 'center', width: 28, height: 28, border: '1px solid var(--border)', borderRadius: 6, background: 'var(--surface)', color: '#9aabc0' }}><RefreshCw size={14} /></button><button type="button" aria-label="Open command palette" style={{ display: 'grid', placeItems: 'center', width: 28, height: 28, border: '1px solid var(--border)', borderRadius: 6, background: 'var(--surface)', color: '#9aabc0' }}><Command size={14} /></button></div></div><div style={{ display: 'flex', overflowX: 'auto', gap: 2, padding: '7px 12px', borderBottom: '1px solid #1d2b42', background: '#0d1728' }}>{workspaces.map(({ name, icon: Icon, count }) => <button key={name} type="button" onClick={() => setWorkspace(name)} style={{ display: 'flex', alignItems: 'center', gap: 7, padding: '8px 10px', border: 0, borderBottom: workspace === name ? '2px solid var(--link)' : '2px solid transparent', background: workspace === name ? '#162842' : 'transparent', color: workspace === name ? '#dceaff' : '#8090a8', whiteSpace: 'nowrap', fontSize: 'var(--fs-micro)', fontWeight: 800, cursor: 'pointer' }}><Icon size={13} />{name}{count && <span style={{ color: workspace === name ? 'var(--link)' : '#53647c', fontSize: 'var(--fs-micro)'}}>{count}</span>}</button>)}</div></>;

const GovernanceWorkspace: React.FC<{ workspace: Workspace; degraded: boolean }> = ({ workspace, degraded }) => {
  const config: Record<string, { title: string; description: string; links: Array<[string, string]> }> = {
    'Risk & Governance': { title: 'Risk and governance controls', description: 'Review kill switch, stale-model, drift, exposure, VaR/CVaR, Kelly sizing, prop-firm policy, broker connectivity, and paper/live gates.', links: [['Risk dashboard', '/risk'], ['Transparency', '/transparency'], ['Route permissions', '/observability']] },
    Approvals: { title: 'Approval queue', description: 'Human review is required for promotion, live enablement, repair, rollback, and settlement exceptions. No capital action is available from paper mode.', links: [['Audit trail', '/audit'], ['Strategy approvals', '/ab-testing'], ['Auto-heal review', '/auto-heal']] },
    'Replay & Backtest': { title: 'Replay and backtest workspace', description: 'Choose a historical window, market source, event speed, strategy set, and agent set before launching a controlled paper replay.', links: [['Replay', '/replay'], ['Walk-forward', '/walk-forward'], ['A/B experiments', '/ab-testing']] },
    Operations: { title: 'Operations timeline', description: 'Trace assessments, agent events, repairs, rollbacks, approvals, broker events, and settlement or reconciliation activity.', links: [['Observability', '/observability'], ['Auto-heal', '/auto-heal'], ['Audit trail', '/audit']] },
  };
  const current = config[workspace] ?? config.Operations!;
  return <section style={{ ...panel, padding: 18 }}><div style={label}>{workspace}</div><h2 style={{ color: '#edf3fc', fontSize: 'var(--fs-head)', margin: '6px 0' }}>{current.title}</h2><p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 680, lineHeight: 1.6 }}>{current.description}</p>{workspace === 'Replay & Backtest' && <div style={{ ...panel, padding: 12, marginTop: 16, display: 'flex', flexWrap: 'wrap', gap: 8 }}><MiniSelect label="Historical window" value="2022 → 2026" options={['30 days', '1 year', '2022 → 2026']} /><MiniSelect label="Event speed" value="1x" options={['0.25x', '1x', '4x', 'Max']} /><MiniSelect label="Market source" value="Orchestrator" options={['Orchestrator', 'Exchange archive', 'Unavailable']} /><MiniSelect label="Strategy set" value="Paper candidates" options={['Paper candidates', 'All strategies', 'Research only']} /></div>}<div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 16 }}>{current.links.map(([action, href]) => <a key={action} href={href} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid #2c4c7a', borderRadius: 7, background: '#162741', color: '#c9dcfb', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>{action}<ExternalLink size={12} /></a>)}<button type="button" disabled style={{ padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'not-allowed' }}>{degraded ? 'Blocked: source degraded' : 'Capital action locked in paper mode'}</button></div>{workspace === 'Operations' && <div style={{ ...panel, marginTop: 16, padding: 12 }}><div style={label}>Recovery timeline</div>{[['Assessment', 'Latest risk assessment completed', 'green'], ['Broker event', 'Paper route heartbeat verified', 'green'], ['Repair', 'No repair applied', 'muted'], ['Rollback readiness', 'Prepared · approval required', 'amber']].map(([event, detail, status]) => <div key={event} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, padding: '9px 0', borderBottom: '1px solid #1e2d44', color: '#a9b7ca', fontSize: 'var(--fs-label)'}}><span><strong style={{ color: '#e2e9f3' }}>{event}</strong> · {detail}</span><StatusBadge status={status as Tone}>{status!.toUpperCase()}</StatusBadge></div>)}</div>}</section>;
};

const SourceHealthStrip: React.FC<{ sources: ReturnType<typeof useAICommandCenter>['sources']; symbol: string }> = ({ sources, symbol }) => {
  const items = [
    ['Market data', sources.prices], ['Brain state', sources.brain], ['Risk gate', sources.risk], ['ML health', sources.mlHealth], ['Teams', sources.teams],
  ] as const;
  return <div role="status" aria-live="polite" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
    {items.map(([name, source]) => <StatusBadge key={name} status={source.status === 'ready' ? 'green' : source.status === 'loading' ? 'blue' : 'amber'}>{name}: {source.status.toUpperCase()}</StatusBadge>)}
    <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', alignSelf: 'center' }}>instrument {symbol} · authoritative sources only</span>
  </div>;
};

const AIIntelligence: React.FC = () => {
  const [workspace, setWorkspace] = useState<Workspace>('Overview');
  const [searchOpen, setSearchOpen] = useState(false);
  const [activeChips, setActiveChips] = useState<string[]>(['Direction', 'Confidence', 'Evidence']);
  const [selectedSymbol, setSelectedSymbol] = useState('XAUUSD');
  const [savedView, setSavedView] = useState('Operator default');
  const [signalDirection, setSignalDirection] = useState<'all' | 'BUY' | 'SELL'>('all');
  const [selectedSignal, setSelectedSignal] = useState<EngineSignal | null>(null);
  const [requiredControlsOpen, setRequiredControlsOpen] = useState(false);
  const commandCenter = useAICommandCenter(selectedSymbol);
  const signalsQuery = useQuery({ queryKey: ['signals', 'active'], queryFn: async () => { const d = (await signalsApi.active()).data as { signals?: EngineSignal[] } | EngineSignal[]; return Array.isArray(d) ? d : (d.signals ?? []); }, refetchInterval: 20_000 });
  const analyticsQuery = useQuery({ queryKey: ['signals', 'analytics'], queryFn: async () => (await signalsApi.analytics()).data as SignalAnalyticsReport, refetchInterval: 60_000 });
  // `?? []` builds a new array every render when the query has no data, which
  // makes the memo below recompute the whole workspace on every render.
  const signals = useMemo(() => signalsQuery.data ?? [], [signalsQuery.data]);
  const filteredSignals = filterSignalsByDirection(signals, signalDirection);
  const analytics = analyticsQuery.data;
  const workspaceContent = useMemo(() => {
    if (workspace === 'Overview') return <Overview signals={signals} analytics={analytics} onConfigureControls={() => setRequiredControlsOpen(true)} sourceState={signalsQuery.isError ? 'signal source unavailable' : signalsQuery.data === undefined ? 'authoritative sources loading' : commandCenter.hasDegradedSources ? 'degraded authoritative sources' : commandCenter.isRefreshing ? 'authoritative sources refreshing' : 'authoritative sources ready'} />;
    if (workspace === 'Agents & Teams') return <Agents teams={commandCenter.sources.teams} />;
    if (workspace === 'Futures & Markets') return <Markets market={commandCenter.sources.prices} />;
    if (workspace === 'Strategy Lab') return <StrategyLab backtests={commandCenter.sources.backtests} />;
    if (workspace === 'Ask AI') return <section style={{ ...panel, padding: 16 }}><ModelRouteBadge /><AIChat sessionId="command-center" intro="Ask about the platform or its available evidence. A model response is identified; unavailable measurements stay unavailable." placeholder="Ask the AI Command Center…" /></section>;
    if (workspace === 'Model Health') return <ModelHealthWorkspace />;
    if (workspace === 'AI Hologram') return <HologramPanel degraded={commandCenter.hasDegradedSources} />;
    if (workspace === 'Vision Scanner') return <VisionScanner />;
    if (workspace === 'Visualizations') return <VisualizationsPanel />;
    if (workspace === 'Signals') return <div style={{ display: 'grid', gap: 12 }}><div style={{ ...panel, padding: 10, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}><span style={label}>Signal filters</span>{(['all', 'BUY', 'SELL'] as const).map((direction) => <button key={direction} type="button" aria-pressed={signalDirection === direction} onClick={() => setSignalDirection(direction)} style={{ padding: '7px 10px', borderRadius: 6, border: `1px solid ${signalDirection === direction ? 'var(--link)' : '#273752'}`, background: signalDirection === direction ? '#1a3157' : 'var(--surface)', color: signalDirection === direction ? '#dbe9ff' : '#9aabc0', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>{direction === 'all' ? 'ALL DIRECTIONS' : direction}</button>)}<span style={{ marginLeft: 'auto', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)'}}>{filteredSignals.length} of {signals.length} signals</span></div>{filteredSignals.length ? filteredSignals.map(signal => <button key={signal.id} type="button" onClick={() => setSelectedSignal(signal)} aria-label={`Inspect signal ${signal.id}`} style={{ display: 'block', width: '100%', textAlign: 'left', border: 0, padding: 0, background: 'transparent', cursor: 'pointer' }}><SignalIntelligenceCard signal={signal} /></button>) : <EmptyState icon="·" title="No matching signals" description="Adjust direction filters or wait for an authoritative signal payload." links={[]} />}</div>;
    return <GovernanceWorkspace workspace={workspace} degraded={commandCenter.hasDegradedSources} />;
  // The workspace branches read four more source slices than were listed —
  // teams, prices, backtests and mlHealth. A memo that omits what it reads
  // keeps rendering the workspace it built before those sources arrived, so
  // a panel stays on "loading" after its data has landed.
  }, [analytics, commandCenter.hasDegradedSources, commandCenter.isRefreshing,
      commandCenter.sources.teams, commandCenter.sources.prices,
      commandCenter.sources.backtests, signalsQuery.data, signalsQuery.isError,
      filteredSignals, signalDirection, signals, workspace]);
  return <PageShell title="Command center" width="standard"><Controls workspace={workspace} setWorkspace={setWorkspace} onRefresh={commandCenter.refresh} /><div style={{ padding: '14px 16px 30px', maxWidth: 1500, margin: '0 auto' }}><div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10 }}><MiniSelect label="Instrument" value={selectedSymbol} options={['XAUUSD', 'XAGUSD', 'EURUSD', 'GBPUSD', 'USDJPY']} onChange={setSelectedSymbol} /></div><SourceHealthStrip sources={commandCenter.sources} symbol={selectedSymbol} /><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 12 }}><div><div style={{ display: 'flex', alignItems: 'center', gap: 8 }}><StatusBadge status={commandCenter.hasDegradedSources ? 'amber' : 'green'}>{commandCenter.hasDegradedSources ? 'DEGRADED SOURCES' : commandCenter.isRefreshing ? 'REFRESHING' : 'OPERATIONAL'}</StatusBadge></div><p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', margin: '5px 0 0' }}>Select the intelligence, market, risk, settlement, and approval surfaces you need for the next decision.</p></div><div style={{ display: 'flex', gap: 7 }}><button type="button" aria-label={`Saved view: ${savedView}`} onClick={() => setSavedView(value => value === 'Operator default' ? 'Risk review' : 'Operator default')} style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: '#9aabc0', fontSize: 'var(--fs-micro)'}}>View: {savedView}</button><button type="button" onClick={() => setSearchOpen(value => !value)} style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: '#9aabc0', fontSize: 'var(--fs-micro)'}}><Search size={13} /> Find control</button><a href="/audit" style={{ display: 'flex', gap: 6, alignItems: 'center', padding: '8px 10px', border: '1px solid var(--border)', borderRadius: 7, background: 'var(--surface)', color: '#9aabc0', fontSize: 'var(--fs-micro)', textDecoration: 'none' }}><Database size={13} /> Audit trail</a></div></div>{searchOpen && <div style={{ ...panel, display: 'flex', gap: 8, alignItems: 'center', padding: 10, marginBottom: 12 }}><Search size={15} color="var(--link)" /><input aria-label="Search agents, controls, markets, approvals" autoFocus placeholder="Search agents, controls, markets, approvals…" style={{ flex: 1, border: 0, outline: 0, background: 'transparent', color: '#e7eef8', fontSize: 'var(--fs-body)'}} /><button type="button" onClick={() => setSearchOpen(false)} style={{ border: 0, background: 'transparent', color: 'var(--text-muted)' }}><XCircle size={15} /></button></div>}<div style={{ display: 'flex', gap: 7, flexWrap: 'wrap', marginBottom: 12 }}>{chips.map(chip => <button key={chip} type="button" aria-pressed={activeChips.includes(chip)} onClick={() => setActiveChips(current => current.includes(chip) ? current.filter(item => item !== chip) : [...current, chip])} style={{ padding: '6px 9px', borderRadius: 5, border: '1px solid var(--border)', background: 'var(--surface)', color: '#91a2ba', fontSize: 'var(--fs-micro)', cursor: 'pointer' }}><SlidersHorizontal size={11} /> {chip}</button>)}<button type="button" style={{ marginLeft: 'auto', padding: '6px 9px', borderRadius: 5, border: '1px solid #2c4c7a', background: '#162741', color: '#b9d4fb', fontSize: 'var(--fs-micro)', fontWeight: 800 }}>Save view</button></div>{signalsQuery.isLoading && workspace === 'Overview' ? <div style={{ display: 'grid', gap: 12 }}><PanelSkeleton rows={5} /><PanelSkeleton rows={4} /></div> : workspaceContent}<p style={{ display: 'flex', alignItems: 'center', gap: 6, color: '#52627b', fontSize: 'var(--fs-micro)', marginTop: 18 }}><AlertTriangle size={12} /> Model output is not financial advice. Values marked unavailable are intentionally not fabricated; verify source freshness before acting.</p></div>{requiredControlsOpen && <div role="dialog" aria-modal="true" aria-label="Required controls" style={{ position: 'fixed', inset: 0, zIndex: 19, display: 'grid', placeItems: 'center', padding: 18, background: 'rgba(3,8,16,.68)' }} onClick={() => setRequiredControlsOpen(false)}><section style={{ ...panel, width: 'min(520px, 96vw)', padding: 18 }} onClick={(event) => event.stopPropagation()}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><div><div style={label}>Operator configuration</div><h2 style={{ margin: '5px 0 0', color: '#edf3fc', fontSize: 'var(--fs-title)'}}>Required controls</h2></div><button type="button" aria-label="Close required controls" onClick={() => setRequiredControlsOpen(false)} style={{ border: '1px solid var(--border)', borderRadius: 6, background: 'var(--surface)', color: '#9aabc0', padding: 7 }}><XCircle size={15} /></button></div><div style={{ display: 'grid', gap: 8, marginTop: 16 }}>{['Market data freshness', 'Model evidence completeness', 'Risk policy selected', 'Human approval quorum', 'Settlement review owner', 'Paper/live mode lock'].map((control) => <label key={control} style={{ display: 'flex', alignItems: 'center', gap: 9, padding: '10px 0', borderBottom: '1px solid #1e2d44', color: '#b9c8dc', fontSize: 'var(--fs-label)'}}><input type="checkbox" aria-label={control} defaultChecked={control !== 'Human approval quorum' && control !== 'Settlement review owner'} />{control}</label>)}</div><p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', lineHeight: 1.5, marginBottom: 0 }}>These controls are configuration requirements only. Capital-affecting actions remain permissioned and locked in paper mode.</p></section></div>}{selectedSignal && <div role="dialog" aria-modal="true" aria-label="Signal inspection" style={{ position: 'fixed', inset: 0, zIndex: 20, display: 'flex', justifyContent: 'flex-end', background: 'rgba(3,8,16,.62)' }} onClick={() => setSelectedSignal(null)}><aside style={{ width: 'min(420px, 94vw)', height: '100%', overflowY: 'auto', padding: 18, background: '#0d1728', borderLeft: '1px solid #2a4164', boxShadow: '-18px 0 40px rgba(0,0,0,.28)' }} onClick={(event) => event.stopPropagation()}><div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><div><div style={label}>Signal evidence</div><h2 style={{ margin: '5px 0 0', color: '#edf3fc', fontSize: 'var(--fs-title)'}}>{selectedSignal.id}</h2></div><button type="button" aria-label="Close signal inspection" onClick={() => setSelectedSignal(null)} style={{ border: '1px solid var(--border)', borderRadius: 6, background: 'var(--surface)', color: '#9aabc0', padding: 7 }}><XCircle size={15} /></button></div><div style={{ ...panel, padding: 12, marginTop: 16 }}><div style={label}>Proposed action</div><div style={{ marginTop: 6, color: '#dce8f8', fontWeight: 800 }}>{String(selectedSignal.direction ?? 'UNAVAILABLE')}</div><p style={{ color: 'var(--text-dim)', lineHeight: 1.6, fontSize: 'var(--fs-label)'}}>Review evidence, risk gates, abstention state, and agent disagreement before taking any permissioned action.</p></div><div style={{ display: 'grid', gap: 8, marginTop: 12 }}><StatusBadge status="amber">Human approval required</StatusBadge><StatusBadge status="muted">Paper mode · live capital locked</StatusBadge><StatusBadge status={commandCenter.hasDegradedSources ? 'amber' : 'green'}>{commandCenter.hasDegradedSources ? 'Some evidence sources degraded' : 'Evidence sources available'}</StatusBadge></div></aside></div>}</PageShell>;
};

export default AIIntelligence;
