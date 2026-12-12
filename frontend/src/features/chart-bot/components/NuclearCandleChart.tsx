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
import { tokenColor } from '../../../lib/tokenColor';
import { canvasPx } from '../utils/design-tokens';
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
import { useNuclearStore, selectActiveBars } from '../store/nuclear-store';
import { fmtPrice, fmtPctRaw, fmtSpread } from '../../../lib/utils';
import { severityColor, severityInk } from '../types/nuclear';
import type { OHLCVBar } from '../types/nuclear';
import { toUTCSeconds as toUTC } from '../../../lib/chartTime';
import { assessBars } from '../../../lib/barQuality';
import { AlertTriangle } from 'lucide-react';

// ─── Helpers ──────────────────────────────────────────────────────────────────


function barToCandle(b: OHLCVBar): CandlestickData {
  return { time: toUTC(b.time), open: b.open, high: b.high, low: b.low, close: b.close };
}

// ─── Timeframe selector ───────────────────────────────────────────────────────

const TF_OPTIONS = ['1m', '5m', '1h'] as const;
type TF = typeof TF_OPTIONS[number];

const TimeframeSelector = memo(({
  active, onChange,
}: { active: TF; onChange: (tf: TF) => void }) => (
  <div style={s.tfRow}>
    {TF_OPTIONS.map((tf) => (
      <button
        key={tf}
        style={{
          ...s.tfBtn,
          background: active === tf ? '#1e3a5f' : 'transparent',
          color: active === tf ? 'var(--link)' : 'var(--text-muted)',
          borderColor: active === tf ? tokenColor('--link') : 'var(--raised)',
        }}
        onClick={() => onChange(tf)}
      >
        {tf}
      </button>
    ))}
  </div>
));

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
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef     = useRef<IChartApi | null>(null);
  const candleRef    = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const predHighRef  = useRef<ISeriesApi<'Area'> | null>(null);
  const predLowRef   = useRef<ISeriesApi<'Area'> | null>(null);
  const predMidRef   = useRef<ISeriesApi<'Line'> | null>(null);
  const markersRef   = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const rafRef       = useRef<number>(0);

  const bars          = useNuclearStore(selectActiveBars);
  const predPath      = useNuclearStore((s) => s.predictionPath);
  const nuclear       = useNuclearStore((s) => s.nuclear);
  const nuclearEvents = useNuclearStore((s) => s.nuclearEvents);
  const activeTimeframe = useNuclearStore((s) => s.activeTimeframe);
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
      lineColor:    'rgba(59,130,246,0.4)',
      topColor:     'rgba(59,130,246,0.08)',
      bottomColor:  'rgba(59,130,246,0.0)',
      lineWidth:    1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    });
    predHighRef.current = predHigh;

    // Prediction cone — lower bound
    const predLow = chart.addSeries(AreaSeries, {
      lineColor:    'rgba(59,130,246,0.4)',
      topColor:     'rgba(59,130,246,0.0)',
      bottomColor:  'rgba(59,130,246,0.08)',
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
  }, []);

  // ── Update candles ──────────────────────────────────────────────────────────

  /*
   * What the bars are worth — see `lib/barQuality.ts`. Derived from `bars`
   * rather than set inside the effect below, so it cannot outlive them.
   */
  const barQuality = useMemo(() => assessBars(bars ?? []), [bars]);
  const barNotice = barQuality.notice;

  useEffect(() => {
    if (!candleRef.current) return;
    if (!bars.length || !barQuality.usable) {
      candleRef.current.setData([]);
      return;
    }
    const sorted = [...bars].sort((a, b) => a.time - b.time);
    candleRef.current.setData(sorted.map(barToCandle));
    // Always scroll to the most recent candle after loading historical data
    chartRef.current?.timeScale().fitContent();
    chartRef.current?.timeScale().scrollToRealTime();
  }, [bars, barQuality.usable]);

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
    const coneColor = isAlert ? 'rgba(255,0,51,0.3)' : 'rgba(59,130,246,0.08)';
    const lineColor = isAlert ? 'rgba(255,0,51,0.6)' : 'rgba(59,130,246,0.4)';
    const midColor  = isAlert ? tokenColor('--bear') : tokenColor('--link');

    predHighRef.current?.applyOptions({ lineColor, topColor: coneColor, bottomColor: 'rgba(0,0,0,0)' });
    predLowRef.current?.applyOptions({ lineColor, topColor: 'rgba(0,0,0,0)', bottomColor: coneColor });
    predMidRef.current?.applyOptions({ color: midColor });

    predHighRef.current?.setData(highData);
    predLowRef.current?.setData(lowData);
    predMidRef.current?.setData(midData);
  }, [predPath, isAlert]);

  // ── Update event markers ────────────────────────────────────────────────────

  useEffect(() => {
    if (!markersRef.current || !nuclearEvents.length) return;
    const markers: SeriesMarker<Time>[] = nuclearEvents
      .filter((ev) => ev.severity >= 5)
      .map((ev) => ({
        time: toUTC(Math.floor(ev.ts / 1000)) as Time,
        position: 'aboveBar' as const,
        color: severityColor(ev.severity),
        shape: ev.severity >= 9 ? 'arrowDown' as const : 'circle' as const,
        text: `SEV${ev.severity}: ${ev.action.replace(/_/g, ' ').toUpperCase()}`,
        size: ev.severity >= 7 ? 2 : 1,
      }));
    markersRef.current.setMarkers(markers);
  }, [nuclearEvents]);

  // ── Nuclear overlay color ───────────────────────────────────────────────────

  useEffect(() => {
    if (!chartRef.current) return;
    chartRef.current.applyOptions({
      layout: {
        background: {
          color: isAlert ? '#0a0205' : tokenColor('--sunken'),
        },
      },
    });
  }, [isAlert]);

  return (
    <div style={s.wrapper}>
      {/* Header row */}
      <div style={s.headerRow}>
        <PriceHeader />
        <TimeframeSelector
          active={activeTimeframe}
          onChange={setActiveTimeframe}
        />
      </div>

      {/* Chart canvas */}
      <div ref={containerRef} style={s.canvas} />

      {/* Beside the chart, not over it. The legend and the alert overlay both
          sit on the canvas already; a third thing over it would bury two. */}
      {barNotice && (
        <div role="status" style={{ padding: '2px 12px 4px', fontSize: 'var(--fs-micro)', lineHeight: 1.4, color: 'var(--warn)' }}>
          {barNotice}
        </div>
      )}

      {/* Nuclear zone overlay (red tint on alert) */}
      {isAlert && (
        <div style={{
          ...s.nuclearZone,
          background: `rgba(255,0,51,${Math.min(0.12, severity * 0.012)})`,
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
