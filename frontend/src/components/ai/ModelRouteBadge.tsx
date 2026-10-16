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
}

const label = (provider?: string | null, model?: string | null) =>
  [provider, model].filter(Boolean).join(' · ');

const ModelRouteBadge: React.FC = () => {
  const [status, setStatus] = useState<RouteStatus | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    // `?.` is load-bearing: this badge is mounted by the shared AI identity
    // banner on EVERY AI surface, so a caller whose api module is partial (a
    // test double, or a build where the export is absent) must degrade to the
    // "unavailable" line — never take the whole page down with a TypeError.
    aiAssistantApi?.status?.()
      ?.then(res => { if (live) setStatus((res.data ?? {}) as RouteStatus); })
      ?.catch(() => { if (live) setFailed(true); });
    if (!aiAssistantApi?.status) setFailed(true);
    return () => { live = false; };
  }, []);

  if (failed) {
    return <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>Model routing status unavailable.</div>;
  }
  if (!status) return null;

  if (!status.ready) {
    return (
      <div
        role="status"
        style={{
          fontSize: 'var(--fs-label)',
          color: 'var(--warn)',
          // The server's explanation can be several lines of instructions. Bounded and
          // wrapping, so a long notice grows downward inside its own column instead of
          // stealing the width from the banner's identity text beside it.
          maxWidth: 'min(64ch, 100%)',
          lineHeight: 1.45,
        }}
      >
        {`No AI model can answer right now. ${status.detail ?? ''}`.trim()}{' '}
        <Link to="/ai-core" style={{ color: 'var(--link)' }}>AI Core</Link>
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
    </div>
  );
};

export default ModelRouteBadge;
