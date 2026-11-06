/**
 * Shared workspace primitives.
 *
 * These are the building blocks named in the whole-product UX audit:
 * MetricCard, EntityList, DetailDrawer, EvidencePanel, ActionPanel and
 * StatusBanner. Each one encodes a rule, so a page cannot quietly break it:
 *
 *  - A MetricCard looks clickable only when it has a destination.
 *  - An EntityList row is a button only when it can open detail. Otherwise the
 *    list says "Summary only", so no list pretends to be interactive.
 *  - A missing value renders as an em dash with a stated state, never as zero.
 *  - An ActionPanel moves through the result contract: idle, pending, success,
 *    partial, unknown, failed or refused. A click alone is never a success.
 *
 * Styling uses the existing semantic tokens. The glass treatment is a translucent
 * token surface with an inset highlight. No colour-mix(), no hard-coded hex.
 */

import React, { useEffect, useId, useRef } from 'react';

// ── Shared surface ───────────────────────────────────────────────────────────

export const glass: React.CSSProperties = {
  background: 'var(--surface)',
  border: '1px solid var(--border)',
  borderRadius: 12,
  boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.04), 0 1px 2px rgba(0,0,0,0.12)',
  backdropFilter: 'blur(14px)',
  WebkitBackdropFilter: 'blur(14px)',
  minWidth: 0,
};

export type Tone = 'neutral' | 'ok' | 'warn' | 'danger' | 'info';

const TONE_VAR: Record<Tone, string> = {
  neutral: 'var(--text-muted)',
  ok: 'var(--gain)',
  warn: 'var(--warn)',
  danger: 'var(--loss)',
  info: 'var(--info)',
};

// ── StatusBanner ─────────────────────────────────────────────────────────────

export const StatusBanner: React.FC<{
  tone?: Tone;
  title: string;
  children?: React.ReactNode;
  action?: React.ReactNode;
}> = ({ tone = 'neutral', title, children, action }) => (
  <div
    role="status"
    style={{
      ...glass,
      display: 'flex', alignItems: 'flex-start', gap: 'var(--space-12)', flexWrap: 'wrap',
      padding: '10px 14px',
      borderLeft: `3px solid ${TONE_VAR[tone]}`,
    }}
  >
    <div style={{ flex: '1 1 260px', minWidth: 0 }}>
      <div style={{ fontWeight: 700, color: TONE_VAR[tone], fontSize: 'var(--fs-body)' }}>{title}</div>
      {children && (
        <div style={{ color: 'var(--text)', fontSize: 'var(--fs-label)', marginTop: 'var(--space-2)' }}>{children}</div>
      )}
    </div>
    {action}
  </div>
);

// ── MetricCard ───────────────────────────────────────────────────────────────

/** Where the number came from. Shown under the value so it is never implied. */
export type MetricState = 'live' | 'stale' | 'reference' | 'unavailable' | 'none';

const METRIC_STATE_LABEL: Record<MetricState, { text: string; tone: Tone }> = {
  live: { text: 'Live', tone: 'ok' },
  stale: { text: 'Stale', tone: 'warn' },
  reference: { text: 'Reference, not a quote', tone: 'warn' },
  unavailable: { text: 'Unavailable', tone: 'neutral' },
  none: { text: 'No data yet', tone: 'neutral' },
};

export const MetricCard: React.FC<{
  label: string;
  value?: string | number | null;
  sub?: string;
  state?: MetricState;
  /** Destination for the card. Without it the card is not clickable at all. */
  onOpen?: () => void;
}> = ({ label, value, sub, state = 'none', onOpen }) => {
  const hasValue = value !== undefined && value !== null && value !== '';
  const st = METRIC_STATE_LABEL[state];
  const body = (
    <>
      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.6 }}>
        {label}
      </span>
      <span style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' }}>
        {hasValue ? String(value) : '—'}
      </span>
      {sub && <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>{sub}</span>}
      <span style={{ fontSize: 'var(--fs-label)', color: TONE_VAR[st.tone], fontWeight: 600 }}>{st.text}</span>
    </>
  );
  if (onOpen) {
    return (
      <button
        type="button"
        onClick={onOpen}
        aria-label={`${label}: open detail`}
        style={{
          ...glass, display: 'flex', flexDirection: 'column', gap: 'var(--space-4)', padding: '12px 14px',
          textAlign: 'left', cursor: 'pointer', color: 'inherit', font: 'inherit',
        }}
      >
        {body}
      </button>
    );
  }
  return (
    <div style={{ ...glass, display: 'flex', flexDirection: 'column', gap: 'var(--space-4)', padding: '12px 14px' }}>
      {body}
    </div>
  );
};

