// superadmin/ui.tsx — shared UI primitives for all superadmin sections
import React, { useId } from 'react';
import { AlertTriangle, Inbox } from 'lucide-react';
// ── KPI Tile ──────────────────────────────────────────────────────────────────

interface KpiTileProps {
  label: string;
  value: string | number;
  sub?: string;
  icon?: React.ReactNode;
  accent?: string;
  trend?: 'up' | 'down' | 'neutral';
  trendValue?: string;
  onClick?: () => void;
  /** What activating the tile opens. Used for the accessible name and tooltip;
   *  only meaningful alongside `onClick`. */
  title?: string;
}

export const KpiTile: React.FC<KpiTileProps> = ({
  label, value, sub, icon, accent = 'var(--link)', trend, trendValue, onClick, title,
}) => (
  // A <div onClick> is reachable by mouse only: no tab stop, no Enter/Space,
  // no focus ring, and assistive tech is never told it does anything. When a
  // tile is interactive it announces itself as a button and is operable from
  // the keyboard; when it is not, it stays an inert div rather than becoming
  // an empty tab stop. See audit F187.
  <div
    {...(onClick
      ? {
          role: 'button' as const,
          tabIndex: 0,
          onClick,
          onKeyDown: (e: React.KeyboardEvent) => {
            if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onClick(); }
          },
        }
      : {})}
    className={onClick
      ? 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)]'
      : undefined}
    // The label alone ("Total Users") does not tell a screen-reader user what
    // activating the tile does. Carry the value and the destination.
    aria-label={onClick ? `${label}: ${value}${title ? ` — ${title}` : ''}` : undefined}
    title={onClick ? title : undefined}
    style={{
      background: 'var(--surface)',
      border: `1px solid var(--raised)`,
      borderTop: `3px solid ${accent}`,
      borderRadius: 12,
      padding: '18px 20px',
      minHeight: onClick ? 44 : undefined,
      cursor: onClick ? 'pointer' : 'default',
      transition: 'border-color 0.15s, transform 0.1s',
      position: 'relative',
      overflow: 'hidden',
    }}
    onMouseEnter={e => onClick && ((e.currentTarget as HTMLDivElement).style.borderColor = accent)}
    onMouseLeave={e => onClick && ((e.currentTarget as HTMLDivElement).style.borderColor = 'var(--border-strong)')}
  >
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em' }}>
        {label}
      </div>
      {icon && <span style={{ fontSize: 'var(--fs-title)', opacity: 0.7 }}>{icon}</span>}
    </div>
    <div style={{ fontSize: 'var(--fs-hero)', fontWeight: 800, color: 'var(--text-strong)', marginTop: 8, letterSpacing: '-0.02em' }}>
      {value}
    </div>
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4 }}>
      {trend && trendValue && (
        <span style={{
          fontSize: 'var(--fs-label)', fontWeight: 600,
          color: trend === 'up' ? 'var(--gain)' : trend === 'down' ? 'var(--loss)' : 'var(--text-dim)',
        }}>
          {trend === 'up' ? '▲' : trend === 'down' ? '▼' : '—'} {trendValue}
        </span>
      )}
      {sub && <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{sub}</span>}
    </div>
  </div>
);

// ── Section Card ──────────────────────────────────────────────────────────────

interface SectionCardProps {
  title: string;
  // ReactNode for the same reason `icon` below is: a subtitle that has to say
  // "ACTIVE" needs to carry a warning SVG, and an emoji in a string cannot be
  // one. Widening is backward compatible — every existing caller passes a
  // string, which is already a ReactNode.
  subtitle?: React.ReactNode;
  // ReactNode, not string: a section heading should be able to carry an SVG
  // icon rather than an emoji glyph. Widening is backward compatible — every
  // existing caller passes a string, which is already a ReactNode.
  icon?: React.ReactNode;
  accent?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
  noPad?: boolean;
}

