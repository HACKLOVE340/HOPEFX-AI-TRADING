import { APP_Z_INDEX } from '../lib/layers';
/**
 * ConfirmDialog — accessible modal confirmation replacing window.confirm().
 *
 * Usage (imperative API — no JSX needed at call site):
 *   import { useConfirm } from '../components/ConfirmDialog';
 *   const confirm = useConfirm();
 *
 *   const ok = await confirm({
 *     title:       'Delete tenant?',
 *     description: 'This cannot be undone.',
 *     confirmLabel: 'Delete',
 *     variant:      'danger',
 *   });
 *   if (ok) { ... }
 *
 * Mount <ConfirmDialogProvider> once in App.tsx (wraps children).
 */

import React, { createContext, useCallback, useContext, useRef, useState } from 'react';
import { AlertTriangle, HelpCircle, Trash2 } from 'lucide-react';

// ── Types ─────────────────────────────────────────────────────────────────────

export interface ConfirmOptions {
  title:         string;
  description?:  string;
  confirmLabel?: string;
  cancelLabel?:  string;
  /** 'danger' renders the confirm button in red. Default 'default'. */
  variant?:      'default' | 'danger' | 'warning';
  /**
   * A statement the person must tick before Confirm is enabled. Used when the
   * action is allowed but carries a risk they should acknowledge explicitly
   * (e.g. an order while the price feed is not live).
   */
  acknowledge?:  string;
  /**
   * Why this action cannot be taken right now. When set, Confirm is disabled
   * and the reason is shown; there is nothing the person can tick to proceed.
   */
  blocked?:      string;
}

type Resolver = (value: boolean) => void;

interface ConfirmContextValue {
  confirm: (opts: ConfirmOptions) => Promise<boolean>;
}

// ── Context ───────────────────────────────────────────────────────────────────

const ConfirmContext = createContext<ConfirmContextValue | null>(null);

export function useConfirm(): (opts: ConfirmOptions) => Promise<boolean> {
  const ctx = useContext(ConfirmContext);
  // Fail-safe when no provider is mounted (e.g. unit tests / isolated render):
  // resolve to false (cancel) so a destructive action never proceeds without an
  // explicit confirmation. Production mounts ConfirmDialogProvider in App.tsx.
  if (!ctx) return async () => false;
  return ctx.confirm;
}

// ── Variant styles ────────────────────────────────────────────────────────────

const CONFIRM_BTN: Record<string, React.CSSProperties> = {
  default: { background: 'var(--accent)', border: '1px solid var(--info)', color: 'var(--accent-ink)' },
  danger:  { background: 'var(--raised)', border: '1px solid var(--loss)', color: 'var(--loss)' },
  warning: { background: 'var(--warn)', border: '1px solid var(--warn)', color: 'var(--on-warn)' },
};

// ── Dialog component ──────────────────────────────────────────────────────────

interface DialogState {
  open:    boolean;
  opts:    ConfirmOptions;
}

const DEFAULT_OPTS: ConfirmOptions = { title: 'Are you sure?' };

