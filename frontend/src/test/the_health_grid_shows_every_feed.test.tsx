/**
 * The one panel that claims to be a map of every data-layer feed must include
 * the feed that prices almost every symbol.
 *
 * `OrchestratorHealthGrid` renders `/api/data-layer/feeds`, and that response has
 * carried a `multi_source_feed` block since the price path was repaired — the
 * feed that prices the seven non-gold symbols. The panel drew gold's providers
 * and the news feeds and skipped it, so a deployment where every non-gold
 * instrument was silent showed a grid with nothing red on it. That is the "no
 * price movements, nothing at all" report as seen from the diagnostics page: the
 * symbol simply was not in the list.
 *
 * The labels are also load-bearing. A symbol with no configured source and a
 * symbol whose provider has not answered yet both have no `last_update`, and
 * reading the first as "waiting" tells the operator to give it a moment about a
 * variable nobody has set.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const healthMock = vi.fn();
const feedsMock = vi.fn();

vi.mock('../hooks/useApi', () => ({
  dataLayerApi: {
    health: (...a: unknown[]) => healthMock(...a),
    feeds: (...a: unknown[]) => feedsMock(...a),
  },
}));

import {
  OrchestratorHealthGrid,
  multiSymbolState,
} from '../components/panels/OrchestratorHealthGrid';

describe('multiSymbolState', () => {
  it('calls a symbol with no serviceable source unpriced, not waiting', () => {
    expect(multiSymbolState({ serviceable_sources: [] })).toEqual({
      tone: 'unpriced',
      label: 'no source configured',
    });
  });

  it('names the providers a stuck symbol is waiting on', () => {
    expect(multiSymbolState({ serviceable_sources: ['yfinance'] })).toEqual({
      tone: 'waiting',
      label: 'waiting on yfinance',
    });
  });

  it('reports a fresh tick as live', () => {
    expect(multiSymbolState({ serviceable_sources: ['twelve_data'], fresh: true })).toEqual({
      tone: 'live',
      label: 'live',
    });
  });

  it('gives the age of a stale tick in seconds', () => {
    expect(
      multiSymbolState({
        serviceable_sources: ['twelve_data'],
        fresh: false,
        last_update: '2026-11-06T10:00:00+00:00',
        age_s: 412.4,
      }),
    ).toEqual({ tone: 'stale', label: '412s old' });
  });

  it('does not invent a state for a symbol it was not told about', () => {
    expect(multiSymbolState(undefined).tone).toBe('waiting');
  });
});

const FEEDS = {
  gold_feed: { feed_health: {} },
  news_feeds: {},
  multi_source_feed: {
    running: true,
    healthy: false,
    message: '',
    symbols: {
      EURUSD: { serviceable_sources: ['yfinance'], fresh: true },
      GBPUSD: { serviceable_sources: ['yfinance'], fresh: false, last_update: '2026-11-06T09:00:00+00:00', age_s: 900 },
      XAUUSD: { serviceable_sources: [] },
    },
  },
};

function renderGrid() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <OrchestratorHealthGrid />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  healthMock.mockReset();
  feedsMock.mockReset();
  healthMock.mockResolvedValue({ data: { status: 'ok', components: {} } });
  feedsMock.mockResolvedValue({ data: FEEDS });
});

afterEach(cleanup);

describe('the orchestrator health grid', () => {
  it('lists the multi-symbol feed and each symbol it prices', async () => {
    renderGrid();
    await userEvent.click(await screen.findByRole('button', { name: /feeds/i }));

    expect(await screen.findByText(/Multi-Symbol Feed/i)).toBeTruthy();
    expect(screen.getByText(/running/)).toBeTruthy();

    // Every symbol the feed reports is a row, not just gold's.
    for (const symbol of ['EURUSD', 'GBPUSD', 'XAUUSD']) {
      expect(screen.getByText(symbol)).toBeTruthy();
    }
    expect(screen.getByText('live')).toBeTruthy();
    expect(screen.getByText('900s old')).toBeTruthy();
    expect(screen.getByText('no source configured')).toBeTruthy();
  });

  it('says why the feed is empty rather than showing nothing', async () => {
    feedsMock.mockResolvedValue({
      data: {
        ...FEEDS,
        multi_source_feed: {
          running: false,
          message: 'Data feed singleton has not been initialised',
          symbols: {},
        },
      },
    });
    renderGrid();
    await userEvent.click(await screen.findByRole('button', { name: /feeds/i }));

    await waitFor(() =>
      expect(screen.getByText(/Data feed singleton has not been initialised/)).toBeTruthy(),
    );
    expect(screen.getByText(/stopped/)).toBeTruthy();
  });
});
