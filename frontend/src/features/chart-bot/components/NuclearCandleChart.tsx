/**
 * NuclearCandleChart.tsx
 * Nuclear-grade XAUUSD candlestick chart with:
 * - Live OHLCV via Lightweight Charts
 * - AI prediction path + confidence cones (shaded area series)
 * - Signal strength shading (green high-confidence, red abstain)
 * - Nuclear event annotations with exact reasons
 * - Red overlay zone on severity ≥ 7
 * - Timeframe selector (1m / 5m / 1h)
 */

import React, {
  useEffect, useRef, useMemo, memo,
} from 'react'
import { tokenColor, resolvePaint } from '../../../lib/tokenColor';
import { canvasPx } from '../utils/design-tokens';
import { useTheme } from '../../../components/ThemeContext';
import {
  createChart,
  IChartApi,
  ISeriesApi,
  CandlestickSeries,
  LineSeries,
  AreaSeries,
  CrosshairMode,
  CandlestickData,
  LineData,
  AreaData,
  createSeriesMarkers,
  ISeriesMarkersPluginApi,
  SeriesMarker,
  Time,
} from 'lightweight-charts';
import {
  useNuclearStore,
  selectActiveBars,
  selectBarCount1m,
  selectBarCount5m,
  selectBarCount1h,
} from '../store/nuclear-store';
import { fmtPrice, fmtPctRaw, fmtSpread } from '../../../lib/utils';
import { severityColor, severityInk } from '../types/nuclear';
import type { OHLCVBar } from '../types/nuclear';
import { toUTCSeconds as toUTC } from '../../../lib/chartTime';
import { assessBars } from '../../../lib/barQuality';
import { countsFromLengths, timeframeState, type NuclearTimeframe } from '../lib/timeframeState';
import { AlertTriangle } from 'lucide-react';

// ─── Helpers ──────────────────────────────────────────────────────────────────


function barToCandle(b: OHLCVBar): CandlestickData {
  return { time: toUTC(b.time), open: b.open, high: b.high, low: b.low, close: b.close };
}

// ─── Timeframe selector ───────────────────────────────────────────────────────

const TF_OPTIONS = ['1m', '5m', '1h'] as const;
type TF = typeof TF_OPTIONS[number];

const TimeframeSelector = memo(({
  active, onChange, options,
}: {
  active: TF;
  onChange: (tf: TF) => void;
  options: ReturnType<typeof timeframeState>['options'];
}) => {
  const availability = new Map(options.map((o) => [o.timeframe as TF, o]));
  return (
    <div style={s.tfRow}>
      {TF_OPTIONS.map((tf) => {
        const state = availability.get(tf);
        const unavailable = state ? !state.available : false;
        const isActive = tf === active;
        return (
          <button
            key={tf}
            // A timeframe this feed has never delivered cannot be chosen: the button says why instead of
            // switching the label over candles that belong to another timeframe (the measured defect).
            disabled={unavailable}
            aria-disabled={unavailable}
            // A control that cannot be toggled must not announce itself as pressed: a screen reader would
            // hear a state the reader has no way to change. Measured by
            // `audit-2026-10/browser/nuclear-timeframe-proof.mjs`, which caught this on the first run.
            aria-pressed={isActive && !unavailable}
            title={state?.reason}
            style={{
              ...s.tfBtn,
              background: isActive ? 'var(--accent-edge)' : 'transparent',
              color: unavailable
                ? 'var(--text-faint)'
                : isActive
                  ? 'var(--link)'
                  : 'var(--text-muted)',
              borderColor: isActive ? tokenColor('--link') : 'var(--raised)',
              cursor: unavailable ? 'not-allowed' : 'pointer',
              opacity: unavailable ? 0.55 : 1,
            }}
            onClick={() => onChange(tf)}
          >
            {tf}
          </button>
        );
      })}
    </div>
  );
});

// ─── Price header ─────────────────────────────────────────────────────────────

