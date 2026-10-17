/**
 * Walk-Forward Validation Results
 *
 * Displays fold-by-fold performance from walk-forward backtesting:
 * - Equity curve per fold (overlaid)
 * - Per-fold metrics table (dates, accuracy, Sharpe, max drawdown)
 * - Stability score across folds
 * - Monte Carlo simulation results (if available)
 */

import React, { useEffect, useRef, useState, useCallback } from 'react'
import { tokenColor } from '../lib/tokenColor';
import { useNavigate } from 'react-router-dom';
import { createChart, LineSeries, type IChartApi, type UTCTimestamp } from 'lightweight-charts';
import { BarChart3, Bot, LineChart } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { api } from '../hooks/useApi';

// ─── Types ────────────────────────────────────────────────────────────────────

interface FoldResult {
  fold: number;
  train_start: string;
  train_end: string;
  test_start: string;
  test_end: string;
  accuracy: number;
  sharpe: number;
  max_drawdown: number;
  total_return: number;
  total_trades: number;
  win_rate: number;
  equity_curve: { time: string; value: number }[];
}

interface WalkForwardData {
  run_id: string;
  strategy: string;
  symbol: string;
  folds: FoldResult[];
  stability_score: number;
  avg_sharpe: number;
  avg_accuracy: number;
  avg_drawdown: number;
  monte_carlo?: MonteCarloResult;
}

interface MonteCarloResult {
  median_equity: number;
  p5_equity: number;
  p95_equity: number;
  probability_of_ruin: number;
  simulations: number;
}

// ─── Fold colours ─────────────────────────────────────────────────────────────

// Guarded numeric formatters — backend stats can arrive as NaN/undefined.
const nf = (v: number | null | undefined, d = 1) => (Number.isFinite(v as number) ? (v as number).toFixed(d) : '—');
const nInt = (v: number | null | undefined) => (Number.isFinite(v as number) ? (v as number).toLocaleString() : '—');

// Resolved per use (canvas-bound series colours — see LineChart.defaultColors).
const foldColors = (): string[] => [
  tokenColor('--link'), tokenColor('--gain'), tokenColor('--warn'), tokenColor('--loss'), tokenColor('--ai-model'),
  tokenColor('--gain'), '#fb923c', tokenColor('--ai-model'), tokenColor('--focus'), '#84cc16',
];

// ─── Equity chart ─────────────────────────────────────────────────────────────

const EquityChart: React.FC<{ folds: FoldResult[]; visibleFolds: Set<number> }> = ({
  folds, visibleFolds,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef     = useRef<IChartApi | null>(null);
  const rafRef       = useRef<number>(0);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout: { background: { color: tokenColor('--sunken') }, textColor: tokenColor('--text-dim') },
      grid:   { vertLines: { color: tokenColor('--raised') }, horzLines: { color: tokenColor('--raised') } },
      width:  containerRef.current.clientWidth,
      height: 300,
      timeScale: { borderColor: tokenColor('--border-strong') },
      rightPriceScale: { borderColor: tokenColor('--border-strong') },
    });
    chartRef.current = chart;

    folds.forEach((fold) => {
      if (!visibleFolds.has(fold.fold)) return;
      const series = chart.addSeries(LineSeries, {
        color: foldColors()[(fold.fold - 1) % foldColors().length],
        lineWidth: 2,
        title: `Fold ${fold.fold}`,
      });
      series.setData((fold.equity_curve ?? []).map(p => ({ time: (p.time as unknown) as UTCTimestamp, value: p.value })));
    });

    chart.timeScale().fitContent();
    chart.timeScale().scrollToRealTime();

    // rAF-throttled ResizeObserver prevents layout thrashing
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (containerRef.current && chartRef.current) {
          chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
        }
      });
    });
    ro.observe(containerRef.current);

    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
      chartRef.current = null;
    };
  }, [folds, visibleFolds]);

  return <div ref={containerRef} style={{ width: '100%', height: 300 }} />;
};

// ─── Stability badge ──────────────────────────────────────────────────────────

const StabilityBadge: React.FC<{ score: number }> = ({ score }) => {
  const color =
    score >= 75 ? tokenColor('--gain') :
    score >= 50 ? tokenColor('--warn') :
    tokenColor('--loss');
  const label =
    score >= 75 ? 'Stable' :
    score >= 50 ? 'Moderate' :
    'Unstable';
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{
        width: 80, height: 80, borderRadius: '50%',
        border: `4px solid ${color}`,
        display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center',
      }}>
        <span style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color }}>{nf(score, 0)}</span>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)' }}>/ 100</span>
      </div>
      <div>
        <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color }}>{label}</div>
        <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', maxWidth: 180 }}>
          Consistency of returns across all folds
        </div>
      </div>
    </div>
  );
};

