// HOPEFX-AI-TRADING — AGPL-3.0

export interface RotatedAuthTokens {
  access_token: string;
  refresh_token: string;
}

export interface TokenRefresherDependencies {
  getRefreshToken: () => string | null;
  requestRefresh: (refreshToken: string) => Promise<RotatedAuthTokens>;
  storeTokens: (tokens: RotatedAuthTokens) => void | Promise<void>;
}

export function buildRefreshRequestHeaders(accessToken: string | null): Record<string, string> {
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
}

/**
 * Creates a single-flight token refresher. The caller owns the HTTP transport;
 * it should not route the refresh request through an interceptor that invokes
 * this refresher again.
 */
export function createTokenRefresher(dependencies: TokenRefresherDependencies): () => Promise<string> {
  let inFlight: Promise<string> | null = null;

  return function refreshAccessToken(): Promise<string> {
    if (inFlight) return inFlight;

    const refreshToken = dependencies.getRefreshToken();
    if (!refreshToken) return Promise.reject(new Error('No refresh token is available.'));

    let flight!: Promise<string>;
    flight = Promise.resolve()
      .then(() => dependencies.requestRefresh(refreshToken))
      .then(async (tokens) => {
        if (
          !tokens ||
          typeof tokens.access_token !== 'string' ||
          !tokens.access_token.trim() ||
          typeof tokens.refresh_token !== 'string' ||
          !tokens.refresh_token.trim()
        ) {
          throw new Error('The server returned an invalid token response.');
        }
        await dependencies.storeTokens(tokens);
        return tokens.access_token;
      })
      .finally(() => {
        if (inFlight === flight) inFlight = null;
      });

    inFlight = flight;
    return flight;
  };
}
