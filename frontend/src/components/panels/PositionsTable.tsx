/**
 * components/panels/PositionsTable.tsx
 * Sortable/filterable positions table with per-row close and reviewed close-displayed actions.
 *
 * Wires to:
 *   GET  /api/trading/positions        (via usePositions TanStack Query hook)
 *   DELETE /api/trading/positions/{id} (close single)
 * Batch close uses the single-position endpoint for each reviewed ID. The account-wide
 * DELETE /positions belongs to the separate page action, never to a filtered table.
 *
 * Uses an inline confirmation dialog instead of window.confirm so the UI
 * remains non-blocking and works correctly in sandboxed iframes.
 */

import { Link } from 'react-router-dom';
import React, { useState, useCallback, useMemo, useEffect, useRef, useId } from 'react';
import { usePersistedDraft } from '../../lib/continuity';
import { useQueryClient } from '@tanstack/react-query';
import { useStore, selectFeedLive } from '../../store';
import { tradingApi } from '../../hooks/useApi';
import { Panel } from '../ui/Panel';
import { PanelSkeleton } from '../ui/Skeleton';
import { withPanelGuard } from '../ui/withPanelGuard';
import { fmtPrice, fmtPnl, fmtDateTime, cn, positionSide, describeCloseAll, describeSubmitFailure } from '../../lib/utils';
import type { Position } from '../../types';
import { AlertTriangle, ArrowUpDown, ChevronDown, ChevronUp, Hourglass, Inbox, Search } from 'lucide-react';
import { EmptyState } from '../EmptyState';
import { filterPositions, finiteNumber, measuredTotal, positionBatchUnchanged, sortPositions, type SortKey, type PositionSideFilter, type PositionStateFilter } from '../../lib/positions';

interface PositionsView {
  stateFilter: PositionStateFilter;
  sideFilter: PositionSideFilter;
  search: string;
  sort: { key: SortKey; dir: 1 | -1 };
}
const DEFAULT_POSITIONS_VIEW: PositionsView = { stateFilter: 'all', sideFilter: 'all', search: '', sort: { key: 'pnl', dir: 1 } };

// ── Inline confirmation dialog ────────────────────────────────────────────────

function ConfirmDialog({
  message,
  onConfirm,
  onCancel,
}: {
  message: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => cancel.current?.focus(), []);
  return (
    <div role="group" aria-label="Confirm closing displayed positions"
      onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); onCancel(); } }}
      className="mx-4 mt-3 px-s4 py-2.5 rounded bg-[var(--raised)] border border-[var(--loss)] flex flex-col items-start justify-between gap-3 sm:flex-row sm:items-center">
      <span className="text-[12px] text-[var(--text-dim)]">{message}</span>
      <div className="flex gap-2 shrink-0">
        <button
          ref={cancel}
          type="button"
          onClick={onCancel}
          className="min-h-touch px-2.5 py-1 rounded text-[11px] font-semibold border border-[var(--border-strong)] text-[var(--text-dim)] hover:text-[var(--text-strong)] transition-colors"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          className="min-h-touch px-2.5 py-1 rounded text-[11px] font-semibold bg-[var(--raised)] border border-[var(--bear)]/40 text-[var(--bear)] hover:bg-[var(--raised)] transition-colors"
        >
          Confirm
        </button>
      </div>
    </div>
  );
}

// ── P&L badge ─────────────────────────────────────────────────────────────────

function PnlBadge({ value }: { value: number }) {
  if (finiteNumber(value) === null) return <span className="text-[var(--text-dim)]" title="Unrealised P&L not reported">—</span>;
  const positive = value >= 0;
  return (
    <span
      className={cn(
        'inline-block px-1.5 py-0.5 rounded text-[11px] font-semibold tabular-nums',
        positive
          ? 'bg-[var(--raised)] text-[var(--bull)]'
          : 'bg-[var(--raised)] text-[var(--bear)]',
      )}
    >
      {fmtPnl(value)}
    </span>
  );
}

