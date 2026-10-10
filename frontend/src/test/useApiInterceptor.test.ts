/**
 * Regression tests for the logout-loop fix in hooks/useApi.ts.
 *
 * Owner's report, 2026-10-08: "I can't even access the app when I logged in —
 * it logged me out back, doesn't give me a chance to login."
 *
 * Two defects combined into that loop:
 *
 *  1. The 401 response interceptor cleared the session and redirected to
 *     /login whenever the silent refresh did not produce a token — including
 *     when the refresh failed TRANSIENTLY (timeout / network / 429 / 5xx),
 *     which says nothing about whether the session is valid. A busy boot,
 *     a rate-limited refresh, or a rotation race between tabs logged a
 *     perfectly good session out.
 *  2. The backend counted refresh calls against the LOGIN rate bucket, so a
 *     refresh storm (token expiry → every poller 401s at once) 429'd the
 *     login endpoint too — "doesn't give me a chance to login".
 *
 * The interceptor must now end the session ONLY on a DEFINITIVE refresh
 * rejection (401/403 from /auth/refresh). A transient failure rejects the
 * request and leaves the session alone; the next request self-heals.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

// Capture the interceptor handlers and make the axios instance callable so the
// retry path (`return api(original)`) can be exercised.
type Handler = (err: unknown) => unknown;
let responseErrorHandler: Handler | null = null;
const apiCall = vi.fn();

const axiosPost = vi.fn();
const axiosGet = vi.fn();

vi.mock('axios', () => {
  const instance = Object.assign(
    (config: unknown) => apiCall(config),
    {
      interceptors: {
        request: { use: vi.fn() },
        response: {
          use: (_ok: unknown, err: Handler) => {
            responseErrorHandler = err;
          },
        },
      },
    },
  );
  return {
    default: {
      create: () => instance,
      post: (...args: unknown[]) => axiosPost(...args),
      get: (...args: unknown[]) => axiosGet(...args),
    },
  };
});

const replaceMock = vi.fn();

function _installLocation() {
  // @ts-expect-error — jsdom's location is read-only; swap in a plain object.
  delete window.location;
  // @ts-expect-error — test double
  window.location = { replace: replaceMock, pathname: '/dashboard', search: '' };
}

async function _importFresh() {
  vi.resetModules();
  const { useStore } = await import('../store');
  const { api } = await import('../hooks/useApi');
  return { useStore, api };
}

function _err401(url: string) {
  return { config: { url, headers: {} }, response: { status: 401, data: { detail: 'Token expired' } } };
}

describe('401 interceptor — a transient refresh failure never logs out', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    responseErrorHandler = null;
    _installLocation();
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('rejects the request but keeps the session when the refresh times out', async () => {
    const { useStore } = await _importFresh();
    useStore.setState({
      token: 'good-token',
      isAuthenticated: true,
      user: { id: '1', email: 'a@b.com', role: 'trader' } as never,
    });
    expect(responseErrorHandler).not.toBeNull();

    // Refresh fails transiently, twice (initial attempt + one retry).
    axiosPost.mockRejectedValue({ code: 'ECONNABORTED', message: 'timeout of 10000ms exceeded' });

    const handler = responseErrorHandler!;
    const promise = handler(_err401('/trading/prices'));
    // Attach the rejection expectation BEFORE advancing timers so the
    // rejection is never unhandled.
    const assertion = expect(promise).rejects.toMatchObject({ response: { status: 401 } });
    await vi.advanceTimersByTimeAsync(2000); // past the 1.5s retry pause
    await assertion;

    // The session is intact: not cleared, no redirect.
    expect(useStore.getState().token).toBe('good-token');
    expect(useStore.getState().isAuthenticated).toBe(true);
    expect(useStore.getState().user).not.toBeNull();
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it('keeps the session when the refresh is rate-limited (429)', async () => {
    const { useStore } = await _importFresh();
    useStore.setState({
      token: 'good-token',
      isAuthenticated: true,
      user: { id: '1', email: 'a@b.com', role: 'trader' } as never,
    });

    axiosPost.mockRejectedValue({ response: { status: 429, headers: { 'retry-after': '60' } } });

    const handler = responseErrorHandler!;
    const promise = handler(_err401('/trading/prices'));
    const assertion = expect(promise).rejects.toMatchObject({ response: { status: 401 } });
    await vi.advanceTimersByTimeAsync(11_000); // past the Retry-After-honoring pause (capped at 10s)
    await assertion;

    expect(useStore.getState().user).not.toBeNull();
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it('clears the session and redirects ONLY on a definite 401 from /refresh', async () => {
    const { useStore } = await _importFresh();
    useStore.setState({
      token: 'dead-token',
      isAuthenticated: true,
      user: { id: '1', email: 'a@b.com', role: 'trader' } as never,
    });

    axiosPost.mockRejectedValue({ response: { status: 401, data: { detail: 'refresh token expired' } } });

    const handler = responseErrorHandler!;
    await expect(handler(_err401('/trading/prices'))).rejects.toMatchObject({
      response: { status: 401 },
    });

    expect(useStore.getState().token).toBeNull();
    expect(useStore.getState().user).toBeNull();
    expect(useStore.getState().isAuthenticated).toBe(false);
    expect(replaceMock).toHaveBeenCalledWith('/login?next=%2Fdashboard');
  });

  it('clears the session on a definite 403 from /refresh too', async () => {
    const { useStore } = await _importFresh();
    useStore.setState({
      token: 'dead-token',
      isAuthenticated: true,
      user: { id: '1', email: 'a@b.com', role: 'trader' } as never,
    });

    axiosPost.mockRejectedValue({ response: { status: 403 } });

    const handler = responseErrorHandler!;
    await expect(handler(_err401('/trading/prices'))).rejects.toMatchObject({
      response: { status: 401 },
    });

    expect(useStore.getState().user).toBeNull();
    expect(replaceMock).toHaveBeenCalled();
  });

  it('retries the original request with the fresh token after a successful refresh', async () => {
    const { useStore } = await _importFresh();
    useStore.setState({
      token: 'old-token',
      isAuthenticated: true,
      user: { id: '1', email: 'a@b.com', role: 'trader' } as never,
    });

    axiosPost.mockResolvedValue({ data: { access_token: 'fresh-token' } });
    apiCall.mockResolvedValue({ status: 200, data: { ok: true } });

    const handler = responseErrorHandler!;
    const result = await handler(_err401('/trading/prices'));

    expect(result).toMatchObject({ status: 200 });
    expect(apiCall).toHaveBeenCalledTimes(1); // the retried request
    // The store holds the fresh token.
    expect(useStore.getState().token).toBe('fresh-token');
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it('does not attempt a refresh for auth endpoints (no infinite loop)', async () => {
    const { useStore } = await _importFresh();
    useStore.setState({
      token: 't',
      isAuthenticated: true,
      user: { id: '1', email: 'a@b.com', role: 'trader' } as never,
    });

    const handler = responseErrorHandler!;
    await expect(handler(_err401('/auth/login'))).rejects.toMatchObject({
      response: { status: 401 },
    });

    expect(axiosPost).not.toHaveBeenCalled();
    expect(useStore.getState().user).not.toBeNull();
    expect(replaceMock).not.toHaveBeenCalled();
  });
});

describe('authApi.restoreSessionEx — the definite/transient distinction', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    responseErrorHandler = null;
    _installLocation();
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('reports a transient failure as NOT definite', async () => {
    const { authApi } = await import('../hooks/useApi');
    const { useStore } = await import('../store');
    useStore.setState({ user: { id: '1', email: 'a@b.com', role: 'user' } as never });

    axiosPost.mockRejectedValue({ code: 'ECONNABORTED', message: 'timeout of 10000ms exceeded' });

    const promise = authApi.restoreSessionEx();
    await vi.advanceTimersByTimeAsync(2000);
    const outcome = await promise;

    expect(outcome).toEqual({ token: null, definite: false });
  });

  it('reports a definite rejection as definite', async () => {
    const { authApi } = await import('../hooks/useApi');
    axiosPost.mockRejectedValue({ response: { status: 401 } });

    const outcome = await authApi.restoreSessionEx();

    expect(outcome).toEqual({ token: null, definite: true });
  });

  it('reports success with the token and not definite', async () => {
    const { authApi } = await import('../hooks/useApi');
    const { useStore } = await import('../store');
    useStore.setState({ user: { id: '1', email: 'a@b.com', role: 'user' } as never });

    axiosPost.mockResolvedValue({ data: { access_token: 'fresh-token' } });

    const outcome = await authApi.restoreSessionEx();

    expect(outcome).toEqual({ token: 'fresh-token', definite: false });
  });
});

describe('401 interceptor — an anonymous 401 is normal, not a logout', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    responseErrorHandler = null;
    _installLocation();
  });

  it('rejects an anonymous 401 without refreshing, clearing, or redirecting', async () => {
    const { useStore } = await _importFresh();
    // No token in the store: a logged-out visitor on a public page.
    useStore.setState({ token: null, isAuthenticated: false, user: null } as never);
    expect(responseErrorHandler).not.toBeNull();

    const handler = responseErrorHandler!;
    await expect(handler(_err401('/trading/prices'))).rejects.toMatchObject({
      response: { status: 401 },
    });

    expect(axiosPost).not.toHaveBeenCalled();
    expect(replaceMock).not.toHaveBeenCalled();
    expect(apiCall).not.toHaveBeenCalled();
  });
});
