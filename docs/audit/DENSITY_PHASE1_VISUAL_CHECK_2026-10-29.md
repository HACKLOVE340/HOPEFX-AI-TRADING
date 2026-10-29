# DENSITY phase 1 — visual check of the approved token change

Date: 2026-10-29. Commit under review: `6d139f9` (style(density): page-level literal font sizes move to the approved tokens).

## What changed

Fifteen inline `fontSize` literals in five page-level style objects now read the owner-approved nearest token (9→`--fs-micro`, 14→`--fs-body`, 16→`--fs-value`, 18→`--fs-title`, 20/22→`--fs-head`). Files: `Dashboard.tsx`, `PropFirmTracker.tsx`, `WalkForward.tsx`, `TCADashboard.tsx`, `CustomIndicators.tsx`. Chart-bot components are untouched: their numeric literals feed chart option objects and must stay numeric.

## How it was checked

Two Vite dev servers, one serving the parent commit (`19f633a`) and one serving `6d139f9`. A headless Chromium (Playwright) loaded each gated page at 1280×900, with the same session and the same answers to every `/api` call, so the only difference between the two renders is the CSS. Animations were frozen before capture. Pixel comparison used pixelmatch with threshold 0.

The session was established by seeding the persisted auth store and answering `/api/auth/refresh`, `/api/auth/me` and `/api/auth/csrf-token` in the browser. No repository code was changed for the check. Each capture records its final URL, and the run fails if a page lands on `/login`.

## Results

| Route | Pixels differing | Notes |
|---|---|---|
| `/dashboard` | 214,467 | Header (y<100) and sidebar: 0 differing pixels. All differences are in the main content area. |
| `/prop-firm` | 1,156 | |
| `/walk-forward` | 1,154 | |
| `/tca` | 2,007 | |
| `/indicators` | 37,192 | |

Control: the same code captured twice gives 0 differing pixels (checked on `/dashboard` and `/prop-firm`), so the harness is deterministic and the differences above are caused by the change.

Visual review: the after-render of `/dashboard` renders fully and authenticated. The stat cards, equity panel, positions and signals panels are intact, with no clipping or overflow seen.

## What this does not establish

- The check covers the empty-data state the backend returned to the harness. Pages with real data (positions, prices, signals) were not compared.
- Only `/dashboard` was reviewed by eye. The other four pages were compared numerically, not inspected.
- DENSITY-CANNOT-REACH stays OPEN. About 1,045 spacing values and 184 inline font sizes still need decisions, and the chart-bot components need a chart-aware review.
