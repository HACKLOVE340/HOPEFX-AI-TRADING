// superadmin/ComplianceSection.tsx
// KYC queue, AML alerts, sanctions screening, regulatory reporting
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  SectionCard, StatusBadge, SeverityBadge, ActionBtn, Select, Input,
  KpiTile, ErrorState, LoadingRows, ConfirmDialog,
} from './ui';
import type { KYCRecord, AMLAlert, SanctionsHit } from './types';
import { asArray, extractApiError } from '../../lib/utils';
import { AlertTriangle, ClipboardList, FileText, Globe, IdCard, RefreshCw, Scroll, Siren } from 'lucide-react';
import { ActionBanner } from '../../components/ActionBanner';

interface RegulatoryReport {
  report_id: string;
  type: string;
  period: string;
  status: string;
  generated_at: string | null;
  download_url: string | null;
}

interface ConsentEntry {
  user_id: string;
  event: string;
  timestamp: string;
  details: string;
}

const apiErr = (e: unknown, fallback: string) => {
  const r = (e as Record<string, unknown>)?.['response'] as Record<string, unknown> | undefined;
  const d = r?.['data'] as Record<string, unknown> | undefined;
  return typeof d?.['detail'] === 'string' ? d['detail'] : typeof d?.['message'] === 'string' ? d['message'] : fallback;
};

const fmtDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';

/** Fallback for an unrecognised key. Named so it is not itself an
    index access, which `noUncheckedIndexedAccess` types as possibly
    undefined (audit #38). Value is unchanged. */
const KYC_STATUS_COLORS_DEFAULT = { color: 'var(--text-muted)', bg: 'var(--raised)' };

const KYC_STATUS_COLORS: Record<string, { color: string; bg: string }> = {
  unverified: KYC_STATUS_COLORS_DEFAULT,
  pending:      { color: 'var(--warn)', bg: 'var(--raised)' },
  submitted:    { color: 'var(--link)', bg: 'var(--accent-soft)' },
  under_review: { color: 'var(--ai-model)', bg: 'color-mix(in srgb, var(--ai-model) 18%, var(--surface))' },
  approved:     { color: 'var(--gain)', bg: 'var(--raised)' },
  rejected:     { color: 'var(--loss)', bg: 'var(--raised)' },
};

