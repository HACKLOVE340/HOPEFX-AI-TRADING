/**
 * pages/Orders.tsx
 * HOPEFX-AI-TRADING — Copyright (c) 2025-2026 — AGPL-3.0, share all modifications.
 *
 * Order management: every open, filled and cancelled order for the signed-in
 * trader, with cancel on anything still working. Added 2026-10-09 — the data
 * always existed at /api/trading/orders but no page showed it; operators had
 * to watch the Trade dock to see what they had working.
 *
 * WP-10 (UI half, verdict GO 2026-10-15): server-scoped filters, saved views
 * and column configuration, built to the traversed flow prototype
 * (docs/audit/prototypes/WP-10-saved-views/saved-views.html). The rule the
 * whole workstream exists for:
 *
 *   THE COUNTS COME FROM ONE SCOPE. The line under the title prints the
 *   response's own `count`, `total` and `total_unfiltered` — shown rows,
 *   rows matching the applied scope, and the account's whole book — and a
 *   browser-side filter cannot make that claim, which is why the filters are
 *   query parameters and the applied set is echoed by the server
 *   (`applied_filters`, `scope`) and rendered from that echo, not from local
 *   state. While a read is in flight the line says "count not measured yet"
 *   rather than printing a zero: a spinner next to a zero is a claim the read
 *   already failed. "0 match this scope" and "the account is empty" are
 *   different sentences and the page never confuses them.
 *
 * Column configuration renders exactly the canonical seven the store accepts
 * (order_id, symbol, side, quantity, price, status, created_at) plus a
 * permanent actions cell — a stored selection and the rendered table cannot
 * disagree. The prototype's blotter carries no Type/Filled columns; those
 * cells live behind Inspect on the order detail page.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight, ClipboardList, Filter, RefreshCw, XCircle } from 'lucide-react';
import { api, tradingApi } from '../hooks/useApi';
import { extractApiError, fmtDateTime } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { EmptyState } from '../components/EmptyState';
import { useConfirm } from '../components/ConfirmDialog';
import { useToast } from '../components/Toast';
import { SavedViewsBar } from '../components/SavedViewsBar';
import { OrderBookWorkspace } from '../components/trading/OrderBookWorkspace';
import type { SavedView } from '../lib/savedViews';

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
  total_unfiltered?: number;
  offset?: number;
  limit?: number;
  applied_filters?: Record<string, string>;
  scope?: {
    resource?: string;
    user?: string;
    view_id?: string | null;
    view_name?: string | null;
    counted_from?: string;
  };
}

const PAGE_SIZE = 50;

type Status = 'open' | 'filled' | 'cancelled';
const TABS: Array<{ id: Status | 'all'; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'open', label: 'Open' },
  { id: 'filled', label: 'Filled' },
  { id: 'cancelled', label: 'Cancelled' },
];

/** The canonical columns, in canonical order — the same seven, in the same
 *  order, that persistence/saved_view_store.py will store for "orders". */
const CANONICAL_COLUMNS = ['order_id', 'symbol', 'side', 'quantity', 'price', 'status', 'created_at'] as const;
type CanonicalColumn = (typeof CANONICAL_COLUMNS)[number];

const COLUMN_LABEL: Record<CanonicalColumn, string> = {
  order_id: 'Order',
  symbol: 'Symbol',
  side: 'Side',
  quantity: 'Qty',
  price: 'Price',
  status: 'Status',
  created_at: 'Created',
};

