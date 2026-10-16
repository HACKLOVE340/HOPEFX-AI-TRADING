/**
 * Futures & Markets — the measured price board and the real settlement queue.
 *
 * Sources: /trading/prices (bid/ask/last/spread/age per symbol) and
 * /trading/orders. Futures and options chains are named as NOT CONNECTED with
 * the reason, because this deployment has no contract data for them.
 *
 * A price row now opens the instrument: the full measured quote — precision,
 * spread, tick age, and the plain-words difference between what the venue says
 * and what this screen printed — plus a real jump into the console with that
 * instrument selected. The audit's complaint was exactly this: price rows that
 * do not open the instrument.
 */
import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ExternalLink } from 'lucide-react';
import { tradingApi } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import {
  DetailPanel, DetailRow, StatusBadge, MiniSelect, panel, label, tone, fmt, priceDigits, ageLabel, ageSeconds, useSelection,
} from '../console';
import type { PriceRow } from '../console';
import type { SymbolSpec } from '../../../hooks/useApi';
import type { useAICommandCenter } from '../../../hooks/useAICommandCenter';

// ── Futures & Markets: the real measured price board ────────────────────────

type BoardRow = { symbol: string; category: string; spread: number | null } & PriceRow;

const MarketsWorkspace: React.FC<{
  market: ReturnType<typeof useAICommandCenter>['sources']['prices'];
  symbols: ReturnType<typeof useAICommandCenter>['sources']['symbols'];
  now: number;
}> = ({ market, symbols, now }) => {
  const navigate = useNavigate();
  const quote = useSelection<BoardRow>();
  const order = useSelection<Record<string, unknown>>();
  const [marketFilter, setMarketFilter] = useState('All markets');
  const [sortMode, setSortMode] = useState('Symbol A→Z');
  const priceMap: Record<string, PriceRow> = market.data ?? {};
  const specs = Array.isArray(symbols.data) ? symbols.data : [];
  const categoryOf = (symbol: string): string => specs.find((spec) => spec.symbol === symbol)?.category ?? 'other';

  const ordersQuery = useQuery<{ orders?: Array<Record<string, unknown>>; count?: number; total?: number }>({
    queryKey: ['intelligence', 'open-orders'],
    queryFn: async () => (await tradingApi.orders({ status: 'open', limit: 10 })).data,
    refetchInterval: 20_000,
    retry: 1,
  });
  const openOrders = Array.isArray(ordersQuery.data?.orders) ? ordersQuery.data!.orders! : Array.isArray(ordersQuery.data) ? (ordersQuery.data as unknown as Array<Record<string, unknown>>) : [];

  const filters = ['All markets', ...Array.from(new Set(specs.map((spec) => spec.category || 'other'))).sort()];
  const rows: BoardRow[] = Object.entries(priceMap)
    .filter(([symbol]) => marketFilter === 'All markets' || categoryOf(symbol) === marketFilter)
    .map(([symbol, row]) => ({ symbol, category: categoryOf(symbol), ...row, spread: typeof row.ask === 'number' && typeof row.bid === 'number' ? row.ask - row.bid : null }))
    .sort((a, b) => sortMode === 'Widest spread' ? (b.spread ?? 0) - (a.spread ?? 0)
      : sortMode === 'Stalest tick' ? (a.timestamp ?? 0) - (b.timestamp ?? 0)
      : a.symbol.localeCompare(b.symbol));
  const newestTick = rows.reduce((newest, row) => Math.max(newest, row.timestamp ?? 0), 0);

  return <div style={{ display: 'grid', gridTemplateColumns: '1.3fr .7fr', gap: 12 }}>
    <section style={{ ...panel, padding: 10, gridColumn: '1 / -1', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
      <StatusBadge status={market.status === 'ready' ? 'green' : market.status === 'loading' ? 'blue' : 'amber'}>MARKET SOURCE: {market.status.toUpperCase()}</StatusBadge>
      <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)'}}>{market.status === 'ready' ? `${rows.length} symbols measured · snapshot ${ageLabel(newestTick || undefined, now)}` : market.status === 'loading' ? 'Waiting for authoritative market data' : 'Market values unavailable; no fallback data is shown'}</span>
      <span style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
        <MiniSelect label="Market" value={marketFilter} options={filters.length > 1 ? filters : ['All markets']} onChange={setMarketFilter} disabled={market.status !== 'ready'} />
        <MiniSelect label="Sort" value={sortMode} options={['Symbol A→Z', 'Widest spread', 'Stalest tick']} onChange={setSortMode} disabled={market.status !== 'ready'} />
      </span>
    </section>
    <section style={{ ...panel, padding: 14 }}>
      <div style={label}>Measured prices</div>
      <h2 style={{ margin: '4px 0 10px', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>Live board — {market.status === 'ready' ? `${rows.length} symbols` : `source ${market.status}`}</h2>
      {market.status === 'ready' && rows.length ? <div style={{ maxHeight: 420, overflowY: 'auto' }}>
        {rows.map((row) => {
          const digits = priceDigits(row.last ?? 0);
          const tickAge = ageSeconds(row.timestamp, now);
          const isOpen = quote.selected?.symbol === row.symbol;
          return <div key={row.symbol} style={{ borderBottom: '1px solid var(--border)' }}>
            <DetailRow onClick={() => quote.select(isOpen ? null : row)} open={isOpen} hint={`Open the ${row.symbol} quote`}>
              <span style={{ display: 'grid', gridTemplateColumns: '1.1fr .6fr .75fr .75fr .75fr .9fr', gap: 10, alignItems: 'center', width: '100%', padding: '9px 0', fontSize: 'var(--fs-label)' }}>
                <span><strong style={{ color: 'var(--text)', display: 'block' }}>{row.symbol}</strong><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{row.category}</span></span>
                <StatusBadge status={tickAge !== null && tickAge < 60 ? 'green' : 'amber'}>{tickAge !== null ? `${tickAge}s` : 'age n/a'}</StatusBadge>
                <span style={{ color: 'var(--text-muted)' }}>bid {fmt(row.bid, digits)}</span>
                <span style={{ color: 'var(--text-muted)' }}>ask {fmt(row.ask, digits)}</span>
                <strong style={tone('blue')}>{fmt(row.last, digits)}</strong>
                <span style={{ color: 'var(--text-muted)' }}>spread {row.spread !== null ? fmt(row.spread, digits) : 'n/a'}</span>
              </span>
            </DetailRow>
            {isOpen && <DetailPanel
              title={`${row.symbol} — measured quote`}
              onClose={() => quote.select(null)}
              facts={[
                ['Instrument', specFor(specs, row.symbol)?.description ?? `${row.symbol} is not in the catalogue this page loaded`],
                ['Contract', contractLine(specFor(specs, row.symbol))],
                ['Category', row.category],
                ['Bid', fmt(row.bid, digits)],
                ['Ask', fmt(row.ask, digits)],
                ['Last', fmt(row.last, digits)],
                ['Spread', row.spread !== null ? `${fmt(row.spread, digits)} (${digits} decimals)` : 'not derivable — bid or ask missing'],
                ['Tick age', tickAge !== null ? `${tickAge}s` : 'the source published no timestamp'],
                ['Printed from', 'GET /api/trading/prices'],
              ]}>
              <p style={{ margin: '0 0 8px' }}>
                Every figure above is what the venue published for this instrument; nothing here is derived from another symbol or
                carried forward from a previous session. Bid and ask are the two sides as measured, last is the most recent traded
                print, and the spread is their difference for the precision shown.
              </p>
              <button type="button" onClick={() => navigate(`/intelligence?symbol=${encodeURIComponent(row.symbol)}`)} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '7px 10px', borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, cursor: 'pointer' }}>
                Open {row.symbol} in the console
              </button>
            </DetailPanel>}
          </div>;
        })}
      </div> : market.status === 'loading' ? <PanelSkeleton rows={6} /> : <EmptyState icon="·" title="Market source unavailable" description="No measured prices to print. Fallback numbers are never substituted." links={[]} />}
      <div style={{ display: 'grid', gap: 8, marginTop: 12 }}>
        {[['Futures chain', 'not connected — no GC contract data on this deployment'], ['Options chain', 'not connected — exercise/assignment data unavailable']].map(([name, reason]) =>
          <div key={name} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, padding: '9px 0', borderTop: '1px solid var(--border)', fontSize: 'var(--fs-label)' }}>
            <span style={{ color: 'var(--text-muted)' }}>{name}<em style={{ display: 'block', fontStyle: 'normal', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{reason}</em></span>
            <StatusBadge status="muted">UNAVAILABLE</StatusBadge>
          </div>)}
      </div>
    </section>
    <section style={{ ...panel, padding: 14 }}>
      <div style={label}>Settlement queue — real open orders</div>
      <h2 style={{ margin: '4px 0 10px', fontSize: 'var(--fs-value)', color: 'var(--text)' }}>Operator review</h2>
      {ordersQuery.isError ? <EmptyState icon="·" title="Order source unavailable" description="The orders endpoint did not answer; no queue is invented." links={[]} />
        : openOrders.length ? openOrders.slice(0, 8).map((row) => {
          const id = String(row.order_id ?? row.id ?? 'order');
          const orderStatus = String(row.status ?? 'unknown');
          const selectedId = order.selected ? String(order.selected.order_id ?? order.selected.id ?? 'order') : null;
          const isOpen = selectedId === id;
          return <div key={id} style={{ borderBottom: '1px solid var(--border)' }}>
            <DetailRow onClick={() => order.select(isOpen ? null : row)} open={isOpen} hint={`Open order ${id.slice(0, 12)}`}>
              <span style={{ display: 'block', padding: '11px 0' }}>
                <span style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-label)' }}>
                  <strong style={{ color: 'var(--text)' }}>{id.slice(0, 12)}</strong>
                  <StatusBadge status={orderStatus === 'open' ? 'amber' : 'blue'}>{orderStatus.toUpperCase()}</StatusBadge>
                </span>
                <span style={{ display: 'block', color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>{String(row.symbol ?? 'symbol n/a')} · {String(row.side ?? 'side n/a')} · measured from /trading/orders</span>
              </span>
            </DetailRow>
            {isOpen && <DetailPanel
              title={`Order ${id.slice(0, 12)}`}
              onClose={() => order.select(null)}
              facts={[
                ['Status', orderStatus],
                ['Symbol', String(row.symbol ?? 'not reported')],
                ['Side', String(row.side ?? 'not reported')],
                ['Quantity', String(row.quantity ?? row.qty ?? 'not reported')],
                ['Order id', id],
                ['Printed from', 'GET /api/trading/orders?status=open'],
              ]}>
              <p style={{ margin: '0 0 8px' }}>
                This is the venue's own record for the order, not this console's copy of an intention. An order that has left this
                queue has either filled or been cancelled — check the blotter for the settled state, which is the only record that
                settles the position.
              </p>
              <Link to="/orders" style={{ color: 'var(--link)' }}>Open the blotter for this order</Link>
            </DetailPanel>}
          </div>;
        })
        : <EmptyState icon="·" title="No open orders" description="The blotter is empty — nothing is awaiting settlement. This is the measured state, not a placeholder." links={[]} />}
      <Link to="/orders" style={{ marginTop: 14, width: '100%', padding: 9, borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 6, textDecoration: 'none' }}>Open the orders blotter<ExternalLink size={12} /></Link>
    </section>
  </div>;
};

/** The instrument's own row in the symbol catalogue, when this page loaded one. */
function specFor(specs: SymbolSpec[], symbol: string): SymbolSpec | undefined {
  return specs.find((candidate) => candidate.symbol === symbol);
}

/** The venue's contract facts for an instrument: the sizes an order is priced in. */
function contractLine(spec: SymbolSpec | undefined): string {
  if (!spec) return 'no contract row — sizing cannot be quoted from this page';
  return `pip ${spec.pip_size} · lot ${spec.lot_size} · min ${spec.min_lot} / max ${spec.max_lot} lots · margin rate ${spec.margin_rate}`;
}

export default MarketsWorkspace;
