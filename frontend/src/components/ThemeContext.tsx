/**
 * ThemeContext — the ONE theme authority for the whole app.
 *
 * Persists the user's *preference* (`dark`, `light`, or `system`) to
 * localStorage under `hopefx-theme`, applies the resolved effective theme as a
 * `data-theme` attribute on <html> so the themed token layers in index.css can
 * switch without JS-in-CSS overhead, and invalidates the canvas token-colour
 * cache so charts repaint with the new palette.
 *
 * Two rules keep the platform honest:
 *
 * 1. NOTHING else may write `data-theme` or the themed `--bg/--surface/--text`
 *    tokens. The settings Appearance section used to run its own parallel
 *    system — its own storage key, inline root styles that outranked the whole
 *    light-theme block, and no context sync — so toggling "Light" there left
 *    every chart dark and the next reload reverted the page. It now drives this
 *    provider instead.
 *
 * 2. Consumers read `theme` (the EFFECTIVE 'dark' | 'light'), never the raw
 *    preference: a chart cannot render "system". `preference` is for settings UI
 *    that needs to show which of the three buttons is selected.
 *
 * Usage:
 *   const { theme, preference, toggle, setTheme, setPreference } = useTheme();
 */

import { invalidateTokenColorCache } from '../lib/tokenColor';
import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from 'react';

export type Theme = 'dark' | 'light';
export type ThemePreference = Theme | 'system';

interface ThemeContextValue {
  /** Effective theme — what UI and charts should render for. */
  theme: Theme;
  /** What the user chose; 'system' follows the OS palette. */
  preference: ThemePreference;
  /** Flip dark ↔ light (pins an explicit preference). */
  toggle: () => void;
  /** Pin an explicit theme. */
  setTheme: (t: Theme) => void;
  /** Set the preference, including 'system'. */
  setPreference: (p: ThemePreference) => void;
}

const ThemeContext = createContext<ThemeContextValue>({
  theme: 'dark',
  preference: 'dark',
  toggle: () => undefined,
  setTheme: () => undefined,
  setPreference: () => undefined,
});

const STORAGE_KEY = 'hopefx-theme';

function osPrefersLight(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-color-scheme: light)').matches
  );
}

function resolvePreference(p: ThemePreference): Theme {
  if (p === 'system') return osPrefersLight() ? 'light' : 'dark';
  return p;
}

function isThemePreference(v: unknown): v is ThemePreference {
  return v === 'dark' || v === 'light' || v === 'system';
}

function getInitialPreference(): ThemePreference {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (isThemePreference(stored)) return stored;
  } catch {
    // localStorage unavailable (SSR / private browsing)
  }
  // Obsidian is the default for every visitor. The OS preference is not read:
  // the design system has no prefers-color-scheme query (see index.css).
  return 'dark';
}

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [preference, setPreferenceState] = useState<ThemePreference>(getInitialPreference);
  // Bumped when the OS palette changes while preference === 'system', so the
  // memo below re-resolves.
  const [osTick, setOsTick] = useState(0);

  const theme = useMemo<Theme>(
    () => resolvePreference(preference),
    // osTick intentionally participates: an OS change must re-resolve 'system'.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [preference, osTick],
  );

  /**
   * Commit a preference: state, attribute, token cache, and storage — applied
   * SYNCHRONOUSLY so the very next render (and any test assertion right after a
   * click) already sees the new theme. The effects below re-apply for mount and
   * OS-change paths.
   */
  const commitPreference = useCallback((p: ThemePreference) => {
    setPreferenceState(p);
    document.documentElement.setAttribute('data-theme', resolvePreference(p));
    invalidateTokenColorCache();
    try {
      localStorage.setItem(STORAGE_KEY, p);
    } catch {
      // ignore — private browsing
    }
  }, []);

  // Keep the attribute in sync on mount and whenever the effective theme
  // changes from an OS-palette event.
  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    invalidateTokenColorCache();
  }, [theme]);

  // Follow live OS palette changes while in 'system' mode.
  useEffect(() => {
    if (preference !== 'system') return;
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(prefers-color-scheme: light)');
    const onChange = () => setOsTick((n) => n + 1);
    if (typeof mq.addEventListener === 'function') {
      mq.addEventListener('change', onChange);
      return () => mq.removeEventListener('change', onChange);
    }
    if (typeof mq.addListener === 'function') {
      // Older Safari
      mq.addListener(onChange);
      return () => mq.removeListener(onChange);
    }
    // Stubbed/minimal environments (some test harnesses) expose neither.
    return;
  }, [preference]);

  const setPreference = useCallback(
    (p: ThemePreference) => {
      commitPreference(p);
    },
    [commitPreference],
  );

  const setTheme = useCallback(
    (t: Theme) => {
      commitPreference(t);
    },
    [commitPreference],
  );

  const toggle = useCallback(() => {
    commitPreference(theme === 'dark' ? 'light' : 'dark');
  }, [theme, commitPreference]);

  return (
    <ThemeContext.Provider value={{ theme, preference, toggle, setTheme, setPreference }}>
      {children}
    </ThemeContext.Provider>
  );
};

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}

/** Guard for values arriving from storage or the API. */
export { isThemePreference };
