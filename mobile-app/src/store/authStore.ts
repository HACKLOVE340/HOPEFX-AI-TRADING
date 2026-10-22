// HOPEFX-AI-TRADING — AGPL-3.0
/**
 * store/authStore.ts
 * ==================
 * Zustand auth store with SecureStore persistence and biometric support.
 */

import { create } from 'zustand';
import * as SecureStore from 'expo-secure-store';
import { apiClient } from '../services/apiClient';
import { wsClient } from '../services/wsClient';
import { biometricAuth } from '../services/biometricAuth';
import { offlineCache } from '../services/offlineCache';
import { ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY, createAuthTokenPersister } from '../services/authTokenPersistence';
import { User } from '../types';

const TOKEN_KEY = ACCESS_TOKEN_KEY;
const REFRESH_KEY = REFRESH_TOKEN_KEY;

interface AuthState {
  token: string | null;
  refreshToken: string | null;
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  biometricAvailable: boolean;
  biometricEnabled: boolean;
  error: string | null;

  hydrate: () => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  loginWithBiometric: () => Promise<void>;
  register: (email: string, password: string, username: string) => Promise<void>;
  logout: () => Promise<void>;
  enableBiometric: () => Promise<{ success: boolean; error?: string }>;
  disableBiometric: () => Promise<void>;
  setUser: (user: User) => void;
  clearError: () => void;
}

