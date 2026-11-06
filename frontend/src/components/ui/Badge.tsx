/**
 * components/ui/Badge.tsx
 * Compact label badge for directions, statuses, and impact levels.
 */

import React from 'react';
import { cn } from '../../lib/utils';

type Variant = 'bull' | 'bear' | 'neutral' | 'high' | 'medium' | 'low' | 'active' | 'expired' | 'default';

interface BadgeProps {
  variant?:   Variant;
  children:   React.ReactNode;
  className?: string;
  dot?:       boolean;
}

const GLASS = 'bg-[linear-gradient(180deg,color-mix(in_srgb,var(--raised)_92%,transparent),var(--sunken))] shadow-[inset_0_1px_0_var(--card-edge)]';
const STYLES: Record<Variant, string> = {
  bull:     `${GLASS} text-[var(--bull)] border-[color-mix(in_srgb,var(--bull)_38%,transparent)]`,
  bear:     `${GLASS} text-[var(--bear)] border-[color-mix(in_srgb,var(--bear)_38%,transparent)]`,
  neutral:  `${GLASS} text-[var(--text-dim)] border-[var(--border)]`,
  high:     `${GLASS} text-loss border-[color-mix(in_srgb,var(--loss)_38%,transparent)]`,
  medium:   `${GLASS} text-warn border-[color-mix(in_srgb,var(--warn)_38%,transparent)]`,
  low:      `${GLASS} text-[var(--accent)] border-[color-mix(in_srgb,var(--accent)_38%,transparent)]`,
  active:   `${GLASS} text-[var(--bull)] border-[color-mix(in_srgb,var(--bull)_38%,transparent)]`,
  expired:  `${GLASS} text-[var(--text-muted)] border-[var(--border)]`,
  default:  `${GLASS} text-[var(--text)] border-[var(--border)]`,
};

export function Badge({ variant = 'default', children, className, dot }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-semibold leading-4',
        'uppercase tracking-wider border backdrop-blur-sm whitespace-nowrap',
        STYLES[variant],
        className,
      )}
    >
      {dot && (
        <span className={cn('w-1 h-1 rounded-full', {
          'bg-[var(--bull)]': variant === 'bull' || variant === 'active',
          'bg-[var(--bear)]': variant === 'bear',
          'bg-warn': variant === 'medium',
          'bg-loss': variant === 'high',
          'bg-[var(--accent)]': variant === 'low',
          'bg-[var(--text-muted)]': variant === 'neutral' || variant === 'expired' || variant === 'default',
        })} />
      )}
      {children}
    </span>
  );
}
