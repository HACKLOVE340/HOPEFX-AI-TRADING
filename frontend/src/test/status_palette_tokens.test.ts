/**
 * F-103's last class: the Tailwind-500 status palette written as literals.
 *
 * `#22c55e`, `#ef4444`, `#f59e0b`, `#f97316` and their veils
 * (`rgba(239,68,68,0.12)`) are the dark-theme aesthetic. On the light theme's own
 * wells `#ef4444` is 3.76:1 on `#ffffff` and `#22c55e` is 2.28:1 — the light theme
 * uses `#bf353a` and `#147745` for exactly that reason. A literal cannot follow
 * either theme; the role token can.
 *
 * What this gate deliberately allows:
 *  - `features/chart-bot/**` and any `design-tokens.ts`: the chart-bot's dark
 *    instrument palette, a matched literal set on the `[data-surface="ai"]` scope.
 *  - files that import a CANVAS renderer (`lightweight-charts`, `chart.js`,
 *    `echarts`): a `var(--x)` handed to a canvas paints nothing, so those sites
 *    are a per-site judgement about the canvas, not a theme fix. They are counted
 *    and reported rather than silently rewritten — and their count is asserted
 *    below so the exemption cannot grow unnoticed.
 *  - rgba veils of *neutral* colours (scrims, shadows): they carry no status.
 *  - `hub/a11yContrast.ts`: the contrast checker itself. Its literals are the
 *    SUBJECTS of a check -- one table lists `#64748b` as FORBIDDEN with the ratio
 *    that condemns it -- so rewriting them would delete the evidence.
 */
