# Per-page institutional depth — content-scoped capture

Source: `f41-trade-anatomy.json` (1 captured route entries in this run), superadmin session, content area only (`<main>`). Rubric: `analyze-anatomy.py`; benchmarks: `RESEARCH-notebook.md`.

| Floor | Meaning | Pages failing |
|---|---|---|
| F1 | live data surface (table/canvas/chart in content) | 0 of 1 |
| F2 | >=2 content headings | 0 of 1 |
| F3 | >=3 in-page controls | 0 of 1 |
| F5 | explicit loading/empty/error/denied state | 1 of 1 |
| F4 | drill-down link to a detail route (supplemental) | 0 failing of 1 measured; 0 pending |

Scores (of the 4 historical floors; F4 supplemental, not added to the denominator): 3/4 = 1 page

## Pages, weakest first

| Route | Score (/4) | chars | tbl | canv | charts | btn | inp | links | headings | states | F4 (supplemental) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `/trade` | 3/4 | 2932 | 2 | 0 | 2 | 52 | 9 | 18 | Trade; Where to next | — | True |
