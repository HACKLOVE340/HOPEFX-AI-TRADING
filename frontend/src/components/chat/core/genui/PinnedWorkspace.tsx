/**
 * The pinned-card workspace (GET /api/chat/workspace/pins).
 *
 * Every card here is re-read by the server from the saved turn it was pinned
 * from, re-validated, and marked stale: a pin is a past reading with its date,
 * never a live figure. This component holds no copy of a card; it draws what
 * the server returns and can unpin. Refusals and outages are said, not hidden.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { aiAssistantApi } from '../../../../hooks/useApi';
import { GenUICard, cardFor } from './GenUICard';
import { shortTime } from './format';

interface PinRow {
  pin_id: string;
  conversation_id: string;
  message_id: string;
  tool_index: number;
  pinned_at: string | null;
  read_at: string | null;
  outcome: { ui?: unknown };
}

type Load = { status: 'loading' } | { status: 'ready'; pins: PinRow[] } | { status: 'failed'; why: string };

function why(err: unknown): string {
  const r = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  if (typeof r?.data?.detail === 'string') return r.data.detail;
  return r?.status ? `The server answered ${r.status}.` : 'The server could not be reached.';
}

export default function PinnedWorkspace() {
  const [load, setLoad] = useState<Load>({ status: 'loading' });
  const [unpinError, setUnpinError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    aiAssistantApi.pins().then(
      (res: { data?: { pins?: PinRow[] } }) => setLoad({ status: 'ready', pins: Array.isArray(res.data?.pins) ? res.data.pins : [] }),
      (err: unknown) => setLoad({ status: 'failed', why: why(err) }),
    );
  }, []);

  useEffect(() => {
    refresh();
    const onChange = () => refresh();
    window.addEventListener('genui:pins-changed', onChange);
    return () => window.removeEventListener('genui:pins-changed', onChange);
  }, [refresh]);

  const unpin = (pinId: string) => {
    setUnpinError(null);
    aiAssistantApi.unpin(pinId).then(
      () => setLoad(prev => (prev.status === 'ready' ? { status: 'ready', pins: prev.pins.filter(p => p.pin_id !== pinId) } : prev)),
      (err: unknown) => setUnpinError(`Not unpinned. ${why(err)}`),
    );
  };

  if (load.status === 'loading') return <p role="status" style={{ margin: 0, color: 'var(--chat-meta)' }}>Reading your pinned cards…</p>;
  if (load.status === 'failed') return <p role="alert" style={{ margin: 0, color: 'var(--warn)' }}>Pinned cards could not be read. {load.why}</p>;
  if (load.pins.length === 0) {
    return <p style={{ margin: 0, color: 'var(--chat-meta)' }}>Nothing pinned yet. Pin a card from a saved answer to keep it here.</p>;
  }
  return (
    <div style={{ display: 'grid', gap: 'var(--sp-2)' }}>
      {unpinError && <p role="alert" style={{ margin: 0, color: 'var(--warn)' }}>{unpinError}</p>}
      {load.pins.map(p => {
        const card = cardFor(p.outcome);
        if (!card) return null;
        return (
          <div key={p.pin_id} style={{ display: 'grid', gap: 'var(--sp-1)' }}>
            <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
              Pinned {p.pinned_at ? shortTime(p.pinned_at) : ''}
            </span>
            <GenUICard card={card} pinned={{ pinId: p.pin_id, onUnpin: () => unpin(p.pin_id) }} />
          </div>
        );
      })}
    </div>
  );
}
