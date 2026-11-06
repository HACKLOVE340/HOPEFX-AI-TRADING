/**
 * The page title and the headline money figure must be legible in BOTH themes.
 *
 * Finding F-43 measured 1 016 elements below their WCAG floor on the light theme,
 * 93 of 96 routes affected, with the worst at 1.10–1.25:1. The mechanism was
 * recorded as a hypothesis; it is not a hypothesis any more:
 *
 *   `frontend/tailwind.config.ts` re-aims Tailwind's neutral ramps at literal
 *   hexes ("Obsidian & Gold stock-palette remap"), so `text-slate-100` was the
 *   ramp's own step 100 — a *fixed* light grey with no `[data-theme]` variant.
 *   On the dark ground it read at 15.3:1. On the light ground it read at
 *   1.12:1: the theme toggle changed nothing for any element painted with those
 *   classes.
 *
 * **Fixed 2026-10-14.** The ramp is now `rgb(var(--slate-*-rgb) / <alpha-value>)`,
 * declared per theme in `index.css` and inverted in light, so one step keeps one
 * role and the ~500 call sites across 43 files follow the theme without being
 * edited. This file keeps the two assertions that made the case — that the
 * literal is gone from the config, and that what replaced it is legible where the
 * literal was not — because a fix whose justification is deleted cannot be
 * re-checked. The rendered proof lives in
 * `audit-2026-10/browser/theme-ramp-render.mjs` (computed colour of a real
 * element, both themes), and the palette-level floors in
 * `design_tokens.test.ts`.
 *
 * This file is the regression gate, and it is deliberately made of two kinds of
 * assertion:
 *
 *   1. arithmetic, computed here from the declarations in `index.css` and
 *      `tailwind.config.ts` — the same WCAG 2.1 formula as
 *      `audit-2026-10/browser/theme-legibility.mjs`, written independently of
 *      it, so the two cannot share a defect;
 *   2. the DOM class of the shared components that carry the title and the KPI
 *      value, rendered and inspected rather than grepped.
 *
 * The pages themselves are measured in a real browser by
 * `audit-2026-10/browser/theme-legibility.mjs`, which is where the numbers in
 * WP-06's evidence row come from: before, 17 of 23 targeted elements were below
 * floor (worst 1.12:1); after, 5 of 23 — all five in the 3.5–4.5 band, which is
 * a token-value question (WP-06(c)) rather than this one.
 *
 * The pages NOT covered by this file and deliberately left to (b)/(c): the table
 * cells that still carry the fixed ramp (`text-slate-200/300` on money columns),
 * counted by `scripts/frontend_light_palette_ratchet.py` — 137 uses in 33 files
 * at the time of writing, a number that may only fall.
 */

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, it, expect } from 'vitest';
import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { PageHeader } from '../components/PageHeader';
import { MetricCard } from '../components/MetricCard';
import { Modal } from '../components/Modal';

const ROOT = resolve(__dirname, '../..');
const CSS = readFileSync(resolve(ROOT, 'src/index.css'), 'utf8');
const TW = readFileSync(resolve(ROOT, 'tailwind.config.ts'), 'utf8');

