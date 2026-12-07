/**
 * pages/Orders.tsx
 * HOPEFX-AI-TRADING — Copyright (c) 2025-2026 — AGPL-3.0, share all modifications.
 *
 * Order management: every open, filled and cancelled order for the signed-in
 * trader, with cancel on anything still working. Added 2026-10-09 — the data
 * always existed at /api/trading/orders but no page showed it; operators had
 * to watch the Trade dock to see what they had working.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { useUrlState } from '../lib/continuity';
import { ChevronLeft, ChevronRight, ClipboardList, RefreshCw, XCircle } from 'lucide-react';
import { api, tradingApi } from '../hooks/useApi';
import { extractApiError, fmtDateTime } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { EmptyState } from '../components/EmptyState';
import { useConfirm } from '../components/ConfirmDialog';
import { useToast } from '../components/Toast';

interface OrderRow {
  id?: string;
  order_id?: string;
  symbol?: string;
  side?: string;
  type?: string;
  quantity?: number;
  qty?: number;
  limit_price?: number | null;
  price?: number | null;
  filled_quantity?: number;
  status?: string;
  created_at?: string;
  timestamp?: string;
}

interface OrdersResponse {
  orders?: OrderRow[];
  count?: number;
  total?: number;
  offset?: number;
  limit?: number;
}

const PAGE_SIZE = 50;

type Status = 'open' | 'filled' | 'cancelled';
const TABS: Array<{ id: Status | 'all'; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'open', label: 'Open' },
  { id: 'filled', label: 'Filled' },
  { id: 'cancelled', label: 'Cancelled' },
];

const Orders: React.FC = () => {
  // In the URL (standard §S2): back/forward, a reload and a shared link all
  // return to the same tab and page instead of the first page of "all".
  const [tabParam, setTabParam] = useUrlState('status', 'all');
  const tab = (TABS.some((t) => t.id === tabParam) ? tabParam : 'all') as Status | 'all';
  const [pageParam, setPageParam] = useUrlState('page', '1');
  const page = Math.max(0, (Number.parseInt(pageParam, 10) || 1) - 1);
  const setTab = useCallback((next: Status | 'all') => { setTabParam(next); setPageParam('1'); }, [setTabParam, setPageParam]);
  const setPage = useCallback((next: number | ((current: number) => number)) => {
    const value = typeof next === 'function' ? next(page) : next;
    setPageParam(String(Math.max(0, value) + 1));
  }, [page, setPageParam]);
  const [rows, setRows] = useState<OrderRow[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState('Account-scoped trading orders endpoint');
  const confirm = useConfirm();
  const toast = useToast();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await tradingApi.orders(
        tab === 'all'
          ? { limit: PAGE_SIZE, offset: page * PAGE_SIZE }
          : { status: tab, limit: PAGE_SIZE, offset: page * PAGE_SIZE },
      );
      const data = res.data as OrdersResponse | OrderRow[];
      if (Array.isArray(data)) {
        setRows(data);
        setTotal(null);
        setSource('Account-scoped trading orders endpoint (response total unavailable)');
      } else {
        setRows(data.orders ?? []);
        setTotal(typeof data.total === 'number' ? data.total : null);
        setSource('Account-scoped trading orders endpoint');
      }
    } catch (e) {
      // "could not load" must never render as "no orders" (audit F6 shape).
      setError(extractApiError(e, 'Orders could not be loaded'));
    } finally {
      setLoading(false);
    }
  }, [page, tab]);

  useEffect(() => { void load(); }, [load]);

  const cancel = async (r: OrderRow) => {
    const id = r.id ?? r.order_id;
    if (!id) return;
    const ok = await confirm({
      title: 'Cancel this order?',
      description: `${(r.side || '').toUpperCase()} ${r.quantity ?? r.qty ?? ''} ${r.symbol ?? ''} — the cancel goes to the broker immediately and cannot be undone.`,
      confirmLabel: 'Cancel order',
      variant: 'danger',
    });
    if (!ok) return;
    try {
      await api.delete(`/trading/orders/${encodeURIComponent(id)}`);
      toast.success(`Order ${id} cancelled`);
      await load();
    } catch (e) {
      toast.error(extractApiError(e, 'Cancel failed'));
    }
  };

  const qty = (r: OrderRow) => r.quantity ?? r.qty;
  const px = (r: OrderRow) => r.limit_price ?? r.price;
  const when = (r: OrderRow) => r.created_at ?? r.timestamp ?? '';

  return (
    <PageShell
      width="wide"
      title="Orders"
        subtitle="Account-scoped open, filled and cancelled orders. Results are shown in bounded pages."
      actions={
        <button
          onClick={() => void load()}
          className="flex items-center gap-s1 rounded-md2 px-card py-row text-label font-semibold text-link border border-edge bg-surface hover:bg-raised cursor-pointer"
        >
          <RefreshCw size={12} aria-hidden /> Refresh
        </button>
      }
    >
      <div className="flex items-center gap-s1 mb-grid" role="tablist" aria-label="Order status">
        {TABS.map(t => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={
              tab === t.id
                ? 'rounded-md2 px-card py-row text-label font-semibold bg-accent text-on-accent cursor-pointer'
                : 'rounded-md2 px-card py-row text-label font-semibold text-dim border border-edge bg-surface hover:bg-raised cursor-pointer'
            }
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="mb-grid flex flex-wrap items-center justify-between gap-s2 text-label text-dim" aria-live="polite">
        <span data-testid="orders-source">
          Source: {source}. {loading ? 'Loading current page…' : error ? 'The source did not respond.' : total !== null
            ? rows.length === 0
              ? 'No rows in this page.'
              : `Showing ${page * PAGE_SIZE + 1}–${page * PAGE_SIZE + rows.length} of ${total}.`
            : `Showing ${rows.length} rows from the current response; total unavailable.`}
        </span>
        {!error && total !== null && total > PAGE_SIZE && (
          <div className="flex items-center gap-s2" aria-label="Order pages">
            <button
              type="button"
              onClick={() => setPage((current) => Math.max(0, current - 1))}
              disabled={page === 0 || loading}
              aria-label="Previous order page"
              className="inline-flex min-h-touch items-center gap-s1 rounded-md2 border border-edge px-chip-x py-chip-y text-label font-semibold text-link disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ChevronLeft size={13} aria-hidden /> Previous
            </button>
            <span aria-label={`Order page ${page + 1}`}>Page {page + 1}</span>
            <button
              type="button"
              onClick={() => setPage((current) => current + 1)}
              disabled={loading || (total !== null && (page + 1) * PAGE_SIZE >= total)}
              aria-label="Next order page"
              className="inline-flex min-h-touch items-center gap-s1 rounded-md2 border border-edge px-chip-x py-chip-y text-label font-semibold text-link disabled:cursor-not-allowed disabled:opacity-40"
            >
              Next <ChevronRight size={13} aria-hidden />
            </button>
          </div>
        )}
      </div>

      {error && (
        <div role="alert" className="mb-grid rounded-md2 px-card py-row text-body text-loss border border-loss bg-surface">
          {error} —{' '}
          <button className="underline cursor-pointer" onClick={() => void load()}>try again</button>
        </div>
      )}

      {!error && !loading && rows.length === 0 && (
        <EmptyState
          icon={ClipboardList}
          title={tab === 'open' ? 'Nothing working right now' : 'No orders here yet'}
          description="Place a trade from the Trade page and it will show up here the moment it is registered."
        />
      )}

      {!error && (loading || rows.length > 0) && (
        <div className="rounded-lg2 overflow-x-auto border border-hairline">
          <table className="w-full text-body" style={{ borderCollapse: 'collapse' }}>
            <thead>
              <tr className="text-label uppercase tracking-wide text-muted">
                {['Time', 'Symbol', 'Side', 'Type', 'Qty', 'Limit', 'Filled', 'Status', ''].map(h => (
                  <th key={h} className="text-left px-card py-row font-semibold border-b border-edge bg-raised">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody style={{ fontVariantNumeric: 'tabular-nums' }}>
              {loading
                ? Array.from({ length: 6 }).map((_, i) => (
                    <tr key={i} className="bg-surface">
                      {Array.from({ length: 9 }).map((_, j) => (
                        <td key={j} role="presentation" aria-hidden="true" className="px-card py-row border-b border-hairline">
                          <div className="h-s3 rounded animate-pulse bg-raised" />
                        </td>
                      ))}
                    </tr>
                  ))
                : rows.map((r, i) => {
                    const id = r.id ?? r.order_id ?? String(i);
                    const open = (r.status || '').toLowerCase() === 'open';
                    const buy = (r.side || '').toLowerCase() === 'buy';
                    return (
                      <tr key={id} className="bg-surface hover:bg-raised">
                        <td className="px-card py-row text-dim border-b border-hairline whitespace-nowrap">
                          {/* Was `new Date(when(r)).toLocaleString()`, hand-rolled and
                              unguarded: an unparseable timestamp printed "Invalid Date"
                              while every other surface in the app printed a dash. */}
                          {fmtDateTime(when(r))}
                        </td>
                        <td className="px-card py-row font-semibold text-strong border-b border-hairline">{r.symbol ?? '—'}</td>
                        <td className={`px-card py-row font-bold border-b border-hairline ${buy ? 'text-gain' : 'text-loss'}`}>
                          {(r.side || '—').toUpperCase()}
                        </td>
                        <td className="px-card py-row text-dim border-b border-hairline">{(r.type || '—').toUpperCase()}</td>
                        <td className="px-card py-row text-right border-b border-hairline">{qty(r) ?? '—'}</td>
                        <td className="px-card py-row text-right border-b border-hairline">{px(r) ?? '—'}</td>
                        <td className="px-card py-row text-right border-b border-hairline">{r.filled_quantity ?? '—'}</td>
                        <td className="px-card py-row border-b border-hairline">
                          <span
                            className={`rounded px-s1 text-label font-semibold bg-raised ${
                              open ? 'text-warn' : (r.status || '').toLowerCase() === 'filled' ? 'text-gain' : 'text-muted'
                            }`}
                          >
                            {(r.status || 'unknown').toUpperCase()}
                          </span>
                        </td>
                        <td className="px-card py-row text-right border-b border-hairline whitespace-nowrap">
                          {/* An order could be cancelled and amended through
                              /orders/{order_id} but not READ: the path had DELETE and
                              PATCH and no GET, and the row had no destination. */}
                          <a
                            href={`/orders/${encodeURIComponent(id)}`}
                            aria-label={`Inspect order ${id}`}
                            className="inline-flex min-h-touch items-center rounded border border-[var(--border-strong)] px-chip-x py-chip-y text-[var(--fs-label)] font-semibold text-[var(--text-dim)] hover:border-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 mr-1.5"
                          >
                            Inspect
                          </a>
                          {open && (
                            <button
                              onClick={() => void cancel(r)}
                              aria-label={`Cancel order ${id}`}
                              className="inline-flex items-center gap-s1 rounded-md2 px-chip-x py-chip-y text-label font-semibold text-loss border border-edge hover:bg-raised cursor-pointer"
                            >
                              <XCircle size={12} aria-hidden /> Cancel
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
            </tbody>
          </table>
        </div>
      )}
    </PageShell>
  );
};

export default Orders;
