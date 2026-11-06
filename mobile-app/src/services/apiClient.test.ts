// HOPEFX-AI-TRADING — AGPL-3.0

describe('mobile API client logout', () => {
  it('sends the refresh token to the server for revocation', async () => {
    jest.resetModules();
    const post = jest.fn().mockResolvedValue({ data: {} });
    const mainClient = {
      post,
      get: jest.fn(),
      interceptors: {
        request: { use: jest.fn() },
        response: { use: jest.fn() },
      },
    };
    const refreshClient = { post: jest.fn() };

    jest.doMock('expo-constants', () => ({
      __esModule: true,
      default: { expoConfig: { extra: { apiBaseUrl: 'https://api.test' } } },
    }));
    jest.doMock('axios', () => ({
      __esModule: true,
      default: {
        create: jest.fn()
          .mockReturnValueOnce(mainClient)
          .mockReturnValueOnce(refreshClient),
      },
    }));

    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const { apiClient } = require('./apiClient') as typeof import('./apiClient');
    apiClient.setAuthToken('access-token');
    apiClient.setRefreshToken('refresh-token');

    await apiClient.logout();

    expect(refreshClient.post).toHaveBeenCalledWith('/api/auth/logout', {
      refresh_token: 'refresh-token',
    }, {
      headers: { Authorization: 'Bearer access-token' },
    });
    expect(post).not.toHaveBeenCalled();
  });
});
