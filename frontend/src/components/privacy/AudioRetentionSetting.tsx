/**
 * Superadmin audio retention (owner decision 2026-11-30): None (timing only,
 * the default) / 30 days / 1 year. Stored and enforced on the server
 * (`ai/privacy/audio_retention.py`, purge job `audio_retention_purge`). The
 * radio shows what the server stored, never an optimistic guess. Anyone the
 * server refuses sees nothing.
 */
import React, { useEffect, useState } from 'react';
import { api } from '../../hooks/useApi';

type Policy = 'none' | '30_days' | '1_year';

const OPTIONS: { value: Policy; label: string; detail: string }[] = [
  { value: 'none', label: 'None', detail: 'Timing only. No audio is kept. (Default)' },
  { value: '30_days', label: '30 days', detail: 'Clips are deleted after 30 days.' },
  { value: '1_year', label: '1 year', detail: 'Clips are deleted after one year.' },
];

const AudioRetentionSetting: React.FC = () => {
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [note, setNote] = useState('');
  const [hidden, setHidden] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let live = true;
    api.get('/privacy/consent')
      .then(({ data }) => {
        if (!live) return;
        const r = data?.audio_retention;
        if (!r || !OPTIONS.some((o) => o.value === r.policy)) { setHidden(true); return; }
        setPolicy(r.policy);
        setNote(typeof r.privacy_note === 'string' ? r.privacy_note : '');
      })
      .catch(() => { if (live) setHidden(true); });
    return () => { live = false; };
  }, []);

  if (hidden || policy === null) return null;

  const choose = async (next: Policy) => {
    if (next === policy || saving) return;
    setSaving(true);
    setError('');
    try {
      const { data } = await api.put('/privacy/consent/audio-retention', { policy: next });
      if (OPTIONS.some((o) => o.value === data?.policy)) setPolicy(data.policy);
    } catch {
      setError('Audio retention was not saved. The previous setting is still in force.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <fieldset
      aria-describedby="audio-retention-note"
      aria-busy={saving}
      style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 'var(--space-14)', margin: 0 }}
    >
      <legend style={{ fontWeight: 700, color: 'var(--text)', padding: '0 var(--space-4)' }}>Audio retention</legend>
      <p id="audio-retention-note" style={{ color: 'var(--text-muted)', marginTop: 0, lineHeight: 1.5, maxWidth: '65ch' }}>{note}</p>
      {OPTIONS.map((o) => (
        <label
          key={o.value}
          style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', minHeight: 44, cursor: saving ? 'wait' : 'pointer' }}
        >
          <input
            type="radio"
            name="audio-retention"
            value={o.value}
            aria-label={`${o.label}: ${o.detail}`}
            checked={policy === o.value}
            disabled={saving}
            onChange={() => void choose(o.value)}
          />
          <span><strong>{o.label}</strong> <span style={{ color: 'var(--text-muted)' }}>{o.detail}</span></span>
        </label>
      ))}
      {error && <p role="alert" style={{ color: 'var(--loss)', marginBottom: 0 }}>{error}</p>}
    </fieldset>
  );
};

export default AudioRetentionSetting;
