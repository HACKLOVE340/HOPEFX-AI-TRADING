/**
 * CoreChart.tsx
 * Ultra-high-performance TradingView Lightweight Charts candlestick engine.
 * Features: real-time OHLCV, bid/ask spread overlay, volume delta bars,
 * AI signal markers, click-to-analyze, 60fps resize handling.
 */

import React, {
  useEffect, useRef, useCallback, useMemo, useState, memo,
} from 'react';
import {
  createChart,
  createSeriesMarkers,
  IChartApi,
  ISeriesApi,
  ISeriesMarkersPluginApi,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  CrosshairMode,
  PriceScaleMode,
  CandlestickData,
  HistogramData,
  LineData,
  MouseEventParams,
  SeriesMarker,
  Time,
} from 'lightweight-charts';
import { useChartBotStore } from '../store/chart-bot-store';
import { useOHLCV } from '../hooks/useChartData';
import { resolvePaint } from '../../../lib/tokenColor';
import { useTheme } from '../../../components/ThemeContext';
import { ohlcvLimitFor } from '../services/chart-api';
import { noDataReason, type OhlcvErrorLike } from '../utils/noDataReason';
import { ema, bollinger, rsi } from '../utils/indicators';
import { COLORS, canvasColor, CHART_DIMS, canvasPx } from '../utils/design-tokens';
import { fmtSpread } from '../../../lib/utils';
import { formatPrice, formatTime } from '../utils/formatters';
import type { OHLCVBar, MLSignal, SupportResistanceLevel, ChartPattern, ChartClickContext } from '../types';
import { toUTCSeconds as toUTC } from '../../../lib/chartTime';
import { assessBars } from '../../../lib/barQuality';
import { useChartCoverage } from '../../../hooks/useChartCoverage';
import { symbolChoices, timeframeChoices, type TimeframeChoice } from '../../../lib/chartCoverage';

// ─── Constants ────────────────────────────────────────────────────────────────
//
// The symbol and timeframe lists are fetched, not hardcoded, because both had
// drifted from what the deployment serves. `XAG/USD` was offered here and has
// neither an entry in the order allowlist nor a bundled export, so its panel
// could only ever answer 503 — one of the "symbols that did not have enough
// history". And `1M` was missing from the row entirely, while `1m`–`30m` sat in
// it despite the exports holding no minutes. See `lib/chartCoverage.ts`.

// Indicator toggles available in the toolbar.
type IndicatorKey = 'ema20' | 'ema50' | 'bb' | 'rsi';
const INDICATORS: { key: IndicatorKey; label: string }[] = [
  { key: 'ema20', label: 'EMA 20' },
  { key: 'ema50', label: 'EMA 50' },
  { key: 'bb',    label: 'BB' },
  { key: 'rsi',   label: 'RSI' },
];

// ─── Helpers ──────────────────────────────────────────────────────────────────


function barToCandle(b: OHLCVBar): CandlestickData {
  return { time: toUTC(b.time), open: b.open, high: b.high, low: b.low, close: b.close };
}

// ─── Crosshair Info Bar ───────────────────────────────────────────────────────

interface CrosshairInfo {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  change: number;
  changePct: number;
}

