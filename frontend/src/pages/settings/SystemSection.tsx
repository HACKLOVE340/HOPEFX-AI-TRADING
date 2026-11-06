// settings/SystemSection.tsx — Admin-only system configuration
import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../../hooks/useApi';
import type { SystemSettings } from './types';
import { Card, SectionHeader, Field, Input, Select, Toggle, Button, Divider, SaveBar } from './ui';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { Settings } from 'lucide-react';

const DEFAULT: SystemSettings = {
  data_refresh_interval: 30,
  max_open_positions: 10,
  session_timeout_minutes: 60,
  log_level: 'info',
  enable_paper_trading: true,
  enable_live_trading: false,
  maintenance_mode: false,
  rate_limit_per_minute: 60,
  cache_ttl_seconds: 300,
  backup_enabled: true,
  backup_frequency: 'daily',
};

const SystemSection: React.FC = () => {
  const [form, setForm] = useState<SystemSettings>(DEFAULT);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState('');
  const [backupRunning, setBackupRunning] = useState(false);
  const [backupMsg, setBackupMsg] = useState('');
  const [healthData, setHealthData] = useState<Record<string, unknown> | null>(null);
  const [healthErr, setHealthErr] = useState('');
  const [loadFailed, setLoadFailed] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    setLoadFailed(false);
    api.get<SystemSettings>('/admin/settings/system')
      .then((r) => setForm({ ...DEFAULT, ...r.data }))
      .catch((err: unknown) => {
        console.warn('[Settings/System] load:', err);
        // Platform-wide settings, saved wholesale. DEFAULT carries
        // enable_live_trading: false and max_open_positions: 10 — a failed GET
        // followed by any edit would push those over the real configuration.
        setLoadFailed(true);
      })
      .finally(() => setLoading(false));

    api.get<Record<string, unknown>>('/health')
      .then((r) => { setHealthData(r.data); setHealthErr(''); })
      .catch((err: unknown) => setHealthErr(extractApiError(err, 'Health check unavailable')));
  }, []);

  useEffect(() => { load(); }, [load]);

  const update = useCallback((patch: Partial<SystemSettings>) =>
    setForm((prev) => ({ ...prev, ...patch })), []);

  const handleSave = async () => {
    setSaving(true); setError('');
    try {
      await api.post('/admin/settings/system', form);
      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    } catch (err: unknown) {
      setError(extractApiError(err, 'Failed to save system settings.'));
    } finally { setSaving(false); }
  };

  const triggerBackup = async () => {
    setBackupRunning(true); setBackupMsg('');
    try {
      await api.post('/admin/backup/trigger');
      setBackupMsg('Backup started successfully.');
    } catch { setBackupMsg('Backup failed to start.'); }
    finally { setBackupRunning(false); }
  };

  if (loading) return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', color: 'var(--text-muted)', padding: 'var(--space-20)' }}>
      <div style={{ width: 18, height: 18, border: '2px solid var(--border-strong)', borderTopColor: 'var(--link)', borderRadius: '50%', animation: 'spin 0.7s linear infinite' }} />
      Loading system settings…
    </div>
  );

  if (loadFailed) return (
    <div>
      <SectionHeader icon={<Settings size={18} aria-hidden />} title="System" description="Platform-wide configuration. Changes affect all users." />
      <ErrorBanner message="Couldn't load the system configuration. Nothing has been changed — saving now would push default values, including disabling live trading, over the real settings." />
      <div style={{ marginTop: 'var(--space-14)' }}>
        <Button variant="secondary" onClick={load}>Retry</Button>
      </div>
    </div>
  );

  return (
    <div>
      <SectionHeader icon={<Settings size={18} aria-hidden />} title="System" description="Platform-wide configuration. Changes affect all users." />

      {/* Health overview */}
      {healthErr && <ErrorBanner message={healthErr} onDismiss={() => setHealthErr('')} />}
      {healthData && (
        <Card>
          <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-14)' }}>System Health</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(160px,1fr))', gap: 'var(--space-10)' }}>
            {Object.entries(healthData).slice(0, 6).map(([k, v]) => (
              <div key={k} style={{ background: 'var(--surface)', borderRadius: 8, padding: '10px 14px', border: '1px solid var(--border)' }}>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-4)' }}>{k.replace(/_/g, ' ')}</div>
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>{String(v)}</div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Trading engine */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-4)' }}>Trading Engine</h3>
        <Toggle id="paper-trading" label="Enable paper trading" description="Allow users to trade with simulated funds." checked={form.enable_paper_trading} onChange={(v) => update({ enable_paper_trading: v })} />
        <Toggle id="live-trading" label="Enable live trading" description="Allow users to execute real-money trades." checked={form.enable_live_trading} onChange={(v) => update({ enable_live_trading: v })} />
        <Toggle id="maintenance" label="Maintenance mode" description="Block all trading and show a maintenance banner to users." checked={form.maintenance_mode} onChange={(v) => update({ maintenance_mode: v })} />
        <Divider />
        <Field label="Max open positions per user">
          <Input type="number" min={1} max={100} value={form.max_open_positions} onChange={(e) => update({ max_open_positions: Number(e.target.value) })} />
        </Field>
      </Card>

      {/* Performance */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-4)' }}>Performance</h3>
        <Field label="Data refresh interval (seconds)" description="How often the dashboard polls for new data.">
          <Input type="number" min={5} max={300} value={form.data_refresh_interval} onChange={(e) => update({ data_refresh_interval: Number(e.target.value) })} />
        </Field>
        <Field label="Cache TTL (seconds)">
          <Input type="number" min={10} max={3600} value={form.cache_ttl_seconds} onChange={(e) => update({ cache_ttl_seconds: Number(e.target.value) })} />
        </Field>
        <Field label="Rate limit (requests per minute per user)">
          <Input type="number" min={10} max={1000} value={form.rate_limit_per_minute} onChange={(e) => update({ rate_limit_per_minute: Number(e.target.value) })} />
        </Field>
        <Field label="Session timeout (minutes)">
          <Input type="number" min={5} max={1440} value={form.session_timeout_minutes} onChange={(e) => update({ session_timeout_minutes: Number(e.target.value) })} />
        </Field>
      </Card>

      {/* Logging */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-14)' }}>Logging</h3>
        <Field label="Log level">
          <Select
            value={form.log_level}
            onChange={(e) => update({ log_level: e.target.value as SystemSettings['log_level'] })}
            options={[
              { value: 'debug',   label: 'Debug — verbose, all events' },
              { value: 'info',    label: 'Info — standard operations' },
              { value: 'warning', label: 'Warning — anomalies only' },
              { value: 'error',   label: 'Error — failures only' },
            ]}
          />
        </Field>
      </Card>

      {/* Backup */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-4)' }}>Backup</h3>
        <Toggle id="backup-enabled" label="Automated backups" description="Automatically back up the database on schedule." checked={form.backup_enabled} onChange={(v) => update({ backup_enabled: v })} />
        {form.backup_enabled && (
          <>
            <Divider />
            <Field label="Backup frequency">
              <Select
                value={form.backup_frequency}
                onChange={(e) => update({ backup_frequency: e.target.value as SystemSettings['backup_frequency'] })}
                options={[
                  { value: 'hourly', label: 'Hourly' },
                  { value: 'daily',  label: 'Daily' },
                  { value: 'weekly', label: 'Weekly' },
                ]}
              />
            </Field>
          </>
        )}
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', marginTop: 'var(--space-12)' }}>
          <Button variant="secondary" size="sm" onClick={triggerBackup} loading={backupRunning}>
            Run backup now
          </Button>
          {backupMsg && (
            <span style={{ fontSize: 'var(--fs-body)', color: backupMsg.includes('success') ? 'var(--gain)' : 'var(--loss)' }}>
              {backupMsg}
            </span>
          )}
        </div>
      </Card>

      <SaveBar onSave={handleSave} saving={saving} saved={saved} error={error} />
    </div>
  );
};

export default SystemSection;