import { describe, expect, it } from 'vitest';
import { readFileSync, readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { contrastRatio, TEXT_FLOOR } from '../hub/a11yContrast';

const SRC = resolve(__dirname, '..');
const CSS = readFileSync(resolve(SRC, 'index.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, ' ');

/**
 * One palette block's declarations, by token name.
 *
 * Comments are stripped first. They were not, and this function searches for the
 * FIRST occurrence of the selector — which is a comment near the top of index.css
 * that mentions `:root[data-theme="light"]` while explaining the dark one. The
 * brace scan then walked into the `:root` block, so `LIGHT` was the DARK palette
 * and every cap in this file was derived from one theme twice: a `--loss` veil of
 * 13 % looked safe because the dark red is the dark red. The parser was reading
 * the palette it was told to read only in name; the first page to carry the
 * defect (a 12 % veil on `/reliability`) measured 4.16:1 on the dark pass.
 */
function palette(selector: string): Record<string, string> {
  const css = CSS.replace(/\/\*[\s\S]*?\*\//g, '');
  const at = css.indexOf(selector);
  if (at < 0) throw new Error(`no ${selector} block in index.css`);
  const i = css.indexOf('{', at);
  let depth = 0, j = i;
  for (; j < css.length; j++) {
    if (css[j] === '{') depth++;
    else if (css[j] === '}') { depth--; if (!depth) break; }
  }
  const body = css.slice(i + 1, j);
  const out: Record<string, string> = {};
  for (const m of body.matchAll(/(--[a-z0-9-]+):\s*([^;]+);/g)) out[m[1] ?? ''] = (m[2] ?? '').trim();
  return out;
}

const LIGHT = palette(':root[data-theme="light"]');
const DARK  = palette(':root,');

/** The role ink a `--<role>-rgb` veil belongs to. */
const ROLE_INK: Record<string, string> = {
  gain: '--gain', loss: '--loss', warn: '--warn', accent: '--accent',
  'ai-model': '--ai-model', info: '--info', link: '--link',
};

/** Composite `ink` at `alpha` over `ground`. */
function tint(ink: string, alpha: number, ground: string): string {
  const c = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2) || '0', 16));
  const [r1 = 0, g1 = 0, b1 = 0] = c(ink); const [r2 = 255, g2 = 255, b2 = 255] = c(ground);
  const mix = (a: number, b: number) => Math.round(a * alpha + b * (1 - alpha));
  return '#' + [mix(r1, r2), mix(g1, g2), mix(b1, b2)].map((v) => v.toString(16).padStart(2, '0')).join('');
}

/**
 * The largest veil a chip may carry under its OWN ink, derived from the live
 * palettes rather than a table someone has to remember to update — from BOTH of
 * them, taking whichever is stricter.
 *
 * This comment used to say the light theme was the strict case "because its
 * ground is lighter, so a veil lifts it further", and derived the cap from the
 * light palette alone. That is true for a red that is darker than its ground and
 * false for one that is lighter: the dark theme's `--loss` is `#e7595d`, a light
 * red, so lifting the dark surface toward it *lowers* the ratio. Measured on the
 * 2026-10-14 dark pass: a status chip on `/reliability` carrying
 * `color-mix(in srgb, var(--loss) 12%, var(--surface))` under its own `--loss`
 * ink read **4.16:1** — passed by a 13 % dark-blind cap, and caught only when the
 * cap was derived from both palettes.
 */
function capFor(role: string, groundToken: string): number {
  let best = 0;
  for (let a = 1; a <= 40; a++) {
    const alpha = a / 100;
    const legibleInBoth = [DARK, LIGHT].every((pal) => {
      const ink = pal[ROLE_INK[role] ?? ''];
      const ground = (pal[groundToken] ?? '#ffffff').trim();
      return !!ink && contrastRatio(ink, tint(ink, alpha, ground)) >= TEXT_FLOOR + 0.05;
    });
    if (legibleInBoth) best = alpha;
  }
  return best;
}

const STATUS_INKS = [
  '22c55e', '16a34a', '10b981', '4ade80',
  'ef4444', 'dc2626', 'f43f5e', 'f87171',
  'f59e0b', 'eab308', 'fbbf24', 'facc15',
  'f97316', 'fb923c',
  '94a3b8', '64748b', '9ca3af',
  '3b82f6', '2563eb', '8b5cf6', 'a78bfa',
];

const STATUS_VEILS = [
  '239,68,68', '220,38,38', '34,197,94', '16,185,129', '22,163,74',
  '245,158,11', '249,115,22', '234,179,8', '59,130,246', '37,99,235',
  '14,165,233', '139,92,246', '167,139,250', '192,132,252',
];

const CANVAS_RENDERER = /lightweight-charts|chart\.js|react-chartjs|echarts/;
const EXEMPT_PATH = /chart-bot|design-tokens\.ts|\.test\.ts|a11yContrast\.ts/;

export function statusLiteralsIn(text: string): string[] {
  const found: string[] = [];
  for (const hex of STATUS_INKS) {
    // bare literal...
    const re = new RegExp(`#${hex}(?![\\da-fA-F])`, 'gi');
    for (const m of text.matchAll(re)) found.push(m[0].toLowerCase());
    // ...and the 8-digit veil form, which the bare pattern must not half-match:
    // 69 of them survived two sweeps because of that lookahead, and they are the
    // same defect -- a fill that cannot follow the theme.
    const re8 = new RegExp(`#${hex}[\\da-fA-F]{2}(?![\\da-fA-F])`, 'gi');
    for (const m of text.matchAll(re8)) found.push(m[0].toLowerCase());
  }
  for (const rgb of STATUS_VEILS) {
    // the whole call, alpha included -- reporting `rgba(34,197,94,` as the finding
    // tells the reader nothing about what to replace it with
    const re = new RegExp(`rgba\\(\\s*${rgb.replace(/,/g, '\\s*,\\s*')}\\s*,\\s*[0-9.]+\\s*\\)`, 'g');
    for (const m of text.matchAll(re)) found.push(m[0].replace(/\s+/g, ' '));
  }
  return found;
}

function sourceFiles(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = resolve(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === 'node_modules') continue;
      sourceFiles(p, out);
    } else if (/\.tsx?$/.test(entry.name)) {
      out.push(p);
    }
  }
  return out;
}

