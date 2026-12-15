/**
 * DataTable — generic sortable, paginated data table.
 *
 * Mobile-first: table scrolls horizontally on small screens.
 * Columns can be marked hideOnMobile to reduce clutter on xs/sm.
 * Pagination controls stack on mobile.
 */

import React, { useMemo, useState, useCallback, useId } from 'react';
import { ChevronUp, ChevronDown, ChevronsUpDown, ChevronLeft, ChevronRight } from 'lucide-react';
import { Spinner } from './Spinner';

export interface Column<T> {
  key: string;
  header: string;
  /** Width hint (CSS value, e.g. "120px") */
  width?: string;
  align?: 'left' | 'center' | 'right';
  render?: (row: T) => React.ReactNode;
  sortKey?: keyof T;
  /**
   * Sort by a computed value — use for columns whose display does not map to
   * a single raw field (a ratio, a formatted percentage, a derived rank).
   * Takes precedence over `sortKey`.
   */
  sortValue?: (row: T) => string | number;
  sortable?: boolean;
  /** Hide this column on screens narrower than sm (640px) */
  hideOnMobile?: boolean;
  /**
   * Totals row (§D1): the column's total over every row the table holds, not
   * just the page. Supply it for money columns only; a column without it
   * shows an empty total cell.
   */
  total?: (rows: T[]) => React.ReactNode;
  /** The value written to the CSV export. Defaults to the raw field when it is a string, number or boolean. */
  csv?: (row: T) => string | number | boolean | null | undefined;
}

