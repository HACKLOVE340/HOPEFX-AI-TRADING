/** T0-05 (owner decision 2026-11-27): the provenance of a performance figure is read, never defaulted. */
import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { provenanceOf, PROVENANCE_LABEL } from '../lib/performanceProvenance';
import { GENERAL_RISK_WARNING } from '../lib/riskDisclosure';

describe('provenanceOf', () => {
  it('accepts only the three stated sources', () => {
    expect(provenanceOf('backtest')).toBe('backtest');
    expect(provenanceOf('paper')).toBe('paper');
    expect(provenanceOf('live_verified')).toBe('live_verified');
    for (const v of [undefined, null, '', 'live', 'verified', 1, {}]) expect(provenanceOf(v)).toBeNull();
    expect(PROVENANCE_LABEL.paper).toBe('Paper trading');
  });
});

describe('the interim copy-trading notice is the existing general risk warning, not new wording', () => {
  it('Terms and Risk Disclosure reads the same shared text', () => {
    const terms = readFileSync(resolve(__dirname, '../pages/TermsAndRiskDisclosure.tsx'), 'utf8');
    expect(terms).toContain('GENERAL_RISK_WARNING');
    expect(GENERAL_RISK_WARNING).toMatch(/^TRADING FOREIGN EXCHANGE, COMMODITIES, AND DERIVATIVES ON MARGIN/);
  });
});
