/**
 * A server error never signs anyone out (audit O-02, 2026-12-07).
 *
 * The audit measured /trade, /orders, /portfolio and /dashboard ending on
 * /login when every non-auth call answered 500. This drives the real axios
 * instance and its response interceptor through that condition and asserts the
 * session survives. Only a refresh the server definitively refuses (401/403)
 * may end it.
 *
 * Finding (read from the harness, scratchpad pw/deepx.js:16-21 and :81): the
 * error-mode load reused the storage state saved before the normal load, and
 * the normal load had already rotated that refresh token. The error run's
 * restore therefore presented a revoked refresh token, which is a definite
 * rejection, and that ended the session. That is the correct outcome for a
 * revoked token, not a 500 being read as an auth failure; this test pins that
 * a 500 alone does nothing.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import type { AxiosAdapter, InternalAxiosRequestConfig } from 'axios';
import axios from 'axios';

import { api } from '../hooks/useApi';
import { useStore } from '../store';

const replace = vi.fn();

function reply(config: InternalAxiosRequestConfig, status: number, data: unknown) {
  const response = { data, status, statusText: String(status), headers: {}, config };
  if (status >= 400) {
    const err = new axios.AxiosError(`status ${status}`, String(status), config, null, response as never);
    return Promise.reject(err);
  }
  return Promise.resolve(response);
}

beforeEach(() => {
  replace.mockReset();
  Object.defineProperty(window, 'location', {
    configurable: true,
    value: { ...window.location, pathname: '/trade', search: '', replace },
  });
  useStore.setState({
    isAuthenticated: true,
    token: 'header.eyJleHAiOjk5OTk5OTk5OTl9.sig',
    user: { id: 'u1', username: 'alice', role: 'user', plan: 'elite' } as never,
  } as never);
});

describe('every non-auth call answers 500', () => {
  it('the session stays and nothing redirects to /login', async () => {
    const adapter: AxiosAdapter = (config) => reply(config, 500, { detail: 'injected failure' });
    for (const path of ['/trading/positions', '/trading/account', '/billing/subscription', '/trading/risk']) {
      await expect(api.get(path, { adapter })).rejects.toBeTruthy();
    }
    expect(useStore.getState().isAuthenticated).toBe(true);
    expect(useStore.getState().user).not.toBeNull();
    expect(replace).not.toHaveBeenCalled();
  });

  it('a 503 and a network failure do not sign out either', async () => {
    const down: AxiosAdapter = (config) => reply(config, 503, { detail: 'starting' });
    await expect(api.get('/trading/account', { adapter: down })).rejects.toBeTruthy();
    const offline: AxiosAdapter = (config) => Promise.reject(new axios.AxiosError('Network Error', 'ERR_NETWORK', config));
    await expect(api.get('/trading/account', { adapter: offline })).rejects.toBeTruthy();
    expect(useStore.getState().isAuthenticated).toBe(true);
    expect(replace).not.toHaveBeenCalled();
  });
});
