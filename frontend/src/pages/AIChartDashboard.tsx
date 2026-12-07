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
import { useChartCoverage } from '../hooks/useChartCoverage';
import { symbolChoices, timeframeChoices } from '../lib/chartCoverage';

// ── Constants ─────────────────────────────────────────────────────────────────
//
// Neither list is a constant any more. Six symbols were hardcoded here while the
// order allowlist holds eight, so AUD/USD and USD/CHF had no panel; and the
// timeframe row offered 1m/5m/15m, which the bundled exports cannot serve (no
// minutes) and omitted 1w/1M, the two that show years. Both now come from
// `GET /api/data-layer/history-coverage` — see `lib/chartCoverage.ts`.

// ── Types ─────────────────────────────────────────────────────────────────────

interface BrainState {
  status:             string;
  mode:               string;
  active_strategies:  string[];
  confidence?:        number;
  updated_at?:        string;
}

// Every figure is null when `/trading/regime` measured nothing (no current
// spot bars); `reason` then says why. Never render a null as 0%.
interface MarketRegime {
  regime:     string | null;
  confidence: number | null;
  volatility: string | null;
  trend:      string | null;
  data_source?: string;
  reason?:    string | null;
  description?: string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────


function regimeColor(r?: string): string {
  if (!r) return 'var(--text-muted)';
  const l = r.toLowerCase();
  if (l.includes('bull') || l.includes('trend_up'))   return 'var(--bull)';
  if (l.includes('bear') || l.includes('trend_down')) return 'var(--bear)';
  if (l.includes('range') || l.includes('chop'))      return 'var(--warn)';
  return 'var(--q-mine)';
}

// ── Regime strip ──────────────────────────────────────────────────────────────

export function RegimeStrip() {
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
        <span className="text-[var(--text-muted)] capitalize">
          {wsStatus === 'connected' ? 'live' : wsStatus === 'connecting' ? 'connecting…' : 'REST fallback'}
        </span>
      </div>

      <div className="w-px h-4 bg-[var(--border)]" />

      {/* Regime */}
      {regime?.regime ? (
        <>
          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-muted)]">Regime</span>
            <span className="font-bold uppercase tracking-wider" style={{ color: regimeColor(regime.regime) }}>
              {regime.regime}
            </span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-muted)]">Volatility</span>
            <span className="text-[var(--text)] uppercase font-semibold">{regime.volatility ?? 'Unavailable'}</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-muted)]">Trend</span>
            <span className="text-[var(--text)] uppercase font-semibold">{regime.trend ?? 'Unavailable'}</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-muted)]">Conf</span>
            <span
              className="font-bold tabular-nums"
              style={{ color: (regime.confidence ?? 0) >= 0.7 ? 'var(--bull)' : 'var(--warn)' }}
            >
              {regime.confidence != null ? `${(regime.confidence * 100).toFixed(0)}%` : 'Unavailable'}
            </span>
          </div>
        </>
      ) : regime ? (
        <span className="text-[var(--text-muted)]">
          Regime unavailable{regime.reason ? ` — ${regime.reason}` : ''}
        </span>
      ) : (
        <span className="text-[var(--text-muted)]">Awaiting regime data…</span>
      )}

      {brain && (
        <>
          <div className="w-px h-4 bg-[var(--border)]" />
          <div className="flex items-center gap-1.5">
            <span className="text-[var(--text-muted)]">Brain</span>
            <span className="text-[var(--accent)] font-semibold uppercase">{brain.mode}</span>
          </div>
          {brain.active_strategies?.length > 0 && (
            <div className="flex items-center gap-1 flex-wrap">
              {brain.active_strategies.slice(0, 4).map((s) => (
                <span key={s} className="px-1.5 py-0.5 rounded bg-[var(--border)] text-[9px] text-[var(--text-dim)] font-mono">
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

function TfSelector({
  value, onChange, choices,
}: {
  value: string;
  onChange: (tf: string) => void;
  choices: ReturnType<typeof timeframeChoices>;
}) {
  return (
    <div className="flex items-center gap-1">
      {choices.map(({ timeframe: tf, needsFeed }) => (
        <button
          key={tf}
          onClick={() => onChange(tf)}
          aria-pressed={value === tf}
          title={needsFeed
            ? `${tf} needs a live intraday feed — the bundled history contains no minutes`
            : `${tf} is served from the bundled history with no feed configured`}
          className={cn(
            'px-2 py-0.5 rounded text-[11px] font-semibold border transition-colors',
            value === tf
              ? 'bg-accent-soft border-accent text-[var(--link)]'
              : 'bg-transparent border-[var(--border)] text-[var(--text-muted)] hover:border-[var(--border-strong)]',
            needsFeed && value !== tf && 'opacity-60 border-dashed',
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
          <span className="text-[var(--text-muted)] text-[10px]">{this.state.message}</span>
          <button
            className="mt-2 px-3 py-1 text-[11px] bg-[var(--border)] text-[var(--text-dim)] rounded hover:bg-raised"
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
  const [timeframe, setTimeframe] = useState('1h');
  const coverage  = useChartCoverage();
  const symbols   = symbolChoices(coverage);
  const timeframes = timeframeChoices(symbols[0] ?? 'XAU/USD', coverage);

  return (
    <PageShell title="AI Chart Dashboard" width="standard" related={[
          { to: '/ai-chart', label: 'AI chart bot', hint: 'Single-symbol deep analysis', icon: Brain },
          { to: '/pattern-detector', label: 'Pattern detector', hint: 'Named chart patterns', icon: ScanSearch },
          { to: '/trade', label: 'Trading ticket', hint: 'Act on what you see', icon: Cpu },
          { to: '/watchlist', label: 'Watchlist', hint: 'Instruments you follow', icon: Radar },
          { to: '/signals', label: 'Signal feed', hint: 'Model output per symbol', icon: Sparkles },
        ]}>

      {/* ── Top bar ────────────────────────────────────────────────── */}
      <div className="flex items-center gap-4 px-4 py-2.5 bg-[var(--surface)] border-b border-[var(--border)] shrink-0">
        <div>

          <p className="text-[11px] text-[var(--text-muted)]">Multi-symbol AI analysis</p>
        </div>
        <div className="flex-1" />
        <div className="flex items-center gap-2 mr-2">
          <button onClick={() => navigate('/pattern-detector')}
            className="px-2.5 py-1 rounded text-[11px] font-bold border border-[var(--border-strong)] text-[var(--text-dim)] hover:border-[var(--text-muted)] hover:text-[var(--text-strong)] transition-colors bg-transparent cursor-pointer">
            <Search size="1em" aria-hidden /> Patterns
          </button>
          <button onClick={() => navigate('/ai-strategy')}
            className="px-2.5 py-1 rounded text-[11px] font-bold border border-[var(--border-strong)] text-[var(--text-dim)] hover:border-[var(--text-muted)] hover:text-[var(--text-strong)] transition-colors bg-transparent cursor-pointer">
            <Bot size="1em" aria-hidden /> Strategy
          </button>
          <button onClick={() => navigate('/signals')}
            className="px-2.5 py-1 rounded text-[11px] font-bold border border-[var(--border-strong)] text-[var(--text-dim)] hover:border-[var(--text-muted)] hover:text-[var(--text-strong)] transition-colors bg-transparent cursor-pointer">
            <RadioTower size="1em" aria-hidden /> Signals
          </button>
        </div>
        <TfSelector value={timeframe} onChange={setTimeframe} choices={timeframes} />
      </div>

      {/* ── Regime / brain strip ───────────────────────────────────── */}
      <ChartErrorBoundary label="Regime Strip">
        <RegimeStrip />
      </ChartErrorBoundary>

      {/* ── Charts grid ────────────────────────────────────────────── */}
      <div className="flex-1 min-h-0 overflow-y-auto p-2">
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2">
          {symbols.map((sym) => (
            <div key={`${sym}-${timeframe}`} className="relative">
              <button
                onClick={() => navigate('/trade', { state: { signal: { symbol: sym } } })}
                className="absolute top-2 right-2 z-10 px-2 py-1 rounded text-[10px] font-bold"
                style={{ background: 'color-mix(in srgb, var(--link) 15%, var(--surface))', border: '1px solid rgb(var(--link-rgb) / 0.3)', color: 'var(--link)', cursor: 'pointer' }}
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