const Orders: React.FC = () => {
  const [tab, setTab] = useState<Status | 'all'>('all');
  const [page, setPage] = useState(0);
  const [rows, setRows] = useState<OrderRow[]>([]);
  // The board reads the same rows the blotter shows; it is a view, not a second reader.
  const boardOrders = useMemo(
    () => rows.map((row) => ({ ...row, symbol: row.symbol ?? '—' })),
    [rows],
  );
  const [counts, setCounts] = useState<{ count: number; total: number | null; unfiltered: number | null } | null>(null);
  const [appliedFilters, setAppliedFilters] = useState<Record<string, string>>({});
  // Submitting the form with nothing set used to be indistinguishable from a
  // dead button: the request repeated the same query and no text appeared. The
  // page now says what it did and what came back.
  const [filterNote, setFilterNote] = useState<string | null>(null);
  const [scopeView, setScopeView] = useState<{ id: string; name: string } | null>(null);
  const [loading, setLoading] = useState(true);
  // Distinct from `loading`: true once a first read has finished either way. The board is hidden
  // on failure, so "loaded" never gets read as "the book is empty".
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState('Account-scoped trading orders endpoint');
  // Every read is stamped. Without it a Refresh that returned the same rows was
  // indistinguishable from a button that did nothing (the census recorded it as
  // a dead control), and a trader could not tell how old the book on screen was.
  const [readStamp, setReadStamp] = useState<{ n: number; at: string } | null>(null);

  // Explicit filter state. The symbol has a draft (typed) and an applied
  // (sent) value; side and status apply on change, like the prototype's
  // filter buttons.
  const [symbolDraft, setSymbolDraft] = useState('');
  const [symbol, setSymbol] = useState('');
  const [side, setSide] = useState<'' | 'buy' | 'sell'>('');

  // Saved-view state: the applied view record (its id is the query parameter)
  // and the rendered column selection (canonical order, enforced on the way
  // out of the bar).
  const [appliedView, setAppliedView] = useState<SavedView | null>(null);
  const [columns, setColumns] = useState<string[]>([...CANONICAL_COLUMNS]);

  const confirm = useConfirm();
  const toast = useToast();

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      // Params are built so an unfiltered read sends exactly {limit, offset} —
      // the contract the offset test pins, and the shape the API documents.
      const params: { status?: string; symbol?: string; side?: string; view?: string; limit: number; offset: number } = {
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      };
      if (tab !== 'all') params.status = tab;
      if (symbol) params.symbol = symbol;
      if (side) params.side = side;
      if (appliedView) params.view = appliedView.view_id;
      const res = await tradingApi.orders(params);
      const data = res.data as OrdersResponse | OrderRow[];
      if (Array.isArray(data)) {
        setRows(data);
        setCounts(null);
        setAppliedFilters({});
        setScopeView(null);
        setSource('Account-scoped trading orders endpoint (response total unavailable)');
      } else {
        const nextRows = data.orders ?? [];
        setRows(nextRows);
        // The counts line reads the response's own numbers. A missing field is
        // printed as "not carried", never as a zero.
        setCounts({
          count: typeof data.count === 'number' ? data.count : nextRows.length,
          total: typeof data.total === 'number' ? data.total : null,
          unfiltered: typeof data.total_unfiltered === 'number' ? data.total_unfiltered : null,
        });
        setAppliedFilters(data.applied_filters ?? {});
        setScopeView(
          data.scope?.view_id ? { id: data.scope.view_id, name: data.scope.view_name ?? data.scope.view_id } : null,
        );
        setSource('Account-scoped trading orders endpoint');
      }
    } catch (e) {
      // "could not load" must never render as "no orders" (audit F6 shape).
      setError(extractApiError(e, 'Orders could not be loaded'));
      setCounts(null);
    } finally {
      setLoading(false);
      setLoaded(true);
      setReadStamp((prev) => ({
        n: (prev?.n ?? 0) + 1,
        at: new Date().toLocaleTimeString([], { hour12: false }),
      }));
    }
  }, [page, tab, symbol, side, appliedView]);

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

  const clearFilters = () => {
    setFilterNote('Filters cleared — every condition was removed and the list was re-read.');
    setTab('all');
    setSymbolDraft('');
    setSymbol('');
    setSide('');
    setAppliedView(null);
    setPage(0);
  };

  const applyView = (view: SavedView | null) => {
    setAppliedView(view);
    setPage(0);
    if (view) {
      // A stored selection arrives canonical-validated; re-filter anyway so a
      // hand-edited record cannot reorder or smuggle columns into the table.
      const selection = Array.isArray(view.columns) ? view.columns : [];
      setColumns(selection.length > 0 ? CANONICAL_COLUMNS.filter((c) => selection.includes(c)) : [...CANONICAL_COLUMNS]);
    }
  };

  const zeroMatch = !error && !loading && counts !== null && counts.total === 0 && (counts.unfiltered ?? 0) > 0;
  const emptyAccount = !error && !loading && counts !== null && (counts.unfiltered ?? 0) === 0 && rows.length === 0;

  const renderCell = (col: string, r: OrderRow, i: number) => {
    const id = r.id ?? r.order_id ?? String(i);
    switch (col) {
      case 'order_id':
        return (
          <td key={col} className="px-card py-row font-mono text-dim border-b border-hairline whitespace-nowrap">
            {r.order_id ?? r.id ?? '—'}
          </td>
        );
      case 'symbol':
        return (
          <td key={col} className="px-card py-row font-semibold text-strong border-b border-hairline">{r.symbol ?? '—'}</td>
        );
      case 'side': {
        const buy = (r.side || '').toLowerCase() === 'buy';
        return (
          <td key={col} className={`px-card py-row font-bold border-b border-hairline ${buy ? 'text-gain' : 'text-loss'}`}>
            {(r.side || '—').toUpperCase()}
          </td>
        );
      }
      case 'quantity':
        return <td key={col} className="px-card py-row text-right border-b border-hairline">{qty(r) ?? '—'}</td>;
      case 'price':
        return <td key={col} className="px-card py-row text-right border-b border-hairline">{px(r) ?? '—'}</td>;
      case 'status': {
        const open = (r.status || '').toLowerCase() === 'open';
        return (
          <td key={col} className="px-card py-row border-b border-hairline">
            <span
              className={`rounded px-s1 text-label font-semibold bg-raised ${
                open ? 'text-warn' : (r.status || '').toLowerCase() === 'filled' ? 'text-gain' : 'text-muted'
              }`}
            >
              {(r.status || 'unknown').toUpperCase()}
            </span>
          </td>
        );
      }
      case 'created_at':
        return (
          <td key={col} className="px-card py-row text-dim border-b border-hairline whitespace-nowrap">
            {/* Was `new Date(when(r)).toLocaleString()`, hand-rolled and
                unguarded: an unparseable timestamp printed "Invalid Date"
                while every other surface in the app printed a dash. */}
            {fmtDateTime(when(r))}
          </td>
        );
      default:
        return <td key={`${col}-${id}`} className="px-card py-row border-b border-hairline">—</td>;
    }
  };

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
      {/* The counts rule: three numbers, one scope, read back from the
          response. While the read is in flight — or it failed, or the response
          carried no scope — the line says "not measured"; it never prints a
          zero it did not receive. */}
      <p className="mb-grid text-label text-dim" data-testid="orders-counts" aria-live="polite">
        {loading ? (
          <>count not measured yet — the read is in flight</>
        ) : error ? (
          <>count not measured — the orders read failed</>
        ) : counts === null ? (
          <>count not measured — the response carried no scope</>
        ) : (
          <>
            <b className="text-strong tabular-nums">{counts.count}</b> shown ·{' '}
            {counts.total !== null ? (
              <><b className="text-strong tabular-nums">{counts.total}</b> match this scope</>
            ) : (
              <>scope total not carried in this response</>
            )}{' '}
            {counts.unfiltered !== null && (
              <>· <b className="text-strong tabular-nums">{counts.unfiltered}</b> in the account</>
            )}
          </>
        )}
      </p>

      {/* The refresh's own answer. A second click always changes this line — the
          read counter — so "nothing happened" is never what the control says. */}
      <p className="mb-grid text-micro text-faint" data-testid="orders-read-stamp" aria-live="polite">
        {readStamp
          ? `read ${readStamp.n} · last at ${readStamp.at}${error ? ' · that read failed' : ''}`
          : 'not read yet'}
      </p>

      <div className="flex items-center gap-s1 mb-grid" role="tablist" aria-label="Order status">
        {TABS.map(t => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => { setTab(t.id); setPage(0); }}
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

      {/* Server-scoped filter controls: these become query parameters, and the
          row beneath prints what the server actually applied. */}
      <form
        className="mb-grid flex flex-wrap items-center gap-s2"
        onSubmit={(e) => {
          e.preventDefault();
          const next = symbolDraft.trim().toUpperCase();
          setFilterNote(
            next
              ? `Filter applied — the server is returning orders for ${next}.`
              : 'Filter applied — no condition was set, so the server is returning every order.',
          );
          setSymbol(next);
          setPage(0);
        }}
      >
        <label className="inline-flex items-center gap-s1 text-label text-dim">
          Symbol
          <input
            data-testid="filter-symbol"
            aria-label="Filter orders by symbol"
            value={symbolDraft}
            maxLength={20}
            placeholder="e.g. BTCUSD"
            onChange={(e) => setSymbolDraft(e.target.value)}
            className="min-h-touch w-36 rounded-md2 border border-edge bg-raised px-s2 py-row text-label text-strong"
          />
        </label>
        <label className="inline-flex items-center gap-s1 text-label text-dim">
          Side
          <select
            data-testid="filter-side"
            value={side}
            onChange={(e) => { setSide(e.target.value as '' | 'buy' | 'sell'); setPage(0); }}
            className="min-h-touch rounded-md2 border border-edge bg-raised px-s2 py-row text-label text-strong cursor-pointer"
          >
            <option value="">any</option>
            <option value="buy">buy</option>
            <option value="sell">sell</option>
          </select>
        </label>
        <button
          type="submit"
          data-testid="apply-filters"
          className="inline-flex min-h-touch items-center gap-s1 rounded-md2 border border-edge px-chip-x py-chip-y text-label font-semibold text-link hover:bg-raised cursor-pointer"
        >
          <Filter size={12} aria-hidden /> Apply filters
        </button>
        <button
          type="button"
          data-testid="clear-filters"
          onClick={clearFilters}
          className="inline-flex min-h-touch items-center gap-s1 rounded-md2 px-chip-x py-chip-y text-label font-semibold text-dim hover:text-strong cursor-pointer"
        >
          <XCircle size={12} aria-hidden /> Clear filters
        </button>
      </form>

      {/* The book as records, above the blotter: what is working, what was refused, and the
          gate that decided it. The table below stays the scanner; this is the inspection. */}
      {!error && (
      <section aria-label="Order book — spatial record view" className="mb-block rounded-md2 border border-edge bg-surface">
        <header className="flex flex-wrap items-baseline justify-between gap-s1 border-b border-hairline px-card py-row">
          <h2 className="text-title font-bold text-strong">Order book — spatial record view</h2>
          <span className="text-label text-dim">order → decision → gate → the request it decided against</span>
        </header>
        <div className="p-card">
          <OrderBookWorkspace height={500} orders={boardOrders} loading={!loaded} />
        </div>
      </section>
      )}

      <SavedViewsBar
        resource="orders"
        filtersToSave={appliedFilters}
        columns={columns}
        onColumnsChange={(next) => setColumns(next.length > 0 ? next : [...CANONICAL_COLUMNS])}
        appliedViewId={appliedView?.view_id ?? null}
        onApplyView={applyView}
      />

      {filterNote && (
        <p role="status" data-testid="orders-filter-note" className="mb-row text-label text-dim">
          {filterNote}
        </p>
      )}

      {/* The applied row renders the SERVER'S echo (applied_filters, scope),
          not the local inputs — what the person sees beside the counts is what
          the collection was actually filtered by, view included. */}
      {!loading && !error && (Object.keys(appliedFilters).length > 0 || scopeView) && (
        <div className="mb-grid flex flex-wrap items-center gap-s1 text-label text-dim" data-testid="orders-applied">
          <span className="text-muted">applied:</span>
          {Object.entries(appliedFilters).map(([k, v]) => (
            <span key={k} className="rounded-pill border border-edge bg-raised px-chip-x py-chip-y text-micro text-strong">
              {k}={v}
            </span>
          ))}
          {scopeView && (
            <span
              className="rounded-pill border border-accent bg-accent-soft px-chip-x py-chip-y text-micro text-strong"
              data-testid="orders-view-pill"
            >
              view: {scopeView.name}
              {appliedView && appliedView.view_id === scopeView.id ? ` · revision ${appliedView.revision}` : ''}
            </span>
          )}
        </div>
      )}

      <div className="mb-grid flex flex-wrap items-center justify-between gap-s2 text-label text-dim" aria-live="polite">
        <span data-testid="orders-source">
          Source: {source}. {loading ? 'Loading current page…' : error ? 'The source did not respond.' : counts?.total != null
            ? rows.length === 0
              ? 'No rows in this page.'
              : `Showing ${page * PAGE_SIZE + 1}–${page * PAGE_SIZE + rows.length} of ${counts.total}.`
            : `Showing ${rows.length} rows from the current response; total unavailable.`}
        </span>
        {!error && counts?.total != null && counts.total > PAGE_SIZE && (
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
              disabled={loading || (page + 1) * PAGE_SIZE >= counts.total}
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

      {/* "0 match this scope" and "the account is empty" are different
          sentences: the first names the account total and offers the way back,
          the second is the honest empty state. */}
      {zeroMatch && (
        <EmptyState
          icon={Filter}
          title="No orders match this scope"
          description={
            counts?.unfiltered != null
              ? `The account holds ${counts.unfiltered} order${counts.unfiltered === 1 ? '' : 's'}; none match the filters or view the server applied.`
              : 'None match the filters or view the server applied.'
          }
          action={
            <button
              type="button"
              onClick={clearFilters}
              className="inline-flex min-h-touch items-center gap-s1 rounded-md2 border border-edge px-card py-row text-label font-semibold text-link hover:bg-raised cursor-pointer"
            >
              <XCircle size={12} aria-hidden /> Clear filters and view
            </button>
          }
        />
      )}

      {emptyAccount && !zeroMatch && rows.length === 0 && (
        <EmptyState
          icon={ClipboardList}
          title={tab === 'open' ? 'Nothing working right now' : 'No orders here yet'}
          description="Place a trade from the Trade page and it will show up here the moment it is registered."
        />
      )}

      {!error && (loading || rows.length > 0) && (
        <div className="rounded-lg2 overflow-x-auto border border-hairline">
          <table className="w-full text-body" style={{ borderCollapse: 'collapse' }}>
            <caption className="sr-only">Orders in the current scope</caption>
            <thead>
              <tr className="text-label uppercase tracking-wide text-muted">
                {columns.map(c => (
                  <th key={c} scope="col" className="text-left px-card py-row font-semibold border-b border-edge bg-raised">
                    {COLUMN_LABEL[c as CanonicalColumn] ?? c}
                  </th>
                ))}
                <th scope="col" className="text-left px-card py-row font-semibold border-b border-edge bg-raised">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody style={{ fontVariantNumeric: 'tabular-nums' }}>
              {loading
                ? Array.from({ length: 6 }).map((_, i) => (
                    <tr key={i} className="bg-surface">
                      {Array.from({ length: columns.length + 1 }).map((_, j) => (
                        <td key={j} role="presentation" aria-hidden="true" className="px-card py-row border-b border-hairline">
                          <div className="h-s3 rounded animate-pulse bg-raised" />
                        </td>
                      ))}
                    </tr>
                  ))
                : rows.map((r, i) => {
                    const id = r.id ?? r.order_id ?? String(i);
                    const open = (r.status || '').toLowerCase() === 'open';
                    return (
                      <tr key={id} data-testid="order-row" className="bg-surface hover:bg-raised">
                        {columns.map(c => renderCell(c, r, i))}
                        <td className="px-card py-row text-right border-b border-hairline whitespace-nowrap">
                          {/* An order could be cancelled and amended through
                              /orders/{order_id} but not READ: the path had DELETE and
                              PATCH and no GET, and the row had no destination. */}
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
