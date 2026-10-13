# WP-07 step 3 — the evidence inspector (review surface)

Throwaway, read-only. One self-contained page: `evidence-inspector.html` (no server, no build, no
network). Delete or absorb it after the verdict — no prototype route, control or mock adapter may
survive into production code.

The question this surface exists to answer is **not** "does the inspector look right". It is:

> When an operator clicks a blotter row and asks *where did this number come from*, what container
> should the answer open in, what must it show, and what must it refuse to invent?

## Compact working brief

```text
Goal:        click a record, walk its evidence (order → risk decision → fills → costs → position → ledger) and cite every number.
Human/feel:  an operator or superadmin under time pressure who must be able to say "that figure came from there" without leaving the page.
Entry/exit:  the blotter row ("Inspect") and a workspace panel's peek; exits are "back to the record you came from" (exact row, focus restored) and the deep-linked URL.
System:      the existing shell, tokens and density ladder (frontend/src/index.css, 28/40/52 rows); no new engine, no new store, no new component library.
Signature:   a provenance spine — every figure carries a hairline source chip that opens its endpoint, fetch time and freshness state; a figure without a source is not allowed on the page.
Feedback:    motion only to explain continuity (drawer slide, inline hop reveal); haptics annotated, browser-untested; reduced motion swaps travel for immediate state change.
Rejecting:   a "detail page" that is a prettier dump with uncited numbers; a second column/view store for the inspector to disagree with the blotter's.
Variants:    operator (trader scope) vs superadmin (adds the cross-account read); the drawer variant from a workspace plane; the record that never filled.
```

## State and transition map

`⊘` = the platform cannot answer this today; the hop is rendered as unrecorded, with the reason and the
obligation, never as a zero. `N/A` = the state cannot apply, with the reason.

| From | Trigger | Guard or input | To | Container | Feedback | Recovery or exit |
|---|---|---|---|---|---|---|
| Blotter row | Activate **Inspect** (`a[href]`) | the row's id | Order hop, loading | Route (page) | light haptic; no motion | Back to the row (focus restored) |
| Workspace plane | Activate a panel's record cell | the panel's scope | Order hop, loading | Drawer (peek) | selection haptic | Esc, outside click, or its own close |
| Loading | Response 200 | record present | Order hop, measured | Same container | none | — |
| Loading | Response 404 | id not this account's | `not yours` | Same container, in place | warning | "back to my orders" |
| Loading | Response 503 | store unreadable | `unreadable` — *not* `not found` | Same container | warning | retry (named attempt) |
| Loading | No response / timeout | — | `still reading` after N ms, then `unavailable` | Same container | warning | retry; the chain keeps the hops it has |
| Order hop | Activate a hop chip | — | Hop detail, inline (progressive disclosure) | Inline | none (content, not travel) | collapse; the rail keeps position |
| Any hop | Activate a source chip | — | Endpoint, fetched-at, freshness, "resolves: yes" | Popover (anchored) | none | Esc / outside click |
| Hop `risk decision` | — | ⊘ **no per-order record exists** | Unrecorded panel: gate names, what is *not* claimed, the obligation | Inline | none | the proposed shape is a separate scene |
| Hop `fills` | One venue reported no fee | — | Row `—` + "the venue did not report a fee" | Inline | none | — |
| Hop `costs` | Trade not closed yet | — | `commission not measured yet` | Inline | none | — |
| Hop `position` | Order never filled (cancelled) | — | `N/A: nothing filled, so no position exists` | Inline | none | — |
| Hop `ledger` | Row activated | row id | That record's own route | Route | none | return state preserved |
| Any hop | **Back to the record you came from** | `?from=` + row | Blotter row, focused and visible | Route | light haptic | — |
| Drawer | Drag/click outside | — | Closes; the plane's arrangement is untouched | — | none | reopening restores the same hop |
| Drawer | Esc | — | Closes; focus returns to the opener | — | none | — |
| Any | `prefers-reduced-motion` | — | No travel; opacity only | — | none | — |
| Exit | Leave the inspector | — | Blotter / plane, with its filter and view state intact | — | — | — |
| Modal / Sheet | — | — | `N/A: nothing in this flow is a brief blocking decision, and there is no form to fill` | — | — | — |

## Container architecture — the decision under review

| Container | Chosen for | Why | Rejected alternative |
|---|---|---|---|
| **Page (route)** | the record's durable home: `/orders/:id`, `/positions/:id`, `/alerts/:id`, `/journal/:id` | A record's evidence must be linkable, bookmarkable, shareable to an incident, and reachable after a reload; a drawer cannot be any of those. The audit's C11 asks for a durable route. | The drawer as the only container — it loses the URL |
| **Inline** | the hop detail | Progressive disclosure: the rail shows the chain at a glance, one hop opens in place. The seat count never moves, so the reader keeps the shape of the whole assertion. | One page per hop (six navigations to answer one question) |
| **Popover** | the source chip on every figure | The provenance answer is two lines and belongs *to its anchor*; the anchor must stay visible while it is read. | A tooltip (unfocusable, unreadable to SR) or a modal (loses the anchor) |
| **Drawer** | a peek from a workspace plane | The arrangement is the operator's context; navigating away from it to answer a question destroys what they were doing. Non-modal: the plane stays operable, so the peek is a read, not a mode. | A route navigation from the plane (loses the arrangement) |
| **Modal** | — | `N/A` | Nothing here blocks: there is no write, no confirmation, no form |
| **Sheet** | — | `N/A` | No mobile-native form or thumb-reach action exists in this flow |

