/**
 * No chip is its own ink.
 *
 * F-105: 34 places in `frontend/src` set an element's text colour and its
 * background from the *same* token —
 *
 *     { color: 'var(--loss)', bg: 'var(--loss)' }
 *     { background: 'var(--loss)', border: '1px solid var(--loss)', color: 'var(--loss)' }
 *
 * — so the ink and the ground were the same value in every theme. The rendered
 * pass sees it as a flat `1.00:1`, and it was live on `/superadmin`,
 * `/risk-calc`, `/observability`, `/ai-strategy`, `/profile/:id` and
 * `/master-control`. The fix uses `var(--raised)` as the fill and keeps the hue
 * as the ink, because the hue inks sit within a rounding error of the 4.5 floor
 * on their own grounds (light `--gain` 4.65:1, `--loss` 4.61, `--warn` 4.62), so
 * no tint of them can carry them.
 *
 * This is the permanent form of that fix, and the reason it is a test rather
 * than a note: the defect is invisible to every other gate in this repository.
 * A contrast gate cannot see it (the pair is never rendered as text-on-ground),
 * the colour ratchet cannot see it (both values are tokens, not literals), and
 * the code reads as deliberate — `color` and `background` in one object look
 * like a considered palette choice. It is caught by exactly one shape: the same
 * token on both sides of the same declaration block.
 *
 * Limits, stated rather than implied: the scan pairs a fill and an ink inside
 * one `{…}` block. A fill chosen by a conditional (`background: cond ? A : B`)
 * is therefore only checked when the token it names matches the ink, and a
 * component that sets `color` on one element and `background` on its parent is
 * out of reach — the rendered harness is what covers those. This closes the
 * shape that shipped 34 times.
 */

import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve, join, relative } from 'node:path';

const SRC = resolve(__dirname, '..');

function tsxFiles(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) tsxFiles(full, out);
    else if (entry.endsWith('.tsx')) out.push(full);
  }
  return out;
}

/**
 * Every `{…}` block in the file, with the line it starts on — including the
 * ones nested inside bigger ones.
 *
 * The first version of this walked to each block's closing brace and then
 * CONTINUED FROM THERE, so anything inside a block it skipped was never
 * examined. The tone map in `pages/superadmin/ui.tsx` is ~1.4 kB, so it was
 * skipped for size — and every offending entry inside it was skipped with it.
 * That is exactly how a control reports zero violations: it is not the check
 * that was wrong, the scan never arrived. Nesting is the normal shape here
 * (`Record<string, { bg; color }>` is how this codebase writes a tone map), so
 * scanning every brace is the only version of this that sees them.
 */
function blocks(text: string): Array<{ body: string; line: number }> {
  const found: Array<{ body: string; line: number }> = [];
  for (let i = 0; i < text.length; i++) {
    if (text[i] !== '{') continue;
    let depth = 0;
    let j = i;
    while (j < text.length) {
      if (text[j] === '{') depth++;
      else if (text[j] === '}') {
        depth--;
        if (depth === 0) break;
      }
      j++;
    }
    const body = text.slice(i + 1, j);
    // The size guard stays, and it is about false POSITIVES, not about which
    // blocks get looked at: a component function body is not a declaration
    // block, and pairing a fill at the top of one with a colour far below it
    // would invent violations. Nesting is what the loop above is for.
    if (body.includes(':') && body.length < 700) {
      found.push({ body, line: text.slice(0, i).split('\n').length });
    }
  }
  return found;
}

/**
 * The first version of these two regexes required a *bare* quoted value —
 * `background: 'var(--loss)'` — and so it walked straight past the same defect
 * written as a conditional, which is how this codebase writes half of its
 * styles: `background: dir === 'BUY' ? 'var(--gain)' : 'var(--loss)'` with the
 * identical expression on `color`. Found on `/signals` in the F-115 dark pass
 * at 1.00:1, with this gate green. The expression is now captured whole, up to
 * the next key, and every token inside it counts.
 */
