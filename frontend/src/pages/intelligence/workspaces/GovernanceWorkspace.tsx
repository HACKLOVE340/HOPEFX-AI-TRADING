/**
 * Risk & Governance and Replay & Backtest.
 *
 * These used to be navigation cards that looked like workspaces.  They now own
 * small, deliberately bounded operations using existing API contracts:
 * replay can create/run/delete a replay session; risk reads the account's
 * measured risk sources and can refresh them; neither route places live orders.
 */
import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, RefreshCw, RotateCcw, Trash2 } from 'lucide-react';
import { replayApi, tradingApi } from '../../../hooks/useApi';
import { extractApiError } from '../../../lib/utils';
import { panel, label } from '../console';
import type { SourceSnapshot, SafeOverview } from '../console';

type ReplaySession = {
  session_id: string;
  symbol?: string;
  timeframe?: string;
  start_date?: string;
  end_date?: string;
  current_bar?: number;
  total_bars?: number;
  current_price?: number;
  pnl?: number;
  status?: string;
};

type ActionMessage = { ok: boolean; message: string };

const buttonStyle: React.CSSProperties = {
  border: '1px solid var(--border-strong)', borderRadius: 7, padding: '8px 11px',
  background: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)',
  fontWeight: 800, cursor: 'pointer',
};
const primaryButton: React.CSSProperties = { ...buttonStyle, background: 'var(--link)', color: 'var(--accent-ink)', borderColor: 'var(--link)' };
const inputStyle: React.CSSProperties = { ...buttonStyle, background: 'var(--surface)', fontWeight: 500, width: '100%', boxSizing: 'border-box' };

function responseStatus(error: unknown): number | undefined {
  return (error as { response?: { status?: number } })?.response?.status;
}

function stateMessage(error: unknown, fallback: string): string {
  const status = responseStatus(error);
  if (status === 401 || status === 403) return `Access denied (${status}). This source is not available for the current account.`;
  if (status === 404) return `Not found (404). This source is not provisioned for this account.`;
  return extractApiError(error, fallback);
}

function StatusMessage({ message, ok = false }: { message: string; ok?: boolean }) {
  return <div role={ok ? 'status' : 'alert'} style={{ display: 'flex', alignItems: 'center', gap: 7, color: ok ? 'var(--ok)' : 'var(--failed)', fontSize: 'var(--fs-body)', marginTop: 10 }}>
    {ok ? <CheckCircle2 size={15} aria-hidden /> : <AlertTriangle size={15} aria-hidden />} {message}
  </div>;
}

function normalizeSessions(raw: unknown): ReplaySession[] {
  if (Array.isArray(raw)) return raw as ReplaySession[];
  if (raw && typeof raw === 'object' && Array.isArray((raw as { sessions?: unknown }).sessions)) {
    return (raw as { sessions: ReplaySession[] }).sessions;
  }
  throw new Error('Replay store returned an unreadable session list.');
}