// ── this file's own WCAG 2.1 implementation ──────────────────────────────────
const hex = (h: string) => {
  const m = h.trim().match(/^#?([0-9a-f]{6})$/i);
  const digits = m?.[1];
  if (digits === undefined) throw new Error(`not a hex colour: ${h}`);
  const n = parseInt(digits, 16);
  return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
};
const lin = (c: number) => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
const lum = (c: { r: number; g: number; b: number }) => 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
const ratio = (a: string, b: string) => {
  const l1 = lum(hex(a)), l2 = lum(hex(b));
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
};

/**
 * The body of the LAST rule introduced by `marker`, brace-balanced.
 *
 * Extracted so the triplet reader below shares one implementation: a second
 * brace-walker is a second thing to get subtly wrong, and the two would then
 * disagree about which text a declaration was read from.
 */
function cssBlock(marker: string): string {
  const re = new RegExp(marker.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*\\{', 'g');
  let m: RegExpExecArray | null = null;
  let last: RegExpExecArray | null = null;
  while ((m = re.exec(CSS)) !== null) last = m;
  if (!last) throw new Error(`no CSS rule for ${marker}`);
  const start = last.index + last[0].length;
  let depth = 1, i = start;
  while (i < CSS.length && depth > 0) {
    if (CSS[i] === '{') depth++;
    else if (CSS[i] === '}') depth--;
    i++;
  }
  return CSS.slice(start, i - 1);
}

/** The declared value of `--name` in the rule introduced by `marker`. */
function token(marker: string, name: string): string {
  const block = cssBlock(marker);
  // `noUncheckedIndexedAccess` is on in this repository's tsconfig, so a capture
  // group is `string | undefined` and must be narrowed explicitly.
  const found = block.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`));
  const value = found?.[1];
  if (value === undefined) throw new Error(`--${name} is not declared in ${marker}`);
  return value;
}

/**
 * A `--slate-N-rgb` channel triplet, read from a theme block in index.css and
 * converted to the hex form this file's own `ratio()` takes.
 *
 * The dark block's header is the two-line `:root,\n  [data-theme="dark"] {`,
 * so the markers are the attribute selectors the two-line form still contains.
 */
function triplet(theme: 'light' | 'dark', name: string): string {
  const block = cssBlock(theme === 'light' ? ':root[data-theme="light"]' : '[data-theme="dark"]');
  const found = block.match(new RegExp(`--${name}:\\s*(\\d+)\\s+(\\d+)\\s+(\\d+)`));
  if (!found) throw new Error(`--${name} is not declared as a triplet in the ${theme} theme`);
  const channels = [found[1], found[2], found[3]];
  if (channels.some((c) => c === undefined)) throw new Error(`--${name} did not resolve to three channels`);
  return '#' + channels.map((c) => Number(c).toString(16).padStart(2, '0')).join('');
}

/** A step of the stock-palette remap, read from tailwind.config.ts. */
function palette(ramp: string, step: number): string {
  const i = TW.indexOf(`${ramp}: {`);
  if (i < 0) throw new Error(`${ramp} ramp not found in tailwind.config.ts`);
  const block = TW.slice(i, TW.indexOf('}', i));
  const found = block.match(new RegExp(`\\b${step}:\\s*'(#[0-9a-fA-F]{6})'`));
  const value = found?.[1];
  if (value === undefined) throw new Error(`${ramp}.${step} not found in tailwind.config.ts`);
  return value;
}

// The dark block's selector is the two-line `:root,\n  [data-theme="dark"] {`
// (index.css), so the marker is the attribute selector — matching `:root,`
// would silently pick up nothing and the dark assertions would never run.
const THEMES = [
  { name: 'light', marker: ':root[data-theme="light"]' },
  { name: 'dark', marker: '[data-theme="dark"]' },
];

const FIXED_PALETTE = /\btext-(?:slate|gray|zinc|neutral|stone)-(?:50|100|200|300)(?!\d)/;

describe('the theme tokens the titles and figures now use', () => {
  for (const theme of THEMES) {
    it(`--text-strong is legible on --bg and --surface in the ${theme.name} theme`, () => {
      const strong = token(theme.marker, 'text-strong');
      const bg = token(theme.marker, 'bg');
      const surface = token(theme.marker, 'surface');
      for (const [groundName, ground] of [['--bg', bg], ['--surface', surface]] as const) {
        expect(
          ratio(strong, ground),
          `--text-strong ${strong} on ${groundName} ${ground} in the ${theme.name} theme is ` +
            `${ratio(strong, ground).toFixed(2)}:1 — below the 4.5:1 floor for normal text`,
        ).toBeGreaterThanOrEqual(4.5);
      }
    });

    it(`the other text tokens are legible too in the ${theme.name} theme`, () => {
      const bg = token(theme.marker, 'bg');
      for (const name of ['text', 'text-dim']) {
        expect(ratio(token(theme.marker, name), bg), `--${name} on --bg (${theme.name})`)
          .toBeGreaterThanOrEqual(4.5);
      }
    });
  }

  it('the fixed ramp is gone from the config, and what replaced it measures the other way round', () => {
    // This test used to read #e8e6e1 out of `tailwind.config.ts` and assert it
    // measured 1.12:1 on the light ground — the measurement that justified the
    // change, and a tripwire against re-aiming the ramp at theme variables.
    // The ramp WAS re-aimed at theme variables on 2026-10-14, which is the fix;
    // so the literal is gone from the config by design and the same measurement
    // is now made against the palette, where the values live.
    //
    // Both halves matter. The first asserts the defect cannot come back; the
    // second asserts the replacement is actually legible, so "the ramp is a
    // variable now" cannot be satisfied by a variable holding a bad value.
    expect(() => palette('slate', 100), 'a literal ramp is back in tailwind.config.ts').toThrow(
      /ramp not found|not found in tailwind\.config\.ts/,
    );
    expect(TW).toContain('rgb(var(--slate-100-rgb) / <alpha-value>)');

    const lightBg = token(':root[data-theme="light"]', 'bg');
    // The light theme's own step 100 — dark ink on the light ground.
    const lightStep = triplet('light', 'slate-100-rgb');
    expect(
      ratio(lightStep, lightBg),
      `the light theme's slate-100 ${lightStep} on its own ground ${lightBg} is ` +
        `${ratio(lightStep, lightBg).toFixed(2)}:1`,
    ).toBeGreaterThanOrEqual(4.5);

    // And the dark palette's step 100 is the ink the fixed ramp painted in BOTH
    // themes. On the light ground it is still unreadable — which is the
    // historical measurement, kept alive without needing the literal.
    const darkStep = triplet('dark', 'slate-100-rgb');
    const r = ratio(darkStep, lightBg);
    expect(
      r,
      `the dark palette's slate-100 ${darkStep} on the light ground ${lightBg} measures ${r.toFixed(2)}:1`,
    ).toBeLessThan(2);
    // …and it is fine on the dark one, which is exactly why the defect hid.
    expect(ratio(darkStep, token('[data-theme="dark"]', 'bg'))).toBeGreaterThan(10);
  });
});

describe('the shared components carry the token, not the fixed palette', () => {
  const noFixedPalette = (root: HTMLElement) => {
    const offenders = Array.from(root.querySelectorAll('*')).filter((el) =>
      FIXED_PALETTE.test(typeof el.className === 'string' ? el.className : ''),
    );
    return offenders.map((el) => `${el.tagName}.${String(el.className).slice(0, 60)}`);
  };

  it('PageHeader renders its h1 in --text-strong', () => {
    const { container } = render(
      <MemoryRouter>
        <PageHeader title="Dashboard" subtitle="Real-time trading dashboard" />
      </MemoryRouter>,
    );
    const h1 = screen.getByRole('heading', { level: 1, name: /dashboard/i });
    expect(h1.className).toContain('text-strong');
    expect(h1.className).not.toMatch(FIXED_PALETTE);
    expect(noFixedPalette(h1)).toEqual([]);
    expect(container.querySelector('h1')).toBe(h1);
  });

  it('MetricCard renders its value in --text-strong', () => {
    const { container } = render(<MetricCard label="Portfolio value" value="$100,000.00" />);
    // Named `…El` on purpose: this repository's render-time TDZ scanner
    // (`no_render_time_tdz.test.tsx`) reads bare identifier names, and a local
    // called `value` collides with the `value` prop above it.
    const valueEl = container.querySelector('span.text-strong');
    expect(valueEl?.textContent).toBe('$100,000.00');
    expect(noFixedPalette(container)).toEqual([]);
  });

  it('a modal title is rendered in --text-strong', () => {
    const { container } = render(
      <Modal open onClose={() => {}} title="Confirm withdrawal">
        <p>body</p>
      </Modal>,
    );
    const titleEl = screen.getByRole('heading', { name: /confirm withdrawal/i });
    expect(titleEl.className).toContain('text-strong');
    expect(noFixedPalette(container)).toEqual([]);
  });
});
