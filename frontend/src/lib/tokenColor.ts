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
  '--ai-model': 'var(--ai-model)',
  '--bear': 'var(--loss)',
  '--bear-rgb': '245 73 102',
  '--bg': '#0e1013',
  '--bg-rgb': '14 16 19',
  '--border': '#23272e',
  '--border-rgb': '35 39 46',
  '--border-strong': '#343a43',
  '--border-strong-rgb': '52 58 67',
  '--bull': 'var(--gain)',
  '--bull-rgb': '34 197 94',
  '--degraded': '#f5b84b',
  '--failed': '#f36d78',
  '--focus': '#e3c584',
  '--gain': '#2fbf71',
  '--gain-rgb': '47 191 113',
  '--info-rgb': '125 211 252',
  '--link': '#d9be8c',
  '--link-rgb': '217 190 140',
  '--loss': '#e7595d',
  '--loss-rgb': '231 89 93',
  '--ok': '#42d392',
  '--raised': '#1a1e24',
  '--raised-rgb': '26 30 36',
  '--sunken': '#0a0c0f',
  '--surface': '#14171b',
  '--surface-hover-rgb': '29 33 39',
  '--surface-rgb': '20 23 27',
  '--text': '#e9eaec',
  '--text-dim': '#a8adb5',
  '--text-muted': '#8d9399',
  '--text-strong': '#f7f8f9',
  '--warn': '#f5a524',
  '--warn-rgb': '245 165 36',
};

/**
 * WHICH ELEMENT DECIDES THE VALUE?
 *
 * `:root` is the wrong question twice over.
 *
 * 1. THEME. The cache used to be keyed on the token name alone, so the first
 *    call of a session fixed that token for every later call — even if the
 *    theme attribute changed afterwards. `/tca` served the DARK `--text-muted`
 *    (#8d9399, 3.10:1 on white) while the light palette was painted, because a
 *    read had happened before (or across) the switch and nothing re-read it.
 *    `invalidateTokenColorCache()` exists and `ThemeContext` calls it, but a
 *    cache whose correctness depends on every writer remembering to invalidate
 *    is a cache that is wrong the moment one path forgets. The key now carries
 *    the live `data-theme`, so a stale entry is unreadable rather than served.
 *
 * 2. SCOPE. A page can repaint the same token names — `[data-surface="ai"]`
 *    declares its own --surface/--gain/--text and is dark in BOTH themes. A
 *    value read from `:root` on that page is the other palette's answer: the AI
 *    ground is #101318 while root's light --gain is #147745 (2.3:1 on it).
 *    So ask the nearest declaring element: the caller's own element when it
 *    passes one, else the page's instrument surface, else the root.
 *
 * The heuristic limit, stated rather than hidden: with no element passed, a
 * canvas inside a surface gets that surface's values, and a canvas outside one
 * on the same page would too. Call sites that know their element pass it.
 */
function readScope(scope?: Element | null): Element | null {
  if (typeof document === 'undefined') return null;
  if (scope && (scope as Element).isConnected) return scope;
  const surface = document.querySelector('[data-surface="ai"]');
  if (surface) return surface;
  return document.documentElement ?? null;
}

/** Stable per-element id so two SCOPED elements cannot share one entry. */
const elementIds = new WeakMap<Element, number>();
let nextElementId = 1;

function elementId(el: Element | null): string {
  if (!el) return 'none';
  let id = elementIds.get(el);
  if (id === undefined) {
    id = nextElementId++;
    elementIds.set(el, id);
  }
  return String(id);
}

