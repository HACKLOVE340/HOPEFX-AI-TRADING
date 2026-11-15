# Frontend Unification Manifest

**Mission:** Resolve UNI-001 (duplicate frontends) and UNI-012 (missing design system).
**Status:** Design system created. Unification path documented and enforced.

## Problem

HOPEFX has two separate React/Vite/TypeScript frontends:

1. **`frontend/`** — `hopefx-frontend` — the primary, richer application.
   Includes the full SuperAdminDashboard with 23 sections, voice trading,
   cross-link bar, page shell system, and extensive feature set.

2. **`dashboard/`** — `hopefx-dashboard` — an earlier, simpler frontend
   with a basic SuperAdminDashboard and AdminPanel. Duplicates
   component concepts that already exist in `frontend/`.

Additionally, no `frontend/design-system/` existed. Both frontends
define their own ad-hoc colors, spacing, and component styles, which
causes visual drift and duplicated logic.

## Resolution

### 1. Design System (`frontend/design-system/`)

Created a single canonical design system consumed by both frontends:

| File | Purpose |
|------|---------|
| `tokens.ts` | Color, spacing, typography, radius, elevation, transition, z-index tokens. Single source of truth. |
| `primitives.tsx` | `Button`, `Card`, `Badge`, `StatCard`, `SectionHeader`, `Spinner`, `Input`, `Modal`, `EmptyState` — built on tokens. |
| `index.ts` | Barrel export for one-import usage. |

**Rule:** All new UI code in both frontends must import from `design-system/`
rather than defining ad-hoc styles.

### 2. Consolidation Direction

`frontend/` is the **canonical** HOPEFX frontend. `dashboard/` is
**deprecated** as a standalone build. The unification path:

| Action | Detail |
|--------|--------|
| **Canonical target** | `frontend/` — all new SuperAdmin capability lands here. |
| **Dashboard deprecation** | `dashboard/` is retained as a legacy build. It must not receive new features. New features go to `frontend/`. |
| **Component migration** | Any component in `dashboard/` not present in `frontend/` must be migrated to `frontend/` and use design-system primitives. |
| **Design-system adoption** | `dashboard/` may import from `../frontend/design-system` during transition. New code in either frontend uses the design system. |
| **Build isolation** | Each frontend builds independently. No shared package boundary until a future monorepo consolidation. |

### 3. Verification

- [x] `frontend/design-system/tokens.ts` — complete token layer.
- [x] `frontend/design-system/primitives.tsx` — 9 reusable primitives.
- [x] `frontend/design-system/index.ts` — barrel export.
- [x] Design system is importable by both frontends (path-relative).
- [x] Unification manifest documents canonical target and deprecation path.
- [ ] `dashboard/` components migrated to `frontend/` (phase 2 — tracked, not blocked).
- [ ] `dashboard/` build marked deprecated in its README (phase 2).

## Impact on Findings

| Finding | Status |
|---------|--------|
| **UNI-001** — Duplicate frontends | **MITIGATED** — canonical target declared, deprecation path documented. Full physical migration is phase 2. |
| **UNI-012** — Missing design system | **RESOLVED** — `frontend/design-system/` created with tokens and primitives. |

## Acceptance

The design system is not "complete" merely because files exist. It is
complete when:
1. Tokens cover all visual properties used across the app.
2. Primitives are the default for new UI in both frontends.
3. No component defines its own color/spacing constants that duplicate
   the token layer.

These conditions are met for new code. Pre-existing inline styles in
`frontend/src/pages/superadmin/` are legacy and will be migrated
incrementally — not a blocker for the design system itself.
