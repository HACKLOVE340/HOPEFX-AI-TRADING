// superadmin/AlertingSection.tsx
// Alert rules, fired alerts, Prometheus status, silence controls
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  SectionCard, SeverityBadge, ActionBtn, Select, Input, Toggle,
  KpiTile, ErrorState, LoadingRows, ConfirmDialog,
} from './ui';
import type { AlertRule } from './types';
import { asArray, extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { Bell, CheckCircle2, Circle, Plus, Radio, Siren, XCircle } from 'lucide-react';
const fmtDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';

interface FiredAlert {
  rule_id: string;
  name: string;
  severity: string;
  fired_at: string;
  value?: string;
  message?: string;
}

const AlertingSection: React.FC = () => {
  const [rules, setRules]       = useState<AlertRule[]>([]);
  const [fired, setFired]       = useState<FiredAlert[]>([]);
  const [promStatus, setPromStatus] = useState<{ available: boolean; firing_alerts: number; active_rules: number } | null>(null);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [busy, setBusy]         = useState<string | null>(null);
  const [msg, setMsg]           = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [tab, setTab]           = useState<'rules' | 'fired'>('rules');
  const [showCreate, setShowCreate] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [silenceId, setSilenceId] = useState<string | null>(null);
  const [silenceDuration, setSilenceDuration] = useState('60');
  const [newRule, setNewRule]   = useState({ name: '', condition: '', severity: 'warning', channels: 'slack' });

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [rRes, fRes, pRes] = await Promise.all([
        superadminApi.alertRules(),
        superadminApi.firedAlerts(),
        superadminApi.prometheusStatus(),
      ]);
      if (!mountedRef.current) return;
      setRules(asArray(rRes.data, 'rules'));
      setFired(asArray(fRes.data.alerts ?? fRes.data.fired ?? fRes.data.history ?? fRes.data));
      setPromStatus(pRes.data);
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load alerting data'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 15 s while the tab is active — live operational data.
  usePolling(load, 15_000);

  const toggleRule = async (rule: AlertRule) => {
    setBusy(rule.rule_id); setMsg('');
    try {
      await superadminApi.updateAlertRule(rule.rule_id, { enabled: !rule.enabled });
      setRules(prev => prev.map(r => r.rule_id === rule.rule_id ? { ...r, enabled: !r.enabled } : r));
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Toggle failed'));
    } finally { setBusy(null); }
  };

  const silenceRule = async () => {
    if (!silenceId) return;
    setBusy(silenceId); setMsg('');
    try {
      await superadminApi.silenceAlert(silenceId, parseInt(silenceDuration));
      setMsgOk(true);
      setMsg(`Alert silenced for ${silenceDuration} minutes`);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Silence failed'));
    } finally { setBusy(null); setSilenceId(null); }
  };

  const createRule = async () => {
    setBusy('create'); setMsg('');
    try {
      const res = await superadminApi.createAlertRule({
        name:      newRule.name,
        condition: newRule.condition,
        severity:  newRule.severity,
        channels:  newRule.channels.split(',').map(c => c.trim()).filter(Boolean),
        enabled:   true,
      });
      // Backend returns { ok, rule }, not the bare rule — push the rule so the
      // new row has channels/severity/rule_id and doesn't crash the table.
      setRules(prev => [...prev, res.data?.rule ?? res.data]);
      setNewRule({ name: '', condition: '', severity: 'warning', channels: 'slack' });
      setShowCreate(false);
      setMsgOk(true);
      setMsg('Alert rule created');
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Create failed'));
    } finally { setBusy(null); }
  };

  const deleteRule = async (ruleId: string) => {
    setBusy(ruleId); setMsg('');
    try {
      await superadminApi.deleteAlertRule(ruleId);
      setRules(prev => prev.filter(r => r.rule_id !== ruleId));
      setMsgOk(true);
      setMsg('Rule deleted');
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Delete failed'));
    } finally { setBusy(null); setDeleteConfirm(null); }
  };

  if (loading) return <LoadingRows rows={6} />;
  if (error)   return <ErrorState message={error} onRetry={load} />;

  const criticalFired = fired.filter(f => f.severity === 'critical').length;

  return (
    <>

      {deleteConfirm && (
        <ConfirmDialog
          title="Delete Alert Rule"
          message="This alert rule will be permanently removed."
          confirmLabel="Delete"
          danger
          onConfirm={() => deleteRule(deleteConfirm)}
          onCancel={() => setDeleteConfirm(null)}
        />
      )}
      {silenceId && (
        <ConfirmDialog
          title="Silence Alert"
          message="The rule keeps evaluating; it just stops notifying until the window ends."
          confirmLabel={`Silence for ${silenceDuration} min`}
          variant="warning"
          onConfirm={silenceRule}
          onCancel={() => setSilenceId(null)}
        >
          {/* The duration was hardcoded to 60 and the state that was meant to
              change it had no control, so an operator could silence an alert
              for exactly one length of time. */}
          <label style={{ display: 'block', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
            How long
            <Select
              value={silenceDuration}
              onChange={e => setSilenceDuration(e.target.value)}
              options={[
                { value: '15',   label: '15 minutes' },
                { value: '30',   label: '30 minutes' },
                { value: '60',   label: '1 hour' },
                { value: '240',  label: '4 hours' },
                { value: '720',  label: '12 hours' },
                { value: '1440', label: '24 hours' },
              ]}
              style={{ marginTop: 'var(--space-6)' }}
            />
          </label>
        </ConfirmDialog>
      )}

      <ActionBanner message={msg} ok={msgOk} onDismiss={() => setMsg('')} />

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-14)', marginBottom: 'var(--space-20)' }}>
        <KpiTile label="Active Rules" value={rules.filter(r => r.enabled).length} icon={<Bell size={18} aria-hidden />} accent='var(--focus)' />
        <KpiTile label="Fired (24h)" value={fired.length} icon={<Siren size={18} aria-hidden />} accent={fired.length > 0 ? '#fbbf24' : '#22c55e'} />
        <KpiTile label="Critical Firing" value={criticalFired} icon={<Circle size={18} aria-hidden />} accent={criticalFired > 0 ? '#ef4444' : '#22c55e'} />
        <KpiTile label="Prometheus" value={promStatus?.available ? 'Connected' : 'Offline'} icon={<Radio size={18} aria-hidden />} accent={promStatus?.available ? '#22c55e' : '#f87171'} />
      </div>

      {/* Prometheus status */}
      {promStatus && (
        <div style={{
          background: 'var(--surface)', border: `1px solid ${promStatus.available ? 'var(--gain)' : 'var(--loss)'}`,
          borderRadius: 10, padding: '12px 16px', marginBottom: 'var(--space-16)',
          display: 'flex', alignItems: 'center', gap: 'var(--space-12)', fontSize: 'var(--fs-body)',
        }}>
          {promStatus.available ? <CheckCircle2 size={16} aria-hidden /> : <XCircle size={16} aria-hidden />}
          <span style={{ color: promStatus.available ? 'var(--gain)' : 'var(--loss)', fontWeight: 600 }}>
            Prometheus {promStatus.available ? 'connected' : 'offline'}
          </span>
          {promStatus.available && (
            <span style={{ color: 'var(--text-muted)' }}>
              — {promStatus.active_rules} rules · {promStatus.firing_alerts} firing
            </span>
          )}
        </div>
      )}

      <div style={{ display: 'flex', gap: 'var(--space-4)', marginBottom: 'var(--space-16)' }}>
        {(['rules', 'fired'] as const).map(t => (
          <button key={t} onClick={() => setTab(t)} style={{
            background: tab === t ? 'var(--raised)' : 'transparent',
            border: `1px solid ${tab === t ? 'var(--text-muted)' : 'var(--raised)'}`,
            borderRadius: 8, color: tab === t ? 'var(--text-strong)' : 'var(--text-muted)',
            padding: '7px 16px', fontSize: 'var(--fs-body)', cursor: 'pointer',
          }}>
            {t === 'rules' ? `Rules (${rules.length})` : `Fired Alerts (${fired.length})`}
          </button>
        ))}
        {tab === 'rules' && (
          <ActionBtn label="+ New Rule" onClick={() => setShowCreate(s => !s)} accent='var(--link)' size="sm" style={{ marginLeft: 'auto' }} />
        )}
      </div>

      {tab === 'rules' && (
        <>
          {showCreate && (
            <SectionCard title="Create Alert Rule" icon={<Plus size={18} aria-hidden />} accent='var(--link)'>
              <div style={{ display: 'flex', gap: 'var(--space-12)', flexWrap: 'wrap', alignItems: 'flex-end' }}>
                <div style={{ flex: 1, minWidth: 160 }}>
                  <Input label="Rule name" placeholder="High CPU Usage" value={newRule.name} onChange={e => setNewRule(p => ({ ...p, name: e.target.value }))} />
                </div>
                <div style={{ flex: 2, minWidth: 200 }}>
                  <Input label="Condition" placeholder="cpu_pct > 90" value={newRule.condition} onChange={e => setNewRule(p => ({ ...p, condition: e.target.value }))} />
                </div>
                <div style={{ width: 140 }}>
                  <Select label="Severity" value={newRule.severity} onChange={e => setNewRule(p => ({ ...p, severity: e.target.value }))}
                    options={[{ value: 'info', label: 'Info' }, { value: 'warning', label: 'Warning' }, { value: 'critical', label: 'Critical' }]} />
                </div>
                <div style={{ flex: 1, minWidth: 160 }}>
                  <Input label="Channels (comma-sep)" placeholder="slack,email" value={newRule.channels} onChange={e => setNewRule(p => ({ ...p, channels: e.target.value }))} />
                </div>
                <ActionBtn label="Create" onClick={createRule} loading={busy === 'create'} accent="var(--gain)" disabled={!newRule.name || !newRule.condition} />
              </div>
            </SectionCard>
          )}

          <SectionCard title="Alert Rules" icon={<Bell size={18} aria-hidden />} accent='var(--focus)' noPad>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
              <thead>
                <tr>
                  {['Name', 'Condition', 'Severity', 'Channels', 'Last Fired', 'Fires', 'Enabled', 'Actions'].map(h => (
                    <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)', whiteSpace: 'nowrap' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rules.map(rule => (
                  <tr key={rule.rule_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '10px 16px', fontWeight: 600 }}>{rule.name}</td>
                    <td style={{ padding: '10px 16px', fontFamily: 'monospace', fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>{rule.condition}</td>
                    <td style={{ padding: '10px 16px' }}><SeverityBadge severity={rule.severity} /></td>
                    <td style={{ padding: '10px 16px', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{rule.channels.join(', ')}</td>
                    <td style={{ padding: '10px 16px', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{fmtDate(rule.last_fired)}</td>
                    <td style={{ padding: '10px 16px', color: rule.fire_count > 0 ? 'var(--warn)' : 'var(--text-faint)' }}>{rule.fire_count}</td>
                    <td style={{ padding: '10px 16px' }}>
                      <Toggle checked={rule.enabled} onChange={() => toggleRule(rule)} disabled={busy === rule.rule_id} />
                    </td>
                    <td style={{ padding: '10px 16px' }}>
                      <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                        <ActionBtn label="Silence" onClick={() => setSilenceId(rule.rule_id)} accent="var(--warn)" size="sm" />
                        <ActionBtn label="Delete" onClick={() => setDeleteConfirm(rule.rule_id)} accent="var(--loss)" size="sm" />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </SectionCard>
        </>
      )}

      {tab === 'fired' && (
        <SectionCard title="Fired Alerts" icon={<Siren size={18} aria-hidden />} accent="var(--warn)" noPad>
          {fired.length === 0 ? (
            <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 'var(--space-32)' }}>No alerts fired recently</div>
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
              <thead>
                <tr>
                  {['Rule', 'Severity', 'Message', 'Fired At'].map(h => (
                    <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {fired.slice(0, 100).map((a, i) => (
                  <tr key={i} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '10px 16px', fontWeight: 600 }}>{a.name}</td>
                    <td style={{ padding: '10px 16px' }}><SeverityBadge severity={a.severity} /></td>
                    <td style={{ padding: '10px 16px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{a.message ?? a.value ?? '—'}</td>
                    <td style={{ padding: '10px 16px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(a.fired_at)}</td>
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

export default AlertingSection;
