/**
 * F-103 — no dark palette literal where a role belongs.
 *
 * The dark theme's colours had been written into components as hex literals:
 * `#334155` (slate-700) for borders, `#475569` as a muted ink, `#374151` as a
 * switch off-state, plus state colours from the dark ramp (`#431407`, `#05200e`,
 * `#166534`, `#f87171`, `#60a5fa*`, `#26a17b*`). In the light theme those sites
 * painted a dark ground, a near-black border or a dark hover flash — six of
 * them in imperative `onMouseEnter` writes, which is the shape a static style
 * scan misses. `audit-2026-10/codemod_theme_literals.py` converts them by role
 * and this gate stops the next one.
 *
 * What is NOT a defect here: Tailwind palette *utilities*
 * (`text-slate-400`, `bg-slate-800/90`). `tailwind.config.ts` remaps the whole
 * neutral ramp — five stock family names — onto `--slate-*-rgb`, so those
 * classes already follow the theme (F-43), and the third test below is the
 * control on that mechanism: if the remap is ever removed, the utilities become
 * dark literals again and this file says so.
 *
 * A literal inside a comment is not a site (two comments describe the
 * conversion). Pin entries are checked in both directions — a pinned literal
 * that disappears is a lost decision, not a cleanup.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { resolve, join } from 'node:path';

const SRC = resolve(__dirname, '..');

/** literal -> the role it must not stand in for. Mirrors the codemod's map. */
const LITERALS: Record<string, string> = {
  '#334155': 'slate-700 — use var(--border-strong) (or var(--text-muted) as an ink)',
  '#33415518': 'slate-700 at 9 % — use rgb(var(--slate-700-rgb) / 0.09)',
  '#374151': 'gray-700 switch off-state — use var(--border-strong)',
  '#475569': 'slate-600 ink — use var(--text-dim)',
  '#431407': 'warm dark — use the warn veil over --surface',
  '#05200e': 'gain dark — use the gain veil over --surface',
  '#166534': 'gain border — use var(--gain)',
  '#f87171': 'loss light — use var(--loss)',
  'rgba(248,113,113,0.1)': 'loss veil — use rgb(var(--loss-rgb) / 0.10)',
  '#60a5fa1a': 'link at 10 % — use rgb(var(--link-rgb) / 0.10)',
  '#60a5fa3a': 'link at 23 % — use rgb(var(--link-rgb) / 0.23)',
  '#26a17b22': 'Tether veil — use color-mix over var(--coin-usdt)',
  '#26a17b': 'Tether green — use var(--coin-usdt)',
};

/** relative path -> literal -> why it stays. */
export const PINNED: Record<string, Record<string, string>> = {
  'components/GlobalAttackMap.tsx': {
    '#1e293b': 'Leaflet popup chrome over the dark basemap; the tiles are the ground',
    '#334155': 'popup border — same chrome',
    '#f1f5f9': 'popup ink — same chrome',
  },
  'pages/AIIntelligence.tsx': {
    '#20304a': 'AI command-centre glass panel — a deliberate dark surface',
    '#253552': 'same panel family (control chip)',
    '#21334d': 'same panel family (grid line)',
    '#2a4164': 'same panel family (workspace frame)',
    '#1a3157': 'same panel family (nested group)',
  },
  'components/intelligence/VisualIntelligenceWorkspaces.tsx': {
    '#20304a': 'the same command-centre panel, shared with the workspaces',
  },
  'hub/SurfaceView.tsx': {
    'rgba(16,26,44,.92)': 'hub hull — a surface, not text',
    'rgba(11,19,34,.92)': 'hub hull, second stop of the same gradient',
  },
  'components/CandleChart.tsx': {
    '#334155': 'lightweight-charts price for the dark branch — a canvas config cannot '
      + 'read var(); the `isDark ?` picks the theme',
    '#cbd5e1': 'the light branch of the same decision',
    '#475569': 'chart textColor for the light branch — same canvas rule',
  },
  'hub/a11yContrast.ts': {
    '#475569': 'an evidence registry: the known-bad class value with the contrast it '
      + 'measured. Replacing it would corrupt the audit table',
  },
  'features/chart-bot/utils/design-tokens.ts': {
    '#fbbf24': 'chart-bot canvas palette table (mid-conversion: the roles are tokens, '
      + 'the panel greys are not) — a canvas cannot read var()',
  },
  'features/chart-bot/types/nuclear.ts': {
    '#fbbf24': 'the chart-bot palette types — same canvas constraint',
  },
};

