import { describe, expect, it } from 'vitest';

import { fmtUSD } from '../pages/Dashboard';

describe('Dashboard money formatting', () => {
  it('renders negative zero as a neutral zero balance', () => {
    expect(fmtUSD(-0)).toBe('$0.00');
  });
});
