import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { SectionCard } from './ui';

interface EngineFill {
  timestamp: string; symbol: string; side: string; lots: string;
  fill_price: string; pnl: string; broker: string; order_id: string;
}

/** Operator account history; never presented as the signed-in user's trades. */
export const EngineFillHistory: React.FC = () => {
  const [fills, setFills] = useState<EngineFill[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const load = useCallback(async () => {
    try {
      const response = await api.get<{ fills: EngineFill[] }>('/superadmin/trading/engine/fills?limit=100');
      setFills(response.data.fills);
      setError('');
    } catch (err: unknown) {
      setError(extractApiError(err, 'Could not load engine fills'));
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  usePolling(load, 15_000);

  return <SectionCard title="Shared engine fills">
    <p>This is the deployment engine's account, separate from your personal trading history. Latest 100 persisted fills, newest first.</p>
    <div style={{ display: 'flex', gap: 'var(--space-14)', alignItems: 'center', marginBottom: 'var(--space-8)', flexWrap: 'wrap' }}>
      <button type="button" onClick={() => void load()} style={{ padding: '4px 12px', borderRadius: 7, cursor: 'pointer', background: 'var(--accent-soft)', border: '1px solid var(--accent-edge)', color: 'var(--link)', fontSize: 'var(--fs-label)', fontWeight: 700 }}>
        ↻ Refresh
      </button>
      <Link to="/transparency" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textDecoration: 'none' }}>Decision audit behind these fills →</Link>
      <Link to="/performance" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textDecoration: 'none' }}>Engine performance →</Link>
    </div>
    {error ? <ErrorBanner message={error} /> : loading ? <p>Loading engine fills…</p>
      : fills.length === 0 ? <p>No persisted engine fills.</p>
      : <div style={{ overflowX: 'auto' }}><table>
        <caption>Persisted execution fills from the shared engine</caption>
        <thead><tr>{['Time', 'Symbol', 'Side', 'Lots', 'Fill price', 'Realized P&L', 'Broker', 'Order ID']
          .map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{fills.map((fill, index) => <tr key={`${fill.timestamp}-${fill.order_id}-${index}`}>
          {[fill.timestamp, fill.symbol, fill.side, fill.lots, fill.fill_price, fill.pnl, fill.broker, fill.order_id]
            .map((value, cell) => <td key={cell}>{value || 'Unavailable'}</td>)}
        </tr>)}</tbody>
      </table></div>}
  </SectionCard>;
};
