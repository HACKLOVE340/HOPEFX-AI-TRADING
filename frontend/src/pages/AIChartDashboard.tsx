/**
 * pages/AIChartDashboard.tsx
 * Multi-symbol AI chart dashboard.
 *
 * Layout:
 *   - Header: regime summary strip, WS status, active strategies
 *   - Grid of AIChart panels (one per symbol, 3-col desktop / 2-col tablet / 1-col mobile)
 *   - Each panel shows candlestick + AI overlays (SL/TP/key levels/entry zone)
 *
 * Data wiring:
 *   - Bootstrapped globally via AppShell (do NOT call useBootstrapData here)
 *   - tradingApi.ohlcv() per symbol (via AIChart internal)
 *   - tradingApi.aiAnalysis() per symbol (via AIChart internal, auto-triggered)
 *   - tradingApi.regime() + brainState() for the header strip
 */

import { PageShell } from '../components/system/PageShell';
import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Bot, Brain, Cpu, Radar, RadioTower, ScanSearch, Search, Sparkles, Zap } from 'lucide-react';
import { AIChart } from '../components/charts/AIChart';
import { cn, extractApiError } from '../lib/utils';
import { useStore, selectWsStatus, selectIsAuth, useHasHydrated } from '../store';
import { tradingApi } from '../hooks/useApi';
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';
import AISurfaceBanner from '../components/ai/AISurfaceBanner';

// ── Constants ─────────────────────────────────────────────────────────────────

/**
 * How many panes render before a symbol is added to the grid.
 *
 * Every traded symbol is OFFERED — the chip row below the header carries all
 * seventeen — but each pane requests its own OHLCV and fires its own
 * `aiAnalysis`, so rendering the whole catalogue by default would put seventeen
 * model calls on the wire every time someone opened this page. The grid starts at
 * six and the reader adds the rest, which is a choice they can see rather than a
 * subset hidden in a literal.
 */
const GRID_DEFAULT = 6;
const TIMEFRAMES = ['1m', '5m', '15m', '1h', '4h', '1d'] as const;
type  TF         = (typeof TIMEFRAMES)[number];

// ── Types ─────────────────────────────────────────────────────────────────────

interface BrainState {
  status:             string;
  mode:               string;
  active_strategies:  string[];
  confidence?:        number;
  updated_at?:        string;
}

interface MarketRegime {
  regime:     string;
  confidence: number;
  volatility: string;
  trend:      string;
  description?: string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────


function regimeColor(r?: string): string {
  if (!r) return 'var(--text-muted)';
  const l = r.toLowerCase();
  if (l.includes('bull') || l.includes('trend_up'))   return 'var(--bull)';
  if (l.includes('bear') || l.includes('trend_down')) return 'var(--bear)';
  if (l.includes('range') || l.includes('chop'))      return 'var(--warn)';
  // F-122: an unrecognised regime fell through to --q-mine, which has no
  // triplet and no light-palette value — #1063d0 measured 3.44:1 on this
  // page's own dark ground. `chart-api.ts` defaults an unknown regime to
  // 'ranging', so the fall-through is the COMMON case, not the rare one.
  return 'var(--info)';
}

// ── Regime strip ──────────────────────────────────────────────────────────────

function RegimeStrip() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const wsStatus = useStore(selectWsStatus);

  const { data: regime } = useQuery<MarketRegime>({
    queryKey: ['regime'],
    queryFn:  async () => {
      const r = await tradingApi.regime();
      return r.data as MarketRegime;
    },
    enabled:         hydrated && isAuth,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });

  const { data: brain } = useQuery<BrainState>({
    queryKey: ['brain-state'],
    queryFn:  async () => {
      const r = await tradingApi.brainState();
      return r.data as BrainState;
    },
    enabled:         hydrated && isAuth,
    refetchInterval: 15_000,
    staleTime:       7_500,
  });

