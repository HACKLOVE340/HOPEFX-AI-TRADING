import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { ThemeProvider, useTheme } from '../components/ThemeContext';
import { tokenColor } from '../lib/tokenColor';

const CSS = readFileSync(resolve(__dirname, '../index.css'), 'utf8');

function cssToken(selector: string, token: string): string {
  // Dark is intentionally shared by :root and [data-theme="dark"], while the
  // light palette has its own selector.
  const start = CSS.indexOf(selector === ':root' ? ':root,' : selector);
  const open = CSS.indexOf('{', start);
  const close = CSS.indexOf('}', open);
  const value = CSS.slice(open + 1, close).match(new RegExp(`${token}:\\s*([^;]+);`))?.[1]?.trim();
  if (!value) throw new Error(`Missing ${token} in ${selector}`);
  return value;
}

// Read the fixture from the palette itself so this test exercises cache
// invalidation without adding a second, test-only colour vocabulary.
const DARK_LINK = cssToken(':root', '--link');
const LIGHT_LINK = cssToken(':root[data-theme="light"]', '--link');

function Probe() {
  const { setTheme, theme } = useTheme();
  return (
    <>
      <output data-testid="theme">{theme}</output>
      <output data-testid="link-colour">{tokenColor('--link')}</output>
      <button type="button" onClick={() => setTheme('light')}>Use light theme</button>
    </>
  );
}

describe('tokenColor theme switching', () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute('data-theme');
    vi.stubGlobal('matchMedia', () => ({ matches: false }));
    vi.spyOn(window, 'getComputedStyle').mockImplementation((element) => {
      const theme = (element as HTMLElement).getAttribute('data-theme');
      return { getPropertyValue: () => (theme === 'light' ? LIGHT_LINK : DARK_LINK) } as unknown as CSSStyleDeclaration;
    });
  });

  it('does not retain the first theme value for canvas/chart consumers', () => {
    render(
      <ThemeProvider>
        <Probe />
      </ThemeProvider>,
    );

    expect(screen.getByTestId('theme')).toHaveTextContent('dark');
    expect(screen.getByTestId('link-colour')).toHaveTextContent(DARK_LINK);

    fireEvent.click(screen.getByRole('button', { name: 'Use light theme' }));

    expect(screen.getByTestId('theme')).toHaveTextContent('light');
    expect(screen.getByTestId('link-colour')).toHaveTextContent(LIGHT_LINK);
  });
});
