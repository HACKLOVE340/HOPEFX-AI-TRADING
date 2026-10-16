/**
 * AISurfaceBanner — every AI surface says it is an AI surface.
 *
 * Owner directive 2026-10-16: "AI pages must be visibly identifiable as AI
 * pages", and the identification must be truthful. This banner is the one
 * shared marker: an explicit AI mark, the surface's name, what it actually
 * does, and the MEASURED model route beside it (ModelRouteBadge reads the
 * gateway's reported state — a hosted vendor, a local model, or none).
 *
 * It never claims a model is answering when none is configured: with no
 * reachable route the badge says so, and the page's own empty states carry the
 * reason. Mounted at the top of every page in the AI family:
 * /intelligence, /ai-assistant, /ai-strategy, /ai-chart, /ai-chart-dashboard,
 * /ai-core, /ai-operations.
 */
import React from 'react';
import ModelRouteBadge from './ModelRouteBadge';

export interface AISurfaceBannerProps {
  /** The surface's own name, e.g. "AI Command Center". */
  surface: string;
  /** One measured, honest line about what this surface does. */
  purpose: string;
}

const AISurfaceBanner: React.FC<AISurfaceBannerProps> = ({ surface, purpose }) => (
  <section
    // A labelled region, not role="status": an identity banner is a landmark,
    // and role="status" here would sit in the live-region namespace every page
    // uses for its own alerts (and shadow them in [role='alert'] queries).
    role="region"
    aria-label={`AI surface: ${surface}`}
    style={{
      display: 'flex',
      // Wraps, because the route badge can be a sentence long: measured 2026-10-16 on
      // /ai-chart, the "no model can answer" notice took its full intrinsic width and
      // squeezed the purpose line into a one-word-per-line column ~30px wide. A banner
      // that cannot wrap will always sacrifice the identity text it exists to show.
      flexWrap: 'wrap',
      alignItems: 'center',
      gap: 10,
      padding: '10px 14px',
      marginBottom: 12,
      border: '1px solid var(--border)',
      borderLeft: '3px solid var(--link)',
      borderRadius: 10,
      backgroundImage: 'linear-gradient(90deg, rgb(var(--info-rgb) / .10), transparent 55%)',
    }}
  >
    <span
      aria-hidden
      style={{
        display: 'grid',
        placeItems: 'center',
        width: 30,
        height: 30,
        borderRadius: 8,
        backgroundColor: 'var(--accent-soft)',
        color: 'var(--link)',
        fontWeight: 900,
        fontSize: 'var(--fs-label)',
        letterSpacing: '.05em',
        flexShrink: 0,
      }}
    >
      AI
    </span>
    <span style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0, flex: '1 1 240px' }}>
      <strong style={{ color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800 }}>{surface}</strong>
      <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>{purpose}</span>
    </span>
    <span style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
      <ModelRouteBadge />
    </span>
  </section>
);

export default AISurfaceBanner;
