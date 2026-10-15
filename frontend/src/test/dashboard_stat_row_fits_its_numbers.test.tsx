/**
 * The standing figures must fit and must not strand one statistic on a row.
 *
 * The first repair divided eight identical tiles into four columns. The command
 * strip then took three figures, leaving five standing tiles: the same four-column
 * layout produced [4, 1]. The old `8 % columnCount` assertion passed because it still
 * tested a design nobody rendered. The row now groups its two money figures and
 * three derived statistics, instead of packing by a stale total.
 *
 * jsdom cannot measure clipping. These assertions hold the layout contract; the
 * live browser instrument records the actual row groups and value bounds.
 */
import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

const CSS = fs.readFileSync(path.resolve(__dirname, '../index.css'), 'utf8');
const DASHBOARD = fs.readFileSync(path.resolve(__dirname, '../pages/Dashboard.tsx'), 'utf8');

function block(selector: string): string {
  const at = CSS.indexOf(selector + ' {');
  if (at < 0) return '';
  return CSS.slice(at, CSS.indexOf('}', at));
}

describe('the standing figures are laid out by meaning, not a stale count', () => {
  it('uses declared container-sized columns, never an auto-fill guess', () => {
    expect(block('.stat-row')).toMatch(/grid-template-columns:\s*repeat\(\s*\d+/);
    expect(block('.stat-row')).not.toMatch(/auto-fill|auto-fit/);
    expect(CSS).toContain('@container (min-width: 720px)');
  });

  it('gives the two money figures one row and the three statistics another', () => {
    const row = DASHBOARD.slice(DASHBOARD.indexOf('<div className="stat-row">'), DASHBOARD.indexOf('Live Equity Curve'));
    expect(row.match(/tier=\{2\}/g)).toHaveLength(2);
    expect(row.match(/tier=\{3\}/g)).toHaveLength(3);
    expect(CSS).toMatch(/@container \(min-width: 720px\)[\s\S]{0,150}\.stat-row \{ grid-template-columns: repeat\(6,/);
    expect(CSS).toMatch(/\.stat-row > \.stat-tile\[data-tier="2"\] \{ grid-column: span 3;/);
    expect(CSS).toMatch(/\.stat-row > \.stat-tile\[data-tier="3"\] \{ grid-column: span 2;/);
  });

  it('does not bring back the lead tile span that broke the original packing', () => {
    expect(block('.stat-tile[data-tier="1"]')).not.toMatch(/grid-column/);
  });
});
