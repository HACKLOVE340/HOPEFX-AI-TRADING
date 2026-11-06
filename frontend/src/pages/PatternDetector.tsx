/**
 * Pattern Detector (Task: AI-powered chart pattern recognition)
 *
 * Calls GET /api/trading/patterns and displays detected patterns
 * with confidence bars, entry/target/stop prices, and R:R ratio.
 */

import { PageShell } from '../components/system/PageShell';
import React, { useEffect, useState, useCallback, useMemo, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { RelatedPages } from '../components';
import { AlertTriangle, BarChart3, BookOpen, Bot, Brain, Cpu, Radar, ScanSearch, Search, Shield, TrendingDown } from 'lucide-react';
import { tradingApi } from '../hooks/useApi';
import { useChartCoverage } from '../hooks/useChartCoverage';
import { symbolChoices, timeframeChoices } from '../lib/chartCoverage';
import { extractApiError } from '../lib/utils';

// ─── Types ────────────────────────────────────────────────────────────────────

interface DetectedPattern {
  pattern_type: string;
  direction: 'bullish' | 'bearish' | 'neutral';
  confidence: number;
  entry_price: number;
  target_price: number;
  stop_loss: number;
  start_index: number;
  end_index: number;
  description: string;
}

interface PatternResponse {
  patterns: DetectedPattern[];
  symbol: string;
  count: number;
  /**
   * Set by the backend only when detection could not run — no OHLCV bars for
   * this symbol/timeframe, or fewer than the ~20 needed. Absent on a genuine
   * negative result. The two are completely different statements and must not
   * render the same way: "no patterns above 50%" reads as a confident finding,
   * and showing it when nothing was ever analysed is a failure dressed as a fact.
   */
  note?: string;
  /** Bars actually available, when the backend reports too few. */
  bars?: number;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

// Symbol and timeframe lists come from `GET /api/data-layer/history-coverage`
// (see `lib/chartCoverage.ts`). The hardcoded pair that used to live here offered
// XAG/USD, which has no bundled export and no allowlist entry, and 1m/5m/15m,
// which the exports cannot serve — so a fresh install opened on a detector that
// refused, and three of six timeframe buttons were dead ends.
/**
 * Those spellings of gold, whose daily history ships with the deployment.
 *
 * The API will not serve intraday gold without a live feed — it refuses rather
 * than fabricating bars — and it names the timeframe that *is* servable in the
 * refusal. `_servable_fallback_timeframes()` on the backend is the same
 * fact, and the same symbol check.
 */
const GOLD_SYMBOLS = new Set(['XAU/USD', 'XAUUSD', 'XAU_USD']);
/** The timeframe the bundled history serves when no feed is configured. */
const BUNDLED_TIMEFRAME = '1d';

/** snake_case / camelCase / PascalCase → Title Case with ampersand variants */
function formatPatternName(raw: string): string {
  return raw
    .replace(/_/g, ' ')                       // snake_case → spaces
    .replace(/([a-z])([A-Z])/g, '$1 $2')      // camelCase → spaced
    .replace(/\band\b/gi, '&')                // "and" → "&"
    .replace(/\b\w/g, (c) => c.toUpperCase()) // Title Case
    .trim();
}

const fmtPrice = (n: number): string =>
  Number.isFinite(n) ? '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—';

function confidenceColor(c: number): string {
  if (c >= 0.7) return 'var(--gain)';
  if (c >= 0.5) return 'var(--warn)';
  return 'var(--loss)';
}

function riskReward(entry: number, target: number, stop: number): string {
  if (![entry, target, stop].every(Number.isFinite)) return '—';
  const denom = Math.abs(stop - entry);
  if (denom === 0) return '—';
  const ratio = Math.abs(target - entry) / denom;
  return Number.isFinite(ratio) ? ratio.toFixed(2) : '—';
}

// ─── Subcomponents ────────────────────────────────────────────────────────────

interface PatternCardProps {
  pattern: DetectedPattern;
  symbol: string;
  onTrade: (p: DetectedPattern) => void;
}

const PatternCard: React.FC<PatternCardProps> = ({ pattern, symbol, onTrade }) => {
  const bullish = pattern.direction === 'bullish';
  const neutral = pattern.direction === 'neutral';
  // F-110: this was a ternary of literals — 'var(--gain)' / 'var(--loss)' — which is why
  // neither the sweep nor its gate could see it: the hex is not the value of a
  // `color` key, it is one branch of an expression. It is an ink ON A SOLID FILL
  // (`background` below), so it takes the fill's own on-colour.
  const dirInk = neutral ? 'var(--text-muted)' : bullish ? 'var(--on-gain)' : 'var(--on-danger)';
  const barColor = confidenceColor(pattern.confidence);
  const pct = Math.round(pattern.confidence * 100);

  return (
    <div style={s.card}>
      {/* Header row */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--space-12)' }}>
        <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' }}>
          {formatPatternName(pattern.pattern_type)}
        </div>
        <span style={{
          fontSize: 'var(--fs-label)', fontWeight: 700, padding: '3px 8px', borderRadius: 20,
          background: neutral ? 'var(--raised)' : bullish ? 'var(--gain)' : 'var(--loss)',
          color: dirInk,
          border: `1px solid ${neutral ? 'var(--border-strong)' : bullish ? 'var(--gain)' : 'var(--loss)'}`,
          textTransform: 'uppercase',
          letterSpacing: '0.05em',
        }}>
          {pattern.direction}
        </span>
      </div>

      {/* Confidence bar */}
      <div style={{ marginBottom: 'var(--space-16)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-5)' }}>
          <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>Confidence</span>
          <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: barColor }}>{pct}%</span>
        </div>
        <div style={{ height: 6, borderRadius: 4, background: 'var(--surface)', overflow: 'hidden' }}>
          <div style={{ height: '100%', width: `${pct}%`, background: barColor, borderRadius: 4, transition: 'width 0.4s ease' }} />
        </div>
      </div>

      {/* Price levels */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(160px,1fr))', gap: 'var(--space-8)', marginBottom: 'var(--space-14)' }}>
        <div style={s.priceCell}>
          <span style={s.priceLabel}>Entry</span>
          <span style={{ ...s.priceVal, color: 'var(--text-strong)' }}>{fmtPrice(pattern.entry_price)}</span>
        </div>
        <div style={s.priceCell}>
          <span style={s.priceLabel}>Target</span>
          <span style={{ ...s.priceVal, color: 'var(--gain)' }}>{fmtPrice(pattern.target_price)}</span>
        </div>
        <div style={s.priceCell}>
          <span style={s.priceLabel}>Stop Loss</span>
          <span style={{ ...s.priceVal, color: 'var(--loss)' }}>{fmtPrice(pattern.stop_loss)}</span>
        </div>
      </div>

      {/* R:R + description */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-10)' }}>
        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>R:R</span>
        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>
          {riskReward(pattern.entry_price, pattern.target_price, pattern.stop_loss)}
        </span>
        <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginLeft: 'auto' }}>
          Bars {pattern.start_index}–{pattern.end_index}
        </span>
      </div>

      {pattern.description && (
        <p style={{ margin: 0, fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.6, marginBottom: 'var(--space-12)' }}>
          {pattern.description}
        </p>
      )}

      {pattern.confidence >= 0.5 && !neutral && (
        <button
          onClick={() => onTrade(pattern)}
          style={{
            width: '100%', padding: '8px 0', borderRadius: 7, cursor: 'pointer', fontWeight: 700,
            fontSize: 'var(--fs-body)', fontFamily: 'inherit',
            // F-105's measured rule, in the ternary form: a texture of the hue under
            // its own ink cannot clear the floor at any alpha, so the ground is the
            // neutral panel and the hue is carried by the ink and the edge.
            background: 'var(--raised)',
            border: `1px solid ${bullish ? 'var(--gain)' : 'var(--loss)'}`,
            color: bullish ? 'var(--gain)' : 'var(--loss)',
          }}
        >
          <Cpu size={14} strokeWidth={2} aria-hidden /> {bullish ? 'BUY' : 'SELL'} {symbol} — trade this pattern
        </button>
      )}
      {pattern.confidence >= 0.5 && neutral && (
        <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textAlign: 'center', padding: '6px 0' }}>
          Direction unconfirmed — await breakout before trading
        </div>
      )}
    </div>
  );
};