// ── Side badge ────────────────────────────────────────────────────────────────

function SideBadge({ side }: { side: 'long' | 'short' | null }) {
  if (side === null) {
    // Not reported by the API. Defaulting to Short would state the opposite of
    // the truth half the time (audit #37).
    return (
      <span className="inline-block px-1.5 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider bg-[var(--raised)] text-[var(--text-dim)]">
        —
      </span>
    );
  }
  const isLong = side === 'long';
  return (
    <span
      className={cn(
        'inline-block px-1.5 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider',
        isLong
          ? 'bg-[var(--raised)] text-[var(--bull)]'
          : 'bg-[var(--raised)] text-[var(--bear)]',
      )}
    >
      {isLong ? '▲ Long' : '▼ Short'}
    </span>
  );
}

// ── Close button ──────────────────────────────────────────────────────────────

function CloseBtn({
  label,
  onClick,
  loading,
  danger = false,
  disabled = false,
  buttonRef,
}: {
  label: string;
  onClick: () => void;
  loading: boolean;
  danger?: boolean;
  disabled?: boolean;
  buttonRef?: React.Ref<HTMLButtonElement>;
}) {
  return (
    <button
      type="button"
      ref={buttonRef}
      onClick={onClick}
      disabled={loading || disabled}
      className={cn(
        'min-h-touch px-2.5 py-1 rounded text-[11px] font-semibold border transition-colors motion-reduce:transition-none',
        'disabled:opacity-40 disabled:cursor-not-allowed',
        danger
          ? 'border-[var(--bear)]/40 text-[var(--bear)] hover:bg-[var(--raised)]'
          : 'border-[var(--border-strong)] text-[var(--text-dim)] hover:text-[var(--text-strong)] hover:border-[var(--text-muted)]',
      )}
    >
      {loading ? 'Closing…' : label}
    </button>
  );
}

// ── Empty state ───────────────────────────────────────────────────────────────

/**
 * Empty state for the positions table.
 *
 * Three outcomes, deliberately distinct (audit S9-03):
 *
 *   - `positionsKnown === false` — the feed is stale or the socket is down, so
 *     an empty list means "we don't know", NOT "you are flat". This panel is
 *     what a trader checks before deciding whether to intervene, and rendering
 *     an unknown state as a confident zero is the one false negative here that
 *     can cost money.
 *   - `brokerReady === false` — broker still starting up.
 *   - otherwise — genuinely flat.
 */
function EmptyPositions({ brokerReady, positionsKnown = true, filteredOut, onReset, symbol }: {
  brokerReady?: boolean; positionsKnown?: boolean; filteredOut?: boolean; onReset: () => void; symbol?: string;
}) {
  const routes = !positionsKnown || brokerReady === false
    ? [{ href: '/system-status', label: 'System status' }, { href: '/settings', label: 'Connection settings' }]
    : [{ href: '/journal', label: 'Trade journal' }, { href: '/signals', label: 'Browse signals' }];
  return <EmptyState compact
    icon={!positionsKnown ? AlertTriangle : brokerReady === false ? Hourglass : Inbox}
    title={!positionsKnown ? "Can't confirm positions" : brokerReady === false ? 'Broker initialising' : filteredOut ? 'No matching positions' : 'No open positions'}
    description={!positionsKnown
      ? 'The live feed is not up to date, so this list may be incomplete. Check your broker directly before acting.'
      : brokerReady === false
        ? 'The paper trading engine is starting up. Positions will appear here once ready.'
        : filteredOut
          ? 'The filters hide every position in this view. Your account has not been flattened.'
          : symbol
            ? `The received ${symbol} snapshot is empty. Other instruments may still be open in All Positions below.`
            : 'Filled orders appear here. Review your trade journal or browse signals for the next setup.'}
    action={filteredOut && positionsKnown && brokerReady !== false ? (
      <button type="button" onClick={onReset} className="min-h-touch rounded border border-[var(--border-strong)] px-4 text-[var(--text)] focus-visible:ring-2 focus-visible:ring-[var(--accent)]">Clear filters</button>
    ) : <div className="flex flex-wrap justify-center gap-2">
      {routes.map((link) => <a key={link.href} href={link.href}
        className="inline-flex min-h-touch items-center rounded border border-[var(--border-strong)] px-3 text-[var(--text-dim)] hover:text-[var(--link)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">{link.label}</a>)}
    </div>}
  />;
}