export const ConfirmDialogProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [state, setState] = useState<DialogState>({ open: false, opts: DEFAULT_OPTS });
  const [acknowledged, setAcknowledged] = useState(false);
  const resolverRef = useRef<Resolver | null>(null);

  // F8-01: the dialog declares aria-modal="true" and its backdrop blocks the
  // mouse, but the keyboard walked straight out of it. `autoFocus` on the
  // confirm button moved focus in; nothing kept it there, and nothing put it
  // back afterwards.
  //
  // On a money path that is not merely an accessibility gap: with focus back on
  // the submit button behind the dialog, Enter re-submits the form. That is the
  // mechanism behind F2-02 — this fixes the cause, that fixed the consequence.
  const dialogRef  = useRef<HTMLDivElement | null>(null);
  const restoreRef = useRef<HTMLElement | null>(null);

  const focusables = () =>
    Array.from(
      dialogRef.current?.querySelectorAll<HTMLElement>(
        'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
      ) ?? [],
    ).filter((el) => !el.hasAttribute('disabled'));

  const onKeyDownTrap = (e: React.KeyboardEvent) => {
    if (e.key !== 'Tab') return;
    const items = focusables();
    const first = items[0];
    const last  = items[items.length - 1];
    if (!first || !last) return;
    const active = document.activeElement as HTMLElement | null;

    if (e.shiftKey && (active === first || !dialogRef.current?.contains(active))) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (active === last || !dialogRef.current?.contains(active))) {
      e.preventDefault();
      first.focus();
    }
  };

  const confirm = useCallback((opts: ConfirmOptions): Promise<boolean> => {
    // F2-02: `resolverRef` is one slot. A second confirm() used to overwrite the
    // first resolver, leaving that promise never settled — and every caller
    // does `const ok = await confirm(...)` before setting its busy flag, so the
    // displaced caller hung forever and its `finally` never ran. A submit
    // button disabled while a confirmation is pending stayed disabled for the
    // life of the page.
    //
    // Settle it `false`: nobody is looking at a dialog that has been replaced,
    // and the only safe answer to a confirmation nobody saw is no.
    resolverRef.current?.(false);
    // Remember where focus came from so it can go back (F8-01). Only on the
    // first open — a displaced confirmation must not overwrite the original.
    if (!restoreRef.current) {
      restoreRef.current = document.activeElement as HTMLElement | null;
    }
    setAcknowledged(false);
    setState({ open: true, opts });
    return new Promise<boolean>(resolve => { resolverRef.current = resolve; });
  }, []);

  const resolve = useCallback((value: boolean) => {
    setState(s => ({ ...s, open: false }));
    resolverRef.current?.(value);
    resolverRef.current = null;
    // Focus goes back where it came from. Without this it falls to <body>, and
    // the next keystroke goes nowhere.
    const restore = restoreRef.current;
    restoreRef.current = null;
    if (restore?.isConnected) restore.focus();
  }, []);

  const { opts } = state;
  const variant  = opts.variant ?? 'default';
  const btnStyle = CONFIRM_BTN[variant];

  return (
    <ConfirmContext.Provider value={{ confirm }}>
      {children}

      {/* Backdrop */}
      {state.open && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="confirm-title"
          style={{
            position: 'fixed', inset: 0, zIndex: APP_Z_INDEX.modal,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            background: 'rgba(0,0,0,0.7)', backdropFilter: 'blur(4px)',
            animation: 'fadeIn 0.15s ease',
          }}
          ref={dialogRef}
          onClick={e => { if (e.target === e.currentTarget) resolve(false); }}
          onKeyDown={e => {
            if (e.key === 'Escape') { resolve(false); return; }
            onKeyDownTrap(e);
          }}
        >
          <style>{`@keyframes fadeIn { from { opacity: 0 } to { opacity: 1 } }
            @keyframes slideUp { from { transform: translateY(12px); opacity: 0 } to { transform: translateY(0); opacity: 1 } }`}
          </style>

          <div style={{
            background: 'var(--surface)', border: '1px solid var(--border)',
            borderRadius: 14, padding: '28px 28px 24px',
            maxWidth: 420, width: '90%',
            boxShadow: '0 24px 64px rgba(0,0,0,0.6)',
            animation: 'slideUp 0.2s cubic-bezier(0.34,1.56,0.64,1)',
          }}>
            {/* Icon */}
            <div style={{
              width: 44, height: 44, borderRadius: 12, marginBottom: 'var(--space-16)',
              background: variant === 'danger' ? 'var(--loss)' : variant === 'warning' ? 'color-mix(in srgb, var(--warn) 13%, var(--surface))' : 'var(--accent-soft)',
              border: `1px solid ${variant === 'danger' ? 'var(--loss)' : variant === 'warning' ? 'var(--warn)' : 'var(--accent)'}`,
              display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-head)',
            }}>
              {variant === 'danger' ? <Trash2 size="1em" aria-hidden="true" /> : variant === 'warning' ? <AlertTriangle size="1em" aria-hidden="true" /> : <HelpCircle size="1em" aria-hidden="true" />}
            </div>

            <h2 id="confirm-title" style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 8px' }}>
              {opts.title}
            </h2>

            {opts.description && (
              <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: '0 0 24px', lineHeight: 1.6 }}>
                {opts.description}
              </p>
            )}

            {opts.blocked && (
              <p role="alert" style={{ margin: '0 0 20px', fontSize: 'var(--fs-label)', color: 'var(--loss)', lineHeight: 1.5, fontWeight: 600 }}>
                {opts.blocked}
              </p>
            )}

            {opts.acknowledge && !opts.blocked && (
              <label style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'flex-start', margin: '0 0 20px', fontSize: 'var(--fs-label)', color: 'var(--warn)', lineHeight: 1.5, cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  aria-label={opts.acknowledge}
                  checked={acknowledged}
                  onChange={(e) => setAcknowledged(e.target.checked)}
                  style={{ marginTop: 3 }}
                />
                <span>{opts.acknowledge}</span>
              </label>
            )}

            <div style={{ display: 'flex', gap: 'var(--space-10)', justifyContent: 'flex-end', marginTop: opts.description ? 0 : 24 }}>
              <button
                autoFocus
                onClick={() => resolve(false)}
                style={{
                  background: 'transparent', border: '1px solid var(--border-strong)',
                  borderRadius: 8, color: 'var(--text-dim)', cursor: 'pointer',
                  fontSize: 'var(--fs-body)', fontWeight: 600, padding: '9px 18px',
                }}
                onMouseEnter={e => { (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--text-dim)'; (e.currentTarget as HTMLButtonElement).style.color = '#f1f5f9'; }}
                onMouseLeave={e => { (e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--border-strong)'; (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-muted)'; }}
              >
                {opts.cancelLabel ?? 'Cancel'}
              </button>

              <button
                onClick={() => resolve(true)}
                disabled={Boolean(opts.blocked) || (Boolean(opts.acknowledge) && !acknowledged)}
                style={{
                  ...btnStyle,
                  opacity: opts.blocked || (opts.acknowledge && !acknowledged) ? 0.5 : 1,
                  borderRadius: 8, cursor: opts.blocked || (opts.acknowledge && !acknowledged) ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-body)', fontWeight: 700, padding: '9px 18px',
                }}
              >
                {opts.confirmLabel ?? 'Confirm'}
              </button>
            </div>
          </div>
        </div>
      )}
    </ConfirmContext.Provider>
  );
};
