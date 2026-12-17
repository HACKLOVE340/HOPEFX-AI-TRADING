/**
 * /intelligence (AI Command Center) may not show a control that changes nothing.
 *
 * Measured 2026-12-16: the header's Workspace, Instrument, Timeframe and Session
 * selectors were MiniSelects without onChange, which cycled their own label and
 * told nobody; the filter chips, the "View:" toggle and "Save view" set state no
 * other code read (or had no handler at all). Each looked operable and did
 * nothing (hopefx-dead-controls). Read from source, because the page needs a
 * dozen live reads to render.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = readFileSync(join(__dirname, '..', 'pages', 'AIIntelligence.tsx'), 'utf8');

describe('the command center has no dead controls', () => {
  it('every MiniSelect is wired to state', () => {
    const uses = SRC.match(/<MiniSelect\b[^>]*\/>/g) ?? [];
    expect(uses.length).toBeGreaterThan(0);
    for (const u of uses) expect(u, u).toMatch(/onChange=\{/);
    // and the component cannot be used decoratively again
    expect(SRC).not.toMatch(/onChange\?: \(next: string\) => void/);
  });

  it('no selector offers a choice nothing consumes', () => {
    expect(SRC).not.toMatch(/label="Timeframe"/);
    expect(SRC).not.toMatch(/label="Session"/);
  });

  it('no button without a handler, and no state that is set but never read', () => {
    expect(SRC).not.toMatch(/>Save view</);
    for (const name of ['activeChips', 'savedView']) {
      const reads = SRC.split(name).length - 1;
      expect(reads, name).toBe(0);
    }
  });
});