// ─── Main component ───────────────────────────────────────────────────────────

const WalkForward: React.FC = () => {
  const navigate = useNavigate();
  const [data, setData]            = useState<WalkForwardData | null>(null);
  const [loading, setLoading]      = useState(true);
  const [apiError, setApiError]    = useState<string | null>(null);
  const [visibleFolds, setVisible] = useState<Set<number>>(new Set());
  const [inputId, setInputId]      = useState('');

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const load = useCallback(async (id?: string) => {
    setLoading(true);
    setApiError(null);
    try {
      const endpoint = id
        ? `/backtesting/walk-forward/${id}`
        : '/backtesting/walk-forward/latest';
      const res = await api.get(endpoint);
      if (!mountedRef.current) return;
      setData(res.data);
      setVisible(new Set((res.data.folds ?? []).map((f: FoldResult) => f.fold)));
    } catch (err: unknown) {
      if (!mountedRef.current) return;
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 404) {
        setApiError('No walk-forward results yet. Run a backtest first via the Backtesting page.');
      } else {
        setApiError('Failed to load walk-forward results. Check your connection.');
      }
      setData(null);
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const toggleFold = (fold: number) => {
    setVisible((prev) => {
      const next = new Set(prev);
      // A ternary evaluated for its side effects reads as a value and is not
      // one; `no-unused-expressions` is flagging a real smell, not a style.
      if (next.has(fold)) next.delete(fold);
      else next.add(fold);
      return next;
    });
  };

  /* The page's identity, independent of whether its request succeeded. */
  const shell = {
    title: 'Walk-Forward Validation',
    icon: LineChart,
    width: 'wide' as const,
    subtitle: 'Out-of-sample validation across rolling folds',
  };

  /*
   * One shell, outliving the branches.
   *
   * These three states used to return their own roots: the loading one a bare
   * styled div, the empty one a `page-content` with its own h1 reading
   * "Walk-Forward Analysis", and the happy one a `page-content` with an h1
   * reading "Walk-Forward Validation". So a page that was loading or that had
   * failed showed no heading and no way onward — at the moment an operator most
   * needs both — and the page had two different names depending on whether its
   * request had succeeded.
   *
   * Nothing below is dropped. The loading sentence, the empty-state copy, the
   * Retry and the link to Backtesting all still render; they are now the BODY
   * of a page that has already said what it is.
   */
  // The walk-forward read this page makes, as a record. The id is not known when the board is
  // built, so it claims the newest read under the walk-forward prefix; a 404 ("no results yet")
  // is a refusal with the server's own sentence, not an empty chart.
  const board = useLiveBoard({
    id: 'walk-forward',
    title: 'Walk-forward board',
    sources: [
      { id: 'latest', label: 'Walk-forward result', endpoint: '/api/backtesting/walk-forward/latest',
        prefix: '/api/backtesting/walk-forward/' },
    ],
  });

  if (loading) {
    return (
      <PageShell reads={false} {...shell}>
        <div style={s.loading}>Loading walk-forward results…</div>
      </PageShell>
    );
  }

  if (apiError || !data) {
    return (
      <PageShell reads={false} {...shell}>
        <div style={{ marginBottom: 16 }}><PayloadWorkspace config={board} testId="walk-forward-workspace" height={190} /></div>
        <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '24px', color: 'var(--text-dim)', textAlign: 'center' }}>
          <div style={{ fontSize: 40, marginBottom: 12 }}><BarChart3 size="1em" aria-hidden /></div>
          <div style={{ fontSize: 'var(--fs-value)', color: 'var(--text)', marginBottom: 8 }}>
            {apiError ?? 'No walk-forward data available.'}
          </div>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
            Go to the Backtesting page and run a walk-forward analysis to see results here.
          </div>
          <div style={{ display: 'flex', gap: 10, justifyContent: 'center', marginTop: 16 }}>
            <button onClick={() => load()} style={{ background: 'var(--link)', border: 'none', color: 'var(--accent-ink)', borderRadius: 6, padding: '8px 20px', cursor: 'pointer', fontSize: 'var(--fs-body)'}}>
              ↻ Retry
            </button>
            <button onClick={() => navigate('/backtest')} style={{ background: 'transparent', border: '1px solid var(--border-strong)', color: 'var(--text-dim)', borderRadius: 6, padding: '8px 20px', cursor: 'pointer', fontSize: 'var(--fs-body)'}}>
              <BarChart3 size="1em" aria-hidden /> Go to Backtesting
            </button>
          </div>
        </div>
      </PageShell>
    );
  }

  /*
   * `if (!data)` stood here and could never run: the branch above already
   * returns for `apiError || !data`. Dead since it was written, and removed
   * rather than carried — its sentence ("No walk-forward data available.") is
   * the one the reachable branch already shows.
   */

  return (
    <PageShell reads={false}
      {...shell}
      subtitle={`${data.strategy ?? '—'} · ${data.symbol ?? '—'} · ${(data.folds ?? []).length} folds`}
      actions={(
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <button
            onClick={() => navigate('/ai-strategy')}
            style={{
              padding: '6px 14px', borderRadius: 6, cursor: 'pointer',
              background: 'rgb(var(--ai-model-rgb) / 0.12)', border: '1px solid rgb(var(--ai-model-rgb) / 0.3)',
              color: 'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight: 700, fontFamily: 'inherit',
            }}
          >
            <Bot size="1em" aria-hidden /> Generate Strategy
          </button>
          <div style={s.searchRow}>
            <input aria-label="Run ID"
              style={s.searchInput}
              placeholder="Run ID…"
              value={inputId}
              onChange={(e) => setInputId(e.target.value)}
            />
            <button style={s.btn} onClick={() => load(inputId || undefined)}>Load</button>
          </div>
        </div>
      )}
    >
      <div style={{ marginBottom: 16 }}><PayloadWorkspace config={board} testId="walk-forward-workspace" height={210} /></div>
      {/* Summary metrics */}
      <div style={s.metricsRow}>
        <MetricCard label="Avg Sharpe"    value={(data.avg_sharpe   ?? 0).toFixed(2)}   color={tokenColor('--link')} />
        <MetricCard label="Avg Accuracy"  value={`${(data.avg_accuracy ?? 0).toFixed(1)}%`} color={tokenColor('--gain')} />
        <MetricCard label="Avg Drawdown"  value={`${(data.avg_drawdown ?? 0).toFixed(1)}%`} color={tokenColor('--loss')} />
        <div style={s.metricCard}>
          <div style={s.metricLabel}>Stability Score</div>
          <StabilityBadge score={data.stability_score} />
        </div>
      </div>

      {/* Equity chart */}
      <div style={s.card}>
        <div style={s.cardHeader}>
          <div style={s.cardTitle}>Fold Equity Curves</div>
          <div style={s.foldToggles}>
            {(data.folds ?? []).map((f) => (
              <button
                key={f.fold}
                style={{
                  ...s.foldBtn,
                  background: visibleFolds.has(f.fold)
                    ? foldColors()[(f.fold - 1) % foldColors().length]
                    : 'var(--raised)',
                  color: visibleFolds.has(f.fold) ? 'var(--sunken)' : 'var(--text-muted)',
                }}
                onClick={() => toggleFold(f.fold)}
              >
                Fold {f.fold}
              </button>
            ))}
          </div>
        </div>
        <EquityChart folds={data.folds} visibleFolds={visibleFolds} />
      </div>

      {/* Fold table */}
      <div style={s.card}>
        <div style={s.cardTitle}>Fold-by-Fold Performance</div>
        <div style={{ overflowX: 'auto' }}>
          <table style={s.table}>
            <thead>
              <tr>
                {['Fold', 'Test Period', 'Accuracy', 'Sharpe', 'Max DD', 'Return', 'Trades', 'Win Rate'].map((h) => (
                  <th key={h} style={s.th}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(data.folds ?? []).map((f) => (
                <tr key={f.fold} style={s.tr}>
                  <td style={s.td}>
                    <span style={{
                      display: 'inline-block', width: 10, height: 10, borderRadius: '50%',
                      background: foldColors()[(f.fold - 1) % foldColors().length],
                      marginRight: 6,
                    }} />
                    {f.fold}
                  </td>
                  <td style={s.td}>{f.test_start} → {f.test_end}</td>
                  <td style={{ ...s.td, color: f.accuracy >= 55 ? 'var(--gain)' : 'var(--loss)' }}>
                    {nf(f.accuracy, 1)}%
                  </td>
                  <td style={{ ...s.td, color: f.sharpe >= 1 ? 'var(--gain)' : 'var(--warn)' }}>
                    {nf(f.sharpe, 2)}
                  </td>
                  <td style={{ ...s.td, color: 'var(--loss)' }}>{nf(f.max_drawdown, 1)}%</td>
                  <td style={{ ...s.td, color: (f.total_return ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                    {Number.isFinite(f.total_return) ? `${f.total_return >= 0 ? '+' : ''}${f.total_return.toFixed(1)}%` : '—'}
                  </td>
                  <td style={s.td}>{f.total_trades}</td>
                  <td style={s.td}>{nf(f.win_rate, 1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Monte Carlo */}
      {data.monte_carlo && (
        <div style={s.card}>
          <div style={s.cardTitle}>Monte Carlo Simulation ({nInt(data.monte_carlo.simulations)} runs)</div>
          <div style={s.mcGrid}>
            <MCCard label="Median Equity"       value={`$${nInt(data.monte_carlo.median_equity)}`} color={tokenColor('--link')} />
            <MCCard label="5th Percentile (Worst)" value={`$${nInt(data.monte_carlo.p5_equity)}`} color={tokenColor('--loss')} />
            <MCCard label="95th Percentile (Best)" value={`$${nInt(data.monte_carlo.p95_equity)}`} color={tokenColor('--gain')} />
            <MCCard label="Probability of Ruin" value={`${nf(data.monte_carlo.probability_of_ruin, 1)}%`}
              color={data.monte_carlo.probability_of_ruin < 5 ? tokenColor('--gain') : tokenColor('--loss')} />
          </div>
        </div>
      )}
    </PageShell>
  );
};

// ─── Small helpers ────────────────────────────────────────────────────────────

const MetricCard: React.FC<{ label: string; value: string; color: string }> = ({ label, value, color }) => (
  <div style={s.metricCard}>
    <div style={s.metricLabel}>{label}</div>
    <div style={{ ...s.metricValue, color }}>{value}</div>
  </div>
);

const MCCard: React.FC<{ label: string; value: string; color: string }> = ({ label, value, color }) => (
  <div style={s.mcCard}>
    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 4 }}>{label}</div>
    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color }}>{value}</div>
  </div>
);

// ─── Styles ───────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  // `page`, `header`, `title` and `subtitle` were deleted on 2026-09-18: this
  // page renders inside PageShell, which draws the header from a `title` PROP,
  // and nothing had read them since that migration. They were counted as size
  // and colour debt with nothing to convert.
  loading: { color: 'var(--text-dim)', padding: 48, textAlign: 'center' },
  searchRow: { display: 'flex', gap: 8 },
  searchInput: {
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8,
    color: 'var(--text-strong)', padding: '8px 12px', fontSize: 14, outline: 'none',
  },
  btn: {
    background: 'var(--link)', border: 'none', borderRadius: 8,
    color: 'var(--text)', padding: '8px 16px', fontSize: 14, cursor: 'pointer',
  },
  metricsRow: {
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
    gap: 16, marginBottom: 24,
  },
  metricCard: {
    background: 'var(--raised)', borderRadius: 12, padding: 20,
    border: '1px solid var(--border-strong)',
  },
  metricLabel: { fontSize: 12, color: 'var(--text-dim)', marginBottom: 8, textTransform: 'uppercase', letterSpacing: '0.05em' },
  metricValue: { fontSize: 'var(--fs-hero)', fontWeight: 800 },
  card: {
    background: 'var(--raised)', borderRadius: 12, padding: 24,
    border: '1px solid var(--border-strong)', marginBottom: 24,
  },
  cardHeader: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16, flexWrap: 'wrap', gap: 8 },
  cardTitle: {
    fontSize: 14, fontWeight: 600, color: 'var(--text-dim)',
    textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 16,
  },
  foldToggles: { display: 'flex', gap: 6, flexWrap: 'wrap' },
  foldBtn: {
    border: 'none', borderRadius: 6, padding: '4px 10px',
    fontSize: 12, fontWeight: 600, cursor: 'pointer', transition: 'all 0.15s',
  },
  table: { width: '100%', borderCollapse: 'collapse', fontSize: 13 },
  th: {
    textAlign: 'left', padding: '10px 12px',
    color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border-strong)',
    whiteSpace: 'nowrap',
  },
  tr: { borderBottom: '1px solid var(--border)' },
  td: { padding: '10px 12px', color: 'var(--text)', whiteSpace: 'nowrap' },
  mcGrid: {
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))',
    gap: 16,
  },
  mcCard: {
    background: 'var(--sunken)', borderRadius: 8, padding: 16,
    border: '1px solid var(--border-strong)',
  },
};

export default WalkForward;
