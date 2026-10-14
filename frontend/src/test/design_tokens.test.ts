/**
 * The token layer must be complete, in both themes and on every surface.
 *
 * `frontend/src/index.css` has declared semantic tokens since 2026-09-11 and is
 * deliberately exempt from `scripts/frontend_colour_ratchet.py` — it is where
 * the palette is DEFINED, so its literals are not debt. What it never had was a
 * second half: no `[data-theme="light"]` rule existed anywhere in the project,
 * while `ThemeContext.tsx` stamped `data-theme` correctly and
 * `AppearanceSection.tsx` offered light / dark / system. Choosing Light saved
 * the preference and changed nothing.
 *
 * A token declared in one theme and not the other is exactly that bug in
 * miniature: it renders one theme's ink on the other theme's ground. So this
 * asserts the set, not the values — the palette is a design decision, its
 * COMPLETENESS is a correctness one.
 *
 * Three rules, each of which was violable before it was written:
 *   1. every colour token in the base block is redefined for light;
 *   2. every `var(--x)` used in the stylesheet is declared somewhere in it;
 *   3. a surface override may only redefine tokens that already exist — a
 *      typo'd token name in a scoped block is silent, and inherits the wrong
 *      colour rather than failing.
 *
 * Rule 2 was true of the stylesheet and false of everything that reads it, and
 * that is where the defect turned out to be: 33 `var(--…)` call sites in
 * `pages/` and `components/` named tokens this file defines nowhere —
 * `--fs-sm` (23), `--on-accent` (3), `--fs-caption` (4), `--fs-lg` (2) and
 * `--surface-raised` (1). A custom property with no value and no fallback makes
 * the declaration invalid at computed-value time, so a font size was never set
 * (the element inherited) and three accent-filled buttons had no text colour at
 * all. The style-layer half of the contract now scans the callers.
 *
 * Two boundaries, both deliberate:
 *   * a **fallback** (`var(--x, …)`) is not reported — the author has said what
 *     to do when it is absent, which is a decision rather than an accident;
 *   * a **built** name (`var(--dur-${name})`) is not reported — it is not a
 *     token until it resolves, and this rule cannot see the runtime value.
 * Comments are stripped before either half reads anything: `--x` and
 * `--dur-*` in the prose below are examples, not call sites.
 */

