import {
  ACCESS_TOKEN_KEY,
  REFRESH_TOKEN_KEY,
  createAuthTokenPersister,
} from './authTokenPersistence';

const rotated = { access_token: 'access-new', refresh_token: 'refresh-new' };

describe('auth token persistence', () => {
  it('persists the rotated access and refresh pair before refresh is acknowledged', async () => {
    const values = new Map<string, string>();
    const storage = {
      getItemAsync: jest.fn(async (key: string) => values.get(key) ?? null),
      setItemAsync: jest.fn(async (key: string, value: string) => { values.set(key, value); }),
      deleteItemAsync: jest.fn(async (key: string) => { values.delete(key); }),
    };

    await createAuthTokenPersister(storage)(rotated);

    expect(values.get(ACCESS_TOKEN_KEY)).toBe('access-new');
    expect(values.get(REFRESH_TOKEN_KEY)).toBe('refresh-new');
  });

  it('restores the old pair if a write fails partway through rotation', async () => {
    const values = new Map<string, string>([
      [ACCESS_TOKEN_KEY, 'access-old'],
      [REFRESH_TOKEN_KEY, 'refresh-old'],
    ]);
    let failNewRefreshWrite = true;
    const storage = {
      getItemAsync: async (key: string) => values.get(key) ?? null,
      setItemAsync: async (key: string, value: string) => {
        if (key === REFRESH_TOKEN_KEY && value === 'refresh-new' && failNewRefreshWrite) {
          failNewRefreshWrite = false;
          throw new Error('secure store unavailable');
        }
        values.set(key, value);
      },
      deleteItemAsync: async (key: string) => { values.delete(key); },
    };

    await expect(createAuthTokenPersister(storage)(rotated)).rejects.toThrow('secure store unavailable');
    expect(values.get(ACCESS_TOKEN_KEY)).toBe('access-old');
    expect(values.get(REFRESH_TOKEN_KEY)).toBe('refresh-old');
  });
});
