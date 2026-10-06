import { describe, expect, it, vi } from 'vitest';

import { api, securityFixesApi } from '../hooks/useApi';

describe('security fixes API contract', () => {
  it('sends the endpoint field expected by the approval backend', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { status: 'awaiting_approval' } });
    await securityFixesApi.approve('/api/trading/order');
    expect(post).toHaveBeenCalledWith('/security/fixes/approve', {
      endpoint: '/api/trading/order',
    });
    post.mockRestore();
  });

  it('sends the endpoint field expected by the decline backend', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { status: 'declined' } });
    await securityFixesApi.decline('/api/trading/order', 'unsafe');
    expect(post).toHaveBeenCalledWith('/security/fixes/decline', {
      endpoint: '/api/trading/order',
      reason: 'unsafe',
    });
    post.mockRestore();
  });

  it('requires the scan payload the backend model expects', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { status: 'queued' } });
    const payload = {
      endpoint: '/api/trading/order',
      code: 'dangerous code',
      severity: 'high' as const,
      rule: 'manual',
    };
    await securityFixesApi.scan(payload);
    expect(post).toHaveBeenCalledWith('/security/fixes/scan', payload);
    post.mockRestore();
  });
});
