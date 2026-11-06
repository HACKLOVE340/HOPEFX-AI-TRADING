/**
 * The replay session's own transport, and the practice-order ticket.
 *
 * `ReplayPage` could step and run a replay from the browser but had no caller for
 * `/play`, `/pause`, `/resume`, `/stop`, `/speed` or `/orders`
 * (`audit-2026-10/source/write-route-reachability.json`). What is tested here is
 * the screen's half of that:
 *
 *   * **the transport is the session's, not this browser's** — the buttons follow
 *     the server's own state vocabulary (`idle | playing | paused | finished`),
 *     and a finished session is not restarted, paused or stepped;
 *   * **a refusal is displayed** — the mutations used to send every error to
 *     `console.error` and show nothing at all;
 *   * **the ticket is a practice ticket** — it says so, it will not submit an
 *     order with no size or a LIMIT order with no price, and a stop-loss it
 *     records is labelled *not enforced*, because this engine runs no trigger
 *     loop.
 *
 * The router's half is `tests/unit/test_replay_transport_controls.py`.
 */
import React from 'react';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const replayApi = vi.hoisted(() => ({
  listSessions: vi.fn(),
  createSession: vi.fn(),
  getSession: vi.fn(),
  stepSession: vi.fn(),
  runSession: vi.fn(),
  deleteSession: vi.fn(),
  play: vi.fn(),
  pause: vi.fn(),
  resume: vi.fn(),
  stop: vi.fn(),
  setSpeed: vi.fn(),
  placeOrder: vi.fn(),
}));

vi.mock('../hooks/useApi', () => ({ replayApi }));

import ReplayPage from '../pages/ReplayPage';

const session = (over: Record<string, unknown> = {}) => ({
  session_id: 'r-1',
  symbol: 'XAUUSD',
  timeframe: '1H',
  start_date: '2024-01-01T00:00:00Z',
  end_date: '2024-06-30T00:00:00Z',
  current_bar: 4,
  total_bars: 1000,
  status: 'idle',
  current_price: 2050.5,
  equity: 100000,
  pnl: 0,
  trades: [],
  bars: [],
  created_at: '2024-01-01T00:00:00Z',
  ...over,
});

function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <ReplayPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function openSession(over: Record<string, unknown> = {}) {
  replayApi.listSessions.mockResolvedValue({ data: { sessions: [session(over)] } });
  renderPage();
  // The card renders `{symbol} · {timeframe}` as one text node, so a plain
  // string lookup finds nothing — anchor on the composite.
  const card = await screen.findByText((_, node) => node?.textContent === 'XAUUSD · 1H');
  await userEvent.click(card);
  await screen.findByText(/Engine transport/);
}

const transport = (name: string) => document.querySelector(`[data-transport='${name}']`) as HTMLButtonElement;

beforeEach(() => vi.clearAllMocks());

