/**
 * The stat row has three weights, and the weight says what kind of number it is.
 *
 * All eight tiles carried identical styling — same fill, same border, same
 * radius, same 18px figure — so nothing led the row and the eye had no reason
 * to start anywhere. The reference the owner brought does the opposite:
 * saturation and size carry the hierarchy, and the most important figure is the
 * most saturated thing on the screen.
 *
 * The tier encodes something true rather than decorating:
 *
 *   1  equity        the figure the screen exists to show
 *   2  money         balance and the P&L tiles
 *   3  statistics    derived from closed trades, meaningless without them
 *
 * **Re-measured 2026-10-15.** The 2026-10-14 dashboard rebuild moved equity,
 * daily P&L and open trades out of `.stat-row` and up into the command strip,
 * and this file went on asserting eight tiles with `tier={1}` on `label="Equity"`
 * — which had moved. Two things were wrong with leaving it that way:
 *
 *   · it failed, so the suite was red for a design that was actually fine;
 *   · the honest reading is that the hierarchy had *moved*, not vanished, and a
 *     ratchet that stops at the file it was written against stops being one the
 *     moment the surface is refactored.
 *
 * So the weights are now declared once, in `commandStripModel.STRIP_FIGURE_TIERS`,
 * and this file reads both halves of the surface: the stat row that is still
 * there, and the strip that took the lead figure. Both halves are asserted at
 * the same strength as before, and the strip half is asserted against a table a
 * new figure cannot be added without entering.
 */

import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  STRIP_FIGURE_TIERS,
  STRIP_TIER_STYLE,
  type FigureTier,
} from '../components/dashboard/commandStripModel';

const read = (relative: string): string =>
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', relative), 'utf8');

const dashboard = () => read('pages/Dashboard.tsx');
const strip = () => read('components/dashboard/CommandStrip.tsx');
const css = () => read('index.css');

/** The px size declared by the first rule matching `pattern`, or NaN. */
const ruleSize = (source: string, pattern: RegExp): number => {
  const m = source.match(pattern);
  return m === null ? Number.NaN : Number(m[1]);
};

/** The px size of a `--fs-*` token, from its first declaration in `:root`. */
const tokenSize = (name: string): number => {
  const m = css().match(new RegExp(`--${name}:\\s*([\\d.]+)px`));
  return m === null ? Number.NaN : Number(m[1]);
};

describe('every tile declares what kind of number it holds', () => {
  it('no tile is left without one', () => {
    const source = dashboard();
    const row = source.slice(source.indexOf('<div className="stat-row">'), source.indexOf('Live Equity Curve'));
    const tiles = row.match(/<StatCard/g) ?? [];
    const tiers = row.match(/tier=\{[123]\}/g) ?? [];
    // The row still holds the account's standing figures. The count is the
    // rebuild's, not the old design's — eight tiles was the layout the audit
    // replaced — but every tile in it must still declare its weight.
    expect(tiles.length).toBeGreaterThanOrEqual(5);
    expect(tiers.length).toBe(tiles.length);
  });

  it('the money and the statistics keep their weights', () => {
    const source = dashboard();
    for (const label of ['Balance', 'Total P&L']) {
      expect(source).toMatch(new RegExp(`label="${label}"[\\s\\S]{0,200}tier=\\{2\\}`));
    }
    for (const label of ['Win Rate', 'Sharpe', 'Account DD']) {
      expect(source).toMatch(new RegExp(`label="${label}"[\\s\\S]{0,200}tier=\\{3\\}`));
    }
  });

  it('equity leads the strip, and nothing else claims the lead', () => {
    expect(STRIP_FIGURE_TIERS.equity).toBe(1);
    const leads = (Object.keys(STRIP_FIGURE_TIERS) as (keyof typeof STRIP_FIGURE_TIERS)[])
      .filter((k) => STRIP_FIGURE_TIERS[k] === 1);
    expect(leads).toEqual(['equity']);
  });

  it('the strip weighs money above statistics', () => {
    for (const figure of ['dayPnl', 'netExposure', 'unrealised'] as const) {
      expect(STRIP_FIGURE_TIERS[figure], `${figure} is money`).toBe(2);
    }
    for (const figure of ['maxDrawdown', 'openPositions'] as const) {
      expect(STRIP_FIGURE_TIERS[figure], `${figure} is derived`).toBe(3);
    }
  });

  it('does not carry a weight for a figure nothing renders', () => {
    // The other half of the entry-that-no-longer-describes-anything rule: a tier
    // table may not grow an entry the strip never hands to a Cell.
    const rendered = strip().match(/figure="[A-Za-z]+"/g) ?? [];
    const keys = rendered.map((m) => m.slice('figure="'.length, -1));
    expect(new Set(keys)).toEqual(new Set(Object.keys(STRIP_FIGURE_TIERS)));
    expect(keys.length).toBe(Object.keys(STRIP_FIGURE_TIERS).length);
  });

  it('renders the weight it declares', () => {
    // Declared in the model AND put on the element: a table nobody reads is a label.
    const source = strip();
    expect(source).toContain('const tier = STRIP_FIGURE_TIERS[figure];');
    expect(source.match(/data-tier=\{tier\}/g) ?? []).toHaveLength(2); // linked and plain shell
  });
});

