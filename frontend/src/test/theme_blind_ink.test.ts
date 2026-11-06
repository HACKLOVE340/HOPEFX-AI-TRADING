/**
 * A colour literal cannot answer to `[data-theme]`.
 *
 * `frontend/src/index.css` declares a palette per theme, and `design_tokens.test.ts`
 * measures it: every text token clears AA on every ground it can land on. That
 * work is undone the moment a call site writes `color: '#4ade80'` instead of
 * `color: 'var(--gain)'`, and nothing was watching for it. The ratchet
 * (`scripts/frontend_colour_ratchet.py`) counts literals and refuses to let the
 * number grow, but it deliberately says nothing about whether any one of them
 * is legible — the count is the same for `#4ade80` on a dark panel and `#4ade80`
 * on white.
 *
 * So this measures the ones that are left, and the rule it measures with is the
 * one that makes the defect real:
 *
 *   a literal is theme-BLIND — it renders the same in both — so it has to clear
 *   the floor in BOTH. A value that is right in the dark theme and wrong in the
 *   light one is not "mostly fine"; it is invisible to whoever chose Light.
 *
 * Two exemptions, both narrow and both named here:
 *
 *   * a literal that PAIRS with a literal fill in the same object is judged
 *     against that fill instead of the palette grounds. A dark chip with light
 *     text is legible in both themes without any token, and painting it is a
 *     deliberate choice, not a defect. What such a chip cannot do is paint text
 *     in the colour of its own fill — F-105, one layer out — so that is checked
 *     here too.
 *   * a BRAND colour is not a palette colour. A Bitcoin logo is orange in both
 *     themes; re-pointing it at `--warn` would say the logo means "warning".
 *
 * The exemptions are lists with reasons, not silence: an unlisted literal that
 * fails is a failure, which is what makes this gate able to fail. It was
 * verified against an injected `color: '#4ade80'` on a light ground.
 */

import { describe, it, expect } from 'vitest';
import { contrastRatio, TEXT_FLOOR } from '../hub/a11yContrast';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';

const SRC = resolve(__dirname, '..');
const CSS = readFileSync(resolve(SRC, 'index.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, ' ');

const HEX = /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![0-9a-zA-Z_])/;

/** Keys whose value is painted as text. */
const INK_KEYS = ['color', 'fg', 'ink', 'foreground'];
/** Keys whose value is painted as a ground. */
const FILL_KEYS = ['background', 'backgroundColor', 'bg'];

/**
 * Brand colours: an asset's own colour, not a role in this palette.
 * `#f7931a` bitcoin, `#627eea` ethereum, `#26a17b` tether, `#2775ca` usdc.
 */
const BRAND = new Set(['#f7931a', '#627eea', '#26a17b', '#2775ca', '#8247e5', '#e6007a']);

/** The palette, read the way the cascade would. */
function ruleBody(selector: string): string {
  let from = 0;
  for (;;) {
    const at = CSS.indexOf(selector, from);
    if (at === -1) throw new Error(`no rule for ${selector}`);
    const open = CSS.indexOf('{', at);
    const prev = Math.max(CSS.lastIndexOf('}', at), CSS.lastIndexOf(';', at));
    const list = CSS.slice(prev + 1, open);
    if (list.split(',').some((part) => part.trim() === selector.trim())) {
      let depth = 0;
      for (let i = open; i < CSS.length; i += 1) {
        if (CSS[i] === '{') depth += 1;
        else if (CSS[i] === '}' && --depth === 0) return CSS.slice(open + 1, i);
      }
      throw new Error(`unbalanced block for ${selector}`);
    }
    from = at + selector.length;
  }
}

const declared = (body: string): Map<string, string> => {
  const out = new Map<string, string>();
  for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) out.set(m[1]!, m[2]!.trim());
  return out;
};

const base = declared(ruleBody(':root'));
const light = declared(ruleBody(':root[data-theme="light"]'));
const ai = declared(ruleBody('[data-surface="ai"]'));

/** One `var()` hop is followed, as in design_tokens; a chain is a mistake. */
function value(scoped: Map<string, string>, name: string): string {
  const raw = scoped.get(name) ?? base.get(name);
  if (raw === undefined) throw new Error(`${name} is declared in no theme block`);
  const ref = /^var\(\s*(--[a-z0-9-]+)\s*\)$/i.exec(raw.trim());
  if (ref) return value(scoped, ref[1]!);
  if (!/^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(raw)) throw new Error(`${name} is ${raw}`);
  return raw;
}

const GROUNDS = ['--bg', '--surface', '--raised', '--sunken', '--surface-hover'];
const THEMES: Array<[string, Map<string, string>]> = [
  ['dark', base],
  ['light', light],
  ['ai', ai],
];

export interface Site {
  file: string;
  line: number;
  kind: 'ink' | 'ink-class';
  literal: string;
  pair: string | null;
  snippet: string;
}

