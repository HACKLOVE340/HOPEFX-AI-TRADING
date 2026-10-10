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
  '--accent': '#00d4ff',
  '--ai-model': '#e879f9',
  '--bear': '#ff1744',
  '--bg': '#0a1628',
  '--border': '#1e2d3d',
  '--border-strong': '#334155',
  '--bull': '#00ff88',
  '--degraded': '#f5b84b',
  '--failed': '#f36d78',
  '--focus': '#38bdf8',
  '--gain': '#4ade80',
  '--link': '#73a7ff',
  '--loss': '#fca5a5',
  '--ok': '#42d392',
  '--raised': '#1e293b',
  '--sunken': '#0f172a',
  '--surface': '#0d1421',
  '--text': '#e2e8f0',
  '--text-dim': '#94a3b8',
  '--text-muted': '#64748b',
  '--text-strong': '#f8fafc',
  '--warn': '#fbbf24',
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