const ReplayWorkspace: React.FC<{ degraded: boolean; safe: SourceSnapshot<SafeOverview> }> = () => {
  const queryClient = useQueryClient();
  const sessionsQuery = useQuery({
    queryKey: ['intelligence', 'replay', 'sessions'],
    queryFn: async () => normalizeSessions((await replayApi.listSessions()).data),
  });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [symbol, setSymbol] = useState('XAUUSD');
  const [timeframe, setTimeframe] = useState('H1');
  const [startDate, setStartDate] = useState('2024-01-01');
  const [endDate, setEndDate] = useState('2024-06-30');
  const [action, setAction] = useState<ActionMessage | null>(null);
  const sessions = sessionsQuery.data ?? [];
  const selected = sessions.find((session) => session.session_id === selectedId) ?? null;
  const createMutation = useMutation({
    mutationFn: () => replayApi.createSession({ symbol, timeframe, start_date: startDate, end_date: endDate }),
    onSuccess: (response) => {
      const created = response.data as ReplaySession;
      setSelectedId(created.session_id);
      setShowCreate(false);
      setAction({ ok: true, message: `Replay session ${created.session_id} created.` });
      void queryClient.invalidateQueries({ queryKey: ['intelligence', 'replay', 'sessions'] });
    },
    onError: (error) => setAction({ ok: false, message: stateMessage(error, 'Replay session creation was refused.') }),
  });
  const runMutation = useMutation({
    mutationFn: (sessionId: string) => replayApi.runSession(sessionId, 10),
    onSuccess: (response) => {
      setAction({ ok: true, message: 'Replay advanced by 10 bars; the server returned a measured session result.' });
      void queryClient.invalidateQueries({ queryKey: ['intelligence', 'replay', 'sessions'] });
      if (response.data && typeof response.data === 'object') setSelectedId((response.data as ReplaySession).session_id ?? selectedId);
    },
    onError: (error) => setAction({ ok: false, message: stateMessage(error, 'Replay run was refused.') }),
  });
  const deleteMutation = useMutation({
    mutationFn: (sessionId: string) => replayApi.deleteSession(sessionId),
    onSuccess: () => {
      setSelectedId(null);
      setAction({ ok: true, message: 'Replay session deleted.' });
      void queryClient.invalidateQueries({ queryKey: ['intelligence', 'replay', 'sessions'] });
    },
    onError: (error) => setAction({ ok: false, message: stateMessage(error, 'Replay deletion was refused.') }),
  });

  return <section style={{ ...panel, padding: 18 }}>
    <div style={label}>Replay &amp; Backtest</div>
    <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>Replay and backtest workspace</h2>
    <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 760, lineHeight: 1.6, marginTop: 0 }}>
      Create and advance a historical replay session in place. Results below are returned by the replay engine; this workspace never places live orders.
    </p>
    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
      <button type="button" style={primaryButton} onClick={() => { setShowCreate(true); setAction(null); }}>+ New replay session</button>
      <button type="button" style={buttonStyle} onClick={() => { void sessionsQuery.refetch(); setAction(null); }} disabled={sessionsQuery.isFetching}>
        <RefreshCw size={13} aria-hidden /> {sessionsQuery.isFetching ? 'Refreshing…' : 'Refresh sessions'}
      </button>
    </div>
    {showCreate && <form onSubmit={(event) => { event.preventDefault(); createMutation.mutate(); }} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 9, padding: 12, border: '1px solid var(--border)', borderRadius: 9, marginBottom: 14 }}>
      <label style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Symbol<input aria-label="Replay symbol" value={symbol} onChange={(event) => setSymbol(event.target.value)} style={inputStyle} /></label>
      <label style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Timeframe<select aria-label="Replay timeframe" value={timeframe} onChange={(event) => setTimeframe(event.target.value)} style={inputStyle}><option>M1</option><option>M5</option><option>H1</option><option>H4</option><option>D1</option></select></label>
      <label style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Start<input aria-label="Replay start date" type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} style={inputStyle} /></label>
      <label style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>End<input aria-label="Replay end date" type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} style={inputStyle} /></label>
      <div style={{ display: 'flex', gap: 8, alignItems: 'end' }}><button type="submit" style={primaryButton} disabled={createMutation.isPending}>{createMutation.isPending ? 'Creating…' : 'Create session'}</button><button type="button" style={buttonStyle} onClick={() => setShowCreate(false)}>Cancel</button></div>
    </form>}
    {sessionsQuery.isLoading && <p style={{ color: 'var(--text-muted)' }}>Loading replay sessions…</p>}
    {sessionsQuery.isError && <><StatusMessage message={stateMessage(sessionsQuery.error, 'Replay sessions could not be loaded.')} /><button type="button" style={buttonStyle} onClick={() => void sessionsQuery.refetch()}>Retry loading sessions</button></>}
    {!sessionsQuery.isLoading && !sessionsQuery.isError && sessions.length === 0 && <div style={{ padding: 20, border: '1px dashed var(--border-strong)', borderRadius: 9, color: 'var(--text-dim)' }}><strong>No replay sessions</strong><div style={{ marginTop: 5 }}>The replay store is connected but has no sessions yet. Create one here to begin.</div><button type="button" style={{ ...primaryButton, marginTop: 12 }} onClick={() => setShowCreate(true)}>Create the first session</button></div>}
    {!sessionsQuery.isLoading && !sessionsQuery.isError && sessions.length > 0 && <div style={{ display: 'grid', gridTemplateColumns: selected ? 'minmax(220px, .8fr) minmax(260px, 1.2fr)' : '1fr', gap: 12 }}>
      <div style={{ display: 'grid', gap: 8 }}>{sessions.map((session) => <button type="button" key={session.session_id} onClick={() => { setSelectedId(session.session_id); setAction(null); }} style={{ ...buttonStyle, textAlign: 'left', background: selectedId === session.session_id ? 'var(--surface-hover)' : 'var(--raised)' }}><strong>{session.symbol ?? 'Unknown symbol'} · {session.timeframe ?? 'Unknown timeframe'}</strong><span style={{ display: 'block', color: 'var(--text-muted)', marginTop: 4 }}>{session.current_bar ?? 0}/{session.total_bars ?? '—'} bars · {session.status ?? 'status unmeasured'}</span></button>)}</div>
      {selected && <div style={{ padding: 14, border: '1px solid var(--border)', borderRadius: 9 }}><div style={label}>Selected engine result</div><h3 style={{ margin: '6px 0', color: 'var(--text)' }}>{selected.symbol ?? 'Unknown symbol'} · {selected.timeframe ?? 'Unknown timeframe'}</h3><div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.7 }}>Bars: {selected.current_bar ?? 0}/{selected.total_bars ?? '—'}<br />Price: {typeof selected.current_price === 'number' ? selected.current_price : 'Unavailable'}<br />P&amp;L: {typeof selected.pnl === 'number' ? selected.pnl : 'Unavailable'}<br />Window: {selected.start_date ?? 'Unmeasured'} → {selected.end_date ?? 'Unmeasured'}</div><div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 13 }}><button type="button" style={primaryButton} disabled={runMutation.isPending} onClick={() => runMutation.mutate(selected.session_id)}><RotateCcw size={13} aria-hidden /> {runMutation.isPending ? 'Running…' : 'Run 10 bars'}</button><button type="button" style={buttonStyle} disabled={deleteMutation.isPending} onClick={() => deleteMutation.mutate(selected.session_id)}><Trash2 size={13} aria-hidden /> Delete</button></div></div>}
    </div>}
    {action && <StatusMessage message={action.message} ok={action.ok} />}
  </section>;
};

