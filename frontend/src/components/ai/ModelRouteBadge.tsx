/**
 * Which model this AI page is talking to — measured, not assumed.
 *
 * Reads GET /api/chat/status, which resolves the same gateway chain every AI
 * route uses (the chain a superadmin edits on AI Core). Before this, nothing
 * on the assistant said what would answer: a local-only deployment and a
 * deployment with no model at all looked identical until the first reply.
 *
 * Shows the chat model, the image model (or that images cannot be read), and
 * — when nothing can answer — the server's own explanation of why, e.g. that
 * hosted vendors are blocked until the egress policy is saved.
 *
 * When the server sends `candidates` (every model a turn could try, in order,
 * with its measured state), they are listed too, so an owner whose own model
 * is not pulled can see why the next one answers instead.
 */
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Cpu, Image as ImageIcon } from 'lucide-react';
import { aiAssistantApi } from '../../hooks/useApi';

interface RouteStatus {
  ready?: boolean;
  backend?: string | null;
  model?: string | null;
  vision?: { available?: boolean; provider?: string | null; model?: string | null };
  detail?: string | null;
  candidates?: Candidate[];
}

const label = (provider?: string | null, model?: string | null) =>
  [provider, model].filter(Boolean).join(' · ');

interface Candidate {
  provider?: string | null;
  model?: string | null;
  state?: string | null;
  answering?: boolean;
}

const STATE_TEXT: Record<string, string> = {
  ready: 'ready',
  slow: 'slow to respond',
  not_pulled: 'not pulled',
  unreachable: 'unreachable',
  not_configured: 'not configured',
  blocked_by_egress: 'blocked by the egress policy',
};

const stateText = (state?: string | null) =>
  state ? (STATE_TEXT[state] ?? state.replace(/_/g, ' ')) : 'state not reported';

const CandidateList: React.FC<{ candidates?: Candidate[] }> = ({ candidates }) => {
  if (!candidates || candidates.length === 0) return null;
  return (
    <ul aria-label="Models that could answer" style={{ margin: 0, paddingLeft: 'var(--sp-4)', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
      {candidates.map((c, i) => (
        <li key={`${c.provider ?? ''}:${c.model ?? ''}:${i}`}>
          {`${label(c.provider, c.model) || 'unnamed model'} — ${c.answering ? 'answering' : stateText(c.state)}`}
        </li>
      ))}
    </ul>
  );
};

const ModelRouteBadge: React.FC = () => {
  const [status, setStatus] = useState<RouteStatus | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    aiAssistantApi.status()
      .then(res => { if (live) setStatus((res.data ?? {}) as RouteStatus); })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, []);

  if (failed) {
    return <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>Model routing status unavailable.</div>;
  }
  if (!status) return null;

  if (!status.ready) {
    return (
      <div role="status" style={{ fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
        {`No AI model can answer right now. ${status.detail ?? ''}`.trim()}{' '}
        <Link to="/ai-core" style={{ color: 'var(--link)' }}>AI Core</Link>
        <CandidateList candidates={status.candidates} />
      </div>
    );
  }

  const vision = status.vision?.available ? label(status.vision.provider, status.vision.model) : '';
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--sp-3)', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
      <span><Cpu size="1em" aria-hidden /> {`Answering with ${label(status.backend, status.model)}`}</span>
      <span>
        <ImageIcon size="1em" aria-hidden />{' '}
        {vision ? `Images: ${vision}` : 'Images: no model that can see is configured'}
      </span>
      <CandidateList candidates={status.candidates} />
    </div>
  );
};

export default ModelRouteBadge;
