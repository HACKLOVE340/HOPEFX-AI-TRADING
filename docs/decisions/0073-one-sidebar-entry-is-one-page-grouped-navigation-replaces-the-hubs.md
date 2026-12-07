# 0073. One sidebar entry is one page: grouped navigation replaces the hubs

- Status: accepted
- Date: 2026-12-07
- Decided by: the owner set the rule ("one sidebar entry must be one real
  working page") on 2026-12-07 and told the frontend agent to decide the
  details itself and record them so they can be overturned. The details below
  are that agent's decisions. To overturn one, change it here and in
  `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md` section N.
- Overturns: the hub row in `docs/audit/plans/2026-09-15-frontend-ultra.md`
  ("Hub — Already good"), and the sidebar of 14 rows that opened the
  `/analytics`, `/community`, `/account` and `/operations` hubs
  (`frontend/src/pages/Hub.tsx`).
- Standard: [docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md](../frontend/INSTITUTIONAL_PAGE_STANDARD.md)

## Context

The sidebar showed 14 rows. Five opened a hub page whose only content was
cards linking to other pages. A trader had to click twice to reach a page, and
a page inside a hub could not be seen from the sidebar at all. The owner
rejected this: an institutional terminal lists its workspaces, each one a page.

## Options considered

- **Keep the hubs and add a flyout of their children.** Costs: a click still
  opens a links-only page, and a second navigation level stays.
- **Collapsible labelled groups, every row a page (chosen).** Costs: about 60
  rows instead of 14. Collapsing groups and search keep it usable, and the group
  that holds the current page always stays open.
- **One flat list.** Costs: 60 unlabelled rows with no workspace grouping.

## Decision

- N1. There are ten groups: Trading, Portfolio & Analytics, Risk, Markets &
  Research, Strategy Lab, AI, Community, Account, Operations (admin) and
  Super Admin (superadmin). Groups start expanded, and a collapsed group is
  remembered per browser. The group that holds the current page is always
  open.
- N2. The hub paths redirect: `/analytics` goes to `/performance`, `/community`
  to `/leaderboard`, `/account` to `/profile` and `/operations` to `/admin`.
- N3. `frontend/src/pages/Hub.tsx` is deleted. The `hub` field and `HUBS` are
  removed from `navConfig.ts`.
- N4. `VITE_HUB_ENABLED` no longer hides any sidebar row. Hiding AI Core would
  leave it with no route to it, whereas the hub used to keep it reachable.
- N5. Visibility by role has one rule, `navConfig.ts::itemVisibleToRole`. The
  trader assistant (`/assistant`) is hidden from a superadmin, who has their
  own assistant.

## Consequences

Every routed page is either a sidebar row or on a reasoned exemption list.
`frontend/src/test/sidebar_lists_every_page.test.tsx` enforces this, and it
failed 13 of 15 on the previous tree. A longer sidebar is the cost.
Merge proposals M1 to M6 in the standard would shorten it, each one by merging
pages rather than by hiding them.

## Evidence

`npx vitest run src/test/sidebar_lists_every_page.test.tsx` (in `frontend/`).
`python scripts/frontend_capability_map.py` lists every backend capability with
the page that owns it.
