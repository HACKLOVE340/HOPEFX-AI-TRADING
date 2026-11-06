/**
 * LineChart — lightweight-charts line series wrapper.
 *
 * Used for equity curves, P&L over time, performance metrics.
 * Supports multiple named series with distinct colours.
 */

import React, { useEffect, useRef } from 'react'
import { tokenColor } from '../lib/tokenColor';
import {
  createChart,
  type IChartApi,
  type ISeriesApi,
  LineSeries,
  type LineData,
  type UTCTimestamp,
} from 'lightweight-charts';
import { useTheme } from './ThemeContext';

export interface LinePoint {
  time: number; // unix seconds
  value: number;
}

export interface LineSeries_ {
  name: string;
  data: LinePoint[];
  color?: string;
}

interface LineChartProps {
  series: LineSeries_[];
  height?: number;
  style?: React.CSSProperties;
  /** Show legend */
  legend?: boolean;
}

// Resolved per use, not at import: a module-scope array freezes the palette
// that happened to be live when the bundle evaluated, so a theme switch left
// the series lines in the previous theme's colours until a remount. This feeds
// a canvas renderer, so it must be a colour string — hence a function, not
// `var()`.
const defaultColors = (): string[] => [
  tokenColor('--link'), tokenColor('--gain'), tokenColor('--warn'), tokenColor('--loss'), tokenColor('--ai-model'),
];

function toLineData(p: LinePoint): LineData {
  return { time: p.time as UTCTimestamp, value: p.value };
}

export const LineChart: React.FC<LineChartProps> = ({
  series,
  height = 260,
  style,
  legend = true,
}) => {
  const containerRef  = useRef<HTMLDivElement>(null);
  const chartRef      = useRef<IChartApi | null>(null);
  const seriesRefs    = useRef<ISeriesApi<'Line'>[]>([]);
  const rafRef        = useRef<number>(0);
  const { theme }     = useTheme();
  const isDark        = theme === 'dark';

  // Create chart once
  useEffect(() => {
    if (!containerRef.current) return;

    const chart = createChart(containerRef.current, {
      width:  containerRef.current.clientWidth,
      height,
      layout: {
        background: { color: isDark ? tokenColor('--sunken') : '#ffffff' },
        textColor:  isDark ? tokenColor('--text-dim') : tokenColor('--text-muted'),
      },
      grid: {
        vertLines: { color: isDark ? tokenColor('--raised') : tokenColor('--text') },
        horzLines: { color: isDark ? tokenColor('--raised') : tokenColor('--text') },
      },
      rightPriceScale: { borderColor: isDark ? tokenColor('--border-strong') : tokenColor('--text') },
      timeScale: {
        borderColor: isDark ? tokenColor('--border-strong') : tokenColor('--text'),
        timeVisible: true,
      },
    });

    chartRef.current = chart;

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
      seriesRefs.current = [];
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [height]);

  // Update theme
  useEffect(() => {
    chartRef.current?.applyOptions({
      layout: {
        background: { color: isDark ? tokenColor('--sunken') : '#ffffff' },
        textColor:  isDark ? tokenColor('--text-dim') : tokenColor('--text-muted'),
      },
      grid: {
        vertLines: { color: isDark ? tokenColor('--raised') : tokenColor('--text') },
        horzLines: { color: isDark ? tokenColor('--raised') : tokenColor('--text') },
      },
    });
  }, [isDark]);

  // Sync series data
  useEffect(() => {
    if (!chartRef.current) return;

    // Remove old series
    seriesRefs.current.forEach((s) => {
      try { chartRef.current?.removeSeries(s); } catch { /* already removed */ }
    });
    seriesRefs.current = [];

    // Add new series
    series.forEach((s, i) => {
      const color = s.color ?? defaultColors()[i % defaultColors().length] ?? tokenColor('--link');
      const ls = chartRef.current!.addSeries(LineSeries, {
        color,
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: true,
        crosshairMarkerVisible: true,
      });
      ls.setData(s.data.map(toLineData));
      seriesRefs.current.push(ls);
    });

    chartRef.current.timeScale().fitContent();
    chartRef.current.timeScale().scrollToRealTime();
  }, [series]);

  return (
    <div style={{ position: 'relative', ...style }}>
      <div ref={containerRef} style={{ width: '100%', height }} />
      {legend && series.length > 1 && (
        <div style={legendStyle}>
          {series.map((s, i) => (
            <span key={s.name} style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-4)', fontSize: 'var(--fs-label)'}}>
              <span style={{
                background: s.color ?? defaultColors()[i % defaultColors().length],
                borderRadius: 2,
                display: 'inline-block',
                height: 3,
                width: 16,
              }} />
              {s.name}
            </span>
          ))}
        </div>
      )}
    </div>
  );
};

const legendStyle: React.CSSProperties = {
  bottom: 8,
  color: 'var(--text-dim)',
  display: 'flex',
  flexWrap: 'wrap',
  gap: 'var(--space-12)',
  left: 8,
  position: 'absolute',
};
