/**
 * components/charts/AIChart.tsx
 * AI-overlaid candlestick chart using lightweight-charts v4.
 *
 * Features:
 *   - Candlestick + volume histogram + MA20 overlay
 *   - AI analysis overlay: entry zone, stop-loss, take-profit, key levels
 *   - Market regime badge + direction/confidence in the header
 *   - Auto-run analysis when OHLCV data loads (optional)
 *   - Manual re-run button with cooldown
 *
 * Wires to:
 *   GET  /api/trading/ohlcv/{symbol}
 *   POST /api/trading/ai-analysis
 *   GET  /api/trading/regime
 */

import React, {
  useEffect, useRef, useState, useCallback, useMemo,
} from 'react'
import { tokenColor } from '../../lib/tokenColor';
import {
  createChart, IChartApi, ISeriesApi,
  CandlestickSeries, LineSeries, HistogramSeries, LineStyle,
} from 'lightweight-charts';
import type { UTCTimestamp } from 'lightweight-charts';
import { useStore, selectIsAuth, useHasHydrated, selectPrice } from '../../store';
import { tradingApi } from '../../hooks/useApi';
import { ohlcvLimitFor } from '../../features/chart-bot/services/chart-api';
import { cn, fmtPrice, extractApiError } from '../../lib/utils';
import type { PriceTick } from '../../types';
import { toUTCSeconds as toUTC } from '../../lib/chartTime';
import { assessBars } from '../../lib/barQuality';
import { provenanceOf, describeProvenance } from '../../lib/chartCoverage';
import { AlertTriangle, Zap } from 'lucide-react';

// ── Types ─────────────────────────────────────────────────────────────────────

