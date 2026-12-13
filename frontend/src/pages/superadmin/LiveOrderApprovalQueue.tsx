import React, { useCallback, useEffect, useId, useState } from 'react';
import { superadminApi, type LiveApprovalRequest } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import { useStore } from '../../store';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { SectionCard } from './ui';

/**
 * The second person's side of a live-order approval (owner decision 2026-12-13).
 *
 * A trader asks for one exact live order; a DIFFERENT superadmin approves it here
 * with a TOTP code read now. Approving lets that account place exactly that order
 * once, within 15 minutes, and only after the kill switch and the live deployment
 * gates pass. The server refuses self-approval; this page also hides the buttons
 * on your own requests so the refusal is never the first thing you learn.
 */

const when = (ts: number | null): string => (ts ? new Date(ts * 1000).toLocaleString() : 'Not recorded');

const buttonStyle: React.CSSProperties = {
  padding: 'var(--space-4) var(--space-8)',
  borderRadius: 'var(--radius-sm)',
  cursor: 'pointer',
  border: '1px solid var(--border)',
  background: 'var(--surface)',
  color: 'var(--text)',
  fontSize: 'var(--fs-label)',
  fontWeight: 700,
};

function Decision({ request, onDone }: { request: LiveApprovalRequest; onDone: () => void }) {
  const uid = useId();
  const [code, setCode] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const approve = async () => {
    setBusy(true);
    try {
      await superadminApi.approveLiveOrder(request.id, { totp_code: code.trim(), note: note.trim() });
      setError('');
      onDone();
    } catch (err: unknown) {
      setError(extractApiError(err, 'Approval was refused'));
    } finally {
      setBusy(false);
      setCode('');
    }
  };

  const reject = async () => {
    if (!note.trim()) {
      setError('Write the reason for rejecting in the note first.');
      return;
    }
    setBusy(true);
    try {
      await superadminApi.rejectLiveOrder(request.id, note.trim());
      setError('');
      onDone();
    } catch (err: unknown) {
      setError(extractApiError(err, 'Rejection was refused'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
      <label id={`${uid}-code-label`} htmlFor={`${uid}-code`}>TOTP code (read it now)</label>
      <input
        id={`${uid}-code`} aria-labelledby={`${uid}-code-label`}
        inputMode="numeric"
        autoComplete="one-time-code"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        maxLength={8}
      />
      <label id={`${uid}-note-label`} htmlFor={`${uid}-note`}>Note (required to reject)</label>
      <input id={`${uid}-note`} aria-labelledby={`${uid}-note-label`} value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
      <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
        <button
          type="button"
          style={buttonStyle}
          disabled={busy || code.trim().length < 6}
          onClick={() => void approve()}
          aria-label={`Approve this exact order: ${request.side} ${request.quantity} ${request.symbol} for ${request.requested_by}`}
        >
          Approve this exact order
        </button>
        <button type="button" style={buttonStyle} disabled={busy} onClick={() => void reject()}>
          Reject
        </button>
      </div>
      {error && <ErrorBanner message={error} />}
    </div>
  );
}

export const LiveOrderApprovalQueue: React.FC = () => {
  const currentUser = useStore((s) => s.user?.id);
  const [rows, setRows] = useState<LiveApprovalRequest[]>([]);
  const [mode, setMode] = useState<'on' | 'off' | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const response = await superadminApi.liveOrderApprovals();
      setRows(response.data.requests);
      setMode(response.data.mode);
      setError('');
    } catch (err: unknown) {
      setError(extractApiError(err, 'Could not load live-order approvals'));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  usePolling(load, 15_000);

  return (
    <SectionCard title="Live-order approvals">
      <p>
        A trader asks for one exact live order; a second superadmin approves it here. You cannot approve your own
        request. An approval is good for that account and that order once, for 15 minutes, and the kill switch and
        the live deployment gates still run first, so approving never lifts them.
      </p>
      {mode === 'off' && (
        <p>The queue is switched off on this deployment (HOPEFX_LIVE_ORDER_APPROVALS), so nothing here can be decided.</p>
      )}
      {error ? <ErrorBanner message={error} /> : loading ? <p>Loading live-order approvals…</p>
        : rows.length === 0 ? <p>No live-order approval requests.</p>
        : (
          <div style={{ overflowX: 'auto' }}>
            <table>
              <caption>Live-order approval requests, newest first</caption>
              <thead>
                <tr>
                  {['Requested', 'Account', 'Order', 'Reason', 'State', 'Decided by', 'Decision'].map((label) => (
                    <th key={label} scope="col">{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{when(row.requested_at)}</td>
                    <td>{row.requested_by}</td>
                    <td>{`${row.side.toUpperCase()} ${row.quantity} ${row.symbol}`}</td>
                    <td>{row.reason}</td>
                    <td>{row.state}{row.state === 'approved' ? ` until ${when(row.approval_expires_at)}` : ''}</td>
                    <td>{row.decided_by ?? 'Nobody yet'}</td>
                    <td>
                      {row.state !== 'requested' || mode !== 'on' ? 'No decision possible'
                        : currentUser && row.requested_by === String(currentUser) ? 'Your own request: a second person decides'
                        : <Decision request={row} onDone={() => void load()} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </SectionCard>
  );
};

export default LiveOrderApprovalQueue;