const COLUMNS: readonly { key: SortKey | null; label: string; numeric?: boolean }[] = [
  { key: 'symbol', label: 'Symbol' }, { key: 'side', label: 'Side' },
  { key: 'size', label: 'Size', numeric: true }, { key: 'entry', label: 'Entry', numeric: true },
  { key: 'mark', label: 'Current', numeric: true }, { key: 'sl', label: 'SL', numeric: true },
  { key: 'tp', label: 'TP', numeric: true }, { key: 'pnl', label: 'P&L', numeric: true },
  { key: 'opened', label: 'Opened' }, { key: null, label: 'Actions' },
];

// ── Main component ────────────────────────────────────────────────────────────

interface PositionsTableProps {
  /** If provided, only show positions for this symbol */
  symbol?: string;
  /** Called after a position is successfully closed */
  onClosed?: (id: string) => void;
}

function PositionsTableInner({ symbol, onClosed }: PositionsTableProps) {
  const positions    = useStore((s) => s.positions);
  const removePos    = useStore((s) => s.removePosition);
  const setPositions = useStore((s) => s.setPositions);
  const account      = useStore((s) => s.account);
  // An empty positions list only means "flat" when the feed is actually
  // delivering. Stale or disconnected, it means "unknown" — see S9-03.
  // The expression used to live here inline; it is now `selectFeedLive`, shared
  // with the other surfaces that ask the same question (F1-02).
  const positionsKnown = useStore(selectFeedLive);
  const qc           = useQueryClient();

  // Broker is considered ready once we have account data with a balance.
  // null = unknown (still loading), true/false = known state.
  const brokerReady: boolean | undefined =
    account != null ? (account.balance != null && account.balance >= 0) : undefined;

  const [closingId, setClosingId]       = useState<string | null>(null);
  const [partialClosingId, setPartialClosingId] = useState<string | null>(null);
  const [closingAll, setClosingAll]     = useState(false);
  const [error, setError]               = useState<string | null>(null);
  const [closeSnapshot, setCloseSnapshot] = useState<Position[] | null>(null);
  // The view (filters, search, sort) is kept per user across navigation and
  // reload (standard §S2). It is a view only: no selection or close action is
  // ever restored, and the rows themselves are always read live.
  const view = usePersistedDraft<PositionsView>('positions-view', DEFAULT_POSITIONS_VIEW);
  const [stateFilter, setStateFilter] = useState<PositionStateFilter>(view.value.stateFilter);
  const [sideFilter, setSideFilter] = useState<PositionSideFilter>(view.value.sideFilter);
  const [search, setSearch] = useState(view.value.search);
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>(view.value.sort);
  const { save: saveView } = view;
  useEffect(() => {
    saveView({ stateFilter, sideFilter, search, sort });
  }, [stateFilter, sideFilter, search, sort, saveView]);
  const closeButton = useRef<HTMLButtonElement>(null);
  const controlId = useId();
  // A different view requires a new review. Arrival of a new position does not
  // expand an existing reviewed batch: only the captured IDs are ever sent.
  useEffect(() => setCloseSnapshot(null), [symbol, stateFilter, sideFilter, search]);
  const resetFilters = () => { setStateFilter('all'); setSideFilter('all'); setSearch(''); };
  const busy = closingAll || closingId !== null || partialClosingId !== null;

  // Scope before filtering, so “1 of 3” never uses another instrument's book
  // as its denominator. Every operation is on a copy; the store remains authoritative.
  const scoped = useMemo(() => filterPositions(positions, { symbol }), [positions, symbol]);
  const filtered = useMemo(() => sortPositions(
    filterPositions(scoped, { search, state: stateFilter, side: sideFilter }), sort.key, sort.dir,
  ), [scoped, search, stateFilter, sideFilter, sort]);
  const totalPnl = measuredTotal(filtered.map((p) => p.unrealized_pnl));

  const invalidate = useCallback(() => {
    qc.invalidateQueries({ queryKey: ['positions'] });
    qc.invalidateQueries({ queryKey: ['account'] });
    qc.invalidateQueries({ queryKey: ['trades'] });
    qc.invalidateQueries({ queryKey: ['recent-trades-tab'] });
    qc.invalidateQueries({ queryKey: ['performance'] });
  }, [qc]);

  const handleClose = useCallback(async (id: string) => {
    setClosingId(id);
    setError(null);
    try {
      await tradingApi.closePosition(id);
      removePos(id);
      onClosed?.(id);
      invalidate();
    } catch (e: unknown) {
      // F2-01: "Close failed" after a 30s timeout is a claim we cannot make —
      // the close may have gone through. Refetch rather than leave the row
      // showing an exposure that may no longer exist.
      const outcome = describeSubmitFailure(e, 'close');
      setError(outcome.message);
      if (!outcome.outcomeKnown) invalidate();
    } finally {
      setClosingId(null);
    }
  }, [removePos, onClosed, invalidate]);

  const handlePartialClose = useCallback(async (pos: Position) => {
    const quantity = Number(pos.size) / 2;
    if (!Number.isFinite(quantity) || quantity <= 0) {
      setError('Cannot partially close a position with an invalid size.');
      return;
    }
    setPartialClosingId(pos.id);
    setError(null);
    try {
      await tradingApi.partialClosePosition(pos.id, quantity);
      // Partial close keeps the position open. Refresh from the authoritative
      // account instead of subtracting locally: fill rounding, commission and
      // a bracket-triggered close can all change the actual remainder.
      const refreshed = await tradingApi.positions();
      if (!Array.isArray(refreshed.data)) throw new Error("The position refresh did not return a list. Reconcile before retrying.");
      setPositions(refreshed.data);
      invalidate();
    } catch (e: unknown) {
      const outcome = describeSubmitFailure(e, 'partial close');
      setError(outcome.message);
      if (!outcome.outcomeKnown) {
        try {
          const refreshed = await tradingApi.positions();
          if (Array.isArray(refreshed.data)) setPositions(refreshed.data);
        } catch {
          // Keep the existing row and the uncertainty message. A failed
          // recovery read is not evidence that the close did or did not occur.
        }
        invalidate();
      }
    } finally {
      setPartialClosingId(null);
    }
  }, [setPositions, invalidate]);

  const handleCloseDisplayed = async () => {
    const reviewed = closeSnapshot;
    setCloseSnapshot(null);
    if (busy || !reviewed) return;
    const current = useStore.getState();
    if (!selectFeedLive(current)) {
      setError("Can't confirm the current positions — the live feed is not up to date. Reconcile before closing a batch.");
      return;
    }
    if (!positionBatchUnchanged(reviewed, current.positions)) {
      setError('Positions changed while you reviewed them. Review the current list before closing.');
      return;
    }
    setClosingAll(true);
    setError(null);
    let closed = 0;
    try {
      for (const pos of reviewed) {
        const beforeSend = useStore.getState();
        if (!selectFeedLive(beforeSend) || !positionBatchUnchanged([pos], beforeSend.positions)) {
          setError(`Closed ${closed} of ${reviewed.length} displayed positions. The book changed or cannot be confirmed before the next close. No request was sent for the remaining positions; review them again.`);
          break;
        }
        // Never the account-wide endpoint: filters and a review are a finite
        // ID set, not permission to liquidate unseen or newly arrived positions.
        await tradingApi.closePosition(pos.id);
        removePos(pos.id);
        onClosed?.(pos.id);
        closed += 1;
      }
    } catch (e: unknown) {
      const outcome = describeSubmitFailure(e, 'close');
      setError(`Closed ${closed} of ${reviewed.length} displayed positions. ${outcome.message} Remaining positions were not retried.`);
      // Stop on the first refusal or uncertain outcome. Never clear the list or
      // automatically retry a close that the venue may already have executed.
    } finally {
      invalidate();
      setClosingAll(false);
    }
  };

  const headerRight = filtered.length > 0 ? (
    <div data-testid="visible-positions-pnl" className="flex flex-wrap items-baseline justify-end gap-x-2 text-[11px] tabular-nums">
      <span className="text-[var(--text-dim)]">Visible P&L</span>
      <strong className={totalPnl.sum === null ? 'text-[var(--text-dim)]' : totalPnl.sum >= 0 ? 'text-[var(--gain)]' : 'text-[var(--loss)]'}>{fmtPnl(totalPnl.sum)}</strong>
      {!totalPnl.complete && <span className="text-[var(--text-dim)]">partial · {totalPnl.measured} of {totalPnl.total} measured</span>}
    </div>
  ) : undefined;

  return (
    <section data-testid="positions-blotter" data-scope={symbol ?? 'all'}
      data-state={!positionsKnown ? 'stale' : filtered.length > 0 ? 'ready' : scoped.length > 0 ? 'no-matches' : 'empty'}
      aria-label={`${symbol ?? 'All instruments'} positions`} className="min-w-0">
    <Panel title={`Open Positions${filtered.length > 0 ? ` (${filtered.length})` : ''}`} headerRight={headerRight} noPad>
      <div className="flex flex-wrap items-end gap-x-3 gap-y-2 border-b border-[var(--border)] bg-[var(--sunken)] px-4 py-3">
        <label htmlFor={`${controlId}-search`} className="flex min-w-0 flex-1 flex-col gap-1 text-[11px] text-[var(--text-dim)]">
          <span id={`${controlId}-search-label`}>Filter instrument</span>
          <span className="relative min-w-[130px]">
            <Search size={13} aria-hidden className="pointer-events-none absolute left-2.5 top-3.5" />
            <input id={`${controlId}-search`} aria-labelledby={`${controlId}-search-label`} type="search" value={search} placeholder={symbol ?? 'Symbol, e.g. XAU/USD'}
              onChange={(e) => setSearch(e.target.value)}
              className="min-h-touch w-full rounded border border-[var(--border-strong)] bg-[var(--surface)] pl-8 pr-2 text-[12px] text-[var(--text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]" />
          </span>
        </label>
        <label htmlFor={`${controlId}-state`} className="flex flex-col gap-1 text-[11px] text-[var(--text-dim)]">
          Position state
          <select id={`${controlId}-state`} value={stateFilter} onChange={(e) => setStateFilter(e.target.value as PositionStateFilter)}
            className="min-h-touch rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px] text-[var(--text)] focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
            <option value="all">All open</option><option value="gaining">Gaining</option><option value="losing">Losing</option>
            <option value="flat">Flat P&L</option><option value="no-stop">No reported stop</option><option value="unmeasured">P&L unmeasured</option>
          </select>
        </label>
        <label htmlFor={`${controlId}-side`} className="flex flex-col gap-1 text-[11px] text-[var(--text-dim)]">
          Position side
          <select id={`${controlId}-side`} value={sideFilter} onChange={(e) => setSideFilter(e.target.value as PositionSideFilter)}
            className="min-h-touch rounded border border-[var(--border-strong)] bg-[var(--surface)] px-2 text-[12px] text-[var(--text)] focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
            <option value="all">Both sides</option><option value="long">Long / buy</option><option value="short">Short / sell</option><option value="unknown">Not reported</option>
          </select>
        </label>
        {filtered.length > 0 && <CloseBtn label={`Close displayed (${filtered.length})`} buttonRef={closeButton}
          onClick={() => { setError(null); setCloseSnapshot(filtered.map((p) => ({ ...p }))); }} loading={closingAll} disabled={busy || !positionsKnown} danger />}
        <span role="status" aria-live="polite" className="basis-full text-[11px] text-[var(--text-dim)]">
          Showing {filtered.length} of {scoped.length} positions{symbol ? ` · ${symbol}` : ' · all instruments'}
          {!positionsKnown ? ' · last received, not a confirmed live book' : ' · filters change this view only'}
        </span>
      </div>
      {closeSnapshot && <ConfirmDialog message={describeCloseAll(closeSnapshot)} onConfirm={() => void handleCloseDisplayed()}
        onCancel={() => { setCloseSnapshot(null); closeButton.current?.focus(); }} />}
      {error && <div role="alert" className="mx-4 mt-3 rounded border border-[var(--loss)] px-4 py-3 text-[12px] text-[var(--loss)]">{error}</div>}
      {!positionsKnown && filtered.length > 0 && <div role="alert" className="mx-4 mt-3 rounded border border-[var(--border-strong)] px-4 py-3 text-[12px] text-[var(--warn)]">
        Last received positions — the live feed is not up to date. Check the broker directly before acting. Batch close is unavailable until the book can be confirmed.
      </div>}
      {filtered.length === 0 ? <EmptyPositions brokerReady={brokerReady} positionsKnown={positionsKnown} filteredOut={scoped.length > 0} onReset={resetFilters} symbol={symbol} /> : (
        <div className="overflow-x-auto">
          <table className="w-full text-[12px]" aria-label={`Open positions — ${symbol ?? 'all instruments'}`}>
            <caption className="sr-only">Sort the columns or filter this view. Close displayed affects only the reviewed positions.</caption>
            <thead><tr className="border-b border-[var(--border-strong)] bg-[var(--raised)]">
              {COLUMNS.map((col) => {
                const active = col.key !== null && sort.key === col.key;
                const Glyph = active ? sort.dir === 1 ? ChevronUp : ChevronDown : ArrowUpDown;
                return <th key={col.label} scope="col" aria-label={col.label} aria-sort={active ? sort.dir === 1 ? 'ascending' : 'descending' : undefined}
                  className={cn("whitespace-nowrap px-3 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-dim)]", col.numeric ? "text-right" : "text-left")}>
                  {col.key === null ? col.label : <button type="button"
                    onClick={() => { const key = col.key; if (key !== null) setSort((cur) => ({ key, dir: cur.key === key ? cur.dir === 1 ? -1 : 1 : key === 'symbol' || key === 'side' ? 1 : -1 })); }}
                    title={`Sort by ${col.label}`} className="inline-flex min-h-touch items-center gap-1 rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]">
                    {col.label}<Glyph size={11} aria-hidden className={active ? 'text-[var(--link)]' : 'opacity-50'} />
                  </button>}
                </th>;
              })}
            </tr></thead>
            <tbody>{filtered.map((pos) => <PositionRow key={pos.id} pos={pos} closing={closingId === pos.id}
              partialClosing={partialClosingId === pos.id} busy={busy}
              onPartialClose={() => handlePartialClose(pos)} onClose={() => handleClose(pos.id)} />)}</tbody>
          </table>
        </div>
      )}
    </Panel>
    </section>
  );
}

