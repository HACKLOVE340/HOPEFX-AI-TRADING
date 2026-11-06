/**
 * A `var()` fallback may not be a hard-coded colour under an undeclared name.
 *
 * Found live on 2026-10-14: `SubAccounts.tsx` wrote
 * `var(--surface-raised, #243044)`. `--surface-raised` is declared nowhere in
 * `index.css`, so the fallback was not a safety net — it was the value, always,
 * in both themes: a slate ground that ignores the light palette. The same shape
 * sat in seven other files (`--surface-1`, `--surface-2`, `--fs-h3`, `--fs-small`,
 * `--warning`, `--font-mono`).
 *
 * Two shapes are legitimate and stay:
 *   * a fallback that is itself a token — `var(--border, var(--border-strong))`;
 *   * a non-colour keyword — `transparent`, `inherit`, `none`, `monospace`.
 *
 * `hub/SurfaceView.tsx` writes `var(--panel-text, ${STANDARD.text})`: the
 * `--panel-*` names are set at runtime on the panel element by that file, and
 * `hub_h4_consumers.test.tsx` asserts the write. A fallback that expands a
 * constant (`${…}`) is not a literal, so it is allowed — the constant is the
 * theme-aware standard palette.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve, join } from 'node:path';

const SRC = resolve(__dirname, '..');
const CSS = readFileSync(resolve(SRC, 'index.css'), 'utf8');

export function declared(text: string): Set<string> {
  const names = new Set<string>();
  for (const m of text.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/(--[a-z0-9-]+)\s*:/g)) names.add(m[1] ?? '');
  return names;
}

const SAFE_FALLBACK = /^(\$\{|var\(--|transparent$|inherit$|currentColor$|none$|monospace$|ui-monospace|rgba?\(127)/i;

/** `var(--name, <literal>)` where the name is undeclared and the fallback is a value. */
export function unresolved(text: string, names: Set<string>): string[] {
  const out: string[] = [];
  for (const m of text.matchAll(/var\(\s*(--[a-z0-9-]+)\s*,\s*([^)]*)\)/g)) {
    const token = m[1] ?? '';
    const fb = (m[2] ?? '').trim();
    if (names.has(token)) continue;
    if (SAFE_FALLBACK.test(fb)) continue;
    out.push(`${token} -> ${fb.slice(0, 40)}`);
  }
  return out;
}

function files(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) files(path, out);
    else if (/\.tsx?$/.test(path) && !path.includes(`${'/'}test/`)) out.push(path);
  }
  return out;
}

describe('var() references', () => {
  it('every undeclared token is referenced with a token or keyword fallback, never a colour', () => {
    const names = declared(CSS);
    const violations: string[] = [];
    for (const file of files(SRC)) {
      const rel = file.slice(SRC.length + 1);
      const text = readFileSync(file, 'utf8');
      // scoped names are written by their own module at runtime
      for (const hit of unresolved(text, names)) {
        if (rel === 'hub/SurfaceView.tsx' && hit.startsWith('--panel-')) continue;
        violations.push(`${rel}: ${hit}`);
      }
    }
    expect(violations, `fallback under an undeclared token name:\n  ${violations.join('\n  ')}`).toEqual([]);
  });

  it('the check can fail — the measured defect and its two legal neighbours', () => {
    const names = declared(CSS);
    expect(names.has('--surface')).toBe(true);
    expect(names.has('--surface-raised')).toBe(false);       // the name that produced the bug
    expect(unresolved("background: 'var(--surface-raised, #243044)'", names)).toEqual([
      '--surface-raised -> #243044',
    ]);
    expect(unresolved("background: 'var(--surface-raised, transparent)'", names)).toEqual([]);
    expect(unresolved("border: '1px solid var(--border, var(--border-strong))'", names)).toEqual([]);
    expect(unresolved('`var(--panel-text, ${STANDARD.text})`', names)).toEqual([]);
    expect(unresolved("fontFamily: 'var(--font-mono, monospace)'", names)).toEqual([]);
  });
});
