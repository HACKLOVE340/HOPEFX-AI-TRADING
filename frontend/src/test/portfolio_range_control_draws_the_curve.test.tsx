/**
 * Batch item 2 — /portfolio "3M does nothing".
 *
 * Browser run 2026-12-07: the 3M button is not covered, the click selects it,
 * and `/api/performance/account/equity-curve` answered 200 with points — but the
 * Equity Curve panel body stayed blank under every range. Cause: the chart is
 * created by a mount-once effect (`[]` deps), and on mount the curve is still
 * empty, so the panel renders "Awaiting equity data…" with no container; when
 * points arrive the container appears but the chart is never created, and the
 * data effect returns early because there is no series. Every range button
 * then has nothing to draw into.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, cleanup, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const seriesSetData: unknown[][] = [];
const createChart = vi.fn(() => ({
  addSeries: vi.fn(() => ({
    setData: (d: unknown[]) => { seriesSetData.push(d); },
    update: vi.fn(),
    createPriceLine: vi.fn(() => ({})),
    removePriceLine: vi.fn(),
    applyOptions: vi.fn(),
  })),
  timeScale: vi.fn(() => ({ fitContent: vi.fn(), scrollToRealTime: vi.fn() })),
  priceScale: vi.fn(() => ({ applyOptions: vi.fn() })),
  applyOptions: vi.fn(),
  remove: vi.fn(),
  resize: vi.fn(),
}));
vi.mock('lightweight-charts', () => ({
  createChart: (...a: unknown[]) => (createChart as unknown as (...x: unknown[]) => unknown)(...a),
  AreaSeries: { type: 'Area' }, LineSeries: { type: 'Line' },
  HistogramSeries: { type: 'Histogram' }, CandlestickSeries: { type: 'Candlestick' },
  ColorType: { Solid: 'solid', VerticalGradient: 'gradient' },
  LineStyle: { Dashed: 2 },
}));

import { useStore } from '../store';
import { EquityCurveChart } from '../components/charts/EquityCurveChart';

const DAY = 86_400_000;
const pt = (msAgo: number, equity: number) => ({
  timestamp: new Date(Date.now() - msAgo).toISOString(), equity, drawdown: 0, balance: equity,
});

function renderChart() {
  return render(<MemoryRouter><EquityCurveChart /></MemoryRouter>);
}

beforeEach(() => {
  createChart.mockClear();
  seriesSetData.length = 0;
  useStore.setState({ equityCurve: [] } as never);
});
afterEach(cleanup);

describe('the equity-curve range control has a chart to draw into', () => {
  it('creates the chart when points arrive after mount, and draws them', async () => {
    renderChart();
    expect(screen.getByText(/Awaiting equity data/)).toBeTruthy();
    await act(async () => {
      useStore.setState({ equityCurve: [pt(2 * DAY, 100_000), pt(DAY, 100_500)] } as never);
    });
    expect(createChart).toHaveBeenCalled();
    expect(seriesSetData.some((d) => d.length === 2)).toBe(true);
  });

  it('3M redraws only the points inside the window', async () => {
    renderChart();
    await act(async () => {
      useStore.setState({ equityCurve: [pt(200 * DAY, 90_000), pt(10 * DAY, 100_000), pt(DAY, 101_000)] } as never);
    });
    seriesSetData.length = 0;
    fireEvent.click(screen.getByRole('button', { name: '3M' }));
    expect(seriesSetData.some((d) => d.length === 2)).toBe(true);
  });

  it('says so when the chosen range holds no points, instead of a blank panel', async () => {
    renderChart();
    await act(async () => {
      useStore.setState({ equityCurve: [pt(200 * DAY, 90_000), pt(150 * DAY, 95_000)] } as never);
    });
    fireEvent.click(screen.getByRole('button', { name: '1W' }));
    expect(await screen.findByText(/No equity points in the last 1W/i)).toBeTruthy();
  });
});
