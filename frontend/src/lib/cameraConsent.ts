/**
 * The operator's stored, revocable camera consent (`api/privacy_consent.py`,
 * `ai/privacy/durable_store.py`). Read, never assumed: an unreadable record is
 * no consent. Superadmin only on the server; any other role reads as refused.
 */
import { api } from '../hooks/useApi';

export interface CameraConsent {
  granted: boolean;
  reason: string;
  privacyNote: string;
  retentionDays: number | null;
}

export async function readCameraConsent(): Promise<CameraConsent> {
  try {
    const { data } = await api.get('/privacy/consent');
    const camera = data?.camera ?? {};
    return {
      granted: camera.allowed === true,
      reason: typeof camera.reason === 'string' ? camera.reason : '',
      privacyNote: typeof data?.privacy_note === 'string' ? data.privacy_note : '',
      retentionDays: typeof data?.retention_days === 'number' ? data.retention_days : null,
    };
  } catch {
    return {
      granted: false,
      reason: 'camera consent could not be read, and an unreadable permission is not a granted one',
      privacyNote: '',
      retentionDays: null,
    };
  }
}

export async function grantCameraConsent(scope: 'session' | 'until_revoked' = 'session'): Promise<boolean> {
  const { data } = await api.post('/privacy/consent/camera', { scope });
  return data?.allowed === true;
}

export async function revokeCameraConsent(): Promise<boolean> {
  const { data } = await api.delete('/privacy/consent/camera');
  return data?.revoked === true;
}
