/**
 * resolvePaint() — the palette-value resolver for canvas contexts (F-111).
 *
 * The chart-bot palette was migrated to theme tokens while its canvas call
 * sites still passed the raw strings to lightweight-charts: `var(--gain)` in a
 * series option paints transparent black, so the candle colours of the core
 * chart were invalid from the day the roles were tokenised. resolvePaint is
 * the single seam that turns a palette VALUE back into something a canvas can
 * paint, and this file is the control on that seam.
 *
 * The harness mirrors token_color_scope.test.ts: jsdom's CSSOM does not
 * resolve custom properties out of stylesheets, so a per-element registry
 * answers getComputedStyle and the resolver's own logic is what is under test.
 */
import { describe, expect, it, beforeEach, afterEach } from 'vitest';
import { invalidateTokenColorCache, resolvePaint, tokenColor } from '../lib/tokenColor';

let registry: Map<Element, Record<string, string>>;
const realGetComputedStyle = window.getComputedStyle;

function register(el: Element, values: Record<string, string>): void {
  registry.set(el, values);
}

beforeEach(() => {
  registry = new Map();
  invalidateTokenColorCache();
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

describe('resolvePaint resolves the two palette shapes a canvas cannot read', () => {
  it('resolves a whole-value var() to the live theme value', () => {
    const root = document.documentElement;
    root.setAttribute('data-theme', 'light');
    register(root, { '--gain': '#147745' });
    expect(resolvePaint('var(--gain)')).toBe('#147745');
  });

  it('resolves the triplet-with-alpha form, keeping the alpha', () => {
    const root = document.documentElement;
    register(root, { '--loss-rgb': '181 47 52' });
    expect(resolvePaint('rgb(var(--loss-rgb) / .15)')).toBe('rgb(181 47 52 / .15)');
    expect(resolvePaint('rgba(var(--loss-rgb) / 0.4)')).toBe('rgb(181 47 52 / 0.4)');
  });

  it('passes an already-concrete colour through untouched', () => {
    expect(resolvePaint('#ff0033')).toBe('#ff0033');
    expect(resolvePaint('transparent')).toBe('transparent');
  });

  it('never returns a var() string — the failure the canvas cannot show', () => {
    // This is the regression control: mid-conversion, `var(--gain)` reached
    // the chart options verbatim and painted nothing. Whatever the theme
    // state, the resolver's answer must be canvas-paintable.
    for (const value of ['var(--gain)', 'var(--sunken)', 'rgb(var(--warn-rgb) / .08)']) {
      expect(resolvePaint(value)).not.toContain('var(');
    }
  });

  it('degrades to the historical dark-theme value with no computed style', () => {
    // No registry entry: jsdom-without-cascade stands in for SSR/jsdom.
    expect(resolvePaint('var(--gain)')).toBe('#2fbf71');
    expect(resolvePaint('rgb(var(--gain-rgb) / .25)')).toBe('rgb(47 191 113 / .25)');
  });

  it('follows the theme flip with no invalidation call, like tokenColor', () => {
    const root = document.documentElement;
    root.setAttribute('data-theme', 'dark');
    register(root, { '--gain': '#2fbf71' });
    expect(resolvePaint('var(--gain)')).toBe('#2fbf71');

    root.setAttribute('data-theme', 'light');
    register(root, { '--gain': '#147745' });
    expect(resolvePaint('var(--gain)')).toBe('#147745');
  });

  it('reads a scoped surface, not the root, when the caller passes its element', () => {
    const root = document.documentElement;
    register(root, { '--surface': '#ffffff' });
    const scope = document.createElement('div');
    scope.setAttribute('data-surface', 'ai');
    document.body.appendChild(scope);
    register(scope, { '--surface': '#101318' });

    expect(resolvePaint('var(--surface)', scope)).toBe('#101318');
    expect(tokenColor('--surface', undefined, scope)).toBe('#101318');
  });
});
