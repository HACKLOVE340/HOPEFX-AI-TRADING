/**
 * Every route gets a density, and only AI routes get the AI palette.
 *
 * `PageSurface` is the single place that decides how 87 routes are dressed.
 * That is its value and its risk: one wrong prefix silently restyles a whole
 * section, and a stale entry keeps styling a route that no longer exists.
 *
 * So this asserts three things the mechanism can get wrong without any visible
 * error:
 *   1. the prefix matcher does not swallow siblings — `/ai` must not catch
 *      `/alerts`, `/trade` must not catch `/trading` by accident of ordering;
 *   2. every path named in the tables is a route the app actually has, checked
 *      against App.tsx rather than trusted;
 *   3. a page with no entry still gets the default, never an empty attribute —
 *      an empty `data-surface` still matches `[data-surface]` selectors written
 *      later, and the page would acquire a palette nobody chose.
 */

import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import React from 'react';
import { PageSurface, densityFor, surfaceFor } from '../components/system/PageSurface';

const APP = readFileSync(resolve(__dirname, '../App.tsx'), 'utf8');

/**
 * Every route prefix declared in App.tsx.
 *
 * A parameterised route contributes its static head: `/positions/:id` is what
 * makes `/positions` a real prefix to style, and an extractor that only saw
 * literal paths called it an orphan.
 */
const ROUTES = new Set(
  [...APP.matchAll(/path="(\/[^"]*)"/g)].map((m) => {
    const head = m[1]!.split('/:')[0]!;
    return head === '' ? '/' : head;
  }),
);

function stamp(path: string): HTMLElement {
  const { container } = render(
    <MemoryRouter initialEntries={[path]}>
      <PageSurface>
        <span>page</span>
      </PageSurface>
    </MemoryRouter>,
  );
  return container.firstElementChild as HTMLElement;
}

describe('PageSurface', () => {
  it('gives data pages ultra density', () => {
    for (const p of ['/trade', '/portfolio', '/journal', '/superadmin', '/tca']) {
      expect(densityFor(p), p).toBe('ultra');
    }
  });

  it('gives reading pages comfortable density', () => {
    for (const p of ['/academy', '/docs', '/terms', '/pricing', '/onboarding']) {
      expect(densityFor(p), p).toBe('comfortable');
    }
  });

  it('leaves everything else at the dense default', () => {
    // This asserted 'promax' until 2026-09-15, when the owner's design review
    // made `ultra` the default: this is a trading terminal and it should feel
    // like one. `promax` is now an opt-out nothing claims, and `comfortable`
    // still wins for the pages that are read rather than scanned — the test
    // above holds that, so the tiers are not collapsing into one.
    for (const p of ['/dashboard', '/settings', '/notifications', '/marketplace']) {
      expect(densityFor(p), p).toBe('ultra');
    }
  });

  it('does not let a prefix swallow a sibling route', () => {
    // `/ai-*` are AI surfaces; `/alerts` and `/affiliate` start with the same
    // letters and are not. `/trade` and `/trading` are separate routes.
    expect(surfaceFor('/alerts')).toBe('default');
    expect(surfaceFor('/affiliate')).toBe('default');
    expect(surfaceFor('/ai-core')).toBe('ai');
    expect(surfaceFor('/ai-workspace')).toBe('ai');
    expect(densityFor('/trade')).toBe('ultra');
    expect(densityFor('/trading')).toBe('ultra');
    // A deeper path under a listed prefix inherits it — that is the point of
    // matching prefixes, and `/positions/:id` is the reason.
    expect(densityFor('/positions/P-8841')).toBe('ultra');
  });

  it('only names routes the app actually has', () => {
    const tables = readFileSync(
      resolve(__dirname, '../components/system/PageSurface.tsx'),
      'utf8',
    );
    const paths = [...tables.matchAll(/'(\/[a-z0-9-]+)'/g)].map((m) => m[1]!);
    // Was `> 40`, which counted the 35-entry ULTRA list. That list named the
    // data surfaces so they could opt IN to dense; dense is now the default, so
    // a list selecting the default could not change anything and was replaced
    // by an empty PROMAX opt-out. The floor now guards what is left — the
    // reading pages and the AI surfaces — and still fails if a table is
    // emptied or the regex stops matching.
    expect(paths.length, 'the density/surface tables have collapsed').toBeGreaterThan(20);
    const orphans = [...new Set(paths)].filter((p) => !ROUTES.has(p));
    expect(
      orphans,
      `PageSurface styles routes that do not exist — a stale entry silently dresses nothing:\n  ${orphans.join('\n  ')}`,
    ).toEqual([]);
  });

  it('stamps density on every page and the AI palette on only AI pages', () => {
    const ai = stamp('/ai-core');
    expect(ai.getAttribute('data-density')).toBe('ultra');  // was 'promax'; see the default above
    expect(ai.getAttribute('data-surface')).toBe('ai');

    const plain = stamp('/dashboard');
    expect(plain.getAttribute('data-density')).toBe('ultra');  // was 'promax'; see the default above
    // Absent, not empty: an empty attribute still matches [data-surface].
    expect(plain.hasAttribute('data-surface')).toBe(false);

    expect(stamp('/portfolio').getAttribute('data-density')).toBe('ultra');
  });

  it('adds no box of its own, so no page layout shifts', () => {
    // display:contents — the attributes inherit, the layout does not change.
    // F-100 tried the other way (give the AI branch a box) and measured it:
    // a box in this flex column re-parents every percentage height inside it,
    // and /ai-chart's `height: 100%` root grew 205px. The ground is painted by
    // the scroll container in index.css instead. This rule holds for EVERY
    // surface now, and it is the rule that keeps that measurement true.
    for (const route of ['/dashboard', '/portfolio', '/ai-core', '/intelligence', '/pattern-detector']) {
      expect(stamp(route).className, `${route} gained a box`).toBe('contents');
    }
  });
});

