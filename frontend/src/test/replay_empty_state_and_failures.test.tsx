import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const { replayApi, tradingApi } = vi.hoisted(() => ({
  replayApi: Object.fromEntries([
    'listSessions', 'createSession', 'getSession', 'stepSession', 'runSession',
    'deleteSession', 'play', 'pause', 'resume', 'stop', 'setSpeed', 'placeOrder',
  ].map(name => [name, vi.fn()])),
  tradingApi: { symbols: vi.fn() },
}));
vi.mock('../hooks/useApi', () => ({ replayApi, tradingApi }));

import ReplayPage from '../pages/ReplayPage';

const session = {
  session_id: 'repair-replay-1', symbol: 'XAUUSD', timeframe: 'H1',
  start_date: '2024-01-01', end_date: '2024-06-30', current_bar: 4,
  total_bars: 100, status: 'idle', current_price: 2050, equity: 100000,
  pnl: 0, trades: [], bars: [], created_at: '2024-01-01',
};

function LocationProbe() {
  return <output aria-label="Current route">{useLocation().pathname}</output>;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: {
    queries: { retry: false, gcTime: 0 }, mutations: { retry: false },
  } });
  return render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={['/replay']}>
      <ReplayPage /><LocationProbe />
    </MemoryRouter>
  </QueryClientProvider>);
}

beforeEach(() => {
  vi.resetAllMocks();
  replayApi.listSessions!.mockResolvedValue({ data: { sessions: [] } });
  tradingApi.symbols.mockResolvedValue({ data: [
    { symbol: 'XAUUSD', description: 'Gold vs US Dollar', category: 'metals' },
  ] });
});

describe('Replay keeps its existing work and failures on the page (F-35)', () => {
  it('opens session creation from the empty state without leaving Replay', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText('No replay sessions');
    // The empty-state call to action is named for what it does, so it does not share an
    // accessible name with the header's "+ New Session" or the form heading.
    await user.click(screen.getByRole('button', { name: 'Create the first session' }));
    expect(screen.getByRole('heading', { name: 'New Replay Session' })).toBeVisible();
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/replay');
    expect(replayApi.createSession).not.toHaveBeenCalled();
  });

  it('shows sessions from the bare array the endpoint returns (F-245)', async () => {
    // The endpoint answers `[{...}]`; this page used to read `.sessions` off that array and show
    // "No replay sessions" over two real sessions. The list must accept the shape the server sends.
    replayApi.listSessions!.mockResolvedValue({ data: [session] });
    renderPage();
    expect(await screen.findByText('XAUUSD · H1')).toBeVisible();
    expect(screen.getByText('4/100 bars')).toBeVisible();
    expect(screen.queryByText('No replay sessions')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/replay');
  });

  it('distinguishes an unreadable list from an empty one, and retries in place', async () => {
    replayApi.listSessions!.mockRejectedValueOnce({ response: { data: { detail: 'Replay store unavailable' } } });
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByRole('alert')).toHaveTextContent('Replay store unavailable');
    expect(screen.queryByText('No replay sessions')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry loading sessions' }));
    expect(await screen.findByText('No replay sessions')).toBeVisible();
    expect(replayApi.listSessions).toHaveBeenCalledTimes(2);
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/replay');
  });

  it('announces a creation refusal before selection and retains fields for correction', async () => {
    replayApi.createSession!.mockRejectedValue({ response: { data: { detail: 'History unavailable for these dates' } } });
    const user = userEvent.setup();
    renderPage();
    await user.click(screen.getByRole('button', { name: /New Session/ }));
    await user.selectOptions(screen.getByLabelText('Timeframe'), 'D1');
    await user.click(screen.getByRole('button', { name: 'Create Session' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('History unavailable for these dates');
    expect(screen.getByLabelText('Timeframe')).toHaveValue('D1');
    expect(screen.getByText('New Replay Session')).toBeVisible();
  });

  it('creates with the existing payload, selects the result and refreshes the list', async () => {
    replayApi.createSession!.mockResolvedValue({ data: session });
    const user = userEvent.setup();
    renderPage();
    await screen.findByText('No replay sessions');
    await user.click(screen.getByRole('button', { name: /New Session/ }));
    await user.click(screen.getByRole('button', { name: 'Create Session' }));
    await waitFor(() => expect(replayApi.createSession).toHaveBeenCalledWith({
      symbol: 'XAUUSD', timeframe: 'H1', start_date: '2024-01-01', end_date: '2024-06-30',
    }));
    expect(await screen.findByText(/Engine transport/)).toBeVisible();
    expect(screen.queryByText('New Replay Session')).not.toBeInTheDocument();
    await waitFor(() => expect(replayApi.listSessions).toHaveBeenCalledTimes(2));
    expect(screen.getByLabelText('Current route')).toHaveTextContent('/replay');
  });

  it.each([
    ['stepSession', 'Step', 'Cannot advance replay'],
    ['runSession', 'Run 10', 'Cannot run replay'],
    ['deleteSession', 'Delete', 'Cannot delete replay'],
  ])('shows a %s refusal without losing the selected session', async (method, name, detail) => {
    replayApi.listSessions!.mockResolvedValue({ data: { sessions: [session] } });
    replayApi[method!]!.mockRejectedValue({ response: { data: { detail } } });
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByText('XAUUSD · H1'));
    await user.click(screen.getByRole('button', { name }));
    expect(await screen.findByRole('alert')).toHaveTextContent(detail!);
    expect(screen.getByText(/Engine transport/)).toBeVisible();
    expect(replayApi[method!]!).toHaveBeenCalled();
  });
});
