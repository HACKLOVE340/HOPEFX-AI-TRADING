import type { RotatedAuthTokens } from './tokenRefresh';

export const ACCESS_TOKEN_KEY = 'hopefx_access_token';
export const REFRESH_TOKEN_KEY = 'hopefx_refresh_token';

export interface AuthTokenStorage {
  getItemAsync: (key: string) => Promise<string | null>;
  setItemAsync: (key: string, value: string) => Promise<void>;
  deleteItemAsync: (key: string) => Promise<void>;
}

async function restoreValue(storage: AuthTokenStorage, key: string, value: string | null): Promise<void> {
  if (value === null) {
    await storage.deleteItemAsync(key);
  } else {
    await storage.setItemAsync(key, value);
  }
}

export function createAuthTokenPersister(storage: AuthTokenStorage): (tokens: RotatedAuthTokens) => Promise<void> {
  return async (tokens) => {
    const [previousAccess, previousRefresh] = await Promise.all([
      storage.getItemAsync(ACCESS_TOKEN_KEY),
      storage.getItemAsync(REFRESH_TOKEN_KEY),
    ]);

    try {
      await storage.setItemAsync(ACCESS_TOKEN_KEY, tokens.access_token);
      await storage.setItemAsync(REFRESH_TOKEN_KEY, tokens.refresh_token);
    } catch (error) {
      const rollback = await Promise.allSettled([
        restoreValue(storage, ACCESS_TOKEN_KEY, previousAccess),
        restoreValue(storage, REFRESH_TOKEN_KEY, previousRefresh),
      ]);
      if (rollback.some((result) => result.status === 'rejected')) {
        throw new Error('The rotated sign-in could not be stored safely. Sign in again.');
      }
      throw error;
    }
  };
}
