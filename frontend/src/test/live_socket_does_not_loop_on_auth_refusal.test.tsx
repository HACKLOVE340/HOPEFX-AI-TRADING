/**
 * T-11 — "11 /ws/live sockets on the assistant page, 32 on /master-control".
 *
 * Measured 2026-12-07 with Playwright on this branch, superadmin, healthy
 * backend: ONE `/ws/live` per page load on /ai-workspace?tab=assistant, /admin,
 * /master-control (12 section tabs clicked) and /trading-terminal over 38 s
 * each. The shell's `useWebSocket` is mounted once (App.tsx); no page opens a
 * second /ws/live except /support (useSupportQueue, its own channel).
 *
 * The audit's counts were sequential reconnects, not concurrent sockets: its
 * harness reused a storage state whose refresh token had already been rotated
 * (O-02), so every socket's auth was refused and the server closed it with
 * 4001 — and the hook reconnected on EVERY close, up to 15 times with backoff
 * (1, 2, 4, 8, 16, 30 s ...), each attempt a new socket.
 *
 * A 4001/4003/4403 close is the server's verdict on the credentials, not a
 * network blip: reconnecting with the same credentials gets the same answer.
 * The hook now stops after one refused attempt and resumes when the session's
 * token changes.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, cleanup, act } from '@testing-library/react';

let created = 0;
let closeCode = 4001;

class RefusingSocket {
  static CONNECTING = 0; static OPEN = 1; static CLOSING = 2; static CLOSED = 3;
  readyState = 0;
  onopen: ((e: Event) => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  onclose: ((e: CloseEvent) => void) | null = null;
  constructor(public url: string) {
    created += 1;
    setTimeout(() => {
      this.readyState = 1;
      this.onopen?.(new Event('open'));
      setTimeout(() => {
        this.readyState = 3;
        this.onclose?.(new CloseEvent('close', { code: closeCode }));
      }, 10);
    }, 0);
  }
  send() { /* noop */ }
  close() { this.readyState = 3; }
}

vi.mock('../hooks/useApi', async (orig) => {
  const real = await orig<typeof import('../hooks/useApi')>();
  return { ...real, tradingApi: { ...real.tradingApi, prices: vi.fn(async () => ({ data: {} })) } };
});

import { useWebSocket } from '../hooks/useWebSocket';
import { useStore } from '../store';

const Shell: React.FC = () => { useWebSocket(true); return null; };

let saved: unknown;
beforeEach(() => {
  vi.useFakeTimers();
  created = 0;
  saved = (globalThis as { WebSocket: unknown }).WebSocket;
  (globalThis as { WebSocket: unknown }).WebSocket = RefusingSocket;
  useStore.setState({ token: 'tok-1' } as never);
});
afterEach(() => {
  cleanup();
  (globalThis as { WebSocket: unknown }).WebSocket = saved;
  vi.useRealTimers();
});

describe('T-11: an auth refusal does not become a reconnect loop', () => {
  it('opens at most 2 sockets in 60 s when the server refuses the credentials (4001)', async () => {
    closeCode = 4001;
    render(<Shell />);
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    expect(created).toBeLessThanOrEqual(2);
  });

  it('tries again once the session token changes', async () => {
    closeCode = 4001;
    render(<Shell />);
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    const before = created;
    await act(async () => { useStore.setState({ token: 'tok-2' } as never); });
    await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
    expect(created).toBeGreaterThan(before);
  });

  it('still reconnects after an ordinary drop (1006)', async () => {
    closeCode = 1006;
    render(<Shell />);
    await act(async () => { await vi.advanceTimersByTimeAsync(20_000); });
    expect(created).toBeGreaterThan(2);
  });
});