export const useAuthStore = create<AuthState>((set, get) => ({
  token: null,
  refreshToken: null,
  user: null,
  isAuthenticated: false,
  isLoading: false,
  biometricAvailable: false,
  biometricEnabled: false,
  error: null,

  hydrate: async () => {
    set({ isLoading: true });
    try {
      // Check biometric capability
      const capability = await biometricAuth.getCapability();
      const biometricEnabled = await biometricAuth.isEnabled();
      set({
        biometricAvailable: capability.isAvailable && capability.isEnrolled,
        biometricEnabled,
      });

      const [token, refreshToken] = await Promise.all([
        SecureStore.getItemAsync(TOKEN_KEY),
        SecureStore.getItemAsync(REFRESH_KEY),
      ]);

      if (token) {
        apiClient.setAuthToken(token);
        if (refreshToken) apiClient.setRefreshToken(refreshToken);

        try {
          const user = await apiClient.getMe();
          const currentTokens = apiClient.getCurrentAuthTokens();
          const activeToken = currentTokens.accessToken ?? token;
          const activeRefreshToken = currentTokens.refreshToken ?? refreshToken;
          wsClient.connect(activeToken);
          set({ token: activeToken, refreshToken: activeRefreshToken, user, isAuthenticated: true });
        } catch {
          // Token expired — clear and require re-login
          await SecureStore.deleteItemAsync(TOKEN_KEY);
          await SecureStore.deleteItemAsync(REFRESH_KEY);
          set({ token: null, refreshToken: null, isAuthenticated: false });
        }
      }
    } catch (e) {
      console.warn('[AuthStore] Hydration error:', e);
    } finally {
      set({ isLoading: false });
    }
  },

  login: async (email, password) => {
    set({ isLoading: true, error: null });
    try {
      const tokens = await apiClient.login(email, password);
      await SecureStore.setItemAsync(TOKEN_KEY, tokens.access_token);
      await SecureStore.setItemAsync(REFRESH_KEY, tokens.refresh_token);

      const user = await apiClient.getMe();
      const activeTokens = apiClient.getCurrentAuthTokens();
      const activeToken = activeTokens.accessToken ?? tokens.access_token;
      const activeRefreshToken = activeTokens.refreshToken ?? tokens.refresh_token;
      wsClient.connect(activeToken);

      // Update biometric stored token if enabled
      await biometricAuth.updateStoredToken(activeToken);

      set({
        token: activeToken,
        refreshToken: activeRefreshToken,
        user,
        isAuthenticated: true,
      });
    } catch (e: unknown) {
      const msg =
        (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        'Login failed. Check your credentials.';
      set({ error: msg });
      throw e;
    } finally {
      set({ isLoading: false });
    }
  },

  loginWithBiometric: async () => {
    set({ isLoading: true, error: null });
    try {
      const result = await biometricAuth.loginWithBiometric();
      if (!result.success || !result.token) {
        set({ error: result.error ?? 'Biometric authentication failed' });
        return;
      }

      apiClient.setAuthToken(result.token);
      const user = await apiClient.getMe();
      wsClient.connect(result.token);

      set({
        token: result.token,
        user,
        isAuthenticated: true,
      });
    } catch (e: unknown) {
      const msg =
        (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        'Biometric login failed';
      set({ error: msg });
    } finally {
      set({ isLoading: false });
    }
  },

  register: async (email, password, username) => {
    set({ isLoading: true, error: null });
    try {
      const tokens = await apiClient.register(email, password, username);
      await SecureStore.setItemAsync(TOKEN_KEY, tokens.access_token);
      await SecureStore.setItemAsync(REFRESH_KEY, tokens.refresh_token);

      const user = await apiClient.getMe();
      const activeTokens = apiClient.getCurrentAuthTokens();
      const activeToken = activeTokens.accessToken ?? tokens.access_token;
      const activeRefreshToken = activeTokens.refreshToken ?? tokens.refresh_token;
      wsClient.connect(activeToken);

      set({
        token: activeToken,
        refreshToken: activeRefreshToken,
        user,
        isAuthenticated: true,
      });
    } catch (e: unknown) {
      const msg =
        (e as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        'Registration failed.';
      set({ error: msg });
      throw e;
    } finally {
      set({ isLoading: false });
    }
  },

  logout: async () => {
    wsClient.disconnect();
    let revocationConfirmed = true;
    try {
      await apiClient.logout();
    } catch {
      revocationConfirmed = false;
    }
    wsClient.disconnect();
    await offlineCache.flush();
    await SecureStore.deleteItemAsync(TOKEN_KEY);
    await SecureStore.deleteItemAsync(REFRESH_KEY);
    set({
      token: null,
      refreshToken: null,
      user: null,
      isAuthenticated: false,
      error: revocationConfirmed
        ? null
        : 'Signed out on this device, but HOPEFX could not confirm server-side session revocation. The session may remain active until it expires. Sign in and revoke active sessions, or contact your administrator.',
    });
  },

  enableBiometric: async () => {
    const { token } = get();
    if (!token) return { success: false, error: 'Not authenticated' };
    const result = await biometricAuth.enable(token);
    if (result.success) set({ biometricEnabled: true });
    return result;
  },

  disableBiometric: async () => {
    await biometricAuth.disable();
    set({ biometricEnabled: false });
  },

  setUser: (user) => set({ user }),
  clearError: () => set({ error: null }),
}));

const persistRotatedTokenPair = createAuthTokenPersister(SecureStore);
apiClient.setAuthTokenRotationHandler(async (tokens) => {
  await persistRotatedTokenPair(tokens);

  let biometricEnabled = false;
  try {
    biometricEnabled = await biometricAuth.isEnabled();
  } catch {
    try { await biometricAuth.disable(); } catch { /* main sign-in remains usable */ }
  }
  if (biometricEnabled) {
    try {
      await biometricAuth.updateStoredToken(tokens.access_token);
    } catch {
      try {
        await biometricAuth.disable();
      } catch {
        // The old biometric token is revoked server-side; main sign-in stays usable.
      }
      biometricEnabled = false;
    }
  }

  useAuthStore.setState({
    token: tokens.access_token,
    refreshToken: tokens.refresh_token,
    isAuthenticated: true,
    biometricEnabled,
  });
  try {
    if (apiClient.isLogoutInProgress()) return;
    wsClient.replaceAuthToken(tokens.access_token);
  } catch {
    // A temporary live-socket failure does not invalidate the persisted session.
  }
});
