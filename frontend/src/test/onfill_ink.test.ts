/**
 * An on-fill ink comes from the theme, and the pair is legible in every palette.
 *
 * F-114: the fills were tokenised long ago — `bg-green-600` reads
 * `rgb(var(--gain-rgb) / <alpha-value>)` (F-108/F-43) — but the INK on top of
 * them was not. Nine controls pair a literal `text-white` with a token fill:
 *
 *     'px-5 py-2.5 bg-green-600 hover:bg-green-500 text-white rounded-lg …'
 *
 * In the light theme that is fine by accident (`--gain #147745` is dark, white
 * on it is 5.0:1). In the dark theme the same class paints `--gain #2fbf71`,
 * a bright green, and white on it measures 2.38:1 — live on `/wallet`, found by
 * the first dark-theme rendered pass. A literal ink cannot follow a fill that
 * changes with the theme; the platform already declares the pair it wants
 * (`--on-gain`, `--on-danger`, `--on-warn`, `--accent-ink`, per theme and per
 * surface).
 *
 * Two assertions, because either alone is satisfiable by the wrong tree:
 *
 *   1. no source site pairs a literal white/black ink with a token fill, and
 *   2. every declared on-ink actually clears the floor on the fill it names,
 *      in the base palette, the light palette and the `[data-surface="ai"]`
 *      subtree.
 *
 * The second is the one that catches a retune: a fill can move without anyone
 * touching the ink that sits on it, and specificity is what decides which fill
 * a scoped subtree actually resolves (`html[data-theme="light"]` outranks
 * `[data-surface="ai"]`, so a scope that declares the ink but not the fill
 * keeps dark-palette inks over light-palette fills — measured 1.9:1).
 *
 * Limits, stated: the source scan pairs a fill and an ink written in the same
 * class string or the same style object. An ink on a *parent* fill is out of
 * reach and belongs to the rendered pass. Gradients are not resolved.
 */

import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve, join } from 'node:path';

const SRC = resolve(__dirname, '..');
const CSS = readFileSync(resolve(SRC, 'index.css'), 'utf8');

function sourceFiles(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      if (entry === 'test' || entry === 'node_modules') continue;
      sourceFiles(full, out);
    } else if (/\.tsx?$/.test(entry)) out.push(full);
  }
  return out;
}

/** Stock Tailwind hue steps the config re-aims at a role token, 300–700. */
const HUE_STEP: Record<string, string> = {
  green: '--on-gain', emerald: '--on-gain', teal: '--on-gain', lime: '--on-gain',
  red: '--on-danger', rose: '--on-danger', pink: '--on-danger',
  amber: '--on-warn', yellow: '--on-warn', orange: '--on-warn',
  blue: '--accent-ink', sky: '--accent-ink', cyan: '--accent-ink', indigo: '--accent-ink',
  violet: '--accent-ink', purple: '--accent-ink', fuchsia: '--accent-ink',
};

/** Fills written as `bg-[var(--token)]` -> the on-ink that token needs. */
const VAR_FILL: Record<string, string> = {
  '--gain': '--on-gain', '--ok': '--on-gain', '--bull': '--on-gain',
  '--loss': '--on-danger', '--failed': '--on-danger', '--bear': '--on-danger',
  '--warn': '--on-warn', '--degraded': '--on-warn',
  '--link': '--accent-ink', '--info': '--accent-ink',
  '--accent': '--accent-ink', '--ai-model': '--accent-ink',
};

const LITERAL_INK = /\btext-(?:white|black)\b/;

/** Strings in one source line — single, double and template quoted. */
function stringsIn(line: string): string[] {
  const out: string[] = [];
  const re = /'([^'\n]*)'|"([^"\n]*)"|`([^`\n]*)`/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(line))) out.push(m[1] ?? m[2] ?? m[3] ?? '');
  return out;
}