const PriceHeader = memo(() => {
  const price   = useNuclearStore((s) => s.price);
  const nuclear = useNuclearStore((s) => s.nuclear);
  const severity = nuclear?.severity ?? 0;
  const color = severityColor(severity);

  if (!price) return null;
  const changePct = price.change_pct ?? 0;
  const changeColor = changePct >= 0 ? tokenColor('--bull') : tokenColor('--loss');

  return (
    <div style={s.priceHeader}>
      <span style={s.symbolLabel}>XAU/USD</span>
      <span style={s.midPrice}>{fmtPrice(price.mid)}</span>
      <span style={{ ...s.changePct, color: changeColor }}>
        {fmtPctRaw(changePct * 100, 3)}
      </span>
      <span style={s.spread}>Spread: {fmtSpread(price.spread)}</span>
      {severity > 0 && (
        <span style={{ ...s.severityTag, background: color, color: severityInk(severity) }}>
          SEV {severity}
        </span>
      )}
    </div>
  );
});

// ─── Main chart ───────────────────────────────────────────────────────────────

const NuclearCandleChart = memo(() => {
  // F-111: a canvas — palette values are resolved through tokenColor/
  // resolvePaint at paint time and the chart is rebuilt when the theme
  // flips (a chart created under one theme keeps that theme's values).
  const { theme } = useTheme();
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef     = useRef<IChartApi | null>(null);
  const candleRef    = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const predHighRef  = useRef<ISeriesApi<'Area'> | null>(null);
  const predLowRef   = useRef<ISeriesApi<'Area'> | null>(null);
  const predMidRef   = useRef<ISeriesApi<'Line'> | null>(null);
  const markersRef   = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const rafRef       = useRef<number>(0);

  const bars          = useNuclearStore(selectActiveBars);
  // Primitive selections, not the object-returning selector: see `countsFromLengths`.
  const bars1mCount   = useNuclearStore(selectBarCount1m);
  const feedReceived  = useNuclearStore((st) => st.feedReceived);
  const price         = useNuclearStore((st) => st.price);
  const bars5mCount   = useNuclearStore(selectBarCount5m);
  const bars1hCount   = useNuclearStore(selectBarCount1h);
  const predPath      = useNuclearStore((s) => s.predictionPath);
  const nuclear       = useNuclearStore((s) => s.nuclear);
  const nuclearEvents = useNuclearStore((s) => s.nuclearEvents);
  const activeTimeframe = useNuclearStore((s) => s.activeTimeframe);
  // What the selector may claim and what the canvas may show, from one pure rule (lib/timeframeState.ts).
  const tfState = useMemo(
    () => timeframeState(countsFromLengths(bars1mCount, bars5mCount, bars1hCount), activeTimeframe as NuclearTimeframe),
    [bars1mCount, bars5mCount, bars1hCount, activeTimeframe],
  );
  const setActiveTimeframe = useNuclearStore((s) => s.setActiveTimeframe);

  const severity = nuclear?.severity ?? 0;
  const isAlert  = severity >= 7;

  // ── Chart init ──────────────────────────────────────────────────────────────

  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      layout: {
        background: { color: tokenColor('--sunken') },
        textColor: tokenColor('--text-muted'),
        fontFamily: 'monospace, system-ui',
        fontSize: canvasPx('var(--fs-label)', 11.5),
      },
      grid: {
        vertLines: { color: tokenColor('--bg') },
        horzLines: { color: tokenColor('--bg') },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: tokenColor('--border-strong'), labelBackgroundColor: tokenColor('--raised') },
        horzLine: { color: tokenColor('--border-strong'), labelBackgroundColor: tokenColor('--raised') },
      },
      rightPriceScale: {
        borderColor: tokenColor('--raised'),
        textColor: tokenColor('--text-muted'),
      },
      timeScale: {
        borderColor: tokenColor('--raised'),
        timeVisible: true,
        secondsVisible: activeTimeframe === '1m',
      },
      handleScroll: true,
      handleScale: true,
    });

    chartRef.current = chart;

    // Candlestick series
    const candle = chart.addSeries(CandlestickSeries, {
      upColor:          tokenColor('--bull'),
      downColor:        tokenColor('--loss'),
      borderUpColor:    tokenColor('--bull'),
      borderDownColor:  tokenColor('--loss'),
      wickUpColor:      tokenColor('--bull'),
      wickDownColor:    tokenColor('--loss'),
    });
    candleRef.current = candle;

    // Prediction cone — upper bound
    const predHigh = chart.addSeries(AreaSeries, {
      lineColor:    resolvePaint('rgb(var(--info-rgb) / .4)'),
      topColor:     resolvePaint('rgb(var(--info-rgb) / .08)'),
      bottomColor:  'transparent',
      lineWidth:    1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    });
    predHighRef.current = predHigh;

    // Prediction cone — lower bound
    const predLow = chart.addSeries(AreaSeries, {
      lineColor:    resolvePaint('rgb(var(--info-rgb) / .4)'),
      topColor:     'transparent',
      bottomColor:  resolvePaint('rgb(var(--info-rgb) / .08)'),
      lineWidth:    1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    });
    predLowRef.current = predLow;

    // Prediction midline
    const predMid = chart.addSeries(LineSeries, {
      color:     tokenColor('--link'),
      lineWidth: 1,
      lineStyle: 2, // dashed
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    });
    predMidRef.current = predMid;

    // Signal markers
    markersRef.current = createSeriesMarkers(candle, []);

    // rAF-throttled ResizeObserver prevents layout thrashing
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (containerRef.current && chartRef.current) {
          chartRef.current.applyOptions({
            width:  containerRef.current.clientWidth,
            height: containerRef.current.clientHeight || undefined,
          });
        }
      });
    });
    ro.observe(containerRef.current);

    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
      chartRef.current  = null;
      candleRef.current = null;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme]);

  // ── Update candles ──────────────────────────────────────────────────────────

  /*
   * What the bars are worth — see `lib/barQuality.ts`. Derived from `bars`
   * rather than set inside the effect below, so it cannot outlive them.
   */
  const barQuality = useMemo(() => assessBars(bars ?? []), [bars]);
  const barNotice = barQuality.notice;

  useEffect(() => {
    if (!candleRef.current) return;
    // Switching to a timeframe with no bars used to return early and leave the previous
    // timeframe's candles on the canvas under the new label. Empty means empty — clear it,
    // and `tfState.chartNotice` says why. Bars that are not usable (lib/barQuality.ts)
    // are cleared too, as before.
    if (!bars.length || !barQuality.usable) {
      if (!barQuality.usable || tfState.clearCandles) candleRef.current.setData([]);
      return;
    }
    const sorted = [...bars].sort((a, b) => a.time - b.time);
    candleRef.current.setData(sorted.map(barToCandle));
    // Always scroll to the most recent candle after loading historical data
    chartRef.current?.timeScale().fitContent();
    chartRef.current?.timeScale().scrollToRealTime();
  }, [bars, barQuality.usable, theme, tfState.clearCandles]);

  // ── Update prediction path ──────────────────────────────────────────────────

  useEffect(() => {
    if (!predPath.length) return;
    const highData: AreaData[] = predPath.map((p) => ({
      time: toUTC(p.time), value: p.high,
    }));
    const lowData: AreaData[] = predPath.map((p) => ({
      time: toUTC(p.time), value: p.low,
    }));
    const midData: LineData[] = predPath.map((p) => ({
      time: toUTC(p.time), value: p.price,
    }));

    // Widen cone color under nuclear conditions
    const coneColor = resolvePaint(isAlert ? 'rgb(var(--loss-rgb) / .3)' : 'rgb(var(--info-rgb) / .08)');
    const lineColor = resolvePaint(isAlert ? 'rgb(var(--bear-rgb) / .6)' : 'rgb(var(--info-rgb) / .4)');
    const midColor  = isAlert ? tokenColor('--bear') : tokenColor('--link');

    predHighRef.current?.applyOptions({ lineColor, topColor: coneColor, bottomColor: 'transparent' });
    predLowRef.current?.applyOptions({ lineColor, topColor: 'transparent', bottomColor: coneColor });
    predMidRef.current?.applyOptions({ color: midColor });

    predHighRef.current?.setData(highData);
    predLowRef.current?.setData(lowData);
    predMidRef.current?.setData(midData);
  }, [predPath, isAlert, theme]);

  // ── Update event markers ────────────────────────────────────────────────────

  useEffect(() => {
    if (!markersRef.current || !nuclearEvents.length) return;
    const markers: SeriesMarker<Time>[] = nuclearEvents
      .filter((ev) => ev.severity >= 5)
      .map((ev) => ({
        time: toUTC(Math.floor(ev.ts / 1000)) as Time,
        position: 'aboveBar' as const,
        color: resolvePaint(severityColor(ev.severity)),
        shape: ev.severity >= 9 ? 'arrowDown' as const : 'circle' as const,
        text: `SEV${ev.severity}: ${ev.action.replace(/_/g, ' ').toUpperCase()}`,
        size: ev.severity >= 7 ? 2 : 1,
      }));
    markersRef.current.setMarkers(markers);
  }, [nuclearEvents, theme]);

  // ── Nuclear overlay color ───────────────────────────────────────────────────

  useEffect(() => {
    if (!chartRef.current) return;
    chartRef.current.applyOptions({
      layout: {
        background: {
          color: isAlert ? resolvePaint('rgb(var(--loss-rgb) / .18)') : tokenColor('--sunken'),
        },
      },
    });
  }, [isAlert, theme]);

  return (
    <div style={s.wrapper}>
      {/* Header row */}
      <div style={s.headerRow}>
        <PriceHeader />
        <TimeframeSelector
          active={activeTimeframe}
          onChange={setActiveTimeframe}
          options={tfState.options}
        />
      </div>

      {/* Chart canvas. With no candles and no price there is nothing to draw, and a bare black
          rectangle reads as a quiet market. The overlay below says which of the two is missing;
          it is only rendered when there is nothing underneath for it to bury. */}
      <div style={{ position: 'relative', flex: 1, minHeight: 0, display: 'flex' }}>
        <div ref={containerRef} style={{ ...s.canvas, flex: 1 }} />
        {bars1mCount + bars5mCount + bars1hCount === 0 && price === null && (
          <div style={s.emptyOverlay} data-testid="chart-empty-state">
            <div style={s.emptyCard}>
              <div style={s.emptyTitle}>No candles</div>
              <p style={s.emptyBody}>
                The socket is up and has sent {feedReceived} status snapshot{feedReceived === 1 ? '' : 's'}
                {' '}— severity, level, action — and no price or OHLCV. The chart stays empty rather than
                drawing another source&rsquo;s numbers.
              </p>
              <button
                type="button"
                style={s.emptyAction}
                onClick={() => {
                  const el = document.querySelector('[data-testid="nuclear-workspace"]');
                  if (el instanceof HTMLElement) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }}
              >
                Open the socket record
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Beside the chart, not over it. The legend and the alert overlay both
          sit on the canvas already; a third thing over it would bury two. */}
      {tfState.chartNotice && (
        <div role="status" style={{ padding: '2px 12px 4px', fontSize: 'var(--fs-micro)', lineHeight: 1.4, color: 'var(--text-dim)' }}>
          {tfState.chartNotice}
        </div>
      )}

      {barNotice && (
        <div role="status" style={{ padding: '2px 12px 4px', fontSize: 'var(--fs-micro)', lineHeight: 1.4, color: 'var(--warn)' }}>
          {barNotice}
        </div>
      )}

      {/* Nuclear zone overlay (red tint on alert) */}
      {isAlert && (
        <div style={{
          ...s.nuclearZone,
          background: `rgb(var(--loss-rgb) / ${Math.min(0.12, severity * 0.012)})`,
          borderColor: severityColor(severity),
        }} />
      )}

      {/* Prediction cone legend */}
      <div style={s.legend}>
        <span style={s.legendItem}>
          <span style={{ ...s.legendDot, background: isAlert ? 'var(--loss)' : tokenColor('--link') }} />
          AI Prediction Path
        </span>
        {isAlert && (
          <span style={{ ...s.legendItem, color: 'var(--loss)' }}>
            <AlertTriangle size={11} aria-hidden style={{ verticalAlign: '-1px' }} /> Nuclear Cone Active
          </span>
        )}
      </div>
    </div>
  );
});

