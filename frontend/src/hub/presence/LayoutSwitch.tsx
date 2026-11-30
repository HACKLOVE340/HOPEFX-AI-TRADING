/**
 * hub/presence/LayoutSwitch.tsx — the Presence tab's layout choice.
 *
 * Three native buttons (World, Stage, Command center) in a labelled group,
 * each with `aria-pressed`, so the choice is keyboard operable (Tab, then
 * Enter/Space) and announced as a toggle. It renders inside the presence world
 * and inside the full-screen stage, because the stage is a fixed dialog that
 * covers the page underneath.
 */

import type { CSSProperties } from 'react';

import type { PresenceLayout } from '../../lib/presenceLayout';

const OPTIONS: ReadonlyArray<{ key: PresenceLayout; label: string }> = [
  { key: 'world', label: 'World' },
  { key: 'stage', label: 'Stage' },
  { key: 'command', label: 'Command center' },
];

export function LayoutSwitch({
  layout,
  onChange,
  style,
}: {
  layout: PresenceLayout;
  onChange: (layout: PresenceLayout) => void;
  style?: CSSProperties;
}) {
  return (
    <div
      role="group"
      aria-label="Presence layout"
      style={{
        display: 'inline-flex',
        gap: 'var(--space-2)',
        padding: 'var(--space-2)',
        borderRadius: 'var(--r-lg)',
        border: '1px solid var(--plane-edge, var(--border))',
        background: 'var(--plane-chamber, var(--surface))',
        ...style,
      }}
    >
      {OPTIONS.map(({ key, label }) => {
        const on = layout === key;
        return (
          <button
            key={key}
            type="button"
            aria-pressed={on}
            onClick={() => { if (!on) onChange(key); }}
            style={{
              minHeight: 32,
              padding: '0 var(--space-10)',
              border: '1px solid transparent',
              borderColor: on ? 'var(--accent)' : 'transparent',
              borderRadius: 'var(--r-md)',
              background: on ? 'var(--accent-soft)' : 'transparent',
              color: on ? 'var(--accent)' : 'var(--plane-ink)',
              fontSize: 'var(--fs-label)',
              cursor: on ? 'default' : 'pointer',
            }}
          >
            {label}
          </button>
        );
      })}
    </div>
  );
}