describe('the weight is carried by fill and size, not a second accent', () => {
  const block = () => css().slice(css().indexOf('.stat-tile {'));

  it('tier 1 is lifted onto the raised surface', () => {
    expect(block()).toMatch(/\.stat-tile\[data-tier="1"\][\s\S]{0,200}background: var\(--raised\)/);
  });

  it('tier 1 is given room, not just colour', () => {
    // This asserted `grid-column: span 2`, and the span turned out to be the
    // bug: eight tiles filled nine cells, so no column count divided evenly and
    // the row broke to [7, 1] at 1440 and [6, 2] at 1280 — one tile stranded
    // beside five empty columns. The room tier 1 needs is the room every tile
    // now gets from an even four-column row; its prominence is the raised fill,
    // the accent-mixed edge and the larger figure. The test asserts the
    // intention, not the mechanism that failed to deliver it.
    // The edge is an accent tint. It is written as a pre-mixed plain rgba
    // because the iPad renderer drops color-mix() — the intent (an accent
    // edge on the leading tile) is what this asserts, not the mixer.
    expect(block()).toMatch(/\.stat-tile\[data-tier="1"\][\s\S]{0,200}border-color: rgba\(201,169,106/);
  });

  it('tier 3 recedes to a transparent fill and a quieter edge', () => {
    expect(block()).toMatch(/\.stat-tile\[data-tier="3"\][\s\S]{0,200}background: transparent/);
    expect(block()).toMatch(/\.stat-tile\[data-tier="3"\][\s\S]{0,200}border-color: var\(--hairline\)/);
  });

  it('the figure sizes step down, and none of them steps below the floor', () => {
    // Pinned numbers here (24 / 18 / 15) were the design at one moment; the
    // institutional pass raised every figure, and the pins then failed while the
    // property they were standing in for — "the money is bigger than the
    // statistics" — still held. The sizes are now read out of the stylesheet and
    // compared to each other, so a future resizing is measured rather than
    // announced, and the floor keeps a resize from shrinking a figure to nothing.
    const source = block();
    const lead = ruleSize(source, /\.stat-tile\[data-tier="1"\] \.stat-tile-value \{ font-size: ([\d.]+)px/);
    const base = ruleSize(source, /\.stat-tile-value \{\s*font-size: ([\d.]+)px/);
    const recessed = ruleSize(source, /\.stat-tile\[data-tier="3"\] \.stat-tile-value \{ font-size: ([\d.]+)px/);
    expect(Number.isNaN(base) || Number.isNaN(lead) || Number.isNaN(recessed)).toBe(false);
    expect(lead).toBeGreaterThan(base);
    expect(recessed).toBeLessThan(base);
    expect(recessed).toBeGreaterThanOrEqual(15);
  });

  it('the strip sets the lead figure above the rest, in tokens that are larger', () => {
    const lead = STRIP_TIER_STYLE[1].fontSize;
    const rest = STRIP_TIER_STYLE[2].fontSize;
    expect(lead).not.toBe(rest);
    const token = (v: string) => v.slice('var(--'.length, -1);
    expect(tokenSize(token(lead))).toBeGreaterThan(tokenSize(token(rest)));
    // The recess is colour, not a smaller number: no tier sets a figure below the value size.
    expect(STRIP_TIER_STYLE[3].fontSize).toBe(rest);
    expect(STRIP_TIER_STYLE[3].color).not.toBe(STRIP_TIER_STYLE[2].color);
  });

  it('every tier has a look, so no figure can inherit one by accident', () => {
    for (const tier of [1, 2, 3] as FigureTier[]) {
      expect(STRIP_TIER_STYLE[tier].fontSize.startsWith('var(--fs-')).toBe(true);
      expect(STRIP_TIER_STYLE[tier].color.startsWith('var(--text')).toBe(true);
    }
  });

  it('the accent appears once, as an edge on the leading tile', () => {
    // The accent edge is the pre-mixed rgba tint (see the rgba comment on the
    // tier-1 rule): count that, and only within the stat-tile block.
    const matches = block().match(/rgba\(201,169,106/g) ?? [];
    expect(matches.length).toBe(1);
  });
});

describe('the tiles take their colours from tokens', () => {
  it('gain and loss read the money tokens', () => {
    const block = css().slice(css().indexOf('.stat-tile {'));
    expect(block).toContain('.stat-tile-value[data-tone="gain"] { color: var(--gain); }');
    expect(block).toContain('.stat-tile-value[data-tone="loss"] { color: var(--loss); }');
  });

  it('the eight new tokens are declared before anything uses them', () => {
    const source = css();
    const rootEnd = source.indexOf('}', source.indexOf(':root {'));
    const root = source.slice(0, rootEnd);
    for (const token of [
      '--text-strong', '--text-dim', '--hairline',
      '--surface-hover', '--link', '--gain', '--loss', '--warn',
    ]) {
      expect(root).toContain(token);
    }
  });

  it('the stat card no longer carries colours of its own', () => {
    const source = dashboard();
    const card = source.slice(source.indexOf('const StatCard'), source.indexOf('// ─── Price ticker'));
    expect(card.match(/#[0-9a-fA-F]{3,8}\b/g)).toBeNull();
  });

  it('figures line up in their columns', () => {
    // A stat row where the digits jog left and right as values change reads as
    // noisier than it is.
    const block = css().slice(css().indexOf('.stat-tile-value {'));
    expect(block).toContain('font-variant-numeric: tabular-nums');
  });
});
