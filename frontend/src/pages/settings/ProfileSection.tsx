// settings/ProfileSection.tsx — Profile & account identity settings
import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../../hooks/useApi';
import { useStore } from '../../store';
import type { ProfileSettings } from './types';
import { TIMEZONES, LANGUAGES } from './types';
import { Field, Input, Select, Toggle, Card, SectionHeader, SaveBar, Button } from './ui';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { Eye, Globe, Library, Mail, Rocket, User } from 'lucide-react';
const DEFAULT: ProfileSettings = {
  username: '', email: '', bio: '', avatar_url: '',
  website: '', is_public: true, timezone: 'UTC', language: 'en',
};

export function withProfileDefaults(raw: unknown): ProfileSettings {
  const src = (raw && typeof raw === 'object') ? raw as Record<string, unknown> : {};
  const out: ProfileSettings = { ...DEFAULT };
  for (const key of Object.keys(DEFAULT) as (keyof ProfileSettings)[]) {
    const v = src[key];
    if (v !== null && v !== undefined && typeof v === typeof DEFAULT[key]) {
      (out as unknown as Record<string, unknown>)[key] = v;
    }
  }
  return out;
}

const ProfileSection: React.FC = () => {
  const navigate = useNavigate();
  const user = useStore((s) => s.user);
  const setAuth = useStore((s) => s.setAuth);
  const token = useStore((s) => s.token);

  const [form, setForm] = useState<ProfileSettings>(DEFAULT);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState('');
  const [avatarPreview, setAvatarPreview] = useState('');
  const [loadFailed, setLoadFailed] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    setLoadFailed(false);
    api.get<ProfileSettings>('/profiles/me')
      .then((r) => {
        // The API sends null for unset fields (bio, website, avatar_url), and a
        // plain spread let null replace each default, so `form.bio.length`
        // threw and /settings crashed. Only defined, non-null values override.
        const data = withProfileDefaults(r.data);
        setForm(data);
        setAvatarPreview(data.avatar_url || '');
      })
      .catch((err: unknown) => {
        console.warn('[Settings/Profile] load failed:', err);
        // Seeding username/email from the store used to make this look like a
        // loaded profile while bio, website and avatar_url stayed at DEFAULT.
        // Save posts those four fields, so the user's bio and website would be
        // blanked and is_public reset.
        setLoadFailed(true);
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const update = useCallback((patch: Partial<ProfileSettings>) =>
    setForm((prev) => ({ ...prev, ...patch })), []);

  const handleSave = async () => {
    setSaving(true);
    setError('');
    try {
      await api.put('/profiles/me', {
        bio: form.bio,
        avatar_url: form.avatar_url,
        website: form.website,
        is_public: form.is_public,
      });
      // Persist timezone/language to user preferences endpoint
      await api.post('/settings/preferences', {
        timezone: form.timezone,
        language: form.language,
      }).catch(() => {/* non-fatal */});

      // Refresh user in store if username changed
      if (user && token) {
        const me = await api.get('/auth/me').catch(() => null);
        if (me?.data) setAuth(token, me.data);
      }

      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    } catch (err: unknown) {
      setError(extractApiError(err, 'Failed to save profile.'));
    } finally {
      setSaving(false);
    }
  };

  if (loading) return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', color: 'var(--text-muted)', padding: 'var(--space-20)' }}>
      <div style={{ width: 18, height: 18, border: '2px solid var(--border-strong)', borderTopColor: 'var(--link)', borderRadius: '50%', animation: 'spin 0.7s linear infinite' }} />
      Loading profile…
    </div>
  );

  if (loadFailed) return (
    <div>
      <SectionHeader icon={<User size={18} aria-hidden />} title="Profile" description="Your public identity and account preferences." />
      <ErrorBanner message="Couldn't load your profile. Nothing has been changed — saving now would clear your bio, website and avatar." />
      <div style={{ marginTop: 'var(--space-14)' }}>
        <Button variant="secondary" onClick={load}>Retry</Button>
      </div>
    </div>
  );

  return (
    <div>
      <SectionHeader icon={<User size={18} aria-hidden />} title="Profile" description="Your public identity and account preferences." />

      {/* Avatar */}
      <Card>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-20)' }}>
          <div style={{
            width: 72, height: 72, borderRadius: '50%', background: 'var(--surface)',
            border: '2px solid var(--border-strong)', overflow: 'hidden', flexShrink: 0,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            {avatarPreview
              ? <img src={avatarPreview} alt="avatar" style={{ width: '100%', height: '100%', objectFit: 'cover' }} onError={() => setAvatarPreview('')} />
              : <span style={{ fontSize: 'var(--fs-hero)', color: 'var(--text-faint)' }}>
                  {form.username?.[0]?.toUpperCase() ?? '?'}
                </span>
            }
          </div>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)', marginBottom: 'var(--space-4)' }}>
              {form.username || 'Your Name'}
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-10)' }}>{form.email}</div>
            <Input
              placeholder="https://example.com/avatar.jpg"
              value={form.avatar_url}
              onChange={(e) => { update({ avatar_url: e.target.value }); setAvatarPreview(e.target.value); }}
              style={{ fontSize: 'var(--fs-body)'}}
            />
          </div>
        </div>
      </Card>

      {/* Identity */}
      <Card>
        <Field label="Username">
          <Input
            value={form.username}
            onChange={(e) => update({ username: e.target.value })}
            placeholder="your_username"
            icon="@"
          />
        </Field>
        <Field label="Email address">
          <Input
            type="email"
            value={form.email}
            onChange={(e) => update({ email: e.target.value })}
            placeholder="you@example.com"
            icon={<Mail size={18} aria-hidden />}
          />
        </Field>
        <Field label="Bio" description="Shown on your public profile (max 500 chars).">
          <textarea aria-label="Tell other traders about yourself"
            value={form.bio}
            onChange={(e) => update({ bio: e.target.value })}
            maxLength={500}
            rows={3}
            placeholder="Tell other traders about yourself…"
            style={{
              width: '100%', padding: '10px 12px', background: 'var(--surface)',
              border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)',
              fontSize: 'var(--fs-body)', boxSizing: 'border-box', outline: 'none', resize: 'vertical',
              fontFamily: 'inherit',
            }}
          />
          <div style={{ textAlign: 'right', fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-4)' }}>
            {form.bio.length}/500
          </div>
        </Field>
        <Field label="Website">
          <Input
            type="url"
            value={form.website}
            onChange={(e) => update({ website: e.target.value })}
            placeholder="https://yoursite.com"
            icon={<Globe size={18} aria-hidden />}
          />
        </Field>
      </Card>

      {/* Locale */}
      <Card>
        <Field label="Timezone" description="Used for calendar events and daily summaries.">
          <Select
            value={form.timezone}
            onChange={(e) => update({ timezone: e.target.value })}
            options={TIMEZONES.map((tz) => ({ value: tz, label: tz }))}
          />
        </Field>
        <Field label="Language">
          <Select
            value={form.language}
            onChange={(e) => update({ language: e.target.value })}
            options={LANGUAGES.map((l) => ({ value: l.code, label: l.label }))}
          />
        </Field>
        <Toggle
          id="profile-public"
          label="Public profile"
          description="Allow other traders to view your profile and signals."
          checked={form.is_public}
          onChange={(v) => update({ is_public: v })}
        />
      </Card>

      <SaveBar onSave={handleSave} saving={saving} saved={saved} error={error} />

      {/* Quick actions */}
      <Card>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
          <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', letterSpacing: 1, textTransform: 'uppercase' }}>
            Quick Actions
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-10)' }}>
            <button
              onClick={() => navigate('/profile')}
              style={{
                padding: '8px 16px', borderRadius: 8,
                background: 'rgb(var(--info-rgb) / 0.1)', border: '1px solid rgb(var(--info-rgb) / 0.3)',
                color: 'var(--link)', fontSize: 'var(--fs-body)', cursor: 'pointer',
                display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)',
                fontFamily: 'inherit',
              }}
            >
              <Eye size="1em" aria-hidden /> View Public Profile
            </button>
            <button
              onClick={() => {
                localStorage.removeItem('hopefx_onboarding_complete');
                navigate('/onboarding');
              }}
              style={{
                padding: '8px 16px', borderRadius: 8,
                background: 'color-mix(in srgb, var(--ai-model) 10%, var(--surface))', border: '1px solid rgb(var(--ai-model-rgb) / 0.1)',
                color: 'var(--ai-model)', fontSize: 'var(--fs-body)', cursor: 'pointer',
                display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)',
              }}
            >
              <Rocket size="1em" aria-hidden /> Restart Onboarding
            </button>
            <a
              href="/docs"
              style={{
                padding: '8px 16px', borderRadius: 8,
                background: 'color-mix(in srgb, var(--gain) 10%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.1)',
                color: 'var(--gain)', fontSize: 'var(--fs-body)', textDecoration: 'none',
                display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)',
              }}
            >
              <Library size="1em" aria-hidden /> Documentation
            </a>
          </div>
        </div>
      </Card>
    </div>
  );
};

export default ProfileSection;