const ComplianceSection: React.FC = () => {
  const [kyc, setKyc]           = useState<KYCRecord[]>([]);
  const [aml, setAml]           = useState<AMLAlert[]>([]);
  const [sanctions, setSanctions] = useState<SanctionsHit[]>([]);
  const [regReports, setRegReports] = useState<RegulatoryReport[]>([]);
  const [consentLog, setConsentLog] = useState<ConsentEntry[]>([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [kycFilter, setKycFilter] = useState('pending');
  const [busy, setBusy]         = useState<string | null>(null);
  const [msg, setMsg]           = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [confirm, setConfirm]   = useState<{ id: string; action: string; label: string } | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  /**
   * Section filter, not a tab bar.
   *
   * This state existed with five values and nothing ever rendered a control
   * for it, so two of the five sections it named were never reachable. A tab
   * bar would be wrong here — this component already renders INSIDE the
   * SuperAdmin and Settings tab bars, and tabs inside tabs hide things twice.
   * So it defaults to `all`, nothing is hidden until asked, and it narrows a
   * long page instead of gating it.
   */
  const [tab, setTab] = useState<'all' | 'kyc' | 'aml' | 'sanctions' | 'reports' | 'consent'>('all');
  const shows = (id: typeof tab) => tab === 'all' || tab === id;
  const [regType, setRegType]   = useState('cftc');
  const [regPeriod, setRegPeriod] = useState('');
  const [consentUserId, setConsentUserId] = useState('');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [kycRes, amlRes, sanRes, repRes] = await Promise.all([
        superadminApi.kycQueue({ status: kycFilter }),
        superadminApi.amlAlerts(),
        superadminApi.sanctionsHits(),
        superadminApi.regulatoryReports(),
      ]);
      if (!mountedRef.current) return;
      setKyc(asArray(kycRes.data, 'records'));
      setAml(asArray(amlRes.data, 'alerts'));
      setSanctions(asArray(sanRes.data, 'hits'));
      setRegReports(asArray(repRes.data, 'reports'));
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(apiErr(e, 'Failed to load compliance data'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, [kycFilter]);

  const loadConsent = useCallback(async () => {
    try {
      const res = await superadminApi.consentLog(consentUserId || undefined);
      if (!mountedRef.current) return;
      setConsentLog(asArray(res.data, 'entries'));
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setMsgOk(false);
      setMsg(apiErr(e, 'Failed to load consent log'));
    }
  }, [consentUserId]);

  useEffect(() => { load(); }, [load]);
  // Refresh every 60 s — compliance and financial data is not real-time.
  usePolling(load, 60_000);
  useEffect(() => { if (shows('consent')) loadConsent(); }, [tab, loadConsent]);  // eslint-disable-line react-hooks/exhaustive-deps

  const kycAction = async (userId: string, action: 'approve' | 'reject', reason?: string) => {
    setBusy(`${action}-${userId}`); setMsg('');
    try {
      if (action === 'approve') await superadminApi.approveKyc(userId);
      else                      await superadminApi.rejectKyc(userId, reason ?? 'Does not meet requirements');
      setMsgOk(true);
      setMsg(`KYC ${action}d for user ${userId}`);
      setConfirm(null); setRejectReason('');
      load();
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, `KYC ${action} failed`));
    } finally { setBusy(null); }
  };

  const amlAction = async (alertId: string, status: string) => {
    setBusy(`aml-${alertId}`); setMsg('');
    try {
      await superadminApi.updateAmlAlert(alertId, status);
      setMsgOk(true);
      setMsg(`AML alert ${alertId} marked as ${status}`);
      load();
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'AML update failed'));
    } finally { setBusy(null); }
  };

  const sanctionAction = async (hitId: string, status: 'cleared' | 'confirmed') => {
    setBusy(`sanction-${hitId}`); setMsg('');
    try {
      await superadminApi.clearSanctionsHit(hitId);
      setMsgOk(true);
      setMsg(`Sanctions hit ${hitId} marked as ${status}`);
      load();
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Sanctions update failed'));
    } finally { setBusy(null); }
  };

  const pendingKyc    = kyc.filter(k => ['pending', 'submitted', 'under_review'].includes(k.kyc_status)).length;
  const openAml       = aml.filter(a => a.status === 'open').length;
  const pendingSanc   = sanctions.filter(s => s.status === 'pending').length;

  if (loading) return <><LoadingRows rows={8} /></>;
  if (error)   return <><ErrorState message={error} onRetry={load} /></>;

  return (
    <div style={{ animation: 'sa-fadein 0.2s ease' }}>

      {confirm && (
        <ConfirmDialog
          title={confirm.label}
          message={`This action is permanent and logged. ${confirm.action === 'reject' ? `Rejection reason: "${rejectReason || 'not specified'}"` : ''}`}
          confirmLabel={confirm.label}
          variant={confirm.action === 'reject' ? 'danger' : 'warning'}
          onConfirm={() => kycAction(confirm.id, confirm.action as 'approve' | 'reject', rejectReason)}
          onCancel={() => { setConfirm(null); setRejectReason(''); }}
        />
      )}

      {/* Section filter. Every section is visible by default; this narrows a
          long page rather than hiding parts of it behind a second tab bar. */}
      <div
        role="group"
        aria-label="Show compliance sections"
        style={{ display: 'flex', gap: 'var(--space-6)', flexWrap: 'wrap', marginBottom: 'var(--space-16)' }}
      >
        {([
          ['all', 'All'], ['kyc', 'KYC'], ['aml', 'AML'],
          ['sanctions', 'Sanctions'], ['reports', 'Reports'], ['consent', 'Consent'],
        ] as const).map(([id, label]) => (
          <button
            key={id}
            type="button"
            aria-pressed={tab === id}
            onClick={() => setTab(id)}
            style={{
              padding: '6px 12px', borderRadius: 999, cursor: 'pointer',
              fontSize: 'var(--fs-body)', fontWeight: 600,
              background: tab === id ? 'var(--accent-soft)' : 'transparent',
              border: `1px solid ${tab === id ? 'var(--accent)' : 'var(--border)'}`,
              color: tab === id ? 'var(--accent)' : 'var(--text-dim)',
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {/* KPIs */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
        <KpiTile label="KYC Pending"      value={pendingKyc}  icon={<ClipboardList size={18} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="AML Open Alerts"  value={openAml}     icon={<Siren size={18} aria-hidden />} accent="var(--loss)" />
        <KpiTile label="Sanctions Hits"   value={pendingSanc} icon={<AlertTriangle size={18} aria-hidden />} accent="var(--loss)" />
        <KpiTile label="Total KYC"        value={kyc.length}  icon={<IdCard size={18} aria-hidden />} accent='var(--link)' />
      </div>

      {/* KYC Queue */}
      <SectionCard title="KYC Review Queue" icon={<IdCard size={18} aria-hidden />} accent="var(--warn)"
        subtitle="Identity verification — dual-approval workflow"
        actions={
          <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
            <Select value={kycFilter} onChange={e => setKycFilter(e.target.value)}
              options={[
                { value: '', label: 'All' }, { value: 'pending', label: 'Pending' },
                { value: 'submitted', label: 'Submitted' }, { value: 'under_review', label: 'Under Review' },
                { value: 'approved', label: 'Approved' }, { value: 'rejected', label: 'Rejected' },
              ]} style={{ width: 150 }} />
            <ActionBtn label="Refresh" onClick={load} icon={<RefreshCw size={18} aria-hidden />} size="sm" />
          </div>
        }>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['User', 'Status', 'Document', 'Country', 'Submitted', 'Reviewed', 'Actions'].map(h => (
                  <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {kyc.map(k => {
                const sc = KYC_STATUS_COLORS[k.kyc_status] ?? KYC_STATUS_COLORS_DEFAULT;
                return (
                  <tr key={k.user_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                    <td style={{ padding: '10px 12px' }}>
                      <div style={{ fontWeight: 600, color: 'var(--text-strong)' }}>{k.username}</div>
                      <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{k.email}</div>
                    </td>
                    <td style={{ padding: '10px 12px' }}>
                      <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: sc.color, background: sc.bg, border: `1px solid ${sc.color}33`, borderRadius: 4, padding: '2px 7px' }}>
                        {k.kyc_status.replace('_', ' ').toUpperCase()}
                      </span>
                    </td>
                    <td style={{ padding: '10px 12px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{k.document_type ?? '—'}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{k.country ?? '—'}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(k.submitted_at)}</td>
                    <td style={{ padding: '10px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(k.reviewed_at)}</td>
                    <td style={{ padding: '10px 12px' }}>
                      {['pending', 'submitted', 'under_review'].includes(k.kyc_status) && (
                        <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                          <ActionBtn label="Approve" onClick={() => setConfirm({ id: k.user_id, action: 'approve', label: `Approve KYC for ${k.username}` })} variant="success" size="sm" loading={busy === `approve-${k.user_id}`} />
                          <ActionBtn label="Reject"  onClick={() => setConfirm({ id: k.user_id, action: 'reject',  label: `Reject KYC for ${k.username}`  })} variant="danger"  size="sm" loading={busy === `reject-${k.user_id}`} />
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {kyc.length === 0 && <div style={{ textAlign: 'center', padding: 'var(--space-32)', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No KYC records match the current filter.</div>}
        </div>
        {confirm?.action === 'reject' && (
          <div style={{ marginTop: 'var(--space-12)' }}>
            <Input label="Rejection Reason" value={rejectReason} onChange={e => setRejectReason(e.target.value)} placeholder="Reason for rejection…" />
          </div>
        )}
      </SectionCard>

      {/* AML Alerts */}
      <SectionCard title="AML Alerts" icon={<Siren size={18} aria-hidden />} accent="var(--loss)"
        subtitle="Anti-money laundering transaction monitoring">
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['User', 'Type', 'Severity', 'Amount', 'Description', 'Status', 'Date', 'Actions'].map(h => (
                  <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {aml.map(a => (
                <tr key={a.alert_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{a.username}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{a.alert_type}</td>
                  <td style={{ padding: '10px 12px' }}><SeverityBadge severity={a.severity} /></td>
                  <td style={{ padding: '10px 12px', fontWeight: 700, color: 'var(--loss)' }}>{a.amount.toLocaleString()} {a.currency}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{a.description}</td>
                  <td style={{ padding: '10px 12px' }}><StatusBadge status={a.status} size="sm" /></td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(a.created_at)}</td>
                  <td style={{ padding: '10px 12px' }}>
                    {a.status === 'open' && (
                      <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                        <ActionBtn label="Investigate" onClick={() => amlAction(a.alert_id, 'investigating')} variant="warning" size="sm" loading={busy === `aml-${a.alert_id}`} />
                        <ActionBtn label="Clear"       onClick={() => amlAction(a.alert_id, 'cleared')}       variant="success" size="sm" loading={busy === `aml-${a.alert_id}`} />
                      </div>
                    )}
                    {a.status === 'investigating' && (
                      <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                        <ActionBtn label="Clear"  onClick={() => amlAction(a.alert_id, 'cleared')}  variant="success" size="sm" loading={busy === `aml-${a.alert_id}`} />
                        <ActionBtn label="Report" onClick={() => amlAction(a.alert_id, 'reported')} variant="danger"  size="sm" loading={busy === `aml-${a.alert_id}`} />
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {aml.length === 0 && <div style={{ textAlign: 'center', padding: 'var(--space-32)', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No AML alerts.</div>}
        </div>
      </SectionCard>

      {/* Sanctions */}
      <SectionCard title="Sanctions Screening" icon={<Globe size={18} aria-hidden />} accent="var(--loss)"
        subtitle="OFAC / UN / EU sanctions list matches">
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['User', 'List', 'Match Score', 'Status', 'Date', 'Actions'].map(h => (
                  <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sanctions.map(s => (
                <tr key={s.hit_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{s.username}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{s.list_name}</td>
                  <td style={{ padding: '10px 12px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                      {/* The bar carried the whole meaning of this cell and
                          had no accessible name, so a screen reader read the
                          sanctions match score as an empty cell. */}
                      <div
                        role="img"
                        aria-label={`Sanctions match score ${(s.match_score * 100).toFixed(0)} percent for ${s.username} against ${s.list_name}`}
                        style={{ flex: 1, height: 6, background: 'var(--raised)', borderRadius: 3, overflow: 'hidden', minWidth: 80 }}
                      >
                        <div style={{ height: '100%', width: `${s.match_score * 100}%`, background: s.match_score > 0.8 ? 'var(--loss)' : s.match_score > 0.6 ? 'var(--warn)' : 'var(--gain)', borderRadius: 3 }} />
                      </div>
                      <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: s.match_score > 0.8 ? 'var(--loss)' : 'var(--warn)' }}>{(s.match_score * 100).toFixed(0)}%</span>
                    </div>
                  </td>
                  <td style={{ padding: '10px 12px' }}><StatusBadge status={s.status} size="sm" /></td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(s.created_at)}</td>
                  <td style={{ padding: '10px 12px' }}>
                    {s.status === 'pending' && (
                      <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                        <ActionBtn label="Clear"   onClick={() => sanctionAction(s.hit_id, 'cleared')}   variant="success" size="sm" loading={busy === `sanction-${s.hit_id}`} />
                        <ActionBtn label="Confirm" onClick={() => sanctionAction(s.hit_id, 'confirmed')} variant="danger"  size="sm" loading={busy === `sanction-${s.hit_id}`} />
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {sanctions.length === 0 && <div style={{ textAlign: 'center', padding: 'var(--space-32)', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No sanctions hits.</div>}
        </div>
      </SectionCard>

      {/* Regulatory Reporting.
          Four buttons queued a report and the page never showed one: the
          reports WERE fetched into `regReports` and then discarded, so
          pressing Generate produced no visible effect ever. The period was
          hardcoded to the current month, which is why `regType` and
          `regPeriod` existed and did nothing. Both are now the control. */}
      {shows('reports') && (
      <SectionCard title="Regulatory Reporting" icon={<Scroll size={18} aria-hidden />} accent='var(--accent)'
        subtitle="CFTC / MiFID II / CAT filing status"
        actions={<ActionBtn label="Refresh" onClick={load} icon={<RefreshCw size="1em" aria-hidden />} size="sm" />}>
        <div style={{ display: 'flex', gap: 'var(--space-10)', flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 'var(--space-14)' }}>
          <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
            Report
            <Select
              value={regType}
              onChange={e => setRegType(e.target.value)}
              options={[
                { value: 'cftc',   label: 'CFTC Report' },
                { value: 'mifid2', label: 'MiFID II' },
                { value: 'cat',    label: 'CAT Filing' },
                { value: 'trades', label: 'Trade Report' },
              ]}
              style={{ width: 170, marginTop: 'var(--space-4)' }}
            />
          </label>
          <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
            Period
            <Input
              type="month"
              value={regPeriod || new Date().toISOString().slice(0, 7)}
              onChange={e => setRegPeriod(e.target.value)}
              style={{ width: 160, marginTop: 'var(--space-4)' }}
            />
          </label>
          <ActionBtn
            label="Generate report"
            variant="primary"
            icon={<FileText size={14} aria-hidden />}
            onClick={() => superadminApi
              .triggerRegReport(regType, regPeriod || new Date().toISOString().slice(0, 7))
              .then(() => { setMsgOk(true); setMsg(`${regType.toUpperCase()} generation queued`); load(); })
              .catch((e: unknown) => { setMsgOk(false); setMsg(apiErr(e, 'Report generation failed')); })}
          />
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['Report', 'Type', 'Period', 'Status', 'Generated', 'File'].map(h => (
                  <th key={h} style={{ textAlign: 'left', padding: '8px 10px', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', textTransform: 'uppercase', letterSpacing: '.06em' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {regReports.length === 0 ? (
                <tr><td colSpan={6} style={{ padding: '18px 10px', color: 'var(--text-muted)' }}>
                  No reports generated yet. Pick a type and period above; a queued report appears here once the filing job completes.
                </td></tr>
              ) : regReports.map(r => (
                <tr key={r.report_id} style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '8px 10px', fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>{r.report_id}</td>
                  <td style={{ padding: '8px 10px', textTransform: 'uppercase' }}>{r.type}</td>
                  <td style={{ padding: '8px 10px', fontFamily: 'monospace' }}>{r.period}</td>
                  <td style={{ padding: '8px 10px' }}><StatusBadge status={r.status} /></td>
                  <td style={{ padding: '8px 10px', color: 'var(--text-dim)', fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>
                    {r.generated_at ? new Date(r.generated_at).toLocaleString() : '—'}
                  </td>
                  <td style={{ padding: '8px 10px' }}>
                    {r.download_url
                      ? <a href={r.download_url} style={{ color: 'var(--link)' }}>Download</a>
                      : <span style={{ color: 'var(--text-muted)' }}>not ready</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>
      )}

      {/* Consent log. Fetched into `consentLog` since this file was written
          and rendered nowhere, along with the user filter that narrows it. */}
      {shows('consent') && (
      <SectionCard title="Consent Log" icon={<ClipboardList size={15} aria-hidden />} accent='var(--link)'
        subtitle="Who agreed to what, and when — the record a regulator asks for"
        actions={
          <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
            <Input
              aria-label="Filter the consent log by user ID"
              placeholder="Filter by user ID"
              value={consentUserId}
              onChange={e => setConsentUserId(e.target.value)}
              style={{ width: 190 }}
            />
            <ActionBtn label="Refresh" onClick={loadConsent} icon={<RefreshCw size="1em" aria-hidden />} size="sm" />
          </div>
        }>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['User', 'Event', 'When', 'Details'].map(h => (
                  <th key={h} style={{ textAlign: 'left', padding: '8px 10px', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', textTransform: 'uppercase', letterSpacing: '.06em' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {consentLog.length === 0 ? (
                <tr><td colSpan={4} style={{ padding: '18px 10px', color: 'var(--text-muted)' }}>
                  {consentUserId
                    ? `No consent events recorded for ${consentUserId}.`
                    : 'No consent events recorded yet.'}
                </td></tr>
              ) : consentLog.map((c, i) => (
                <tr key={`${c.user_id}-${c.timestamp}-${i}`} style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '8px 10px', fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>{c.user_id}</td>
                  <td style={{ padding: '8px 10px' }}>{c.event}</td>
                  <td style={{ padding: '8px 10px', color: 'var(--text-dim)', fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>
                    {c.timestamp ? new Date(c.timestamp).toLocaleString() : '—'}
                  </td>
                  <td style={{ padding: '8px 10px', color: 'var(--text-dim)' }}>{c.details || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </SectionCard>
      )}

      <ActionBanner message={msg} ok={msgOk} />
    </div>
  );
};

export default ComplianceSection;