export const SectionCard: React.FC<SectionCardProps> = ({
  title, subtitle, icon, accent = 'var(--link)', actions, children, noPad,
}) => (
  <div style={{
    background: 'var(--surface)',
    border: '1px solid var(--border)',
    borderRadius: 14,
    overflow: 'hidden',
    marginBottom: 20,
  }}>
    <div style={{
      display: 'flex', alignItems: 'center', justifyContent: 'space-between',
      padding: '16px 20px',
      borderBottom: '1px solid var(--border)',
      background: 'var(--bg)',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        {icon && (
          <div style={{
            width: 32, height: 32, borderRadius: 8,
            background: `${accent}22`, border: `1px solid ${accent}44`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: 'var(--fs-value)',
          }}>
            {icon}
          </div>
        )}
        <div>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{title}</div>
          {subtitle && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', marginTop: 1 }}>{subtitle}</div>}
        </div>
      </div>
      {actions && <div style={{ display: 'flex', gap: 8 }}>{actions}</div>}
    </div>
    <div style={noPad ? {} : { padding: '16px 20px' }}>{children}</div>
  </div>
);

// ── Status Badge ──────────────────────────────────────────────────────────────

const STATUS_COLORS: Record<string, { bg: string; color: string }> = {
  active:    { bg: 'var(--raised)', color: 'var(--gain)' },
  running:   { bg: 'var(--raised)', color: 'var(--gain)' },
  healthy:   { bg: 'var(--raised)', color: 'var(--gain)' },
  ok:        { bg: 'var(--raised)', color: 'var(--gain)' },
  online:    { bg: 'var(--raised)', color: 'var(--gain)' },
  banned:    { bg: 'var(--raised)', color: 'var(--loss)' },
  stopped:   { bg: 'var(--raised)', color: 'var(--loss)' },
  critical:  { bg: 'var(--raised)', color: 'var(--loss)' },
  error:     { bg: 'var(--raised)', color: 'var(--loss)' },
  paused:    { bg: 'var(--raised)', color: 'var(--warn)' },
  degraded:  { bg: 'var(--raised)', color: 'var(--warn)' },
  warn:      { bg: 'var(--raised)', color: 'var(--warn)' },
  training:  { bg: 'var(--accent-soft)', color: 'var(--link)' },
  staged:    { bg: 'color-mix(in srgb, var(--ai-model) 18%, var(--surface))', color: 'var(--ai-model)' },
  pending:   { bg: 'var(--raised)', color: 'var(--warn)' },
  inactive:  { bg: 'var(--raised)', color: 'var(--text-muted)' },
  retired:   { bg: 'var(--raised)', color: 'var(--text-muted)' },
};

export const StatusBadge: React.FC<{ status: string; size?: 'sm' | 'md' }> = ({ status, size = 'md' }) => {
  const s = STATUS_COLORS[status.toLowerCase()] ?? { bg: 'var(--raised)', color: 'var(--text-muted)' };
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: 5,
      background: s.bg, color: s.color,
      border: `1px solid ${s.color}33`,
      borderRadius: 20,
      padding: size === 'sm' ? '2px 8px' : '3px 10px',
      fontSize: size === 'sm' ? 10 : 11,
      fontWeight: 700,
      textTransform: 'uppercase',
      letterSpacing: '0.05em',
    }}>
      <span style={{ width: 5, height: 5, borderRadius: '50%', background: s.color, flexShrink: 0 }} />
      {status}
    </span>
  );
};

// ── Severity Badge ────────────────────────────────────────────────────────────

/** Fallback for an unrecognised key. Named so it is not itself an
    index access, which `noUncheckedIndexedAccess` types as possibly
    undefined (audit #38). Value is unchanged. */
const SEV_COLORS_DEFAULT = { bg: 'var(--raised)', color: 'var(--text-dim)' };

const SEV_COLORS: Record<string, { bg: string; color: string }> = {
  low: SEV_COLORS_DEFAULT,
  medium:   { bg: 'var(--raised)', color: 'var(--warn)' },
  high:     { bg: 'var(--raised)', color: 'var(--warn)' },
  critical: { bg: 'var(--raised)', color: 'var(--loss)' },
};

export const SeverityBadge: React.FC<{ severity: string }> = ({ severity }) => {
  const s = SEV_COLORS[severity.toLowerCase()] ?? SEV_COLORS_DEFAULT;
  return (
    <span style={{
      display: 'inline-block',
      background: s.bg, color: s.color,
      border: `1px solid ${s.color}44`,
      borderRadius: 4, padding: '2px 7px',
      fontSize: 'var(--fs-micro)', fontWeight: 700,
      textTransform: 'uppercase', letterSpacing: '0.05em',
    }}>
      {severity}
    </span>
  );
};

// ── Action Button ─────────────────────────────────────────────────────────────