// ── EntityList ───────────────────────────────────────────────────────────────

export interface EntityRow {
  id: string;
  primary: string;
  secondary?: string;
  meta?: string;
}

export const EntityList: React.FC<{
  title: string;
  rows: EntityRow[];
  /** Shown when rows is empty. Say why the list is empty, not just that it is. */
  emptyTitle: string;
  emptyText: string;
  /** Opens the detail drawer for a row. Without it the list is summary only. */
  onOpen?: (row: EntityRow) => void;
}> = ({ title, rows, emptyTitle, emptyText, onOpen }) => (
  <section aria-label={title} style={{ ...glass, padding: 'var(--space-12)', display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
    <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 'var(--space-8)' }}>
      <h3 style={{ margin: 0, fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{title}</h3>
      {!onOpen && <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>Summary only</span>}
    </header>
    {rows.length === 0 ? (
      <div style={{ padding: '18px 8px', textAlign: 'center' }}>
        <div style={{ fontWeight: 600, color: 'var(--text-strong)' }}>{emptyTitle}</div>
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-4)' }}>{emptyText}</div>
      </div>
    ) : (
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
        {rows.map((row) => {
          const inner = (
            <>
              <span style={{ fontWeight: 600, color: 'var(--text-strong)' }}>{row.primary}</span>
              {row.secondary && <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>{row.secondary}</span>}
              {row.meta && <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginLeft: 'auto' }}>{row.meta}</span>}
            </>
          );
          return (
            <li key={row.id}>
              {onOpen ? (
                <button
                  type="button"
                  onClick={() => onOpen(row)}
                  style={{
                    width: '100%', minHeight: 44, display: 'flex', alignItems: 'center', gap: 'var(--space-10)', flexWrap: 'wrap',
                    padding: '6px 10px', borderRadius: 8, cursor: 'pointer', textAlign: 'left', font: 'inherit',
                    background: 'transparent', border: '1px solid transparent', color: 'inherit',
                  }}
                >
                  {inner}
                </button>
              ) : (
                <div style={{ minHeight: 44, display: 'flex', alignItems: 'center', gap: 'var(--space-10)', flexWrap: 'wrap', padding: '6px 10px' }}>
                  {inner}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    )}
  </section>
);

// ── DetailDrawer ─────────────────────────────────────────────────────────────

export const DetailDrawer: React.FC<{
  open: boolean;
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}> = ({ open, title, onClose, children }) => {
  const titleId = useId();
  const closeRef = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 60, display: 'flex', justifyContent: 'flex-end' }}>
      <div onClick={onClose} aria-hidden style={{ position: 'absolute', inset: 0, background: 'rgba(0,0,0,0.45)' }} />
      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        style={{ ...glass, position: 'relative', width: 'min(460px, 100%)', height: '100%', borderRadius: 0, padding: 'var(--space-20)', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 'var(--space-14)' }}
      >
        <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 'var(--space-8)' }}>
          <h2 id={titleId} style={{ margin: 0, fontSize: 'var(--fs-title)', color: 'var(--text-strong)' }}>{title}</h2>
          <button
            ref={closeRef}
            type="button"
            onClick={onClose}
            aria-label="Close detail"
            style={{ minHeight: 44, minWidth: 44, borderRadius: 8, border: '1px solid var(--border)', background: 'transparent', color: 'var(--text)', cursor: 'pointer' }}
          >
            Close
          </button>
        </header>
        {children}
      </aside>
    </div>
  );
};

// ── EvidencePanel ────────────────────────────────────────────────────────────

