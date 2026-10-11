/**
 * tokenColor — resolve a design token to a concrete colour string for
 * contexts that are NOT the CSS cascade: canvas 2D fillStyle/strokeStyle,
 * SVG attributes built in JS, chart-library option objects.
 *
 * `var(--gain)` is resolved by the cascade; a canvas context handed
 * `var(--gain)` paints transparent black. So canvas code keeps calling with
 * the token NAME but receives the live value, read once and cached per
 * theme attribute. The fallback is the historical literal: in environments
 * with no computed style (jsdom, SSR) the call degrades to the exact value
 * the code shipped with, so nothing renders differently by accident.
 */
const cache = new Map<string, string>();

const FALLBACKS: Record<string, string> = {
  '--accent': '#c9a96a',
  '--ai-model': '#a78bfa',
  '--bear': '#f43f5e',
  '--bg': '#0e1013',
  '--border': '#23272e',
  '--border-strong': '#343a43',
  '--bull': '#22c55e',
  '--degraded': '#f5b84b',
  '--failed': '#f36d78',
  '--focus': '#e3c584',
  '--gain': '#2fbf71',
  '--link': '#d9be8c',
  '--loss': '#e5484d',
  '--ok': '#42d392',
  '--raised': '#1a1e24',
  '--sunken': '#0a0c0f',
  '--surface': '#14171b',
  '--text': '#e9eaec',
  '--text-dim': '#a8adb5',
  '--text-muted': '#7a8087',
  '--text-strong': '#f7f8f9',
  '--warn': '#f5a524',
};

export function tokenColor(token: string, fallback?: string): string {
  if (fallback === undefined) fallback = FALLBACKS[token] ?? '#888888';
  const key = `${token}`;
  const hit = cache.get(key);
  if (hit) return hit;
  let value = fallback;
  try {
    if (typeof document !== 'undefined' && document.documentElement) {
      const read = window
        .getComputedStyle(document.documentElement)
        .getPropertyValue(token)
        .trim();
      if (read) value = read;
    }
  } catch {
    // no computed style available — the fallback stands
  }
  cache.set(key, value);
  return value;
}

/** Drop the cache (theme switch) so the next read picks up new values. */
export function invalidateTokenColorCache(): void {
  cache.clear();
}
