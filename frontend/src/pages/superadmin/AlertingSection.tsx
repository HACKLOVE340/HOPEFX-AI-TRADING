// superadmin/AlertingSection.tsx
// Alert rules, fired alerts, Prometheus status, silence controls
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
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

/**
 * A fired alert as the alert writer actually stores it.
 *
 * This interface used to declare `name`/`message`/`value`, none of which
 * `_append_alert_history` writes: the table therefore rendered an empty Rule
 * cell and an em dash for every row, on a store that was answering correctly.
 * The record's own names are `rule_name` and `detail`, and `event_id` is what
 * makes a row addressable at all.
 */
interface FiredAlert {
  event_id?: string;
  id_origin?: string;
  rule_id?: string;
  rule_name?: string;
  /** Kept for older callers; the live field is `rule_name`. */
  name?: string;
  severity: string;
  detail?: string;
  /** Kept for older callers; the live field is `detail`. */
  message?: string;
  value?: string;
  fired_at: string;
}

/** What the store said about itself on the last read (WP-12). */
interface FiredMeta {
  availability?: string;
  measurement_status?: string;
  unavailable_reason?: string | null;
  total?: number | null;
  total_unfiltered?: number | null;
}

const AlertingSection: React.FC = () => {
  const [rules, setRules]       = useState<AlertRule[]>([]);
  const [fired, setFired]       = useState<FiredAlert[]>([]);
  const [firedMeta, setFiredMeta]  = useState<FiredMeta | null>(null);
  const [promStatus, setPromStatus] = useState<{ available: boolean; firing_alerts: number; active_rules: number } | null>(null);
  /* The scope lives in the URL, so the incident page can hand it back and the
     operator's filters survive the round trip. */
  const [searchParams, setSearchParams] = useSearchParams();
  const fSeverity = searchParams.get('severity') ?? '';
  const fRule = searchParams.get('rule_id') ?? '';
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
      const params: Record<string, string> = {};
      if (fSeverity) params.severity = fSeverity;
      if (fRule) params.rule_id = fRule;
      const [rRes, fRes, pRes] = await Promise.all([
        superadminApi.alertRules(),
        superadminApi.firedAlerts(Object.keys(params).length ? params : undefined),
        superadminApi.prometheusStatus(),
      ]);
      if (!mountedRef.current) return;
      setRules(asArray(rRes.data, 'rules'));
      setFired(asArray(fRes.data.alerts ?? fRes.data.fired ?? fRes.data.history ?? fRes.data));
      setFiredMeta({
        availability: fRes.data.availability,
        measurement_status: fRes.data.measurement_status,
        unavailable_reason: fRes.data.unavailable_reason ?? null,
        total: fRes.data.total ?? null,
        total_unfiltered: fRes.data.total_unfiltered ?? null,
      });
      setPromStatus(pRes.data);
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load alerting data'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, [fSeverity, fRule]);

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

  /* What the incident page needs to send the operator back here, filters intact. */
  const scope = {
    severity: fSeverity,
    rule_id: fRule,
    suffix: `${fSeverity ? `?severity=${encodeURIComponent(fSeverity)}` : ''}${fSeverity && fRule ? '&' : fRule ? '?' : ''}${fRule ? `rule_id=${encodeURIComponent(fRule)}` : ''}`,
  };
  const setScope = (next: { severity?: string; rule_id?: string }) => {
    setSearchParams(prev => {
      const out = new URLSearchParams(prev);
      ['severity', 'rule_id'].forEach(k => {
        const v = (next as Record<string, string | undefined>)[k];
        if (v === undefined) return;
        if (v) out.set(k, v); else out.delete(k);
      });
      out.set('section', 'alerting');
      out.set('tab', 'fired');
      return out;
    }, { replace: true });
  };
  /* A store that could not be read is not a store with nothing in it (F-50).
     The count line is where an operator reads "how many", so it is the line that
     must refuse to print a number it does not have. */
  const unmeasured = firedMeta?.availability === 'unavailable' || firedMeta?.measurement_status === 'unmeasured';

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
        <KpiTile label="Fired (24h)" value={fired.length} icon={<Siren size={18} aria-hidden />} accent={fired.length > 0 ? 'var(--warn)' : 'var(--gain)'} />
        <KpiTile label="Critical Firing" value={criticalFired} icon={<Circle size={18} aria-hidden />} accent={criticalFired > 0 ? 'var(--loss)' : 'var(--gain)'} />
        <KpiTile label="Prometheus" value={promStatus?.available ? 'Connected' : 'Offline'} icon={<Radio size={18} aria-hidden />} accent={promStatus?.available ? 'var(--gain)' : 'var(--loss)'} />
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
        <>
          {unmeasured && (
            <div
              role="alert"
              style={{
                background: 'var(--surface)', border: '1px solid var(--loss)', borderRadius: 10,
                padding: '12px 16px', marginBottom: 12, fontSize: 'var(--fs-body)', color: 'var(--loss)',
              }}
            >
              The alert store could not be read
              {firedMeta?.unavailable_reason ? ` (${firedMeta.unavailable_reason})` : ''} — this is not a claim
              that nothing fired. No count is shown, because a count would have to be invented.
            </div>
          )}
          <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap', marginBottom: 12 }}>
            <div style={{ width: 150 }}>
              <Select
                label="Severity"
                value={fSeverity}
                onChange={e => setScope({ severity: e.target.value })}
                options={[
                  { value: '', label: 'Any severity' },
                  { value: 'critical', label: 'Critical' },
                  { value: 'warning', label: 'Warning' },
                  { value: 'info', label: 'Info' },
                ]}
              />
            </div>
            <div style={{ width: 220 }}>
              <Select
                label="Rule"
                value={fRule}
                onChange={e => setScope({ rule_id: e.target.value })}
                options={[
                  { value: '', label: 'Any rule' },
                  ...rules.map(r => ({ value: r.rule_id, label: r.name })),
                ]}
              />
            </div>
            <div style={{ marginLeft: 'auto', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
              {unmeasured
                ? 'count not measured'
                : `${fired.length} in scope`
                  + (firedMeta?.total_unfiltered === null || firedMeta?.total_unfiltered === undefined
                    ? ' · unfiltered total not measured'
                    : ` · ${firedMeta.total_unfiltered} in the store`)}
            </div>
          </div>
        <SectionCard title="Fired Alerts" icon={<Siren size={18} aria-hidden />} accent="var(--warn)" noPad>
          {fired.length === 0 ? (
            <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 'var(--space-32)' }}>No alerts fired recently</div>
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
              <thead>
                <tr>
                  {['Rule', 'Severity', 'Detail as recorded', 'Fired at', 'Incident'].map(h => (
                    <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {fired.slice(0, 100).map((a, i) => (
                  <tr key={a.event_id ?? i} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '10px 16px', fontWeight: 600 }}>{a.rule_name ?? a.name ?? 'not recorded'}</td>
                    <td style={{ padding: '10px 16px' }}><SeverityBadge severity={a.severity} /></td>
                    <td style={{ padding: '10px 16px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{a.detail ?? a.message ?? a.value ?? 'not recorded'}</td>
                    <td style={{ padding: '10px 16px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(a.fired_at)}</td>
                    <td style={{ padding: '10px 16px' }}>
                      {/* A real anchor, not an onClick: the row has an address, and it
                          must be copyable and openable in a new tab (WP-07's rule). */}
                      {a.event_id ? (
                        <Link
                          to={`/alerting/fired/${a.event_id}${scope.suffix}`}
                          style={{ color: 'var(--link)', fontFamily: 'monospace', fontSize: 'var(--fs-label)' }}
                        >
                          {String(a.event_id).slice(0, 8)}…
                        </Link>
                      ) : (
                        <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }} title="this entry carries no id, so it has no page of its own">no id</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </SectionCard>
        </>
      )}
    </>
  );
};

export default AlertingSection;
