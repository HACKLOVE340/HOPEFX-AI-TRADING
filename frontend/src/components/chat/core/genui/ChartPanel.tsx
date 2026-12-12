/**
 * GUI-003 ChartPanel: candlesticks from the card's own validated bars.
 *
 * Changing the timeframe or symbol re-reads the SAME read-only route the
 * trading pages read (`tradingApi.ohlcv`, as the signed-in user), never a
 * model. Times go through `lib/chartTime.toUTCSeconds`, quality through
 * `lib/barQuality.assessBars`, and a series the chart cannot take (duplicate or
 * unordered times) is refused with the reason rather than drawn wrong. Canvas
 * colours are read from the tokens at runtime: a canvas is not the cascade.
 */
import React, { useEffect, useRef, useState } from 'react';
import { CandlestickSeries, LineSeries, createChart, type IChartApi, type UTCTimestamp } from 'lightweight-charts';
import { tradingApi } from '../../../../hooks/useApi';
import { assessBars, type RawBar } from '../../../../lib/barQuality';
import { toUTCSeconds } from '../../../../lib/chartTime';
import { tokenColor } from '../../../../lib/tokenColor';
import type { Metric } from './descriptor';
import { MetricGrid } from './cards';
import { shortTime } from './format';

interface Candle { t: number; o: number; h: number; l: number; c: number }
interface Controls { timeframes: string[]; symbols: string[]; selected_timeframe?: string | null; selected_symbol?: string | null }

interface View {
  candles: Candle[];
  symbol: string | null;
  timeframe: string | null;
  endpoint: string | null;
  readAt: string | null;
  notice: string | null;
  error: string | null;
  loading: boolean;
}

const VIEW_KEY = (id: string) => `genui:chart:${id}`;

function readSavedChoice(id: string): { symbol?: string; timeframe?: string } {
  try {
    return JSON.parse(sessionStorage.getItem(VIEW_KEY(id)) ?? '{}') as { symbol?: string; timeframe?: string };
  } catch {
    return {};
  }
}

/** Route bars → candles the chart accepts, or the reason it cannot. */
/** What the bars' own `source` fields say, in the server's vocabulary (`ai/live_provenance.py`). */
export function sourceWarning(bars: unknown[]): string | null {
  const sources = bars.map(b => String((b as Record<string, unknown>)?.source ?? 'unknown').toLowerCase());
  const historical = bars.some(b => (b as Record<string, unknown>)?.historical_only === true);
  if (sources.some(s => ['synthetic', 'simulated', 'mock', 'static price'].some(m => s.includes(m)))) {
    return 'The data behind this chart is synthetic. It is not a market price.';
  }
  if (historical || sources.some(s => s !== 'live_feed')) {
    return `Source ${[...new Set(sources)].join(', ')}: not a live price.`;
  }
  return null;
}

export function toCandles(bars: unknown): { candles: Candle[]; reason: string | null; notice: string | null } {
  if (!Array.isArray(bars) || bars.length === 0) return { candles: [], reason: 'the endpoint returned no bars', notice: null };
  const raw: RawBar[] = bars.map(b => {
    const r = (b ?? {}) as Record<string, unknown>;
    return {
      time: toUTCSeconds(r.timestamp as number | string),
      open: Number(r.open), high: Number(r.high), low: Number(r.low), close: Number(r.close),
    };
  });
  // Normalize arrival order before validating, but do not hide duplicates: the
  // chart library requires ascending unique times and the operator deserves to
  // know when the source sent more than one candle for the same instant.
  const ordered = [...raw].sort((a, b) => a.time - b.time);
  const quality = assessBars(ordered);
  if (!quality.usable) {
    return {
      candles: [],
      reason: quality.notice ?? 'the bar series is not usable',
      notice: quality.notice,
    };
  }
  const usable = ordered.filter(b => [b.time, b.open, b.high, b.low, b.close].every(Number.isFinite));
  // Quality has already refused duplicate timestamps; the map now just creates
  // the chart's timestamp-keyed representation without hiding source defects.
  const byTime = new Map<number, Candle>();
  for (const b of usable) byTime.set(b.time, { t: b.time, o: b.open, h: b.high, l: b.low, c: b.close });
  const candles = [...byTime.values()].sort((a, b) => a.t - b.t);
  if (candles.length === 0) return { candles: [], reason: 'no bar had a usable time and price', notice: quality.notice };
  const notices = [sourceWarning(bars), quality.notice].filter(Boolean);
  return { candles, reason: null, notice: notices.length ? notices.join(' ') : null };
}

