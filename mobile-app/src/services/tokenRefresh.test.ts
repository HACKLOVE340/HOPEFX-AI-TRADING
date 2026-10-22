import { buildRefreshRequestHeaders, createTokenRefresher } from './tokenRefresh';

const tokens = { access_token: 'access-new', refresh_token: 'refresh-new' };

describe('single-flight token refresh', () => {
  it('shares one in-flight refresh across concurrent callers and stores the rotated pair once', async () => {
    let resolveRefresh!: (value: typeof tokens) => void;
    const requestRefresh = jest.fn(() => new Promise<typeof tokens>((resolve) => { resolveRefresh = resolve; }));
    const storeTokens = jest.fn();
    const refresh = createTokenRefresher({
      getRefreshToken: () => 'refresh-old',
      requestRefresh,
      storeTokens,
    });

    const first = refresh();
    const second = refresh();
    expect(second).toBe(first);
    await Promise.resolve();
    expect(requestRefresh).toHaveBeenCalledTimes(1);
    expect(requestRefresh).toHaveBeenCalledWith('refresh-old');

    resolveRefresh(tokens);
    await expect(Promise.all([first, second])).resolves.toEqual(['access-new', 'access-new']);
    expect(storeTokens).toHaveBeenCalledTimes(1);
    expect(storeTokens).toHaveBeenCalledWith(tokens);
  });

  it('clears a failed flight so a later user action can try again', async () => {
    let refreshToken = 'refresh-old';
    const requestRefresh = jest.fn()
      .mockRejectedValueOnce(new Error('temporarily unavailable'))
      .mockResolvedValueOnce(tokens);
    const refresh = createTokenRefresher({
      getRefreshToken: () => refreshToken,
      requestRefresh,
      storeTokens: (pair) => { refreshToken = pair.refresh_token; },
    });

    await expect(refresh()).rejects.toThrow('temporarily unavailable');
    await expect(refresh()).resolves.toBe('access-new');
    expect(requestRefresh).toHaveBeenCalledTimes(2);
    expect(requestRefresh).toHaveBeenNthCalledWith(2, 'refresh-old');
  });

  it('does not report refresh success until the rotated pair is durably stored', async () => {
    let finishPersistence!: () => void;
    const storeTokens = jest.fn(() => new Promise<void>((resolve) => { finishPersistence = resolve; }));
    const refresh = createTokenRefresher({
      getRefreshToken: () => 'refresh-old',
      requestRefresh: async () => tokens,
      storeTokens,
    });
    let finished = false;
    const result = refresh().then((value) => { finished = true; return value; });
    await new Promise<void>((resolve) => setTimeout(resolve, 0));
    expect(storeTokens).toHaveBeenCalledWith(tokens);
    expect(finished).toBe(false);

    finishPersistence();
    await expect(result).resolves.toBe('access-new');
    expect(finished).toBe(true);
  });

  it('sends the current access token with refresh so the backend can revoke it', () => {
    expect(buildRefreshRequestHeaders('access-old')).toEqual({
      Authorization: 'Bearer access-old',
    });
    expect(buildRefreshRequestHeaders(null)).toEqual({});
  });

  it('fails closed when there is no refresh token', async () => {
    const requestRefresh = jest.fn();
    const refresh = createTokenRefresher({
      getRefreshToken: () => null,
      requestRefresh,
      storeTokens: jest.fn(),
    });
    await expect(refresh()).rejects.toThrow('No refresh token');
    expect(requestRefresh).not.toHaveBeenCalled();
  });

  it('does not accept or store an incomplete token response', async () => {
    const storeTokens = jest.fn();
    const refresh = createTokenRefresher({
      getRefreshToken: () => 'refresh-old',
      requestRefresh: async () => ({ access_token: '', refresh_token: 'refresh-new' }),
      storeTokens,
    });
    await expect(refresh()).rejects.toThrow('invalid token response');
    expect(storeTokens).not.toHaveBeenCalled();
  });
});
