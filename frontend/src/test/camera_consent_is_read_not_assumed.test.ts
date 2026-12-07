import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it, vi, beforeEach } from 'vitest';

vi.mock('../hooks/useApi', () => ({ api: { get: vi.fn(), post: vi.fn(), delete: vi.fn() } }));
import { api } from '../hooks/useApi';
import { readCameraConsent, grantCameraConsent, revokeCameraConsent } from '../lib/cameraConsent';

const m = api as unknown as { get: ReturnType<typeof vi.fn>; post: ReturnType<typeof vi.fn>; delete: ReturnType<typeof vi.fn> };

describe('camera consent is read from the stored record', () => {
  beforeEach(() => { m.get.mockReset(); m.post.mockReset(); m.delete.mockReset(); });

  it('reads granted from the server', async () => {
    m.get.mockResolvedValue({ data: { camera: { allowed: true, reason: '' }, privacy_note: 'note', retention_days: 365 } });
    expect(await readCameraConsent()).toMatchObject({ granted: true, retentionDays: 365, privacyNote: 'note' });
    expect(m.get).toHaveBeenCalledWith('/privacy/consent');
  });

  it('an unreadable record is not consent', async () => {
    m.get.mockRejectedValue(new Error('network'));
    const c = await readCameraConsent();
    expect(c.granted).toBe(false);
    expect(c.reason).toMatch(/could not be read/);
  });

  it('grants and revokes through the routes', async () => {
    m.post.mockResolvedValue({ data: { allowed: true } });
    m.delete.mockResolvedValue({ data: { revoked: true } });
    await grantCameraConsent('session');
    expect(m.post).toHaveBeenCalledWith('/privacy/consent/camera', { scope: 'session' });
    expect(await revokeCameraConsent()).toBe(true);
    expect(m.delete).toHaveBeenCalledWith('/privacy/consent/camera');
  });

  it('the scanner no longer hard-codes consent', () => {
    const src = fs.readFileSync(
      path.resolve(__dirname, '../components/intelligence/VisualIntelligenceWorkspaces.tsx'),
      'utf8',
    );
    expect(src).not.toMatch(/consented:\s*true/);
    expect(src).toMatch(/readCameraConsent/);
  });
});