interface ActionBtnProps {
  label: string;
  onClick: () => void;
  variant?: 'primary' | 'danger' | 'ghost' | 'warning' | 'success';
  disabled?: boolean;
  loading?: boolean;
  /**
   * ReactNode, not string, for the same reason SectionCard's is: a button
   * should be able to carry an SVG icon rather than an emoji glyph, which
   * renders differently on every OS, cannot inherit currentColor so it ignores
   * disabled and hover state, and is announced literally by a screen reader
   * (F170). Widening is backward compatible — every existing caller passes a
   * string, and a string is already a ReactNode.
   */
  icon?: React.ReactNode;
  size?: 'sm' | 'md';
  style?: React.CSSProperties;
  accent?: string;
}

const BTN_VARIANTS = {
  primary: { bg: 'var(--accent-soft)', color: 'var(--link)', border: 'var(--accent)' },
  danger:  { bg: 'var(--raised)', color: 'var(--loss)', border: 'var(--loss)' },
  ghost:   { bg: 'transparent', color: 'var(--text-dim)', border: 'var(--border-strong)' },
  warning: { bg: 'var(--raised)', color: 'var(--warn)', border: 'var(--warn)' },
  success: { bg: 'var(--raised)', color: 'var(--gain)', border: 'var(--gain)' },
};

export const ActionBtn: React.FC<ActionBtnProps> = ({
  label, onClick, variant = 'ghost', disabled, loading, icon, size = 'md', style,
}) => {
  const v = BTN_VARIANTS[variant];
  return (
    <button
      onClick={onClick}
      disabled={disabled || loading}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 6,
        background: v.bg, color: v.color,
        border: `1px solid ${v.border}`,
        borderRadius: 7, cursor: disabled || loading ? 'not-allowed' : 'pointer',
        fontSize: size === 'sm' ? 12 : 13, fontWeight: 600,
        // 44px minimum target. `sm` was ~26px tall (rubric: touch-target-size,
        // CRITICAL) — these are the controls that ban users and trigger
        // retrains, so they are exactly the ones that must not be mis-tapped.
        minHeight: 44,
        padding: size === 'sm' ? '0 12px' : '0 16px',
        opacity: disabled ? 0.5 : 1,
        transition: 'opacity 0.15s',
        whiteSpace: 'nowrap',
        ...style,
      }}
      className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500
                 focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)]"
    >
      {loading ? <Spinner size={12} /> : icon ? <span>{icon}</span> : null}
      {label}
    </button>
  );
};

// ── Spinner ───────────────────────────────────────────────────────────────────

export const Spinner: React.FC<{ size?: number; color?: string }> = ({ size = 16, color = 'var(--focus)' }) => (
  <div style={{
    width: size, height: size,
    border: `2px solid ${color}33`,
    borderTopColor: color,
    borderRadius: '50%',
    animation: 'sa-spin 0.7s linear infinite',
    flexShrink: 0,
  }} />
);

// ── Input ─────────────────────────────────────────────────────────────────────

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
}

export const Input: React.FC<InputProps> = ({ label, style, id, ...rest }) => {
  // The label used to be a sibling with no `for`: decoration, not a name. A screen
  // reader announced "edit text" for every field on every superadmin screen, and
  // no caller could reach the control by its label — which is why the sections
  // that need it were querying by placeholder text. The id is generated unless the
  // caller supplies one, so explicit ids are never clobbered.
  const autoId = useId();
  const inputId = id ?? autoId;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
      {label && (
        <label htmlFor={inputId} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', fontWeight: 500 }}>
          {label}
        </label>
      )}
      <input
        {...rest}
        id={inputId}
        style={{
          background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 7,
          color: 'var(--text-strong)', fontSize: 'var(--fs-body)', padding: '8px 12px',
          outline: 'none', width: '100%', boxSizing: 'border-box',
          ...style,
        }}
      />
    </div>
  );
};

// ── Select ────────────────────────────────────────────────────────────────────

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  options: { value: string; label: string }[];
}

