/**
 * Strategy Lab — a real experiment launcher.
 *
 * The registry is read live, the run POSTs /backtesting/run, the scorecard is
 * the engine's measured arithmetic, and a refusal is printed verbatim —
 * what/why/next. Promotion remains locked behind quorum on this surface.
 */
import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { AlertTriangle, ExternalLink, LockKeyhole, Play, RotateCcw } from 'lucide-react';
import { backtestApi, mlApi, safePlatformApi } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import {
  StatusBadge, MiniSelect, Metric, panel, label, tone, fmt, apiErrorDetail,
} from '../console';
import type { SourceSnapshot, Tone } from '../console';
import type { MlHealth } from '../../../types';
import type { useAICommandCenter } from '../../../hooks/useAICommandCenter';

// ── Strategy Lab: a real experiment launcher ────────────────────────────────

interface RunBacktestResult {
  run_id?: string; strategy?: string; symbol?: string; status?: string; error?: string | null;
  total_return_pct?: number; max_drawdown_pct?: number; sharpe_ratio?: number;
  total_trades?: number; win_rate_pct?: number; created_at?: string;
  /** Non-empty decisions the strategy produced (entries + exits). */
  signals?: number;
  /** Named honesty note from the engine — set when a run completes with zero
   *  signals, so a flat 0.00% is never read as the strategy's performance. */
  notice?: string | null;
}

const windowPresets: Record<string, number> = { '90 days': 90, '1 year': 365, '2 years': 730, '4 years': 1460 };

