// superadmin/FinancialSection.tsx — revenue, subscriptions, payments,
//   chargebacks, tax reports, reconciliation, affiliates
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import { EmptyState } from '../../components/EmptyState';
import { useConfirm } from '../../components/ConfirmDialog';
import {
  SectionCard, ActionBtn, Select, Input, StatusBadge,
  KpiTile, ErrorState, LoadingRows, ConfirmDialog,
} from './ui';
import type { RevenueStats, SubscriptionStats, Chargeback, TaxReport, ReconciliationRecord, AffiliateStats } from './types';
import { PLAN_COLORS, PLAN_LABELS } from '../../lib/subscription';
import type { Plan } from '../../lib/subscription';
import { asArray } from '../../lib/utils';
import { AlertTriangle, Banknote, BarChart3, Check, CheckCircle2, CreditCard, Download, FileText, Files, FlaskConical, Handshake, Hourglass, Link2, Minus, Play, Plus, ReceiptText, RefreshCw, Scale, Send, Star, Target, TrendingDown, TrendingUp, Trophy, Users, XCircle } from 'lucide-react';

interface Payment {
  payment_id: string;
  user_id: string;
  username: string;
  amount: number;
  currency: string;
  plan: string;
  status: string;
  provider: string;
  created_at: string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const fmtMoney = (n: number, cur = 'USD') =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency: cur, maximumFractionDigits: 0 }).format(n);

const fmtMoney2 = (n: number, cur = 'USD') =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency: cur, minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);

const fmtDate = (iso: string) =>
  new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });

const fmtDateShort = (iso: string | null) =>
  iso ? new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : '—';

function apiErr(e: unknown, fallback: string): string {
  if (e && typeof e === 'object') {
    const r = (e as Record<string, unknown>)['response'] as Record<string, unknown> | undefined;
    const d = r?.['data'] as Record<string, unknown> | undefined;
    if (typeof d?.['detail'] === 'string') return d['detail'];
    if (typeof d?.['message'] === 'string') return d['message'];
  }
  return fallback;
}

// ── Inline Flash ──────────────────────────────────────────────────────────────

/**
 * Result of an operator action.
 *
 * `ok` is explicit. This used to test /fail|error/i against the message, which
 * is the server's `detail` — so a rejection worded without those words rendered
 * green on the panel that resolves money disputes. Same defect as the eighteen
 * superadmin banners, expressed as a regex instead of .includes().
 */
