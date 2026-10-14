/**
 * A literal ground under a theme ink.
 *
 * F-103 and F-111 are one mechanism written twice:
 *
 *     { background: '#070b14', color: 'var(--text)' }
 *     { background: 'rgba(20, 30, 48, .72)', color: 'var(--text-dim)' }
 *
 * The ground is a dark literal, so it does not move with the theme; the ink is
 * a theme token, so it does. In the dark theme the pair is legible by
 * construction; in the light theme the theme's ink is dark and the ground never
 * brightened. The measured worst case was the sign-in page — **1.07:1**, the
 * most important page in the product — and the same shape accounts for 84
 * distinct dark literals across 303 occurrences in inline styles.
 *
 * Why no other gate sees it: `design_tokens` checks the palette, `alpha_tokens`
 * checks alpha triplets, `no_chip_is_its_own_ink` checks a token against
 * itself, `theme_blind_ink` checks a literal that reaches an INK position. None
 * of them asks the question this file asks: *is the ground under this ink a
 * fixed value while the ink is not?* The rendered pass does ask it — and only
 * for the routes it visits, which is why the defect survived 97-route light
 * passes: the seven routes it hit were filed under the wrong page names (F-46's
 * session lapse), and the one page that renders the card for real, `/login`,
 * was never in the focus set.
 *
 * Scope, stated rather than implied:
 *   - grounds are read from `background`/`backgroundColor`/`backgroundImage`
 *     and from `bg-[#…]` class forms;
 *   - a literal ground is flagged only when the SAME declaration block (or the
 *     same class string) carries a theme ink — a dark chart canvas with literal
 *     light inks is a palette, not a defect, and is left alone;
 *   - `color-mix` and `rgba` over a theme token are not literals and pass;
 *   - the luminance threshold is 0.18, which separates "a dark shell" from "a
 *     mid grey that happens to be a literal".
 */
import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve, join } from 'node:path';

const SRC = resolve(__dirname, '..');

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

/**
 * Relative luminance of a hex or an `rgb()`/`rgba()` literal; null otherwise.
 *
 * The first version read hex only, so the can-fail fixture's opaque
 * `rgba(20, 30, 48, 1)` — the sign-in card, the shape that shipped — was not
 * caught while the tree was already clean. A gate whose own fixture is not
 * caught is a gate with nothing to say.
 */
