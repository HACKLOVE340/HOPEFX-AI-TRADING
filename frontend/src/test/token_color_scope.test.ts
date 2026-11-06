/**
 * tokenColor() — the resolver behind 291 call sites.
 *
 * Two failures were measured in the running app, not imagined:
 *
 *   · `/tca` painted the DARK `--text-muted` (#8d9399, 3.10:1) on a white
 *     light-theme card, because the resolver cached one value per token name
 *     and could serve a read taken under the other theme.
 *   · `[data-surface="ai"]` repaints the same token names and is dark in BOTH
 *     themes. A value read from `:root` on such a page is the other palette's
 *     answer — root's light `--gain` is #147745, which is 2.3:1 on the AI
 *     ground #101318.
 *
 * The control has to be able to FAIL, so the first test asserts the property
 * the old cache key violated: after the theme attribute flips, the next call
 * returns the new theme's value with NO invalidation call in between. Delete
 * `data-theme` from `cacheKey()` and that test goes red (verified by injection
 * while writing it — the assertion below was run against the un-keyed cache
 * first and failed with '#8d9399' where '#646058' was required).
 */
import { describe, expect, it, beforeEach, afterEach } from 'vitest';
import { invalidateTokenColorCache, tokenColor } from '../lib/tokenColor';

/** Values a fake computed style serves, per element. */
let registry: Map<Element, Record<string, string>>;
const realGetComputedStyle = window.getComputedStyle;

function register(el: Element, values: Record<string, string>): void {
  registry.set(el, values);
}

beforeEach(() => {
  registry = new Map();
  invalidateTokenColorCache();
  // A stand-in for the cascade: jsdom's CSSOM does not resolve custom
  // properties out of stylesheets, so the registry answers per element and the
  // resolver's own logic (which element, which key) is what is under test.
  window.getComputedStyle = ((el: Element) => {
    const values = registry.get(el) ?? {};
    return {
      getPropertyValue: (name: string) => values[name] ?? '',
    } as unknown as CSSStyleDeclaration;
  }) as typeof window.getComputedStyle;
});

afterEach(() => {
  window.getComputedStyle = realGetComputedStyle;
  registry.clear();
  invalidateTokenColorCache();
  document.documentElement.removeAttribute('data-theme');
  document.querySelectorAll('[data-surface]').forEach((el) => el.remove());
});

describe('tokenColor cache follows the live theme', () => {
  it('re-reads after data-theme flips, with no invalidation call', () => {
    const root = document.documentElement;
    root.setAttribute('data-theme', 'dark');
    register(root, { '--text-muted': '#8d9399' });
    expect(tokenColor('--text-muted')).toBe('#8d9399');

    // The theme changes and — deliberately — nothing invalidates the cache.
    root.setAttribute('data-theme', 'light');
    register(root, { '--text-muted': '#646058' });

    // On the old key this returned the dark value: 3.10:1 on the white card
    // that was actually painted.
    expect(tokenColor('--text-muted')).toBe('#646058');
  });

  it('treats an unset theme attribute as its own state', () => {
    const root = document.documentElement;
    register(root, { '--text': '#e9eaec' });
    expect(tokenColor('--text')).toBe('#e9eaec');       // 'default'
    root.setAttribute('data-theme', 'dark');
    register(root, { '--text': '#121110' });
    expect(tokenColor('--text')).toBe('#121110');
  });
});

describe('tokenColor resolves against the nearest declaring scope', () => {
  it('prefers the instrument surface over :root', () => {
    const root = document.documentElement;
    root.setAttribute('data-theme', 'light');
    register(root, { '--gain': '#147745' });

    const surface = document.createElement('div');
    surface.setAttribute('data-surface', 'ai');
    register(surface, { '--gain': '#2fbf71' });
    document.body.appendChild(surface);

    expect(tokenColor('--gain')).toBe('#2fbf71');   // the AI scope's own value
  });

  it('honours an explicitly passed element over the surface heuristic', () => {
    const root = document.documentElement;
    root.setAttribute('data-theme', 'dark');
    register(root, { '--link': '#d9be8c' });

    const surface = document.createElement('div');
    surface.setAttribute('data-surface', 'ai');
    register(surface, { '--link': '#a8894f' });
    document.body.appendChild(surface);

    const own = document.createElement('div');
    register(own, { '--link': '#ff0000' });
    document.body.appendChild(own);

    expect(tokenColor('--link')).toBe('#a8894f');
    expect(tokenColor('--link', undefined, own)).toBe('#ff0000');
  });

  it('falls back to the historical literal when nothing declares the token', () => {
    const root = document.documentElement;
    root.setAttribute('data-theme', 'dark');
    register(root, {});                              // nothing resolves
    expect(tokenColor('--text-muted')).toBe('#8d9399');
    expect(tokenColor('--text-muted', '#123456')).toBe('#123456');
    expect(tokenColor('--not-a-token')).toBe('#888888');
  });

  it('ignores a detached element instead of trusting it', () => {
    const root = document.documentElement;
    root.setAttribute('data-theme', 'dark');
    register(root, { '--warn': '#f5a524' });

    const orphan = document.createElement('div');   // never appended
    register(orphan, { '--warn': '#00ff00' });

    expect(tokenColor('--warn', undefined, orphan)).toBe('#f5a524');
  });
});