export default NuclearCandleChart;

// ─── Styles ───────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  wrapper: {
    flex: 1, display: 'flex', flexDirection: 'column',
    background: 'var(--sunken)', position: 'relative', minWidth: 0,
  },
  headerRow: {
    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
    padding: '8px 12px',
    borderBottom: '1px solid var(--border)',
    flexShrink: 0,
  },
  priceHeader: {
    display: 'flex', alignItems: 'center', gap: 'var(--space-12)',
  },
  symbolLabel: {
    fontSize: 'var(--fs-body)', fontWeight: 800, color: 'var(--warn)', letterSpacing: 1,
  },
  midPrice: {
    fontSize: 'var(--fs-head)', fontWeight: 900, color: 'var(--text)', fontFamily: 'monospace',
  },
  changePct: {
    fontSize: 'var(--fs-label)', fontWeight: 700, fontFamily: 'monospace',
  },
  spread: {
    fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', fontFamily: 'monospace',
  },
  severityTag: {
    fontSize: 'var(--fs-micro)', fontWeight: 800, padding: '2px 8px',
    borderRadius: 4, fontFamily: 'monospace',
  },
  tfRow: {
    display: 'flex', gap: 'var(--space-4)',
  },
  tfBtn: {
    padding: '4px 10px', border: '1px solid',
    borderRadius: 4, fontSize: 'var(--fs-label)', fontWeight: 700,
    cursor: 'pointer', fontFamily: 'monospace',
    transition: 'all 0.15s ease',
  },
  canvas: {
    flex: 1, minHeight: 0,
  },
  emptyOverlay: {
    position: 'absolute', inset: 0, display: 'grid', placeItems: 'center',
    padding: 16, pointerEvents: 'none',
    // lightweight-charts paints its panes as absolutely-positioned canvases; without an explicit
    // layer this card is in the DOM, measured, and still underneath them.
    zIndex: 3,
  },
  emptyCard: {
    maxWidth: 430, textAlign: 'center', pointerEvents: 'auto',
    border: '1px solid var(--border)', borderRadius: 'var(--r-md)',
    background: 'color-mix(in srgb, var(--surface) 92%, transparent)',
    padding: '14px 16px',
  },
  emptyTitle: {
    fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 4,
  },
  emptyBody: {
    margin: '0 0 10px', fontSize: 'var(--fs-label)', lineHeight: 1.5, color: 'var(--text-dim)',
  },
  emptyAction: {
    padding: '5px 12px', borderRadius: 6, border: '1px solid var(--border)',
    background: 'var(--surface)', color: 'var(--link)', fontSize: 'var(--fs-label)',
    fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit',
  },
  nuclearZone: {
    position: 'absolute', inset: 0,
    border: '1px solid',
    pointerEvents: 'none',
    transition: 'background 0.4s ease, border-color 0.4s ease',
  },
  legend: {
    position: 'absolute', bottom: 8, left: 12,
    display: 'flex', gap: 'var(--space-12)', alignItems: 'center',
    pointerEvents: 'none',
  },
  legendItem: {
    display: 'flex', alignItems: 'center', gap: 'var(--space-4)',
    fontSize: 'var(--fs-micro)', color: 'var(--text-muted)',
  },
  legendDot: {
    width: 8, height: 8, borderRadius: '50%',
  },
};
