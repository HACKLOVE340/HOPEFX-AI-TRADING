import React from 'react';
import { render, screen } from '@testing-library/react';
import { createChart } from 'lightweight-charts';
import { describe, expect, it, vi } from 'vitest';

import { CandleChart } from '../components/CandleChart';

const valid = [
  { time: 1_700_000_000, open: 100, high: 105, low: 99, close: 104 },
  { time: 1_700_000_060, open: 104, high: 108, low: 103, close: 107 },
];

describe('shared CandleChart data guard', () => {
  it('clears impossible data and names the problem instead of drawing it', () => {
    vi.mocked(createChart).mockClear();
    render(<CandleChart data={[{ time: 1_700_000_000, open: 100, high: 99, low: 98, close: 101 }]} />);

    expect(screen.getByRole('status')).toHaveTextContent(/impossible/i);
    const chart = vi.mocked(createChart).mock.results[0]?.value as {
      addSeries: ReturnType<typeof vi.fn>;
    };
    const series = chart.addSeries.mock.results[0]?.value as {
      setData: ReturnType<typeof vi.fn>;
      update: ReturnType<typeof vi.fn>;
    };
    expect(series.setData).toHaveBeenCalledWith([]);
    expect(series.update).not.toHaveBeenCalled();
  });

  it('accepts a valid series and applies a live tick to its current candle', () => {
    vi.mocked(createChart).mockClear();
    const { rerender } = render(<CandleChart data={valid} />);
    const chart = vi.mocked(createChart).mock.results[0]?.value as {
      addSeries: ReturnType<typeof vi.fn>;
    };
    const series = chart.addSeries.mock.results[0]?.value as {
      setData: ReturnType<typeof vi.fn>;
      update: ReturnType<typeof vi.fn>;
    };
    expect(series.setData).toHaveBeenCalledWith(valid);

    rerender(<CandleChart data={valid} tick={{ time: 1_700_000_060, bid: 106, ask: 108 }} />);
    expect(series.update).toHaveBeenCalledWith({
      time: 1_700_000_060,
      open: 104,
      high: 108,
      low: 103,
      close: 107,
    });
    expect(screen.queryByRole('status')).toBeNull();
  });
});