/** Blank out comments, preserving offsets and line breaks. */
export function withoutComments(text: string): string {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '))
    .replace(/\/\/[^\n]*/g, (m) => ' '.repeat(m.length));
}

/** Literals from LITERALS present in this text's code and not pinned for it. */
export function offenders(rel: string, raw: string): string[] {
  const text = withoutComments(raw);
  const pinned = PINNED[rel] ?? {};
  const hits: string[] = [];
  for (const [literal, why] of Object.entries(LITERALS)) {
    if (!text.includes(literal)) continue;
    if (literal in pinned) continue;
    hits.push(`${literal} (${why})`);
  }
  return hits;
}

function files(dir: string, out: string[] = []): string[] {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) files(path, out);
    else if (/\.tsx?$/.test(path) && !path.includes(`${'/'}test/`)) out.push(path);
  }
  return out;
}

describe('theme literals', () => {
  it('no file paints a dark palette literal outside the pinned set', () => {
    const violations: string[] = [];
    for (const file of files(SRC)) {
      const rel = file.slice(SRC.length + 1);
      for (const hit of offenders(rel, readFileSync(file, 'utf8'))) violations.push(`${rel}: ${hit}`);
    }
    expect(violations, `dark literal where a token belongs:\n  ${violations.join('\n  ')}`).toEqual([]);
  });

  it('every pin is still in place — a pin that vanished is a lost decision', () => {
    const missing: string[] = [];
    for (const [rel, literals] of Object.entries(PINNED)) {
      const text = readFileSync(resolve(SRC, rel), 'utf8');
      for (const literal of Object.keys(literals)) {
        if (!text.includes(literal)) missing.push(`${rel}: ${literal} is gone — re-point or re-decide the pin`);
      }
    }
    expect(missing, `pinned literal missing:\n  ${missing.join('\n  ')}`).toEqual([]);
  });

  it('the neutral ramp is still a variable, so the utilities cannot go dark again', () => {
    const config = readFileSync(resolve(SRC, '..', 'tailwind.config.ts'), 'utf8');
    // five stock family names share one ramp declaration (F-43)
    for (const family of ['slate', 'gray', 'zinc', 'neutral', 'stone']) {
      expect(config, `${family} must read the themed ramp`).toMatch(
        new RegExp(`${family}:\\s*ramp`),
      );
    }
    expect(config).toMatch(/50:\s*'rgb\(var\(--slate-50-rgb\) \/ <alpha-value>\)'/);
    expect(config).toMatch(/950:\s*'rgb\(var\(--slate-950-rgb\) \/ <alpha-value>\)'/);
    // and the role families' ink steps read their own tokens (F-108)
    expect(config).toMatch(/300:\s*'rgb\(var\(--gain-rgb\) \/ <alpha-value>\)'/);
    expect(config).toMatch(/700:\s*'rgb\(var\(--loss-rgb\) \/ <alpha-value>\)'/);
    // terminal surfaces read roles, not the five literals they held before F-104
    expect(config).toMatch(/raised:\s*'rgb\(var\(--raised-rgb\) \/ <alpha-value>\)'/);
  });

  it('the check can fail — code is caught, a comment is not, and a pin is per file', () => {
    expect(offenders('pages/Anything.tsx', "background: '#334155'")).toEqual([
      "#334155 (slate-700 — use var(--border-strong) (or var(--text-muted) as an ink))",
    ]);
    expect(offenders('pages/Anything.tsx', 'borderColor = "#475569"')).toEqual([
      '#475569 (slate-600 ink — use var(--text-dim))',
    ]);
    expect(offenders('pages/Anything.tsx', "background: 'var(--raised)'")).toEqual([]);
    expect(offenders('pages/Anything.tsx', '// we used #431407 here before the fix')).toEqual([]);
    expect(offenders('pages/Anything.tsx', '#20304a')).toEqual([]);
    expect(offenders('pages/AIIntelligence.tsx', '#20304a')).toEqual([]);
  });
});
