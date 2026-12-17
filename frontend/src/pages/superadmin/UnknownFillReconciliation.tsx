import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { SectionCard } from './ui';

interface UnknownFill {
  position_id: string;
  symbol: string;
  side: string | null;
  quantity: number | string | null;
  commission: number | string | null;
  opened_at: string | null;
}
interface UnknownFillResponse {
  measured: boolean;
  positions: UnknownFill[];
  blocked_symbols: string[];
  band_pct: string;
}
const sources = ['broker_statement', 'venue_fill_report', 'manual_owner_attestation'] as const;

/** Superadmin recovery UI; the API derives actor from the authenticated principal. */
export const UnknownFillReconciliation: React.FC = () => {
  const [data, setData] = useState<UnknownFillResponse | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<UnknownFill | null>(null);
  const [price, setPrice] = useState('');
  const [source, setSource] = useState<(typeof sources)[number]>('broker_statement');
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');

  const load = useCallback(async () => {
    try {
      const response = await api.get<UnknownFillResponse>('/superadmin/trading/unknown-fills');
      if (response.data.measured !== true || !Array.isArray(response.data.positions)) {
        throw new Error('The recovery endpoint returned an unmeasured response.');
      }
      setData(response.data);
      setError('');
    } catch (err: unknown) {
      setError(extractApiError(err, 'Could not read unreconciled fills. The list is not known to be empty.'));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  usePolling(load, 15_000);

  const reconcile = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selected) return;
    setSaving(true);
    setError('');
    setMessage('');
    try {
      const response = await api.post<{ symbol_blocked?: boolean; symbol_still_blocked_by?: string[] }>(
        '/superadmin/trading/unknown-fills/reconcile',
        { position_id: selected.position_id, confirmed_price: price, source, reason },
      );
      setMessage(response.data.symbol_blocked
        ? `Fill reconciled; ${selected.symbol} remains blocked by other unresolved fills.`
        : `Fill reconciled; ${selected.symbol} is no longer blocked by an unknown-price fill.`);
      setSelected(null);
      setPrice('');
      setReason('');
      await load();
    } catch (err: unknown) {
      setError(extractApiError(err, 'Reconciliation was refused. The fill remains blocked.'));
    } finally {
      setSaving(false);
    }
  };

  return <SectionCard title="Unknown-price fills">
    <p>New entries on listed symbols are blocked until a broker-confirmed price is reconciled. Reconciliation uses the configured plausibility band ({data?.band_pct ?? '…'}%) and is audited to the signed-in superadmin. Closing and protective exits remain available.</p>
    {error && <ErrorBanner message={error} />}
    {message && <p role="status">{message}</p>}
    {loading && !data ? <p>Loading unresolved fills…</p> : null}
    {data && data.positions.length === 0 && !error ? <p>No unresolved unknown-price fills.</p> : null}
    {data && data.positions.length > 0 && <div style={{ overflowX: 'auto' }}>
      <p>Blocked symbols: {data.blocked_symbols.join(', ') || 'none reported'}</p>
      <table>
        <caption>Broker-confirmed fills awaiting price reconciliation</caption>
        <thead><tr><th scope="col">Symbol</th><th scope="col">Side</th><th scope="col">Quantity</th><th scope="col">Position ID</th><th scope="col">Opened</th><th scope="col">Action</th></tr></thead>
        <tbody>{data.positions.map(fill => <tr key={fill.position_id}>
          <td>{fill.symbol}</td><td>{fill.side ?? 'Unavailable'}</td><td>{fill.quantity ?? 'Unavailable'}</td>
          <td>{fill.position_id}</td><td>{fill.opened_at ?? 'Unavailable'}</td>
          <td><button type="button" onClick={() => { setSelected(fill); setPrice(''); setReason(''); }} aria-label={`Reconcile fill ${fill.position_id}`}>Reconcile</button></td>
        </tr>)}</tbody>
      </table>
    </div>}
    {selected && <form onSubmit={reconcile} aria-label="Reconcile unknown-price fill">
      <h3>Reconcile {selected.symbol} · {selected.position_id}</h3>
      <label>Confirmed broker fill price
        <input aria-label="Confirmed broker fill price" type="number" min="0.0000000001" step="any" required value={price} onChange={event => setPrice(event.target.value)} />
      </label>
      <label>Evidence source
        <select aria-label="Evidence source" value={source} onChange={event => setSource(event.target.value as (typeof sources)[number])}>
          {sources.map(value => <option key={value} value={value}>{value.replace(/_/g, ' ')}</option>)}
        </select>
      </label>
      <label>Reason
        <textarea aria-label="Reason" minLength={10} maxLength={500} required value={reason} onChange={event => setReason(event.target.value)} />
      </label>
      <button type="submit" disabled={saving}>{saving ? 'Reconciling…' : 'Submit reconciliation'}</button>
      <button type="button" onClick={() => setSelected(null)} disabled={saving}>Cancel</button>
    </form>}
  </SectionCard>;
};
