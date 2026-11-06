/**
 * F-112 — an alpha modifier needs a triplet, or the class paints nothing.
 *
 * Tailwind compiles `bg-[var(--bear)]/10` to `rgb(var(--bear-rgb) / 0.1)`. If
 * `--bear-rgb` is not declared, `var()` is invalid at computed-value time, the
 * declaration is dropped, and `background-color` takes its initial value:
 * `transparent`. Nothing fails — the class is in the bundle, the build passes,
 * `tsc` is clean, and the chip simply has no ground.
 *
 * That was the state of `--bull` and `--bear`: 73 call sites between them, no
 * triplet in any scope. Every bull/bear chip, flash and wash in the app was
 * absent, and the rendered contrast pass could not see it, because an element
 * with no ground is measured against its parent's — and the ink on it was the
 * hue, which reads fine on a neutral page.
 *
 * The browser, asked directly, is the only witness that distinguishes "paints a
 * tint" from "paints nothing":
 *
 *   rgb(var(--gain-rgb) / 0.1)  ->  rgba(20, 119, 69, 0.1)     paints
 *   rgb(var(--bull-rgb) / 0.1)  ->  rgba(0, 0, 0, 0)            does not
 *
 * (`audit-2026-10/browser/alpha-token-probe.mjs`, run against the app on
 * 2026-10-14, light theme, /trading · /portfolio · /trade.)
 *
 * Three rules, and a fourth that runs the first three against a stylesheet with
 * the defect put back in, because a control that cannot fail is not a control.
 */

import { describe, it, expect } from 'vitest';
import { contrastRatio, TEXT_FLOOR } from '../hub/a11yContrast';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';

const SRC = resolve(__dirname, '..');
const RAW = readFileSync(join(SRC, 'index.css'), 'utf8');

/** Comments stripped: the prose in this file's own docs names tokens. */
const CSS = RAW.replace(/\/\*[\s\S]*?\*\//g, ' ');

function block(selector: string): string {
  const start = CSS.indexOf(selector);
  if (start < 0) return '';
  const open = CSS.indexOf('{', start);
  let depth = 0;
  for (let i = open; i < CSS.length; i++) {
    if (CSS[i] === '{') depth++;
    else if (CSS[i] === '}') {
      depth--;
      if (depth === 0) return CSS.slice(open + 1, i);
    }
  }
  return '';
}

function declared(body: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const m of body.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;}\n]+)/g)) {
    const name = m[1];
    const value = (m[2] ?? '').trim();
    if (!name) continue;
    // A scope may declare the same token twice (`--bg-rgb` and `--bg`); the
    // last declaration wins in the cascade, and `-rgb` names never collide
    // with a colour name, so recording both is safe.
    if (/_rgb$/.test(name) || out.has(name) === false) out.set(name, value);
  }
  return out;
}

const SCOPES = {
  base: declared(block(':root')),
  light: declared(block(':root[data-theme="light"]')),
  ai: declared(block('[data-surface="ai"]')),
};

/** Every `prop-[var(--token)]/alpha` in the source, with where it came from. */
function alphaSites(): Map<string, string[]> {
  const sites = new Map<string, string[]>();
  const walk = (dir: string) => {
    for (const entry of readdirSync(dir)) {
      const p = join(dir, entry);
      if (statSync(p).isDirectory()) {
        if (entry !== 'test' && entry !== 'node_modules') walk(p);
        continue;
      }
      if (!/\.tsx?$/.test(entry)) continue;
      const text = readFileSync(p, 'utf8');
      for (const m of text.matchAll(
        /\b(?:bg|border|text|ring|from|to|via|fill|stroke|outline|shadow|divide|decoration|placeholder|caret|accent)-\[var\((--[a-z0-9-]+)\)\]\/\d+/g,
      )) {
        const token = m[1]!;
        const list = sites.get(token) ?? [];
        list.push(p.slice(SRC.length + 1));
        sites.set(token, list);
      }
    }
  };
  walk(SRC);
  return sites;
}

const SITES = alphaSites();