export function colourLuminance(value: string): number | null {
  const hex = /#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b/.exec(value);
  let rgb: number[] | null = null;
  if (hex) {
    let h = hex[1] as string;
    if (h.length === 3) h = h.split('').map((c) => c + c).join('');
    rgb = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  } else {
    const fn = /rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/.exec(value);
    if (fn) rgb = [Number(fn[1]), Number(fn[2]), Number(fn[3])];
  }
  if (!rgb) return null;
  const chan = rgb.map((c) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * chan[0] + 0.7152 * chan[1] + 0.0722 * chan[2];
}

const DARK_GROUND = 0.18;

/** A theme ink: a token the cascade restyles per theme. */
const THEME_INK = /(?:color|ink|fg)\s*:\s*['"`]var\(--(?:text|text-strong|text-dim|text-muted|text-faint|link|accent-ink)/;

/** A literal ground inside a style object. */
const LITERAL_GROUND = /(?:background|backgroundColor)\s*:\s*(['"`])((?:#[0-9a-fA-F]{3,8})|rgba?\([^)]*\))\1/;

/** `bg-[#0b1220]` beside `text-[var(--text)]` in one class string. */
const CLASS_LITERAL_GROUND = /\bbg-\[(#[0-9a-fA-F]{3,8})\]/;
const CLASS_ALPHA_LITERAL_GROUND = /\bbg-\[(#[0-9a-fA-F]{3,8})\]\/[0-9.]+/;
const CLASS_THEME_INK = /\btext-\[var\(--(?:text|text-strong|text-dim|text-muted|text-faint|link)[\w-]*\)\]/;

/** Every `{…}` block, including nested ones, with its start line. */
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
    if (body.includes(':') && body.length < 900) {
      found.push({ body, line: text.slice(0, i).split('\n').length });
    }
  }
  return found;
}

/** Declarations whose value is a theme ink token (the file's ink vocabulary). */
const ANY_THEME_INK = /(?:color|ink|fg)\s*:\s*['"`]var\(--[\w-]+/g;
/** Declarations whose value is a literal ink (a palette that does not follow). */
const ANY_LITERAL_INK = /(?:color|ink|fg)\s*:\s*['"`](?:#[0-9a-fA-F]{3,8}|rgba?\([^)]*\))/g;

/**
 * A file whose inks follow the theme.
 *
 * The first version of this gate required the theme ink to be in the SAME
 * declaration block, and the injection run proved it too narrow: the sign-in
 * page's `page: { background: '#070b14', … }` declares no colour at all — the
 * ink is inherited from the cascade, which follows the theme — so both F-116
 * fixtures *survived* the gate that was written for them (2 injected, 2
 * survived). A block with no ink is the dangerous case, not the safe one: the
 * ink is coming from somewhere the block cannot see.
 *
 * The guard against false positives is the file's own vocabulary. A file that
 * inks with theme tokens and grounds with literals is mixing two systems; a
 * file that inks with literals and grounds with literals is a deliberate
 * palette (`chart-bot/utils/design-tokens.ts` is the one that ships) and is left
 * alone. Counting decides, because "deliberate" is not a syntax.
 */
export function fileMixesThemeInkAndLiteralGrounds(text: string): boolean {
  const themeInks = (text.match(ANY_THEME_INK) || []).length;
  const literalInks = (text.match(ANY_LITERAL_INK) || []).length;
  return themeInks > literalInks;
}

export function offendersIn(
  text: string,
  opts: { inheritedInkCounts?: boolean } = {},
): Array<{ line: number; ground: string; ratio: number; inherited: boolean }> {
  const hits: Array<{ line: number; ground: string; ratio: number; inherited: boolean }> = [];
  const inherited = opts.inheritedInkCounts ?? false;
  for (const { body, line } of blocks(text)) {
    if (body.includes('<')) continue; // a JSX region, not one declaration block
    const ground = LITERAL_GROUND.exec(body);
    if (!ground) continue;
    const hasThemeInk = THEME_INK.test(body);
    // No ink in the block: the ink is inherited, and the flag is only raised
    // when the file's own inks follow the theme.
    if (!hasThemeInk && !inherited) continue;
    const value = ground[2] ?? '';
    // rgba() with an alpha is a tint of something — only opaque literals are
    // grounds that cannot move with the theme.
    if (/^rgba?\(/.test(value) && !/,\s*1(\.0+)?\s*\)$/.test(value)) continue;
    const lum = colourLuminance(value);
    if (lum !== null && lum <= DARK_GROUND) {
      hits.push({ line, ground: value, ratio: lum, inherited: !hasThemeInk });
    }
  }
  return hits;
}

export function classOffendersIn(line: string, opts: { inheritedInkCounts?: boolean } = {}): string[] {
  const found: string[] = [];
  const re = /'([^'\n]*)'|"([^"\n]*)"|`([^`\n]*)`/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(line))) {
    const s = m[1] ?? m[2] ?? m[3] ?? '';
    // `bg-[#1e293b]/50` -- the alpha form -- is matched too; the earlier pattern
    // required a theme text token in the SAME string, which is why the four
    // quick links on /dashboard (bg-[#1e293b]/50, ink inherited) were measured
    // at 1.82:1 before this rule could see them.
    const ground = CLASS_LITERAL_GROUND.exec(s) ?? CLASS_ALPHA_LITERAL_GROUND.exec(s);
    if (!ground) continue;
    if (!CLASS_THEME_INK.test(s) && !opts.inheritedInkCounts) continue;
    const lum = colourLuminance(ground[1] ?? '');
    if (lum !== null && lum <= DARK_GROUND) found.push(ground[1] as string);
  }
  return found;
}

describe('no fixed dark ground sits under a theme ink', () => {
  it('scans the whole source tree', () => {
    expect(sourceFiles(SRC).length).toBeGreaterThan(100);
  });

  it('finds none in the tree', () => {
    const violations: string[] = [];
    for (const file of sourceFiles(SRC)) {
      const text = readFileSync(file, 'utf8');
      const rel = file.slice(SRC.length + 1);
      const mixes = fileMixesThemeInkAndLiteralGrounds(text);
      for (const hit of offendersIn(text, { inheritedInkCounts: mixes })) {
        violations.push(
          `${rel}:${hit.line} paints ${hit.ground} (luminance ${hit.ratio.toFixed(3)}) ` +
            (hit.inherited ? 'with no ink in the block, in a file whose inks follow the theme' : 'under a theme ink'),
        );
      }
      text.split('\n').forEach((line, i) => {
        for (const ground of classOffendersIn(line, { inheritedInkCounts: mixes })) {
          violations.push(`${rel}:${i + 1} paints bg-[${ground}] in a file whose inks follow the theme`);
        }
      });
    }
    expect(violations, `a ground that cannot follow the theme under an ink that does:\n  ${violations.join('\n  ')}`).toEqual([]);
  });

  it('a block with no ink at all is caught when the file inks with theme tokens', () => {
    // F-116 exactly: the sign-in page's own style object, which declares no
    // colour and therefore inherits the theme's ink.
    const page = "{ position: 'relative', minHeight: '100vh', display: 'flex', background: '#070b14', padding: '24px' }";
    expect(offendersIn(page, { inheritedInkCounts: true }).map((h) => h.ground)).toEqual(['#070b14']);
    // and the same block in a file that inks with literals is a palette, not a defect
    expect(offendersIn(page, { inheritedInkCounts: false })).toEqual([]);
    // the file-level rule that decides those two cases, on the real files
    const login = readFileSync(resolve(SRC, 'pages/Login.tsx'), 'utf8');
    const palette = readFileSync(resolve(SRC, 'features/chart-bot/utils/design-tokens.ts'), 'utf8');
    expect(fileMixesThemeInkAndLiteralGrounds(login)).toBe(true);
    expect(fileMixesThemeInkAndLiteralGrounds(palette)).toBe(false);
  });

  it('the check can fail — the two shipped shapes are caught, the legitimate ones are not', () => {
    // the sign-in page, before it was fixed: 1.07:1 measured in the light theme
    const loginPage = "{ background: '#070b14', display: 'flex', color: 'var(--text)' }";
    expect(offendersIn(loginPage).map((h) => h.ground)).toEqual(['#070b14']);
    const loginCard = "{ background: 'rgba(20, 30, 48, 1)', border: '1px solid rgba(0,0,0,.2)', color: 'var(--text-dim)' }";
    expect(offendersIn(loginCard).map((h) => h.ground)).toEqual(['rgba(20, 30, 48, 1)']);
    // the class form
    expect(classOffendersIn("'bg-[#0b1220] text-[var(--text-muted)]'")).toEqual(['#0b1220']);
    // the alpha form, with the ink inherited from the page (the /dashboard case)
    expect(classOffendersIn("'bg-[#1e293b]/50 rounded-lg'", { inheritedInkCounts: true })).toEqual(['#1e293b']);
    expect(classOffendersIn("'bg-[#1e293b]/50 rounded-lg'", { inheritedInkCounts: false })).toEqual([]);

    // legitimate and must NOT be caught:
    //  - a dark ground with LITERAL light inks is a deliberate dark palette
    expect(offendersIn("{ background: '#0a1628', color: '#f0f6ff' }")).toEqual([]);
    //  - a theme ground under a theme ink is the correct shape
    expect(offendersIn("{ background: 'var(--surface)', color: 'var(--text)' }")).toEqual([]);
    //  - a translucent tint is not a fixed ground
    expect(offendersIn("{ background: 'rgba(6, 13, 24, 0.8)', color: 'var(--text-dim)' }")).toEqual([]);
    //  - a light literal is not a dark shell
    expect(offendersIn("{ background: '#ecebe7', color: 'var(--text)' }")).toEqual([]);
    //  - a dark ground for a literal ink in the class form
    expect(classOffendersIn("'bg-[#0b1220] text-slate-100'")).toEqual([]);
  });
});
