/**
 * ONE THEME AUTHORITY — regression test for the "light mode doesn't change
 * colours" defect.
 *
 * The settings Appearance section used to run a parallel theme system: its own
 * localStorage key, inline `--bg/--surface/--text` root styles that outranked
 * the entire `[data-theme="light"]` token block, a `data-theme` write that
 * never touched ThemeContext, and no canvas token-cache invalidation. Result:
 * toggling Light in Settings left every chart dark and the next ThemeProvider
 * mount reverted the whole page.
 *
 * These tests pin the unified behaviour:
 *   1. The server appearance payload drives ThemeContext (attribute + storage
 *      + context state all move together).
 *   2. Clicking a theme button updates the effective theme seen by OTHER
 *      useTheme() consumers (charts) — not just the section's own state.
 *   3. No inline `--bg/--surface/--text` overrides are ever written to <html>.
 *   4. 'system' resolves through the OS palette.
 *   5. Saving posts the chosen preference.
 */
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import React from 'react';

vi.mock('../hooks/useApi', () => ({ api: { get: vi.fn(), post: vi.fn() } }));

import { api } from '../hooks/useApi';
import { ThemeProvider, useTheme } from '../components/ThemeContext';
import AppearanceSection from '../pages/settings/AppearanceSection';

/** Stands in for a chart: reads the EFFECTIVE theme from context. */
function ChartProbe() {
  const { theme } = useTheme();
  return <output data-testid="chart-theme">{theme}</output>;
}

const SERVER_LIGHT = {
  theme: 'light',
  accent_color: 'var(--link)',
  chart_style: 'candles',
  compact_sidebar: false,
  show_pnl_in_header: true,
  number_format: 'standard',
  currency_display: 'USD',
} as const;

function stubMatchMedia(prefersLight: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query.includes('light') ? prefersLight : !prefersLight,
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
  }));
}

function renderSettings() {
  return render(
    <ThemeProvider>
      <AppearanceSection />
      <ChartProbe />
    </ThemeProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
  document.documentElement.removeAttribute('style');
  stubMatchMedia(false); // OS = dark by default
  vi.mocked(api.get).mockReset();
  vi.mocked(api.post).mockReset();
  vi.mocked(api.post).mockResolvedValue({ data: { status: 'saved' } } as never);
});

describe('appearance section drives the single theme authority', () => {
  it('applies the server theme through ThemeContext — attribute, storage, and chart consumers together', async () => {
    vi.mocked(api.get).mockResolvedValue({ data: { ...SERVER_LIGHT } } as never);
    renderSettings();

    await waitFor(() =>
      expect(document.documentElement.getAttribute('data-theme')).toBe('light'),
    );
    // The preference is persisted under ThemeContext's key, so a reload keeps it.
    expect(localStorage.getItem('hopefx-theme')).toBe('light');
    // A chart reading useTheme() sees the SAME theme — the old bug left it dark.
    expect(screen.getByTestId('chart-theme')).toHaveTextContent('light');
  });

  it('never writes inline --bg/--surface/--text overrides that outrank the themed token block', async () => {
    vi.mocked(api.get).mockResolvedValue({ data: { ...SERVER_LIGHT } } as never);
    renderSettings();
    await waitFor(() =>
      expect(document.documentElement.getAttribute('data-theme')).toBe('light'),
    );

    const inline = document.documentElement.getAttribute('style') ?? '';
    expect(inline).not.toContain('--bg');
    expect(inline).not.toContain('--surface');
    expect(inline).not.toContain('--text:');
  });

  it('clicking Light updates every consumer, not just the settings form', async () => {
    vi.mocked(api.get).mockResolvedValue({
      data: { ...SERVER_LIGHT, theme: 'dark' },
    } as never);
    renderSettings();

    await waitFor(() =>
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark'),
    );
    expect(screen.getByTestId('chart-theme')).toHaveTextContent('dark');

    fireEvent.click(screen.getByRole('button', { name: /^Light$/ }));

    expect(document.documentElement.getAttribute('data-theme')).toBe('light');
    expect(screen.getByTestId('chart-theme')).toHaveTextContent('light');
    expect(localStorage.getItem('hopefx-theme')).toBe('light');
  });

  it("resolves 'system' through the OS palette", async () => {
    stubMatchMedia(true); // OS prefers light
    vi.mocked(api.get).mockResolvedValue({
      data: { ...SERVER_LIGHT, theme: 'system' },
    } as never);
    renderSettings();

    await waitFor(() =>
      expect(document.documentElement.getAttribute('data-theme')).toBe('light'),
    );
    expect(localStorage.getItem('hopefx-theme')).toBe('system');
    expect(screen.getByTestId('chart-theme')).toHaveTextContent('light');
  });

  it('saves the chosen preference back to the server', async () => {
    vi.mocked(api.get).mockResolvedValue({
      data: { ...SERVER_LIGHT, theme: 'dark' },
    } as never);
    renderSettings();
    await waitFor(() =>
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark'),
    );

    fireEvent.click(screen.getByRole('button', { name: /^Light$/ }));
    fireEvent.click(screen.getByRole('button', { name: /save/i }));

    await waitFor(() => expect(api.post).toHaveBeenCalled());
    const [url, body] = vi.mocked(api.post).mock.calls[0] as [string, { theme: string }];
    expect(url).toBe('/settings/appearance');
    expect(body.theme).toBe('light');
  });

  it('falls back to the cached preference through ThemeContext when the API is down', async () => {
    localStorage.setItem(
      'hopefx_appearance',
      JSON.stringify({ ...SERVER_LIGHT, theme: 'light' }),
    );
    vi.mocked(api.get).mockRejectedValue(new Error('network down'));
    renderSettings();

    await waitFor(() =>
      expect(document.documentElement.getAttribute('data-theme')).toBe('light'),
    );
    expect(screen.getByTestId('chart-theme')).toHaveTextContent('light');
  });
});