export const Select: React.FC<SelectProps> = ({ label, options, style, id, ...rest }) => {
  // Same association fix as Input, and for the same reason: a control whose label
  // is a sibling without `for` has no accessible name.
  const autoId = useId();
  const selectId = id ?? autoId;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
      {label && (
        <label htmlFor={selectId} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', fontWeight: 500 }}>
          {label}
        </label>
      )}
      <select
        {...rest}
        id={selectId}
        style={{
          background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 7,
          color: 'var(--text-strong)', fontSize: 'var(--fs-body)', padding: '8px 12px',
          outline: 'none', width: '100%', boxSizing: 'border-box',
          cursor: 'pointer',
          ...style,
        }}
      >
        {/* index-suffixed key: callers build options from live data, where two
            entries can share a value — a bare value key then collides and
            React warns for the whole walk. Option lists never reorder. */}
        {options.map((o, i) => <option key={`${o.value}-${i}`} value={o.value}>{o.label}</option>)}
      </select>
    </div>
  );
};

// ── Toggle ────────────────────────────────────────────────────────────────────

interface ToggleProps {
  label?: string;
  description?: string;
  checked: boolean;
  onChange: (v: boolean) => void | Promise<void>;
  disabled?: boolean;
  accent?: string;
}

/**
 * The switch takes its name from the text beside it.
 *
 * This used to be a `<label>` wrapping a `div[role="switch"]`, which looks
 * labelled and is not: a `<label>` implicitly labels only *labelable* elements
 * — input, select, textarea, button, meter, output, progress — and a div with a
 * role is none of them. All 64 uses of this component therefore rendered a
 * switch a screen reader announces as "switch, off", with nothing to say what
 * it switches. Several of them change how the platform trades.
 *
 * `aria-labelledby` points at the element that already renders the visible
 * text, so the accessible name IS what is on screen and cannot drift from it.
 * An `aria-label` carrying a second copy of the string would pass the same
 * check and start lying at the first rename.
 */
export const Toggle: React.FC<ToggleProps> = ({ label, description, checked, onChange, disabled, accent = 'var(--gain)' }) => {
  // One id per instance. 64 toggles share this component and several pages
  // render a dozen; a constant id would point every switch at the first one.
  const uid = React.useId();
  const labelId = `${uid}-label`;
  const descId = `${uid}-desc`;
  return (
  <label style={{
    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
    padding: '10px 0', cursor: disabled ? 'not-allowed' : 'pointer',
    userSelect: 'none', opacity: disabled ? 0.5 : 1,
  }}>
    <div>
      <div id={labelId} style={{ fontSize: 'var(--fs-body)', color: 'var(--text)', fontWeight: 500 }}>{label}</div>
      {description && <div id={descId} style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 2 }}>{description}</div>}
    </div>
    <div
      role="switch"
      aria-checked={checked}
      // Only claim a relationship that exists: `label` and `description` are
      // both optional, and pointing at an id nothing renders is worse than
      // pointing at nothing — it resolves to the empty string and the switch
      // goes back to being nameless, silently.
      aria-labelledby={label ? labelId : undefined}
      aria-describedby={description ? descId : undefined}
      // The tab order already skipped a disabled switch; nothing told assistive
      // technology WHY it was skipped.
      aria-disabled={disabled ? true : undefined}
      tabIndex={disabled ? -1 : 0}
      onClick={() => !disabled && onChange(!checked)}
      onKeyDown={e => !disabled && (e.key === 'Enter' || e.key === ' ') && onChange(!checked)}
      style={{
        width: 44, height: 24, borderRadius: 12, flexShrink: 0, marginLeft: 16,
        background: checked ? accent : 'var(--border-strong)',
        position: 'relative', cursor: disabled ? 'not-allowed' : 'pointer',
        transition: 'background 0.2s',
      }}
    >
      <div style={{
        position: 'absolute', top: 2, width: 20, height: 20, borderRadius: '50%',
        background: '#fff', transition: 'transform 0.2s',
        transform: checked ? 'translateX(20px)' : 'translateX(2px)',
        boxShadow: '0 1px 3px rgba(0,0,0,0.4)',
      }} />
    </div>
  </label>
  );
};

// ── Divider ───────────────────────────────────────────────────────────────────

export const Divider: React.FC = () => (
  <div style={{ height: 1, background: 'var(--raised)', margin: '8px 0' }} />
);

// ── Empty State ───────────────────────────────────────────────────────────────