describe('the status palette is role tokens, not Tailwind-500 literals', () => {
  it('finds none in the tree, and counts the canvas files it exempts', () => {
    const violations: string[] = [];
    let canvasExempt = 0;
    for (const file of sourceFiles(SRC)) {
      const rel = file.slice(SRC.length + 1);
      if (EXEMPT_PATH.test(rel)) continue;
      const text = readFileSync(file, 'utf8');
      if (CANVAS_RENDERER.test(text)) {
        canvasExempt++;
        continue;
      }
      for (const literal of statusLiteralsIn(text)) {
        violations.push(`${rel}: ${literal}`);
      }
    }
    expect(violations, `theme-blind status colours:\n  ${violations.join('\n  ')}`).toEqual([]);
    // The exemption is for canvas renderers only, and it is a ratchet: 16 files
    // import a canvas charting library today (measured). If this number GROWS, a
    // file started importing one and its colours need a human look -- the gate
    // must not silently widen to cover a new theme violation.
    // 17th, reviewed 2026-12-08: components/chat/core/genui/ChartPanel.tsx (the
    // assistant's chart card) -- every canvas colour is tokenColor('--gain' |
    // '--loss' | '--border' | '--chat-*'), no literal of any kind.
    expect(canvasExempt).toBeLessThanOrEqual(17);
  });


  it('the check can fail — a literal or a veil is caught, the token form is not', () => {
    expect(statusLiteralsIn("color: '#22c55e'")).toEqual(['#22c55e']);
    expect(statusLiteralsIn("background: 'rgba(34,197,94,0.12)'")).toEqual(['rgba(34,197,94,0.12)']);
    expect(statusLiteralsIn("background: 'rgba(34, 197, 94, 0.12)'")).toEqual(['rgba(34, 197, 94, 0.12)']);
    // spaced form, which is how most of them were written
    expect(statusLiteralsIn("background: 'rgba(34, 197, 94, 0.12)'").length).toBe(1);
    // the 8-digit veil is caught as a whole (and not as a bare 6-digit match)
    expect(statusLiteralsIn("background: '#22c55e22'")).toEqual(['#22c55e22']);
    // a brand mark is not a status colour
    expect(statusLiteralsIn("background: '#26a17b22'")).toEqual([]);
    // the correct shape
    expect(statusLiteralsIn("color: 'var(--gain)'")).toEqual([]);
    expect(statusLiteralsIn("background: 'rgb(var(--gain-rgb) / .12)'")).toEqual([]);
  });
});

/**
 * A chip's ground must not be a translucent veil of its own ink's hue.
 *
 * `bg-[color-mix(in srgb, var(--accent) 10%, transparent)]` with `text-accent` in
 * it lets the PAGE ground through the chip, and the light page ground is dark
 * enough that the composite lands at 4.25-4.40:1 — measured on the landing page
 * after the parser learned to read `color(srgb ...)` grounds (before that the veil
 * was invisible to the instrument and the same chips scored 5.58:1 against the
 * white card behind them). The remedy is one word: mix onto `var(--surface)` so
 * the chip supplies its own, lighter ground.
 */
const VEIL_UNDER_OWN_INK =
  /color-mix\(in srgb,\s*var\(--([a-z-]+)\)[ _](\d+)%,\s*transparent\)/g;

