/**
 * ds/RelatedPages.tsx — the footer that ends a page with somewhere to go.
 *
 * Why this exists: 31 of 82 routes have ZERO outbound links in their content
 * area (audit F188/F196). A user who lands on /watchlist, /signals, /backtest
 * or /terminal can only leave via the sidebar — there is no "see the trades
 * behind this", no next step. Professional apps chain screens together.
 *
 * Deliberately a nav landmark with a label, so it is skippable and does not
 * pollute the reading order of the page's real content.
 */

import React from 'react';
import { Link } from 'react-router-dom';
import { useClaimRelatedSlot } from './system/RelatedContext';
import type { LucideIcon } from 'lucide-react';
import { ArrowRight } from 'lucide-react';

export interface RelatedLink {
  to: string;
  label: string;
  /** What the destination answers — the reason to click, not a restatement. */
  hint: string;
  icon?: LucideIcon;
}

/**
 * Owner decision (2026-10-21): the "Where to next" block is not shown on any
 * page. The component itself still works; the shell and PageSurface read this
 * flag before placing it. Set to true to bring the footer back everywhere.
 */
export const SHOW_WHERE_TO_NEXT = false;

export const RelatedPages: React.FC<{ links: RelatedLink[]; title?: string }> = ({
  links, title = 'Where to next',
}) => {
  // Tell PageSurface this page handles its own footer, so the derived fallback
  // stands down. A page that renders no links does NOT claim the slot: it is
  // still a dead end, and the fallback is exactly what it needs.
  useClaimRelatedSlot(SHOW_WHERE_TO_NEXT && links.length > 0);
  if (!SHOW_WHERE_TO_NEXT || links.length === 0) return null;
  return (
    <nav aria-label={title} className="mt-4">
      <h2 className="mb-2 px-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
        {title}
      </h2>
      <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {links.map((l) => (
          // Destination AND label — see CrossLinkBar. `to` alone is not unique
          // once a page passes two `extra` links that share a destination, and a
          // repeated key leaves a stale duplicate behind on the next re-render.
          <li key={`${l.to}|${l.label}`}>
            <Link
              to={l.to}
              className="group flex min-h-[44px] items-center gap-3 rounded-lg border
                         border-[var(--border)] bg-[var(--surface)] px-3 py-2.5 cursor-pointer
                         transition-colors duration-150 hover:border-[var(--border-strong)] hover:bg-[var(--raised)]
                         focus-visible:outline-none focus-visible:ring-2
                         focus-visible:ring-sky-500 focus-visible:ring-offset-2
                         focus-visible:ring-offset-[var(--bg)]"
            >
              {l.icon && (
                <span aria-hidden className="shrink-0 text-[var(--text-muted)] transition-colors group-hover:text-sky-400">
                  <l.icon size={15} strokeWidth={1.75} />
                </span>
              )}
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-[var(--text)]">{l.label}</span>
                <span className="block truncate text-[11.5px] text-[var(--text-muted)]">{l.hint}</span>
              </span>
              <ArrowRight
                size={13} strokeWidth={2} aria-hidden
                className="shrink-0 text-[var(--text-faint)] transition-colors group-hover:text-sky-400"
              />
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
};