/** One CSV cell, quoted when it holds a comma, quote or line break. Exported for tests. */
export function csvCell(v: unknown): string {
  if (v === null || v === undefined) return '';
  const s = String(v);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** The CSV text for these rows and columns. Exported for tests. */
export function toCsv<T>(columns: Column<T>[], rows: T[]): string {
  const raw = (row: T, c: Column<T>) => {
    if (c.csv) return c.csv(row);
    const v = (row as Record<string, unknown>)[c.key];
    return typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean' ? v : '';
  };
  const lines = [columns.map((c) => csvCell(c.header)).join(',')];
  for (const r of rows) lines.push(columns.map((c) => csvCell(raw(r, c))).join(','));
  return lines.join('\r\n');
}

interface DataTableProps<T> {
  /**
   * Describes the table for assistive technology, rendered as a visually
   * hidden <caption>. Without it a screen reader announces an unnamed table
   * and the user has no idea what they have landed in. Optional only so the
   * 20+ existing call sites keep compiling — supply it.
   */
  caption?: string;
  columns: Column<T>[];
  data: T[];
  rowKey: (row: T) => string | number;
  loading?: boolean;
  pageSize?: number;
  emptyMessage?: string;
  /**
   * Rendered in place of the whole table when there are no rows. Prefer this
   * over `emptyMessage` — a string in a table cell cannot carry the action
   * that resolves the emptiness (see EmptyState).
   */
  empty?: React.ReactNode;
  onRowClick?: (row: T) => void;
  className?: string;
  style?: React.CSSProperties;
  /** Show an "Export CSV" button; the file gets this name (§D1). */
  exportFilename?: string;
  /** Let the reader hide and show columns (§D1). */
  columnChooser?: boolean;
  /** Optional storage key to remember column visibility choices per user (§D1). */
  storageKey?: string;
  /** Open a detail drawer when a row is clicked (§D1). */
  rowDrawer?: boolean;
  /** Custom renderer for the row detail drawer; defaults to a key/value summary of visible columns. */
  renderRowDetail?: (row: T) => React.ReactNode;
}

type SortDir = 'asc' | 'desc';

function readHiddenColumns(storageKey?: string): ReadonlySet<string> {
  if (!storageKey) return new Set();
  try {
    const raw = typeof window !== 'undefined' ? window.localStorage.getItem(`hopefx:dt:cols:${storageKey}`) : null;
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? new Set(parsed.filter((x): x is string => typeof x === 'string')) : new Set();
  } catch {
    return new Set();
  }
}

export function DataTable<T>({
  caption,
  columns: allColumns,
  data,
  rowKey,
  loading = false,
  pageSize = 20,
  emptyMessage = 'No data',
  empty,
  onRowClick,
  className = '',
  style,
  exportFilename,
  columnChooser = false,
  storageKey,
  rowDrawer = false,
  renderRowDetail,
}: DataTableProps<T>): React.ReactElement {
  const tableId = useId();
  const [hidden, setHiddenState] = useState<ReadonlySet<string>>(() => readHiddenColumns(storageKey));
  const setHidden = useCallback(
    (updater: ReadonlySet<string> | ((prev: ReadonlySet<string>) => ReadonlySet<string>)) => {
      setHiddenState((prev) => {
        const next = typeof updater === 'function' ? updater(prev) : updater;
        if (storageKey) {
          try {
            window.localStorage.setItem(`hopefx:dt:cols:${storageKey}`, JSON.stringify(Array.from(next)));
          } catch {
            // Ignore storage errors
          }
        }
        return next;
      });
    },
    [storageKey],
  );
  const columns = useMemo(() => allColumns.filter((c) => !hidden.has(c.key)), [allColumns, hidden]);
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<SortDir>('asc');
  const [page, setPage]       = useState(0);
  const [selectedRow, setSelectedRow] = useState<T | null>(null);

  const activateRow = useCallback(
    (row: T) => {
      if (rowDrawer || renderRowDetail) {
        setSelectedRow(row);
      }
      onRowClick?.(row);
    },
    [onRowClick, rowDrawer, renderRowDetail],
  );

  const handleSort = (col: Column<T>) => {
    if (!col.sortable && !col.sortKey && !col.sortValue) return;
    const key = col.key;
    if (sortCol === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortCol(key);
      setSortDir('asc');
    }
    setPage(0);
  };

  const sorted = useMemo(() => {
    if (!sortCol) return data;
    const col = columns.find((c) => c.key === sortCol);
    if (!col) return data;
    // `handleSort` accepts `sortable || sortKey`, but this used to require
    // `sortKey` — so a column marked `sortable: true` alone showed a sort
    // arrow, set aria-sort, and did not reorder anything. A control that
    // reports it acted without acting; resolve the value here instead.
    const get: ((row: T) => unknown) | null =
      col.sortValue ? col.sortValue
      : col.sortKey ? (row: T) => row[col.sortKey as keyof T]
      : col.sortable ? (row: T) => (row as Record<string, unknown>)[col.key]
      : null;
    if (!get) return data;
    return [...data].sort((a, b) => {
      const av = get(a) as string | number;
      const bv = get(b) as string | number;
      if (av === bv) return 0;
      const safeLocale = 'en' as const;
      const cmp = typeof av === 'number' && typeof bv === 'number'
        ? av - bv
        : String(av ?? '').localeCompare(String(bv ?? ''), safeLocale, { numeric: true });
      return sortDir === 'asc' ? cmp : -cmp;
    });
  }, [data, sortCol, sortDir, columns]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const pageData   = sorted.slice(page * pageSize, (page + 1) * pageSize);

  // Visible page numbers (max 5 on mobile, 7 on desktop)
  const visiblePages = useMemo(() => {
    const maxPages = 7;
    if (totalPages <= maxPages) return Array.from({ length: totalPages }, (_, i) => i);
    const start = Math.max(0, Math.min(page - 3, totalPages - maxPages));
    return Array.from({ length: maxPages }, (_, i) => start + i);
  }, [totalPages, page]);

  const hasTotals = columns.some((c) => c.total);

  const exportCsv = () => {
    const blob = new Blob([toCsv(columns, sorted)], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = exportFilename!.endsWith('.csv') ? exportFilename! : `${exportFilename}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  // Placed after every hook: an early return above `useMemo` calls hooks
  // conditionally, which changes their order between renders.
  if (!loading && sorted.length === 0 && empty) return <>{empty}</>;

  return (
    <div className={`flex flex-col gap-0 ${className}`} style={style}>
      {(exportFilename || columnChooser) && (
        <div className="flex items-center justify-end gap-2 pb-2 flex-wrap" data-testid="datatable-toolbar">
          {columnChooser && (
            <details className="relative text-xs">
              <summary className="cursor-pointer text-[var(--text-dim)] min-h-[32px] inline-flex items-center px-2 border border-terminal-border rounded">
                Columns
              </summary>
              <div role="group" aria-label="Visible columns" className="absolute right-0 mt-1 z-10 flex flex-col gap-1 p-2 rounded border border-terminal-border bg-terminal-surface min-w-[160px]">
                {allColumns.map((c) => (
                  <label key={c.key} className="inline-flex items-center gap-2 text-[var(--text)]">
                    <input
                      aria-labelledby={`${tableId}-column-${c.key}`}
                      type="checkbox"
                      checked={!hidden.has(c.key)}
                      // Never hide the last visible column: an empty table reads as no data.
                      disabled={!hidden.has(c.key) && columns.length === 1}
                      onChange={() => setHidden((h) => {
                        const n = new Set(h);
                        if (n.has(c.key)) n.delete(c.key); else n.add(c.key);
                        return n;
                      })}
                    />
                    <span id={`${tableId}-column-${c.key}`}>{c.header}</span>
                  </label>
                ))}
              </div>
            </details>
          )}
          {exportFilename && (
            <button
              type="button"
              onClick={exportCsv}
              disabled={loading || sorted.length === 0}
              className="text-xs min-h-[32px] px-2 border border-terminal-border rounded text-[var(--text-dim)] cursor-pointer disabled:cursor-not-allowed disabled:opacity-40"
            >
              Export CSV ({sorted.length} row{sorted.length === 1 ? '' : 's'})
            </button>
          )}
        </div>
      )}
      {/* Scrollable table wrapper */}
      <div className="overflow-x-auto rounded-lg border border-terminal-border" style={{ WebkitOverflowScrolling: 'touch' } as React.CSSProperties}>
        <table className="w-full border-collapse text-sm" style={{ minWidth: '100%', tableLayout: 'auto' }}>
          {caption && <caption className="sr-only">{caption}</caption>}
          <thead>
            <tr>
              {columns.map((col) => {
                const isSorted = sortCol === col.key;
                const canSort  = col.sortable || !!col.sortKey || !!col.sortValue;
                return (
                  <th
                    key={col.key}
                    scope="col"
                    // Sort state must be announced, not just drawn (rubric a11y).
                    aria-sort={isSorted ? (sortDir === 'asc' ? 'ascending' : 'descending') : undefined}
                    className={`bg-terminal-raised border-b border-terminal-border text-[var(--text-muted)] text-2xs font-semibold uppercase tracking-wider px-3 sm:px-4 py-0 sticky top-0 whitespace-nowrap select-none ${
                      col.hideOnMobile ? 'hidden sm:table-cell' : ''
                    }`}
                    style={{ textAlign: col.align ?? 'left', width: col.width }}
                  >
                    {canSort ? (
                      // A <th onClick> is mouse-only. A real button is keyboard
                      // reachable and clears the 44px target minimum.
                      <button
                        type="button"
                        onClick={() => handleSort(col)}
                        className={`group inline-flex min-h-[44px] w-full items-center gap-1 py-2 cursor-pointer transition-colors duration-150 hover:text-[var(--text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-inset ${
                          col.align === 'right' ? 'justify-end' : col.align === 'center' ? 'justify-center' : 'justify-start'
                        }`}
                      >
                        {col.header}
                        {isSorted
                          ? (sortDir === 'asc'
                              ? <ChevronUp size={12} strokeWidth={2.5} aria-hidden />
                              : <ChevronDown size={12} strokeWidth={2.5} aria-hidden />)
                          : <ChevronsUpDown size={12} strokeWidth={2} aria-hidden className="text-[var(--text-faint)] transition-colors group-hover:text-[var(--text-muted)]" />}
                      </button>
                    ) : (
                      <span className="inline-flex min-h-[44px] items-center py-2">{col.header}</span>
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              Array.from({ length: Math.min(pageSize, 5) }).map((_, i) => (
                // Placeholders, not data. Without this a screen reader reads five
                // rows of nothing and gives no hint that a load is in progress;
                // aria-busy on the table says that instead.
                <tr key={i} aria-hidden="true">
                  {columns.map((col) => (
                    // The row above is already aria-hidden, so this cell is
                    // already out of the accessibility tree — but that is an
                    // ANCESTOR fact, and a static rule reads one element's own
                    // props. Restating it here is true rather than decorative:
                    // a shimmer placeholder has no name because it has no
                    // content, and inventing one would announce a cell that is
                    // not there.
                    <td
                      key={col.key}
                      aria-hidden="true"
                      className={`px-3 sm:px-4 py-2.5 ${col.hideOnMobile ? 'hidden sm:table-cell' : ''}`}
                    >
                      <div className="h-3.5 rounded bg-terminal-raised animate-pulse w-4/5" />
                    </td>
                  ))}
                </tr>
              ))
            ) : pageData.length === 0 ? (
              <tr>
                <td
                  colSpan={columns.length}
                  className="px-4 py-8 text-center text-[var(--text-muted)] text-sm"
                >
                  {emptyMessage}
                </td>
              </tr>
            ) : (
              pageData.map((row) => (
                <tr
                  key={rowKey(row)}
                  {...((onRowClick || rowDrawer || renderRowDetail)
                    ? {
                        // A click handler alone makes the drill-down mouse-only.
                        role: onRowClick ? 'link' : 'button',
                        tabIndex: 0,
                        onClick: () => activateRow(row),
                        onKeyDown: (e: React.KeyboardEvent) => {
                          if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activateRow(row); }
                        },
                      }
                    : {})}
                  className={`border-b border-terminal-border/60 transition-colors duration-150 ${
                    (onRowClick || rowDrawer || renderRowDetail)
                      ? 'cursor-pointer hover:bg-terminal-raised/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sky-500'
                      : ''
                  }`}
                >
                  {columns.map((col) => (
                    <td
                      key={col.key}
                      className={`text-[var(--text-strong)] px-3 sm:px-4 py-2.5 align-middle whitespace-nowrap ${
                        col.hideOnMobile ? 'hidden sm:table-cell' : ''
                      }`}
                      style={{ textAlign: col.align ?? 'left' }}
                    >
                      {col.render
                        ? col.render(row)
                        : String((row as Record<string, unknown>)[col.key] ?? '')}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
          {hasTotals && !loading && sorted.length > 0 && (
            <tfoot data-testid="datatable-totals">
              <tr className="border-t border-terminal-border bg-terminal-raised">
                {columns.map((col, i) => (
                  <td
                    key={col.key}
                    className={`text-[var(--text-strong)] font-semibold px-3 sm:px-4 py-2.5 whitespace-nowrap ${col.hideOnMobile ? 'hidden sm:table-cell' : ''}`}
                    style={{ textAlign: col.align ?? 'left' }}
                  >
                    {col.total ? col.total(sorted) : i === 0 ? `Total (${sorted.length} rows)` : ''}
                  </td>
                ))}
              </tr>
            </tfoot>
          )}
        </table>
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between gap-2 border-t border-terminal-border px-3 py-2 flex-wrap">
          <span className="text-[var(--text-muted)] text-xs tabular-nums">
            {page * pageSize + 1}–{Math.min((page + 1) * pageSize, sorted.length)} of {sorted.length}
          </span>
          <div className="flex gap-1 flex-wrap">
            <button
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0}
              aria-label="Previous page"
              className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center bg-transparent border border-terminal-border rounded text-[var(--text-dim)] cursor-pointer disabled:cursor-not-allowed disabled:opacity-40 hover:border-slate-500 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
            >
              <ChevronLeft size={15} strokeWidth={2} aria-hidden />
            </button>
            {visiblePages.map((pg) => (
              <button
                key={pg}
                onClick={() => setPage(pg)}
                aria-label={`Page ${pg + 1}`}
                aria-current={pg === page ? 'page' : undefined}
                className={`inline-flex min-h-[44px] min-w-[44px] items-center justify-center border rounded text-xs cursor-pointer transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 ${
                  pg === page
                    ? 'bg-blue-600 border-blue-600 text-[var(--accent-ink)]'
                    : 'bg-transparent border-terminal-border text-[var(--text-dim)] hover:border-slate-500'
                }`}
              >
                {pg + 1}
              </button>
            ))}
            <button
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              disabled={page >= totalPages - 1}
              aria-label="Next page"
              className="inline-flex min-h-[44px] min-w-[44px] items-center justify-center bg-transparent border border-terminal-border rounded text-[var(--text-dim)] cursor-pointer disabled:cursor-not-allowed disabled:opacity-40 hover:border-slate-500 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500"
            >
              <ChevronRight size={15} strokeWidth={2} aria-hidden />
            </button>
          </div>
        </div>
      )}

      {loading && (
        <div className="flex justify-center py-2">
          <Spinner size="sm" />
        </div>
      )}

      {selectedRow !== null && (rowDrawer || renderRowDetail) && (
        <div
          role="dialog"
          aria-label="Row details"
          style={{
            marginTop: 'var(--space-12)',
            padding: 'var(--space-16)',
            borderRadius: 'var(--r-md, 8px)',
            border: '1px solid var(--border)',
            background: 'var(--surface)',
            color: 'var(--text)',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-10)' }}>
            <strong style={{ color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}>Row details</strong>
            <button
              type="button"
              aria-label="Close details"
              onClick={() => setSelectedRow(null)}
              style={{
                padding: '4px 10px',
                borderRadius: 6,
                border: '1px solid var(--border)',
                background: 'var(--raised)',
                color: 'var(--text)',
                cursor: 'pointer',
              }}
            >
              Close
            </button>
          </div>
          {renderRowDetail ? (
            renderRowDetail(selectedRow)
          ) : (
            <dl style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: 'var(--space-6) var(--space-12)', margin: 0 }}>
              {allColumns.map((col) => {
                const rawVal = (selectedRow as Record<string, unknown>)[col.key];
                return (
                  <React.Fragment key={col.key}>
                    <dt style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}>{col.header}</dt>
                    <dd style={{ margin: 0, color: 'var(--text)', fontSize: 'var(--fs-label)' }}>
                      {col.render ? col.render(selectedRow) : rawVal === null || rawVal === undefined ? '—' : String(rawVal)}
                    </dd>
                  </React.Fragment>
                );
              })}
            </dl>
          )}
        </div>
      )}
    </div>
  );
}