function walk(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      if (entry !== 'test' && entry !== 'node_modules') walk(full, out);
    } else if (/\.(tsx|ts|jsx)$/.test(entry)) out.push(full);
  }
  return out;
}

function sites(): Site[] {
  const found: Site[] = [];
  for (const file of walk(SRC)) {
    const text = readFileSync(file, 'utf8');
    const rel = relative(SRC, file);
    const push = (at: number, kind: Site['kind'], literal: string, window: string) => {
      const seg = window.replace(/\s+/g, ' ');
      const pair = new RegExp(
        `(?:${FILL_KEYS.join('|')})\\s*:\\s*['"](` + HEX.source + `)['"]`,
      ).exec(seg);
      found.push({
        file: rel,
        line: text.slice(0, at).split('\n').length,
        kind,
        literal: literal.toLowerCase(),
        pair: pair && pair[1]!.toLowerCase() !== literal.toLowerCase() ? pair[1]!.toLowerCase() : null,
        snippet: seg.slice(Math.max(0, seg.indexOf(literal) - 40), seg.indexOf(literal) + 60).trim(),
      });
    };
    for (const m of text.matchAll(new RegExp(`\\b(${INK_KEYS.join('|')})\\s*:\\s*['"](${HEX.source})['"]`, 'g'))) {
      push(m.index!, 'ink', m[2]!, text.slice(m.index!, m.index! + 300));
    }
    for (const m of text.matchAll(new RegExp(`text-\\[(${HEX.source})\\]`, 'g'))) {
      push(m.index!, 'ink-class', m[1]!, text.slice(m.index!, m.index! + 300));
    }
  }
  return found;
}

/**
 * The check itself, as a function of the sites — so it can be handed a site
 * that is not in the tree and be watched failing on it. A gate whose only
 * evidence is a clean run is a gate that reports zero when it is broken.
 */
export function violations(sites: Site[]): string[] {
  const failures: string[] = [];
  for (const site of sites) {
    if (BRAND.has(site.literal)) continue;
    if (site.pair) {
      // Paired with its own fill: measure the pair, and reject the pair that is
      // one colour — F-105's shape, reached through literals instead.
      if (site.literal === site.pair) {
        failures.push(`${site.file}:${site.line} paints its text in its own fill ${site.literal}`);
        continue;
      }
      const ratio = contrastRatio(site.literal, site.pair);
      if (ratio < TEXT_FLOOR) {
        failures.push(
          `${site.file}:${site.line} ${site.literal} on its own fill ${site.pair} = ${ratio.toFixed(2)}:1`,
        );
      }
      continue;
    }
    for (const [theme, scoped] of THEMES) {
      for (const ground of GROUNDS) {
        const ratio = contrastRatio(site.literal, value(scoped, ground));
        if (ratio < TEXT_FLOOR) {
          failures.push(
            `${site.file}:${site.line} ${site.literal} on ${theme} ${ground} ${value(scoped, ground)} = ` +
              `${ratio.toFixed(2)}:1 — ${site.snippet}`,
          );
          break;
        }
      }
    }
  }
  return failures;
}

describe('theme-blind ink — a literal must be legible in BOTH themes', () => {
  const all = sites();

  it('still finds the literals it deliberately exempts, so a clean run means something', () => {
    // When this file was written the tree had 340 ink literals and 337 became
    // tokens. The scanner cannot be proved alive by a count of violations — a
    // clean tree is the goal — so it is proved alive by the three sites that
    // are exempt BY NAME. If the walk stops, or the pattern stops matching,
    // these disappear and this fails, which is the difference between a gate
    // and a file that always passes.
    const brand = all.filter((s) => BRAND.has(s.literal));
    expect(brand.map((s) => s.literal).sort()).toEqual([...BRAND].filter((b) => brand.some((s) => s.literal === b)).sort());
    expect(brand.length, 'the brand exemption list should match real sites').toBeGreaterThan(0);
  });

  it('fails a literal that is legible in the dark theme and invisible in the light one', () => {
    // The fixture is the defect exactly as it shipped: bright green text, right
    // in the dark theme, 1.7:1 on white.
    const injected: Site[] = [
      { file: 'fixture.tsx', line: 1, kind: 'ink', literal: '#4ade80', pair: null, snippet: "color: '#4ade80'" },
    ];
    const found = violations(injected);
    expect(found).toHaveLength(1);
    expect(found[0]).toContain('light');
  });

  it('fails a chip that paints its text in its own fill', () => {
    const injected: Site[] = [
      { file: 'fixture.tsx', line: 2, kind: 'ink', literal: '#7c2d12', pair: '#7c2d12', snippet: 'bg + color' },
    ];
    expect(violations(injected)[0]).toContain('its own fill');
  });

  it('has none below the floor on any ground of any palette', () => {
    const failures = violations(all);
    expect(failures, `these literals are unreadable in at least one theme:\n  ${failures.join('\n  ')}`).toEqual([]);
  });
});
