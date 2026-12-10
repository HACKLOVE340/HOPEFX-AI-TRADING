/**
 * The chart card draws a line series (the equity curve), not only candles.
 *
 * Before 2026-12-08 ChartPanelBody read `series[0].candles` only, so an
 * equity-curve descriptor (kind "line", points) rendered no chart at all.
 * Points below are SYNTHETIC.
 */
import React from 'react';
import { render, screen } from '@testing-library/react';
import { createChart, LineSeries } from 'lightweight-charts';
import { describe, expect, it, vi } from 'vitest';

import { ChartPanelBody } from '../components/chat/core/genui/ChartPanel';

const LINE_PROPS = {
  series: [{ id: 'equity', label: 'Equity', kind: 'line', points: [{ t: 1764547200, v: 100000 }, { t: 1764633600, v: 100250 }] }],
  summary: [],
  warnings: [],
  synthetic: false,
};

describe('ChartPanel line series', () => {
  it('draws a line through the points and names it for a screen reader', () => {
    const chart = vi.mocked(createChart);
    chart.mockClear();
    render(<ChartPanelBody id="t-line" props={LINE_PROPS} />);
    const img = screen.getByRole('img');
    expect(img.getAttribute('aria-label')).toMatch(/Equity: 2 points, last 100250/);
    const api = chart.mock.results[0]?.value as { addSeries: ReturnType<typeof vi.fn> };
    expect(api.addSeries).toHaveBeenCalledWith(LineSeries, expect.anything());
    const series = api.addSeries.mock.results[0]!.value as { setData: ReturnType<typeof vi.fn> };
    expect(series.setData).toHaveBeenCalledWith([
      { time: 1764547200, value: 100000 },
      { time: 1764633600, value: 100250 },
    ]);
  });

  it('a line series has no symbol or timeframe controls to re-read', () => {
    render(<ChartPanelBody id="t-line-2" props={LINE_PROPS} />);
    expect(screen.queryByText('Symbol')).toBeNull();
  });
});
