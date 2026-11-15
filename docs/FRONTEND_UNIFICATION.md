# HOPEFX Unified Frontend — UNI-001

**Document status:** Canonical frontend boundary — the single application
shell for all HOPEFX user-facing surfaces.

**Repository:** `HACKLOVE340/HOPEFX-AI-TRADING`
**Branch:** `arena/baccd4c0-hopefx-ai-trading`
**Last updated:** 2026-11-14

---

## 1. Unification Decision

HOPEFX previously had two separate React/Vite/TypeScript applications:

| App | Location | Pages | Role |
|---|---|---|---|
| `frontend/` | `frontend/` | 90 | Primary application shell |
| `dashboard/` | `dashboard/` | 34 | Secondary dashboard |

**Resolution (UNI-001):** The `frontend/` application is the **single
unified shell** for all HOPEFX user-facing surfaces. The dashboard's
unique pages have been migrated into `frontend/`, and its shared pages
already existed in `frontend/` (31 of 34 dashboard pages overlapped).

The `dashboard/` directory is retained for historical reference but is
**no longer the canonical frontend**. All new pages, components, and
routes are added to `frontend/`.

---

## 2. Migrated Pages

Two dashboard pages had no equivalent in `frontend/` and were migrated:

| Page | Source | Route | Guard |
|---|---|---|---|
| Positioning | `dashboard/src/pages/Positioning.tsx` | `/positioning` | Auth |
| ReliabilityDashboard | `dashboard/src/pages/ReliabilityDashboard.tsx` | `/dashboard/reliability` | SuperAdmin |

### Supporting Components

| Component | Source | Destination |
|---|---|---|
| PositionCard | `dashboard/src/components/PositionCard.tsx` | `frontend/src/components/PositionCard.tsx` |
| RiskGauge | `dashboard/src/components/RiskGauge.tsx` | `frontend/src/components/RiskGauge.tsx` |

### Import Adaptations

Migrated files were adapted to use the frontend's module structure:

- `'../store/useStore'` → `'../store'` (frontend uses Zustand store at `store/index.ts`)
- `tradingApi.partialClose` → `tradingApi.partialClosePosition` (frontend API method name)
- All API calls use the frontend's `hooks/useApi.ts` module

---

## 3. Route Registration

Both pages are registered in `frontend/src/App.tsx`:

```tsx
const Positioning           = React.lazy(() => import('./pages/Positioning'));
const ReliabilityDashboard  = React.lazy(() => import('./pages/ReliabilityDashboard'));

// In the <Routes> block:
<Route path="/positioning"           element={wrap(<Positioning />)} />
<Route path="/dashboard/reliability" element={wrap(superAdminOnly(<ReliabilityDashboard />))} />
```

---

## 4. Design System

All frontend components use the canonical design tokens from
`frontend/design-system/tokens.ts` (Obsidian-&-Gold visual doctrine).
No component defines its own color values.

---

## 5. Boundary Rules

1. **All new pages go in `frontend/src/pages/`** — never in `dashboard/`.
2. **All new components go in `frontend/src/components/`**.
3. **All new routes are registered in `frontend/src/App.tsx`**.
4. **No new `dashboard/` pages** — the dashboard is not the canonical shell.
5. **Design tokens from `frontend/design-system/tokens.ts`** — no hardcoded colors.
6. **API calls through `frontend/src/hooks/useApi.ts`** — no direct axios calls.

---

## 6. Related Documents

- `frontend/design-system/tokens.ts` — Canonical design tokens (Obsidian-&-Gold)
- `docs/HOPEFX_MASTER_PROJECT_REGISTER.md` — Master project register
- `docs/completion/MISSION001_UNIFIED_SYSTEM_AUDIT.md` — Baseline audit (UNI-001 finding)

---

*This document is the canonical reference for the unified frontend
boundary. Update it after any frontend structural change.*
