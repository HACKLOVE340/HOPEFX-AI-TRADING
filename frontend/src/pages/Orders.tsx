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
import { ClipboardList, RefreshCw, XCircle } from 'lucide-react';
import { api, tradingApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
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

type Status = 'open' | 'filled' | 'cancelled';
const TABS: Array<{ id: Status | 'all'; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'open', label: 'Open' },
  { id: 'filled', label: 'Filled' },
  { id: 'cancelled', label: 'Cancelled' },
];

const Orders: React.FC = () => {
  const [tab, setTab] = useState<Status | 'all'>('all');
  const [rows, setRows] = useState<OrderRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const confirm = useConfirm();
  const toast = useToast();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await tradingApi.orders(
        tab === 'all' ? { limit: 200 } : { status: tab, limit: 200 },
      );
      const data = res.data;
      setRows(Array.isArray(data) ? data : data?.orders ?? []);
    } catch (e) {
      // "could not load" must never render as "no orders" (audit F6 shape).
      setError(extractApiError(e, 'Orders could not be loaded'));
    } finally {
      setLoading(false);
    }
  }, [tab]);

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
      subtitle="Every order on this account — open, filled and cancelled — with cancel on anything still working."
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
                          {when(r) ? new Date(when(r)).toLocaleString() : '—'}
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
                        <td className="px-card py-row text-right border-b border-hairline">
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
