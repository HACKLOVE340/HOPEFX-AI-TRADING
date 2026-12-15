import React, { useCallback, useEffect, useId, useState } from 'react';
import { tradingApi, type LiveApprovalRequest } from '../../hooks/useApi';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../ErrorBanner';

/**
 * The trader's side of a live-order approval (owner decision 2026-12-13).
 *
 * A live order needs a second person's approval for exactly that order. Here the
 * trader asks for one; a superadmin decides on the Trading Engine page. Once it is
 * approved, placing the same order on the ticket sends the approval automatically
 * (src/lib/liveApprovals.ts) and spends it.
 *
 * Renders nothing while the queue is switched off or cannot be read, so a paper
 * deployment looks exactly as it did before the queue existed.
 */

const when = (ts: number | null): string => (ts ? new Date(ts * 1000).toLocaleString() : '');

export const LiveApprovalRequests: React.FC<{ symbol: string }> = ({ symbol }) => {
  const uid = useId();
  const [rows, setRows] = useState<LiveApprovalRequest[] | null>(null);
  const [side, setSide] = useState<'buy' | 'sell'>('buy');
  const [qty, setQty] = useState('');
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await tradingApi.liveApprovalsMine();
      setRows(res.data.mode === 'on' ? res.data.requests : null);
    } catch {
      setRows(null);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  if (rows === null) return null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const quantity = Number(qty);
    if (!(quantity > 0) || !reason.trim()) {
      setError('Enter a quantity above zero and the reason for this order.');
      return;
    }
    setBusy(true);
    try {
      await tradingApi.requestLiveApproval({ symbol, side, quantity, reason: reason.trim() });
      setError('');
      setQty('');
      setReason('');
      await load();
    } catch (err: unknown) {
      setError(extractApiError(err, 'The approval request was refused'));
    } finally {
      setBusy(false);
    }
  };

  const cancel = async (id: string) => {
    try {
      await tradingApi.cancelLiveApproval(id);
      await load();
    } catch (err: unknown) {
      setError(extractApiError(err, 'Could not cancel the request'));
    }
  };

  return (
    <section aria-labelledby={`${uid}-title`} style={{ border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: 'var(--space-8)', background: 'var(--surface)' }}>
      <h2 id={`${uid}-title`} style={{ fontSize: 'var(--fs-label)', margin: 0 }}>Live-order approvals</h2>
      <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
        A live order needs a second person to approve that exact order first. Ask here; once it is approved, place the
        same order on the ticket within 15 minutes and the approval is used once.
      </p>
      <form onSubmit={(e) => void submit(e)} style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
        <label id={`${uid}-side-label`} htmlFor={`${uid}-side`}>Side for {symbol}</label>
        <select id={`${uid}-side`} aria-labelledby={`${uid}-side-label`} value={side} onChange={(e) => setSide(e.target.value === 'sell' ? 'sell' : 'buy')}>
          <option value="buy">Buy</option>
          <option value="sell">Sell</option>
        </select>
        <label id={`${uid}-qty-label`} htmlFor={`${uid}-qty`}>Quantity</label>
        <input id={`${uid}-qty`} aria-labelledby={`${uid}-qty-label`} inputMode="decimal" value={qty} onChange={(e) => setQty(e.target.value)} />
        <label id={`${uid}-reason-label`} htmlFor={`${uid}-reason`}>Reason</label>
        <input id={`${uid}-reason`} aria-labelledby={`${uid}-reason-label`} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
        <button type="submit" disabled={busy}>Ask for approval</button>
      </form>
      {error && <ErrorBanner message={error} />}
      {rows.length > 0 && (
        <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {rows.map((row) => (
            <li key={row.id} style={{ fontSize: 'var(--fs-label)', marginTop: 'var(--space-4)' }}>
              {`${row.side.toUpperCase()} ${row.quantity} ${row.symbol}: ${row.state}`}
              {row.state === 'approved' && row.approval_expires_at ? ` until ${when(row.approval_expires_at)}` : ''}
              {(row.state === 'requested' || row.state === 'approved') && (
                <button type="button" onClick={() => void cancel(row.id)} aria-label={`Cancel request for ${row.side} ${row.quantity} ${row.symbol}`}>
                  Cancel
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
};

export default LiveApprovalRequests;
