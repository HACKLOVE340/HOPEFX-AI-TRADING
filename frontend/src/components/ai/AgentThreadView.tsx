import React, { useEffect, useState } from 'react';
import { ArrowRight, Radio, XCircle } from 'lucide-react';
import { aiCoreApi, type AgentThread, type AgentThreadRow } from '../../hooks/useApi';

/**
 * The specialists' thread: what was handed from whom to whom, and whether it
 * arrived.
 *
 * BOPS row 6's UI half. The bus carried these messages and kept no record a
 * person could read, so a hand-off was invisible to the operator it was for —
 * the same shape as an audit ring nobody can open.
 *
 * Three things this refuses to do:
 *
 *  - it does not invent a message when the read fails. A refused read renders as
 *    a refusal with the reason, because a blank thread and a broken thread look
 *    identical to a person, and only one of them is fine;
 *  - it does not show `delivered` as success without the number. The bus reports
 *    a measurement, and a hand-off to zero subscribers reads as "nobody received
 *    it" rather than as a green tick;
 *  - it does not widen the scope. The server keys the ring by the authenticated
 *    operator; this only displays what came back.
 */
export const AgentThreadView: React.FC<{ limit?: number }> = ({ limit = 25 }) => {
  const [thread, setThread] = useState<AgentThread | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    if (typeof aiCoreApi.agentThread !== 'function') {
      setError('The agent-thread API is unavailable in this build.');
      setLoading(false);
      return () => { live = false; };
    }
    void aiCoreApi.agentThread(limit)
      .then((response) => { if (live) setThread(response.data); })
      .catch(() => { if (live) setError('The agent thread could not be read; nothing here is current.'); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [limit]);

  if (loading) {
    return <p style={{ color: 'var(--text-dim)', margin: 0 }}>Reading the agent thread…</p>;
  }
  if (error) {
    return (
      <p role="alert" style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', color: 'var(--failed)', margin: 0 }}>
        <XCircle size={15} aria-hidden /> {error}
      </p>
    );
  }
  if (!thread || thread.count === 0) {
    return (
      <p style={{ color: 'var(--text-dim)', margin: 0 }}>
        No hand-offs yet. When one specialist passes work to another, it appears here with who sent it,
        who received it and whether it arrived.
      </p>
    );
  }

  return (
    <div aria-label="Agent thread">
      <p style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', color: 'var(--text-faint)', margin: '0 0 var(--space-8)', fontSize: 'var(--fs-label)' }}>
        <Radio size={13} aria-hidden /> {thread.count} hand-off{thread.count === 1 ? '' : 's'} · {thread.scope} · operator {thread.operator}
      </p>
      <ol style={{ listStyle: 'none', margin: 0, padding: 0, display: 'grid', gap: 'var(--space-8)' }}>
        {thread.messages.map((row) => <ThreadRow key={row.message_id} row={row} />)}
      </ol>
    </div>
  );
};

function ThreadRow({ row }: { row: AgentThreadRow }) {
  const when = row.timestamp ? new Date(row.timestamp * 1000).toLocaleString() : 'time not recorded';
  const arrival = row.delivered > 0
    ? `received by ${row.delivered}`
    : 'no subscriber received this';
  return (
    <li style={{ border: '1px solid var(--border)', borderRadius: 'var(--r-md)', padding: 'var(--space-10)', background: 'var(--raised)' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-6)', alignItems: 'center', color: 'var(--text-strong)', fontWeight: 700 }}>
        <span>{row.sender}</span>
        <ArrowRight size={13} aria-hidden />
        <span>{row.recipient}</span>
        <span style={{ color: 'var(--text-faint)', fontWeight: 600 }}>{row.status} · {row.priority} · confidence {Math.round(row.confidence * 100)}%</span>
      </div>
      {row.recommended_action && (
        <p style={{ margin: 'var(--space-6) 0 0', color: 'var(--text-dim)' }}>{row.recommended_action}</p>
      )}
      <p style={{ margin: 'var(--space-6) 0 0', color: 'var(--text-faint)', fontSize: 'var(--fs-label)' }}>
        {when} · task {row.task_id} · {arrival}
        {row.failed.length > 0 && ` · failed: ${row.failed.join(', ')}`}
        {row.evidence.length > 0 && ` · evidence ${row.evidence.join(', ')}`}
      </p>
    </li>
  );
}
