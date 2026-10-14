// HOPEFX-AI-TRADING
// Copyright (c) 2025-2026
// Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
/**
 * F-103: no raw colour in a DOM style, outside a named pin.
 *
 * ## The class this guards
 *
 * `tailwind.config.ts` maps the neutral ramp and hues 300–700 to per-theme `-rgb`
 * tokens (F-43/F-108), so a **class** such as `bg-slate-800 text-slate-400` follows the
 * theme. Treating those as defects produced 200+ false offenders once already — they
 * are not this gate's business. The defect is a **raw colour in a style object or an
 * imperative `style.x` write**: a hex chosen for the dark theme and then used in both.
 * On the light ground those paint dark boxes (`#1e293b` under `var(--text)` measured
 * 1.1:1 in the register) and a hover handler that writes `style.borderColor = '#334155'`
 * flashes a dark border onto a white card.
 *
 * ## One sweep, one map
 *
 * `audit-2026-10/codemod_dark_grounds.py` applies the conversion; it also exports
 * `audit-2026-10/dark_grounds_map.json`, and this test reads that file. A hardcoded
 * second copy of the map would drift, and the drift would be invisible — the gate would
 * keep passing while the codemod learned new literals.
 *
 * ## Pins are decisions, and decisions expire
 *
 * Each pin names a file, a marker and a reason: canvas renderers that cannot read
 * `var()`, the theme switcher whose hexes *are* the token values, the Okabe-Ito
 * colour-blind palette, Leaflet chrome over an always-dark basemap, deliberately dark
 * command-centre panels, and `rgba(0,0,0,a)` scrims. A pin whose marker has gone fails
 * here: a stale pin is where the defect comes back un-noticed.
 *
 * ## Can it fail?
 *
 * The probes at the bottom run the same scanner over synthetic sources: a raw hex in a
 * style value must be reported, the same text inside a line-leading comment must not
 * (the register itself quotes these literals), and a pinned line must not.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

// vitest runs with cwd = frontend/; the map and the sources live one level up
const REPO = process.cwd().replace(/[\\/]frontend$/, '');
const SRC = join(REPO, 'frontend/src');

interface Pin {
  path: string;
  marker: string;
  reason: string;
}

const map = JSON.parse(readFileSync(join(REPO, 'audit-2026-10/dark_grounds_map.json'), 'utf8')) as {
  exact: string[];
  role_rgba_map: Record<string, string>;
  pins: Pin[];
};

/** Blank line-leading `//` comments and `/* … *\/` blocks, preserving offsets. */
function stripProse(text: string): string {
  const withoutBlocks = text.replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '));
  return withoutBlocks.replace(/^([ \t]*)\/\/[^\n]*/gm, (m) => ' '.repeat(m.length));
}

const RGBA = /rgba\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*([0-9.]+)\s*\)/g;

export function sweep(sources: Record<string, string>, pins: Pin[]): string[] {
  const offenders: string[] = [];
  for (const [path, raw] of Object.entries(sources)) {
    // A pin names a FILE: a canvas renderer cannot read var() anywhere inside it, and a
    // line-level filter silently missed the neighbours of a marked line. The marker is
    // still checked by the test below, so a pin that stops describing the file fails.
    if (pins.some((p) => p.path === path)) continue;
    const text = stripProse(raw);
    text.split('\n').forEach((line, i) => {
      for (const literal of map.exact) {
        const bare = literal.replace(/^'|'$/g, '');
        const before = line.split(literal)[0] ?? '';
        if (line.includes(literal) && !before.slice(-14).includes('var(--')) {
          offenders.push(`${path}:${i + 1} raw dark-ground literal ${bare}`);
        }
      }
      for (const match of line.matchAll(RGBA)) {
        const key = `${match[1]},${match[2]},${match[3]}`;
        if (map.role_rgba_map[key]) {
          offenders.push(`${path}:${i + 1} fixed-role ${match[0]} — use rgb(var(--${map.role_rgba_map[key]}-rgb) / a)`);
        }
      }
    });
  }
  return offenders;
}

function sourcesUnder(dir: string, out: Record<string, string> = {}): Record<string, string> {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      if (entry === 'test' || entry === 'node_modules') continue;
      sourcesUnder(full, out);
    } else if (/\.tsx?$/.test(entry) && !entry.endsWith('.test.ts') && !entry.endsWith('.test.tsx') && !entry.endsWith('.d.ts')) {
      out[relative(REPO, full).split('\\').join('/')] = readFileSync(full, 'utf8');
    }
  }
  return out;
}

describe('F-103: raw colour in a DOM style', () => {
  it('finds none outside the named pins', () => {
    expect(sweep(sourcesUnder(SRC), map.pins)).toEqual([]);
  });

  it('every pin still describes a site that exists', () => {
    const stale = map.pins
      .filter((pin) => !readFileSync(join(REPO, pin.path), 'utf8').includes(pin.marker))
      .map((pin) => `${pin.path} no longer contains ${pin.marker} (${pin.reason})`);
    expect(stale).toEqual([]);
  });

  it('reports a raw dark ground in a style value', () => {
    const bad = { 'synthetic/Bad.tsx': "const s = { background: '#1e293b', color: 'var(--text)' };\n" };
    expect(sweep(bad, [])).toHaveLength(1);
  });

  it('reports a fixed-role rgba that has a token twin', () => {
    const bad = { 'synthetic/Bad.tsx': "border: '1px solid rgba(248,113,113,0.3)',\n" };
    expect(sweep(bad, [])).toHaveLength(1);
  });

  it('ignores the same text in a line-leading comment', () => {
    const prose = { 'synthetic/Pin.tsx': "      // the old value was '#1e293b' and it measured 1.1:1\n" };
    expect(sweep(prose, [])).toEqual([]);
  });

  it('ignores a pinned file, and does not let the pin leak into another file', () => {
    const pinned = { 'synthetic/Chart.tsx': "vertLines: { color: isDark ? '#1e293b' : '#e2e8f0' },\n" };
    const pins: Pin[] = [{ path: 'synthetic/Chart.tsx', marker: '#1e293b', reason: 'canvas' }];
    expect(sweep(pinned, pins)).toEqual([]);
    // the same literal next door is still a defect: a pin is a file, not a colour
    const neighbour = { 'synthetic/Card.tsx': "const s = { background: '#1e293b' };\n" };
    expect(sweep(neighbour, pins)).toHaveLength(1);
  });
});
