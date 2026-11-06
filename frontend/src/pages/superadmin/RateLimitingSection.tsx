// superadmin/RateLimitingSection.tsx
// Rate limit rules, live stats, violation log
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  SectionCard, ActionBtn, Select, Input, Toggle,
  KpiTile, ErrorState, LoadingRows, ConfirmDialog,
} from './ui';
import type { RateLimitRule } from './types';
import { extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { Ban, BarChart3, Lock, Plus, TrendingDown } from 'lucide-react';

const fmtDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';

const SCOPE_COLORS: Record<string, string> = {
  global:   'var(--ai-model)',
  per_user: 'var(--link)',
  per_ip:   'var(--warn)',
};

interface Violation {
  endpoint: string;
  ip?: string;
  user_id?: string;
  count: number;
  timestamp: string;
}

const RateLimitingSection: React.FC = () => {
  const [rules, setRules]           = useState<RateLimitRule[]>([]);
  const [stats, setStats]           = useState<{ total_requests: number; blocked_requests: number }>({ total_requests: 0, blocked_requests: 0 });
  const [violations, setViolations] = useState<Violation[]>([]);
  const [loading, setLoading]       = useState(true);
  const [error, setError]           = useState('');
  const [busy, setBusy]             = useState<string | null>(null);
  const [msg, setMsg]               = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [tab, setTab]               = useState<'rules' | 'violations'>('rules');
  const [showCreate, setShowCreate] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [newRule, setNewRule]       = useState({ endpoint: '', limit: '100', window_seconds: '60', scope: 'per_user' });
  const [editing, setEditing]       = useState<Record<string, { limit: string; window_seconds: string }>>({});

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [rRes, sRes, vRes] = await Promise.all([
        superadminApi.rateLimitRules(),
        superadminApi.rateLimitStats(),
        superadminApi.rateLimitViolations(),
      ]);
      if (!mountedRef.current) return;
      const rulesRaw = rRes.data.rules ?? rRes.data;
      setRules(Array.isArray(rulesRaw) ? rulesRaw : []);

      // Backend returns either {total_requests, blocked_requests} or
      // {stats: [{endpoint, hits}, ...]}. Normalise to the expected shape.
      const sd = sRes.data ?? {};
      if (typeof sd.total_requests === 'number') {
        setStats({ total_requests: sd.total_requests, blocked_requests: sd.blocked_requests ?? 0 });
      } else {
        const statsArr: { hits?: number }[] = Array.isArray(sd.stats) ? sd.stats : [];
        const total = statsArr.reduce((acc, s) => acc + (s.hits ?? 0), 0);
        setStats({ total_requests: total, blocked_requests: 0 });
      }

      const violRaw = vRes.data.violations ?? vRes.data;
      setViolations(Array.isArray(violRaw) ? violRaw : []);
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load rate limit data'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 30 s — configuration and model data changes less frequently.
  usePolling(load, 30_000);

  const toggleRule = async (rule: RateLimitRule) => {
    setBusy(rule.rule_id); setMsg('');
    try {
      await superadminApi.updateRateLimitRule(rule.rule_id, { enabled: !rule.enabled });
      setRules(prev => prev.map(r => r.rule_id === rule.rule_id ? { ...r, enabled: !r.enabled } : r));
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Toggle failed'));
    } finally { setBusy(null); }
  };

  const saveEdit = async (ruleId: string) => {
    const edit = editing[ruleId];
    if (!edit) return;
    setBusy(ruleId); setMsg('');
    try {
      await superadminApi.updateRateLimitRule(ruleId, {
        limit:          parseInt(edit.limit),
        window_seconds: parseInt(edit.window_seconds),
      });
      setRules(prev => prev.map(r => r.rule_id === ruleId
        ? { ...r, limit: parseInt(edit.limit), window_seconds: parseInt(edit.window_seconds) }
        : r));
      setEditing(prev => { const n = { ...prev }; delete n[ruleId]; return n; });
      setMsgOk(true);
      setMsg('Rule updated');
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Update failed'));
    } finally { setBusy(null); }
  };

  const createRule = async () => {
    setBusy('create'); setMsg('');
    try {
      const res = await superadminApi.createRateLimitRule({
        endpoint:       newRule.endpoint,
        limit:          parseInt(newRule.limit),
        window_seconds: parseInt(newRule.window_seconds),
        scope:          newRule.scope,
        enabled:        true,
      });
      // Backend returns { ok, rule }, not the bare rule — push the rule so the
      // new row has scope/current_hits/rule_id and doesn't crash the table.
      setRules(prev => [...prev, res.data?.rule ?? res.data]);
      setNewRule({ endpoint: '', limit: '100', window_seconds: '60', scope: 'per_user' });
      setShowCreate(false);
      setMsgOk(true);
      setMsg('Rule created');
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Create failed'));
    } finally { setBusy(null); }
  };

  const deleteRule = async (ruleId: string) => {
    setBusy(ruleId); setMsg('');
    try {
      await superadminApi.deleteRateLimitRule(ruleId);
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

  const blockRate = stats.total_requests > 0
    ? ((stats.blocked_requests / stats.total_requests) * 100).toFixed(2)
    : '0.00';

  return (
    <>

      {deleteConfirm && (
        <ConfirmDialog
          title="Delete Rate Limit Rule"
          message="This will immediately remove the rate limit rule. Traffic will no longer be throttled for this endpoint."
          confirmLabel="Delete Rule"
          danger
          onConfirm={() => deleteRule(deleteConfirm)}
          onCancel={() => setDeleteConfirm(null)}
        />
      )}

      <ActionBanner message={msg} ok={msgOk} onDismiss={() => setMsg('')} />

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-14)', marginBottom: 'var(--space-20)' }}>
        <KpiTile label="Active Rules" value={rules.filter(r => r.enabled).length} icon={<Lock size={18} aria-hidden />} accent='var(--focus)' />
        <KpiTile label="Total Requests" value={stats.total_requests.toLocaleString()} icon={<BarChart3 size={18} aria-hidden />} accent="var(--gain)" />
        <KpiTile label="Blocked Requests" value={stats.blocked_requests.toLocaleString()} icon={<Ban size={18} aria-hidden />} accent="var(--loss)" />
        <KpiTile label="Block Rate" value={`${blockRate}%`} icon={<TrendingDown size={18} aria-hidden />} accent={parseFloat(blockRate) > 5 ? 'var(--loss)' : 'var(--gain)'} />
      </div>

      <div style={{ display: 'flex', gap: 'var(--space-4)', marginBottom: 'var(--space-16)' }}>
        {(['rules', 'violations'] as const).map(t => (
          <button key={t} onClick={() => setTab(t)} style={{
            background: tab === t ? 'var(--raised)' : 'transparent',
            border: `1px solid ${tab === t ? 'var(--text-muted)' : 'var(--raised)'}`,
            borderRadius: 8, color: tab === t ? 'var(--text-strong)' : 'var(--text-muted)',
            padding: '7px 16px', fontSize: 'var(--fs-body)', cursor: 'pointer',
          }}>
            {t === 'rules' ? `Rules (${rules.length})` : `Violations (${violations.length})`}
          </button>
        ))}
        {tab === 'rules' && (
          <ActionBtn label="+ New Rule" onClick={() => setShowCreate(s => !s)} accent='var(--link)' size="sm" style={{ marginLeft: 'auto' }} />
        )}
      </div>

      {tab === 'rules' && (
        <>
          {showCreate && (
            <SectionCard title="Create Rate Limit Rule" icon={<Plus size={18} aria-hidden />} accent='var(--link)'>
              <div style={{ display: 'flex', gap: 'var(--space-12)', flexWrap: 'wrap', alignItems: 'flex-end' }}>
                <div style={{ flex: 2, minWidth: 200 }}>
                  <Input label="Endpoint pattern" placeholder="/api/trading/orders or *" value={newRule.endpoint} onChange={e => setNewRule(p => ({ ...p, endpoint: e.target.value }))} />
                </div>
                <div style={{ width: 100 }}>
                  <Input label="Limit" type="number" value={newRule.limit} onChange={e => setNewRule(p => ({ ...p, limit: e.target.value }))} />
                </div>
                <div style={{ width: 120 }}>
                  <Input label="Window (sec)" type="number" value={newRule.window_seconds} onChange={e => setNewRule(p => ({ ...p, window_seconds: e.target.value }))} />
                </div>
                <div style={{ width: 140 }}>
                  <Select label="Scope" value={newRule.scope} onChange={e => setNewRule(p => ({ ...p, scope: e.target.value }))}
                    options={[{ value: 'per_user', label: 'Per User' }, { value: 'per_ip', label: 'Per IP' }, { value: 'global', label: 'Global' }]} />
                </div>
                <ActionBtn label="Create" onClick={createRule} loading={busy === 'create'} accent="var(--gain)" disabled={!newRule.endpoint} />
              </div>
            </SectionCard>
          )}

          <SectionCard title="Rate Limit Rules" icon={<Lock size={18} aria-hidden />} accent='var(--focus)' noPad>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
              <thead>
                <tr>
                  {['Endpoint', 'Limit / Window', 'Scope', 'Hits', 'Enabled', 'Actions'].map(h => (
                    <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)', whiteSpace: 'nowrap' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rules.map(rule => {
                  // Bind the draft row instead of re-indexing: `isEditing`
                  // being true does not narrow `editing[id]` for the compiler
                  // (audit #38), and the updater below spread a possibly-absent
                  // row, which would have written a partial record.
                  const draft = editing[rule.rule_id];
                  return (
                    <tr key={rule.rule_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                      <td style={{ padding: '10px 16px', fontFamily: 'monospace', fontSize: 'var(--fs-body)', color: 'var(--link)' }}>{rule.endpoint}</td>
                      <td style={{ padding: '10px 16px' }}>
                        {draft ? (
                          <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                            <input
                              type="number"
                              aria-label={`Request limit for ${rule.endpoint}`}
                              value={draft.limit}
                              onChange={e => setEditing(p => ({ ...p, [rule.rule_id]: { ...draft, limit: e.target.value } }))}
                              style={{ width: 70, background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 4, color: 'var(--text-strong)', padding: '3px 6px', fontSize: 'var(--fs-body)'}}
                            />
                            <span style={{ color: 'var(--text-faint)', alignSelf: 'center' }}>/</span>
                            <input
                              type="number"
                              aria-label={`Window in seconds for ${rule.endpoint}`}
                              value={draft.window_seconds}
                              onChange={e => setEditing(p => ({ ...p, [rule.rule_id]: { ...draft, window_seconds: e.target.value } }))}
                              style={{ width: 70, background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 4, color: 'var(--text-strong)', padding: '3px 6px', fontSize: 'var(--fs-body)'}}
                            />
                            <span style={{ color: 'var(--text-faint)', alignSelf: 'center', fontSize: 'var(--fs-label)'}}>s</span>
                          </div>
                        ) : (
                          <span style={{ color: 'var(--text-strong)' }}>
                            {rule.limit} / {rule.window_seconds}s
                          </span>
                        )}
                      </td>
                      <td style={{ padding: '10px 16px' }}>
                        <span style={{
                          fontSize: 'var(--fs-label)', fontWeight: 700, padding: '2px 7px', borderRadius: 4,
                          background: `${SCOPE_COLORS[rule.scope] ?? 'var(--text-dim)'}22`,
                          color: SCOPE_COLORS[rule.scope] ?? 'var(--text-dim)',
                          border: `1px solid ${SCOPE_COLORS[rule.scope] ?? 'var(--text-dim)'}44`,
                        }}>
                          {rule.scope.replace('_', ' ').toUpperCase()}
                        </span>
                      </td>
                      <td style={{ padding: '10px 16px', color: rule.current_hits > rule.limit * 0.8 ? 'var(--loss)' : 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>
                        {rule.current_hits.toLocaleString()}
                      </td>
                      <td style={{ padding: '10px 16px' }}>
                        <Toggle checked={rule.enabled} onChange={() => toggleRule(rule)} disabled={busy === rule.rule_id} />
                      </td>
                      <td style={{ padding: '10px 16px' }}>
                        <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                          {draft ? (
                            <>
                              <ActionBtn label="Save" onClick={() => saveEdit(rule.rule_id)} loading={busy === rule.rule_id} accent="var(--gain)" size="sm" />
                              <ActionBtn label="Cancel" onClick={() => setEditing(p => { const n = { ...p }; delete n[rule.rule_id]; return n; })} accent="var(--text-muted)" size="sm" />
                            </>
                          ) : (
                            <>
                              <ActionBtn label="Edit" onClick={() => setEditing(p => ({ ...p, [rule.rule_id]: { limit: String(rule.limit), window_seconds: String(rule.window_seconds) } }))} accent='var(--focus)' size="sm" />
                              <ActionBtn label="Delete" onClick={() => setDeleteConfirm(rule.rule_id)} accent="var(--loss)" size="sm" />
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </SectionCard>
        </>
      )}

      {tab === 'violations' && (
        <SectionCard title="Rate Limit Violations" icon={<Ban size={18} aria-hidden />} accent="var(--loss)" noPad>
          {violations.length === 0 ? (
            <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 'var(--space-32)' }}>No violations recorded</div>
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
              <thead>
                <tr>
                  {['Endpoint', 'IP / User', 'Count', 'Time'].map(h => (
                    <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {violations.slice(0, 100).map((v, i) => (
                  <tr key={i} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '10px 16px', fontFamily: 'monospace', fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>{v.endpoint}</td>
                    <td style={{ padding: '10px 16px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{v.ip ?? v.user_id ?? '—'}</td>
                    <td style={{ padding: '10px 16px', color: 'var(--warn)', fontWeight: 700 }}>{v.count}</td>
                    <td style={{ padding: '10px 16px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(v.timestamp)}</td>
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

export default RateLimitingSection;
