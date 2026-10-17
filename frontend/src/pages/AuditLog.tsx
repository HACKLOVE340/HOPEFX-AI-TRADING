/**
 * AuditLog — browse, filter, and export the platform audit trail.
 *
 * Backend: GET /api/admin/audit-log?page=&limit=&user_id=&event_type=
 *          GET /api/admin/audit-log/export  (CSV download)
 *
 * Access: admin role only (enforced by AuthGuard + backend).
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { adminApi } from '../hooks/useApi';
import { useStore } from '../store';
import { extractApiError } from '../lib/utils';
import { openAuthenticatedWebSocket } from '../lib/ws';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { DataTable, type Column } from '../components/DataTable';
import { Badge, type BadgeVariant } from '../components/Badge';
import { Spinner } from '../components/Spinner';
import { ErrorBanner } from '../components/ErrorBanner';
import { EmptyState } from '../components/EmptyState';
import { ArrowDownToLine, Microscope, Search, Shield, Wrench } from 'lucide-react';
// ── Types ─────────────────────────────────────────────────────────────────────

interface AuditEvent {
  event_id:   string;
  user_id:    string | null;
  event_type: string | null;
  detail:     string | null;
  ip_address: string | null;
  created_at: string | null;
}

interface AuditResponse {
  events: AuditEvent[];
  total: number;
  page: number;
  pages: number;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const EVENT_CATEGORIES: Record<string, BadgeVariant> = {
  login:        'success',
  'login.failed': 'danger',
  logout:       'neutral',
  'trade.placed': 'info',
  'trade.closed': 'info',
  'settings.changed': 'warning',
  'user.banned': 'danger',
  'withdrawal.requested': 'warning',
  startup:      'neutral',
  'signal.copied': 'info',
};

function eventVariant(type: string | null | undefined): BadgeVariant {
  if (!type) return 'neutral';
  for (const [key, variant] of Object.entries(EVENT_CATEGORIES)) {
    if (type.includes(key)) return variant;
  }
  return 'neutral';
}

function fmtDate(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      year: 'numeric', month: 'short', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit',
    });
  } catch {
    return iso;
  }
}

// ── Columns ───────────────────────────────────────────────────────────────────

const COLUMNS: Column<AuditEvent>[] = [
  {
    key: 'created_at',
    header: 'Timestamp',
    width: '180px',
    sortKey: 'created_at',
    sortable: true,
    render: (row) => (
      <span style={{ color: 'var(--text-dim)', fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>
        {row.created_at ? fmtDate(row.created_at) : '—'}
      </span>
    ),
  },
  {
    key: 'user_id',
    header: 'User',
    width: '130px',
    sortKey: 'user_id',
    sortable: true,
    render: (row) => (
      <span style={{ color: 'var(--link)', fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>
        {row.user_id || '—'}
      </span>
    ),
  },
  {
    key: 'event_type',
    header: 'Event',
    width: '160px',
    sortKey: 'event_type',
    sortable: true,
    render: (row) => (
      <Badge variant={eventVariant(row.event_type)}>
        {row.event_type || 'unknown'}
      </Badge>
    ),
  },
  {
    key: 'detail',
    header: 'Detail',
    render: (row) => (
      <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>{row.detail || '—'}</span>
    ),
  },
  {
    key: 'ip_address',
    header: 'IP',
    width: '130px',
    render: (row) => (
      <span style={{ color: 'var(--text-muted)', fontFamily: 'monospace', fontSize: 'var(--fs-body)'}}>
        {row.ip_address || '—'}
      </span>
    ),
  },
];

// ── Page ──────────────────────────────────────────────────────────────────────

const PAGE_SIZE = 50;

const AuditLog: React.FC = () => {
  const navigate = useNavigate();
  const [events, setEvents]     = useState<AuditEvent[]>([]);
  const [total, setTotal]       = useState(0);
  const [page, setPage]         = useState(1);
  const [pages, setPages]       = useState(1);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState<string | null>(null);
  const [filterUser, setFilterUser]   = useState('');
  const [filterType, setFilterType]   = useState('');
  const [exporting, setExporting]     = useState(false);
  const [liveCount, setLiveCount]     = useState(0);
  const wsRef = useRef<WebSocket | null>(null);
  const mountedRef = useRef(true);
  const token = useStore(s => s.token);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const fetchAudit = useCallback(async (pg: number, uid: string, etype: string) => {
    setLoading(true);
    setError(null);
    try {
      const params: Record<string, unknown> = { page: pg, limit: PAGE_SIZE };
      if (uid.trim())   params.user_id    = uid.trim();
      if (etype.trim()) params.event_type = etype.trim();

      const res = await adminApi.auditLog(params);
      if (!mountedRef.current) return;
      const d = res.data as AuditResponse;
      setEvents(d.events ?? []);
      setTotal(d.total ?? 0);
      setPage(d.page ?? pg);
      setPages(d.pages ?? 1);
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      const msg = extractApiError(e, 'Failed to load audit log');
      setError(msg);
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  // Initial load
  useEffect(() => {
    void fetchAudit(1, filterUser, filterType);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Real-time WS event injection — subscribe to /ws/audit-events
  useEffect(() => {
    if (!token) return;
    let ws: WebSocket | null = null;
    try {
      ws = openAuthenticatedWebSocket('/ws/audit-events', token);
      wsRef.current = ws;
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data as string) as { type?: string; event?: AuditEvent };
          if (msg.type === 'audit_event' && msg.event) {
            // Prepend new event to the top of the list (most recent first)
            setEvents(prev => [msg.event!, ...prev].slice(0, PAGE_SIZE));
            setTotal(prev => prev + 1);
            setLiveCount(prev => prev + 1);
          }
        } catch { /* ignore malformed frames */ }
      };
      ws.onerror = () => { /* WS unavailable — polling only */ };
    } catch { /* WS unavailable */ }
    return () => { ws?.close(); wsRef.current = null; };
  }, [token]);

  const handleSearch = () => {
    void fetchAudit(1, filterUser, filterType);
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await adminApi.auditExport();
      const url = URL.createObjectURL(res.data as Blob);
      const a   = document.createElement('a');
      a.href    = url;
      a.download = `audit_log_${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setError('Export failed');
    } finally {
      setExporting(false);
    }
  };

  const board = useLiveBoard({
    id: 'audit',
    title: 'Audit board',
    sources: [
      { id: 'events', label: 'Audit events', endpoint: '/api/admin/audit-log',
        note: 'the filters above narrow this read; the record is the answer it received' },
    ],
  });

  return (
    <PageShell reads={false} width="wide"
        title="Audit Log"
        subtitle={`${total.toLocaleString()} events total${liveCount > 0 ? ` · ${liveCount} live` : ''}`}
        actions={
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <button onClick={() => navigate('/audit-progress')}
              title="Every finding, review surface, captured frame and injected-defect harness this audit has produced"
              style={{ padding: '6px 13px', background: 'var(--accent-soft)', border: '1px solid var(--border-strong)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
              <Microscope size="1em" aria-hidden /> Audit Progress
            </button>
            <button onClick={() => navigate('/security')}
              style={{ padding: '6px 13px', background: 'color-mix(in srgb, var(--loss) 8%, var(--surface))', border: '1px solid color-mix(in srgb, var(--loss) 11%, var(--surface))', borderRadius: 7, color: 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
              <Shield size="1em" aria-hidden /> Security
            </button>
            <button onClick={() => navigate('/auto-heal')}
              style={{ padding: '6px 13px', background: 'color-mix(in srgb, var(--gain) 12%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.12)', borderRadius: 7, color: 'var(--gain)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
              <Wrench size="1em" aria-hidden /> Auto-Heal
            </button>
            <button
              onClick={handleExport}
              disabled={exporting}
              style={s.exportBtn}
            >
              {exporting ? <Spinner size="sm" /> : <><ArrowDownToLine size="1em" aria-hidden="true" /> Export CSV</>}
            </button>
          </div>
        }
    >

      <div style={{ marginBottom: 16 }}>
        <PayloadWorkspace config={board} testId="audit-workspace" height={190} />
      </div>

      {/* Filters */}
      <div style={s.filters}>
        <input aria-label="Filter by user ID"
          type="text"
          placeholder="Filter by user ID…"
          value={filterUser}
          onChange={(e) => setFilterUser(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
          style={s.input}
        />
        <input aria-label="Filter by event type"
          type="text"
          placeholder="Filter by event type…"
          value={filterType}
          onChange={(e) => setFilterType(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
          style={s.input}
        />
        <button onClick={handleSearch} style={s.searchBtn}>
          Search
        </button>
        <button
          onClick={() => {
            setFilterUser('');
            setFilterType('');
            void fetchAudit(1, '', '');
          }}
          style={s.clearBtn}
        >
          Clear
        </button>
      </div>

      {error && (
        <ErrorBanner
          message={error}
          onDismiss={() => setError(null)}
          style={{ marginBottom: 16 }}
        />
      )}

      {!loading && events.length === 0 && !error ? (
        <EmptyState
          icon={Search}
          title="No events match your filters"
          description="Try adjusting your filters or check back after some activity."
        />
      ) : (
        <DataTable<AuditEvent>
          columns={COLUMNS}
          data={events}
          rowKey={(r) => r.event_id}
          loading={loading}
          pageSize={PAGE_SIZE}
          emptyMessage="No events match your filters"
        />
      )}

      {/* Manual pagination (server-side) */}
      {pages > 1 && !loading && (
        <div style={s.pagination}>
          <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
            Page {page} of {pages}
          </span>
          <div style={{ display: 'flex', gap: 6 }}>
            <button
              disabled={page <= 1}
              onClick={() => void fetchAudit(page - 1, filterUser, filterType)}
              style={s.pageBtn}
            >
              ‹ Prev
            </button>
            <button
              disabled={page >= pages}
              onClick={() => void fetchAudit(page + 1, filterUser, filterType)}
              style={s.pageBtn}
            >
              Next ›
            </button>
          </div>
        </div>
      )}
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page: {
    padding: '24px 28px',
    maxWidth: 1200,
  },
  filters: {
    display: 'flex',
    gap: 8,
    marginBottom: 16,
    flexWrap: 'wrap',
  },
  input: {
    background: 'var(--surface, var(--raised))',
    border: '1px solid var(--border, var(--border-strong))',
    borderRadius: 6,
    color: 'var(--text, var(--text-strong))',
    fontSize: 'var(--fs-body)',
    padding: '7px 12px',
    width: 220,
    outline: 'none',
  },
  searchBtn: {
    background: 'var(--link)',
    border: 'none',
    borderRadius: 6,
    color: 'var(--accent-ink)',
    cursor: 'pointer',
    fontSize: 'var(--fs-body)',
    fontWeight: 600,
    padding: '7px 16px',
  },
  clearBtn: {
    background: 'transparent',
    border: '1px solid var(--border, var(--border-strong))',
    borderRadius: 6,
    color: 'var(--text-muted, var(--text-dim))',
    cursor: 'pointer',
    fontSize: 'var(--fs-body)',
    padding: '7px 12px',
  },
  exportBtn: {
    alignItems: 'center',
    background: 'transparent',
    border: '1px solid var(--border, var(--border-strong))',
    borderRadius: 6,
    color: 'var(--text-muted, var(--text-dim))',
    cursor: 'pointer',
    display: 'flex',
    fontSize: 'var(--fs-body)',
    gap: 6,
    padding: '7px 14px',
  },
  pagination: {
    alignItems: 'center',
    display: 'flex',
    gap: 12,
    justifyContent: 'flex-end',
    marginTop: 12,
  },
  pageBtn: {
    background: 'transparent',
    border: '1px solid var(--border, var(--border-strong))',
    borderRadius: 6,
    color: 'var(--text-dim)',
    cursor: 'pointer',
    fontSize: 'var(--fs-body)',
    padding: '5px 12px',
  },
};

export default AuditLog;