function cacheKey(el: Element | null, token: string, fallback: string): string {
  // Everything that can change the answer is in the key.
  //  · theme    — a value read under one theme is not another theme's value.
  //  · element  — `:root` and the instrument surface declare the same names
  //               with different values, and two surfaces can differ from each
  //               other. Keyed by identity, not by "is it scoped".
  //  · fallback — two call sites may document different fallbacks for one
  //               token; a shared entry served '#8d9399' to a '#123456' call.
  //  · token    — the thing being asked for.
  if (!el || typeof document === 'undefined') return `none::${token}::${fallback}`;
  const root = document.documentElement as HTMLElement | null;
  const theme = root?.getAttribute?.('data-theme') ?? 'default';
  return `${theme}|${elementId(el)}::${token}::${fallback}`;
}

export function tokenColor(token: string, fallback?: string, scope?: Element | null): string {
  if (fallback === undefined) fallback = FALLBACKS[token] ?? '#888888';
  const el = readScope(scope);
  const key = cacheKey(el, token, fallback);
  const hit = cache.get(key);
  if (hit) return hit;
  let value = fallback;
  try {
    if (el) {
      const read = window.getComputedStyle(el).getPropertyValue(token).trim();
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

/** `var(--x)` — a whole-value token reference. */
const VAR_RE = /^var\(\s*(--[a-z0-9-]+)\s*\)$/i;
/** `rgb(var(--x-rgb) / A)` — the triplet-with-alpha form the theme declares. */
const TRIPLET_RE = /^rgba?\(\s*var\(\s*(--[a-z0-9-]+-rgb)\s*\)\s*\/\s*([0-9.]+)\s*\)$/i;

/**
 * resolvePaint — resolve a palette VALUE (not a token name) for canvas and
 * chart-library contexts.
 *
 * The palette tables hold strings like `var(--gain)` and alpha triplets over
 * the `-rgb` tokens. The CSS cascade resolves those in `style`
 * attributes and SVG presentation attributes, but a chart-library option
 * object handed to a canvas paints them as transparent black — which is how
 * the chart-bot module's mid-conversion state left its candle series: the
 * roles had been tokenised while the call sites still passed the raw strings
 * (F-111). Call sites that paint a canvas run their palette values through
 * this function instead; anything already concrete passes through untouched.
 *
 * Degradation follows tokenColor's contract: with no computed style (jsdom,
 * SSR) the historical dark-theme value answers, so nothing renders
 * differently by accident.
 */
export function resolvePaint(value: string, scope?: Element | null): string {
  const trimmed = value.trim();
  const single = VAR_RE.exec(trimmed);
  if (single?.[1]) return tokenColor(single[1], undefined, scope);
  const triplet = TRIPLET_RE.exec(trimmed);
  if (triplet?.[1] && triplet[2]) {
    return `rgb(${tokenColor(triplet[1], undefined, scope)} / ${triplet[2]})`;
  }
  return value;
}

/**
 * onColour — the ink that belongs on a solid semantic fill.
 *
 * A fill the code chooses at runtime (`severityColor`, `actionColor`, a
 * direction) cannot carry a static ink: the palette's semantic hues are bright
 * in the dark theme and dark in the light one, so `#000` is legible on one and
 * invisible on the other. `--on-*` tokens flip with the fill they sit on, and
 * this maps a fill to its own.
 *
 * Used by the severity and direction badges, which are the four places where
 * the fill is a variable rather than a declaration.
 */
const ON_COLOUR: Record<string, string> = {
  '--loss': '--on-danger', '--failed': '--on-danger', '--bear': '--on-danger',
  '--gain': '--on-gain', '--bull': '--on-gain', '--ok': '--on-gain',
  '--warn': '--on-warn', '--degraded': '--on-warn',
  '--accent': '--accent-ink', '--link': '--accent-ink', '--focus': '--accent-ink',
  '--ai-model': '--accent-ink', '--info': '--accent-ink',
};

export function onColour(fill: string): string {
  const match = /var\(\s*(--[a-z0-9-]+)\s*\)|^(--[a-z0-9-]+)$/i.exec(fill.trim());
  const token = match ? (match[1] ?? match[2])! : '';
  return `var(${ON_COLOUR[token] ?? '--text'})`;
}
