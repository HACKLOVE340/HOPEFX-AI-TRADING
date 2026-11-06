# Operating-page test — does a click produce its result here?

Source: `drilldown/drilldown.json` — **7 routes probed, 55 clicks recorded** (content-scoped, superadmin, destructive labels never clicked, sidebar / footer / "WHERE TO NEXT" navigation excluded from the click set).

## Coverage (denominators, so an empty cell is never read as a pass)

| Measure | Count |
|---|---|
| Routes probed | 7 |
| Controls enumerated inside `<main>` (before filters) | 554 |
| Controls eligible after removing chrome and destructive labels | 162 |
| Clicks attempted and measured | 55 |
| Controls skipped (could not be re-found / restored) | 13 |
| Clicks whose recorded label did not match the element actually clicked | 1 |
| Session re-logins required mid-sweep | 0 |

| Skip reason | Controls |
|---|---|
| `absent-on-re-enumerate` | 11 |
| `absent-after-restore` | 2 |

## Outcome of every measured click

| Outcome | Clicks | Share |
|---|---|---|
| **Left the page** (control navigated away) | 20 | 36% |
| Showed its result on the page | 27 | 49% |
| No visible change | 8 | 14% |

## Where the away-clicks sent the user

| Destination | Clicks |
|---|---|
| `/ai-chart` | 3 |
| `/performance` | 3 |
| `/journal` | 2 |
| `/pattern-detector` | 2 |
| `/ab-testing` | 2 |
| `/signals` | 2 |
| `/risk-calculator` | 2 |
| `/terminal` | 1 |
| `/pnl` | 1 |
| `/watchlist` | 1 |
| `/portfolio` | 1 |

| Control label that sent the user away | Clicks |
|---|---|
| AI Charts | 2 |
| Patterns | 2 |
| A/B Test | 2 |
| Signal feed → | 2 |
| Risk Calc | 2 |
| Open AI Chart | 1 |
| Trade Journal | 1 |
| Manual ticket → | 1 |
| TRADES RECORDED — 0 orders · 0 signals in view | 1 |
| Watchlist | 1 |
| Portfolio | 1 |
| Journal | 1 |
| RETURN +0.00% | 1 |
| SHARPE — | 1 |
| SORTINO — | 1 |

## Pages where every measured control left the page

Every click that produced anything navigated the user elsewhere; nothing on the page showed a result in place. This is the reported complaint, measured per page.

| Route | Rendered as | Clicks | Away | No visible change |
|---|---|---|---|---|
| `/replay` | `/replay` | 5 | 4 | 1 |

## Controls that produced no visible change (most common labels)

A control that neither navigates nor changes the page it is on. Some are genuinely disabled or waiting on data (this environment serves several 503s by design — see MC-7); each still has to be justified, because from the user's seat it is a dead button.

| Label | Clicks |
|---|---|
| Open support chat | 3 |
| Generate | 2 |
| Refresh | 1 |
| ▲ BuyB | 1 |
| 1M | 1 |

## Routes that render a different page than their path

| Requested | Rendered |
|---|---|
| `/backtest` | `/ai-strategy` |

## Per-route detail

`Rendered` is the path the route actually displays (an alias renders a different page). `Skipped` counts controls the probe could not re-find or restore — a coverage loss, never a result.

| Route | Rendered as | Controls (all / eligible) | Clicked | In place | Away | No change | Skipped | Re-logins |
|---|---|---|---|---|---|---|---|---|
| `/replay` | `/replay` | 57 / 10 | 5 | 0 | 4 | 1 | 5 | 0 |
| `/backtest` | `/ai-strategy` | 66 / 9 | 5 | 1 | 2 | 2 | 4 | 0 |
| `/ai-strategy` | `/ai-strategy` | 68 / 9 | 5 | 1 | 2 | 2 | 4 | 0 |
| `/bot` | `/bot` | 72 / 17 | 10 | 5 | 4 | 1 | 0 | 0 |
| `/trade` | `/trade` | 88 / 33 | 10 | 7 | 3 | 0 | 0 | 0 |
| `/terminal` | `/terminal` | 96 / 38 | 10 | 7 | 2 | 1 | 0 | 0 |
| `/portfolio` | `/portfolio` | 107 / 46 | 10 | 6 | 3 | 1 | 0 | 0 |

## What this does not claim

- Not every control on every page was clicked: at most ten per route (the priority list), and the skipped counts above are unresolved coverage, not passes.
- Environment: paper account with no orders and no reachable market data, so a control whose result depends on live data can look inert here for reasons unrelated to its design (MC-6, MC-7).
- 'No visible change' means no change in `<main>`'s text, dialogs, rows, canvases or API calls within 5.5 s. A change invisible to those five measures (a colour, a caret) would be missed.
- Clicking was programmatic (`el.click()`), which bypasses pointer-only affordances.