const StrategyLabWorkspace: React.FC<{
  backtests: ReturnType<typeof useAICommandCenter>['sources']['backtests'];
  walkForward: ReturnType<typeof useAICommandCenter>['sources']['walkForward'];
  mlHealth: SourceSnapshot<MlHealth>;
  symbols: ReturnType<typeof useAICommandCenter>['sources']['symbols'];
  selectedSymbol: string;
  setSelectedSymbol: (next: string) => void;
}> = ({ backtests, walkForward, mlHealth, symbols, selectedSymbol, setSelectedSymbol }) => {
  const [strategy, setStrategy] = useState<string | null>(null);
  const [windowPreset, setWindowPreset] = useState('1 year');
  const [capital, setCapital] = useState('10000');

  const strategiesQuery = useQuery<{ strategies?: string[] } | string[]>({
    queryKey: ['intelligence', 'backtest-strategies'],
    queryFn: async () => (await backtestApi.strategies()).data,
    staleTime: 300_000,
    retry: 1,
  });
  const strategyNames = useMemo(() => {
    const data = strategiesQuery.data;
    const list = Array.isArray(data) ? data : Array.isArray(data?.strategies) ? data!.strategies! : [];
    return list.filter((name): name is string => typeof name === 'string');
  }, [strategiesQuery.data]);

  const runBacktest = useMutation({
    mutationFn: async (): Promise<RunBacktestResult> => {
      const days = windowPresets[windowPreset] ?? 365;
      const end = new Date();
      const start = new Date(end.getTime() - days * 86_400_000);
      const response = await backtestApi.run({
        strategy: strategy ?? strategyNames[0] ?? 'MovingAverageCrossover',
        symbol: selectedSymbol,
        start_date: start.toISOString().slice(0, 10),
        end_date: end.toISOString().slice(0, 10),
        initial_capital: Number(capital) || 10000,
        data_frequency: '1d',
      });
      return response.data as RunBacktestResult;
    },
  });

  const stored: unknown = backtests.data;
  const storedRuns: RunBacktestResult[] = Array.isArray(stored)
    ? (stored as RunBacktestResult[])
    : Array.isArray((stored as { runs?: unknown } | undefined)?.runs)
      ? ((stored as { runs: RunBacktestResult[] }).runs)
      : [];
  const latest: RunBacktestResult | null = runBacktest.data ?? storedRuns[0] ?? null;

  const wfData = walkForward.data as { results?: Array<Record<string, unknown>>; total?: number } | Array<Record<string, unknown>> | undefined;
  const wfRuns = Array.isArray(wfData) ? wfData : Array.isArray(wfData?.results) ? wfData!.results! : [];
  const ml = mlHealth.data;

  const scorecardRows: Array<[string, string, Tone]> = latest ? [
    ['Sharpe ratio', fmt(latest.sharpe_ratio, 4), (latest.sharpe_ratio ?? -1) >= 0 ? 'green' : 'red'],
    ['Max drawdown', `${fmt(latest.max_drawdown_pct, 2)}%`, (latest.max_drawdown_pct ?? 100) <= 10 ? 'green' : (latest.max_drawdown_pct ?? 100) <= 20 ? 'amber' : 'red'],
    ['Total return', `${fmt(latest.total_return_pct, 2)}%`, (latest.total_return_pct ?? 0) >= 0 ? 'green' : 'red'],
    ['Win rate', `${fmt(latest.win_rate_pct, 1)}%`, 'blue'],
    ['Signals emitted', String(latest.signals ?? 0), (latest.signals ?? 0) > 0 ? 'blue' : 'amber'],
    ['Trades', String(latest.total_trades ?? 0), (latest.total_trades ?? 0) > 0 ? 'blue' : 'amber'],
    ['Engine status', String(latest.status ?? 'unknown'), latest.status === 'completed' ? 'green' : 'amber'],
  ] : [];

  return <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
    <section style={{ ...panel, padding: 10, gridColumn: '1 / -1', color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>
      Sources — stored backtests: <strong style={{ color: backtests.status === 'ready' ? 'var(--ok)' : 'var(--degraded)' }}>{backtests.status.toUpperCase()}</strong> ({storedRuns.length} measured) · walk-forward: <strong style={{ color: walkForward.status === 'ready' ? 'var(--ok)' : 'var(--degraded)' }}>{walkForward.status === 'degraded' ? 'NO MEASURED RUNS' : `${wfRuns.length} MEASURED`}</strong> · strategy registry: <strong style={{ color: strategiesQuery.isError ? 'var(--failed)' : 'var(--ok)' }}>{strategiesQuery.isError ? 'UNAVAILABLE' : `${strategyNames.length} BUILDABLE`}</strong>
    </section>
    <section style={{ ...panel, padding: 14 }}>
      <div style={label}>Experiment builder — real runs</div>
      <h2 style={{ margin: '4px 0 14px', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>Compose and launch a measured backtest</h2>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
        <MiniSelect label="Strategy" value={strategy ?? (strategiesQuery.isLoading ? 'loading registry…' : strategiesQuery.isError ? 'registry unavailable' : strategyNames[0] ?? 'none buildable')} options={strategyNames} onChange={setStrategy} disabled={!strategyNames.length} />
        <MiniSelect label="Symbol" value={selectedSymbol} options={Array.isArray(symbols.data) && symbols.data.length ? (symbols.data as Array<{ symbol: string }>).map((spec) => spec.symbol) : [selectedSymbol]} onChange={setSelectedSymbol} />
        <MiniSelect label="Window" value={windowPreset} options={Object.keys(windowPresets)} onChange={setWindowPreset} />
        <MiniSelect label="Capital (USD)" value={capital} options={['10000', '25000', '50000']} onChange={setCapital} />
        <MiniSelect label="Frequency" value="1d" options={['1d']} />
      </div>
      <div style={{ display: 'flex', gap: 8, marginTop: 16, flexWrap: 'wrap' }}>
        <button type="button" disabled={runBacktest.isPending || !strategyNames.length} onClick={() => runBacktest.mutate()} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', borderRadius: 7, backgroundColor: runBacktest.isPending || !strategyNames.length ? 'var(--surface-hover)' : 'var(--link)', color: runBacktest.isPending || !strategyNames.length ? 'var(--text-faint)' : 'var(--accent-ink)', fontSize: 'var(--fs-label)', fontWeight: 900, border: 0, cursor: runBacktest.isPending || !strategyNames.length ? 'not-allowed' : 'pointer' }}>
          <Play size={13} /> {runBacktest.isPending ? 'Running measured backtest…' : 'Run backtest (paper data)'}
        </button>
        <Link to="/replay" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}><RotateCcw size={13} /> Replay workspace</Link>
        <Link to="/ab-testing" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '9px 12px', border: '1px solid var(--border)', borderRadius: 7, backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, textDecoration: 'none' }}>Compare candidates</Link>
      </div>
      {runBacktest.isError && <div role="alert" style={{ ...panel, marginTop: 12, padding: 12, borderColor: 'rgb(var(--loss-rgb) / .4)' }}>
        <div style={{ ...label, color: 'var(--failed)' }}>Run refused — printed verbatim</div>
        <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', lineHeight: 1.6, margin: '6px 0 0' }}>{apiErrorDetail(runBacktest.error)}</p>
        <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', margin: '6px 0 0' }}>Next: the engine refuses rather than fabricates — a symbol without local history or a plan without backtest access is named in the message above. Nothing was persisted from a refused run.</p>
      </div>}
      <div style={{ display: 'flex', gap: 8, marginTop: 14, flexWrap: 'wrap' }}>
        <StatusBadge status={wfRuns.length ? 'green' : 'muted'} title="measured from /backtesting/walk-forward">WALK-FORWARD: {wfRuns.length} MEASURED RUNS</StatusBadge>
        <StatusBadge status={ml?.calibrator_available ? 'green' : 'amber'} title="measured from /ml/health">CALIBRATOR {ml?.calibrator_available ? 'AVAILABLE' : 'UNAVAILABLE'}</StatusBadge>
        <StatusBadge status="muted" title="no drift probe is wired to this surface; the value is not invented">DRIFT: UNMEASURED</StatusBadge>
      </div>
    </section>
    <section style={{ ...panel, padding: 14 }}>
      <div style={label}>Candidate scorecard — measured engine output</div>
      <h2 style={{ margin: '4px 0 14px', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>{latest ? `${latest.strategy ?? 'Run'} · ${latest.symbol ?? selectedSymbol}` : 'Promotion gates'}</h2>
      {latest ? <>
        {latest.notice && <div role="alert" style={{ ...panel, marginBottom: 10, padding: 10, borderColor: 'rgb(var(--warn-rgb) / .45)' }}>
          <div style={{ ...label, color: 'var(--degraded)' }}>Engine notice — zero-signal run</div>
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', lineHeight: 1.6, margin: '6px 0 0' }}>{latest.notice}</p>
        </div>}
        {scorecardRows.map(([name, value, rowTone]) => <div key={name} style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border)', padding: '9px 0', fontSize: 'var(--fs-label)' }}>
          <span style={{ color: 'var(--text-muted)' }}>{name}</span><strong style={tone(rowTone)}>{value}</strong>
        </div>)}
        <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 10 }}>{runBacktest.data ? 'From the run you just launched' : 'Newest stored run'}{latest.created_at ? ` · ${latest.created_at.slice(0, 19).replace('T', ' ')}` : ''}{latest.run_id ? ` · run ${latest.run_id.slice(0, 8)}` : ''}</p>
        {latest.error && <p role="alert" style={{ color: 'var(--failed)', fontSize: 'var(--fs-micro)' }}>Engine reported: {latest.error}</p>}
      </> : <EmptyState icon="·" title="No measured runs" description="Nothing is pre-filled. Launch a backtest above or check the stored-run source — the scorecard prints only engine-measured metrics." links={[]} />}
      <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid var(--border)', padding: '9px 0', fontSize: 'var(--fs-label)', marginTop: latest ? 0 : 12 }}>
        <span style={{ color: 'var(--text-muted)' }}>Promotion approval</span><strong style={tone('red')}>quorum required · locked</strong>
      </div>
      <button type="button" disabled title="Promotion needs measured runs plus the approval quorum on /ai-operations" style={{ marginTop: 12, width: '100%', padding: 9, borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text-faint)', fontSize: 'var(--fs-label)', fontWeight: 800 }}><LockKeyhole size={13} /> Request promotion approval</button>
    </section>
  </div>;
};

export default StrategyLabWorkspace;
