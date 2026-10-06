import { describe, expect, it } from 'vitest';

import { dataLayerApi } from '../hooks/useApi';

describe('server feed-status frontend contract', () => {
  it('exposes the dedicated feed-status request separately from feed inventory', () => {
    expect(typeof dataLayerApi.feedStatus).toBe('function');
    expect(dataLayerApi.feedStatus).not.toBe(dataLayerApi.feeds);
  });
});