const Flash: React.FC<{ msg: string; ok: boolean; onClear: () => void }> = ({ msg, ok, onClear }) => {
  const isErr = !ok;
  return (
    <div style={{
      display: 'flex', alignItems: 'center', justifyContent: 'space-between',
      padding: '11px 16px', borderRadius: 8, marginBottom: 'var(--space-12)',
      background: isErr ? 'var(--loss)' : 'var(--gain)',
      color: isErr ? 'var(--on-danger)' : 'var(--on-gain)',
      fontSize: 'var(--fs-body)', fontWeight: 600, border: `1px solid ${isErr ? 'rgb(var(--loss-rgb) / 0.2)' : 'rgb(var(--gain-rgb) / 0.2)'}`,
    }}>
      <span>{msg}</span>
      <button onClick={onClear} style={{ background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', fontSize: 'var(--fs-value)', marginLeft: 'var(--space-12)' }}>×</button>
    </div>
  );
};

// ── Chargeback status colours ─────────────────────────────────────────────────

const CB_COLOR: Record<string, string> = {
  open:              'var(--warn)',
  won:               'var(--gain)',
  lost:              'var(--loss)',
  pending_evidence:  'var(--link)',
};

// ── Tax-report status colours ─────────────────────────────────────────────────

const TAX_COLOR: Record<string, string> = {
  draft:   'var(--text-muted)',
  filed:   'var(--link)',
  paid:    'var(--gain)',
  overdue: 'var(--loss)',
};

// ── Reconciliation status colours ─────────────────────────────────────────────

const RECON_COLOR: Record<string, string> = {
  matched:     'var(--gain)',
  discrepancy: 'var(--loss)',
  pending:     'var(--warn)',
  resolved:    'var(--text-dim)',
};

// ─────────────────────────────────────────────────────────────────────────────
// Sub-panels
// ─────────────────────────────────────────────────────────────────────────────

// ── Chargebacks panel ─────────────────────────────────────────────────────────

const ChargebacksPanel: React.FC = () => {
  const [items, setItems]   = useState<Chargeback[]>([]);
  const [loading, setLoad]  = useState(true);
  const [error, setError]   = useState('');
  const [msg, setMsg]       = useState('');
  const [msgOk, setMsgOk]   = useState(true);
  const [statusFilter, setSF] = useState('all');
  const confirm = useConfirm();
  const [busy, setBusy]     = useState<string | null>(null);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoad(true); setError('');
    try {
      const params: Record<string, string> = {};
      if (statusFilter !== 'all') params['status'] = statusFilter;
      const res = await superadminApi.chargebacks(params);
      if (!mountedRef.current) return;
      setItems(asArray(res.data, 'chargebacks'));
    } catch (e) { if (mountedRef.current) setError(apiErr(e, 'Failed to load chargebacks')); }
    finally { if (mountedRef.current) setLoad(false); }
  }, [statusFilter]);

  useEffect(() => { load(); }, [load]);
  // Refresh every 60 s — compliance and financial data is not real-time.
  usePolling(load, 60_000);

  const update = async (id: string, status: string) => {
    setBusy(id);
    try {
      await superadminApi.updateChargeback(id, { status });
      setMsgOk(true);
      setMsg(`Chargeback ${id.slice(-6)} → ${status}`);
      load();
    } catch (e) { setMsgOk(false); setMsg(apiErr(e, 'Update failed')); }
    finally { setBusy(null); }
  };

  /** Resolving a dispute is a money decision on adjacent buttons in a dense
   *  table row, and there is no "reopen" in this UI. Name the amount first. */
  const confirmAndUpdate = async (c: Chargeback, status: 'won' | 'lost') => {
    const ok = await confirm({
      title: `Mark chargeback as ${status}?`,
      description:
        `$${c.amount.toLocaleString()} — records the dispute outcome` +
        (status === 'lost' ? ' and concedes the disputed amount.' : '.') +
        ' This cannot be undone here.',
      confirmLabel: `Mark ${status}`,
      variant: status === 'lost' ? 'danger' : undefined,
    });
    if (ok) await update(c.chargeback_id, status);
  };

  const openCount  = items.filter(c => c.status === 'open').length;
  const totalAtRisk = items.filter(c => ['open','pending_evidence'].includes(c.status))
                          .reduce((s, c) => s + c.amount, 0);

  return (
    <SectionCard
      title="Chargebacks"
      icon={<RefreshCw size={18} aria-hidden />}
      accent="var(--warn)"
      subtitle={`${items.length} total · ${openCount} open · ${fmtMoney(totalAtRisk)} at risk`}
      actions={
        <Select
          value={statusFilter}
          onChange={e => setSF(e.target.value)}
          options={[
            { value: 'all',              label: 'All' },
            { value: 'open',             label: 'Open' },
            { value: 'pending_evidence', label: 'Pending Evidence' },
            { value: 'won',              label: 'Won' },
            { value: 'lost',             label: 'Lost' },
          ]}
          style={{ width: 170 }}
        />
      }
    >
      {msg && <Flash msg={msg} ok={msgOk} onClear={() => setMsg('')} />}
      {loading ? <LoadingRows rows={4} /> : error ? <ErrorState message={error} onRetry={load} /> : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['User','Amount','Provider','Reason','Status','Opened','Actions'].map(h => (
                  <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map(c => (
                <tr key={c.chargeback_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{c.username}</td>
                  <td style={{ padding: '10px 12px', fontWeight: 700, color: 'var(--degraded)' }}>{fmtMoney2(c.amount, c.currency)}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{c.provider}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.reason}</td>
                  <td style={{ padding: '10px 12px' }}>
                    <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: CB_COLOR[c.status] ?? 'var(--text-dim)', background: `${CB_COLOR[c.status] ?? 'var(--text-muted)'}22`, borderRadius: 4, padding: '2px 8px' }}>
                      {c.status.replace(/_/g, ' ')}
                    </span>
                  </td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDateShort(c.opened_at)}</td>
                  <td style={{ padding: '10px 12px' }}>
                    {c.status === 'open' || c.status === 'pending_evidence' ? (
                      <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                        <ActionBtn label="Won"  onClick={() => confirmAndUpdate(c, 'won')}  variant="success" size="sm" loading={busy === c.chargeback_id} />
                        <ActionBtn label="Lost" onClick={() => confirmAndUpdate(c, 'lost')} variant="danger"  size="sm" loading={busy === c.chargeback_id} />
                      </div>
                    ) : (
                      <StatusBadge status={c.status === 'won' ? 'resolved' : c.status} size="sm" />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {items.length === 0 && (
            <EmptyState compact icon={CheckCircle2} title="No chargebacks found" description="Chargeback disputes will appear here when reported." />
          )}
        </div>
      )}
    </SectionCard>
  );
};

// ── Tax Reports panel ─────────────────────────────────────────────────────────

const TaxReportsPanel: React.FC = () => {
  const [reports, setReports] = useState<TaxReport[]>([]);
  const [loading, setLoad]    = useState(true);
  const [error, setError]     = useState('');
  const [msg, setMsg]         = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [busy, setBusy]       = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [newPeriod, setNewPeriod]  = useState('');
  const [newJurisdiction, setNewJurisdiction] = useState('');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoad(true); setError('');
    try {
      const res = await superadminApi.taxReports();
      if (!mountedRef.current) return;
      setReports(asArray(res.data, 'reports'));
    } catch (e) { if (mountedRef.current) setError(apiErr(e, 'Failed to load tax reports')); }
    finally { if (mountedRef.current) setLoad(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 60 s — compliance and financial data is not real-time.
  usePolling(load, 60_000);

  const markStatus = async (id: string, status: string) => {
    setBusy(id);
    try {
      await superadminApi.updateTaxReport(id, { status });
      setMsgOk(true);
      setMsg(`Report ${id.slice(-6)} → ${status}`);
      load();
    } catch (e) { setMsgOk(false); setMsg(apiErr(e, 'Update failed')); }
    finally { setBusy(null); }
  };

  const create = async () => {
    if (!newPeriod || !newJurisdiction) return;
    setBusy('create');
    try {
      await superadminApi.createTaxReport({ period: newPeriod, jurisdiction: newJurisdiction });
      setMsgOk(true);
      setMsg('Tax report created');
      setCreating(false); setNewPeriod(''); setNewJurisdiction('');
      load();
    } catch (e) { setMsgOk(false); setMsg(apiErr(e, 'Create failed')); }
    finally { setBusy(null); }
  };

  const overdueCount = reports.filter(r => r.status === 'overdue').length;
  const totalOwed    = reports.filter(r => r.status !== 'paid').reduce((s, r) => s + r.tax_owed, 0);

  return (
    <SectionCard
      title="Tax Reports"
      icon={<Files size={18} aria-hidden />}
      accent='var(--focus)'
      subtitle={`${reports.length} reports · ${overdueCount} overdue · ${fmtMoney(totalOwed)} total owed`}
      actions={
        <ActionBtn label="+ New Report" onClick={() => setCreating(v => !v)} variant="primary" size="sm" />
      }
    >
      {msg && <Flash msg={msg} ok={msgOk} onClear={() => setMsg('')} />}
      {creating && (
        <div style={{ display: 'flex', gap: 'var(--space-10)', alignItems: 'flex-end', marginBottom: 'var(--space-16)', padding: '14px 16px', background: 'color-mix(in srgb, var(--info) 8%, var(--bg))', borderRadius: 8, border: '1px solid #1e3a5f' }}>
          <Input label="Period (e.g. 2025-Q1)" value={newPeriod} onChange={e => setNewPeriod(e.target.value)} placeholder="2025-Q1" />
          <Input label="Jurisdiction" value={newJurisdiction} onChange={e => setNewJurisdiction(e.target.value)} placeholder="US-Federal" />
          <ActionBtn label="Create" onClick={create} variant="primary" loading={busy === 'create'} />
          <ActionBtn label="Cancel" onClick={() => setCreating(false)} variant="ghost" />
        </div>
      )}
      {loading ? <LoadingRows rows={4} /> : error ? <ErrorState message={error} onRetry={load} /> : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['Period','Jurisdiction','Revenue','Taxable','Rate','Tax Owed','Due Date','Status','Actions'].map(h => (
                  <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {reports.map(r => (
                <tr key={r.report_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{r.period}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)' }}>{r.jurisdiction}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text)' }}>{fmtMoney(r.total_revenue, r.currency)}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text)' }}>{fmtMoney(r.taxable_amount, r.currency)}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)' }}>{Number.isFinite(r.tax_rate_pct) ? r.tax_rate_pct.toFixed(1) : '—'}%</td>
                  <td style={{ padding: '10px 12px', fontWeight: 700, color: r.status === 'overdue' ? 'var(--loss)' : 'var(--warn)' }}>{fmtMoney(r.tax_owed, r.currency)}</td>
                  <td style={{ padding: '10px 12px', color: r.status === 'overdue' ? 'var(--loss)' : 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDateShort(r.due_date)}</td>
                  <td style={{ padding: '10px 12px' }}>
                    <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: TAX_COLOR[r.status] ?? 'var(--text-dim)', background: `${TAX_COLOR[r.status] ?? 'var(--text-muted)'}22`, borderRadius: 4, padding: '2px 8px' }}>
                      {r.status}
                    </span>
                  </td>
                  <td style={{ padding: '10px 12px' }}>
                    <div style={{ display: 'flex', gap: 'var(--space-5)' }}>
                      {r.status === 'draft' && (
                        <ActionBtn label="File"  onClick={() => markStatus(r.report_id, 'filed')} variant="primary"  size="sm" loading={busy === r.report_id} />
                      )}
                      {r.status === 'filed' && (
                        <ActionBtn label="Mark Paid" onClick={() => markStatus(r.report_id, 'paid')} variant="success" size="sm" loading={busy === r.report_id} />
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {reports.length === 0 && (
            <EmptyState compact icon={FileText} title="No tax reports yet" description="Generated tax reports will appear here." />
          )}
        </div>
      )}
    </SectionCard>
  );
};

// ── Reconciliation panel ──────────────────────────────────────────────────────

const ReconciliationPanel: React.FC = () => {
  const [records, setRecords] = useState<ReconciliationRecord[]>([]);
  const [loading, setLoad]    = useState(true);
  const [error, setError]     = useState('');
  const [msg, setMsg]         = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [busy, setBusy]       = useState<string | null>(null);
  const [runBusy, setRunBusy] = useState(false);
  const [provider, setProvider] = useState('all');
  // The run endpoint requires a period and rejects the request without one, so
  // the button used to fail every time with "period is required (e.g.
  // '2025-01')" — an error naming a parameter the UI gave you no way to supply.
  // Defaulted to the current month rather than sent implicitly: reconciling a
  // period the operator did not choose is worse than asking.
  const [period, setPeriod]   = useState(() => new Date().toISOString().slice(0, 7));
  const [notes, setNotes]     = useState<Record<string, string>>({});

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoad(true); setError('');
    try {
      const params: Record<string, string> = {};
      if (provider !== 'all') params['provider'] = provider;
      const res = await superadminApi.reconciliationRecords(params);
      if (!mountedRef.current) return;
      setRecords(asArray(res.data, 'records'));
    } catch (e) { if (mountedRef.current) setError(apiErr(e, 'Failed to load reconciliation records')); }
    finally { if (mountedRef.current) setLoad(false); }
  }, [provider]);

  useEffect(() => { load(); }, [load]);
  // Refresh every 60 s — compliance and financial data is not real-time.
  usePolling(load, 60_000);

  const runRecon = async () => {
    setRunBusy(true);
    try {
      await superadminApi.runReconciliation({
        period,
        provider: provider !== 'all' ? provider : undefined,
      });
      setMsgOk(true);
      setMsg(`Reconciliation run started for ${period} — results will appear shortly`);
      setTimeout(load, 3000);
    } catch (e) { setMsgOk(false); setMsg(apiErr(e, 'Reconciliation run failed')); }
    finally { setRunBusy(false); }
  };

  const resolve = async (id: string) => {
    setBusy(id);
    try {
      await superadminApi.resolveReconciliation(id, notes[id]);
      setMsgOk(true);
      setMsg(`Record ${id.slice(-6)} resolved`);
      load();
    } catch (e) { setMsgOk(false); setMsg(apiErr(e, 'Resolve failed')); }
    finally { setBusy(null); }
  };

  const discrepancies = records.filter(r => r.status === 'discrepancy');
  const totalDiscrepancy = discrepancies.reduce((s, r) => s + Math.abs(r.discrepancy), 0);
  const providers = [...new Set(records.map(r => r.provider))];

  return (
    <SectionCard
      title="Payment Reconciliation"
      icon={<Scale size={18} aria-hidden />}
      accent="var(--ai-model)"
      subtitle={`${records.length} records · ${discrepancies.length} discrepancies · ${fmtMoney(totalDiscrepancy)} variance`}
      actions={
        <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
          <input
            type="month"
            value={period}
            onChange={e => setPeriod(e.target.value)}
            aria-label="Reconciliation period"
            title="Period to reconcile (YYYY-MM)"
            style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-strong)', padding: '4px 10px', fontSize: 'var(--fs-body)', width: 150 }}
          />
          <Select
            value={provider}
            onChange={e => setProvider(e.target.value)}
            options={[{ value: 'all', label: 'All Providers' }, ...providers.map(p => ({ value: p, label: p }))]}
            style={{ width: 160 }}
          />
          <ActionBtn label="Run Reconciliation" onClick={runRecon} variant="primary" size="sm" loading={runBusy} icon={<Play size={18} aria-hidden />} disabled={!period} />
        </div>
      }
    >
      {msg && <Flash msg={msg} ok={msgOk} onClear={() => setMsg('')} />}
      {loading ? <LoadingRows rows={4} /> : error ? <ErrorState message={error} onRetry={load} /> : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['Period','Provider','Expected','Actual','Discrepancy','Status','Created','Actions'].map(h => (
                  <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {records.map(r => (
                <tr key={r.recon_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{r.period}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)' }}>{r.provider}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text)' }}>{fmtMoney(r.expected_amount, r.currency)}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text)' }}>{fmtMoney(r.actual_amount, r.currency)}</td>
                  <td style={{ padding: '10px 12px', fontWeight: 700, color: r.discrepancy === 0 ? 'var(--gain)' : r.discrepancy > 0 ? 'var(--gain)' : 'var(--loss)' }}>
                    {r.discrepancy > 0 ? '+' : ''}{fmtMoney(r.discrepancy, r.currency)}
                  </td>
                  <td style={{ padding: '10px 12px' }}>
                    <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: RECON_COLOR[r.status] ?? 'var(--text-dim)', background: `${RECON_COLOR[r.status] ?? 'var(--text-muted)'}22`, borderRadius: 4, padding: '2px 8px' }}>
                      {r.status}
                    </span>
                  </td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDateShort(r.created_at)}</td>
                  <td style={{ padding: '10px 12px', minWidth: 220 }}>
                    {r.status === 'discrepancy' && (
                      <div style={{ display: 'flex', gap: 'var(--space-6)', alignItems: 'center' }}>
                        <input aria-label="Resolution notes"
                          placeholder="Resolution notes…"
                          value={notes[r.recon_id] ?? ''}
                          onChange={e => setNotes(n => ({ ...n, [r.recon_id]: e.target.value }))}
                          style={{ flex: 1, background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-strong)', padding: '4px 8px', fontSize: 'var(--fs-body)'}}
                        />
                        <ActionBtn label="Resolve" onClick={() => resolve(r.recon_id)} variant="success" size="sm" loading={busy === r.recon_id} />
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {records.length === 0 && (
            <div style={{ textAlign: 'center', padding: 'var(--space-28)', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No reconciliation records. Click "Run Reconciliation" to generate.</div>
          )}
        </div>
      )}
    </SectionCard>
  );
};

// ── Affiliate panel ───────────────────────────────────────────────────────────

const AffiliatePanel: React.FC = () => {
  const [stats, setStats] = useState<AffiliateStats | null>(null);
  const [loading, setLoad] = useState(true);
  const [error, setError] = useState('');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoad(true); setError('');
    try {
      const res = await superadminApi.affiliateStats();
      if (!mountedRef.current) return;
      setStats(res.data);
    } catch (e) { if (mountedRef.current) setError(apiErr(e, 'Failed to load affiliate data')); }
    finally { if (mountedRef.current) setLoad(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 60 s — compliance and financial data is not real-time.
  usePolling(load, 60_000);

  if (loading) return <SectionCard title="Affiliate Programme" icon={<Handshake size={18} aria-hidden />} accent="var(--gain)"><LoadingRows rows={4} /></SectionCard>;
  if (error)   return <SectionCard title="Affiliate Programme" icon={<Handshake size={18} aria-hidden />} accent="var(--gain)"><ErrorState message={error} onRetry={load} /></SectionCard>;
  if (!stats)  return null;

  return (
    <SectionCard title="Affiliate Programme" icon={<Handshake size={18} aria-hidden />} accent="var(--gain)"
      subtitle={`${stats.active_affiliates ?? '—'} active / ${stats.total_affiliates ?? '—'} total affiliates`}>
      {/* KPI row */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
        <KpiTile label="Total Affiliates"    value={stats.total_affiliates ?? '—'}                                           icon={<Users size={18} aria-hidden />} accent="var(--gain)" />
        <KpiTile label="Active Affiliates"   value={stats.active_affiliates ?? '—'}                                          icon={<CheckCircle2 size={18} aria-hidden />} accent="var(--gain)" />
        <KpiTile label="Commissions Paid"    value={stats.total_commissions_paid == null ? '—' : fmtMoney(stats.total_commissions_paid, stats.currency)}           icon={<Send size={18} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="Commissions Pending" value={stats.commissions_pending == null ? '—' : fmtMoney(stats.commissions_pending, stats.currency)}             icon={<Hourglass size={18} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="Total Referrals"     value={stats.total_referrals ?? '—'}                                            icon={<Link2 size={18} aria-hidden />} accent='var(--link)' />
        <KpiTile label="Conversions MTD"     value={stats.conversions_mtd ?? '—'}                                            icon={<Target size={18} aria-hidden />} accent='var(--accent)' />
      </div>

      {/* Top affiliates */}
      {stats.top_affiliates && stats.top_affiliates.length > 0 && (
        <>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
            Top Affiliates
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border)' }}>
                  {['#','Username','Referrals','Conversions','Earned','Pending'].map((h, i) => (
                    <th key={h} style={{ padding: '8px 12px', textAlign: i === 0 ? 'center' : 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {stats.top_affiliates.map((a, idx) => (
                  <tr key={a.affiliate_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '10px 12px', textAlign: 'center', color: idx === 0 ? 'var(--warn)' : idx === 1 ? 'var(--text-dim)' : 'var(--warn)', fontWeight: 700 }}>
                      {idx + 1}
                    </td>
                    <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{a.username}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--text-dim)' }}>{a.referrals?.toLocaleString() ?? '—'}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--gain)', fontWeight: 600 }}>{a.conversions?.toLocaleString() ?? '—'}</td>
                    <td style={{ padding: '10px 12px', fontWeight: 700, color: 'var(--warn)' }}>{a.commission_earned == null ? '—' : fmtMoney(a.commission_earned, stats.currency)}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--warn)' }}>{a.commission_pending == null ? '—' : fmtMoney(a.commission_pending, stats.currency)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </SectionCard>
  );
};

// ─────────────────────────────────────────────────────────────────────────────
// Financial tabs
// ─────────────────────────────────────────────────────────────────────────────


// ── Refund policy panel ───────────────────────────────────────────────────────
// Where a creator's money comes from when a sale is refunded after it has already
// been paid out. The options and their descriptions come from the API
// (monetization/refund_policy.py) rather than being duplicated here, so the
// wording that explains where money goes has exactly one source.

interface PolicyOption {
  value: string;
  label: string;
  description: string;
  recommended: string;
}

const RefundPolicyPanel: React.FC = () => {
  const [options, setOptions] = useState<PolicyOption[]>([]);
  const [saved, setSaved] = useState('');
  const [selected, setSelected] = useState('');
  const [note, setNote] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [msgOk, setMsgOk] = useState(true);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const res = await superadminApi.refundPolicy();
      if (!mountedRef.current) return;
      const d = res.data as { policy: string; options: PolicyOption[]; note?: string };
      setOptions(asArray(d, 'options') as PolicyOption[]);
      setSaved(d.policy);
      setSelected(d.policy);
      setNote(d.note ?? '');
    } catch (e) {
      if (!mountedRef.current) return;
      setError(apiErr(e, 'Failed to load refund policy'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const save = async () => {
    setBusy(true); setMsg('');
    try {
      const res = await superadminApi.setRefundPolicy(selected);
      const d = res.data as { policy: string };
      setSaved(d.policy);
      setSelected(d.policy);
      setMsgOk(true);
      setMsg('Refund policy saved. It applies to new refunds only.');
    } catch (e) {
      setMsgOk(false);
      // The API refuses rather than silently defaulting, so the reason it gives
      // is the reason the setting did not change — show it verbatim.
      setMsg(apiErr(e, 'Could not save the refund policy — it has not changed.'));
      setSelected(saved);
    } finally { setBusy(false); }
  };

  const dirty = selected !== saved && selected !== '';

  if (loading) {
    return <SectionCard title="Refund Policy" icon={<Scale size={16} />} accent="var(--warn)"><LoadingRows rows={3} /></SectionCard>;
  }
  if (error) {
    return <SectionCard title="Refund Policy" icon={<Scale size={16} />} accent="var(--warn)"><ErrorState message={error} onRetry={load} /></SectionCard>;
  }

  return (
    <SectionCard
      title="Refund Policy"
      icon={<Scale size={16} />}
      accent="var(--warn)"
      subtitle="Where a creator's money comes from when a settled sale is refunded"
    >
      <div
        style={{
          display: 'flex', gap: 'var(--space-10)', alignItems: 'flex-start',
          padding: '12px 14px', marginBottom: 'var(--space-18)',
          background: 'rgb(var(--warn-rgb) / 0.08)', border: '1px solid rgb(var(--warn-rgb) / 0.23)', borderRadius: 10,
        }}
      >
        <AlertTriangle size={16} color="var(--warn)" style={{ flexShrink: 0, marginTop: 'var(--space-1)' }} aria-hidden="true" />
        <div style={{ fontSize: 'var(--fs-caption)', color: 'var(--text-dim)', lineHeight: 1.6 }}>
          Once a payout has settled a sale, the creator&rsquo;s share has left the platform.
          If that sale is then refunded, this setting decides where the money comes back from.
          {note && <><br />{note}</>}
        </div>
      </div>

      <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
        <legend style={{
          fontSize: 'var(--fs-label)', fontWeight: 700, letterSpacing: 0.6, textTransform: 'uppercase',
          color: 'var(--text-muted)', marginBottom: 'var(--space-10)', padding: 0,
        }}>
          Recovery method
        </legend>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-10)' }}>
          {options.map((opt, optIndex) => {
            const active = selected === opt.value;
            // The policy values come from the API, so they are not safe to
            // splice into an id; the index is.
            const labelId = `refund-policy-${optIndex}-label`;
            const isSaved = saved === opt.value;
            return (
              <label
                key={opt.value}
                style={{
                  display: 'flex', gap: 'var(--space-12)', alignItems: 'flex-start',
                  // 44px minimum target height — the whole row is the control,
                  // not just the radio dot.
                  minHeight: 44, padding: '14px 16px',
                  background: active ? 'rgb(var(--warn-rgb) / 0.08)' : 'var(--surface)',
                  border: `1px solid ${active ? 'rgb(var(--warn-rgb) / 0.4)' : 'var(--raised)'}`,
                  borderRadius: 10, cursor: 'pointer',
                  transition: 'background 200ms, border-color 200ms',
                }}
              >
                <input
                  type="radio"
                  aria-labelledby={labelId}
                  name="refund-policy"
                  value={opt.value}
                  checked={active}
                  disabled={busy}
                  onChange={() => setSelected(opt.value)}
                  style={{
                    width: 18, height: 18, marginTop: 'var(--space-2)', flexShrink: 0,
                    accentColor: 'var(--warn)', cursor: 'pointer',
                  }}
                />
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
                    <span id={labelId} style={{ fontSize: 'var(--fs-value)', fontWeight: 600, color: 'var(--text-strong)' }}>{opt.label}</span>
                    {opt.recommended === 'true' && (
                      <span style={{
                        fontSize: 'var(--fs-micro)', fontWeight: 700, letterSpacing: 0.4, textTransform: 'uppercase',
                        color: 'var(--gain)', background: 'color-mix(in srgb, var(--gain) 10%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.23)',
                        borderRadius: 999, padding: '2px 8px',
                      }}>
                        Recommended
                      </span>
                    )}
                    {isSaved && (
                      // Not colour alone: the word "Current" carries the meaning.
                      <span style={{
                        display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)',
                        fontSize: 'var(--fs-micro)', fontWeight: 700, letterSpacing: 0.4, textTransform: 'uppercase',
                        color: 'var(--link)', background: 'color-mix(in srgb, var(--link) 10%, var(--surface))', border: '1px solid rgb(var(--link-rgb) / 0.23)',
                        borderRadius: 999, padding: '2px 8px',
                      }}>
                        <Check size={10} aria-hidden="true" /> Current
                      </span>
                    )}
                  </div>
                  <div style={{ fontSize: 'var(--fs-caption)', color: 'var(--text-dim)', marginTop: 'var(--space-4)', lineHeight: 1.6 }}>
                    {opt.description}
                  </div>
                </div>
              </label>
            );
          })}
        </div>
      </fieldset>

      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-12)', marginTop: 'var(--space-18)', flexWrap: 'wrap' }}>
        <ActionBtn
          variant="primary"
          label={busy ? 'Saving…' : 'Save policy'}
          onClick={save}
          disabled={!dirty || busy}
          loading={busy}
        />
        {dirty && !busy && (
          <ActionBtn variant="ghost" label="Cancel" onClick={() => setSelected(saved)} />
        )}
        {msg && (
          <span
            role={msgOk ? 'status' : 'alert'}
            style={{ fontSize: 'var(--fs-caption)', color: msgOk ? 'var(--gain)' : 'var(--loss)' }}
          >
            {msg}
          </span>
        )}
      </div>
    </SectionCard>
  );
};

type FinTab = 'overview' | 'chargebacks' | 'tax' | 'reconciliation' | 'affiliates' | 'policy';

const FIN_TABS: { id: FinTab; label: string; icon: React.ReactNode }[] = [
  { id: 'overview',       label: 'Overview',        icon: <Banknote size={16} aria-hidden /> },
  { id: 'chargebacks',    label: 'Chargebacks',     icon: <RefreshCw size={16} aria-hidden /> },
  { id: 'tax',            label: 'Tax Reports',     icon: <Files size={16} aria-hidden /> },
  { id: 'reconciliation', label: 'Reconciliation',  icon: <Scale size={16} aria-hidden /> },
  { id: 'affiliates',     label: 'Affiliates',      icon: <Handshake size={16} aria-hidden /> },
  { id: 'policy',         label: 'Refund Policy',   icon: <Scale size={16} aria-hidden /> },
];

// ─────────────────────────────────────────────────────────────────────────────
// Main component
// ─────────────────────────────────────────────────────────────────────────────

const FinancialSection: React.FC = () => {
  const [activeTab, setActiveTab] = useState<FinTab>('overview');
  const [revenue, setRevenue]         = useState<RevenueStats | null>(null);
  const [subStats, setSubStats]       = useState<SubscriptionStats | null>(null);
  const [payments, setPayments]       = useState<Payment[]>([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [period, setPeriod]     = useState('mtd');
  const [refundTarget, setRefundTarget] = useState<Payment | null>(null);
  const [refundReason, setRefundReason] = useState('');
  const [busy, setBusy]         = useState(false);
  const [msg, setMsg]           = useState('');
  const [msgOk, setMsgOk] = useState(true);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [revRes, payRes, subRes] = await Promise.all([
        superadminApi.revenueStats(period),
        superadminApi.paymentHistory({ period }),
        superadminApi.subscriptionStats(),
      ]);
      if (!mountedRef.current) return;
      setRevenue(revRes.data);
      setPayments(asArray(payRes.data, 'payments'));
      setSubStats(subRes.data);
    } catch (e) {
      if (!mountedRef.current) return;
      setError(apiErr(e, 'Failed to load financial data'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, [period]);

  useEffect(() => { if (activeTab === 'overview') load(); }, [load, activeTab]);

  const doRefund = async () => {
    if (!refundTarget) return;
    setBusy(true); setMsg('');
    try {
      await superadminApi.refundPayment(refundTarget.payment_id, refundReason);
      setMsgOk(true);
      setMsg(`Refund issued for ${refundTarget.username} — ${fmtMoney(refundTarget.amount, refundTarget.currency)}`);
      setRefundTarget(null); setRefundReason('');
      load();
    } catch (e) { setMsgOk(false); setMsg(apiErr(e, 'Refund failed')); }
    finally { setBusy(false); }
  };

  return (
    <div style={{ animation: 'sa-fadein 0.2s ease' }}>


      {/* ── Confirm refund dialog ── */}
      {refundTarget && (
        <ConfirmDialog
          title={`Refund ${fmtMoney(refundTarget.amount, refundTarget.currency)}`}
          message={`Issue a refund to ${refundTarget.username} for payment ${refundTarget.payment_id}. Reason: "${refundReason || 'not specified'}". This action is irreversible.`}
          confirmLabel="Issue Refund"
          variant="danger"
          onConfirm={doRefund}
          onCancel={() => { setRefundTarget(null); setRefundReason(''); }}
        />
      )}

      {/* ── Tab bar ── */}
      <div style={{ display: 'flex', gap: 'var(--space-4)', marginBottom: 'var(--space-20)', background: 'var(--bg)', border: '1px solid var(--border)', borderRadius: 10, padding: 'var(--space-6)', overflowX: 'auto' }}>
        {FIN_TABS.map(t => (
          <button
            key={t.id}
            onClick={() => setActiveTab(t.id)}
            style={{
              display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
              padding: '7px 14px', borderRadius: 7, border: 'none',
              background: activeTab === t.id ? '#0f1f35' : 'transparent',
              color: activeTab === t.id ? 'var(--text-strong)' : 'var(--text-muted)',
              fontWeight: activeTab === t.id ? 600 : 400,
              fontSize: 'var(--fs-body)', cursor: 'pointer', whiteSpace: 'nowrap',
              outline: activeTab === t.id ? '1px solid #1e3a5f' : 'none',
              transition: 'background 0.12s, color 0.12s',
            }}
          >
            <span>{t.icon}</span>
            <span>{t.label}</span>
          </button>
        ))}
      </div>

      {/* ── Overview tab ── */}
      {activeTab === 'overview' && (
        <>
          {/* Period selector + export */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-16)' }}>
            <Select
              value={period}
              onChange={e => setPeriod(e.target.value)}
              options={[
                { value: 'today', label: 'Today' },
                { value: 'mtd',   label: 'Month to Date' },
                { value: 'ytd',   label: 'Year to Date' },
                { value: '30d',   label: 'Last 30 Days' },
                { value: '90d',   label: 'Last 90 Days' },
              ]}
              style={{ width: 180 }}
            />
            <ActionBtn label="Export CSV" onClick={() => superadminApi.paymentHistory({ period, format: 'csv' })} icon={<Download size={18} aria-hidden />} size="sm" />
          </div>

          {msg && <Flash msg={msg} ok={msgOk} onClear={() => setMsg('')} />}

          {loading ? <LoadingRows rows={8} /> : error ? <ErrorState message={error} onRetry={load} /> : (
            <>
              {/* Revenue KPIs */}
              {revenue && (
                <>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
                    <KpiTile label="MRR"           value={fmtMoney(revenue.mrr, revenue.currency)}           icon={<TrendingUp size={18} aria-hidden />} accent="var(--gain)" />
                    <KpiTile label="ARR"           value={fmtMoney(revenue.arr, revenue.currency)}           icon={<Trophy size={18} aria-hidden />} accent='var(--link)' />
                    <KpiTile label="Revenue Today" value={fmtMoney(revenue.revenue_today, revenue.currency)} icon={<Banknote size={18} aria-hidden />} accent="var(--warn)" />
                    <KpiTile label="Revenue MTD"   value={fmtMoney(revenue.revenue_mtd, revenue.currency)}   icon={<BarChart3 size={18} aria-hidden />} accent='var(--accent)' />
                    <KpiTile label="New Subs MTD"  value={revenue.new_subs_mtd}                              icon={<Plus size={18} aria-hidden />} accent='var(--link)' />
                    <KpiTile label="Cancelled MTD" value={revenue.cancelled_mtd}                             icon={<Minus size={18} aria-hidden />} accent="var(--loss)" />
                    <KpiTile label="Churn Rate"    value={`${Number.isFinite(revenue.churn_rate_pct) ? revenue.churn_rate_pct.toFixed(2) : '—'}%`}           icon={<TrendingDown size={18} aria-hidden />} accent="var(--loss)" />
                    <KpiTile label="Avg LTV"       value={fmtMoney(revenue.ltv_avg, revenue.currency)}       icon={<Star size={18} aria-hidden />} accent="var(--warn)" />
                  </div>

                  {/* Subscription KPIs */}
                  {subStats && (
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
                      <KpiTile label="Active Subscriptions" value={subStats.total_active}    icon={<CheckCircle2 size={18} aria-hidden />} accent="var(--gain)" />
                      <KpiTile label="Trials"               value={subStats.trial_count}     icon={<FlaskConical size={18} aria-hidden />} accent='var(--link)' />
                      <KpiTile label="Expiring Soon"        value={subStats.expiring_soon}   icon={<Hourglass size={18} aria-hidden />} accent="var(--warn)" />
                      <KpiTile label="Cancelled"            value={subStats.cancelled_count} icon={<XCircle size={18} aria-hidden />} accent="var(--loss)" />
                    </div>
                  )}

                  <SectionCard title="Revenue by Plan" icon={<CreditCard size={18} aria-hidden />} accent='var(--accent)'>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)' }}>
                      {Object.entries(revenue.plan_breakdown).map(([plan, amount]) => (
                        <div key={plan} style={{ background: 'var(--raised)', borderRadius: 8, padding: '14px 16px', borderLeft: `3px solid ${PLAN_COLORS[plan as Plan] ?? 'var(--text-muted)'}` }}>
                          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-4)' }}>{PLAN_LABELS[plan as Plan] ?? plan}</div>
                          <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: PLAN_COLORS[plan as Plan] ?? 'var(--text-dim)' }}>{fmtMoney(amount, revenue.currency)}</div>
                        </div>
                      ))}
                    </div>
                  </SectionCard>
                </>
              )}

              {/* Payments table */}
              <SectionCard title="Payment History" icon={<ReceiptText size={18} aria-hidden />} accent='var(--link)' subtitle={`${payments.length} transactions`}>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--border)' }}>
                        {['User','Amount','Plan','Provider','Status','Date',''].map(h => (
                          <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {payments.map(p => (
                        <tr key={p.payment_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                          <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{p.username}</td>
                          <td style={{ padding: '10px 12px', fontWeight: 700, color: 'var(--gain)' }}>{fmtMoney(p.amount, p.currency)}</td>
                          <td style={{ padding: '10px 12px' }}>
                            <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: PLAN_COLORS[p.plan as Plan] ?? 'var(--text-dim)' }}>{PLAN_LABELS[p.plan as Plan] ?? p.plan}</span>
                          </td>
                          <td style={{ padding: '10px 12px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{p.provider}</td>
                          <td style={{ padding: '10px 12px' }}>
                            <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: p.status === 'completed' ? 'var(--gain)' : p.status === 'refunded' ? 'var(--loss)' : 'var(--warn)' }}>{p.status}</span>
                          </td>
                          <td style={{ padding: '10px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(p.created_at)}</td>
                          <td style={{ padding: '10px 12px' }}>
                            {p.status === 'completed' && (
                              <>
                                {refundTarget?.payment_id === p.payment_id ? (
                                  <div style={{ display: 'flex', gap: 'var(--space-6)', alignItems: 'center' }}>
                                    <input aria-label="Reason"
                                      placeholder="Reason…"
                                      value={refundReason}
                                      onChange={e => setRefundReason(e.target.value)}
                                      style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-strong)', padding: '4px 8px', fontSize: 'var(--fs-body)', width: 120 }}
                                    />
                                    <ActionBtn label="Confirm" onClick={doRefund} variant="danger" size="sm" loading={busy} />
                                    <ActionBtn label="Cancel" onClick={() => { setRefundTarget(null); setRefundReason(''); }} variant="ghost" size="sm" />
                                  </div>
                                ) : (
                                  <ActionBtn label="Refund" onClick={() => setRefundTarget(p)} variant="danger" size="sm" />
                                )}
                              </>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {payments.length === 0 && (
                    <EmptyState compact icon={CreditCard} title="No payments found" description="No payment records match the selected period." />
                  )}
                </div>
              </SectionCard>
            </>
          )}
        </>
      )}

      {activeTab === 'chargebacks'    && <ChargebacksPanel />}
      {activeTab === 'tax'            && <TaxReportsPanel />}
      {activeTab === 'reconciliation' && <ReconciliationPanel />}
      {activeTab === 'affiliates'     && <AffiliatePanel />}
      {activeTab === 'policy'         && <RefundPolicyPanel />}
    </div>
  );
};

export default FinancialSection;
