// superadmin/ReportingSection.tsx
// Report list, generate, download, delete — weekly + custom reports
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  SectionCard, StatusBadge, ActionBtn, Select, Input,
  KpiTile, ErrorState, LoadingRows, ConfirmDialog,
} from './ui';
import type { ReportRecord } from './types';
import { asArray, extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { BarChart3, CheckCircle2, ClipboardList, Hourglass, Save, TrendingUp } from 'lucide-react';

const fmtDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';

const TYPE_COLORS: Record<string, string> = {
  weekly:     'var(--link)',
  monthly:    'var(--ai-model)',
  regulatory: 'var(--warn)',
  custom:     'var(--text-dim)',
};

const ReportingSection: React.FC = () => {
  const [reports, setReports]   = useState<ReportRecord[]>([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [busy, setBusy]         = useState<string | null>(null);
  const [msg, setMsg]           = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [genType, setGenType]   = useState('weekly');
  const [genPeriod, setGenPeriod] = useState('');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const res = await superadminApi.reportList();
      if (!mountedRef.current) return;
      setReports(asArray(res.data, 'reports'));
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load reports'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 60 s — compliance and financial data is not real-time.
  usePolling(load, 60_000);

  const generate = async () => {
    setBusy('generate'); setMsg('');
    try {
      const period = genPeriod || new Date().toISOString().slice(0, 10);
      await superadminApi.triggerReport(genType, period);
      setMsgOk(true);
      setMsg(`${genType} report generation started for period ${period}`);
      setTimeout(load, 2000);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Generate failed'));
    } finally { setBusy(null); }
  };

  const download = async (report: ReportRecord) => {
    setBusy(report.report_id); setMsg('');
    try {
      const res = await superadminApi.downloadReport(report.report_id);
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url; a.download = report.report_id; a.click();
      URL.revokeObjectURL(url);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Download failed'));
    } finally { setBusy(null); }
  };

  const deleteReport = async (reportId: string) => {
    setBusy(reportId); setMsg('');
    try {
      await superadminApi.deleteReport(reportId);
      setReports(prev => prev.filter(r => r.report_id !== reportId));
      setMsgOk(true);
      setMsg('Report deleted');
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Delete failed'));
    } finally { setBusy(null); setDeleteConfirm(null); }
  };

  if (loading) return <LoadingRows rows={6} />;
  if (error)   return <ErrorState message={error} onRetry={load} />;

  const completed = reports.filter(r => r.status === 'completed').length;
  const generating = reports.filter(r => r.status === 'generating').length;
  const totalSizeKb = reports.reduce((s, r) => s + (r.size_kb ?? 0), 0);

  return (
    <>

      {deleteConfirm && (
        <ConfirmDialog
          title="Delete Report"
          message="This report file will be permanently deleted."
          confirmLabel="Delete"
          danger
          onConfirm={() => deleteReport(deleteConfirm)}
          onCancel={() => setDeleteConfirm(null)}
        />
      )}

      <ActionBanner message={msg} ok={msgOk} onDismiss={() => setMsg('')} />

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-14)', marginBottom: 'var(--space-20)' }}>
        <KpiTile label="Total Reports" value={reports.length} icon={<BarChart3 size={18} aria-hidden />} accent='var(--focus)' />
        <KpiTile label="Completed" value={completed} icon={<CheckCircle2 size={18} aria-hidden />} accent="var(--gain)" />
        <KpiTile label="Generating" value={generating} icon={<Hourglass size={18} aria-hidden />} accent={generating > 0 ? 'var(--warn)' : 'var(--text-dim)'} />
        <KpiTile label="Total Size" value={`${(totalSizeKb / 1024).toFixed(1)} MB`} icon={<Save size={18} aria-hidden />} accent="var(--ai-model)" />
      </div>

      {/* Generate */}
      <SectionCard title="Generate Report" icon={<TrendingUp size={18} aria-hidden />} accent='var(--focus)'
        subtitle="Trigger on-demand report generation">
        <div style={{ display: 'flex', gap: 'var(--space-12)', alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div style={{ width: 180 }}>
            <Select
              label="Report type"
              value={genType}
              onChange={e => setGenType(e.target.value)}
              options={[
                { value: 'weekly',     label: 'Weekly Performance' },
                { value: 'monthly',    label: 'Monthly Summary' },
                { value: 'regulatory', label: 'Regulatory (CFTC)' },
                { value: 'risk',       label: 'Risk Analytics' },
                { value: 'financial',  label: 'Financial P&L' },
              ]}
            />
          </div>
          <div style={{ width: 180 }}>
            <Input
              label="Period (YYYY-MM-DD or range)"
              placeholder={new Date().toISOString().slice(0, 10)}
              value={genPeriod}
              onChange={e => setGenPeriod(e.target.value)}
            />
          </div>
          <ActionBtn
            label="Generate Report"
            onClick={generate}
            loading={busy === 'generate'}
            accent='var(--focus)'
          />
        </div>
      </SectionCard>

      {/* Report list */}
      <SectionCard title="Generated Reports" icon={<ClipboardList size={18} aria-hidden />} accent="var(--ai-model)" noPad
        actions={
          <ActionBtn label="Refresh" onClick={load} accent="var(--text-muted)" size="sm" />
        }>
        {reports.length === 0 ? (
          <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 'var(--space-32)' }}>
            No reports generated yet. Use the form above to generate your first report.
          </div>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr>
                {['Report', 'Type', 'Status', 'Generated', 'Size', 'Actions'].map(h => (
                  <th key={h} style={{ textAlign: 'left', padding: '10px 16px', color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border)', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {reports.map(r => (
                <tr key={r.report_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '10px 16px' }}>
                    <div style={{ fontWeight: 600, fontSize: 'var(--fs-body)', fontFamily: 'monospace', color: 'var(--text-strong)' }}>{r.report_id}</div>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>{r.period}</div>
                  </td>
                  <td style={{ padding: '10px 16px' }}>
                    <span style={{
                      fontSize: 'var(--fs-label)', fontWeight: 700, padding: '2px 8px', borderRadius: 4,
                      background: `${TYPE_COLORS[r.type] ?? 'var(--text-dim)'}22`,
                      color: TYPE_COLORS[r.type] ?? 'var(--text-dim)',
                      border: `1px solid ${TYPE_COLORS[r.type] ?? 'var(--text-dim)'}44`,
                    }}>
                      {r.type.toUpperCase()}
                    </span>
                  </td>
                  <td style={{ padding: '10px 16px' }}><StatusBadge status={r.status} /></td>
                  <td style={{ padding: '10px 16px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{fmtDate(r.generated_at)}</td>
                  <td style={{ padding: '10px 16px', color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>
                    {r.size_kb ? `${r.size_kb.toFixed(1)} KB` : '—'}
                  </td>
                  <td style={{ padding: '10px 16px' }}>
                    <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                      {r.status === 'completed' && (
                        <ActionBtn
                          label="Download"
                          onClick={() => download(r)}
                          loading={busy === r.report_id}
                          accent="var(--gain)"
                          size="sm"
                        />
                      )}
                      <ActionBtn
                        label="Delete"
                        onClick={() => setDeleteConfirm(r.report_id)}
                        accent="var(--loss)"
                        size="sm"
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </SectionCard>
    </>
  );
};

export default ReportingSection;