export const EmptyState: React.FC<{ icon?: React.ReactNode; message: string }> = ({
  // Was the "inbox tray" emoji, which renders differently on every OS and
  // cannot inherit currentColor (audit F170/F175).
  icon = <Inbox size={22} strokeWidth={1.5} aria-hidden />,
  message,
}) => (
  <div style={{ textAlign: 'center', padding: '40px 20px', color: 'var(--text-faint)' }}>
    {/* No fontSize: the icon is an SVG sized by its own `size` prop, so a font
        size here reaches nothing — it was what sized the emoji this replaced. */}
    <div style={{ marginBottom: 10 }}>{icon}</div>
    <div style={{ fontSize: 'var(--fs-body)'}}>{message}</div>
  </div>
);

// ── Error State ───────────────────────────────────────────────────────────────

export const ErrorState: React.FC<{ message: string; onRetry?: () => void }> = ({ message, onRetry }) => (
  <div style={{ textAlign: 'center', padding: '32px 20px' }}>
    <div style={{ marginBottom: 8 }}><AlertTriangle size={26} aria-hidden /></div>
    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)', marginBottom: onRetry ? 16 : 0 }}>{message}</div>
    {onRetry && (
      <button onClick={onRetry} style={{
        background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 7,
        color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '6px 14px',
      }}>
        Retry
      </button>
    )}
  </div>
);

// ── Loading Rows ──────────────────────────────────────────────────────────────

export const LoadingRows: React.FC<{ rows?: number }> = ({ rows = 5 }) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} style={{
        height: 40, borderRadius: 6, background: 'var(--raised)',
        animation: 'sa-pulse 1.5s ease-in-out infinite',
        animationDelay: `${i * 0.1}s`,
        opacity: 1 - i * 0.1,
      }} />
    ))}
  </div>
);

// ── Confirm Dialog ────────────────────────────────────────────────────────────

interface ConfirmDialogProps {
  title: string;
  message: string;
  confirmLabel?: string;
  variant?: 'danger' | 'warning';
  /** @deprecated Use variant="danger" instead. Kept for backwards compat. */
  danger?: boolean;
  /**
   * Optional controls shown between the message and the buttons.
   *
   * Added because a confirm that only states a fixed value cannot let the
   * operator change it: the alert-silence dialog said "for 60 minutes" with no
   * way to pick a different number, which is why AlertingSection carried a
   * `setSilenceDuration` that nothing ever called. Every existing call site is
   * unaffected — omit it and the dialog is exactly what it was.
   */
  children?: React.ReactNode;
  onConfirm: () => void;
  onCancel: () => void;
}

export const ConfirmDialog: React.FC<ConfirmDialogProps> = ({
  title, message, confirmLabel = 'Confirm', variant, danger, children, onConfirm, onCancel,
}) => {
  // variant takes precedence; danger=false downgrades to 'warning' for backwards compat
  const resolvedVariant: 'danger' | 'warning' =
    variant ?? (danger === false ? 'warning' : 'danger');
  return (
  <div style={{
    position: 'fixed', inset: 0, zIndex: 9999,
    background: 'rgba(0,0,0,0.7)', backdropFilter: 'blur(4px)',
    display: 'flex', alignItems: 'center', justifyContent: 'center',
  }}>
    <div style={{
      background: 'var(--surface)', border: `1px solid ${resolvedVariant === 'danger' ? 'var(--loss)' : 'var(--warn)'}`,
      borderRadius: 14, padding: '28px 32px', maxWidth: 420, width: '90%',
    }}>
      <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 10 }}>{title}</div>
      <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.6, marginBottom: children ? 16 : 24 }}>{message}</div>
      {children && <div style={{ marginBottom: 24 }}>{children}</div>}
      <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
        <ActionBtn label="Cancel" onClick={onCancel} variant="ghost" />
        <ActionBtn label={confirmLabel} onClick={onConfirm} variant={resolvedVariant === 'danger' ? 'danger' : 'warning'} />
      </div>
    </div>
  </div>
  );
};

// ── Global keyframes (injected once) ─────────────────────────────────────────

export const SAStyles: React.FC = () => (
  <style>{`
    @keyframes sa-spin { to { transform: rotate(360deg); } }
    @keyframes sa-pulse {
      0%, 100% { opacity: 0.6; }
      50% { opacity: 0.3; }
    }
    @keyframes sa-fadein {
      from { opacity: 0; transform: translateY(6px); }
      to   { opacity: 1; transform: translateY(0); }
    }
    .sa-row:hover { background: var(--surface-hover) !important; }
    .sa-tab-btn:hover { background: var(--surface-hover) !important; }
  `}</style>
);
