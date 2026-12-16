/**
 * AI Command Center carries no theatre — ported from the October branch's
 * ai_command_center_operates_live.test.tsx (source-truth half only).
 *
 * October split /intelligence into 21 routed workspaces under pages/intelligence/;
 * main kept one page (pages/AIIntelligence.tsx) and already removed the price,
 * drift and R theatre (ai_pages_show_no_fake_live_figures.test.ts). What was still
 * there: the Instrument selector offered "GC JUN26" and "GC options", a futures
 * contract and an options chain the platform has no feed for (the page's own
 * Futures row says "No futures feed is connected"). This file checks the page's
 * CODE (comments stripped, since headers name the retired literals on purpose).
 *
 * Not ported: October's LIVE_SWEEP block (needs a running backend and the
 * routed workspaces, saved views and truth-class legend main does not have).
 */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const THEATRE_LITERALS = [
  '2,381.40', 'TRD-20418', 'FUT-0097', 'OPT-0000', 'GC JUN26', 'GC options',
  'LEAKAGE CHECK PASS', 'DRIFT 0.18', '1.84 R', '8.6%', '+0.42R',
  'MODEL CONSENSUS 82%', 'data 1.2s ago', 'Illustrative layout only',
];

const source = readFileSync(resolve(__dirname, '../pages/AIIntelligence.tsx'), 'utf8');
const codeOnly = source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');

describe('AI Command Center — source truth', () => {
  it('carries none of the hardcoded theatre literals in its code', () => {
    const offenders = THEATRE_LITERALS.filter((literal) => codeOnly.includes(literal));
    expect(offenders, `theatre still in the console's code: ${offenders.join(' | ')}`).toEqual([]);
  });

  it('names unmeasured values as such', () => {
    expect(codeOnly).toMatch(/Unavailable|Unmeasured|not connected/);
  });

  it('keeps the safety posture: no order verbs', () => {
    for (const verb of ['place order', 'submit_order', 'execute_order', 'live trading enabled']) {
      expect(source.toLowerCase(), `AIIntelligence must not contain "${verb}"`).not.toContain(verb);
    }
  });
});