function fillOnInk(line: string): string[] {
  const found = new Set<string>();
  for (const s of stringsIn(line)) {
    if (!LITERAL_INK.test(s)) continue;
    const step = s.match(/\bbg-([a-z]+)-(?:300|400|500|600|700)\b/);
    const stepHue = step ? HUE_STEP[step[1] ?? ''] : undefined;
    if (stepHue) found.add(stepHue);
    const varFill = s.match(/\bbg-\[var\((--[a-z-]+)\)\]/);
    const varInk = varFill ? VAR_FILL[varFill[1] ?? ''] : undefined;
    if (varInk) found.add(varInk);
  }
  // the style-object form: { background: 'var(--gain)', color: '#fff' }
  const styleInk = /\b(?:color|ink|fg)\s*:\s*['"](?:#fff(?:fff)?|white|#000(?:000)?|black)['"]/i.test(line);
  const styleFill = line.match(/\b(?:background|backgroundColor|bg|fill)\s*:\s*['"]var\((--[a-z-]+)\)['"]/);
  const styleInkTok = styleFill && styleInk ? VAR_FILL[styleFill[1] ?? ''] : undefined;
  if (styleInkTok) found.add(styleInkTok);
  return [...found];
}

// ── palette parsing, the same one-hop scope read the other colour gates use ──

function hexValues(text: string): Map<string, string> {
  const map = new Map<string, string>();
  for (const m of text.matchAll(/(--[a-z-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\s*;/g)) {
    const key = m[1];
    const val = m[2];
    if (key && val) map.set(key, val);
  }
  return map;
}
function block(selector: RegExp): string {
  const body = selection(selector)?.[1];
  return typeof body === 'string' ? body : '';
}
function selection(re: RegExp): RegExpMatchArray | null {
  let m: RegExpExecArray | null;
  const rx = new RegExp(re.source, 'g');
  while ((m = rx.exec(CSS))) {
    const open = CSS.indexOf('{', m.index);
    const close = CSS.indexOf('\n}', open);
    const sel = m[0];
    if (sel && open > -1 && close > open) return [sel, CSS.slice(open + 1, close)];
  }
  return null;
}
function luminance(hex: string): number {
  const h = hex.replace('#', '');
  const full = h.length === 3 ? h.split('').map((c) => c + c).join('') : h.slice(0, 6);
  const chan = [0, 2, 4].map((i) => {
    const v = parseInt(full.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * chan[0] + 0.7152 * chan[1] + 0.0722 * chan[2];
}
function ratio(a: string, b: string): number {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

const BASE = hexValues(block(/^:root\s*\{/m));
const LIGHT = hexValues(block(/^html\[data-theme=['"]light['"]\]\s*\{/m));
const AI = hexValues(block(/^\[data-surface=['"]ai['"]\]\s*\{/m));

describe('on-fill inks', () => {
  it('no source site pairs a literal white/black ink with a token fill', () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(SRC)) {
      const lines = readFileSync(file, 'utf8').split('\n');
      lines.forEach((line, i) => {
        const fills = fillOnInk(line);
        if (fills.length) offenders.push(`${file.replace(SRC + '/', '')}:${i + 1} -> ${fills.join(', ')}`);
      });
    }
    expect(offenders.join('\n')).toBe('');
  });

  it('each on-ink clears 4.5:1 on the fill it names, in every palette', () => {
    const pairs: Array<[string, string]> = [
      ['--on-gain', '--gain'], ['--on-danger', '--loss'], ['--on-warn', '--warn'],
      ['--accent-ink', '--link'], ['--accent-ink', '--accent'],
    ];
    const report: string[] = [];
    for (const [inkTok, fillTok] of pairs) {
      // base palette
      const bInk = BASE.get(inkTok) ?? AI.get(inkTok);
      const bFill = BASE.get(fillTok);
      if (bInk && bFill) {
        const r = ratio(bInk, bFill);
        if (r < 4.5) report.push(`dark ${inkTok} on ${fillTok} = ${r.toFixed(2)}`);
      }
      // light palette (it overrides the base; AI-only tokens keep their value)
      const lInk = LIGHT.get(inkTok) ?? bInk;
      const lFill = LIGHT.get(fillTok) ?? bFill;
      if (lInk && lFill) {
        const r = ratio(lInk, lFill);
        if (r < 4.5) report.push(`light ${inkTok} on ${fillTok} = ${r.toFixed(2)}`);
      }
      // the AI subtree: its own declaration wins over the base, but a light-theme
      // declaration on html outranks it — so both sides must be declared here.
      const aInk = AI.get(inkTok) ?? lInk;
      const aFill = AI.get(fillTok) ?? lFill;
      if (aInk && aFill) {
        const r = ratio(aInk, aFill);
        if (r < 4.5) report.push(`ai ${inkTok} on ${fillTok} = ${r.toFixed(2)}`);
      }
    }
    expect(report.join('\n')).toBe('');
  });

  it('a surface that declares a fill declares the on-ink that sits on it, and vice versa', () => {
    const pairs: Array<[string, string]> = [
      ['--gain', '--on-gain'], ['--loss', '--on-danger'], ['--warn', '--on-warn'],
      ['--link', '--accent-ink'], ['--accent', '--accent-ink'],
    ];
    const missing: string[] = [];
    for (const [fill, ink] of pairs) {
      if (AI.has(fill) && !AI.has(ink)) missing.push(`[data-surface="ai"] declares ${fill} without ${ink}`);
      if (AI.has(ink) && !AI.has(fill)) missing.push(`[data-surface="ai"] declares ${ink} without ${fill}`);
    }
    expect(missing.join('\n')).toBe('');
  });
});