  return (
    <div className="flex items-center gap-4 px-4 py-2.5 bg-[var(--bg)] border-b border-[var(--border)] text-[11px] flex-wrap shrink-0">

      {/* WS indicator */}
      <div className="flex items-center gap-1.5">
        <span
          className={cn(
            'w-1.5 h-1.5 rounded-full',
            wsStatus === 'connected' ? 'bg-[var(--bull)] animate-pulse' : 'bg-warn',
          )}
        />
        <span className="text-slate-500 capitalize">
          {wsStatus === 'connected' ? 'live' : wsStatus === 'connecting' ? 'connecting…' : 'REST fallback'}
        </span>
      </div>

      <div className="w-px h-4 bg-[var(--border)]" />

      {/* Regime */}
      {regime ? (
        <>
          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Regime</span>
            <span className="font-bold uppercase tracking-wider" style={{ color: regimeColor(regime.regime) }}>
              {regime.regime}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Volatility</span>
            <span className="text-slate-300 uppercase font-semibold">{regime.volatility}</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Trend</span>
            <span className="text-slate-300 uppercase font-semibold">{regime.trend}</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Conf</span>
            <span
              className="font-bold tabular-nums"
              style={{ color: regime.confidence >= 0.7 ? 'var(--bull)' : 'var(--warn)' }}
            >
              {(regime.confidence * 100).toFixed(0)}%
            </span>
          </div>
        </>
      ) : (
        <span className="text-slate-600">Awaiting regime data…</span>
      )}

      {brain && (
        <>
          <div className="w-px h-4 bg-[var(--border)]" />
          <div className="flex items-center gap-1.5">
            <span className="text-slate-500">Brain</span>
            <span className="text-[var(--accent)] font-semibold uppercase">{brain.mode}</span>
          </div>
          {brain.active_strategies?.length > 0 && (
            <div className="flex items-center gap-1 flex-wrap">
              {brain.active_strategies.slice(0, 4).map((s) => (
                <span key={s} className="px-1.5 py-0.5 rounded bg-[var(--border)] text-[9px] text-slate-400 font-mono">
                  {s}
                </span>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

// ── Timeframe selector ────────────────────────────────────────────────────────

function TfSelector({ value, onChange }: { value: TF; onChange: (tf: TF) => void }) {
  return (
    <div className="flex items-center gap-1">
      {TIMEFRAMES.map((tf) => (
        <button
          key={tf}
          onClick={() => onChange(tf)}
          className={cn(
            'px-2 py-0.5 rounded text-[11px] font-semibold border transition-colors',
            value === tf
              ? 'bg-accent-soft border-accent text-[var(--link)]'
              : 'bg-transparent border-[var(--border)] text-slate-500 hover:border-[var(--border-strong)]',
          )}
        >
          {tf}
        </button>
      ))}
    </div>
  );
}

// ── Error boundary ────────────────────────────────────────────────────────────

class ChartErrorBoundary extends React.Component<
  { children: React.ReactNode; label: string },
  { hasError: boolean; message: string }
> {
  constructor(props: { children: React.ReactNode; label: string }) {
    super(props);
    this.state = { hasError: false, message: '' };
  }
  static getDerivedStateFromError(err: unknown) {
    return { hasError: true, message: extractApiError(err, 'An error occurred') };
  }
  render() {
    if (this.state.hasError) {
      return (
        <div className="flex flex-col items-center justify-center h-[300px] bg-[var(--surface)] border border-[var(--border)] rounded-lg gap-2">
          <span className="text-[var(--bear)] text-xs font-semibold">{this.props.label} failed to load</span>
          <span className="text-slate-600 text-[10px]">{this.state.message}</span>
          <button
            className="mt-2 px-3 py-1 text-[11px] bg-[var(--border)] text-slate-400 rounded hover:bg-raised"
            onClick={() => this.setState({ hasError: false, message: '' })}
          >
            Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function AIChartDashboard() {
  const navigate = useNavigate();
  const [timeframe, setTimeframe] = useState<TF>('1h');
  const catalogue = useTradeableSymbols();
  // Empty = "the default panes"; a non-empty selection is the reader's own.
  const [chosen, setChosen] = useState<string[]>([]);
  const visible = chosen.length > 0 ? chosen : catalogue.pairs.slice(0, GRID_DEFAULT);
  const toggleSymbol = (sym: string) =>
    setChosen((prev) => {
      const base = prev.length > 0 ? prev : catalogue.pairs.slice(0, GRID_DEFAULT);
      return base.includes(sym) ? base.filter((s) => s !== sym) : [...base, sym];
    });

  return (
    <PageShell title="AI Chart Dashboard" width="standard" related={[
          { to: '/ai-chart', label: 'AI chart bot', hint: 'Single-symbol deep analysis', icon: Brain },
          { to: '/pattern-detector', label: 'Pattern detector', hint: 'Named chart patterns', icon: ScanSearch },
          { to: '/trade', label: 'Trading ticket', hint: 'Act on what you see', icon: Cpu },
          { to: '/watchlist', label: 'Watchlist', hint: 'Instruments you follow', icon: Radar },
          { to: '/signals', label: 'Signal feed', hint: 'Model output per symbol', icon: Sparkles },
        ]}>

      <AISurfaceBanner
        surface="AI Chart Dashboard"
        purpose="Multi-symbol AI chart grid — each pane requests live OHLCV and the model's analysis for its instrument; failures say so per pane."
      />

      {/* ── Top bar ────────────────────────────────────────────────── */}
      <div className="flex items-center gap-4 px-4 py-2.5 bg-sunken border-b border-[var(--border)] shrink-0">
        <div>

          <p className="text-[11px] text-slate-500">Multi-symbol AI analysis</p>
        </div>
        <div className="flex-1" />
        <div className="flex items-center gap-2 mr-2">
          <button onClick={() => navigate('/pattern-detector')}
            className="px-2.5 py-1 rounded text-[11px] font-bold border border-[var(--border-strong)] text-slate-400 hover:border-[var(--text-muted)] hover:text-slate-200 transition-colors bg-transparent cursor-pointer">
            <Search size="1em" aria-hidden /> Patterns
          </button>
          <button onClick={() => navigate('/ai-strategy')}
            className="px-2.5 py-1 rounded text-[11px] font-bold border border-[var(--border-strong)] text-slate-400 hover:border-[var(--text-muted)] hover:text-slate-200 transition-colors bg-transparent cursor-pointer">
            <Bot size="1em" aria-hidden /> Strategy
          </button>
          <button onClick={() => navigate('/signals')}
            className="px-2.5 py-1 rounded text-[11px] font-bold border border-[var(--border-strong)] text-slate-400 hover:border-[var(--text-muted)] hover:text-slate-200 transition-colors bg-transparent cursor-pointer">
            <RadioTower size="1em" aria-hidden /> Signals
          </button>
        </div>
        <TfSelector value={timeframe} onChange={setTimeframe} />
      </div>

      {/* ── Regime / brain strip ───────────────────────────────────── */}
      <ChartErrorBoundary label="Regime Strip">
        <RegimeStrip />
      </ChartErrorBoundary>

      {/* ── Symbol chips — the whole traded universe, not a subset ───── */}
      <div
        className="flex flex-wrap items-center gap-s1 px-bar-x py-bar-y border-b border-[var(--border)] shrink-0"
        data-testid="symbol-universe"
      >
        <span className="mr-s1" style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)' }}>
          Showing {visible.length} of {catalogue.total}
          {catalogue.source === 'builtin' ? ' (offline catalogue)' : ''}:
        </span>
        {catalogue.symbols.map((row) => {
          const on = visible.includes(row.pair);
          return (
            <button
              key={row.symbol}
              type="button"
              onClick={() => toggleSymbol(row.pair)}
              title={`${row.label}${row.historyMeasured ? ' — measured history' : row.historyYears ? ` — ${row.historyYears}y model history` : ''}`}
              className="px-chip-x py-chip-y rounded-full"
              style={{
                fontSize: 'var(--fs-micro)',
                cursor: 'pointer',
                border: '1px solid var(--border-strong)',
                background: on ? 'var(--accent-soft)' : 'var(--raised)',
                color: on ? 'var(--text)' : 'var(--text-muted)',
              }}
            >
              {row.pair}
            </button>
          );
        })}
        {chosen.length > 0 && (
          <button
            type="button"
            onClick={() => setChosen(catalogue.pairs)}
            title="Render a pane for every traded symbol — seventeen model calls at once"
            className="px-chip-x py-chip-y rounded-full"
            style={{
              fontSize: 'var(--fs-micro)',
              cursor: 'pointer',
              border: '1px solid var(--border-strong)',
              background: 'var(--raised)',
              color: 'var(--text-muted)',
            }}
          >
            show all {catalogue.total}
          </button>
        )}
      </div>

      {/* ── Charts grid ────────────────────────────────────────────── */}
      <div className="flex-1 min-h-0 overflow-y-auto p-2">
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2">
          {visible.map((sym) => (
            <div key={`${sym}-${timeframe}`} className="relative">
              <button
                onClick={() => navigate('/trade', { state: { signal: { symbol: sym } } })}
                className="absolute top-2 right-2 z-10 px-2 py-1 rounded text-[10px] font-bold"
                style={{ background: 'color-mix(in srgb, var(--info) 15%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.3)', color: 'var(--link)', cursor: 'pointer' }}
                title={`Go to Trade page for ${sym}`}
              >
                <Zap size="1em" aria-hidden /> Trade
              </button>
              <ChartErrorBoundary label={sym}>
                <AIChart
                  symbol={sym}
                  timeframe={timeframe}
                  height={300}
                  autoAnalyze
                  showBranding={false}
                />
              </ChartErrorBoundary>
            </div>
          ))}
        </div>
      </div>


    </PageShell>
  );
}
