/**
 * Breadcrumb — hierarchical navigation trail with home shortcut and
 * hover states. Supports icons per item.
 */

import React from 'react';
import { Link } from 'react-router-dom';
import { Home, ChevronRight } from 'lucide-react';

export interface BreadcrumbItem {
  label: string;
  href?: string;
  icon?: React.ReactNode;
}

interface BreadcrumbProps {
  items: BreadcrumbItem[];
  style?: React.CSSProperties;
}

export const Breadcrumb: React.FC<BreadcrumbProps> = ({ items, style }) => (
  <nav
    aria-label="Breadcrumb"
    style={{
      display: 'flex',
      alignItems: 'center',
      gap: 'var(--space-4)',
      fontSize: 'var(--fs-body)',
      color: 'var(--text-muted)',
      marginBottom: 'var(--space-10)',
      flexWrap: 'wrap',
      ...style,
    }}
  >
    {/* Home anchor */}
    <Link
      to="/dashboard"
      style={{
        color: 'var(--text-faint)',
        textDecoration: 'none',
        display: 'flex',
        alignItems: 'center',
        gap: 'var(--space-3)',
        transition: 'color 0.15s',
        lineHeight: 1,
      }}
      onMouseEnter={(e) => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
      onMouseLeave={(e) => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
      title="Dashboard"
    >
      {/* Lucide, not the "house" glyph: it renders differently per OS and
          cannot inherit currentColor (audit F170/F175). */}
      <Home size={11} strokeWidth={2} aria-hidden />
    </Link>

    {items.map((item, idx) => {
      const isLast = idx === items.length - 1;
      return (
        <React.Fragment key={idx}>
          <ChevronRight size={11} strokeWidth={2} aria-hidden style={{ color: 'var(--text-faint)', flexShrink: 0 }} />
          {item.href && !isLast ? (
            <Link
              to={item.href}
              // Breadcrumb links were ~16px tall. They appear on most pages, so
              // the target fix lifts all of them (rubric: touch-target-size).
              className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500
                         focus-visible:ring-offset-1 focus-visible:ring-offset-[var(--bg)] rounded"
              style={{
                color: 'var(--text-muted)',
                textDecoration: 'none',
                display: 'inline-flex',
                alignItems: 'center',
                minHeight: 44,
                cursor: 'pointer',
                gap: 'var(--space-4)',
                transition: 'color 0.15s',
              }}
              onMouseEnter={(e) => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
              onMouseLeave={(e) => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-muted)'; }}
            >
              {item.icon && <span style={{ lineHeight: 1, fontSize: 'var(--fs-label)'}}>{item.icon}</span>}
              {item.label}
            </Link>
          ) : (
            <span
              style={{
                color: isLast ? 'var(--text-dim)' : 'var(--text-muted)',
                fontWeight: isLast ? 500 : 400,
                display: 'flex',
                alignItems: 'center',
                gap: 'var(--space-4)',
              }}
            >
              {item.icon && <span style={{ lineHeight: 1, fontSize: 'var(--fs-label)'}}>{item.icon}</span>}
              {item.label}
            </span>
          )}
        </React.Fragment>
      );
    })}
  </nav>
);
