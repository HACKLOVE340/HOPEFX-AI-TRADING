// superadmin/SystemHealthSection.tsx
// Service health, backups, scheduled jobs, API key audit
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import { EmptyState } from '../../components/EmptyState';
import {
  SectionCard, StatusBadge, ActionBtn, KpiTile,
  ErrorState, LoadingRows, ConfirmDialog,
} from './ui';
import type { ServiceStatus, BackupRecord, ScheduledJob } from './types';
import { asArray, extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { AlarmClock, Brain, CheckCircle2, Database, KeyRound, Package, Plug, Save, Settings, TrendingUp, Wrench, XCircle, Zap } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
const fmtDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';

const fmtDuration = (ms: number) =>
  ms < 1000 ? `${ms}ms` : ms < 60000 ? `${(ms / 1000).toFixed(1)}s` : `${(ms / 60000).toFixed(1)}m`;

const SERVICE_ICONS: Record<string, LucideIcon> = {
  database:   Database,
  redis:      Zap,
  broker:     TrendingUp,
  ml_engine:  Brain,
  websocket:  Plug,
  celery:     Settings,
};

interface ApiKey {
  key_id: string;
  user_id: string;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  last_used: string | null;
  active: boolean;
}

const SystemHealthSection: React.FC = () => {
  const [services, setServices]   = useState<ServiceStatus[]>([]);
  const [backups, setBackups]     = useState<BackupRecord[]>([]);
  const [jobs, setJobs]           = useState<ScheduledJob[]>([]);
  const [apiKeys, setApiKeys]     = useState<ApiKey[]>([]);
  const [loading, setLoading]     = useState(true);
  const [error, setError]         = useState('');
  const [busy, setBusy]           = useState<string | null>(null);
  const [msg, setMsg]             = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [tab, setTab]             = useState<'services' | 'backups' | 'jobs' | 'apikeys'>('services');
  const [backupType, setBackupType] = useState<'full' | 'incremental' | 'snapshot'>('incremental');
  const [revokeConfirm, setRevokeConfirm] = useState<string | null>(null);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [sRes, bRes, jRes, kRes] = await Promise.all([
        superadminApi.serviceStatuses(),
        superadminApi.infraBackups(),
        superadminApi.infraScheduledJobs(),
        superadminApi.infraApiKeys(),
      ]);
      if (!mountedRef.current) return;
      setServices(asArray(sRes.data, 'services'));
      setBackups(asArray(bRes.data, 'backups'));
      setJobs(asArray(jRes.data, 'jobs'));
      setApiKeys(asArray(kRes.data.api_keys ?? kRes.data.keys ?? kRes.data));
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load system health data'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 15 s while the tab is active — live operational data.
  usePolling(load, 15_000);

  const triggerBackup = async () => {
    setBusy('backup'); setMsg('');
    try {
      await superadminApi.infraTriggerBackup(backupType);
      setMsgOk(true);
      setMsg(`${backupType} backup triggered`);
      setTimeout(load, 1500);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Backup trigger failed'));
    } finally { setBusy(null); }
  };

  const jobAction = async (jobId: string, action: 'trigger' | 'pause' | 'resume') => {
    setBusy(jobId); setMsg('');
    try {
      if (action === 'trigger') await superadminApi.triggerJob(jobId);
      else if (action === 'pause') await superadminApi.pauseJob(jobId);
      else await superadminApi.resumeJob(jobId);
      setMsgOk(true);
      setMsg(`Job ${jobId} ${action}d`);
      await load();
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, `Job ${action} failed`));
    } finally { setBusy(null); }
  };

  const revokeKey = async (keyId: string) => {
    setBusy(keyId); setMsg('');
    try {
      await superadminApi.infraRevokeApiKey(keyId, 'Revoked by superadmin');
      setApiKeys(prev => prev.map(k => k.key_id === keyId ? { ...k, active: false } : k));
      setMsgOk(true);
      setMsg('API key revoked');
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Revoke failed'));
    } finally { setBusy(null); setRevokeConfirm(null); }
  };

  if (loading) return <LoadingRows rows={6} />;
  if (error)   return <ErrorState message={error} onRetry={load} />;

  const healthyServices = services.filter(s => s.status === 'healthy').length;
  const downServices    = services.filter(s => s.status === 'down').length;
  const activeJobs      = jobs.filter(j => j.status === 'active').length;
  const activeKeys      = apiKeys.filter(k => k.active).length;

  return (
    <>

      {revokeConfirm && (
        <ConfirmDialog
          title="Revoke API Key"
          message="This API key will be immediately invalidated. Any integrations using it will stop working."
          confirmLabel="Revoke Key"
          danger
          onConfirm={() => revokeKey(revokeConfirm)}
          onCancel={() => setRevokeConfirm(null)}
        />
      )}

      <ActionBanner message={msg} ok={msgOk} onDismiss={() => setMsg('')} />

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-14)', marginBottom: 'var(--space-20)' }}>
        <KpiTile label="Healthy Services" value={`${healthyServices}/${services.length}`} icon={<CheckCircle2 size={18} aria-hidden />} accent={downServices > 0 ? 'var(--loss)' : 'var(--gain)'} />
        <KpiTile label="Down Services" value={downServices} icon={<XCircle size={18} aria-hidden />} accent={downServices > 0 ? 'var(--loss)' : 'var(--gain)'} />
        <KpiTile label="Active Jobs" value={activeJobs} icon={<AlarmClock size={18} aria-hidden />} accent='var(--focus)' />
        <KpiTile label="Active API Keys" value={activeKeys} icon={<KeyRound size={18} aria-hidden />} accent="var(--ai-model)" />
      </div>

      <div style={{ display: 'flex', gap: 'var(--space-4)', marginBottom: 'var(--space-16)', flexWrap: 'wrap' }}>
        {(['services', 'backups', 'jobs', 'apikeys'] as const).map(t => (
          <button key={t} onClick={() => setTab(t)} style={{
            background: tab === t ? 'var(--raised)' : 'transparent',
            border: `1px solid ${tab === t ? 'var(--text-muted)' : 'var(--raised)'}`,
            borderRadius: 8, color: tab === t ? 'var(--text-strong)' : 'var(--text-muted)',
            padding: '7px 14px', fontSize: 'var(--fs-body)', cursor: 'pointer',
          }}>
            {{ services: `Services (${services.length})`, backups: `Backups (${backups.length})`, jobs: `Jobs (${jobs.length})`, apikeys: `API Keys (${apiKeys.length})` }[t]}
          </button>
        ))}
        <ActionBtn label="Refresh" onClick={load} accent="var(--text-muted)" size="sm" style={{ marginLeft: 'auto' }} />
      </div>

      {tab === 'services' && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 'var(--space-14)' }}>
          {services.map(svc => (
            <div key={svc.name} style={{
              background: 'var(--surface)', border: `1px solid ${svc.status === 'healthy' ? 'rgb(var(--gain-rgb) / 0.2)' : svc.status === 'down' ? 'var(--loss)' : 'var(--border-strong)'}`,
              borderRadius: 12, padding: '16px 18px',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-10)' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                  <span style={{ fontSize: 'var(--fs-title)'}}>{(() => { const I = SERVICE_ICONS[svc.name] ?? Wrench; return <I size="1em" aria-hidden />; })()}</span>
                  <span style={{ fontWeight: 700, fontSize: 'var(--fs-body)', textTransform: 'capitalize' }}>{svc.name.replace(/_/g, ' ')}</span>
                </div>
                <StatusBadge status={svc.status} />
              </div>
              <div style={{ display: 'flex', gap: 'var(--space-16)', fontSize: 'var(--fs-body)'}}>
                <div>
                  <div style={{ color: 'var(--text-faint)', marginBottom: 'var(--space-2)' }}>Latency</div>
                  <div style={{ color: svc.latency_ms > 500 ? 'var(--loss)' : svc.latency_ms > 100 ? 'var(--warn)' : 'var(--gain)', fontWeight: 700 }}>
                    {svc.latency_ms}ms
                  </div>
                </div>
                <div>
                  <div style={{ color: 'var(--text-faint)', marginBottom: 'var(--space-2)' }}>Last Check</div>
                  <div style={{ color: 'var(--text-muted)' }}>{fmtDate(svc.last_check)}</div>
                </div>
              </div>
              {svc.error && (
                <div style={{ marginTop: 'var(--space-8)', fontSize: 'var(--fs-label)', color: 'var(--loss)', background: 'color-mix(in srgb, var(--loss) 5%, var(--surface))', padding: '4px 8px', borderRadius: 4 }}>
                  {svc.error}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {tab === 'backups' && (
        <>
          <SectionCard title="Trigger Backup" icon={<Save size={18} aria-hidden />} accent="var(--gain)">
            <div style={{ display: 'flex', gap: 'var(--space-12)', alignItems: 'center', flexWrap: 'wrap' }}>
              {(['full', 'incremental', 'snapshot'] as const).map(t => (
                <button key={t} onClick={() => setBackupType(t)} style={{
                  background: backupType === t ? 'var(--accent-soft)' : 'var(--surface)',
                  border: `1px solid ${backupType === t ? 'var(--link)' : 'var(--border-strong)'}`,
                  borderRadius: 8, color: backupType === t ? 'var(--link)' : 'var(--text-muted)',
                  padding: '7px 16px', fontSize: 'var(--fs-body)', cursor: 'pointer', textTransform: 'capitalize',
                }}>
                  {t}
                </button>
              ))}
              <ActionBtn label="Trigger Backup" onClick={triggerBackup} loading={busy === 'backup'} accent="var(--gain)" />
            </div>
          </SectionCard>

          <SectionCard title="Backup History" icon={<Package size={18} aria-hidden />} accent='var(--focus)' noPad>
            {backups.length === 0 ? (
              <EmptyState compact icon={Save} title="No backups found" description="Database and config backups will appear here once scheduled jobs run." />
            ) : (
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
                <thead>
                  <tr>
                    {['Backup ID', 'Type', 'Status', 'Size', 'Created'].map(h => (
                      <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)' }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {backups.map(b => (
                    <tr key={b.backup_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                      <td style={{ padding: '10px 16px', fontFamily: 'monospace', fontSize: 'var(--fs-label)', color: 'var(--link)' }}>{b.backup_id}</td>
                      <td style={{ padding: '10px 16px', textTransform: 'capitalize', color: 'var(--text-dim)' }}>{b.type}</td>
                      <td style={{ padding: '10px 16px' }}><StatusBadge status={b.status} /></td>
                      <td style={{ padding: '10px 16px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{b.size_mb.toFixed(1)} MB</td>
                      <td style={{ padding: '10px 16px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(b.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </SectionCard>
        </>
      )}

      {tab === 'jobs' && (
        <SectionCard title="Scheduled Jobs" icon={<AlarmClock size={18} aria-hidden />} accent="var(--warn)" noPad>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr>
                {['Job', 'Schedule', 'Status', 'Last Run', 'Duration', 'Actions'].map(h => (
                  <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {jobs.map(job => (
                <tr key={job.job_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '10px 16px' }}>
                    <div style={{ fontWeight: 600, fontSize: 'var(--fs-body)'}}>{job.name}</div>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', fontFamily: 'monospace' }}>{job.job_id}</div>
                  </td>
                  <td style={{ padding: '10px 16px', fontFamily: 'monospace', fontSize: 'var(--fs-label)', color: 'var(--ai-model)' }}>{job.schedule}</td>
                  <td style={{ padding: '10px 16px' }}><StatusBadge status={job.status} /></td>
                  <td style={{ padding: '10px 16px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(job.last_run)}</td>
                  <td style={{ padding: '10px 16px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>
                    {job.last_duration_ms ? fmtDuration(job.last_duration_ms) : '—'}
                  </td>
                  <td style={{ padding: '10px 16px' }}>
                    <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                      <ActionBtn label="Run" onClick={() => jobAction(job.job_id, 'trigger')} loading={busy === job.job_id} accent="var(--gain)" size="sm" />
                      {job.status === 'active'
                        ? <ActionBtn label="Pause" onClick={() => jobAction(job.job_id, 'pause')} loading={busy === job.job_id} accent="var(--warn)" size="sm" />
                        : <ActionBtn label="Resume" onClick={() => jobAction(job.job_id, 'resume')} loading={busy === job.job_id} accent='var(--focus)' size="sm" />
                      }
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </SectionCard>
      )}

      {tab === 'apikeys' && (
        <SectionCard title="API Key Audit" icon={<KeyRound size={18} aria-hidden />} accent="var(--ai-model)" noPad
          subtitle="Cross-user API key inventory — revoke compromised keys immediately">
          {apiKeys.length === 0 ? (
            <EmptyState compact icon={KeyRound} title="No API keys found" description="Platform API keys will appear here once created." />
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
              <thead>
                <tr>
                  {['Key', 'User', 'Scopes', 'Created', 'Last Used', 'Active', 'Actions'].map(h => (
                    <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)', whiteSpace: 'nowrap' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {apiKeys.map(k => (
                  <tr key={k.key_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '10px 16px' }}>
                      <div style={{ fontFamily: 'monospace', fontSize: 'var(--fs-body)', color: 'var(--ai-model)' }}>{k.prefix}…</div>
                      <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{k.name}</div>
                    </td>
                    <td style={{ padding: '10px 16px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', fontFamily: 'monospace' }}>{k.user_id.slice(0, 12)}…</td>
                    <td style={{ padding: '10px 16px', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{k.scopes?.join(', ') || 'all'}</td>
                    <td style={{ padding: '10px 16px', fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>{fmtDate(k.created_at)}</td>
                    <td style={{ padding: '10px 16px', fontSize: 'var(--fs-body)', color: k.last_used ? 'var(--text-dim)' : 'var(--text-faint)' }}>{fmtDate(k.last_used)}</td>
                    <td style={{ padding: '10px 16px' }}>
                      <span style={{ color: k.active ? 'var(--gain)' : 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 700 }}>
                        {k.active ? 'Active' : 'Revoked'}
                      </span>
                    </td>
                    <td style={{ padding: '10px 16px' }}>
                      {k.active && (
                        <ActionBtn
                          label="Revoke"
                          onClick={() => setRevokeConfirm(k.key_id)}
                          loading={busy === k.key_id}
                          accent="var(--loss)"
                          size="sm"
                        />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SectionCard>
      )}
    </>
  );
};

export default SystemHealthSection;
