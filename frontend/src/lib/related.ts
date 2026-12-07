/**
 * Where to go next, derived rather than hand-authored.
 *
 * 40 of 74 pages end in nothing: no outbound link anywhere in the content
 * area, so a reader who lands on one can only leave by the sidebar. That is
 * what makes a large product feel like a set of unconnected screens — each
 * page is a cul-de-sac, and the only way to discover the page that answers
 * your next question is to already know its name.
 *
 * Writing 74 lists by hand would fix it once and rot immediately: a new page
 * appears in nobody's list, and a renamed one leaves a broken link behind.
 * So the relationships come from `navConfig.ts`, which already knows what
 * exists, who owns it and what unlocks it:
 *
 *   1. its siblings — the pages in the same sidebar group, which answer
 *      adjacent questions (there are no hub pages any more: one sidebar
 *      entry is one page, owner 2026-12-07);
 *   2. the explicit extras a page passes, which take priority because a
 *      hand-picked link is a statement about meaning and a derived one is a
 *      statement about filing.
 *
 * Siblings are capped and rotated by the current path rather than always
 * showing the first three, so a group of fifteen does not surface the same
 * three on every page of a group.
 */

import { NAV_GROUPS, NAV_ITEMS } from '../components/sidebar/navConfig';
import { NAV_DESCRIPTIONS } from '../components/sidebar/navDescriptions';
import type { RelatedLink } from '../components/RelatedPages';

/** How many derived links to show. Three fills one row and reads as a choice. */
const SIBLINGS = 3;

function toLink(path: string, label: string, icon?: RelatedLink['icon']): RelatedLink {
  return {
    to: path,
    label,
    // The hint is the reason to click. Falling back to the label would restate
    // it, which is the sidebar's problem again in a different place.
    hint: NAV_DESCRIPTIONS[path] ?? 'Open this page.',
    icon,
  };
}

export function relatedFor(pathname: string, extra: readonly RelatedLink[] = []): RelatedLink[] {
  const out: RelatedLink[] = [...extra];
  const seen = new Set<string>([pathname, ...out.map((l) => l.to)]);

  /**
   * The nav item this path belongs to.
   *
   * Longest prefix, not exact match. A detail page like `/positions/P-8841`
   * is in no nav item and never will be, and an exact match left it deriving
   * nothing — so the one kind of page most likely to be a leaf was the one
   * kind that stayed a dead end. Prefix matching gives it its parent's
   * neighbourhood.
   */
  const self = NAV_ITEMS.filter(
    (i) => pathname === i.path || pathname.startsWith(`${i.path}/`),
  ).sort((a, b) => b.path.length - a.path.length)[0];

  // Siblings. Rotated by where we are, so a group does not show the same
  //    three pages on every one of them.
  const pool = NAV_ITEMS.filter(
    (i) =>
      !seen.has(i.path) &&
      !i.adminOnly &&
      !i.superAdminOnly &&
      i.group === self?.group,
  );

  if (pool.length > 0) {
    const start = Math.abs(hash(pathname)) % pool.length;
    for (let n = 0; n < pool.length && out.length < SIBLINGS + extra.length + 1; n += 1) {
      // Bound-then-check rather than a non-null assertion: the repo's type
      // contract (#38) keeps noUncheckedIndexedAccess honest, and an index
      // that "cannot" be out of range is exactly the one that is after a
      // later edit changes the loop bound.
      const item = pool[(start + n) % pool.length];
      if (!item || seen.has(item.path)) continue;
      out.push(toLink(item.path, item.label, item.icon));
      seen.add(item.path);
    }
  }

  /**
   * Nothing matched: a page outside the nav tree entirely.
   *
   * The first page of each member-visible group is always a correct answer —
   * it is where that part of the desk starts — and "somewhere sensible" beats
   * the cul-de-sac this module exists to remove. Operations and Super Admin
   * are excluded because most readers cannot open them.
   */
  if (out.length === 0) {
    for (const group of NAV_GROUPS) {
      const head = NAV_ITEMS.find((i) => i.group === group.id && !i.adminOnly && !i.superAdminOnly);
      if (!head || seen.has(head.path)) continue;
      out.push(toLink(head.path, head.label, head.icon));
      seen.add(head.path);
    }
  }

  return out;
}

/** Stable across reloads, so a page's footer does not reshuffle on refresh. */
function hash(s: string): number {
  let h = 0;
  for (let i = 0; i < s.length; i += 1) h = (h * 31 + s.charCodeAt(i)) | 0;
  return h;
}
