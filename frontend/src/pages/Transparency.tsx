/**
 * Transparency — AI decision audit & explainability.
 *
 * Wires to the roadmap transparency router:
 *   GET /api/transparency/stats
 *   GET /api/transparency/decisions
 *   GET /api/transparency/audit-log
 *
 * Every list on this page extends in-app: a decision opens its full
 * reasoning plus a hop into the Trade ticket for that instrument; an audit
 * entry opens its raw detail payload. Nothing here is a dead label.
 */
import { ScanSearch, ChevronDown, ExternalLink } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import { Link } from 'react-router-dom';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { transparencyApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';

interface Stats {
  total_decisions?: number; win_rate?: number; avg_confidence?: number;
  avg_execution_ms?: number; skip_rate?: number; wins?: number; losses?: number;
}
interface Decision {
  trade_id?: string; symbol?: string; direction?: string; confidence?: number;
  outcome?: string; reasoning?: string; timestamp?: string;
}
interface AuditEntry {
  action_type?: string; actor?: string; details?: unknown; timestamp?: string;
}

const OUTCOME_COLOR: Record<string, string> = {
  win: 'var(--gain)', loss: 'var(--loss)', pending: 'var(--warn)', skipped: 'var(--text-muted)',
};

const OUTCOME_FILTERS = ['all', 'win', 'loss', 'skipped'] as const;

const rowBtn: React.CSSProperties = {
  display: 'block', width: '100%', textAlign: 'left', cursor: 'pointer',
  background: 'var(--surface)', border: '1px solid transparent', borderRadius: 8,
  color: 'inherit', font: 'inherit',
};

const detailGrid: React.CSSProperties = {
  display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
  gap: 'var(--space-8)', marginTop: 'var(--space-8)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)',
};

const Transparency: React.FC = () => {
  const [stats, setStats] = useState<Stats | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const [filter, setFilter] = useState<(typeof OUTCOME_FILTERS)[number]>('all');
  const [openDecision, setOpenDecision] = useState<string | null>(null);
  const [openAudit, setOpenAudit] = useState<number | null>(null);
  const mountedRef = useRef(true);

  const load = useCallback(async () => {
    setErr('');
    const [s, d, a] = await Promise.allSettled([
      transparencyApi.stats(),
      transparencyApi.decisions({ limit: 50 }),
      transparencyApi.auditLog({ limit: 50 }),
    ]);
    if (!mountedRef.current) return;
    // `data?.entries ?? []` is not a guard: when the endpoint answers with a
    // bare list, `data.entries` is Array.prototype.entries — a FUNCTION — and
    // `??` passes it straight through. React then treats the function as a
    // state updater and throws inside the reducer, which blanked this page.
    const asList = <T,>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);
    if (s.status === 'fulfilled') {
      const st = s.value.data as unknown;
      setStats(st && typeof st === 'object' && !Array.isArray(st) ? (st as Stats) : null);
    }
    if (d.status === 'fulfilled') setDecisions(asList<Decision>((d.value.data as { decisions?: unknown })?.decisions));
    if (a.status === 'fulfilled') setAudit(asList<AuditEntry>((a.value.data as { entries?: unknown })?.entries));
    if (s.status === 'rejected' && d.status === 'rejected' && a.status === 'rejected') {
      setErr(extractApiError(s.reason, 'Failed to load transparency data.'));
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    load();
    return () => { mountedRef.current = false; };
  }, [load]);

  const shownDecisions = filter === 'all'
    ? decisions
    : decisions.filter((d) => (d.outcome ?? '').toLowerCase() === filter);

  const tiles = [
    { label: 'Decisions', value: stats?.total_decisions != null ? String(stats.total_decisions) : '—' },
    { label: 'Win rate', value: Number.isFinite(stats?.win_rate) ? `${(stats!.win_rate as number).toFixed(1)}%` : '—' },
    { label: 'Avg confidence', value: Number.isFinite(stats?.avg_confidence) ? `${((stats!.avg_confidence as number) * ((stats!.avg_confidence as number) <= 1 ? 100 : 1)).toFixed(0)}%` : '—' },
    { label: 'Avg exec', value: Number.isFinite(stats?.avg_execution_ms) ? `${(stats!.avg_execution_ms as number).toFixed(0)}ms` : '—' },
    { label: 'Skip rate', value: Number.isFinite(stats?.skip_rate) ? `${(stats!.skip_rate as number).toFixed(1)}%` : '—' },
    { label: 'Wins / losses', value: stats?.wins != null || stats?.losses != null ? `${stats?.wins ?? 0} / ${stats?.losses ?? 0}` : '—' },
  ];

  return (
    <PageShell
      title="Transparency"
      subtitle="Decisions the platform made, and the ones it refused."
      icon={ScanSearch}
      width="standard"
      actions={<button onClick={load} style={{ padding: '6px 14px', background: 'var(--accent-soft)', border: '1px solid var(--accent-edge)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>↻ Refresh</button>}
      related={[
        { to: '/intelligence', label: 'AI Intelligence', hint: 'The models behind these decisions, and how they score', icon: ScanSearch },
        { to: '/performance', label: 'Performance', hint: 'What the decided trades actually returned', icon: ScanSearch },
        { to: '/status', label: 'System Status', hint: 'Platform health while these decisions were made', icon: ScanSearch },
      ]}
    >

      {loading && <div style={{ color: 'var(--text-muted)', padding: 'var(--space-20)' }}>Loading decisions…</div>}
      {!loading && err && (
        <div style={{ padding: '12px 16px', background: 'color-mix(in srgb, var(--loss) 9%, var(--bg))', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', marginBottom: 'var(--space-16)' }}>{err}</div>
      )}

      {!loading && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            {tiles.map((t) => (
              <div key={t.label} style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px' }}>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-6)' }}>{t.label}</div>
                <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700 }}>{t.value}</div>
              </div>
            ))}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', flexWrap: 'wrap', margin: '0 0 10px' }}>
            <h2 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', margin: 0, marginRight: 'var(--space-8)' }}>Recent Decisions</h2>
            <div role="group" aria-label="Filter decisions by outcome" style={{ display: 'flex', gap: 'var(--space-6)' }}>
              {OUTCOME_FILTERS.map((f) => (
                <button
                  key={f}
                  onClick={() => setFilter(f)}
                  aria-pressed={filter === f}
                  style={{
                    padding: '3px 10px', borderRadius: 999, cursor: 'pointer',
                    fontSize: 'var(--fs-label)', fontWeight: 700, textTransform: 'capitalize',
                    background: filter === f ? 'var(--accent)' : 'var(--surface)',
                    color: filter === f ? 'var(--on-accent)' : 'var(--text-dim)',
                    border: `1px solid ${filter === f ? 'var(--accent-edge)' : 'var(--border-strong)'}`,
                  }}
                >
                  {f}
                </button>
              ))}
            </div>
          </div>
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            {shownDecisions.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', padding: 'var(--space-8)' }}>
                {decisions.length === 0 ? 'No decisions recorded yet.' : 'No decisions with this outcome.'}
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {shownDecisions.map((d, i) => {
                  const id = d.trade_id ?? String(i);
                  const open = openDecision === id;
                  const tradeSymbol = (d.symbol ?? '').replace('_', '/');
                  return (
                    <div key={id} style={{ ...rowBtn, border: open ? '1px solid var(--accent-edge)' : '1px solid transparent' }}>
                      <button
                        onClick={() => setOpenDecision(open ? null : id)}
                        aria-expanded={open}
                        style={{ ...rowBtn, background: 'transparent', border: 'none', padding: '10px 12px' }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 'var(--space-10)' }}>
                          <ChevronDown size={14} aria-hidden style={{ transform: open ? 'rotate(0deg)' : 'rotate(-90deg)', transition: 'transform 120ms', color: 'var(--text-muted)' }} />
                          <span style={{ fontWeight: 700 }}>{d.symbol ?? '—'}</span>
                          <span style={{ fontSize: 'var(--fs-body)', color: d.direction === 'short' || d.direction === 'sell' ? 'var(--loss)' : 'var(--gain)', fontWeight: 600 }}>{(d.direction ?? '').toUpperCase()}</span>
                          {Number.isFinite(d.confidence) && <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{(d.confidence! <= 1 ? d.confidence! * 100 : d.confidence!).toFixed(0)}% conf</span>}
                          {d.outcome && <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-label)', fontWeight: 700, textTransform: 'uppercase', color: OUTCOME_COLOR[d.outcome.toLowerCase()] ?? 'var(--text-dim)' }}>{d.outcome}</span>}
                        </div>
                      </button>
                      {d.reasoning && (
                        <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 'var(--space-4)', padding: '0 12px 0 36px' }}>{d.reasoning}</div>
                      )}
                      {open && (
                        <div style={{ padding: '8px 12px 12px 36px' }}>
                          <div style={detailGrid}>
                            <div><span style={{ color: 'var(--text-muted)' }}>Trade</span><br />{d.trade_id ?? '—'}</div>
                            <div><span style={{ color: 'var(--text-muted)' }}>Confidence</span><br />{Number.isFinite(d.confidence) ? `${(d.confidence! <= 1 ? d.confidence! * 100 : d.confidence!).toFixed(0)}%` : '—'}</div>
                            <div><span style={{ color: 'var(--text-muted)' }}>Outcome</span><br />{d.outcome ?? '—'}</div>
                            <div><span style={{ color: 'var(--text-muted)' }}>Decided at</span><br />{d.timestamp ?? '—'}</div>
                          </div>
                          {tradeSymbol && (
                            <Link
                              to={`/trade?symbol=${encodeURIComponent(tradeSymbol)}`}
                              style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)', marginTop: 'var(--space-8)', fontSize: 'var(--fs-body)', color: 'var(--link)', fontWeight: 600 }}
                            >
                              <ExternalLink size={13} aria-hidden /> Open {tradeSymbol} in the trade ticket
                            </Link>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          <h2 style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', margin: '0 0 10px' }}>Audit Log</h2>
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: 'var(--space-12)' }}>
            {audit.length === 0 ? (
              <div style={{ color: 'var(--text-muted)', padding: 'var(--space-8)' }}>No audit entries.</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
                {audit.map((e, i) => {
                  const open = openAudit === i;
                  return (
                    <div key={i} style={{ background: 'var(--surface)', borderRadius: 6 }}>
                      <button
                        onClick={() => setOpenAudit(open ? null : i)}
                        aria-expanded={open}
                        style={{ ...rowBtn, background: 'transparent', border: 'none', display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 'var(--space-8)', padding: '6px 10px', fontSize: 'var(--fs-body)' }}
                      >
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-8)', fontWeight: 600 }}>
                          <ChevronDown size={13} aria-hidden style={{ transform: open ? 'rotate(0deg)' : 'rotate(-90deg)', transition: 'transform 120ms', color: 'var(--text-muted)' }} />
                          {e.action_type ?? 'event'}
                        </span>
                        <span style={{ color: 'var(--text-faint)' }}>{e.timestamp ?? ''}</span>
                      </button>
                      {open && (
                        <div style={{ padding: '0 10px 10px 31px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
                          <div><span style={{ color: 'var(--text-muted)' }}>Actor:</span> {e.actor ?? 'system'}</div>
                          {e.details != null && (
                            <pre style={{ margin: '6px 0 0', whiteSpace: 'pre-wrap', fontFamily: 'inherit', background: 'var(--sunken)', borderRadius: 6, padding: '8px 10px' }}>
                              {typeof e.details === 'string' ? e.details : JSON.stringify(e.details, null, 2)}
                            </pre>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </>
      )}
    </PageShell>
  );
};

export default Transparency;