/**
 * ── F-100: the AI surface declares a ground, so something must paint it ──────
 *
 * `PageSurface` stamps `data-surface="ai"` on `<div class="contents">`;
 * `InstrumentSurface.tsx` documents that AI pages "stay dark under both themes
 * on purpose". `display: contents` generates no box and an element with no box
 * paints nothing, so the AI palette reached every descendant while the first
 * PAINTED ground behind them stayed `body` — the theme's ground, which is dark
 * in dark and light in light. The dark theme looked correct by luck; in the
 * light theme the page title of all ten AI routes rendered at **1.05:1**. The
 * values are recorded in FINDINGS.md F-100 rather than here, because this file
 * is inside the colour ratchet and a hex in a comment is debt.
 *
 * The fix is a rule in `index.css`, and these are the two properties that make
 * it a fix rather than a second palette:
 *
 *   1. the token the scope reads for `--bg` and the token the ground is painted
 *      with are the SAME token, so the ground behind the text and the ink on it
 *      cannot drift apart — that equality is the whole defect, stated once;
 *   2. the ground is painted by an element that already exists. No element
 *      gains a parent, which is why the rule above can promise no layout shift.
 *
 * The rendered values are read out of a real browser by
 * `audit-2026-10/browser/ai-surface-ground.mjs`, which also fails if the ground
 * it finds is not the scope's own `--bg` — the check that would have caught this
 * in the DARK theme, where the contrast ratio passed and the page still looked
 * right for the wrong reason.
 */
describe('F-100 — the AI ground is painted, and from the same token as --bg', () => {
  const CSS = readFileSync(resolve(__dirname, '../index.css'), 'utf8');

  /** The body of the first rule whose selector matches, comments blanked. */
  function ruleBody(selector: string): string {
    const blank = (t: string) => t.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '));
    const out = blank(CSS);
    const at = out.indexOf(selector);
    expect(at, `no rule for ${selector}`).toBeGreaterThan(-1);
    const open = out.indexOf('{', at);
    const close = out.indexOf('\n  }', open);
    return out.slice(open, close);
  }

  it('declares the AI canvas in both theme blocks, with the same value', () => {
    // Two declarations, one per theme, because this file's rule is that a
    // colour the base declares must have a light value. The DECISION is that
    // the two values are equal — the AI canvas does not follow the theme — and
    // that is what a third declaration, or a second value, would break.
    const values = [...CSS.matchAll(/--ai-ground\s*:\s*([^;]+);/g)].map((m) => m[1]!.trim());
    expect(values.length, 'one declaration per theme block, base and light').toBe(2);
    expect(new Set(values).size, `the AI canvas changed with the theme: ${values.join(' / ')}`).toBe(1);
  });

  it('reads --bg from that same token inside the AI scope', () => {
    // Not a hex literal. If the ground and the ink are two literals, one of
    // them can be changed without the other and the pages go dark-on-light.
    expect(ruleBody('[data-surface="ai"]')).toMatch(/--bg:\s*var\(--ai-ground\)/);
  });

  it('paints the ground on the app scroll container, scoped to the AI routes', () => {
    const rule = CSS.match(/\.app-shell-scroller:has\(> \[data-surface="ai"\]\)\s*\{([^}]*)\}/);
    expect(rule, 'nothing paints the AI ground').not.toBeNull();
    expect(rule![1]).toMatch(/background-color:\s*var\(--ai-ground\)/);
  });

  it('keeps the scoped rule off the non-AI routes', () => {
    // The 87 other routes keep the theme's own ground: the selector must name
    // the AI surface, not the scroller alone.
    expect(CSS).not.toMatch(/^\s*\.app-shell-scroller\s*\{[^}]*background-color/m);
  });
});
