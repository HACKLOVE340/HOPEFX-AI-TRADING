/**
 * pages/Orders.tsx
 * HOPEFX-AI-TRADING — Copyright (c) 2025-2026 — AGPL-3.0, share all modifications.
 *
 * Order management: every open, filled and cancelled order for the signed-in
 * trader, with cancel on anything still working. Added 2026-10-09 — the data
 * always existed at /api/trading/orders but no page showed it; operators had
 * to watch the Trade dock to see what they had working.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ChevronLeft, ChevronRight, ClipboardList, Download, RefreshCw, XCircle } from 'lucide-react';
import { api, tradingApi } from '../hooks/useApi';
import { extractApiError, fmtDateTime } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { EmptyState } from '../components/EmptyState';
import { useConfirm } from '../components/ConfirmDialog';
import { useToast } from '../components/Toast';
import { useStore } from '../store';
import { SavedViewsBar } from '../components/SavedViewsBar';
import type { SavedView } from '../lib/savedViews';
import {
  VIEW_PARAM,
  filtersFromParams,
  hasExplicitFilters,
  pageColumnsFromView,
  paramsWithView,
  viewColumnsFromPage,
} from '../lib/orderViews';

interface OrderRow {
  id?: string;
  order_id?: string;
  symbol?: string;
  side?: string;
  type?: string;
  order_type?: string;
  quantity?: number | null;
  qty?: number | null;
  limit_price?: number | null;
  price?: number | null;
  filled_quantity?: number | null;
  status?: string;
  created_at?: string;
  timestamp?: string;
  [key: string]: unknown;
}

interface OrdersResponse {
  orders?: OrderRow[];
  count?: number;
  total?: number;
  offset?: number;
  limit?: number;
}

const PAGE_SIZE = 50;
const ORDER_COLUMNS: Array<{ key: string; label: string }> = [
  { key: 'time', label: 'Time' }, { key: 'symbol', label: 'Symbol' }, { key: 'side', label: 'Side' },
  { key: 'type', label: 'Type' }, { key: 'quantity', label: 'Qty' }, { key: 'limit', label: 'Limit' },
  { key: 'filled', label: 'Filled' }, { key: 'status', label: 'Status' }, { key: 'actions', label: 'Actions' },
];

const DEFAULT_COLUMNS: readonly string[] = ORDER_COLUMNS.map((column) => column.key);

type Status = 'open' | 'filled' | 'cancelled';
const TABS: Array<{ id: Status | 'all'; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'open', label: 'Open' },
  { id: 'filled', label: 'Filled' },
  { id: 'cancelled', label: 'Cancelled' },
];

const Orders: React.FC = () => {
  // Keep tab and pagination in the URL. Updating them together must use one
  // search-param transaction: separate setSearchParams calls in the same
  // event overwrite each other, which used to make the status tabs no-op.
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get('status') ?? 'all';
  const tab = (TABS.some((t) => t.id === tabParam) ? tabParam : 'all') as Status | 'all';
  const pageParam = searchParams.get('page') ?? '1';
  const page = Math.max(0, (Number.parseInt(pageParam, 10) || 1) - 1);
  const setTab = useCallback((next: Status | 'all') => {
    setSearchParams((current) => {
      const updated = new URLSearchParams(current);
      if (next === 'all') updated.delete('status');
      else updated.set('status', next);
      updated.delete('page');
      // The page no longer shows exactly the saved view, so it stops naming one.
      updated.delete(VIEW_PARAM);
      return updated;
    }, { replace: true });
  }, [setSearchParams]);
  const setPage = useCallback((next: number | ((current: number) => number)) => {
    const currentPage = Math.max(0, (Number.parseInt(searchParams.get('page') ?? '1', 10) || 1) - 1);
    const value = typeof next === 'function' ? next(currentPage) : next;
    setSearchParams((current) => {
      const updated = new URLSearchParams(current);
      const oneBased = Math.max(0, value) + 1;
      if (oneBased === 1) updated.delete('page');
      else updated.set('page', String(oneBased));
      return updated;
    }, { replace: true });
  }, [searchParams, setSearchParams]);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const userId = useStore((state) => state.user?.id ?? 'anonymous');
  const [visibleColumns, setVisibleColumns] = useState<string[]>([...DEFAULT_COLUMNS]);
  const [columnChooserOpen, setColumnChooserOpen] = useState(false);
  const [selectedOrder, setSelectedOrder] = useState<OrderRow | null>(null);
  const closeDetailsRef = useRef<HTMLButtonElement | null>(null);
  const detailsTriggerRef = useRef<HTMLButtonElement | null>(null);
  const sortKeys = ['created_at', 'symbol', 'side', 'type', 'quantity', 'limit_price', 'filled_quantity', 'status'];
  const sortKey = searchParams.get('sort');
  const sort = sortKey && sortKeys.includes(sortKey)
    ? { key: sortKey, direction: searchParams.get('sortDir') === 'desc' ? 'desc' as const : 'asc' as const }
    : null;
  const sortField = sort?.key;
  const sortDirection = sort?.direction;
  const symbolFilter = searchParams.get('symbol') ?? '';
  const sideFilter = searchParams.get('side') ?? '';
  const typeFilter = searchParams.get('type') ?? '';
  const quantityFilter = searchParams.get('quantity') ?? '';
  const priceFilter = searchParams.get('price') ?? '';
  const filledFilter = searchParams.get('filled') ?? '';
  const createdFilter = searchParams.get('created') ?? '';
  const quantityMinFilter = searchParams.get('quantityMin') ?? '';
  const quantityMaxFilter = searchParams.get('quantityMax') ?? '';
  const priceMinFilter = searchParams.get('priceMin') ?? '';
  const priceMaxFilter = searchParams.get('priceMax') ?? '';
  const filledMinFilter = searchParams.get('filledMin') ?? '';
  const filledMaxFilter = searchParams.get('filledMax') ?? '';
  const createdFromFilter = searchParams.get('createdFrom') ?? '';
  const createdToFilter = searchParams.get('createdTo') ?? '';

  const setListFilter = useCallback((key: 'symbol' | 'side' | 'type' | 'quantity' | 'price' | 'filled' | 'created' | 'quantityMin' | 'quantityMax' | 'priceMin' | 'priceMax' | 'filledMin' | 'filledMax' | 'createdFrom' | 'createdTo', value: string) => {
    setSearchParams((current) => {
      const updated = new URLSearchParams(current);
      if (value) updated.set(key, value);
      else updated.delete(key);
      updated.delete('page');
      updated.delete(VIEW_PARAM);
      return updated;
    }, { replace: true });
  }, [setSearchParams]);
  const [rows, setRows] = useState<OrderRow[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState('Account-scoped trading orders endpoint');
  const requestIdRef = useRef(0);

  useEffect(() => {
    if (!selectedOrder) return;
    closeDetailsRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setSelectedOrder(null);
        detailsTriggerRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [selectedOrder]);

  useEffect(() => {
    try {
      const saved = localStorage.getItem(`hopefx:orders:columns:${userId}`);
      if (saved) {
        const parsed: unknown = JSON.parse(saved);
        if (
          Array.isArray(parsed)
          && parsed.length > 0
          && parsed.every((item) => typeof item === 'string' && ORDER_COLUMNS.some((column) => column.key === item))
        ) {
          setVisibleColumns([...new Set(parsed as string[])]);
        }
      }
    } catch {
      // Storage can be disabled by policy; the default column set remains usable.
    }
  }, [userId]);

  useEffect(() => {
    try {
      localStorage.setItem(`hopefx:orders:columns:${userId}`, JSON.stringify(visibleColumns));
    } catch {
      // Persistence is a convenience, not a prerequisite for viewing orders.
    }
  }, [userId, visibleColumns]);
  const confirm = useConfirm();
  const toast = useToast();

  // Saved views (WP-10): the view's filters become the URL's, so the server
  // scope stays one explicit query and the link can be shared. The default
  // view is applied only when the page was opened without filters of its own.
  const appliedViewId = searchParams.get(VIEW_PARAM);
  const [openedWithFilters] = useState(() => hasExplicitFilters(searchParams));
  const applyView = useCallback((view: SavedView | null) => {
    const next = paramsWithView(searchParams, view);
    const status = next.get('status');
    if (status && !TABS.some((t) => t.id === status)) {
      // The store accepts statuses this page has no tab for; showing "All"
      // while the URL says otherwise would be two scopes on one screen.
      next.delete('status');
      toast.error(`This view filters by status “${status}”, which this page has no tab for; showing all statuses.`);
    }
    setSearchParams(next, { replace: true });
    if (view) setVisibleColumns(pageColumnsFromView(view.columns, DEFAULT_COLUMNS));
  }, [searchParams, setSearchParams, toast]);

  const load = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await tradingApi.orders({
        ...(tab === 'all' ? {} : { status: tab }),
        ...(symbolFilter.trim() ? { symbol: symbolFilter.trim() } : {}),
        ...(sideFilter ? { side: sideFilter } : {}),
        ...(typeFilter ? { type: typeFilter } : {}),
        ...(quantityFilter ? { quantity: Number(quantityFilter) } : {}),
        ...(priceFilter ? { price: Number(priceFilter) } : {}),
        ...(filledFilter ? { filled: Number(filledFilter) } : {}),
        ...(createdFilter ? { created: createdFilter } : {}),
        ...(quantityMinFilter ? { quantityMin: Number(quantityMinFilter) } : {}),
        ...(quantityMaxFilter ? { quantityMax: Number(quantityMaxFilter) } : {}),
        ...(priceMinFilter ? { priceMin: Number(priceMinFilter) } : {}),
        ...(priceMaxFilter ? { priceMax: Number(priceMaxFilter) } : {}),
        ...(filledMinFilter ? { filledMin: Number(filledMinFilter) } : {}),
        ...(filledMaxFilter ? { filledMax: Number(filledMaxFilter) } : {}),
        ...(createdFromFilter ? { createdFrom: createdFromFilter } : {}),
        ...(createdToFilter ? { createdTo: createdToFilter } : {}),
        ...(sortField && sortDirection ? { sort: sortField, sortDir: sortDirection } : {}),
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      });
      if (requestId !== requestIdRef.current) return;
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
      if (requestId !== requestIdRef.current) return;
      // "could not load" must never render as "no orders" (audit F6 shape).
      setError(extractApiError(e, 'Orders could not be loaded'));
    } finally {
      if (requestId === requestIdRef.current) setLoading(false);
    }
  }, [createdFilter, createdFromFilter, createdToFilter, filledFilter, filledMaxFilter, filledMinFilter, page, priceFilter, priceMaxFilter, priceMinFilter, quantityFilter, quantityMaxFilter, quantityMinFilter, sideFilter, sortDirection, sortField, symbolFilter, tab, typeFilter]);

  useEffect(() => {
    void load();
    return () => { requestIdRef.current += 1; };
  }, [load]);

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

  const orderType = (r: OrderRow) => r.type ?? r.order_type;
  const qty = (r: OrderRow) => r.quantity ?? r.qty;
  const px = (r: OrderRow) => r.limit_price ?? r.price;
  const when = (r: OrderRow) => r.created_at ?? r.timestamp ?? '';
  const activeSort = sort;
  const sortedRows = activeSort
    ? [...rows].sort((a, b) => {
        const left = activeSort.key === 'quantity' ? qty(a) : activeSort.key === 'limit_price' ? px(a) : activeSort.key === 'created_at' ? when(a) : activeSort.key === 'type' ? orderType(a) : a[activeSort.key];
        const right = activeSort.key === 'quantity' ? qty(b) : activeSort.key === 'limit_price' ? px(b) : activeSort.key === 'created_at' ? when(b) : activeSort.key === 'type' ? orderType(b) : b[activeSort.key];
        const comparison = typeof left === 'number' && typeof right === 'number'
          ? left - right
          : String(left ?? '').localeCompare(String(right ?? ''), 'en', { numeric: true, sensitivity: 'base' });
        return activeSort.direction === 'asc' ? comparison : -comparison;
      })
    : rows;
  const toggleSort = (key: string) => {
    setSearchParams((current) => {
      const updated = new URLSearchParams(current);
      const nextDirection = sort?.key === key && sort.direction === 'asc' ? 'desc' : 'asc';
      updated.set('sort', key);
      updated.set('sortDir', nextDirection);
      return updated;
    }, { replace: true });
  };
  const exportCsv = () => {
    const allFields: Array<[string, string, (row: OrderRow) => unknown]> = [
      ['time', 'Time', when], ['symbol', 'Symbol', (row) => row.symbol], ['side', 'Side', (row) => row.side],
      ['type', 'Type', orderType], ['quantity', 'Quantity', qty], ['limit', 'Limit price', px],
      ['filled', 'Filled quantity', (row) => row.filled_quantity], ['status', 'Status', (row) => row.status],
    ];
    const fields = allFields.filter(([key]) => visibleColumns.includes(key));
    const quote = (value: unknown) => `"${String(value ?? '').replace(/"/g, '""')}"`;
    const csv = [fields.map(([, label]) => quote(label)).join(','), ...sortedRows.map((row) => fields.map(([, , get]) => quote(get(row))).join(','))].join('\\r\\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `orders-page-${page + 1}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <PageShell
      width="wide"
      title="Orders"
        subtitle="Account-scoped open, filled and cancelled orders. Results are shown in bounded pages."
      actions={
        <div className="flex flex-wrap gap-s1">
          <button
            type="button"
            aria-expanded={columnChooserOpen}
            onClick={() => setColumnChooserOpen((openState) => !openState)}
            className="flex items-center gap-s1 rounded-md2 px-card py-row text-label font-semibold text-link border border-edge bg-surface hover:bg-raised cursor-pointer"
          >
            Columns
          </button>
          <button
            type="button"
            onClick={exportCsv}
            disabled={loading || rows.length === 0}
            className="flex items-center gap-s1 rounded-md2 px-card py-row text-label font-semibold text-link border border-edge bg-surface hover:bg-raised disabled:opacity-50 cursor-pointer"
          >
            <Download size={12} aria-hidden /> Export page CSV
          </button>
          <button
            type="button"
            onClick={() => void load()}
            className="flex items-center gap-s1 rounded-md2 px-card py-row text-label font-semibold text-link border border-edge bg-surface hover:bg-raised cursor-pointer"
          >
            <RefreshCw size={12} aria-hidden /> Refresh
          </button>
        </div>
      }
    >
      <SavedViewsBar
        resource="orders"
        filtersToSave={filtersFromParams(searchParams)}
        columns={viewColumnsFromPage(visibleColumns)}
        onColumnsChange={(next) => setVisibleColumns(pageColumnsFromView(next, DEFAULT_COLUMNS))}
        appliedViewId={appliedViewId}
        onApplyView={applyView}
        showColumnsControl={false}
        applyDefaultOnLoad={!openedWithFilters}
      />

      <div className="flex items-center gap-s1 mb-grid" role="tablist" aria-label="Order status">
        {TABS.map((t, index) => (
          <button
            key={t.id}
            ref={(element) => { tabRefs.current[index] = element; }}
            role="tab"
            aria-selected={tab === t.id}
            tabIndex={tab === t.id ? 0 : -1}
            onClick={() => setTab(t.id)}
            onKeyDown={(event) => {
              const nextIndex = event.key === 'ArrowRight'
                ? (index + 1) % TABS.length
                : event.key === 'ArrowLeft'
                  ? (index - 1 + TABS.length) % TABS.length
                  : event.key === 'Home'
                    ? 0
                    : event.key === 'End'
                      ? TABS.length - 1
                      : -1;
              if (nextIndex < 0) return;
              event.preventDefault();
              const nextTab = TABS[nextIndex];
              if (!nextTab) return;
              setTab(nextTab.id);
              tabRefs.current[nextIndex]?.focus();
            }}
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

      {columnChooserOpen && (
        <fieldset className="mb-grid flex flex-wrap gap-s2 rounded-md2 border border-edge p-card" aria-label="Choose visible order columns">
          <legend className="px-s1 text-label font-semibold text-dim">Visible columns</legend>
          {ORDER_COLUMNS.map((column) => (
            <label key={column.key} className="inline-flex items-center gap-s1 text-label text-strong">
              <input
                type="checkbox"
                aria-label={`Show ${column.label} column`}
                checked={visibleColumns.includes(column.key)}
                disabled={column.key === 'actions'}
                onChange={(event) => setVisibleColumns((current) => {
                  if (event.target.checked) return [...new Set([...current, column.key])];
                  if (column.key === 'actions' || current.length <= 1) return current;
                  return current.filter((key) => key !== column.key);
                })}
              />
              {column.label}
            </label>
          ))}
        </fieldset>
      )}

      <div className="mb-grid flex flex-wrap items-end gap-s2" aria-label="Filter orders">
        <label className="flex flex-col gap-s1 text-label text-dim">
          Symbol
          <input
            aria-label="Filter orders by symbol"
            value={symbolFilter}
            onChange={(event) => setListFilter('symbol', event.target.value)}
            placeholder="e.g. EUR_USD"
            className="min-h-touch rounded-md2 border border-edge bg-surface px-card text-body text-strong"
          />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">
          Side
          <select
            aria-label="Filter orders by side"
            value={sideFilter}
            onChange={(event) => setListFilter('side', event.target.value)}
            className="min-h-touch rounded-md2 border border-edge bg-surface px-card text-body text-strong"
          >
            <option value="">All sides</option><option value="buy">Buy</option><option value="sell">Sell</option>
          </select>
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">
          Type
          <input
            aria-label="Filter orders by type"
            value={typeFilter}
            onChange={(event) => setListFilter('type', event.target.value)}
            placeholder="e.g. limit"
            maxLength={20}
            className="min-h-touch rounded-md2 border border-edge bg-surface px-card text-body text-strong"
          />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Quantity
          <input aria-label="Filter orders by quantity" type="number" min="0" step="any" value={quantityFilter} onChange={(event) => setListFilter('quantity', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Limit / price
          <input aria-label="Filter orders by price" type="number" step="any" value={priceFilter} onChange={(event) => setListFilter('price', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Filled qty
          <input aria-label="Filter orders by filled quantity" type="number" min="0" step="any" value={filledFilter} onChange={(event) => setListFilter('filled', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Created contains
          <input aria-label="Filter orders by created time substring" maxLength={64} value={createdFilter} onChange={(event) => setListFilter('created', event.target.value)} className="min-h-touch w-44 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Quantity minimum
          <input aria-label="Minimum order quantity" type="number" min="0" step="any" value={quantityMinFilter} onChange={(event) => setListFilter('quantityMin', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Quantity maximum
          <input aria-label="Maximum order quantity" type="number" min="0" step="any" value={quantityMaxFilter} onChange={(event) => setListFilter('quantityMax', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Price minimum
          <input aria-label="Minimum order price" type="number" step="any" value={priceMinFilter} onChange={(event) => setListFilter('priceMin', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Price maximum
          <input aria-label="Maximum order price" type="number" step="any" value={priceMaxFilter} onChange={(event) => setListFilter('priceMax', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Filled quantity minimum
          <input aria-label="Minimum filled quantity" type="number" min="0" step="any" value={filledMinFilter} onChange={(event) => setListFilter('filledMin', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Filled quantity maximum
          <input aria-label="Maximum filled quantity" type="number" min="0" step="any" value={filledMaxFilter} onChange={(event) => setListFilter('filledMax', event.target.value)} className="min-h-touch w-36 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Created from
          <input aria-label="Orders created on or after" type="date" value={createdFromFilter} onChange={(event) => setListFilter('createdFrom', event.target.value)} className="min-h-touch w-44 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
        <label className="flex flex-col gap-s1 text-label text-dim">Created to
          <input aria-label="Orders created on or before" type="date" value={createdToFilter} onChange={(event) => setListFilter('createdTo', event.target.value)} className="min-h-touch w-44 rounded-md2 border border-edge bg-surface px-card text-body text-strong" />
        </label>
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
                {[
                  ['time', 'Time', 'created_at'], ['symbol', 'Symbol', 'symbol'], ['side', 'Side', 'side'], ['type', 'Type', 'type'],
                  ['quantity', 'Qty', 'quantity'], ['limit', 'Limit', 'limit_price'], ['filled', 'Filled', 'filled_quantity'], ['status', 'Status', 'status'],
                  ['actions', '', ''],
                ].filter(([column]) => visibleColumns.includes(column ?? '')).map(([column, label, key]) => (
                  <th key={column} scope="col" aria-sort={sort?.key === key ? (sort?.direction === 'asc' ? 'ascending' : 'descending') : undefined} className="text-left px-card py-row font-semibold border-b border-edge bg-raised">
                    {key ? (
                      <button type="button" onClick={() => { if (key) toggleSort(key); }} className="min-h-touch cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500">
                        {label}{sort?.key === key ? (sort?.direction === 'asc' ? ' ▲' : ' ▼') : ' ↕'}
                      </button>
                    ) : label}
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
                : sortedRows.map((r, i) => {
                    const id = r.id ?? r.order_id ?? String(i);
                    const open = (r.status || '').toLowerCase() === 'open';
                    const buy = (r.side || '').toLowerCase() === 'buy';
                    return (
                      <tr key={id} className="bg-surface hover:bg-raised">
                        {visibleColumns.includes('time') && <td className="px-card py-row text-dim border-b border-hairline whitespace-nowrap">
                          {/* Was `new Date(when(r)).toLocaleString()`, hand-rolled and
                              unguarded: an unparseable timestamp printed "Invalid Date"
                              while every other surface in the app printed a dash. */}
                          {fmtDateTime(when(r))}
                        </td>}
                        {visibleColumns.includes('symbol') && <td className="px-card py-row font-semibold text-strong border-b border-hairline">{r.symbol ?? '—'}</td>}
                        {visibleColumns.includes('side') && <td className={`px-card py-row font-bold border-b border-hairline ${buy ? 'text-gain' : 'text-loss'}`}>
                          {(r.side || '—').toUpperCase()}
                        </td>}
                        {visibleColumns.includes('type') && <td className="px-card py-row text-dim border-b border-hairline">{(orderType(r) || '—').toUpperCase()}</td>}
                        {visibleColumns.includes('quantity') && <td className="px-card py-row text-right border-b border-hairline">{qty(r) ?? '—'}</td>}
                        {visibleColumns.includes('limit') && <td className="px-card py-row text-right border-b border-hairline">{px(r) ?? '—'}</td>}
                        {visibleColumns.includes('filled') && <td className="px-card py-row text-right border-b border-hairline">{r.filled_quantity ?? '—'}</td>}
                        {visibleColumns.includes('status') && <td className="px-card py-row border-b border-hairline">
                          <span
                            className={`rounded px-s1 text-label font-semibold bg-raised ${
                              open ? 'text-warn' : (r.status || '').toLowerCase() === 'filled' ? 'text-gain' : 'text-muted'
                            }`}
                          >
                            {(r.status || 'unknown').toUpperCase()}
                          </span>
                        </td>}
                        {visibleColumns.includes('actions') && <td className="px-card py-row text-right border-b border-hairline whitespace-nowrap">
                          {/* An order could be cancelled and amended through
                              /orders/{order_id} but not READ: the path had DELETE and
                              PATCH and no GET, and the row had no destination. */}
                          <button
                            type="button"
                            ref={detailsTriggerRef}
                            onClick={(event) => { detailsTriggerRef.current = event.currentTarget; setSelectedOrder(r); }}
                            aria-label={`Quick view order ${id}`}
                            className="inline-flex min-h-touch items-center rounded border border-edge px-chip-x py-chip-y text-label font-semibold text-link hover:bg-raised mr-1.5"
                          >
                            Details
                          </button>
                          <Link
                            to={`/orders/${encodeURIComponent(id)}`}
                            aria-label={`Inspect order ${id}`}
                            className="inline-flex min-h-touch items-center rounded border border-[var(--border-strong)] px-chip-x py-chip-y text-[var(--fs-label)] font-semibold text-[var(--text-dim)] hover:border-sky-400 hover:text-sky-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 mr-1.5"
                          >
                            Inspect
                          </Link>
                          {open && (
                            <button
                              onClick={() => void cancel(r)}
                              aria-label={`Cancel order ${id}`}
                              className="inline-flex items-center gap-s1 rounded-md2 px-chip-x py-chip-y text-label font-semibold text-loss border border-edge hover:bg-raised cursor-pointer"
                            >
                              <XCircle size={12} aria-hidden /> Cancel
                            </button>
                          )}
                        </td>}
                      </tr>
                    );
                  })}
            </tbody>
            {!loading && !error && rows.length > 0 && (
              <tfoot>
                <tr className="bg-raised text-label text-dim">
                  <td colSpan={visibleColumns.length} className="px-card py-row border-t border-edge">
                    Page rows: {rows.length}. Monetary total unavailable: the response has no trusted account-currency conversion basis for these orders.
                  </td>
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}

      {selectedOrder && (
        <aside className="fixed inset-y-0 right-0 z-40 w-full max-w-lg overflow-y-auto border-l border-edge bg-surface p-card shadow-2xl" aria-label="Order details" role="complementary">
          <div className="mb-grid flex items-center justify-between gap-s2">
            <h2 className="text-heading font-semibold text-strong">Order {selectedOrder.id ?? selectedOrder.order_id ?? 'details'}</h2>
            <button ref={closeDetailsRef} type="button" onClick={() => { setSelectedOrder(null); detailsTriggerRef.current?.focus(); }} className="min-h-touch rounded border border-edge px-chip-x py-chip-y text-label">Close details</button>
          </div>
          <dl className="grid grid-cols-2 gap-s2 text-body">
            {[
              ['Symbol', selectedOrder.symbol], ['Side', selectedOrder.side], ['Type', orderType(selectedOrder)],
              ['Quantity', qty(selectedOrder)], ['Limit price', px(selectedOrder)],
              ['Filled quantity', selectedOrder.filled_quantity], ['Status', selectedOrder.status],
              ['Created', when(selectedOrder) ? fmtDateTime(when(selectedOrder)) : undefined],
            ].map(([label, value]) => (
              <div key={label} className="rounded border border-edge p-s2">
                <dt className="text-label text-dim">{label}</dt>
                <dd className="font-medium text-strong">{value === undefined || value === null || value === '' ? 'Unavailable in this order record' : String(value)}</dd>
              </div>
            ))}
          </dl>
          <Link to={`/orders/${encodeURIComponent(String(selectedOrder.id ?? selectedOrder.order_id ?? ''))}`} className="mt-grid inline-flex min-h-touch items-center rounded border border-edge px-card py-chip-y text-label font-semibold text-link">
            Open linkable order record
          </Link>
        </aside>
      )}
    </PageShell>
  );
};

export default Orders;