**One content component, both containers.** The route and the drawer render the *same* chain model, so
they cannot disagree about an order — and the harness checks exactly that, by comparing the figure set
from both containers for the same record.

**Return state.** The URL carries `?from=<origin path>[&row=<record id>]`. The origin is rendered as a
named breadcrumb ("orders · filtered to EURUSD · row o-8843"), not as "Back", so the reader knows where
they are going before they go. The return trip focuses the *row's own* Inspect link, not the top of the
page, and the live region announces it.

## What the chain can and cannot answer today (measured against the code)

| Hop | Source | Today |
|---|---|---|
| Order | `GET /api/trading/orders/{order_id}` (step 2, `8bf3d85`) | measured |
| **Risk decision** | — | ⊘ **nothing is retrievable per order.** The pre-trade gates run inside `POST /api/trading/orders` (`_apply_risk_checks` → standard `RiskManager` check, then the CVaR gate) and their outcome is logged, not attached to the order. A permitted order and a refused one leave the same shape of record. |
| Fills | `GET /api/transparency/orders/{order_id}`, `/api/transparency/audit?order_id=` | measured (`slippage`, `slippage_cost`, `latency_ms`, `fill_ratio`, `broker`) |
| Costs | fills' `slippage_cost`; the trade's `commission`/`swap` (`trades` table) | slippage measured; commission measured **only once the trade closes** |
| Position / P&L | the position read | measured; `N/A` when nothing filled |
| Ledger | `GET /api/transparency/audit?order_id=` | measured; and it records what it records — it does not carry the risk hop |
| Provenance | `GET /api/evidence/panels/{panel_id}` (WP-08, landed) | measured; per-request resolution and a named `not_claimed` basis when no probe exists |

The unrecorded hop is the finding this surface is built around: **a pre-trade gate whose decision cannot
be produced afterwards cannot be reviewed, disputed or evidenced.** The surface shows today's truth and,
in a separate clearly-labelled scene, the *proposed* shape the build would record (gate, decision,
reason, inputs hash, timestamp, and who the operator was) — so the verdict can accept or reject the
clause rather than discover it later.

## Motion and haptics

| Trigger | Target | Duration | Easing | Enter / exit | Interruption | Reduced motion |
|---|---|---|---|---|---|---|
| Hop activated | inline hop detail | 160 ms | `cubic-bezier(.2,.8,.2,1)` | max-height + opacity; exit reverses | a second activation retargets to the new hop | immediate opacity, no travel |
| Source chip activated | popover | 120 ms | ease-out | 4 px rise + opacity | re-anchor on scroll; Esc closes | immediate |
| Drawer opened | drawer | 220 ms | ease-out | translateX(16 px) + opacity | closes mid-flight without snapping | immediate, no travel |
| Drawer closed | focus | 0 ms | — | focus ring appears on the opener | — | unchanged |
| Density changed | table + rail | 0 ms | — | no motion (a reading preference is not an animation) | — | unchanged |

Haptics (annotated in the rail; the browser never vibrates, and **no native haptic is verified here**):
`light` on opening a record, `selection` on a hop or density change, `warning` on 404/503 and on the
unrecorded-hop chip, `success` on nothing — this flow completes no goal, it is a read.

## Mocks and proof boundary

* All data is local and deterministic: `fixtures` in the page, shaped from the endpoints' own field
  names (`order_id`, `filled_quantity`, `slippage_cost`, `fill_ratio`, `latency_ms`, `broker`,
  `trade_id`, `commission`, `panel_id`, `resolves`). No network request is made; the harness asserts it.
* **Not proven here:** the real store's behaviour, real broker fills, real TTL/freshness, real latency,
  native haptics, native gestures, and the presence of any per-order risk record (there is none).
* The 404/503/latency scenes are injected on purpose so every refusal is reachable without luck.
* **Not claimed:** that the proposed risk-decision shape exists, or that any of this renders in
  `frontend/src/` — nothing does until the verdict.

## The approval question

1. Container: **route as the durable home, inline for hops, popover for provenance, drawer for a peek
   from a plane** — approve, revise or reject?
2. Return state: `?from=` + row, named breadcrumb, focus restored to the row's own link — approve?
3. The two unrecorded/conditional hops (per-order risk decision; commission before the trade closes) —
   record the gate decision per order at submission (a new persistence contract), or keep the hop as
   `not recorded` and let the chain say so?
4. Column configuration stays **WP-10's contract** — the inspector consumes the same stored view and adds
   no columns of its own — approve?