const CrosshairBar = memo(({ info, bid, ask }: { info: CrosshairInfo | null; bid: number; ask: number }) => {
  const spread = ask - bid;
  const s = styles;
  return (
    <div style={s.crosshairBar}>
      {info ? (
        <>
          <span style={s.chTime}>{info.time}</span>
          <span style={s.chLabel}>O <span style={s.chVal}>{formatPrice(info.open)}</span></span>
          <span style={s.chLabel}>H <span style={{ ...s.chVal, color: canvasColor(COLORS.profit.base) }}>{formatPrice(info.high)}</span></span>
          <span style={s.chLabel}>L <span style={{ ...s.chVal, color: canvasColor(COLORS.loss.base) }}>{formatPrice(info.low)}</span></span>
          <span style={s.chLabel}>C <span style={s.chVal}>{formatPrice(info.close)}</span></span>
          <span style={s.chLabel}>Vol <span style={s.chVal}>{info.volume.toFixed(0)}</span></span>
          <span style={{ ...s.chLabel, color: info.change >= 0 ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.loss.base) }}>
            {info.change >= 0 ? '+' : ''}{formatPrice(info.change)} ({info.changePct >= 0 ? '+' : ''}{info.changePct.toFixed(2)}%)
          </span>
        </>
      ) : (
        <>
          <span style={s.chLabel}>Bid <span style={{ ...s.chVal, color: canvasColor(COLORS.profit.base) }}>{formatPrice(bid)}</span></span>
          <span style={s.chLabel}>Ask <span style={{ ...s.chVal, color: canvasColor(COLORS.loss.base) }}>{formatPrice(ask)}</span></span>
          <span style={s.chLabel}>Spread <span style={{ ...s.chVal, color: canvasColor(COLORS.neon.gold) }}>{spread > 0 ? fmtSpread(spread) : '—'}</span></span>
        </>
      )}
    </div>
  );
});
CrosshairBar.displayName = 'CrosshairBar';

// ─── Timeframe Selector ───────────────────────────────────────────────────────

const TFSelector = memo(({ value, onChange, choices }: {
  value: string;
  onChange: (tf: string) => void;
  choices: TimeframeChoice[];
}) => (
  <div style={styles.tfRow}>
    {choices.map(({ timeframe: tf, needsFeed }) => (
      <button
        key={tf}
        onClick={() => onChange(tf)}
        aria-pressed={value === tf}
        title={needsFeed
          ? `${tf} needs a live intraday feed — the bundled history contains no minutes`
          : `${tf} is served from the bundled history with no feed configured`}
        style={{
          ...styles.tfBtn,
          ...(value === tf ? styles.tfBtnActive : {}),
          ...(needsFeed && value !== tf ? { opacity: 0.6, borderStyle: 'dashed' } : {}),
        }}
      >
        {tf}
      </button>
    ))}
  </div>
));
TFSelector.displayName = 'TFSelector';

// ─── Indicator Selector ─────────────────────────────────────────────────────

const IndicatorSelector = memo(
  ({ active, onToggle }: { active: Record<IndicatorKey, boolean>; onToggle: (k: IndicatorKey) => void }) => (
    <div style={styles.tfRow}>
      {INDICATORS.map(({ key, label }) => (
        <button
          key={key}
          onClick={() => onToggle(key)}
          style={{ ...styles.tfBtn, ...(active[key] ? styles.tfBtnActive : {}) }}
          title={`Toggle ${label}`}
        >
          {label}
        </button>
      ))}
    </div>
  ),
);
IndicatorSelector.displayName = 'IndicatorSelector';

// ─── Main Component ───────────────────────────────────────────────────────────

interface CoreChartProps {
  onChartClick?: (ctx: ChartClickContext) => void;
  onChartReady?: (chart: IChartApi, series: ISeriesApi<'Candlestick'>) => void;
  signals?: MLSignal[];
  levels?: SupportResistanceLevel[];
  /** Detected chart patterns, used to tell the bot what the click landed inside. */
  patterns?: ChartPattern[];
  height?: number;
}

