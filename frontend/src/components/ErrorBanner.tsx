/**
 * ErrorBanner — inline error / warning / info alert strip.
 */

import React from 'react';
import { AlertTriangle, Check, Info, X } from 'lucide-react';
type Level = 'error' | 'warning' | 'info' | 'success';

export interface ErrorBannerProps {
  level?: Level;
  message: string;
  onDismiss?: () => void;
  style?: React.CSSProperties;
  className?: string;
}

const LEVEL_STYLES: Record<Level, { bg: string; border: string; color: string; icon: React.ReactNode }> = {
  error:   { bg: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: 'rgb(var(--loss-rgb) / 0.3)', color: 'var(--loss)', icon: <X size={16} aria-hidden /> },
  warning: { bg: 'color-mix(in srgb, var(--warn) 10%, var(--surface))',  border: 'rgb(var(--warn-rgb) / 0.3)',  color: 'var(--warn)', icon: <AlertTriangle size={16} aria-hidden /> },
  info:    { bg: 'color-mix(in srgb, var(--link) 10%, var(--surface))',  border: 'rgb(var(--link-rgb) / 0.3)',  color: 'var(--link)', icon: <Info size={16} aria-hidden /> },
  success: { bg: 'color-mix(in srgb, var(--gain) 10%, var(--surface))',  border: 'rgb(var(--gain-rgb) / 0.3)',  color: 'var(--gain)', icon: <Check size={16} aria-hidden /> },
};

export const ErrorBanner: React.FC<ErrorBannerProps> = ({
  level = 'error',
  message,
  onDismiss,
  style,
  className,
}) => {
  const ls = LEVEL_STYLES[level];
  return (
    <div
      role="alert"
      className={className}
      style={{
        alignItems: 'center',
        background: ls.bg,
        border: `1px solid ${ls.border}`,
        borderRadius: 8,
        color: ls.color,
        display: 'flex',
        fontSize: 'var(--fs-body)',
        gap: 'var(--space-8)',
        padding: '10px 14px',
        ...style,
      }}
    >
      <span style={{ flexShrink: 0, fontWeight: 700 }}>{ls.icon}</span>
      <span style={{ flex: 1 }}>{message}</span>
      {onDismiss && (
        <button
          onClick={onDismiss}
          aria-label="Dismiss"
          style={{
            background: 'transparent',
            border: 'none',
            color: ls.color,
            cursor: 'pointer',
            fontSize: 'var(--fs-body)',
            lineHeight: 1,
            opacity: 0.7,
            padding: 'var(--space-2)',
          }}
        >
          <X size="1em" aria-hidden />
        </button>
      )}
    </div>
  );
};
