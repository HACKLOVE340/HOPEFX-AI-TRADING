/**
 * CrossLinkBar — footer navigation strip linking to related pages.
 * Renders a horizontal row of pill-shaped links at the bottom of a page.
 */

import React from 'react';
import { Link } from 'react-router-dom';
import type { LucideIcon } from 'lucide-react';

export interface CrossLink {
  label: string;
  href: string;
  /**
   * Lucide component preferred. A string is a legacy emoji call site: emoji
   * render differently on every OS and cannot inherit `currentColor`, so they
   * ignore the link's own hover and active colour (audit F170/F175).
   */
  icon?: LucideIcon | string;
  color?: string;
}

export interface CrossLinkBarProps {
  links: CrossLink[];
  title?: string;
  style?: React.CSSProperties;
  className?: string;
}

export const CrossLinkBar: React.FC<CrossLinkBarProps> = ({ links, title, style, className }) => (
  <div
    className={className}
    style={{
      borderTop: '1px solid var(--border, var(--border))',
      paddingTop: 'var(--space-16)',
      marginTop: 'var(--space-8)',
      ...style,
    }}
  >
    {title && (
      <div style={{
        fontSize: 'var(--fs-micro)', fontWeight: 700, color: 'var(--text-faint)',
        textTransform: 'uppercase', letterSpacing: '0.08em',
        marginBottom: 'var(--space-10)',
      }}>
        {title}
      </div>
    )}
    <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
      {links.map((link) => (
        <Link
          // Keyed on destination AND label. `href` alone is not unique: a bar
          // may legitimately offer two routes to one page (Settings, and the
          // API-keys tab of Settings). Measured, not assumed: on first mount
          // React renders both, and on a re-render that reorders the list it
          // DUPLICATES the shared key — a three-link bar becomes four anchors
          // with a stale pill left behind, in the wrong order. Found at runtime
          // on /2fa-setup, which listed '/settings' twice.
          key={`${link.href}|${link.label}`}
          to={link.href}
          // 44px minimum target (rubric: touch-target-size, CRITICAL). These
          // pills were ~26px tall and appear at the foot of most pages, so the
          // fix lifts every page using the bar rather than one.
          className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500
                     focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--bg)]"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 'var(--space-5)',
            minHeight: 44,
            cursor: 'pointer',
            padding: '0 14px',
            background: link.color ? `${link.color}12` : 'transparent',
            border: `1px solid ${link.color ? `${link.color}30` : 'var(--raised)'}`,
            borderRadius: 8,
            color: link.color ?? 'var(--text-faint)',
            fontSize: 'var(--fs-body)',
            fontWeight: 500,
            textDecoration: 'none',
            transition: 'border-color 0.15s, color 0.15s, background 0.15s',
          }}
          onMouseEnter={(e) => {
            const el = e.currentTarget as HTMLAnchorElement;
            el.style.borderColor = link.color ? `${link.color}60` : 'var(--border-strong)';
            el.style.color = link.color ?? 'var(--text-faint)';
          }}
          onMouseLeave={(e) => {
            const el = e.currentTarget as HTMLAnchorElement;
            el.style.borderColor = link.color ? `${link.color}30` : 'var(--border-strong)';
            el.style.color = link.color ?? 'var(--text-faint)';
          }}
        >
          {link.icon && (
            typeof link.icon === 'string'
              ? <span style={{ fontSize: 'var(--fs-body)'}}>{link.icon}</span>   /* legacy emoji */
              : React.createElement(link.icon, { size: 14, strokeWidth: 1.75, 'aria-hidden': true })
          )}
          {link.label}
        </Link>
      ))}
    </div>
  </div>
);