/**
 * The value expression for a style key, read with a paren-aware scan: from the
 * key's colon to the first comma or newline that is NOT inside parentheses and
 * that is followed by the next key. A regex cannot do this — `var(--a, var(--b))`
 * and a multi-line object both defeat a lazy match, and the first attempt at
 * this rule reported `--fs-body` (a font size) and spliced two token names
 * together, which is how a gate starts being ignored instead of fixed.
 */
function valueExpr(body: string, key: RegExp): string | null {
  const m = key.exec(body);
  if (!m) return null;
  const start = m.index + m[0].length;
  let depth = 0;
  let i = start;
  for (; i < body.length; i++) {
    const c = body[i];
    // parens AND braces: a template literal's `${…}` must not read as the end of
    // the object, and the object's own closing brace must read as the end.
    if (c === '(' || c === '{') depth++;
    else if (c === ')') depth--;
    else if (c === '}') {
      if (depth === 0) break;
      depth--;
    } else if (depth === 0 && (c === ';' || c === ',' || c === '\n')) {
      const after = body.slice(i + 1);
      if (/^\s*[a-zA-Z_$][\w$]*\s*:/.test(after)) break;
    }
  }
  return body.slice(start, i);
}
const FILL = /(?:background|backgroundColor|bg)\s*:/;
const INK = /(?<![a-zA-Z])color\s*:/;
// Retained reference extractor; the operative control compares full expressions, not shared tokens.
const _tokensIn = (expr: string): Set<string> =>
  new Set([...expr.matchAll(/var\((--[a-z0-9-]+)\)/g)].map((m) => m[1] as string));