function ChartCanvas({ candles, label }: { candles: Candle[]; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const chart = createChart(el, {
      layout: { background: { color: tokenColor('--chat-bubble-ai') }, textColor: tokenColor('--chat-meta') },
      grid: { vertLines: { color: tokenColor('--border') }, horzLines: { color: tokenColor('--border') } },
      rightPriceScale: { borderColor: tokenColor('--border') },
      timeScale: { borderColor: tokenColor('--border') },
      width: el.clientWidth || 320,
      height: 200,
    });
    const series = chart.addSeries(CandlestickSeries, {
      upColor: tokenColor('--gain'), downColor: tokenColor('--loss'),
      wickUpColor: tokenColor('--gain'), wickDownColor: tokenColor('--loss'), borderVisible: false,
    });
    series.setData(candles.map(c => ({ time: c.t as UTCTimestamp, open: c.o, high: c.h, low: c.l, close: c.c })));
    chart.timeScale().fitContent();
    chartRef.current = chart;
    const ro = new ResizeObserver(() => { if (ref.current) chart.applyOptions({ width: ref.current.clientWidth }); });
    ro.observe(el);
    return () => { ro.disconnect(); chart.remove(); chartRef.current = null; };
  }, [candles]);
  const last = candles[candles.length - 1];
  return (
    <div
      ref={ref}
      role="img"
      aria-label={`${label}: ${candles.length} candles${last ? `, last close ${last.c}` : ''}`}
      style={{ width: '100%', minHeight: 200 }}
    />
  );
}

type LinePoint = { t: number; v: number };

/** A line series (the equity curve): the server's points, drawn as sent. */
function LineCanvas({ points, label }: { points: LinePoint[]; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const chart = createChart(el, {
      layout: { background: { color: tokenColor('--chat-bubble-ai') }, textColor: tokenColor('--chat-meta') },
      grid: { vertLines: { color: tokenColor('--border') }, horzLines: { color: tokenColor('--border') } },
      rightPriceScale: { borderColor: tokenColor('--border') },
      timeScale: { borderColor: tokenColor('--border') },
      width: el.clientWidth || 320,
      height: 200,
    });
    const series = chart.addSeries(LineSeries, { color: tokenColor('--chat-accent'), lineWidth: 2 });
    series.setData(points.map(p => ({ time: p.t as UTCTimestamp, value: p.v })));
    chart.timeScale().fitContent();
    const ro = new ResizeObserver(() => { if (ref.current) chart.applyOptions({ width: ref.current.clientWidth }); });
    ro.observe(el);
    return () => { ro.disconnect(); chart.remove(); };
  }, [points]);
  const last = points[points.length - 1];
  return (
    <div
      ref={ref}
      role="img"
      aria-label={`${label}: ${points.length} points${last ? `, last ${last.v}` : ''}`}
      style={{ width: '100%', minHeight: 200 }}
    />
  );
}

export function ChartPanelBody({ id, props }: { id: string; props: Record<string, unknown> }) {
  const series = (props.series as { candles?: Candle[]; points?: LinePoint[]; label?: string; kind?: string }[]) ?? [];
  const first = series[0];
  if (first && first.kind !== 'candlestick' && Array.isArray(first.points)) {
    return <LineBody points={first.points} label={first.label ?? 'Series'} props={props} />;
  }
  return <CandleBody id={id} props={props} series={series} />;
}

function LineBody({ points, label, props }: { points: LinePoint[]; label: string; props: Record<string, unknown> }) {
  return (
    <>
      {points.length > 0 && <LineCanvas points={points} label={label} />}
      {Array.isArray(props.summary) && (
        <div style={{ marginTop: 'var(--sp-2)' }}><MetricGrid metrics={props.summary as Metric[]} /></div>
      )}
      {Array.isArray(props.warnings) && (props.warnings as string[]).map((w, i) => (
        <p key={i} role="status" style={{ margin: 'var(--sp-1) 0 0', color: 'var(--warn)' }}>{w}</p>
      ))}
    </>
  );
}