const CoreChart: React.FC<CoreChartProps> = ({
  onChartClick,
  onChartReady,
  signals = [],
  levels = [],
  patterns = [],
  height = CHART_DIMS.mainHeight,
}) => {
  // The chart is a canvas: palette values must be RESOLVED at paint time and
  // the chart recreated when the theme flips (F-111 — a var() string in a
  // series option paints transparent black, and a chart created under one
  // theme would otherwise keep the other theme's values). Same contract as
  // components/CandleChart.tsx and the Nuclear charts.
  const { theme } = useTheme();
  const wrapperRef       = useRef<HTMLDivElement>(null);
  const containerRef     = useRef<HTMLDivElement>(null);
  const chartRef         = useRef<IChartApi | null>(null);
  const candleRef        = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const volRef           = useRef<ISeriesApi<'Histogram'> | null>(null);
  const bidRef           = useRef<ISeriesApi<'Line'> | null>(null);
  const askRef           = useRef<ISeriesApi<'Line'> | null>(null);
  const markersRef       = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const barsRef          = useRef<OHLCVBar[]>([]);
  const rafRef           = useRef<number>(0);
  // Stable ref so the chart-init effect doesn't re-run when the callback identity changes
  const onChartReadyRef  = useRef(onChartReady);
  useEffect(() => { onChartReadyRef.current = onChartReady; }, [onChartReady]);

  const symbol     = useChartBotStore((s) => s.symbol);
  const timeframe  = useChartBotStore((s) => s.timeframe);
  const liveTick   = useChartBotStore((s) => s.liveTick);
  const setTF      = useChartBotStore((s) => s.setTimeframe);
  const setSymbol  = useChartBotStore((s) => s.setSymbol);
  const setReady   = useChartBotStore((s) => s.setChartReady);
  const setCtx     = useChartBotStore((s) => s.setClickContext);

  const [crosshair, setCrosshair] = useState<CrosshairInfo | null>(null);
  const [indicators, setIndicators] = useState<Record<IndicatorKey, boolean>>({
    ema20: false, ema50: false, bb: false, rsi: false,
  });
  const [isFullscreen, setIsFullscreen] = useState(false);

  const toggleIndicator = useCallback((k: IndicatorKey) => {
    setIndicators((prev) => ({ ...prev, [k]: !prev[k] }));
  }, []);

  const { data: bars, isLoading, isError, error } = useOHLCV(symbol, timeframe, ohlcvLimitFor(timeframe));
  const barQuality = useMemo(() => assessBars(bars ?? []), [bars]);

  // Which symbols this deployment can chart, and which timeframes it can serve
  // for the one on screen. Coverage is per symbol: USD/CHF holds fewer exports
  // than EUR/USD, and the picker says so rather than offering a 503.
  const coverage  = useChartCoverage();
  const symbols   = useMemo(() => symbolChoices(coverage), [coverage]);
  const tfChoices = useMemo(() => timeframeChoices(symbol, coverage), [symbol, coverage]);

  // The click handler is registered once, inside the chart-init effect. Anything
  // it reads from the closure is frozen at mount — which is how the analysis
  // ended up pinned to a single instrument. These refs keep it current.
  const symbolRef    = useRef(symbol);
  const timeframeRef = useRef(timeframe);
  const signalsRef   = useRef<MLSignal[]>(signals);
  const levelsRef    = useRef<SupportResistanceLevel[]>(levels);
  const patternsRef  = useRef<ChartPattern[]>(patterns);
  useEffect(() => { symbolRef.current = symbol; }, [symbol]);
  useEffect(() => { timeframeRef.current = timeframe; }, [timeframe]);
  useEffect(() => { signalsRef.current = signals; }, [signals]);
  useEffect(() => { levelsRef.current = levels; }, [levels]);
  useEffect(() => { patternsRef.current = patterns; }, [patterns]);

  // Nearest support/resistance to the clicked price, within 1% of it. Beyond
  // that the "nearest" level is not near anything and saying so is better than
  // attaching an irrelevant one.
  const nearestLevelRef = useRef((clickPrice: number): SupportResistanceLevel | null => {
    let best: SupportResistanceLevel | null = null;
    let bestGap = Number.POSITIVE_INFINITY;
    for (const l of levelsRef.current) {
      const gap = Math.abs(l.price - clickPrice);
      if (gap < bestGap) { bestGap = gap; best = l; }
    }
    return clickPrice > 0 && bestGap / clickPrice <= 0.01 ? best : null;
  });

  // A pattern whose span contains the clicked bar. No "nearest" fallback: a
  // pattern the click is not inside is not the pattern the user asked about.
  const nearestPatternRef = useRef((clickMs: number): ChartPattern | null => {
    let best: ChartPattern | null = null;
    for (const p of patternsRef.current) {
      if (clickMs >= p.startTime && clickMs <= p.endTime) {
        if (!best || p.confidence > best.confidence) best = p;
      }
    }
    return best;
  });

  // Nearest ML signal to a clicked bar, within one hour. Populating this is what
  // makes the bot's "ML FEATURE IMPORTANCE" panel render: it read
  // `context.nearestSignal.features`, and this was hard-coded `null`.
  const nearestSignalRef = useRef((clickMs: number): MLSignal | null => {
    let best: MLSignal | null = null;
    let bestGap = Number.POSITIVE_INFINITY;
    for (const s of signalsRef.current) {
      const gap = Math.abs(new Date(s.generated_at).getTime() - clickMs);
      if (gap < bestGap) { bestGap = gap; best = s; }
    }
    return bestGap <= 3_600_000 ? best : null;
  });

  // ── Chart initialisation ──────────────────────────────────────────────────

  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      layout: {
        background: { color: canvasColor(COLORS.bg.void) },
        textColor:  canvasColor(COLORS.text.secondary),
        fontFamily: '"JetBrains Mono", "Fira Code", monospace',
        fontSize: canvasPx('var(--fs-label)', 11.5),
      },
      grid: {
        vertLines: { color: canvasColor(COLORS.bg.surface), style: 1 },
        horzLines: { color: canvasColor(COLORS.bg.surface), style: 1 },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: canvasColor(COLORS.bg.divider), width: 1, style: 1, labelBackgroundColor: canvasColor(COLORS.bg.elevated) },
        horzLine: { color: canvasColor(COLORS.bg.divider), width: 1, style: 1, labelBackgroundColor: canvasColor(COLORS.bg.elevated) },
      },
      rightPriceScale: {
        borderColor:  canvasColor(COLORS.bg.border),
        textColor:    canvasColor(COLORS.text.secondary),
        mode:         PriceScaleMode.Normal,
        scaleMargins: { top: 0.08, bottom: 0.28 },
      },
      timeScale: {
        borderColor:       canvasColor(COLORS.bg.border),
        timeVisible:       true,
        secondsVisible:    false,
        rightOffset:       8,
        barSpacing:        8,
        fixLeftEdge:       false,
        lockVisibleTimeRangeOnResize: true,
      },
      width:  containerRef.current.clientWidth,
      height: height - CHART_DIMS.volumeHeight,
    });

    // Candlestick series
    const candle = chart.addSeries(CandlestickSeries, {
      upColor:        canvasColor(COLORS.chart.candleUp),
      downColor:      canvasColor(COLORS.chart.candleDown),
      borderUpColor:  canvasColor(COLORS.chart.candleUp),
      borderDownColor:canvasColor(COLORS.chart.candleDown),
      wickUpColor:    canvasColor(COLORS.chart.wickUp),
      wickDownColor:  canvasColor(COLORS.chart.wickDown),
    });

    // Volume histogram (overlaid on separate price scale)
    const vol = chart.addSeries(HistogramSeries, {
      color:      canvasColor(COLORS.chart.volume),
      priceFormat:{ type: 'volume' },
      priceScaleId: 'vol',
    });
    chart.priceScale('vol').applyOptions({
      scaleMargins: { top: 0.75, bottom: 0 },
    });

    // Bid line
    const bid = chart.addSeries(LineSeries, {
      color:     canvasColor(COLORS.chart.bidLine),
      lineWidth: 1,
      lineStyle: 2, // dashed
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    });

    // Ask line
    const ask = chart.addSeries(LineSeries, {
      color:     canvasColor(COLORS.chart.askLine),
      lineWidth: 1,
      lineStyle: 2,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    });

    chartRef.current   = chart;
    candleRef.current  = candle;
    volRef.current     = vol;
    bidRef.current     = bid;
    askRef.current     = ask;
    // v5: markers are a plugin, not a series method
    markersRef.current = createSeriesMarkers(candle);

    // Notify parent so AIOverlays can get coordinate-conversion refs
    onChartReadyRef.current?.(chart, candle);

    // Crosshair move handler
    chart.subscribeCrosshairMove((param: MouseEventParams) => {
      if (!param.time || !param.seriesData) {
        setCrosshair(null);
        return;
      }
      const cd = param.seriesData.get(candle) as CandlestickData | undefined;
      if (!cd) { setCrosshair(null); return; }
      const bar = barsRef.current.find((b) => toUTC(b.time) === cd.time);
      setCrosshair({
        time:      formatTime((cd.time as number) * 1000),
        open:      cd.open,
        high:      cd.high,
        low:       cd.low,
        close:     cd.close,
        volume:    bar?.volume ?? 0,
        change:    cd.close - cd.open,
        changePct: cd.open ? ((cd.close - cd.open) / cd.open) * 100 : 0,
      });
    });

    // Click handler → AI analysis context
    chart.subscribeClick((param: MouseEventParams) => {
      if (!param.time || !param.seriesData) return;
      const cd = param.seriesData.get(candle) as CandlestickData | undefined;
      if (!cd) return;
      const bar = barsRef.current.find((b) => toUTC(b.time) === cd.time) ?? null;
      const clickTime = (cd.time as number) * 1000;
      const ctx: ChartClickContext = {
        // Read from refs, not the closure: this callback is registered once when
        // the chart is created, so closing over `symbol`/`timeframe` would pin
        // the analysis to whatever was selected at mount.
        symbol:         symbolRef.current,
        timeframe:      timeframeRef.current,
        price:          cd.close,
        time:           clickTime,
        bar:            bar,
        nearestSignal:  nearestSignalRef.current(clickTime),
        nearestLevel:   nearestLevelRef.current(cd.close),
        nearestPattern: nearestPatternRef.current(clickTime),
      };
      setCtx(ctx);
      onChartClick?.(ctx);
    });

    setReady(true);

    // rAF-throttled ResizeObserver — prevents layout thrashing at 60fps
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
      setReady(false);
      chart.remove();
      chartRef.current   = null;
      candleRef.current  = null;
      volRef.current     = null;
      bidRef.current     = null;
      askRef.current     = null;
      markersRef.current = null;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [height, theme]);

  // ── Load historical bars ──────────────────────────────────────────────────

  useEffect(() => {
    if (!candleRef.current || !volRef.current) return;

    // Depend on `symbol` too: on a symbol switch, useOHLCV's data goes undefined
    // while the new key loads. Without this branch the effect early-returned and
    // the PREVIOUS symbol's candles stayed painted under the new symbol's label —
    // so the picker changed but the chart looked frozen, and worse, showed one
    // instrument's price action as another's. Clear the series so the chart is
    // honestly empty until the selected symbol's bars arrive.
    if (!bars || bars.length === 0) {
      barsRef.current = [];
      candleRef.current.setData([]);
      volRef.current.setData([]);
      return;
    }
    if (!barQuality.usable) {
      barsRef.current = [];
      candleRef.current.setData([]);
      volRef.current.setData([]);
      return;
    }
    barsRef.current = bars;

    const candles: CandlestickData[] = bars.map(barToCandle);
    const volumes: HistogramData[]   = bars.map((b) => ({
      time:  toUTC(b.time),
      value: b.volume,
      color: b.close >= b.open ? canvasColor(COLORS.chart.volumeBuy) : canvasColor(COLORS.chart.volumeSell),
    }));

    candleRef.current.setData(candles);
    volRef.current.setData(volumes);
    chartRef.current?.timeScale().fitContent();
    chartRef.current?.timeScale().scrollToRealTime();
  }, [bars, symbol, barQuality.usable]);

  // ── Live tick updates ─────────────────────────────────────────────────────

  useEffect(() => {
    if (!liveTick || !candleRef.current) return;

    // Align to the current bar's open time — prevents phantom future candles.
    const lastBar = barsRef.current[barsRef.current.length - 1];
    if (!lastBar) return;
    const barTime = toUTC(lastBar.time);

    const updatedCandle: CandlestickData = {
      time:  barTime,
      open:  lastBar.open,
      high:  Math.max(lastBar.high, liveTick.ask),
      low:   Math.min(lastBar.low,  liveTick.bid),
      close: liveTick.mid,
    };
    candleRef.current.update(updatedCandle);

    // Bid/ask lines — use update() not setData() to avoid series reset flicker.
    // Both lines share the same bar time so they render as horizontal price levels.
    if (bidRef.current && askRef.current) {
      const bidPoint: LineData = { time: barTime, value: liveTick.bid };
      const askPoint: LineData = { time: barTime, value: liveTick.ask };
      bidRef.current.update(bidPoint);
      askRef.current.update(askPoint);
    }
  }, [liveTick]);

  // ── Signal markers (v5: createSeriesMarkers plugin) ──────────────────────

  useEffect(() => {
    if (!markersRef.current) return;
    const markers: SeriesMarker<Time>[] = signals
      .filter((s) => s.status === 'active')
      .map((s) => ({
        time:     toUTC(new Date(s.generated_at).getTime() / 1000),
        position: s.direction === 'long' ? 'belowBar' as const : 'aboveBar' as const,
        color:    s.direction === 'long' ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.loss.base),
        shape:    s.direction === 'long' ? 'arrowUp' as const : 'arrowDown' as const,
        text:     `${s.direction.toUpperCase()} ${(s.confidence * 100).toFixed(0)}%`,
        size:     2,
      }));
    markersRef.current.setMarkers(markers);
  }, [signals, theme]);

  // ── S/R level price lines ─────────────────────────────────────────────────

  useEffect(() => {
    if (!candleRef.current) return;
    // Remove old price lines by recreating series options isn't possible directly;
    // we use the priceLine API instead
    levels.forEach((lvl) => {
      candleRef.current?.createPriceLine({
        price:       lvl.price,
        color:       lvl.type === 'support' ? canvasColor(COLORS.chart.support)
                   : lvl.type === 'resistance' ? canvasColor(COLORS.chart.resistance)
                   : canvasColor(COLORS.chart.pivot),
        lineWidth:   1,
        lineStyle:   lvl.aiGenerated ? 0 : 2,
        axisLabelVisible: true,
        title:       `${lvl.type.toUpperCase()} (${(lvl.strength * 100).toFixed(0)}%)`,
      });
    });
  }, [levels, theme]);

  // ── Technical indicators (EMA / Bollinger / RSI) ──────────────────────────
  // Recreate active overlay series whenever toggles or bars change; the cleanup
  // removes them so toggling off (or switching symbol/timeframe) leaves no
  // orphan series or empty RSI pane.

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart || !bars || bars.length === 0) return;

    const created: ISeriesApi<'Line'>[] = [];
    const addLine = (color: string, data: LineData[], opts?: { lineWidth?: 1 | 2; pane?: number }) => {
      const series = chart.addSeries(
        LineSeries,
        {
          color: resolvePaint(color),
          lineWidth: opts?.lineWidth ?? 2,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
        },
        opts?.pane,
      );
      series.setData(data);
      created.push(series);
      return series;
    };

    if (indicators.ema20) addLine(canvasColor(COLORS.neon.cyan), ema(bars, 20));
    if (indicators.ema50) addLine(canvasColor(COLORS.neon.gold), ema(bars, 50));
    if (indicators.bb) {
      const bb = bollinger(bars, 20, 2);
      addLine(canvasColor(COLORS.chart.bidLine), bb.upper, { lineWidth: 1 });
      addLine(canvasColor(COLORS.text.muted), bb.middle, { lineWidth: 1 });
      addLine(canvasColor(COLORS.chart.askLine), bb.lower, { lineWidth: 1 });
    }
    if (indicators.rsi) {
      // RSI lives in its own pane (index 1) on a 0–100 scale.
      const rsiSeries = addLine(canvasColor(COLORS.neon.purple), rsi(bars, 14), { lineWidth: 1, pane: 1 });
      rsiSeries.createPriceLine({ price: 70, color: canvasColor(COLORS.loss.base), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: '70' });
      rsiSeries.createPriceLine({ price: 30, color: canvasColor(COLORS.profit.base), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: '30' });
    }

    return () => {
      created.forEach((s) => {
        try { chart.removeSeries(s); } catch { /* chart already disposed */ }
      });
    };
  }, [indicators, bars, theme]);

  // ── Fullscreen ────────────────────────────────────────────────────────────

  const toggleFullscreen = useCallback(() => {
    const el = wrapperRef.current;
    if (!el) return;
    if (!document.fullscreenElement) {
      el.requestFullscreen?.().catch(() => { /* ignore */ });
    } else {
      document.exitFullscreen?.().catch(() => { /* ignore */ });
    }
  }, []);

  useEffect(() => {
    const onFsChange = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener('fullscreenchange', onFsChange);
    return () => document.removeEventListener('fullscreenchange', onFsChange);
  }, []);

  const bid = liveTick?.bid ?? 0;
  const ask = liveTick?.ask ?? 0;
  const noData = !isLoading && (isError || !bars || bars.length === 0);
  /*
   * What the bars that DID arrive are worth. `noData` covers "nothing came";
   * this covers "these are not candles" — measured on the daily series this
   * chart can serve with no live feed, 62 of 500 bars have no body or no
   * wicks. Derived rather than stored: it is a pure function of `bars`, and a
   * second state to keep in step with them is a second thing to forget to
   * clear. See `lib/barQuality.ts`.
   */
  const barNotice = barQuality.notice;

  return (
    <div ref={wrapperRef} style={styles.wrapper}>
      {/* Header */}
      <div style={styles.header}>
        <div style={styles.headerLeft}>
          <select
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            style={styles.symbolSelect}
            title="Select instrument"
          >
            {symbols.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <span style={{ ...styles.priceText, color: liveTick ? (liveTick.change_pct >= 0 ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.loss.base)) : canvasColor(COLORS.text.muted) }}>
            {liveTick ? formatPrice(liveTick.mid) : '—'}
          </span>
          {liveTick && (
            <span style={{ ...styles.changeBadge, background: liveTick.change_pct >= 0 ? canvasColor(COLORS.profit.bg) : canvasColor(COLORS.loss.bg), color: liveTick.change_pct >= 0 ? canvasColor(COLORS.profit.base) : canvasColor(COLORS.loss.base), border: `1px solid ${liveTick.change_pct >= 0 ? canvasColor(COLORS.profit.border) : canvasColor(COLORS.loss.border)}` }}>
              {liveTick.change_pct >= 0 ? '+' : ''}{liveTick.change_pct.toFixed(2)}%
            </span>
          )}
        </div>
        <div style={styles.headerRight}>
          <IndicatorSelector active={indicators} onToggle={toggleIndicator} />
          <TFSelector value={timeframe} onChange={setTF} choices={tfChoices} />
          <button onClick={toggleFullscreen} style={styles.tfBtn} title={isFullscreen ? 'Exit fullscreen' : 'Fullscreen'}>
            {isFullscreen ? '⤢' : '⤡'}
          </button>
        </div>
      </div>

      {/* Crosshair info */}
      <CrosshairBar info={crosshair} bid={bid} ask={ask} />

      {/* Chart canvas */}
      <div style={{ position: 'relative' }}>
        {isLoading && (
          <div style={styles.loadingOverlay}>
            <div style={styles.loadingDot} />
            <span style={styles.loadingText}>Loading market data…</span>
          </div>
        )}
        {noData && (
          <div style={styles.loadingOverlay}>
            {/* The reason, classified — see utils/noDataReason.ts. The previous copy
                told every reader to check their internet connection, including when the
                server had answered `503 ohlcv_unavailable` because no feed is configured
                on the deployment. That is a setting only an operator can change, and
                blaming the reader hid it. */}
            <span style={styles.loadingText}>
              {noDataReason(error as OhlcvErrorLike | null, symbol, timeframe).text}
            </span>
          </div>
        )}
        <div ref={containerRef} style={{ width: '100%', height }} />
      </div>
      {/* Beside the chart, not over it: these bars are still worth looking at,
          and an overlay would hide the thing it describes. */}
      {barNotice && !noData && (
        <div role="status" style={{ padding: '2px 10px 6px', fontSize: 'var(--fs-micro)', lineHeight: 1.4, color: 'var(--warn)' }}>
          {barNotice}
        </div>
      )}
    </div>
  );
};