import { describe, it, expect } from 'vitest';
// The finding (F-38) named this helper as the working model to copy: it is
// the repository's one WCAG implementation, already tested against the
// published anchors in hub_a11y.test.ts.
import { contrastRatio, TEXT_FLOOR } from '../hub/a11yContrast';
import { readFileSync, readdirSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';

const RAW = readFileSync(resolve(__dirname, '../index.css'), 'utf8');
const SRC = resolve(__dirname, '..');

/**
 * Comments stripped before anything is parsed.
 *
 * This is not tidiness. The first version of this file read prose as code: a
 * comment reading `--bg: wells, inputs, code` made the declaration regex match
 * `--bg` and then run to the next semicolon, swallowing the real
 * `--border-strong` declaration on the following line — so the test reported a
 * token missing that was plainly there, twice. The repository has paid for this
 * exact shape before (F255: `security/code_analyzer.py` scanned docstrings and
 * `#` comments as if they were source, and `verify_skill_claims.py`, written to
 * confirm that fix, then failed four correct files for quoting the defect they
 * fixed). A checker that reads prose is not reading code.
 */
const CSS = RAW.replace(/\/\*[\s\S]*?\*\//g, ' ');

/** Index of the rule whose selector list contains `selector` as a whole item. */
function ruleStart(selector: string): number {
  let from = 0;
  for (;;) {
    const at = CSS.indexOf(selector, from);
    if (at === -1) return -1;
    const open = CSS.indexOf('{', at);
    if (open === -1) return -1;
    // Everything between the previous '}' (or the start) and this '{' is the
    // selector list this occurrence belongs to.
    const prev = Math.max(CSS.lastIndexOf('}', at), CSS.lastIndexOf(';', at));
    const list = CSS.slice(prev + 1, open);
    if (list.split(',').some((part) => part.trim() === selector.trim())) return at;
    from = at + selector.length;
  }
}

/**
 * Body of the first rule whose SELECTOR LIST contains `selector`, brace-balanced.
 *
 * It used to be a bare `indexOf(selector)` with the caller passing `':root {'`,
 * brace included. That broke the day `:root` gained a second selector --
 * `:root, [data-theme="dark"] { ... }`, added so a subtree can ask for the dark
 * palette while the document is light. The token layer was correct and proven
 * in a browser; the parser was reading a formatting detail as if it were the
 * structure, and reported the base palette as one token instead of sixty-three.
 *
 * Matching the selector within its list instead means reordering or extending a
 * selector list cannot make this file lie about the design system again.
 */
function block(selector: string): string {
  const at = ruleStart(selector);
  if (at === -1) throw new Error(`no rule for ${selector} in index.css`);
  // Search from `at`, not past the selector: a selector string that already
  // ends in '{' would otherwise skip its own brace and balance the NEXT rule.
  const open = CSS.indexOf('{', at);
  if (open === -1) throw new Error(`no block for ${selector}`);
  let depth = 0;
  for (let i = open; i < CSS.length; i += 1) {
    if (CSS[i] === '{') depth += 1;
    else if (CSS[i] === '}') {
      depth -= 1;
      if (depth === 0) return CSS.slice(open + 1, i);
    }
  }
  throw new Error(`unbalanced block for ${selector}`);
}

/** Custom properties declared directly in a block body. */
function declared(body: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) {
    out.set(m[1]!, m[2]!.trim());
  }
  return out;
}

/** A token whose value is a colour, as opposed to a measure or a font stack. */
function isColour(value: string): boolean {
  return /^(#|rgba?\(|hsla?\(|color-mix\()/.test(value);
}

const base = declared(block(':root'));
const light = declared(block(':root[data-theme="light"]'));
const ai = declared(block('[data-surface="ai"]'));
const ultra = declared(block('[data-density="ultra"]'));
const comfortable = declared(block('[data-density="comfortable"]'));
const promax = declared(block('[data-density="promax"]'));

describe('design tokens — index.css', () => {
  it('declares a base palette worth having', () => {
    expect(base.size).toBeGreaterThan(30);
  });

  it('redefines every base colour token for the light theme', () => {
    const colours = [...base].filter(([, v]) => isColour(v)).map(([k]) => k);
    expect(colours.length).toBeGreaterThan(20);
    const missing = colours.filter((k) => !light.has(k));
    expect(
      missing,
      `these colours have no light value, so choosing Light leaves them dark:\n  ${missing.join('\n  ')}`,
    ).toEqual([]);
  });

  it('keeps the fixed dark brand surfaces identical in both themes', () => {
    // The rule above forces a light value for every base colour. These three
    // describe something that does NOT follow the theme — the app-store badges,
    // the nuclear slide-over, the geo sidebar — so the light block restates
    // them. Assumed-invariant is not invariant: this asserts the values match.
    const invariant = ['--solid', '--on-solid', '--on-solid-dim'];
    for (const k of invariant) {
      expect(base.get(k), `${k} is missing from the base block`).toBeTruthy();
      expect(light.get(k), `${k} differs between the themes`).toBe(base.get(k));
    }
  });

  it('never introduces a colour that exists only in the light theme', () => {
    // The mirror of the rule above: a token defined only under [data-theme]
    // is undefined in the un-stamped default, which is what most viewers get.
    const orphan = [...light.keys()].filter((k) => !base.has(k));
    expect(orphan, `light-only tokens, undefined in the default theme: ${orphan.join(', ')}`).toEqual([]);
  });

  it('declares every token it uses', () => {
    const used = new Set<string>();
    for (const m of CSS.matchAll(/var\((--[\w-]+)/g)) used.add(m[1]!);
    const undeclared = [...used].filter((k) => !base.has(k) && !light.has(k) && !ai.has(k));
    expect(undeclared, `var() references nothing declares: ${undeclared.join(', ')}`).toEqual([]);
  });

  it('carries a ten-step type scale, so a page cannot invent a size', () => {
    // Seven until 2026-09-18, when three display steps were added for the
    // eleven sites written above the old top. `the_type_scale_reaches_display_sizes`
    // holds their values and their reason; this holds the set.
    const steps = [
      '--fs-micro', '--fs-label', '--fs-body', '--fs-value', '--fs-title',
      '--fs-head', '--fs-hero', '--fs-display-sm', '--fs-display', '--fs-display-lg',
    ];
    const missing = steps.filter((s) => !base.has(s));
    expect(missing, `type scale incomplete: ${missing.join(', ')}`).toEqual([]);

    // Strictly ascending — a scale with a flat or reversed step is two names
    // for one size, which is how 24 distinct sizes happened in the first place.
    const px = steps.map((s) => parseFloat(base.get(s)!));
    for (let i = 1; i < px.length; i += 1) {
      expect(px[i], `${steps[i]} (${px[i]}px) must exceed ${steps[i - 1]} (${px[i - 1]}px)`).toBeGreaterThan(px[i - 1]!);
    }
  });

  it('gives the AI surface its own instrument palette without inventing tokens', () => {
    expect(ai.size).toBeGreaterThan(8);
    const unknown = [...ai.keys()].filter((k) => !base.has(k));
    expect(
      unknown,
      `[data-surface="ai"] sets tokens nothing else declares — a typo here is silent: ${unknown.join(', ')}`,
    ).toEqual([]);
  });

  it('keeps money semantics identical on the AI surface', () => {
    // Green and red mean price direction platform-wide. A surface that
    // restyles them teaches the operator a second vocabulary for the one
    // thing that must never be ambiguous.
    //
    // F-106: this asserted the ABSENCE of the keys, which delivers the opposite
    // of the intent. A key the AI scope does not declare is inherited from the
    // document's theme, so the light theme handed this dark surface its own
    // light-theme green — 3.33:1 on the AI surface's ground, and a *different*
    // green from the one the dark dashboard uses, which is the second
    // vocabulary this test exists to prevent. Asserting the VALUE is the same
    // statement and the true one: these are the dark theme's, because this
    // surface's ground is the dark theme's.
    for (const token of ['--bull', '--bear', '--gain', '--loss', '--warn', '--info']) {
      expect(ai.get(token), `${token} must be declared on the AI surface`).toBeDefined();
      expect(
        ai.get(token),
        `${token} must carry the dark theme's value on the AI surface, or a green number means two things`,
      ).toBe(base.get(token));
    }
  });

  it('gives each density tier the same tokens, only retuned', () => {
    // A tier that sets a token the others do not is a page that changes shape
    // depending on which ancestor won, which is the bug this mechanism exists
    // to avoid. Promax restates the default deliberately, so it is the set.
    for (const [name, tier] of [['ultra', ultra], ['comfortable', comfortable]] as const) {
      const unknown = [...tier.keys()].filter((k) => !base.has(k));
      expect(unknown, `[data-density="${name}"] invents ${unknown.join(', ')}`).toEqual([]);
      const missing = [...promax.keys()].filter((k) => !tier.has(k));
      expect(missing, `[data-density="${name}"] is missing ${missing.join(', ')}`).toEqual([]);
    }
  });

  it('orders the tiers, and keeps the headline figure from collapsing', () => {
    const px = (m: Map<string, string>, k: string) => parseFloat(m.get(k)!);
    for (const step of ['--fs-body', '--pad-card', '--pad-row', '--gap-grid']) {
      expect(px(ultra, step), `${step} must be tightest in ultra`).toBeLessThan(px(promax, step));
      expect(px(comfortable, step), `${step} must be loosest in comfortable`).toBeGreaterThan(px(promax, step));
    }
    // Padding buys the rows; the hero figure is what the screen is about and
    // must not pay for them. It may shrink, but nothing like as much.
    const padShrink = 1 - px(ultra, '--pad-row') / px(promax, '--pad-row');
    const heroShrink = 1 - px(ultra, '--fs-hero') / px(promax, '--fs-hero');
    expect(heroShrink).toBeLessThan(padShrink / 3);
  });

  it('keeps density and palette independent', () => {
    // A density tier that set a colour would mean "denser" also meant
    // "different colour", and the two would stop composing.
    for (const [name, tier] of [['ultra', ultra], ['comfortable', comfortable], ['promax', promax]] as const) {
      const colours = [...tier].filter(([, v]) => isColour(v)).map(([k]) => k);
      expect(colours, `[data-density="${name}"] sets colours: ${colours.join(', ')}`).toEqual([]);
    }
  });

  it('declares every token the pages and components reference', () => {
    // The half that was missing. index.css was internally consistent while 33
    // call sites elsewhere named roles that exist nowhere; a var() with no
    // value and no fallback is dropped, so the CSS looks deliberate and the
    // browser does something else.
    const unresolved: string[] = [];
    const walk = (dir: string): void => {
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        const full = join(dir, entry.name);
        if (entry.isDirectory()) walk(full);
        else if (/\.(ts|tsx|css)$/.test(entry.name)) {
          const raw = readFileSync(full, 'utf8');
          // Comments are prose. A rule that reads `var(--x)` out of an
          // explanatory sentence reports the documentation of the defect.
          const text = raw
            .replace(/\/\*[\s\S]*?\*\//g, ' ')
            .replace(/(^|[^:])\/\/.*$/gm, '$1');
          for (const line of text.split('\n')) {
            for (const m of line.matchAll(/var\((--[\w-]+)\s*([,)])/g)) {
              if (m[2] === ',') continue; // a stated fallback is a decision
              const name = m[1]!;
              if (!base.has(name) && !light.has(name) && !ai.has(name)) {
                unresolved.push(`${relative(SRC, full)}: ${name}`);
              }
            }
          }
        }
      }
    };
    walk(SRC);
    expect(
      [...new Set(unresolved)].sort(),
      `these name a CSS custom property index.css declares nowhere, so the declaration is dropped and the element inherits:\n  ${[...new Set(unresolved)].sort().join('\n  ')}`,
    ).toEqual([]);
  });

  it('ignores a token name that is built at runtime', () => {
    // The boundary, asserted rather than assumed: `var(--dur-fast)` in a
    // template literal is one token at a time and none of them is visible to a
    // static scan, so the scan must not invent a name from the prefix.
    const built = 'var(--dur-${name}) var(--fs-micro)';
    const found = [...built.matchAll(/var\((--[\w-]+)\s*([,)])/g)].map((m) => m[1]!);
    expect(found).toEqual(['--fs-micro']);
  });

  it('declares motion durations so reduced-motion can zero them centrally', () => {
    for (const t of ['--dur-fast', '--dur-base', '--dur-slow', '--ease-out']) {
      expect(base.has(t), `${t} missing`).toBe(true);
    }
    expect(CSS).toContain('prefers-reduced-motion');
    // And the rule must actually zero the declared durations, not merely exist.
    expect(CSS).toMatch(/--dur-fast:\s*0/);
  });
});

/**
 * ── F-38: the palette's own pairs, measured rather than asserted ─────────────
 *
 * `hub_a11y.test.ts` has done exactly this computation since it was written —
 * for the hub's private palette (`src/hub/a11yContrast.ts`), which reads
 * `index.css` nowhere. `--text-faint` was consumed by 40 page files and 0 hub
 * files, so the one contrast gate in the repository measured a palette the
 * pages do not use, and the app-wide palette shipped **35 pairs under 4.5:1**:
 * light 19, dark 9, the AI surface 7. The worst were `--text-faint` 3.65:1 and
 * `--gain`/money 3.65:1 on the `--sunken` well, in the sizes the same file sets
 * to `--fs-label` 11.5px and `--fs-micro` 10.5px — far under WCAG's 18.66px
 * large-text threshold, so the 3:1 allowance did not apply to any of them.
 *
 * The gate existed and passed because it measured the wrong palette. This is
 * the same computation pointed at the palette every page actually uses, using
 * the helper that already existed.
 */
describe('F-38 — every text token clears AA on every surface it can land on', () => {
  const TEXT_TOKENS = [
    '--text-strong', '--text', '--text-dim', '--text-muted', '--text-faint',
    '--gain', '--loss', '--warn', '--accent', '--link',
    // F-101: the list above is the palette's TEXT tokens, and it was not the
    // whole set of tokens this platform renders words in. These carry the
    // service-health labels on /system-status, the model badge on the AI
    // surface, and price direction in the books — all of them text, none of
    // them measured. `unmeasured is absent, never zero`: the gate reported 0
    // failures over a set it had never looked at. --ok was 3.85:1 on the light
    // ground before this line existed.
    '--ok', '--degraded', '--failed', '--ai-model', '--bull', '--bear',
    // F-106: `--info` has existed in both themes since the palette was written
    // and was never in this list — the same shape as the line above it. It
    // measures 10.04:1 in the dark theme and 4.94:1 in the light one, so the
    // token was fine; the gate was simply not looking at it. A token nobody
    // measures is a token that cannot fail.
    '--info',
    // F-109: `--focus` is the ring colour and call sites ALSO use it as ink —
    // `/wallet`'s KYC link and `/superadmin`'s Admin Panel were rendering it at
    // 4.05:1 on the light well. A token that is used as text is a text token,
    // whether or not it was named after a ring.
    '--focus',
  ];
  const SURFACES = ['--bg', '--surface', '--raised', '--sunken', '--surface-hover'];

  /**
   * Resolve a token the way the cascade does: a scoped block that does not
   * redeclare it inherits the base value, which is why the AI surface's money
   * colours are the base ones and why this cannot simply skip a missing key.
   */
  const palette = (scoped: Map<string, string>) => (name: string): string => {
    // One hop of `var()` is followed, because a palette that reads its ground
    // from a single named token is a better palette than one that repeats the
    // literal — and `--bg` on the AI surface does exactly that (F-100), so a
    // gate that refused the indirection would be refusing the fix. More than
    // one hop, or a reference to a token no theme declares, still throws: this
    // measures hex, and a pair it cannot measure is a pair that cannot fail.
    const seen = new Set<string>();
    let current = name;
    for (;;) {
      const raw = scoped.get(current) ?? base.get(current);
      if (raw === undefined) throw new Error(`${current} is declared in no theme block`);
      const ref = /^var\(\s*(--[a-z0-9-]+)\s*\)$/i.exec(raw.trim());
      if (!ref) {
        const m = /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.exec(raw);
        if (!m) throw new Error(`${current} is ${raw}; this gate measures hex colours only`);
        return raw;
      }
      const pointed = ref[1]!;
      if (seen.has(pointed)) throw new Error(`${current} is circular through ${pointed}`);
      seen.add(pointed);
      current = pointed;
      if (seen.size > 2) throw new Error(`${current} resolves through more than one var() hop`);
    }
  };

  const themes: Array<[string, Map<string, string>]> = [
    [':root, [data-theme="dark"]', base],
    ['[data-theme="light"]', light],
    ['[data-surface="ai"]', ai],
  ];

  /**
   * ── F-106: a scope that is dark in both themes must declare its own hues ──
   *
   * The gate above resolves a token a scoped block does not declare from the
   * base palette. That is right for a scope that has no opinion: `[data-density]`
   * blocks change measures and inherit colour. It is wrong for
   * `[data-surface="ai"]`, which DOES have an opinion — its ground is
   * `--ai-ground`, the same near-black in both themes. For a token it declines
   * to declare, the value that actually reaches the element is the one the
   * document's theme chose, so in the light theme this surface rendered light
   * green and light red on its own dark ground: `--gain` 3.33:1, `--loss`
   * 3.35:1, `--warn` 3.35:1, `--bull` 3.33:1, `--bear` 3.32:1.
   *
   * The ratio gate could not see it, because the ratio it computed was base's
   * dark green on the AI surface's dark ground — the correct pair for a
   * question nobody had asked. So this asserts the DECLARATION, which is the
   * property that was actually false, and it names the token that is missing
   * rather than the ratio that is right by accident.
   */
  it('[data-surface="ai"] declares every text token it can paint', () => {
    const missing = TEXT_TOKENS.filter((token) => !ai.has(token));
    expect(
      missing,
      `this scope is dark in both themes, so a token it inherits is a token the ` +
        `LIGHT theme can hand it. Declare these in the [data-surface="ai"] block:\n  ` +
        missing.join('\n  '),
    ).toEqual([]);
  });

  it.each(themes)('%s: no token on any surface is below the floor', (_themeName, scoped) => {
    const value = palette(scoped);
    const failures: string[] = [];
    for (const token of TEXT_TOKENS) {
      for (const surface of SURFACES) {
        if (token === surface) continue;
        const ratio = contrastRatio(value(token), value(surface));
        if (ratio < TEXT_FLOOR) {
          failures.push(`${token} ${value(token)} on ${surface} ${value(surface)} = ${ratio.toFixed(2)}:1`);
        }
      }
    }
    expect(
      failures,
      `these token pairs cannot reach ${TEXT_FLOOR}:1 wherever they are used at body size:\n  ${failures.join('\n  ')}`,
    ).toEqual([]);
  });

  /**
   * ── F-105: ink ON a fill, and ink on a TINT of it ─────────────────────────
   *
   * The gate above measures text tokens against the five GROUNDS. It does not
   * measure the two ways this platform puts text on something that is not a
   * ground, and both had shipped broken:
   *
   *   a SOLID semantic fill with its on-colour. `--on-danger` existed and was
   *   never checked; the other two hues had no on-colour at all, so call sites
   *   reached for literals — `#fff` on `--accent` (2.3:1), `#fde68a` on `--warn`
   *   (1.5:1 in the dark theme, because --warn is bright there and dark in
   *   Light, so a single literal cannot be right in both).
   *
   *   a TINTED fill with an ink of the same hue — 34 sites shipped as
   *   `{ bg: 'var(--loss)', color: 'var(--loss)' }`, text and ground the same
   *   value, a flat 1.00:1 in every theme. Reaching for a literal cannot work
   *   either: the tint is translucent, so what it composites to depends on what
   *   is underneath it — which is why this composites before it measures.
   *
   * So both are measured here, and the tint one is measured the way a browser
   * renders it: composite the alpha over each ground, then check the ink.
   */
  const ON_FILL: Array<[string, string]> = [
    ['--on-danger', '--loss'],
    ['--on-gain', '--gain'],
    ['--on-warn', '--warn'],
    ['--accent-ink', '--accent'],
  ];
  // `--accent-soft` is the ONE tint in the palette, and it is here because it is
  // the one that can carry its own ink: the gold `--link` has headroom on every
  // ground, so a 12 % gold wash over it still clears the floor. The three
  // semantic hues were tried and removed — light `--gain` is 4.65:1 on its bare
  // worst ground and `--loss` 4.61, `--warn` 4.62, so a tint of any alpha down
  // to 0.010 pushes them under 4.5. This list is what remains after that
  // measurement, and 34 chips whose fill WAS the ink are now `--raised` panels.
  const ON_TINT: Array<[string, string]> = [
    ['--link', '--accent-soft'],
  ];

  /** `rgba(r, g, b, a)` over a hex, as the browser composites it. */
  const over = (rgba: string, hex: string): string => {
    const m = /rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)/.exec(rgba);
    expect(m, `${rgba} is not an rgba() tint`).not.toBeNull();
    const a = Number(m![4]);
    const base = /^#([0-9a-fA-F]{6})$/.exec(hex)![1]!;
    const ch = [0, 2, 4].map((i) => {
      const under = parseInt(base.slice(i, i + 2), 16);
      return Math.round(Number(m![1 + i / 2]) * a + under * (1 - a));
    });
    return '#' + ch.map((v) => v.toString(16).padStart(2, '0')).join('');
  };

  it.each([
    [':root, [data-theme="dark"]', base],
    ['[data-theme="light"]', light],
    ['[data-surface="ai"]', ai],
  ] as Array<[string, Map<string, string>]>)(
    '%s: ink on a solid fill, and ink on a tint of itself, both clear the floor',
    (themeName, scoped) => {
      const val = (name: string): string => {
        const raw = scoped.get(name) ?? base.get(name);
        expect(raw, `${name} is declared in no palette`).toBeTruthy();
        // One hop, because the AI surface's --bg is `var(--ai-ground)` — the
        // canvas token — and a gate that could not see through that would be
        // refusing the F-100 fix rather than measuring it.
        const ref = /^var\(\s*(--[a-z0-9-]+)\s*\)$/i.exec(raw!.trim());
        if (!ref) return raw!;
        const pointed = scoped.get(ref[1]!) ?? base.get(ref[1]!);
        expect(pointed, `${name} points at ${ref[1]}, declared in no palette`).toBeTruthy();
        return pointed!;
      };
      const failures: string[] = [];

      for (const [ink, fill] of ON_FILL) {
        const ratio = contrastRatio(val(ink), val(fill));
        if (ratio < TEXT_FLOOR) {
          failures.push(`${ink} ${val(ink)} on the solid ${fill} ${val(fill)} = ${ratio.toFixed(2)}:1`);
        }
      }

      // A tint lands on a ground, so it is measured on all five.
      for (const [ink, tint] of ON_TINT) {
        for (const ground of SURFACES) {
          const composed = over(val(tint), val(ground));
          const ratio = contrastRatio(val(ink), composed);
          if (ratio < TEXT_FLOOR) {
            failures.push(
              `${ink} ${val(ink)} on ${tint} over ${ground} (renders ${composed}) = ${ratio.toFixed(2)}:1`,
            );
          }
        }
      }

      expect(
        failures,
        `in the ${themeName} palette these pairs cannot reach ${TEXT_FLOOR}:1 where they are used at body size:\n  ${failures.join('\n  ')}`,
      ).toEqual([]);
    },
  );

  it('the instrument can fail — the other theme’s ink on this ground is caught', () => {
    // The gate above is a loop over a list; if the list, the helper or the
    // floor were mis-wired it would pass on any palette at all, and "the
    // palette is AA" would be an assertion rather than a measurement. The
    // defect class this file exists for is *one theme's ink landing on the
    // other theme's ground*, so the control is proved against exactly that
    // rather than against a literal hex: the base (dark) palette's brightest
    // text, measured on the light palette's raised surface.
    const crossTheme = contrastRatio(base.get('--text-strong')!, light.get('--surface')!);
    expect(
      crossTheme,
      'the dark palette’s strongest text scores as legible on the light palette’s surface — either index.css stopped overriding one of these in [data-theme="light"], or this gate cannot see the difference',
    ).toBeLessThan(TEXT_FLOOR);
    // and the same pair measured inside its own theme must pass, so the check
    // above cannot be satisfied by the helper collapsing to a constant.
    expect(contrastRatio(base.get('--text-strong')!, base.get('--surface')!)).toBeGreaterThanOrEqual(TEXT_FLOOR);
  });
});

/**
 * ── F-43: the neutral ramp is a variable, and it stays one ───────────────────
 *
 * ~500 call sites across 43 files are written against Tailwind's stock neutral
 * families. `tailwind.config.ts` re-aims all five of them at one ramp, and that
 * ramp was eleven fixed hex values — a dark palette whatever theme was on. On
 * the light theme's ground, `text-slate-100` resolved to the ramp's own step 100
 * — the DARK palette's brightest ink — which is **1.09:1**. The page title and
 * the account balance, invisible, for any user
 * whose OS is in light mode — and `ThemeContext` resolves stored preference →
 * OS preference → dark, so it is the default state for most desktops.
 *
 * The ramp now reads `--slate-*-rgb`, declared per theme and inverted in light,
 * so one step keeps one role and no call site had to be edited. These rules are
 * what stops it becoming a literal again: the failure mode was not a wrong
 * colour, it was a colour that could not move.
 */
describe('F-43 — the neutral ramp follows the theme', () => {
  const CONFIG = readFileSync(resolve(__dirname, '../../tailwind.config.ts'), 'utf8');
  const STEPS = ['50', '100', '200', '300', '400', '500', '600', '700', '800', '900', '950'];
  const FAMILIES = ['slate', 'gray', 'zinc', 'neutral', 'stone'];

  /** A `--slate-N-rgb` triplet as the hex a role token can be compared with. */
  const tripletToHex = (triplet: string): string =>
    '#' +
    triplet
      .trim()
      .split(/\s+/)
      .map((n) => Number(n).toString(16).padStart(2, '0'))
      .join('');

  it('declares every step as a triplet in every theme, so alpha still composes', () => {
    for (const [themeName, scoped] of [
      ['base', base],
      ['light', light],
    ] as Array<[string, Map<string, string>]>) {
      for (const step of STEPS) {
        const v = scoped.get(`--slate-${step}-rgb`);
        expect(v, `--slate-${step}-rgb is missing from the ${themeName} palette`).toBeDefined();
        expect(
          v!.trim().split(/\s+/).map(Number).every((n) => Number.isInteger(n) && n >= 0 && n <= 255),
          `--slate-${step}-rgb in ${themeName} is ${v}, not three 0-255 channels`,
        ).toBe(true);
      }
    }
  });

  it('points every neutral family at the variable, never at a literal', () => {
    for (const family of FAMILIES) {
      // `slate: ramp,` — one declaration shared by all five names, so they
      // cannot drift apart the way five copies of the same ramp would.
      expect(CONFIG, `${family} is not mapped to the shared ramp`).toMatch(
        new RegExp(`^\\s*${family}:\\s*ramp,\\s*$`, 'm'),
      );
    }
    // And the shared declaration itself must be variables throughout.
    const rampBody = /const ramp = \{([\s\S]*?)\} as const;/.exec(CONFIG);
    expect(rampBody, 'tailwind.config.ts has no `const ramp` declaration').not.toBeNull();
    const body = rampBody![1]!;
    expect(body).toContain('rgb(var(--slate-500-rgb) / <alpha-value>)');
    expect(body).not.toMatch(/#[0-9a-fA-F]{6}/);
  });

  it('gives each step the value of the role it stands for', () => {
    // The ramp is a second copy of the palette: `--slate-500-rgb` has to carry
    // what `--text-muted` carries, or "text-slate-500 means muted" is only true
    // until someone edits one of them. This is the pairing, asserted.
    const roles: Record<string, string[]> = {
      '50': ['--text-strong'], '100': ['--text-strong'],
      '200': ['--text'], '300': ['--text'],
      '400': ['--text-dim'],
      '500': ['--text-muted'],
      '600': ['--text-faint'], '700': ['--text-faint'],
      '800': ['--raised'], '900': ['--surface'], '950': ['--bg'],
    };
    // F-102: the AI surface is in this list because it was not, and that is
    // exactly how it shipped without a ramp. It declared every role token and
    // none of the eleven triplets, so `text-slate-300` inside it resolved to the
    // ACTIVE THEME's ramp — the light one, under Light — and painted #23211c on
    // a #101318 canvas. Measured on /pattern-detector: the navigation labels at
    // 1.16:1. Two palettes out of three being checked is the shape of a gap.
    for (const [themeName, scoped] of [
      ['light', light],
      ['base', base],
      ['[data-surface="ai"]', ai],
    ] as Array<[string, Map<string, string>]>) {
      for (const [step, names] of Object.entries(roles)) {
        const got = tripletToHex(scoped.get(`--slate-${step}-rgb`)!);
        for (const name of names) {
          // One hop of var() for `--bg`, which the AI surface reads from
          // --ai-ground so that the canvas and the tokens above it cannot drift.
          const raw = (scoped.get(name) ?? base.get(name))!;
          const ref = /^var\(\s*(--[a-z0-9-]+)\s*\)$/i.exec(raw.trim());
          const want = (ref ? (base.get(ref[1]!) ?? scoped.get(ref[1]!))! : raw).toLowerCase();
          expect(got, `in the ${themeName} palette slate-${step} is ${got} but ${name} is ${want}`).toBe(want);
        }
      }
    }
  });

  /**
   * ── F-104: the legacy `terminal-*` chrome family reads the palette ─────────
   *
   * `tailwind.config.ts` declared `terminal: { bg, surface, raised, border,
   * muted }` as five hex literals. In the dark theme those literals happened to
   * be exactly the dark palette's values, so the family looked correct; under
   * the light theme `bg-terminal-raised` kept painting #1a1e24 while the ink on
   * it followed the theme — measured at 1.04:1 on /wallet, 1.05 on
   * /sub-accounts and /auto-heal, 1.12 on /docs.
   *
   * The family is mapped to rgb triplets for one reason the slate ramp already
   * demonstrates: four of its 80 uses carry an alpha modifier (`/60`, `/50`),
   * and Tailwind cannot apply one to a bare `var()`. So the triplets exist, and
   * they carry the same value as the role they stand for — asserted here for
   * every palette, because a triplet that drifts from its role IS a second
   * palette, which is the defect this file exists to prevent.
   */
  it('the terminal chrome family reads the palette in every theme', () => {
    // The config must not go back to literals: that is what made a light page
    // keep a dark panel.
    const config = readFileSync(resolve(__dirname, '../../tailwind.config.ts'), 'utf8');
    const family = config.match(/terminal:\s*\{([^}]*)\}/);
    expect(family, 'no terminal family in tailwind.config.ts').not.toBeNull();
    const body = family![1]!;
    expect(body).not.toMatch(/#[0-9a-fA-F]{3,8}/);
    for (const [key, token] of [
      ['bg', '--bg-rgb'], ['surface', '--surface-rgb'], ['raised', '--raised-rgb'],
      ['border', '--border-rgb'], ['muted', '--surface-hover-rgb'],
    ] as Array<[string, string]>) {
      expect(body, `terminal.${key} should resolve ${token}`).toContain(`rgb(var(${token}) / <alpha-value>)`);
    }
  });

  /** `rgba(r, g, b, a)` over a hex, as the browser composites it. */
  const composite = (rgba: string, hex: string): string => {
    const m = /rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)/.exec(rgba)!;
    const a = Number(m[4]);
    const under = [0, 2, 4].map((i) => parseInt(hex.slice(1 + i, 3 + i), 16));
    return '#' + [0, 1, 2].map((i) => Math.round(Number(m[1 + i]) * a + under[i]! * (1 - a)).toString(16).padStart(2, '0')).join('');
  };

  it('each surface triplet carries its role token in every palette', () => {
    const pairs: Array<[string, string]> = [
      ['--bg-rgb', '--bg'],
      ['--surface-rgb', '--surface'],
      ['--raised-rgb', '--raised'],
      ['--border-rgb', '--border'],
      ['--border-strong-rgb', '--border-strong'],
      ['--surface-hover-rgb', '--surface-hover'],
    ];
    // `--bg` on the AI surface is `var(--ai-ground)`, so the reference is
    // resolved one hop exactly as `palette()` does for the contrast gate.
    const resolve = (scoped: Map<string, string>, name: string): string => {
      const raw = (scoped.get(name) ?? base.get(name))!;
      const ref = /^var\(\s*(--[a-z0-9-]+)\s*\)$/i.exec(raw.trim());
      return (ref ? (scoped.get(ref[1]!) ?? base.get(ref[1]!))! : raw).toLowerCase();
    };
    for (const [themeName, scoped] of [
      ['light', light], ['base', base], ['[data-surface="ai"]', ai],
    ] as Array<[string, Map<string, string>]>) {
      for (const [triplet, role] of pairs) {
        const got = tripletToHex(scoped.get(triplet)!);
        // `--border` on the AI surface is a translucent gold, so there is no
        // hex to compare against — the triplet is that value composited over
        // --surface, which is what a card edge sits on. Computed here rather
        // than trusted: this asserts the declaration, not a copy of it.
        const raw = resolve(scoped, role);
        const tint = /rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)/.exec(raw);
        const want = tint ? composite(raw, resolve(scoped, '--surface')) : raw;
        expect(got, `in the ${themeName} palette ${triplet} is ${got} but ${role} is ${want}`).toBe(want);
      }
    }
  });

  it('the ramp is inverted between themes, not merely repeated', () => {
    // A ramp that "follows the theme" by being identical in both is the defect
    // in a new costume. Every text step has to move.
    for (const step of ['100', '200', '300', '400', '500', '600', '700']) {
      expect(
        base.get(`--slate-${step}-rgb`),
        `slate-${step} is the same value in both themes — it cannot be following the theme`,
      ).not.toBe(light.get(`--slate-${step}-rgb`));
    }
  });
});