function CandleBody({ id, props, series }: { id: string; props: Record<string, unknown>; series: { candles?: Candle[] }[] }) {
  const controls = (props.controls as Controls | null) ?? null;
  const [view, setView] = useState<View>({
    candles: series[0]?.candles ?? [],
    symbol: (props.symbol as string) ?? null,
    timeframe: (props.timeframe as string) ?? null,
    endpoint: null, readAt: null, notice: null, error: null, loading: false,
  });

  const load = async (symbol: string, timeframe: string) => {
    setView(v => ({ ...v, loading: true, error: null, symbol, timeframe }));
    try { sessionStorage.setItem(VIEW_KEY(id), JSON.stringify({ symbol, timeframe })); } catch { /* storage is a convenience */ }
    try {
      const res = await tradingApi.ohlcv(symbol, timeframe, 60);
      const { candles, reason, notice } = toCandles(res.data);
      setView(v => ({
        ...v, loading: false, candles, notice, error: reason ? `Unavailable, because ${reason}.` : null,
        endpoint: `/api/trading/ohlcv/${symbol}`, readAt: new Date().toISOString(),
      }));
    } catch (err) {
      const status = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response?.status;
      const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
      setView(v => ({
        ...v, loading: false, candles: [], notice: null,
        error: `Unavailable, because ${typeof detail === 'string' ? detail : status ? `the route answered ${status}` : 'the request failed'}.`,
        endpoint: `/api/trading/ohlcv/${symbol}`, readAt: new Date().toISOString(),
      }));
    }
  };

  // Restore a choice made before a refresh or navigation.
  useEffect(() => {
    const saved = readSavedChoice(id);
    if (saved.symbol && saved.timeframe && (saved.symbol !== view.symbol || saved.timeframe !== view.timeframe)) {
      void load(saved.symbol, saved.timeframe);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const changed = view.readAt !== null;
  const label = `${view.symbol ?? ''} ${view.timeframe ?? ''}`.trim() || 'Chart';
  const selectStyle: React.CSSProperties = {
    background: 'var(--sunken)', color: 'var(--text)', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)',
    padding: 'var(--sp-1)',
  };
  return (
    <>
      {controls && (
        <div style={{ display: 'flex', gap: 'var(--sp-2)', flexWrap: 'wrap', marginBottom: 'var(--sp-2)' }}>
          <label style={{ display: 'flex', gap: 'var(--sp-1)', alignItems: 'center' }}>
            <span style={{ color: 'var(--chat-meta)' }}>Symbol</span>
            <select style={selectStyle} value={view.symbol ?? ''} disabled={view.loading}
              onChange={e => void load(e.target.value, view.timeframe ?? '1d')}>
              {controls.symbols.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <label style={{ display: 'flex', gap: 'var(--sp-1)', alignItems: 'center' }}>
            <span style={{ color: 'var(--chat-meta)' }}>Timeframe</span>
            <select style={selectStyle} value={view.timeframe ?? ''} disabled={view.loading}
              onChange={e => void load(view.symbol ?? 'XAUUSD', e.target.value)}>
              {controls.timeframes.map(t => <option key={t} value={t}>{t}</option>)}
            </select>
          </label>
          {view.loading && <span role="status" style={{ color: 'var(--chat-meta)' }}>Reading {label}…</span>}
        </div>
      )}
      {view.error ? (
        <p role="status" style={{ margin: 0, color: 'var(--warn)' }}>{view.error}</p>
      ) : view.candles.length > 0 ? (
        <ChartCanvas candles={view.candles} label={label} />
      ) : null}
      {!changed && Array.isArray(props.summary) && (
        <div style={{ marginTop: 'var(--sp-2)' }}><MetricGrid metrics={props.summary as Metric[]} /></div>
      )}
      {!changed && Array.isArray(props.warnings) && (props.warnings as string[]).map((w, i) => (
        <p key={i} role="status" style={{ margin: 'var(--sp-1) 0 0', color: 'var(--warn)' }}>{w}</p>
      ))}
      {changed && view.notice && <p role="status" style={{ margin: 'var(--sp-1) 0 0', color: 'var(--warn)' }}>{view.notice}</p>}
      {changed && (
        <p style={{ margin: 'var(--sp-1) 0 0', color: 'var(--chat-meta)', fontSize: 'var(--fs-micro)' }}>
          Re-read GET {view.endpoint} at {shortTime(view.readAt)}, as you.
        </p>
      )}
    </>
  );
}
