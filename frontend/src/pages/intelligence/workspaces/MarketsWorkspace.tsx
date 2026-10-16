/**
 * Futures & Markets — the measured price board and the real settlement queue.
 *
 * Sources: /trading/prices (bid/ask/last/spread/age per symbol) and
 * /trading/orders. Futures and options chains are named as NOT CONNECTED with
 * the reason, because this deployment has no contract data for them.
 */
import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ExternalLink } from 'lucide-react';
import { tradingApi } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import {
  StatusBadge, MiniSelect, panel, label, tone, fmt, priceDigits, ageLabel, ageSeconds,
} from '../console';
import type { PriceRow } from '../console';
import type { useAICommandCenter } from '../../../hooks/useAICommandCenter';

// ── Futures & Markets: the real measured price board ────────────────────────


const MarketsWorkspace: React.FC<{
  market: ReturnType<typeof useAICommandCenter>['sources']['prices'];
  symbols: ReturnType<typeof useAICommandCenter>['sources']['symbols'];
  now: number;
}> = ({ market, symbols, now }) => {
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
  const rows = Object.entries(priceMap)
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
          return <div key={row.symbol} style={{ display: 'grid', gridTemplateColumns: '1.1fr .6fr .75fr .75fr .75fr .9fr', gap: 10, alignItems: 'center', padding: '9px 0', borderBottom: '1px solid var(--border)', fontSize: 'var(--fs-label)' }}>
            <div><strong style={{ color: 'var(--text)', display: 'block' }}>{row.symbol}</strong><span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{row.category}</span></div>
            <StatusBadge status={tickAge !== null && tickAge < 60 ? 'green' : 'amber'}>{tickAge !== null ? `${tickAge}s` : 'age n/a'}</StatusBadge>
            <span style={{ color: 'var(--text-muted)' }}>bid {fmt(row.bid, digits)}</span>
            <span style={{ color: 'var(--text-muted)' }}>ask {fmt(row.ask, digits)}</span>
            <strong style={tone('blue')}>{fmt(row.last, digits)}</strong>
            <span style={{ color: 'var(--text-muted)' }}>spread {row.spread !== null ? fmt(row.spread, digits) : 'n/a'}</span>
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
        : openOrders.length ? openOrders.slice(0, 8).map((order) => {
          const id = String(order.order_id ?? order.id ?? 'order');
          const orderStatus = String(order.status ?? 'unknown');
          return <div key={id} style={{ padding: '11px 0', borderBottom: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-label)' }}>
              <strong style={{ color: 'var(--text)' }}>{id.slice(0, 12)}</strong>
              <StatusBadge status={orderStatus === 'open' ? 'amber' : 'blue'}>{orderStatus.toUpperCase()}</StatusBadge>
            </div>
            <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>{String(order.symbol ?? 'symbol n/a')} · {String(order.side ?? 'side n/a')} · measured from /trading/orders</div>
          </div>;
        })
        : <EmptyState icon="·" title="No open orders" description="The blotter is empty — nothing is awaiting settlement. This is the measured state, not a placeholder." links={[]} />}
      <Link to="/orders" style={{ marginTop: 14, width: '100%', padding: 9, borderRadius: 7, border: '1px solid var(--border)', backgroundColor: 'var(--raised)', color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 6, textDecoration: 'none' }}>Open the orders blotter<ExternalLink size={12} /></Link>
    </section>
  </div>;
};

export default MarketsWorkspace;