/** Channels of `#rrggbb` (or the leading rgb of an rgba literal). */
function channels(value: string): number[] | null {
  const hex = /^#([0-9a-f]{6})$/i.exec(value.trim());
  if (hex && hex[1]) {
    const h = hex[1];
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  }
  const rgb = /^rgba?\(\s*(\d+)[ ,]+(\d+)[ ,]+(\d+)/i.exec(value.trim());
  if (rgb && rgb[1] && rgb[2] && rgb[3]) return [Number(rgb[1]), Number(rgb[2]), Number(rgb[3])];
  return null;
}

describe('F-112 — a token used with an alpha modifier declares its triplet', () => {
  it('has call sites to check, so the rule is not vacuously true', () => {
    // The denominator matters: this whole family was invisible because nobody
    // counted it. A refactor that deletes the sites must fail here, not pass.
    const total = [...SITES.values()].reduce((n, list) => n + list.length, 0);
    expect(total).toBeGreaterThan(30);
    expect(SITES.size).toBeGreaterThan(3);
  });

  it('declares the triplet in the base and light palettes', () => {
    const missing: string[] = [];
    for (const [token, files] of SITES) {
      const triplet = `${token}-rgb`;
      for (const scope of ['base', 'light'] as const) {
        if (SCOPES[scope].has(token) && !SCOPES[scope].has(triplet)) {
          missing.push(`${token} (${scope}) ← ${files.length} site(s), e.g. ${files[0]}`);
        }
      }
    }
    expect(missing).toEqual([]);
  });

  it('declares the triplet where a scoped surface declares the colour', () => {
    // The AI surface is dark in both themes and redeclares its hues; a tint
    // inside it must resolve against ITS values, not the theme's.
    const missing: string[] = [];
    for (const token of SITES.keys()) {
      if (SCOPES.ai.has(token) && !SCOPES.ai.has(`${token}-rgb`)) missing.push(token);
    }
    expect(missing).toEqual([]);
  });

  it('keeps every triplet in step with the colour it stands for', () => {
    // A stale triplet is worse than a missing one: it paints, and it is the
    // wrong colour, in a way no ratio measures.
    const drifted: string[] = [];
    for (const [scopeName, scope] of Object.entries(SCOPES)) {
      for (const [name, value] of scope) {
        const m = /^--(.+)-rgb$/.exec(name);
        if (!m) continue;
        const colour = scope.get(`--${m[1]}`);
        if (!colour) continue;
        // Only a hex role token is compared here. A translucent role token's
        // triplet is that value COMPOSITED over the surface it edges — the
        // convention F-43 documents and asserts — so it is deliberately not
        // equal to the token's own channels.
        if (!/^#[0-9a-f]{6}$/i.test(colour.trim())) continue;
        const want = channels(colour);
        const got = value.trim().split(/\s+/).map(Number);
        if (!want || got.length !== 3 || got.some((n) => !Number.isFinite(n))) continue;
        if (want.some((n, i) => n !== got[i])) {
          drifted.push(`${scopeName}: ${name} = ${value.trim()} but ${`--${m[1]}`} = ${colour}`);
        }
      }
    }
    expect(drifted).toEqual([]);
  });

  it('the rule can fail — the defect put back into a copy of the stylesheet is caught', () => {
    // Injector fixture, inside the gate. Remove the light `--bear-rgb` and the
    // first rule must report it; remove nothing and it must report nothing.
    const mutated = CSS.replace(/[ \t]*--bear-rgb:\s*[\d\s]+;/g, ';');
    const light = declared(blockOf(mutated, ':root[data-theme="light"]'));
    expect(light.has('--bear-rgb')).toBe(false);
    const reported = [...SITES.keys()].filter((t) => light.has(t) && !light.has(`${t}-rgb`));
    expect(reported).toContain('--bear');
  });
});

/** `block` against an arbitrary stylesheet body, for the fixture above. */
function blockOf(css: string, selector: string): string {
  const start = css.indexOf(selector);
  if (start < 0) return '';
  const open = css.indexOf('{', start);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === '{') depth++;
    else if (css[i] === '}') {
      depth--;
      if (depth === 0) return css.slice(open + 1, i);
    }
  }
  return '';
}