// ── Position row ──────────────────────────────────────────────────────────────

function PositionRow({
  pos,
  closing,
  partialClosing,
  busy,
  onPartialClose,
  onClose,
}: {
  pos: Position;
  closing: boolean;
  partialClosing: boolean;
  busy: boolean;
  onPartialClose: () => void;
  onClose: () => void;
}) {
  // F5-02: `pos.side === 'long' ? 1 : -1` decided the sign of this number, and
  // the API reports direction as `side` or `direction`, in either case, with
  // 'buy'/'sell' as well as 'long'/'short'. A profitable long arriving as
  // side:'buy' rendered as a −10% loss — beside a badge that read LONG, because
  // that one line below already called `positionSide`. An unreported side fell
  // to −1, i.e. defaulted to short, which is exactly what the helper's docstring
  // forbids. Null now means unknown and shows no signed percentage at all.
  const side = positionSide(pos);
  const pnlPct =
    Number.isFinite(pos.entry_price) && pos.entry_price > 0 && Number.isFinite(pos.current_price) && side !== null
      ? ((pos.current_price - pos.entry_price) / pos.entry_price) * 100 *
        (side === 'long' ? 1 : -1)
      : null;

  return (
    <tr className="border-b border-[var(--border)] hover:bg-[var(--surface-hover)] transition-colors motion-reduce:transition-none">
      <td className="px-3 py-2.5 font-semibold text-[var(--text-strong)] whitespace-nowrap">
        {pos.symbol}
      </td>
      <td className="px-3 py-2.5">
        <SideBadge side={positionSide(pos)} />
      </td>
      <td className="px-3 py-2.5 text-right tabular-nums text-[var(--text-dim)]">
        {finiteNumber(pos.size) ?? '—'}
      </td>
      <td className="px-3 py-2.5 text-right tabular-nums text-[var(--text-dim)]">
        {fmtPrice(pos.entry_price)}
      </td>
      <td className="px-3 py-2.5 text-right tabular-nums text-[var(--text-strong)] font-medium">
        {fmtPrice(pos.current_price)}
      </td>
      <td className="px-3 py-2.5 text-right tabular-nums text-[var(--text-muted)]">
        {finiteNumber(pos.stop_loss) !== null && Number(pos.stop_loss) > 0 ? fmtPrice(pos.stop_loss) : '—'}
      </td>
      <td className="px-3 py-2.5 text-right tabular-nums text-[var(--text-muted)]">
        {finiteNumber(pos.take_profit) !== null && Number(pos.take_profit) > 0 ? fmtPrice(pos.take_profit) : '—'}
      </td>
      <td className="px-3 py-2.5">
        <div className="flex flex-col items-end gap-0.5">
          <PnlBadge value={pos.unrealized_pnl} />
          {pnlPct === null ? (
            // Direction not reported: the percentage cannot be signed, and a
            // guessed sign is worse than no number (F5-02).
            <span className="text-[10px] tabular-nums text-[var(--text-muted)]" title="Direction not reported">
              —
            </span>
          ) : (
            <span className={cn(
              'text-[10px] tabular-nums',
              pnlPct >= 0 ? 'text-[var(--bull)]' : 'text-[var(--bear)]',
            )}>
              {pnlPct >= 0 ? '+' : ''}{pnlPct.toFixed(2)}%
            </span>
          )}
        </div>
      </td>
      <td className="px-3 py-2.5 text-[var(--text-muted)] whitespace-nowrap">
        {fmtDateTime(pos.opened_at)}
      </td>
      <td className="px-3 py-2.5">
        <div className="flex items-center gap-1.5">
          <Link
            to={`/positions/${encodeURIComponent(pos.id)}`}
            aria-label={`Inspect position ${pos.symbol} ${pos.id}`}
            className="inline-flex min-h-touch items-center rounded border border-[var(--border-strong)] px-s2 py-s1 text-label font-semibold text-[var(--link)] hover:border-[var(--focus)] hover:text-[var(--focus)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus)]"
          >
            Inspect
          </Link>
          <CloseBtn
            label="Close 50%"
            onClick={onPartialClose}
            loading={partialClosing}
            disabled={busy}
          />
          <CloseBtn
            label="Close"
            onClick={onClose}
            loading={closing}
            disabled={busy}
            danger
          />
        </div>
      </td>
    </tr>
  );
}

// ── Loading skeleton ──────────────────────────────────────────────────────────

export function PositionsTableSkeleton() {
  return <PanelSkeleton rows={4} />;
}

// ── Exports ───────────────────────────────────────────────────────────────────

export { PositionsTableInner as PositionsTable };
export const PositionsTableGuarded = withPanelGuard(PositionsTableInner, 'Positions', 4);
export default PositionsTableInner;