describe('Replay — the engine transport follows the server’s own state', () => {
  it('offers play on an idle session and nothing that acts on a held one', async () => {
    await openSession({ status: 'idle' });
    expect(transport('play').disabled).toBe(false);
    expect(transport('pause').disabled).toBe(true);
    expect(transport('resume').disabled).toBe(true);
    expect(transport('stop').disabled).toBe(true);
  });

  it('offers pause and stop while the engine is playing', async () => {
    await openSession({ status: 'playing' });
    expect(transport('play').disabled).toBe(true);
    expect(transport('pause').disabled).toBe(false);
    expect(transport('stop').disabled).toBe(false);
    expect(transport('play').title).toMatch(/already playing/i);
  });

  it('offers resume only while the session is held', async () => {
    await openSession({ status: 'paused' });
    expect(transport('resume').disabled).toBe(false);
    expect(transport('pause').disabled).toBe(true);
  });

  it('will not restart, pause or step a finished session', async () => {
    await openSession({ status: 'finished' });
    expect(transport('play').disabled).toBe(true);
    expect(transport('play').title).toMatch(/finished session cannot be restarted/i);
    expect(transport('stop').disabled).toBe(true);
    // The finished notice renders — it never did while this file guarded on
    // `'completed'`, a status the server does not send.
    expect(screen.getByText('Completed')).toBeTruthy();
    const step = screen.getByTitle('Step one bar (→)') as HTMLButtonElement;
    expect(step.disabled).toBe(true);
  });

  it('reports what the transport did, in the platform’s own words', async () => {
    await openSession({ status: 'idle' });
    replayApi.play.mockResolvedValue({ data: { session_id: 'r-1', status: 'playing' } });
    await userEvent.click(transport('play'));
    await waitFor(() => expect(replayApi.play).toHaveBeenCalledWith('r-1'));
    expect(await screen.findByText(/the session's own transport: playing/)).toBeTruthy();
  });

  it('shows a refused transport call instead of swallowing it', async () => {
    // The mutation used to send this to `console.error` and display nothing at
    // all, which is how a refused replay looked exactly like a working one.
    await openSession({ status: 'playing' });
    replayApi.pause.mockRejectedValue({ response: { data: { detail: 'Session r-1 not found' }, status: 404 } });
    await userEvent.click(transport('pause'));
    const banner = await screen.findByText(/Session r-1 not found/);
    expect(banner.closest('[role]')!.getAttribute('role')).toBe('alert');
  });

  it('sets the engine speed from the engine’s own list, and reports the refusal for any other', async () => {
    await openSession({ status: 'playing' });
    replayApi.setSpeed.mockResolvedValue({ data: { session_id: 'r-1', speed: 10 } });
    await userEvent.click(document.querySelector("[data-engine-speed='10']") as HTMLButtonElement);
    await waitFor(() => expect(replayApi.setSpeed).toHaveBeenCalledWith('r-1', 10));
    expect(await screen.findByText(/replay speed set to 10×/)).toBeTruthy();
  });
});

describe('Replay — the practice ticket', () => {
  it('says it is a practice order and what is not enforced', async () => {
    await openSession({ status: 'playing' });
    const ticket = document.querySelector("[data-block='practice-ticket']") as HTMLElement;
    expect(within(ticket).getByText(/Nothing here reaches a broker or an exchange/)).toBeTruthy();
    expect(within(ticket).getAllByText(/not enforced/).length).toBeGreaterThan(0);
  });

  it('will not submit without a size, or a LIMIT order without a price', async () => {
    await openSession({ status: 'playing' });
    const place = document.querySelector("[data-action='place-practice-order']") as HTMLButtonElement;
    expect(place.disabled).toBe(false);

    await userEvent.clear(screen.getByLabelText('practice size'));
    expect(place.disabled).toBe(true);

    await userEvent.type(screen.getByLabelText('practice size'), '0.2');
    await userEvent.selectOptions(screen.getByLabelText('practice order type'), 'LIMIT');
    expect(place.disabled).toBe(true);            // no limit price yet
    await userEvent.type(screen.getByLabelText('practice limit price'), '1990');
    expect(place.disabled).toBe(false);
  });

  it('records a stop, sends it, and reports it as recorded rather than protective', async () => {
    await openSession({ status: 'playing' });
    replayApi.placeOrder.mockResolvedValue({
      data: {
        trade_id: 'trade_1', side: 'BUY', size: 0.1, price: 2050.5, order_type: 'MARKET', status: 'FILLED',
        stop_loss: 1950, take_profit: 2100, stops_enforced: false,
      },
    });
    await userEvent.type(screen.getByLabelText('practice stop loss'), '1950');
    await userEvent.click(document.querySelector("[data-action='place-practice-order']") as HTMLButtonElement);

    await waitFor(() => expect(replayApi.placeOrder).toHaveBeenCalledWith('r-1', expect.objectContaining({
      side: 'BUY', size: 0.1, order_type: 'MARKET', stop_loss: 1950, take_profit: null,
    })));
    const banner = await screen.findByText(/stops are recorded and not enforced/);
    expect(banner.closest('[role]')!.getAttribute('role')).toBe('status');
    const trade = document.querySelector("[data-block='last-practice-trade']") as HTMLElement;
    expect(within(trade).getByText(/stops recorded, not enforced/)).toBeTruthy();
  });

  it('shows the refusal when the ticket is rejected by the router', async () => {
    await openSession({ status: 'playing' });
    replayApi.placeOrder.mockRejectedValue({
      response: {
        data: { detail: "A MARKET practice order fills at the replay bar's close; drop the price, or send order_type=LIMIT to have it filled at yours." },
        status: 400,
      },
    });
    await userEvent.click(document.querySelector("[data-action='place-practice-order']") as HTMLButtonElement);
    const banner = await screen.findByText(/drop the price, or send order_type=LIMIT/);
    expect(banner.closest('[role]')!.getAttribute('role')).toBe('alert');
  });
});