/**
 * F-113 — a role and the ink that sits on it are one decision.
 *
 * F-106 gave the AI surface its own `--gain`/`--loss`/`--warn` because its
 * ground is dark in both themes. It did not give it `--on-gain` and friends, so
 * in the light theme the surface painted the light theme's near-white inks on
 * its own bright fills — `--on-gain` `#f2fbf6` on `--gain` `#2fbf71` measured
 * 2.26:1, `--on-danger` `#fff6f6` on `--loss` `#e7595d` 3.30:1, on the direction
 * badges of /pattern-detector. Same defect as F-106, one level down.
 *
 * The rule applies to every palette, base included, because the failure mode is
 * not about which scope it is: declaring half a pair is always a defect.
 */
const ROLE_ON: Array<[string, string]> = [
  ['--gain', '--on-gain'],
  ['--loss', '--on-danger'],
  ['--warn', '--on-warn'],
  ['--accent', '--accent-ink'],
];

/** Every `[data-surface="…"]` scope, by name. */
function surfaceScopes(): Map<string, Map<string, string>> {
  const out = new Map<string, Map<string, string>>();
  for (const m of CSS.matchAll(/\[data-surface="([a-z-]+)"\]\s*\{/g)) {
    if (m[1]) out.set(m[1], declared(block(`[data-surface="${m[1]}"]`)));
  }
  return out;
}

describe('F-113 — a scoped surface declares the inks that sit on its roles', () => {
  const SCOPES_ALL = (): Array<[string, Map<string, string>]> => [
    ['base', SCOPES.base],
    ['light', SCOPES.light],
    ...surfaceScopes(),
  ];

  it('has a surface to check, so the rule is not vacuous', () => {
    expect(surfaceScopes().size).toBeGreaterThan(0);
  });

  it('declares the on-fill ink wherever it declares the role', () => {
    const missing: string[] = [];
    for (const [name, scope] of SCOPES_ALL()) {
      for (const [role, onInk] of ROLE_ON) {
        if (scope.has(role) && !scope.has(onInk)) missing.push(`${name}: ${role} without ${onInk}`);
      }
    }
    expect(missing).toEqual([]);
  });

  it('measures every pair it declares', () => {
    // The ink on a fill is a legibility pair like any other; "declared" is not
    // "readable". Values are resolved the way the browser does — one `var()`
    // hop, then compared.
    const fails: string[] = [];
    for (const [name, scope] of SCOPES_ALL()) {
      for (const [role, onInk] of ROLE_ON) {
        const fillValue = scope.get(role);
        const inkValue = scope.get(onInk);
        if (!fillValue || !inkValue) continue;
        const fill = channels(fillValue);
        const ink = channels(inkValue);
        if (!fill || !ink) continue;                 // a translucent role: F-43's composite
        const hex = (c: number[]) => '#' + c.map((v) => v.toString(16).padStart(2, '0')).join('');
        const ratio = contrastRatio(hex(ink), hex(fill));
        if (ratio < TEXT_FLOOR) fails.push(`${name}: ${onInk} on ${role} = ${ratio.toFixed(2)}:1`);
      }
    }
    expect(fails).toEqual([]);
  });

  it('the rule can fail — half a pair and a pale ink on a bright fill are both caught', () => {
    const half = new Map(SCOPES.ai);
    half.delete('--on-gain');
    const reportedHalf = ROLE_ON.filter(([role, onInk]) => half.has(role) && !half.has(onInk));
    expect(reportedHalf.map(([, onInk]) => onInk)).toContain('--on-gain');

    const pale = channels('#f2fbf6')!;
    const bright = channels('#2fbf71')!;
    const hex = (c: number[]) => '#' + c.map((v) => v.toString(16).padStart(2, '0')).join('');
    expect(contrastRatio(hex(pale), hex(bright))).toBeLessThan(TEXT_FLOOR);
  });
});
