/**
 * Community rooms (/chat): a dropped socket reconnects unless it was evicted
 * (second independent review of PR 438).
 *
 * The page opened one socket per room and never reopened it. A brief database
 * error during the server's periodic access re-check closed it, and nothing
 * brought it back: the room went silent until the page was reloaded. The
 * server now closes a FAILED check with 1013 and no "evicted" frame; the page
 * reconnects, with backoff, on any close but the terminal ones (4403 evicted,
 * 4404 room not found, 4001 unauthorised).
 *
 * The reconnect tests failed on 30e0989dc; the 4403 test is a guard that
 * passed before too.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, waitFor, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const chat = vi.hoisted(() => ({
  rooms: vi.fn(async () => ({ data: { rooms: [{ id: 'r1', name: 'General', type: 'community', unread_count: 0 }] } })),
  messages: vi.fn(async () => ({ data: { messages: [] } })),
  sendMessage: vi.fn(),
  markRead: vi.fn(async () => ({})),
  joinRoom: vi.fn(),
}));
vi.mock('../hooks/useApi', () => ({ chatApi: chat }));

type FakeSocket = {
  onmessage: ((ev: { data: string }) => void) | null;
  onclose: ((ev: { code: number }) => void) | null;
  close: ReturnType<typeof vi.fn>;
};
const sockets: FakeSocket[] = [];
vi.mock('../lib/ws', () => ({
  openAuthenticatedWebSocket: vi.fn(() => {
    const ws: FakeSocket = { onmessage: null, onclose: null, close: vi.fn() };
    sockets.push(ws);
    return ws;
  }),
}));

import ChatPage from '../pages/ChatPage';
import { useStore } from '../store';

Element.prototype.scrollIntoView = vi.fn();

beforeEach(() => {
  sockets.length = 0;
  vi.useFakeTimers({ shouldAdvanceTime: true });
  useStore.setState({
    isAuthenticated: true,
    token: 't',
    user: { id: 'u1', username: 'alice', role: 'user', plan: 'elite' } as never,
  } as never);
});

afterEach(() => {
  vi.useRealTimers();
});

const open = async () => {
  render(<MemoryRouter initialEntries={['/chat']}><ChatPage /></MemoryRouter>);
  await waitFor(() => expect(sockets.length).toBe(1));
  return sockets[0] as FakeSocket;
};

const closeWith = async (ws: FakeSocket, code: number) => {
  await act(async () => {
    ws.onclose?.({ code });
    vi.advanceTimersByTime(60_000);
  });
};

describe('a dropped room socket', () => {
  it('reconnects after a failed access check (1013)', async () => {
    const ws = await open();
    await closeWith(ws, 1013);
    await waitFor(() => expect(sockets.length).toBe(2));
  });

  it('reconnects after an abnormal drop (1006)', async () => {
    const ws = await open();
    await closeWith(ws, 1006);
    await waitFor(() => expect(sockets.length).toBe(2));
  });

  it('does not reconnect after an eviction (4403)', async () => {
    const ws = await open();
    await closeWith(ws, 4403);
    expect(sockets.length).toBe(1);
  });
});
