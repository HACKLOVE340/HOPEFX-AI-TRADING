import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const { replayApi } = vi.hoisted(() => ({
  replayApi: {
    listSessions: vi.fn(),
    createSession: vi.fn(),
    stepSession: vi.fn(),
    runSession: vi.fn(),
    deleteSession: vi.fn(),
  },
}));

vi.mock('../hooks/useApi', () => ({ replayApi }));

import ReplayPage from '../pages/ReplayPage';

const session = {
  session_id: 'replay-regression-1',
  symbol: 'XAUUSD',
  timeframe: 'H1',
  start_date: '2024-01-01',
  end_date: '2024-06-30',
  current_bar: 4,
  total_bars: 100,
  status: 'created',
  current_price: 2050,
  equity: 100000,
  pnl: 0,
  trades: [],
  bars: [],
  created_at: '2024-01-01',
};

function LocationProbe() {
  return <output aria-label="Current route">{useLocation().pathname}</output>;
}

function renderPage() {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });

  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/replay']}>
        <ReplayPage />
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  replayApi.listSessions.mockResolvedValue({ data: { sessions: [] } });
});

afterEach(() => {
  cleanup();
});

describe('Replay empty state and failures', () => {
  it('opens session creation from the empty state without leaving Replay', async () => {
    const user = userEvent.setup();
    renderPage();

    await screen.findByText('No replay sessions');
    await user.click(screen.getByRole('button', { name: /New replay session/i }));

    expect(screen.getByText('New Replay Session')).toBeVisible();
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/replay');
    expect(replayApi.createSession).not.toHaveBeenCalled();
  });

  it('shows a retryable error instead of a false empty state when sessions fail to load', async () => {
    replayApi.listSessions
      .mockRejectedValueOnce({ response: { data: { detail: 'Replay store unavailable' } } })
      .mockResolvedValueOnce({ data: { sessions: [] } });
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByRole('alert')).toHaveTextContent('Replay store unavailable');
    expect(screen.queryByText('No replay sessions')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry loading sessions' }));

    expect(await screen.findByText('No replay sessions')).toBeVisible();
    expect(replayApi.listSessions).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/replay');
  });

  it('announces a creation refusal accessibly and keeps the form values for retry', async () => {
    replayApi.createSession.mockRejectedValue({
      response: { data: { detail: 'History unavailable for these dates' } },
    });
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole('button', { name: /New Session/ }));
    await user.selectOptions(screen.getByLabelText('Timeframe'), 'D1');
    await user.click(screen.getByRole('button', { name: 'Create Session' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('History unavailable for these dates');
    expect(screen.getByLabelText('Timeframe')).toHaveValue('D1');
    expect(screen.getByText('New Replay Session')).toBeVisible();
  });

  it('creates with the existing API payload, selects the result, and refreshes sessions', async () => {
    replayApi.createSession.mockResolvedValue({ data: session });
    const user = userEvent.setup();
    renderPage();

    await screen.findByText('No replay sessions');
    await user.click(screen.getByRole('button', { name: /New Session/ }));
    await user.click(screen.getByRole('button', { name: 'Create Session' }));

    await waitFor(() => {
      expect(replayApi.createSession).toHaveBeenCalledWith({
        symbol: 'XAUUSD',
        timeframe: 'H1',
        start_date: '2024-01-01',
        end_date: '2024-06-30',
      });
    });
    expect(await screen.findByRole('heading', { name: 'XAUUSD · H1' })).toBeVisible();
    expect(screen.queryByText('New Replay Session')).not.toBeInTheDocument();
    await waitFor(() => expect(replayApi.listSessions).toHaveBeenCalledTimes(2));
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/replay');
  });

  it.each([
    ['stepSession', 'Step', 'Could not step replay'],
    ['runSession', 'Run 10', 'Could not run replay'],
    ['deleteSession', 'Delete', 'Could not delete replay'],
  ])('surfaces %s failures and keeps the selected session', async (operation, buttonName, message) => {
    replayApi.listSessions.mockResolvedValue({ data: { sessions: [session] } });
    replayApi[operation as 'stepSession' | 'runSession' | 'deleteSession'].mockRejectedValue({
      response: { data: { detail: message } },
    });
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByText('XAUUSD · H1'));
    await user.click(screen.getByRole('button', { name: buttonName }));

    expect(await screen.findByRole('alert')).toHaveTextContent(message);
    expect(screen.getByRole('heading', { name: 'XAUUSD · H1' })).toBeVisible();
    expect(replayApi[operation as 'stepSession' | 'runSession' | 'deleteSession']).toHaveBeenCalled();
  });
});