interface OHLCVCandle {
  timestamp: number | string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

interface AIResult {
  direction: string;
  confidence: number;
  reasoning: string;
  entry_zone?: [number, number];
  stop_loss?: number;
  take_profit?: number;
  key_levels?: number[];
  regime?: string;
}

interface AIChartProps {
  symbol:        string;
  timeframe?:    string;
  height?:       number;
  autoAnalyze?:  boolean;
  showBranding?: boolean;
  className?:    string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function apiSym(s: string) { return s.replace('/', '_'); }


function regimeColor(r?: string): string {
  if (!r) return tokenColor('--text-muted');
  const l = r.toLowerCase();
  if (l.includes('bull') || l.includes('trend_up'))   return tokenColor('--bull');
  if (l.includes('bear') || l.includes('trend_down')) return tokenColor('--bear');
  if (l.includes('range') || l.includes('chop'))      return '#ffb800';
  return tokenColor('--accent');
}

function dirColor(d?: string): string {
  if (d === 'long')  return tokenColor('--bull');
  if (d === 'short') return tokenColor('--bear');
  return tokenColor('--text-muted');
}

function confColor(c: number): string {
  if (c >= 0.75) return tokenColor('--bull');
  if (c >= 0.55) return '#ffb800';
  return '#ff6b35';
}

function computeMA(candles: OHLCVCandle[], period: number): { time: UTCTimestamp; value: number }[] {
  return candles.flatMap((candle, i, arr) => {
    if (i < period - 1) return [];
    const avg = arr.slice(i - period + 1, i + 1).reduce((s, x) => s + x.close, 0) / period;
    return [{ time: toUTC(candle.timestamp), value: avg }];
  });
}

// ── AI overlay badge ──────────────────────────────────────────────────────────

function AIBadge({ result }: { result: AIResult }) {
  const dc = dirColor(result.direction);
  const cc = confColor(result.confidence);
  return (
    <div className="flex items-center gap-[var(--sp-3)] flex-wrap">
      <span
        className="text-[11px] font-bold uppercase px-[var(--sp-2)] py-[var(--pad-chip-y)] rounded border"
        style={{ color: dc, borderColor: `${dc}40`, backgroundColor: `${dc}15` }}
      >
        {result.direction === 'long' ? '▲ LONG' : result.direction === 'short' ? '▼ SHORT' : '◆ NEUTRAL'}
      </span>
      <span className="text-[11px] font-bold tabular-nums" style={{ color: cc }}>
        {(result.confidence * 100).toFixed(0)}%
      </span>
      {result.regime && (
        <span
          className="text-[10px] font-semibold uppercase px-[var(--sp-2)] py-[var(--pad-chip-y)] rounded"
          style={{
            color:           regimeColor(result.regime),
            backgroundColor: `${regimeColor(result.regime)}15`,
          }}
        >
          {result.regime}
        </span>
      )}
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export function AIChart({
  symbol,
  timeframe    = '1h',
  height       = 360,
  autoAnalyze  = true,
  showBranding = false,
  className,
}: AIChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef     = useRef<IChartApi | null>(null);
  const candleRef    = useRef<ISeriesApi<'Candlestick'> | null>(null);
  // Newest bar time currently in the candle series. Guards the live-tick
  // update() against "Cannot update oldest data" after a timeframe switch.
  const lastBarTimeRef = useRef<number | null>(null);
  const volRef       = useRef<ISeriesApi<'Histogram'> | null>(null);
  const maRef        = useRef<ISeriesApi<'Line'> | null>(null);
  const rafRef       = useRef<number>(0);
  // A slower response for a prior symbol/timeframe must never overwrite the
  // current panel. This also orders periodic refreshes within one key.
  const ohlcvRequestRef = useRef(0);
  const ohlcvInFlightRef = useRef(false);

  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  // F9-01: `selectPrice(symbol)` rather than the whole `prices` map. `setPrice`
  // gives the map a new identity on every tick of every instrument, so a
  // whole-map subscriber re-renders for symbols it never shows.
  const tickForSymbol = useStore(selectPrice(symbol));
  const tick     = tickForSymbol as PriceTick | undefined;

  const [aiResult,       setAiResult]       = useState<AIResult | null>(null);
  const [loading,        setLoading]        = useState(true);
  const [analyzing,      setAnalyzing]      = useState(false);
  const [chartError,     setChartError]     = useState<string | null>(null);
  /*
   * What the bars that DID arrive are worth. `chartError` covers "nothing
   * came" — the endpoint's 503, which already names the symbol, the timeframe
   * and the feed to configure. This covers "these are not candles": measured
   * on the daily series this chart can serve with no live feed, 62 of 500 bars
   * have no body or no wicks, and it drew them as though the market had been
   * still. See `lib/barQuality.ts`.
   *
   * State rather than a memo here, unlike the chart-bot charts: this component
   * fetches into a ref inside an effect rather than holding the bars in React,
   * so there is nothing to derive from.
   */
  const [barNotice, setBarNotice] = useState<string | null>(null);
  const [aiError,        setAiError]        = useState<string | null>(null);
  const [candles,        setCandles]        = useState<OHLCVCandle[]>([]);
  const [lastAnalyzedAt, setLastAnalyzedAt] = useState<string | null>(null);

  // ── Chart initialisation (mount once) ─────────────────────────────────────

  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      layout:    { background: { color: tokenColor('--bg') }, textColor: tokenColor('--text-muted') },
      grid:      { vertLines: { color: tokenColor('--surface') }, horzLines: { color: tokenColor('--surface') } },
      rightPriceScale: { borderColor: tokenColor('--border') },
      timeScale: { borderColor: tokenColor('--border'), timeVisible: true, secondsVisible: false },
      crosshair: { mode: 1 },
      width:  containerRef.current.clientWidth,
      height,
    });

    const candle = chart.addSeries(CandlestickSeries, {
      upColor: tokenColor('--bull'), downColor: tokenColor('--bear'),
      borderUpColor: tokenColor('--bull'), borderDownColor: tokenColor('--bear'),
      wickUpColor: tokenColor('--bull'), wickDownColor: tokenColor('--bear'),
    });

    const vol = chart.addSeries(HistogramSeries, {
      color: tokenColor('--border'),
      priceFormat: { type: 'volume' },
      priceScaleId: 'vol',
    });
    chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.85, bottom: 0 } });

    const ma = chart.addSeries(LineSeries, {
      color: tokenColor('--link'),
      lineWidth: 1,
      priceLineVisible: false,
    });

    chartRef.current  = chart;
    candleRef.current = candle;
    volRef.current    = vol;
    maRef.current     = ma;

    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (containerRef.current && chartRef.current) {
          chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
        }
      });
    });
    if (containerRef.current) ro.observe(containerRef.current);

    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
      chartRef.current  = null;
      candleRef.current = null;
      volRef.current    = null;
      maRef.current     = null;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Load OHLCV on symbol/timeframe change + periodic refresh ──────────────

  const loadOhlcv = useCallback((initial = false) => {
    if (!candleRef.current || !hydrated || !isAuth) return;
    // Never let a periodic refresh supersede a still-pending initial load or
    // overlap another refresh; otherwise the initial spinner can be stranded.
    if (!initial && ohlcvInFlightRef.current) return;
    const requestId = ++ohlcvRequestRef.current;
    ohlcvInFlightRef.current = true;
    if (initial) {
      setLoading(true);
      setChartError(null);
      setAiResult(null);
      setBarNotice(null);
      setCandles([]);
      lastBarTimeRef.current = null;
      candleRef.current.setData([]);
      volRef.current?.setData([]);
      maRef.current?.setData([]);
    }

    // Load a meaningful history window per timeframe (e.g. ~1500 bars on 1h,
    // 8000 on daily) instead of a fixed 300 bars, which only covered ~12 days
    // of 1h candles — the "short history" the user saw on the chart.
    tradingApi.ohlcv(symbol, timeframe, ohlcvLimitFor(timeframe))
      .then((r) => {
        if (requestId !== ohlcvRequestRef.current) return;
        const raw  = r.data as OHLCVCandle[] | { data?: OHLCVCandle[] };
        const data = Array.isArray(raw) ? raw : (raw.data ?? []);
        if (!data.length) {
          candleRef.current?.setData([]);
          volRef.current?.setData([]);
          maRef.current?.setData([]);
          lastBarTimeRef.current = null;
          setCandles([]);
          setBarNotice(null);
          setChartError('No OHLCV data returned for this symbol and timeframe.');
          return;
        }

        // Keep malformed timestamps in the assessed input so quality validation
        // can refuse the series with a visible explanation; never silently drop
        // a bad bar and make the remainder look like a complete history.
        const sorted = [...data]
          .sort((a, b) => toUTC(a.timestamp) - toUTC(b.timestamp));
        const quality = assessBars(sorted.map((c) => ({
          time: toUTC(c.timestamp), open: c.open, high: c.high, low: c.low, close: c.close, volume: c.volume,
        })));
        if (!quality.usable) {
          candleRef.current?.setData([]);
          volRef.current?.setData([]);
          maRef.current?.setData([]);
          setCandles([]);
          setBarNotice(null);
          setChartError(quality.notice ?? 'Chart data is not usable');
          return;
        }
        setChartError(null);
        setCandles(sorted);

        // Record the newest bar now in the series. The live-tick effect below
        // compares against this before calling update(), because
        // lightweight-charts rejects an update older than the series' last bar
        // with "Cannot update oldest data" — which is what happens on a
        // timeframe switch: setData() replaces the series while the tick effect
        // still closes over the previous `candles`.
        const newest = sorted.length > 0 ? sorted[sorted.length - 1] : undefined;
        lastBarTimeRef.current = newest ? toUTC(newest.timestamp) : null;

        const qualityNotice = assessBars(sorted.map((c) => ({
          time: toUTC(c.timestamp),
          open: c.open, high: c.high, low: c.low, close: c.close, volume: c.volume,
        }))).notice;
        // The server annotates bundled bars `historical_only` with the `as_of`
        // of the export. Prefer that to guessing from the bar's age: an export
        // that ended this morning is still history, and a quiet market can leave
        // a genuinely live hourly bar hours behind. The age check stays as the
        // fallback for sources that do not annotate.
        const annotated = describeProvenance(provenanceOf(sorted));
        const aged = newest && Date.now() / 1000 - toUTC(newest.timestamp) > 7 * 86400
          ? `Historical data ends ${new Date(toUTC(newest.timestamp) * 1000).toISOString().slice(0, 10)} — not a current quote.` : null;
        const historyNote = annotated ?? aged;
        setBarNotice([historyNote, qualityNotice].filter(Boolean).join(' ') || null);

        candleRef.current!.setData(sorted.map((c) => ({
          time: toUTC(c.timestamp),
          open: c.open, high: c.high, low: c.low, close: c.close,
        })));

        volRef.current?.setData(sorted.map((c) => ({
          time:  toUTC(c.timestamp),
          value: c.volume ?? 0,
          color: c.close >= c.open ? '#00e67630' : '#ff174430',
        })));

        maRef.current?.setData(computeMA(sorted, 20));

        if (initial) {
          chartRef.current?.timeScale().fitContent();
          chartRef.current?.timeScale().scrollToRealTime();
        }
      })
      .catch((err) => {
        if (requestId !== ohlcvRequestRef.current) return;
        if (!initial) {
          // Keep the last successful series, but never imply the silent refresh
          // succeeded: tell the operator the chart may now be stale.
          setBarNotice('Chart refresh failed; showing the last successful bars, which may be stale.');
          return;
        }
        candleRef.current?.setData([]);
        volRef.current?.setData([]);
        maRef.current?.setData([]);
        lastBarTimeRef.current = null;
        setCandles([]);
        setChartError(extractApiError(err, 'Failed to load chart'));
        setBarNotice(null);
      })
      .finally(() => {
        if (requestId === ohlcvRequestRef.current) {
          ohlcvInFlightRef.current = false;
          if (initial) setLoading(false);
        }
      });
  }, [symbol, timeframe, hydrated, isAuth]);

  useEffect(() => {
    loadOhlcv(true);
    // Refresh candles every 30s to pick up new bars without a full reload
    const refreshTimer = setInterval(() => loadOhlcv(false), 30_000);
    return () => {
      clearInterval(refreshTimer);
      ohlcvRequestRef.current += 1;
      ohlcvInFlightRef.current = false;
    };
  }, [loadOhlcv]);

  // ── Live tick update — updates the current candle's close in real time ───

  useEffect(() => {
    // Use the last historical bar's open time so the tick updates the current
    // candle rather than creating a phantom future candle.
    const last = candles[candles.length - 1];
    if (!tick || !candleRef.current || !last) return;
    // A demo seed is not a market observation. Nor may a current quote rewrite
    // the last candle of a bundled CSV that ended months ago.
    if (tick.paper_only || tick.source === 'simulated') return;

    const barTime = toUTC(last.timestamp);
    const barSeconds: Record<string, number> = { '1m': 60, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600, '4h': 14400, '1d': 86400, '1w': 604800 };
    if (tick.timestamp / 1000 - barTime > (barSeconds[timeframe] ?? 3600) * 2) return;

    // lightweight-charts throws "Cannot update oldest data" if the update is
    // older than the series' newest bar. That happens on a timeframe switch:
    // setData() replaces the series, but this effect still closes over the
    // previous `candles`, so it tries to update a bar that no longer exists in
    // the new series. Skip rather than throw — the next OHLCV refresh brings
    // this effect back in sync.
    if (!Number.isFinite(barTime)) return;
    if (lastBarTimeRef.current !== null && barTime < lastBarTimeRef.current) return;

    const mid = tick.mid ?? ((tick.bid + tick.ask) / 2);
    candleRef.current.update({
      time:  barTime,
      open:  last.open,
      high:  Math.max(last.high, tick.ask),
      low:   Math.min(last.low,  tick.bid),
      close: mid,
    });
  }, [tick, candles, timeframe]);

  // ── Apply AI overlays as price lines ─────────────────────────────────────

  type PriceLine = ReturnType<NonNullable<typeof candleRef.current>['createPriceLine']>;
  const priceLinesRef = useRef<PriceLine[]>([]);

  useEffect(() => {
    if (!candleRef.current) return;

    // Clear previous overlays
    priceLinesRef.current.forEach((pl) => {
      try { candleRef.current!.removePriceLine(pl); } catch { /* already removed */ }
    });
    priceLinesRef.current = [];

    if (!aiResult) return;

    const addLine = (
      price:   number,
      color:   string,
      title:   string,
      style:   LineStyle = LineStyle.Dashed,
    ) => {
      if (!candleRef.current || !price) return;
      const pl = candleRef.current.createPriceLine({
        price,
        color,
        lineWidth: 1,
        lineStyle: style,
        axisLabelVisible: true,
        title,
      });
      priceLinesRef.current.push(pl);
    };

    if (aiResult.stop_loss)   addLine(aiResult.stop_loss,   tokenColor('--bear'), 'SL');
    if (aiResult.take_profit) addLine(aiResult.take_profit, tokenColor('--bull'), 'TP');

    if (aiResult.entry_zone) {
      addLine(aiResult.entry_zone[0], '#ffb800', 'Entry Lo', LineStyle.Dotted);
      addLine(aiResult.entry_zone[1], '#ffb800', 'Entry Hi', LineStyle.Dotted);
    }

    aiResult.key_levels?.forEach((lvl, i) => {
      addLine(lvl, tokenColor('--text-muted'), `L${i + 1}`, LineStyle.Dotted);
    });
  }, [aiResult]);

  // ── Run AI analysis ────────────────────────────────────────────────────────

  const runAnalysis = useCallback(async () => {
    setAnalyzing(true);
    setAiError(null);
    try {
      const r = await tradingApi.aiAnalysis({
        symbol:    apiSym(symbol),
        price:     tick?.mid ?? tick?.ask ?? 0,
        timeframe,
      });
      setAiResult(r.data as AIResult);
      setLastAnalyzedAt(new Date().toLocaleTimeString());
    } catch (e: unknown) {
      setAiError(extractApiError(e, 'AI analysis failed'));
    } finally {
      setAnalyzing(false);
    }
  }, [symbol, tick, timeframe]);

  // Auto-analyze once OHLCV data is loaded
  useEffect(() => {
    if (autoAnalyze && candles.length > 0 && !aiResult && !analyzing) {
      runAnalysis();
    }
  }, [candles.length]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── OHLC stats from latest candle ─────────────────────────────────────────

  const stats = useMemo(() => {
    const last = candles[candles.length - 1];
    // Bind then guard: a non-zero length does not narrow candles[n] (audit #38).
    if (!last) return null;
    const prev = candles.length > 1 ? candles[candles.length - 2] : null;
    const chg  = prev ? ((last.close - prev.close) / prev.close) * 100 : 0;
    return { last, chg };
  }, [candles]);

  return (
    <div className={cn('flex flex-col bg-[var(--surface)] border border-[var(--border)] rounded-lg overflow-hidden', className)}>

      {/* ── Header ─────────────────────────────────────────────────── */}
      <div className="flex items-center gap-[var(--sp-3)] px-[var(--sp-4)] py-[var(--sp-3)] border-b border-[var(--border)] flex-wrap">

        {showBranding && (
          <>
            <span className="text-[11px] font-bold text-[var(--accent)] tracking-widest">HOPEFX</span>
            <div className="w-px h-3 bg-[var(--border)]" />
          </>
        )}

        <span className="text-[12px] font-bold text-[var(--text-strong)]">{symbol}</span>
        <span className="text-[10px] text-[var(--text-muted)] font-mono bg-[var(--border)] px-[var(--sp-2)] py-[var(--pad-chip-y)] rounded">
          {timeframe}
        </span>

        {/* OHLC stats */}
        {stats && (
          <div className="flex items-center gap-[var(--sp-4)] text-[10px] tabular-nums">
            <span className="text-[var(--text-muted)]">O <span className="text-[var(--text-dim)]">{fmtPrice(stats.last.open)}</span></span>
            <span className="text-[var(--text-muted)]">H <span className="text-[var(--bull)]">{fmtPrice(stats.last.high)}</span></span>
            <span className="text-[var(--text-muted)]">L <span className="text-[var(--bear)]">{fmtPrice(stats.last.low)}</span></span>
            <span className="text-[var(--text-muted)]">C <span className="text-[var(--text-strong)] font-semibold">{fmtPrice(stats.last.close)}</span></span>
            <span className={cn('font-semibold', stats.chg >= 0 ? 'text-[var(--bull)]' : 'text-[var(--bear)]')}>
              {stats.chg >= 0 ? '+' : ''}{stats.chg.toFixed(2)}%
            </span>
          </div>
        )}

        <div className="flex-1" />

        {/* AI result badge */}
        {aiResult && <AIBadge result={aiResult} />}

        {/* AI run button */}
        <button
          onClick={runAnalysis}
          disabled={analyzing || loading}
          title={lastAnalyzedAt ? `Last: ${lastAnalyzedAt}` : 'Run AI analysis'}
          className={cn(
            'flex items-center gap-[var(--sp-1)] px-[var(--sp-3)] py-[var(--sp-1)] rounded text-[10px] font-bold border transition-colors',
            'disabled:opacity-40 disabled:cursor-not-allowed',
            analyzing
              ? 'bg-accent-soft border-accent text-[var(--link)] animate-pulse'
              : 'bg-accent-soft border-accent text-[var(--link)] hover:bg-[var(--surface-hover)]',
          )}
        >
          {analyzing ? <><Zap size="1em" aria-hidden="true" /> …</> : <><Zap size="1em" aria-hidden="true" /> AI</>}
        </button>
      </div>

      {/* ── AI error ───────────────────────────────────────────────── */}
      {aiError && (
        <div className="px-[var(--sp-4)] py-[var(--sp-2)] text-[10px] text-[var(--bear)] bg-[var(--raised)] border-b border-[var(--bear)]/10">
          {aiError}
        </div>
      )}

      {/* ── Chart ──────────────────────────────────────────────────── */}
      {tick?.paper_only && (
        <div role="status" className="px-[var(--sp-4)] py-[var(--sp-1)] text-[10px] text-amber-400">
          Paper reference {fmtPrice(tick.mid)} — not live spot. Chart OHLC values are dated historical bars, not this reference.
        </div>
      )}
      <div className="relative" style={{ height }}>
        {(loading || analyzing) && (
          <div className="absolute inset-0 flex items-center justify-center bg-[var(--overlay)] z-10 pointer-events-none">
            <span className="text-[11px] text-[var(--text-muted)] animate-pulse">
              {loading ? 'Loading chart…' : 'Analysing…'}
            </span>
          </div>
        )}
        {chartError && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-[var(--sp-1)] z-20 bg-[var(--surface)]">
            <span className="text-[var(--bear)] text-[11px]"><AlertTriangle size="1em" aria-hidden /> {chartError}</span>
            <span className="text-[var(--text-muted)] text-[10px]">Connect a data feed or load historical data</span>
          </div>
        )}
        {/* Container always rendered so the chart canvas has a real size on init */}
        <div ref={containerRef} style={{ width: '100%', height }} />
      </div>
      {/* Beside the chart, not over it: these bars are still worth looking at,
          and an overlay would hide the thing it describes. */}
      {barNotice && !chartError && (
        <div role="status" className="px-[var(--sp-3)] pb-1 text-[10px] leading-snug text-[var(--warn)]">
          {barNotice}
        </div>
      )}

      {/* ── AI analysis text summary ────────────────────────────────── */}
      {aiResult?.reasoning && (
        <div className="px-[var(--sp-4)] py-[var(--sp-3)] border-t border-[var(--border)] flex flex-col gap-[var(--sp-1)]">
          <div className="flex items-center gap-[var(--sp-4)] text-[10px] tabular-nums flex-wrap">
            {aiResult.stop_loss && (
              <span className="text-[var(--text-muted)]">
                SL <span className="text-[var(--bear)] font-semibold">{fmtPrice(aiResult.stop_loss)}</span>
              </span>
            )}
            {aiResult.take_profit && (
              <span className="text-[var(--text-muted)]">
                TP <span className="text-[var(--bull)] font-semibold">{fmtPrice(aiResult.take_profit)}</span>
              </span>
            )}
            {aiResult.entry_zone && (
              <span className="text-[var(--text-muted)]">
                Entry{' '}
                <span className="text-warn font-semibold">
                  {fmtPrice(aiResult.entry_zone[0])} – {fmtPrice(aiResult.entry_zone[1])}
                </span>
              </span>
            )}
            {aiResult.stop_loss && aiResult.take_profit && (
              (() => {
                const mid  = aiResult.entry_zone
                  ? (aiResult.entry_zone[0] + aiResult.entry_zone[1]) / 2
                  : tick?.mid ?? 0;
                const risk = Math.abs(mid - aiResult.stop_loss);
                const rwd  = Math.abs(aiResult.take_profit - mid);
                const rr   = risk > 0 ? rwd / risk : 0;
                return (
                  <span className="text-[var(--text-muted)]">
                    R:R{' '}
                    <span className={cn('font-semibold', rr >= 2 ? 'text-[var(--bull)]' : 'text-warn')}>
                      1:{rr.toFixed(1)}
                    </span>
                  </span>
                );
              })()
            )}
          </div>
          <p className="text-[10px] text-[var(--text-muted)] leading-relaxed line-clamp-2">
            {aiResult.reasoning}
          </p>
        </div>
      )}
    </div>
  );
}

export default AIChart;
