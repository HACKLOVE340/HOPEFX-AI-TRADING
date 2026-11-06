/**
 * Regression: concurrent session refreshes must share one rotation.
 *
 * The server rotates the refresh token on every refresh and marks the old
 * session revoked. A second rotation with the same token is rejected, and the
 * app treats that rejection as a logged-out session. The WebSocket used to call
 * /auth/refresh with its own fetch, outside the shared promise, so it could
 * spend a token that a concurrent request had just spent. Every caller must go
 * through refreshSessionOnce().
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const axiosPost = vi.fn();
const axiosGet = vi.fn();
vi.mock('axios', () => {
  const instance = {
    interceptors: { request: { use: vi.fn() }, response: { use: vi.fn() } },
  };
  return {
    default: {
      create: () => instance,
      post: (...args: unknown[]) => axiosPost(...args),
      get: (...args: unknown[]) => axiosGet(...args),
    },
  };
});

describe('refreshSessionOnce — single-flight rotation', () => {
  beforeEach(() => {
    vi.resetModules();
    vi.clearAllMocks();
    // The refresh also loads the user; without it the rotation reports no token.
    axiosGet.mockResolvedValue({ data: { id: '1', email: 'a@b.com', role: 'user' } });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('concurrent callers share one rotation and all receive the new token', async () => {
    const { refreshSessionOnce } = await import('../hooks/useApi');
    const { useStore } = await import('../store');
    useStore.setState({ refreshToken: 'r1' } as never);

    let release: (v: unknown) => void = () => {};
    axiosPost.mockImplementationOnce(
      () => new Promise((resolve) => { release = resolve; }),
    );

    const a = refreshSessionOnce();
    const b = refreshSessionOnce();
    const c = refreshSessionOnce();
    release({ data: { access_token: 'a2', refresh_token: 'r2' } });

    const [ra, rb, rc] = await Promise.all([a, b, c]);
    expect(axiosPost).toHaveBeenCalledTimes(1);
    expect(ra.token).toBe('a2');
    expect(rb.token).toBe('a2');
    expect(rc.token).toBe('a2');
    expect(useStore.getState().refreshToken).toBe('r2');
  });

  it('a later call after the first one settles rotates again with the new token', async () => {
    const { refreshSessionOnce } = await import('../hooks/useApi');
    const { useStore } = await import('../store');
    useStore.setState({ refreshToken: 'r1' } as never);

    axiosPost
      .mockResolvedValueOnce({ data: { access_token: 'a2', refresh_token: 'r2' } })
      .mockResolvedValueOnce({ data: { access_token: 'a3', refresh_token: 'r3' } });

    await refreshSessionOnce();
    const second = await refreshSessionOnce();

    expect(axiosPost).toHaveBeenCalledTimes(2);
    expect(second.token).toBe('a3');
    // The second rotation must spend the token the first one issued, not r1.
    expect(axiosPost.mock.calls[1]?.[1]).toEqual({ refresh_token: 'r2' });
  });
});
