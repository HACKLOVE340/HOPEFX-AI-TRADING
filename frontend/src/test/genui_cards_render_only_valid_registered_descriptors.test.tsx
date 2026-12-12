/**
 * ui/1.0 cards in the chat (docs/ai/GENERATIVE_UI.md).
 *
 * The browser draws a card only when the descriptor validates AND its component
 * is registered; anything else falls back to the plain lookup summary. Every
 * card names its source route and read time; a missing figure reads
 * "Unavailable" with its reason. All data here is SYNTHETIC.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, within, waitFor } from '@testing-library/react';
import React from 'react';

const ohlcv = vi.fn();
vi.mock('../hooks/useApi', () => ({ tradingApi: { ohlcv: (...a: unknown[]) => ohlcv(...a) } }));

import ChatToolResults, { type ChatToolOutcome } from '../components/ai/ChatToolResults';
import { validateDescriptor } from '../components/chat/core/genui/descriptor';
import { toCandles } from '../components/chat/core/genui/ChartPanel';

const READ_AT = '2026-12-07T10:00:00+00:00';
const prov = { tool: 'assistant.risk_status', endpoint: '/api/trading/risk', status: 200, read_at: READ_AT };

const riskCard = {
  schema_version: '1.0', id: 'risk_status-0-a', component: 'metric_card', presentation: 'inline',
  title: 'Account risk', state: 'ready', provenance: prov,
  props: { metrics: [
    { key: 'equity', label: 'Equity', value: 990, format: 'currency', unit: 'USD', tone: 'neutral' },
    { key: 'max_drawdown', label: 'Max drawdown', value: null, format: 'percent', tone: 'neutral',
      unavailable_reason: 'fewer than two equity readings; drawdown is not measured' },
  ], note: null },
  actions: [{ id: 'open_drilldown', label: 'Open the page', params: {} }, { id: 'copy_values', label: 'Copy', params: {} }],
  drilldown: { route: '/portfolio', label: 'Open Portfolio', query: {} },
  permissions: { read_only: true, min_role: 'starter' },
};

const outcome = (ui: unknown): ChatToolOutcome => ({
  tool: 'assistant.risk_status', ok: true, error: null,
  data: { endpoint: '/api/trading/risk', available: true, result: { equity: 990 } }, ui,
});

describe('generative UI cards', () => {
  beforeEach(() => ohlcv.mockReset());

  it('draws a valid card with its source, and says why a figure is missing', () => {
    render(<ChatToolResults tools={[outcome(riskCard)]} />);
    const card = screen.getByRole('region', { name: 'Account risk' });
    expect(within(card).getByText('990 USD')).toBeTruthy();
    expect(within(card).getByText('Unavailable')).toBeTruthy();
    expect(within(card).getByText(/drawdown is not measured/)).toBeTruthy();
    expect(within(card).getByText(/GET \/api\/trading\/risk/)).toBeTruthy();
    expect(within(card).getByRole('link', { name: /Open Portfolio/ }).getAttribute('href')).toBe('/portfolio');
  });

  it.each([
    ['an unknown key', { ...riskCard, html: '<b>x</b>' }],
    ['an unknown component', { ...riskCard, component: 'iframe_panel' }],
    ['an external drill-down', { ...riskCard, drilldown: { route: 'https://evil.example', label: 'x', query: {} } }],
    ['a protocol-relative drill-down', { ...riskCard, drilldown: { route: '//evil.example', label: 'x', query: {} } }],
    ['an external provenance URL', { ...riskCard, provenance: { ...prov, endpoint: 'https://evil.example/api' } }],
    ['an unknown action', { ...riskCard, actions: [{ id: 'place_order', label: 'Buy', params: {} }] }],
    ['another schema version', { ...riskCard, schema_version: '2.0' }],
  ])('refuses %s and falls back to the plain summary', (_why, ui) => {
    expect(validateDescriptor(ui)).toBeNull();
    render(<ChatToolResults tools={[outcome(ui)]} />);
    expect(screen.getByRole('region', { name: /Looked up: Risk snapshot/ })).toBeTruthy();
    expect(document.querySelector('[data-genui]')).toBeNull();
  });

  it('keeps the plain summary for a saved turn with no card', () => {
    render(<ChatToolResults tools={[outcome(undefined)]} />);
    expect(screen.getByRole('region', { name: /Looked up: Risk snapshot/ })).toBeTruthy();
  });

  it('sorts a table from its header and says the sort order', () => {
    const table = {
      ...riskCard, id: 'recent_incidents-0-b', component: 'data_table', title: 'Recent incidents',
      provenance: { ...prov, tool: 'assistant.recent_incidents', endpoint: '/api/status/incidents' },
      props: {
        columns: [{ key: 'date', label: 'Date', format: 'text', sortable: true },
          { key: 'uptime_pct', label: 'Uptime', format: 'percent', sortable: true }],
        rows: [{ date: '2026-12-01', uptime_pct: 99 }, { date: '2026-12-03', uptime_pct: 80 }],
        filterable: true, total: 2, empty_text: 'none',
      },
    };
    render(<ChatToolResults tools={[{ ...outcome(table), tool: 'assistant.recent_incidents' }]} />);
    const header = screen.getByRole('columnheader', { name: /Uptime/ });
    fireEvent.click(within(header).getByRole('button'));
    expect(header.getAttribute('aria-sort')).toBe('ascending');
    const cells = screen.getAllByRole('cell').map(c => c.textContent);
    expect(cells.indexOf('80%')).toBeLessThan(cells.indexOf('99%'));
  });

  it('draws a chart, warns that it is synthetic, and re-reads the route when the timeframe changes', async () => {
    const chart = {
      ...riskCard, id: 'market_chart-0-c', component: 'chart_panel', title: 'XAUUSD · 1d', state: 'stale',
      state_reason: 'The last bar is from 2023-11-18; older than this timeframe\'s freshness window.',
      provenance: { ...prov, tool: 'assistant.market_chart', endpoint: '/api/trading/ohlcv/XAUUSD' },
      props: {
        series: [{ id: 'p', label: 'XAUUSD 1d', kind: 'candlestick', points: [],
          candles: [{ t: 1_700_000_000, o: 10, h: 11, l: 9, c: 10.5 }, { t: 1_700_086_400, o: 11, h: 12, l: 10, c: 11.5 }] }],
        symbol: 'XAUUSD', timeframe: '1d',
        controls: { timeframes: ['1h', '1d'], symbols: ['XAUUSD'], selected_timeframe: '1d', selected_symbol: 'XAUUSD' },
        summary: [], warnings: ['The data behind this answer is synthetic. It is not a market price.'], synthetic: true,
      },
    };
    ohlcv.mockResolvedValue({ data: [
      { timestamp: 1_700_000_000, open: 1, high: 2, low: 0.5, close: 1.5, source: 'synthetic_test' },
    ] });
    render(<ChatToolResults tools={[{ ...outcome(chart), tool: 'assistant.market_chart' }]} />);
    const card = screen.getByRole('region', { name: 'XAUUSD · 1d' });
    expect(within(card).getByRole('img', { name: /XAUUSD 1d: 2 candles/ })).toBeTruthy();
    expect(within(card).getByText(/synthetic/)).toBeTruthy();
    expect(within(card).getByText(/older than this timeframe/)).toBeTruthy();
    fireEvent.change(within(card).getByLabelText('Timeframe'), { target: { value: '1h' } });
    await waitFor(() => expect(ohlcv).toHaveBeenCalledWith('XAUUSD', '1h', 60));
    expect(await within(card).findByText(/synthetic\. It is not a market price/)).toBeTruthy();
    expect(within(card).getByText(/Re-read GET \/api\/trading\/ohlcv\/XAUUSD/)).toBeTruthy();
  });

  it('orders unique bars by timestamp before chart conversion', () => {
    const { candles, reason } = toCandles([
      { timestamp: 20, open: 1, high: 3, low: 1, close: 2 },
      { timestamp: 10, open: 1, high: 3, low: 1, close: 2 },
    ]);
    expect(reason).toBeNull();
    expect(candles.map(c => c.t)).toEqual([10, 20]);
  });

  it('refuses duplicate timestamps instead of hiding the source defect by keeping the later bar', () => {
    const { candles, reason } = toCandles([
      { timestamp: 20, open: 1, high: 3, low: 1, close: 2 },
      { timestamp: 10, open: 1, high: 3, low: 1, close: 2 },
      { timestamp: 20, open: 1, high: 3, low: 1, close: 2 },
    ]);
    expect(candles).toEqual([]);
    expect(reason).toMatch(/timestamp/i);
    expect(toCandles([{ timestamp: 'nope', open: 1 }]).reason).toMatch(/timestamp/i);
    expect(toCandles([]).reason).toMatch(/no bars/);
  });
});