export function veilUnderOwnInk(line: string, next = ''): string[] {
  const found: string[] = [];
  // Tailwind's arbitrary-value syntax writes the comma as an underscore; the rule
  // reads both forms, so a caller cannot pass the shape that happens to slip
  // through.
  const norm = (t: string) => t.replace(/color-mix\(in_srgb,/g, 'color-mix(in srgb,');
  const window = `${norm(line)}\n${norm(next)}`;
  for (const m of window.matchAll(VEIL_UNDER_OWN_INK)) {
    const role = m[1];
    if (Number(m[2]) > 25) continue;                  // 60%+ is a scrim, <=5% a glow
    const ink =
      window.includes(`text-${role}`) ||
      // assembled rather than written out: Tailwind's content scanner reads this
      // file too, and a bracket class containing an interpolation is a candidate it
      // tries to compile -- which fails the build with an invalid CSS value. (The
      // comment that originally explained this contained the same text and broke
      // the build on its own; comments are scanned as well.)
      window.includes('text-[var(' + '--' + role + ')]') ||
      window.includes(`color: 'var(--${role})'`) ||
      window.includes(`color:'var(--${role})'`);
    if (ink) found.push(m[0]);
  }
  return found;
}

describe('a chip does not sit on a translucent veil of its own ink', () => {
  it('finds none in the tree', () => {
    const violations: string[] = [];
    for (const file of sourceFiles(SRC)) {
      const rel = file.slice(SRC.length + 1);
      if (EXEMPT_PATH.test(rel)) continue;
      const lines = readFileSync(file, 'utf8').split('\n');
      lines.forEach((line, i) => {
        // the Tailwind arbitrary form writes the mix with underscores
        const probe = line.replace(/color-mix\(in_srgb,/g, 'color-mix(in srgb,');
        for (const hit of veilUnderOwnInk(probe, (lines[i + 1] || '').replace(/color-mix\(in_srgb,/g, 'color-mix(in srgb,'))) {
          violations.push(`${rel}:${i + 1} ${hit}`);
        }
      });
    }
    expect(violations, `chip ground is a veil of its own ink:\n  ${violations.join('\n  ')}`).toEqual([]);
  });

  it('the check can fail — a matching veil is caught, a surface mix is not', () => {
    expect(veilUnderOwnInk("className='bg-[color-mix(in srgb, var(--accent) 10%, transparent)] text-accent'"))
      .toEqual(['color-mix(in srgb, var(--accent) 10%, transparent)']);
    // the underscore form Tailwind requires
    expect(veilUnderOwnInk("className='bg-[color-mix(in_srgb,var(--warn)_10%,transparent)] text-warn'")
      .length).toBe(1);
    // the fixed form
    expect(veilUnderOwnInk("className='bg-[color-mix(in srgb, var(--gain) 10%, var(--surface))] text-gain'"))
      .toEqual([]);
    // a decorative glow under a DIFFERENT ink is not this defect
    expect(veilUnderOwnInk("className='bg-[color-mix(in srgb, var(--accent) 5%, transparent)]'")).toEqual([]);
    // a scrim at 60% is a surface treatment, not a chip
    expect(veilUnderOwnInk("className='bg-[color-mix(in srgb, var(--surface) 60%, transparent)] text-surface'"))
      .toEqual([]);
  });
});

/**
 * The codemod's OWN output form.
 *
 * The rule above reads `color-mix(...)`. The sweep that fixed F-120 wrote
 * `rgb(var(--gain-rgb) / 0.15)` — so the form the fix produces was the one form
 * the rule could not see, and chips at 0.15–0.19 kept measuring **4.08–4.34:1**
 * on the page ground (`/ml-ops`, `/audit`, `/teams`, `/elite`, `/ab-testing`).
 * A gate that cannot read its own remedy is not watching the thing it fixed.
 *
 * Two legal ways out, and the rule knows both:
 *   * pin the veil to a surface — `color-mix(in srgb, var(--gain) 13%, var(--surface))`
 *     — which stops the page ground lightening it further, or
 *   * keep the page ground and lower the alpha to the cap this file derives from
 *     the palette (`capFor`), so the cap moves with the palette instead of a
 *     table someone has to remember to update.
 */
const VEIL_RGB = /rgb\(var\(--([a-z-]+)-rgb\)\s*\/\s*(0?\.\d+|1)\)/g;
const PINNED = /color-mix\(in srgb,\s*var\(--([a-z-]+)\)[ _](\d+)%,\s*var\(--surface\)\)/g;

/** Issues a single line (plus the next, for a class split across them) carries. */
export function veilGaps(line: string, next = ''): string[] {
  const norm = (s: string) => s.replace(/color-mix\(in_srgb,/g, 'color-mix(in srgb,');
  const window = `${norm(line)}\n${norm(next)}`;
  const out: string[] = [];
  // Fills only: the rule is about the ground under the ink. A border is not behind
  // the glyph, so a border veil is neither a defect nor a thing to cap. The head is
  // read from the START OF THE MATCH'S OWN LINE — an earlier 44-character lookbehind
  // ran out mid-`border: \`1px solid ${cond ? '` and reported that border as a fill.
  const isFill = (at: number) => {
    const head = window.slice(window.lastIndexOf('\n', at) + 1, at);
    const border = head.search(/border[A-Za-z]*\s*[:=]/);
    const fill = Math.max(head.search(/(background|backgroundColor|bg)\s*[:=]/), head.search(/\bbg\b/));
    return border < 0 || fill > border;
  };
  // Does this element paint the role's INK, or only its veil? The distinction is
  // the whole rule, so it is read from the text with the pinned-mix prefixes
  // removed: `color-mix(in srgb, var(--gain) 13%, var(--surface))` is a GROUND, and
  // matching `var(--gain)` inside it would report every pinned chip as its own
  // failure. A first version of this predicate asked for the veil's `-rgb` form
  // instead, which matched the veil itself and reported a decorative tinted circle
  // as a chip (App.tsx:268).
  const inkText = window.replace(/color-mix\(in srgb,\s*/g, '');
  const carriesInk = (role: string) =>
    new RegExp(`text-${role}(?![a-z0-9-])`).test(inkText) ||
    new RegExp(`--${role}(?![a-z0-9-])`).test(inkText);

  for (const m of window.matchAll(VEIL_RGB)) {
    const role = m[1] ?? '';
    if (!ROLE_INK[role] || !carriesInk(role) || !isFill(m.index ?? 0)) continue;
    const alpha = Number(m[2]);
    const cap = capFor(role, '--bg');
    if (alpha > cap) out.push(`${m[0]} — above the ${cap} cap for --${role} on the page ground`);
  }
  for (const m of window.matchAll(PINNED)) {
    const role = m[1] ?? '';
    if (!ROLE_INK[role] || !carriesInk(role) || !isFill(m.index ?? 0)) continue;
    const alpha = Number(m[2]) / 100;
    const cap = capFor(role, '--surface');
    if (alpha > cap) out.push(`${m[0]} — above the ${cap} cap for --${role} pinned to --surface`);
  }
  return out;
}

describe('a chip veil stays under the alpha its own ink can survive', () => {
  it('finds none in the tree', () => {
    const violations: string[] = [];
    for (const file of sourceFiles(SRC)) {
      const rel = file.slice(SRC.length + 1);
      if (EXEMPT_PATH.test(rel)) continue;
      const lines = readFileSync(file, 'utf8').split('\n');
      if (CANVAS_RENDERER.test(lines.join('\n'))) continue;
      lines.forEach((line, i) => {
        for (const hit of veilGaps(line, lines[i + 1] || '')) violations.push(`${rel}:${i + 1} ${hit}`);
      });
    }
    expect(violations, `chip veil above its ink's cap:\n  ${violations.join('\n  ')}` +
      (violations.length > 40 ? `\n  … and ${violations.length - 40} more` : '')).toEqual([]);
  });

  it('the rule reads the form the fix writes, and the caps come from the palette', () => {
    // the codemod's output, above the cap -> caught
    expect(veilGaps("className='bg-[rgb(var(--gain-rgb)/0.15)] text-gain'").length).toBe(1);
    // at the derived cap -> clean (the cap is read from the palette, not typed here)
    expect(veilGaps("className='bg-[rgb(var(--gain-rgb)/0.05)] text-gain'")).toEqual([]);
    // pinned to a surface, under the surface cap -> clean
    expect(veilGaps("className='bg-[color-mix(in srgb, var(--gain) 13%, var(--surface))] text-gain'")).toEqual([]);
    // pinned but too strong -> caught
    expect(veilGaps("className='bg-[color-mix(in srgb, var(--warn) 22%, var(--surface))] text-warn'").length).toBe(1);
    // a veil under a DIFFERENT ink is not this defect
    expect(veilGaps("className='bg-[rgb(var(--loss-rgb)/0.15)] text-gain'")).toEqual([]);
    // the cap really is derived: the page ground is stricter than a surface
    expect(capFor('gain', '--bg')).toBeLessThan(capFor('gain', '--surface'));
    // and it is derived from BOTH palettes, not from the light one alone: the
    // 12 % loss veil that measured 4.16:1 on the dark `/reliability` chip is a
    // violation. (The light palette alone allows 13 % for this role, which is how
    // it shipped.)
    expect(veilGaps("className='bg-[color-mix(in srgb, var(--loss) 12%, var(--surface))] text-loss'").length).toBe(1);
    expect(capFor('loss', '--surface')).toBeLessThan(0.12);
  });
});
