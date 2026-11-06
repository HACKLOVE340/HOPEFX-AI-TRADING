/**
 * One page load must issue ONE `POST /api/auth/refresh`.
 *
 * Finding F-46: the WebSocket handshake ran its own `fetch('/api/auth/refresh')`
 * outside the deduplicated promise in `hooks/useApi.ts`, so a cold load with an
 * expired access token rotated the refresh token twice. Rotation revokes the
 * token that was presented, so the loser of that race was answered `401` — and
 * `_isDefiniteAuthRejection` treats a 401 from the refresh endpoint as "the
 * session is genuinely gone", clearing it and redirecting to /login. The
 * reproduction in the dev stack was 14×200 then 1×401 with a valid session.
 *
 * The assertion counts refresh requests on **both** transports (axios and
 * fetch), so a second path added later cannot hide behind the one that is
 * counted. The injected-defect run of this file reverts `useWebSocket.ts` to
 * the pre-fix version, where the count is 2 — evidence in the WP-05 row.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, waitFor, act } from '@testing-library/react';
import React, { useEffect } from 'react';

const axiosPost = vi.fn();
const axiosGet = vi.fn();

vi.mock('axios', () => {
  const instance = Object.assign(
    () => Promise.resolve({ data: {} }),
    {
      interceptors: {
        request: { use: vi.fn() },
        response: { use: vi.fn() },
      },
      defaults: { headers: { common: {} } },
    },
  );
  return {
    default: {
      create: () => instance,
      post: (...args: unknown[]) => axiosPost(...args),
      get: (...args: unknown[]) => axiosGet(...args),
      isAxiosError: () => false,
    },
  };
});

/** A socket the test drives directly. */
class ControlledSocket {
  static instances: ControlledSocket[] = [];
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;

  readyState = ControlledSocket.OPEN;
  onopen: ((e: Event) => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: ((e: Event) => void) | null = null;
  onclose: ((e: CloseEvent) => void) | null = null;
  sent: string[] = [];

  constructor(public url: string) {
    ControlledSocket.instances.push(this);
  }

  send(data: string) { this.sent.push(data); }
  close() { this.readyState = ControlledSocket.CLOSED; }

  deliver(message: unknown) {
    this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(message) }));
  }
}

const fetched: string[] = [];

// The refresh the REST restore starts is held open so the socket handshake
// arrives while it is still in flight — that is the race (F-46), and it is the
// only moment in which a second, independent refresher does its damage.
let releaseRefresh: (() => void) | null = null;
let refreshGate: Promise<void> = Promise.resolve();

function refreshCalls(): number {
  const viaAxios = axiosPost.mock.calls.filter((c) => String(c[0]).includes('/auth/refresh')).length;
  const viaFetch = fetched.filter((u) => u.includes('/auth/refresh')).length;
  return viaAxios + viaFetch;
}

beforeEach(() => {
  vi.resetModules();
  ControlledSocket.instances = [];
  fetched.length = 0;
  refreshGate = new Promise<void>((resolve) => { releaseRefresh = resolve; });
  axiosPost.mockReset().mockImplementation(async () => {
    await refreshGate;
    return { data: { access_token: 'tok-new', refresh_token: 'r-2' } };
  });
  axiosGet.mockReset();
  vi.stubGlobal('WebSocket', ControlledSocket);
  vi.stubGlobal('fetch', vi.fn((url: string | URL) => {
    const u = typeof url === 'string' ? url : url.toString();
    fetched.push(u);
    return Promise.resolve({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ access_token: 'tok-fetch', refresh_token: 'r-3' }),
    } as unknown as Response);
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function mountPage() {
  const { useStore } = await import('../store');
  useStore.setState({
    token: null,
    refreshToken: 'r-1',
    user: { id: '1', email: 'trader@example.test', role: 'trader' } as never,
  });
  const { useWebSocket } = await import('../hooks/useWebSocket');
  const { authApi } = await import('../hooks/useApi');

  function Probe() {
    useWebSocket();
    // The cold-load restore every guarded page performs (AuthGuard).
    useEffect(() => { void authApi.restoreSession(); }, []);
    return null;
  }

  await act(async () => { render(<Probe />); });
  await waitFor(() => expect(ControlledSocket.instances.length).toBeGreaterThan(0));
  const socket = ControlledSocket.instances[0];
  if (!socket) throw new Error('no socket was opened');
  // The server asks for auth because the in-memory access token is empty — and
  // the REST restore's rotation is still in flight at this instant.
  await act(async () => {
    socket.deliver({ type: 'connected', auth_required: true });
  });
  await act(async () => { await Promise.resolve(); });
  // Let the in-flight rotation land, then give any second refresher a chance.
  await act(async () => {
    releaseRefresh?.();
    releaseRefresh = null;
    await Promise.resolve();
    await Promise.resolve();
  });
  await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
  return socket;
}

describe('a cold page load', () => {
  it('issues exactly one refresh for the socket handshake and the session restore', async () => {
    await mountPage();
    const detail = `axios: ${axiosPost.mock.calls.length}, fetch: ${fetched.filter((u) => u.includes('/auth/refresh')).length}`;
    expect(refreshCalls(), `refresh requests on the transport(s): ${detail}`).toBe(1);
  });

  it('authenticates the socket with the token the one refresher minted', async () => {
    const socket = await mountPage();
    await waitFor(() => {
      const authFrames = socket.sent.filter((s) => s.includes('"type":"auth"'));
      expect(authFrames.length).toBeGreaterThan(0);
    });
    const authFrame = socket.sent.find((s) => s.includes('"type":"auth"')) ?? '';
    expect(authFrame).toContain('tok-new');
  });

  it('keeps the rotated refresh token in one place', async () => {
    await mountPage();
    await waitFor(() => expect(refreshCalls()).toBe(1));
    const { useStore } = await import('../store');
    expect(useStore.getState().refreshToken).toBe('r-2');
  });
});
