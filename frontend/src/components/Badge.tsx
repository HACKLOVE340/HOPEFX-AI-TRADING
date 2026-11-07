/**
 * Badge — small status/label pill.
 *
 * Variants: success | warning | danger | info | neutral
 */

import React from 'react';

export type BadgeVariant = 'success' | 'warning' | 'danger' | 'info' | 'neutral';

export interface BadgeProps {
  variant?: BadgeVariant;
  children: React.ReactNode;
  style?: React.CSSProperties;
  className?: string;
}

const VARIANT_STYLES: Record<BadgeVariant, React.CSSProperties> = {
  success: { background: 'color-mix(in srgb, var(--gain) 13%, var(--surface))', color: 'var(--gain)', border: '1px solid rgb(var(--gain-rgb) / 0.3)' },
  warning: { background: 'color-mix(in srgb, var(--warn) 13%, var(--surface))', color: 'var(--warn)', border: '1px solid rgb(var(--warn-rgb) / 0.3)' },
  danger:  { background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', color: 'var(--loss)', border: '1px solid rgb(var(--loss-rgb) / 0.3)' },
  info:    { background: 'color-mix(in srgb, var(--link) 15%, var(--surface))',  color: 'var(--link)', border: '1px solid rgb(var(--link-rgb) / 0.3)' },
  neutral: { background: 'rgb(var(--slate-400-rgb) / 0.15)', color: 'var(--text-dim)', border: '1px solid rgb(var(--slate-400-rgb) / 0.3)' },
};

export const Badge: React.FC<BadgeProps> = ({ variant = 'neutral', children, style, className }) => (
  <span
    className={className}
    style={{
      display: 'inline-flex',
      alignItems: 'center',
      borderRadius: 4,
      fontSize: 'var(--fs-label)',
      fontWeight: 600,
      letterSpacing: 0.3,
      padding: '2px 7px',
      textTransform: 'uppercase',
      whiteSpace: 'nowrap',
      ...VARIANT_STYLES[variant],
      ...style,
    }}
  >
    {children}
  </span>
);
