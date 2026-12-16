/**
 * /docs may not advertise a model result the repository's own evidence refutes.
 *
 * DocsPage said "66.4% OOS accuracy" (twice) and that online learning "updates the
 * model hourly". The README and AGENTS.md record the opposite: the clean
 * out-of-sample investigation found no demonstrated edge (OOS AUC 0.499), the
 * XGBoost artifact is quarantined and not promoted for serving, and hourly
 * learning is off by default (ML_HOURLY_ENABLED=false). A performance claim on a
 * trading platform is not decoration.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

const SRC = readFileSync(join(__dirname, '..', 'pages', 'DocsPage.tsx'), 'utf8');

describe('the docs page claims no model edge', () => {
  it('states no accuracy figure for the model', () => {
    expect(SRC).not.toMatch(/\d+(\.\d+)?% OOS accuracy/i);
  });
  it('does not claim the model retrains hourly', () => {
    expect(SRC).not.toMatch(/updates the model hourly/i);
  });
  it('says plainly that no edge is demonstrated', () => {
    expect(SRC).toMatch(/no demonstrated (out-of-sample )?edge/i);
  });
});
