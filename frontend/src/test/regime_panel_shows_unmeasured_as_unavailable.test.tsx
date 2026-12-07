/**
 * T-03 — /dashboard Market Regime showed "Ranging · 50.0% · Medium · Neutral"
 * beside "Insufficient data for regime detection".
 *
 * `api/trading.py::get_regime_status` starts from defaults
 * (regime="ranging", confidence=0.5, volatility="medium", trend="neutral") and
 * returns them unchanged when fewer than 20 bars were fetched, with
 * `data_source: "fallback"` and `bars_analyzed: <n>`. The panel printed the
 * defaults as measurements. It also compared `trend` with "up"/"down" while
 * the server sends "bullish"/"bearish", so a measured trend always read
 * "→ Neutral".
 *
 * Rule: a figure the server did not measure is shown as "Unavailable", with
 * the reason, never as its default.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const regime = vi.fn();
vi.mock('../hooks/useApi', async (orig) => {
  const real = await orig<typeof import('../hooks/useApi')>();
  return { ...real, tradingApi: { ...real.tradingApi, regime: (...a: unknown[]) => regime(...a) } };
});

import { MarketRegimePanel } from '../pages/Dashboard';

const renderPanel = () => render(<MemoryRouter><MarketRegimePanel /></MemoryRouter>);

beforeEach(() => regime.mockReset());
afterEach(cleanup);

describe('T-03: the regime panel never prints a default as a measurement', () => {
  it('fallback payload: every figure is Unavailable, with the server reason', async () => {
    regime.mockResolvedValue({ data: {
      regime: 'ranging', current_regime: 'ranging', confidence: 0.5, volatility: 'medium', trend: 'neutral',
      description: 'Insufficient data for regime detection', data_source: 'fallback', bars_analyzed: 0,
    } });
    renderPanel();
    expect(await screen.findByText(/Insufficient data for regime detection/)).toBeTruthy();
    expect(screen.queryByText('Ranging')).toBeNull();
    expect(screen.queryByText('50.0%')).toBeNull();
    expect(screen.queryByText('Medium')).toBeNull();
    expect(screen.queryByText(/Neutral/)).toBeNull();
    expect(screen.getAllByText('Unavailable').length).toBe(4);
  });

  it('measured payload: shows the figures, and a bullish trend reads bullish', async () => {
    regime.mockResolvedValue({ data: {
      regime: 'trending_up', confidence: 0.72, volatility: 'high', trend: 'bullish',
      description: 'Bullish trend', data_source: 'yfinance', bars_analyzed: 100,
    } });
    renderPanel();
    expect(await screen.findByText('Trending Up')).toBeTruthy();
    expect(screen.getByText('72.0%')).toBeTruthy();
    expect(screen.getByText('High')).toBeTruthy();
    expect(screen.getByText('↑ Bullish')).toBeTruthy();
    expect(screen.queryByText('Unavailable')).toBeNull();
  });

  it('regime router without bars: regime and confidence shown, volatility and trend Unavailable', async () => {
    regime.mockResolvedValue({ data: {
      regime: 'trending_down', confidence: 0.81, volatility: 'medium', trend: 'neutral',
      description: 'Insufficient data for regime detection', data_source: 'regime_router',
    } });
    renderPanel();
    expect(await screen.findByText('Trending Down')).toBeTruthy();
    expect(screen.getByText('81.0%')).toBeTruthy();
    expect(screen.getAllByText('Unavailable').length).toBe(2);
    expect(screen.queryByText('Medium')).toBeNull();
  });
});