const RiskWorkspace: React.FC<{ degraded: boolean; safe: SourceSnapshot<SafeOverview> }> = ({ safe }) => {
  const metricsQuery = useQuery({ queryKey: ['intelligence', 'risk', 'metrics'], queryFn: async () => (await tradingApi.riskMetrics()).data });
  const limitsQuery = useQuery({ queryKey: ['intelligence', 'risk', 'limits'], queryFn: async () => (await tradingApi.riskLimits()).data });
  const [action, setAction] = useState<ActionMessage | null>(null);
  const refresh = async () => {
    setAction(null);
    const results = await Promise.all([metricsQuery.refetch(), limitsQuery.refetch()]);
    const failed = results.filter((result) => result.status === 'error').length;
    setAction(failed ? { ok: false, message: `${failed} risk source${failed === 1 ? '' : 's'} could not be refreshed; failed readings remain marked below.` } : { ok: true, message: 'Risk readings refreshed from the trading risk sources.' });
  };
  const source = (title: string, query: typeof metricsQuery) => {
    const status = responseStatus(query.error);
    if (query.isLoading) return <div key={title} style={{ padding: 14, border: '1px solid var(--border)', borderRadius: 9 }}><strong>{title}</strong><p style={{ color: 'var(--text-muted)' }}>Loading measurement…</p></div>;
    if (query.isError) return <div key={title} style={{ padding: 14, border: '1px solid var(--border)', borderRadius: 9 }}><strong>{title}</strong><StatusMessage message={stateMessage(query.error, `${title} could not be read.`)} /><button type="button" style={{ ...buttonStyle, marginTop: 9 }} onClick={() => void query.refetch()}>Retry {title.toLowerCase()}</button>{status === 404 && <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>A missing endpoint is not treated as zero risk.</p>}</div>;
    const value = query.data as unknown;
    if (!value || typeof value !== 'object' || Object.keys(value as object).length === 0) return <div key={title} style={{ padding: 14, border: '1px dashed var(--border-strong)', borderRadius: 9 }}><strong>{title}</strong><p style={{ color: 'var(--text-dim)' }}>The source answered successfully but returned no measurements.</p></div>;
    return <div key={title} style={{ padding: 14, border: '1px solid var(--border)', borderRadius: 9 }}><strong>{title}</strong><div style={{ display: 'grid', gap: 5, marginTop: 9 }}>{Object.entries(value as Record<string, unknown>).map(([key, item]) => <div key={key} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, borderBottom: '1px solid var(--border)', paddingBottom: 5, color: 'var(--text-dim)' }}><span>{key}</span><strong style={{ color: 'var(--text)', textAlign: 'right' }}>{typeof item === 'string' || typeof item === 'number' || typeof item === 'boolean' ? String(item) : Array.isArray(item) ? `${item.length} items` : item === null ? 'Unavailable' : 'Recorded'}</strong></div>)}</div></div>;
  };
  return <section style={{ ...panel, padding: 18 }}><div style={label}>Risk &amp; Governance</div><h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-head)', margin: '6px 0' }}>Risk and governance controls</h2><p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', maxWidth: 760, lineHeight: 1.6, marginTop: 0 }}>Bounded read-only view of the trading risk metrics and pre-trade limits. No risk value is inferred when an endpoint is pending, denied, missing, or empty.</p><div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 14 }}><button type="button" style={buttonStyle} onClick={() => void refresh()} disabled={metricsQuery.isFetching || limitsQuery.isFetching}><RefreshCw size={13} aria-hidden /> {metricsQuery.isFetching || limitsQuery.isFetching ? 'Refreshing…' : 'Refresh risk readings'}</button><span style={{ color: safe.status === 'ready' && safe.data?.paper_mode ? 'var(--ok)' : 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>{safe.status === 'ready' ? `Paper mode: ${safe.data?.paper_mode ? 'engaged' : 'not measured as engaged'}` : `Paper mode: ${safe.status}`}</span></div><div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 10 }}>{source('Risk metrics', metricsQuery)}{source('Pre-trade limits', limitsQuery)}</div>{action && <StatusMessage message={action.message} ok={action.ok} />}</section>;
};

export default RiskWorkspace;
export { ReplayWorkspace, RiskWorkspace };