// ─── Styles ───────────────────────────────────────────────────────────────────

const styles: Record<string, React.CSSProperties> = {
  wrapper: {
    background: canvasColor(COLORS.bg.void),
    borderRadius: 8,
    overflow: 'hidden',
    border: `1px solid ${canvasColor(COLORS.bg.border)}`,
  },
  header: {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    padding: '10px 14px 8px',
    borderBottom: `1px solid ${canvasColor(COLORS.bg.surface)}`,
    flexWrap: 'wrap',
    gap: 'var(--space-8)',
  },
  headerLeft: {
    display: 'flex',
    alignItems: 'center',
    gap: 'var(--space-12)',
  },
  headerRight: {
    display: 'flex',
    alignItems: 'center',
    gap: 'var(--space-8)',
    flexWrap: 'wrap',
  },
  symbolText: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-value)',
    fontWeight: 700,
    color: canvasColor(COLORS.text.primary),
    letterSpacing: '0.04em',
  },
  symbolSelect: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-body)',
    fontWeight: 700,
    color: canvasColor(COLORS.text.primary),
    background: canvasColor(COLORS.bg.elevated),
    border: `1px solid ${canvasColor(COLORS.bg.border)}`,
    borderRadius: 4,
    padding: '4px 8px',
    letterSpacing: '0.04em',
    cursor: 'pointer',
  },
  priceText: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-head)',
    fontWeight: 700,
    letterSpacing: '-0.02em',
  },
  changeBadge: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-label)',
    fontWeight: 600,
    padding: '2px 7px',
    borderRadius: 4,
    letterSpacing: '0.04em',
  },
  tfRow: {
    display: 'flex',
    gap: 'var(--space-3)',
  },
  tfBtn: {
    background: 'transparent',
    border: `1px solid ${canvasColor(COLORS.bg.border)}`,
    borderRadius: 4,
    color: canvasColor(COLORS.text.muted),
    cursor: 'pointer',
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-label)',
    fontWeight: 600,
    padding: '4px 8px',
    letterSpacing: '0.04em',
    transition: 'all 100ms ease',
  },
  tfBtnActive: {
    background: canvasColor(COLORS.bg.elevated),
    borderColor: canvasColor(COLORS.neon.cyan),
    color: canvasColor(COLORS.neon.cyan),
  },
  crosshairBar: {
    display: 'flex',
    alignItems: 'center',
    gap: 'var(--space-14)',
    padding: '5px 14px',
    background: canvasColor(COLORS.bg.surface),
    borderBottom: `1px solid ${canvasColor(COLORS.bg.border)}`,
    flexWrap: 'wrap',
    minHeight: 28,
  },
  chTime: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-label)',
    color: canvasColor(COLORS.text.muted),
    letterSpacing: '0.04em',
  },
  chLabel: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-label)',
    color: canvasColor(COLORS.text.muted),
    letterSpacing: '0.04em',
  },
  chVal: {
    color: canvasColor(COLORS.text.primary),
    fontWeight: 600,
    marginLeft: 'var(--space-3)',
  },
  loadingOverlay: {
    position: 'absolute',
    inset: 0,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 'var(--space-10)',
    background: 'rgb(var(--bg-rgb) / .7)',
    zIndex: 10,
  },
  loadingDot: {
    width: 8,
    height: 8,
    borderRadius: '50%',
    background: canvasColor(COLORS.neon.cyan),
    animation: 'pulse 1s infinite',
  },
  loadingText: {
    fontFamily: '"JetBrains Mono", monospace',
    fontSize: 'var(--fs-label)',
    color: canvasColor(COLORS.text.secondary),
    letterSpacing: '0.08em',
  },
};

export default memo(CoreChart);