export const EvidencePanel: React.FC<{
  title: string;
  source: string;
  asOf?: string;
  children?: React.ReactNode;
}> = ({ title, source, asOf, children }) => (
  <section aria-label={title} style={{ ...glass, padding: 'var(--space-14)', display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
    <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
      <h3 style={{ margin: 0, fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{title}</h3>
      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
        Source: {source}{asOf ? ` · as of ${asOf}` : ' · time not recorded'}
      </span>
    </header>
    {children}
  </section>
);

// ── ActionPanel (result contract) ────────────────────────────────────────────

/**
 * The result contract. Every action ends in one of these states.
 * A click moves to `pending`. Only a server-confirmed reply reaches `success`.
 */
export type ResultState = 'idle' | 'pending' | 'success' | 'partial' | 'unknown' | 'failed' | 'refused';

const RESULT_COPY: Record<ResultState, { tone: Tone; title: string }> = {
  idle: { tone: 'neutral', title: 'Not submitted' },
  pending: { tone: 'info', title: 'Submitted, waiting for the server' },
  success: { tone: 'ok', title: 'Confirmed by the server' },
  partial: { tone: 'warn', title: 'Partly done. Check what remains' },
  unknown: { tone: 'warn', title: 'Outcome unknown. Do not resubmit. Reconcile first' },
  failed: { tone: 'danger', title: 'Failed. Nothing was changed' },
  refused: { tone: 'danger', title: 'Refused. You do not have permission' },
};

export const ActionPanel: React.FC<{
  title: string;
  scope: string;
  expectedEffect: string;
  risk: string;
  /** Why the action is unavailable right now. When set, the button is disabled and the reason is shown. */
  disabledReason?: string;
  result: ResultState;
  /** Reference to the audit record, shown once the server has responded. */
  auditRef?: string;
  onConfirm?: () => void;
}> = ({ title, scope, expectedEffect, risk, disabledReason, result, auditRef, onConfirm }) => {
  const [armed, setArmed] = React.useState(false);
  const r = RESULT_COPY[result];
  const disabled = Boolean(disabledReason) || !onConfirm || result === 'pending';
  return (
    <section aria-label={title} style={{ ...glass, padding: 'var(--space-14)', display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
      <h3 style={{ margin: 0, fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{title}</h3>
      <dl style={{ margin: 0, display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '4px 10px', fontSize: 'var(--fs-label)' }}>
        <dt style={{ color: 'var(--text-dim)' }}>Scope</dt><dd style={{ margin: 0 }}>{scope}</dd>
        <dt style={{ color: 'var(--text-dim)' }}>Expected effect</dt><dd style={{ margin: 0 }}>{expectedEffect}</dd>
        <dt style={{ color: 'var(--text-dim)' }}>Risk</dt><dd style={{ margin: 0 }}>{risk}</dd>
      </dl>
      {disabledReason && (
        <div role="note" style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{disabledReason}</div>
      )}
      {!armed ? (
        <button
          type="button"
          disabled={disabled}
          onClick={() => setArmed(true)}
          style={{
            minHeight: 44, borderRadius: 8, fontWeight: 700, cursor: disabled ? 'not-allowed' : 'pointer',
            border: '1px solid var(--accent-edge)', background: disabled ? 'transparent' : 'var(--accent-soft)',
            color: disabled ? 'var(--text-dim)' : 'var(--link)', opacity: disabled ? 0.6 : 1,
          }}
        >
          Review {title.toLowerCase()}
        </button>
      ) : (
        <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={() => { setArmed(false); onConfirm?.(); }}
            style={{ flex: '1 1 160px', minHeight: 44, borderRadius: 8, fontWeight: 700, cursor: 'pointer', border: '1px solid var(--accent-edge)', background: 'var(--accent)', color: 'var(--accent-ink)' }}
          >
            Confirm
          </button>
          <button
            type="button"
            onClick={() => setArmed(false)}
            style={{ flex: '1 1 100px', minHeight: 44, borderRadius: 8, cursor: 'pointer', border: '1px solid var(--border)', background: 'transparent', color: 'var(--text)' }}
          >
            Cancel
          </button>
        </div>
      )}
      <StatusBanner tone={r.tone} title={r.title}>
        {auditRef ? `Audit reference ${auditRef}` : result === 'idle' ? 'Nothing has been sent.' : undefined}
      </StatusBanner>
    </section>
  );
};