// ─── Main page ────────────────────────────────────────────────────────────────

const PatternDetector: React.FC = () => {
  const navigate = useNavigate();
  const [symbol, setSymbol]     = useState<string>('XAU/USD');
  const coverage  = useChartCoverage();
  const symbols   = useMemo(() => symbolChoices(coverage), [coverage]);
  const timeframes = useMemo(() => timeframeChoices(symbol, coverage), [symbol, coverage]);
  // Open on the timeframe a deployment with no feed can actually serve. The
  // page defaulted to 1h, which needs a live feed, so a fresh install showed
  // "insufficient price history" while daily gold — 27 patterns' worth at the
  // time of writing — sat in the bundle unread.
  const [timeframe, setTimeframe] = useState<string>(BUNDLED_TIMEFRAME);
  /** Timeframes the API said it can serve instead, when it refused one. */
  const [servable, setServable] = useState<string[]>([]);
  const [minConf, setMinConf]   = useState<number>(0.5);
  const [loading, setLoading]   = useState(false);
  const [error, setError]       = useState<string | null>(null);
  const [data, setData]         = useState<PatternResponse | null>(null);

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const scan = useCallback(async () => {
    setLoading(true);
    setError(null);
    setServable([]);
    try {
      const res = await tradingApi.patterns(symbol, timeframe, 200, minConf);
      if (!mountedRef.current) return;
      setData(res.data as PatternResponse);
    } catch (err) {
      if (!mountedRef.current) return;
      const msg = extractApiError(err, 'Failed to scan patterns');
      // The refusal is machine-readable: `available_timeframes` names what this
      // deployment can serve for this symbol. Offering the switch beats making
      // the reader parse a sentence out of the message.
      const detail = (err as { response?: { data?: { detail?: { available_timeframes?: unknown } } } })
        ?.response?.data?.detail;
      const offered = detail?.available_timeframes;
      if (Array.isArray(offered)) {
        setServable(offered.filter((tf): tf is string => typeof tf === 'string'));
      }
      setError(msg);
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [symbol, timeframe, minConf]);

  const handleTrade = (p: DetectedPattern) => {
    navigate('/trade', {
      state: {
        signal: {
          symbol,
          direction: p.direction === 'bullish' ? 'BUY' : 'SELL',
          stop_loss: p.stop_loss,
          take_profit: p.target_price,
        }
      }
    });
  };

  // Auto-scan on mount and when params change
  useEffect(() => { scan(); }, [scan]);

  // What else is worth trying, in one place: the API's own list when it refused,
  // and the bundled history for gold when detection ran out of bars.
  const alternatives = useMemo(() => {
    const offered = servable.length
      ? servable
      : (GOLD_SYMBOLS.has(symbol.toUpperCase()) && data?.note ? [BUNDLED_TIMEFRAME] : []);
    return offered.filter((tf) => tf !== timeframe);
  }, [servable, symbol, data, timeframe]);

  return (
    <PageShell
      width="wide" title="Pattern Detector"
      subtitle="AI-powered chart pattern recognition for XAU/USD and major instruments"
      actions={<><div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', flexWrap: 'wrap' }}>
          <button onClick={() => navigate('/ai-chart')} style={s.navBtn}>
            <Brain size="1em" aria-hidden /> AI Chart
          </button>
          <button onClick={() => navigate('/ai-strategy')} style={s.navBtn}>
            <Bot size="1em" aria-hidden /> AI Strategy
          </button>
          <button onClick={() => navigate('/risk-calculator')} style={s.navBtn}>
            <Shield size="1em" aria-hidden /> Risk Calc
          </button>
        </div>

        {/* Controls */}
        <div style={s.controls}>
          {/* Symbol */}
          <div style={s.controlGroup}>
            <label style={s.controlLabel}>Symbol</label>
            <select
              value={symbol}
              onChange={e => setSymbol(e.target.value)}
              style={s.select}
            >
              {symbols.map(sym => (
                <option key={sym} value={sym}>{sym}</option>
              ))}
            </select>
          </div>

          {/* Timeframe */}
          <div style={s.controlGroup}>
            <label style={s.controlLabel}>Timeframe</label>
            <div style={{ display: 'flex', gap: 'var(--space-4)' }}>
              {timeframes.map(({ timeframe: tf, needsFeed }) => (
                <button
                  key={tf}
                  onClick={() => setTimeframe(tf)}
                  aria-pressed={timeframe === tf}
                  title={needsFeed
                    ? `${tf} needs a live intraday feed — the bundled history contains no minutes`
                    : `${tf} is served from the bundled history with no feed configured`}
                  style={{
                    ...s.tfBtn,
                    ...(timeframe === tf ? s.tfBtnActive : {}),
                    ...(needsFeed && timeframe !== tf ? { opacity: 0.6, borderStyle: 'dashed' } : {}),
                  }}
                >
                  {tf}
                </button>
              ))}
            </div>
          </div>

          {/* Confidence threshold */}
          <div style={s.controlGroup}>
            <label id="patterndetector-min-confidence-label" htmlFor="patterndetector-min-confidence" style={s.controlLabel}>
              Min Confidence: <span style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{Math.round(minConf * 100)}%</span>
            </label>
            <input id="patterndetector-min-confidence" aria-labelledby="patterndetector-min-confidence-label"
              type="range"
              min={0}
              max={1}
              step={0.1}
              value={minConf}
              onChange={e => setMinConf(parseFloat(e.target.value))}
              style={{ width: 140, accentColor: 'var(--link)', cursor: 'pointer' }}
            />
          </div>

          {/* Scan button */}
          <button
            onClick={scan}
            disabled={loading}
            style={{ ...s.scanBtn, ...(loading ? s.scanBtnDisabled : {}) }}
          >
            {loading ? 'Scanning…' : <><ScanSearch size={14} strokeWidth={2} aria-hidden /> Scan</>}
          </button>
        </div></>}
    >
      {/* Header */}


      {/* Body */}
      {loading ? (
        <div style={s.center}>
          <div style={s.spinner} />
          <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', marginTop: 'var(--space-12)' }}>Scanning patterns…</span>
        </div>
      ) : error ? (
        <div style={{ ...s.center, gap: 'var(--space-12)' }}>
          <span style={{ color: 'var(--loss)', fontSize: 'var(--fs-body)'}}><AlertTriangle size="1em" aria-hidden /> {error}</span>
          <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
            <button onClick={scan} style={s.retryBtn}>Retry</button>
            {alternatives.map((tf) => (
              <button key={tf} onClick={() => setTimeframe(tf)} style={s.retryBtn}>
                Scan {tf} instead
              </button>
            ))}
          </div>
        </div>
      ) : data ? (
        (data.patterns ?? []).length === 0 ? (
          data.note ? (
            /* Detection never ran — say so, rather than reporting a clean negative. */
            <div style={s.center}>
              <span style={{ marginBottom: 'var(--space-12)' }}><TrendingDown size={32} aria-hidden /></span>
              <p style={{ color: 'var(--warn)', fontSize: 'var(--fs-body)', textAlign: 'center', maxWidth: 460, lineHeight: 1.7 }}>
                Insufficient price history for{' '}
                <strong style={{ color: 'var(--warn)' }}>{data.symbol}</strong> / {timeframe}
                {typeof data.bars === 'number' ? ` — only ${data.bars} bar${data.bars === 1 ? '' : 's'}` : ''}.
              </p>
              <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', textAlign: 'center', maxWidth: 460, lineHeight: 1.7 }}>
                {data.note}
              </p>
              {alternatives.length > 0 && (
                <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', textAlign: 'center', maxWidth: 460, lineHeight: 1.7 }}>
                  Intraday timeframes need a live data feed. The daily gold history ships with
                  this deployment and needs no feed:
                </p>
              )}
              <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
                <button onClick={scan} style={s.retryBtn}>Retry</button>
                {alternatives.map((tf) => (
                  <button key={tf} onClick={() => setTimeframe(tf)} style={s.retryBtn}>
                    Scan {tf} instead
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div style={s.center}>
              <span style={{ marginBottom: 'var(--space-12)' }}><Search size={32} aria-hidden /></span>
              <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', textAlign: 'center', maxWidth: 420, lineHeight: 1.7 }}>
                No patterns detected above{' '}
                <strong style={{ color: 'var(--text-dim)' }}>{Math.round(minConf * 100)}%</strong>{' '}
                confidence threshold. Try lowering the threshold or switching timeframe.
              </p>
            </div>
          )
        ) : (
          <div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-16)' }}>
              Found <strong style={{ color: 'var(--text-dim)' }}>{data.count}</strong> pattern{data.count !== 1 ? 's' : ''} on{' '}
              <strong style={{ color: 'var(--text-dim)' }}>{data.symbol}</strong> / {timeframe}
            </div>
            <div style={s.grid}>
              {(data.patterns ?? []).map((p, i) => (
                <PatternCard key={`${p.pattern_type}-${p.start_index}-${i}`} pattern={p} symbol={symbol} onTrade={handleTrade} />
              ))}
            </div>
          </div>
        )
      ) : null}
      <RelatedPages
        links={[
          { to: '/ai-chart', label: 'Charts', hint: 'See the pattern on the chart', icon: BarChart3 },
          { to: '/trade', label: 'Trading ticket', hint: 'Act on a detected pattern', icon: Cpu },
          { to: '/signals', label: 'Signal feed', hint: 'What the model is publishing', icon: Radar },
          { to: '/journal', label: 'Trade journal', hint: 'Whether patterns worked for you', icon: BookOpen },
        ]}
      />

    </PageShell>
  );
};

// ─── Styles ───────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:    { minHeight: '100vh', background: 'var(--surface)', color: 'var(--text-strong)', fontFamily: "'Inter',system-ui,sans-serif", padding: 'var(--space-24)' },
  header:  { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 'var(--space-28)', flexWrap: 'wrap', gap: 'var(--space-20)' },
  title:   { fontSize: 'var(--fs-hero)', fontWeight: 700, margin: 0 },
  subtitle:{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 'var(--space-4)' },

  controls: { display: 'flex', alignItems: 'flex-end', gap: 'var(--space-20)', flexWrap: 'wrap' },
  controlGroup: { display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' },
  controlLabel: { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', fontWeight: 600 },

  select: {
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6,
    color: 'var(--text-strong)', fontSize: 'var(--fs-body)', padding: '6px 10px', cursor: 'pointer',
    outline: 'none',
  },

  tfBtn: {
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6,
    color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: '5px 9px', cursor: 'pointer',
    fontWeight: 500,
  },
  tfBtnActive: { background: 'var(--link)', border: '1px solid var(--info)', color: 'var(--accent-ink)' },

  scanBtn: {
    background: 'var(--link)', border: 'none', borderRadius: 8,
    color: 'var(--accent-ink)', fontSize: 'var(--fs-body)', fontWeight: 600,
    padding: '9px 22px', cursor: 'pointer', whiteSpace: 'nowrap',
  },
  scanBtnDisabled: { opacity: 0.6, cursor: 'not-allowed' },

  retryBtn: {
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6,
    color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '6px 18px',
  },

  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(320px,1fr))', gap: 'var(--space-20)' },

  card: { background: 'var(--raised)', borderRadius: 12, padding: 'var(--space-22)', border: '1px solid var(--border-strong)' },

  priceCell:  { background: 'var(--surface)', borderRadius: 8, padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' },
  priceLabel: { fontSize: 'var(--fs-label)', color: 'var(--text-faint)', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.05em' },
  priceVal:   { fontSize: 'var(--fs-body)', fontWeight: 700 },

  center: { display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: 'var(--space-64)', gap: 'var(--space-8)' },
  spinner: {
    width: 32, height: 32,
    border: '3px solid var(--border-strong)',
    borderTopColor: 'var(--link)',
    borderRadius: '50%',
    animation: 'spin 0.8s linear infinite',
  },
  navBtn: {
    background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 7,
    color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600,
    padding: '6px 14px', fontFamily: 'inherit',
  },
};

export default PatternDetector;