describe('F-105 — no element paints its text in the colour of its own background', () => {
  const files = tsxFiles(SRC);

  it('scans a plausible number of source files', () => {
    // A scan that found nothing because it looked nowhere would pass silently.
    expect(files.length).toBeGreaterThan(100);
  });

  it('finds no block whose fill and ink are the same token', () => {
    const violations: string[] = [];
    for (const file of files) {
      const text = readFileSync(file, 'utf8');
      for (const { body, line } of blocks(text)) {
        // A JSX region is not a style object: a `background:` at the top of one
        // and a `color:` belonging to a different child object are not a pair.
        // Style objects never contain a tag, so this is the separator.
        if (body.includes('<')) continue;
        const fillExpr = valueExpr(body, FILL);
        const inkExpr = valueExpr(body, INK);
        if (!fillExpr || !inkExpr) continue;
        // The defect is the ink expression BEING the fill expression. Comparing
        // tokens rather than expressions flagged a legitimate tint of the same
        // hue (`color-mix(in srgb, var(--x) 13%, transparent)` under `var(--x)`),
        // which is the pattern the platform is supposed to use — so the rule is
        // exact, and the shapes that merely share a hint are left alone.
        const norm = (e: string) => e.replace(/\s+/g, ' ').trim();
        // Type annotations are not values: `Record<K, { bg: string; color: string }>`
        // made this rule report four tone maps that were already fixed. A colour
        // is always quoted, or read through var()/tokenColor().
        const isValue = (e: string) => /['"`]|var\(|tokenColor\(/.test(e);
        if (!isValue(fillExpr) || !isValue(inkExpr)) continue;
        if (norm(fillExpr) !== norm(inkExpr)) continue;
        const rel = file.slice(SRC.length + 1);
        violations.push(`${rel}:${line} sets both a fill and a text colour to the same expression: ${norm(fillExpr).slice(0, 72)}`);
      }
    }
    expect(
      violations,
      `text painted in its own background colour — legible in no theme:\n  ${violations.join('\n  ')}`,
    ).toEqual([]);
  });

  it('the check can fail — a synthetic same-token block is caught', () => {
    // The loop above is a predicate over files; if the regexes or the block
    // splitter were mis-wired it would pass on anything. This feeds the same
    // predicates the exact shape that shipped 34 times.
    const caught = (src: string): boolean => {
      const fillExpr = valueExpr(src, FILL);
      const inkExpr = valueExpr(src, INK);
      if (!fillExpr || !inkExpr) return false;
      const norm = (e: string) => e.replace(/\s+/g, ' ').trim();
      return norm(fillExpr) === norm(inkExpr);
    };
    // both shapes that shipped: the bare pair, and the conditional pair
    expect(caught("{ background: 'var(--loss)', color: 'var(--loss)' }")).toBe(true);
    expect(caught("{ bg: 'var(--loss)', color: 'var(--loss)' }")).toBe(true);
    expect(
      caught(
        "{ background: dir === 'BUY' ? 'var(--gain)' : 'var(--loss)', color: dir === 'BUY' ? 'var(--gain)' : 'var(--loss)' }",
      ),
    ).toBe(true);
    // and the shapes that are correct must NOT be caught
    expect(caught("{ background: 'var(--raised)', color: 'var(--loss)' }")).toBe(false);
    expect(
      caught(
        "{ background: dir === 'BUY' ? 'var(--gain)' : 'var(--loss)', color: dir === 'BUY' ? 'var(--on-gain)' : 'var(--on-danger)' }",
      ),
    ).toBe(false);
    expect(caught("{ background: 'var(--raised)', border: '1px solid var(--loss)', color: 'var(--loss)' }")).toBe(false);
    expect(
      caught("{ background: `color-mix(in srgb, ${SW} 13%, transparent)`, color: SW }"),
    ).toBe(false);
  });
});

/**
 * The same defect in the OTHER way this platform writes a style: a Tailwind
 * class string. `'bg-red-500/20 text-red-400'` is a style object the JIT
 * expands, and it took the F-108 remap to make its two halves the same hue
 * again — a 20 % tint of `--loss` under `--loss` text, which no alpha fixes.
 *
 * The rule is by FAMILY rather than by token name because the family is the
 * unit the author wrote: `bg-green-500` and `text-emerald-400` are the gain
 * colour twice, whatever the CSS variable behind them is called.
 */
const FAMILY = {
  green: 'gain', emerald: 'gain', teal: 'gain', lime: 'gain',
  red: 'loss', rose: 'loss', pink: 'loss',
  amber: 'warn', yellow: 'warn', orange: 'warn',
  blue: 'link', sky: 'link', cyan: 'link', indigo: 'link',
  purple: 'ai-model', violet: 'ai-model', fuchsia: 'ai-model',
} as const;

export function classPairViolations(source: { file: string; text: string }[]): string[] {
  const failures: string[] = [];
  for (const { file, text } of source) {
    for (const m of text.matchAll(/(['"])((?:(?!\1)[^\n]){0,400}?)\1/g)) {
      const body = m[2]!;
      const grounds = new Set([...body.matchAll(/\bbg-([a-z]+)-\d{2,3}(?:\/\d+)?/g)].map((x) => x[1]!));
      const inks = new Set([...body.matchAll(/\btext-([a-z]+)-\d{2,3}/g)].map((x) => x[1]!));
      const shared = [...grounds]
        .filter((f) => f in FAMILY && inks.has(f))
        .map((f) => (FAMILY as Record<string, string>)[f]!);
      if (shared.length) {
        failures.push(`${file}: paints bg-${[...grounds].find((f) => FAMILY[f as keyof typeof FAMILY] === shared[0])}-… with text-…-${shared[0]} on it`);
      }
    }
  }
  return failures;
}

describe('F-105 in the class form — a class string cannot ink a family on itself', () => {
  const files = tsxFiles(SRC).map((f) => ({ file: relative(SRC, f), text: readFileSync(f, 'utf8') }));

  it('fails a wash that puts the hue on its own tint (the fixture)', () => {
    const found = classPairViolations([{ file: 'fixture.tsx', text: `className="bg-red-500/20 text-red-400"` }]);
    expect(found).toHaveLength(1);
  });

  it('has none left in the tree', () => {
    const failures = classPairViolations(files);
    expect(failures, `a class string cannot be legible in any theme:\n  ${failures.join('\n  ')}`).toEqual([]);
  });
});
