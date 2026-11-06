# WP-12 — alert → incident → rule · flow prototype (throwaway, awaiting approval)

**File:** `alert-to-incident.html` — one self-contained page. Open it directly:

```bash
xdg-open docs/audit/prototypes/WP-12-alert-to-incident/alert-to-incident.html   # or drag it into a browser
```

No server, no build, no network. Nothing in it writes anywhere.

**Widen the window before judging a frame.** The review layer takes 340 px, and the three viewport
settings are frames of a declared width (375 / 768 / 1440). The readout under the viewport control says
which frame is actually on screen and turns amber when the window is too narrow to show it — a desktop
frame needs a window of `1440 + 340 = 1780 px` or more, or the review layer collapsed.

**Why it exists.** WP-12's UI half is `NEEDS-DESIGN-APPROVAL` in
`audit-2026-10/IMPLEMENTATION-BACKLOG.md`, and the repository's rule (`.claude/skills/flow-prototype/`
v2.0.1) is that the approval artefact is a traversable prototype, not a description. Its backend landed
on 2026-10-13 (`GET /api/superadmin/alerting/fired/{event_id}`, `GET …/rules/{rule_id}/incidents`), so
this prototype is built against a **real, live contract** — every fixture in the page is a response
body measured from those endpoints, not an invention. The prototype is throwaway: on approval it is
absorbed into `frontend/src/pages/` and this directory is deleted.

---

## 1. Compact working brief

```text
Goal:          understand a fired alert — what happened, what it means, what the platform does not
               record about it — and get back to the list with the same filter
Human and feel: a superadmin on duty, at 03:00, reading one incident; the feeling is *orientation*,
               not delight — where am I, what is this, what is missing, what do I do next
Entry and exit: entry from the fired list (row or "Open record") or a deep link to
               /alerting/fired/<event_id>; exit back to the list with severity/rule_id intact, or
               sideways to the rule that fired it
System:        React SPA host; Obsidian & Gold tokens (frontend/tailwind.config.ts); ultra density
               (28 px rows, 12 px) as the data-surface floor from densityPref.ts; page-level depth
Signature:     "What this record does not tell you" — the backend's own `unstated` list given the same
               visual weight as the recorded facts, because absence must not look like emptiness
Feedback:      acknowledge = 120 ms opacity + 2 px rise, light haptic, 6 s undo; silence = anchored
               popover for the duration, modal only for the commitment, medium haptic; navigation none
Rejecting:     a generic "Details" drawer that hides absence; severity as colour alone (colour is never
               the only signal — glyph + word + colour)
Variants:      role (trader → 403 refusal screen, not an empty table); viewport (375/768/1440);
               store state (measured / unavailable / unknown incident)
```

## 2. State and transition map

| From | Trigger | Guard or input | To | Container | Feedback | Recovery or exit |
|---|---|---|---|---|---|---|
| Fired list | open the surface | superadmin role | Loading | Page | skeleton rows in real column geometry | — |
| Loading | response ok | rows in scope | List (measured) | Page | rows fade 140 ms | change scope; open a record |
| Loading | response ok | no rows in scope | List (empty, scoped) | Page | none | Clear scope |
| Loading | response ok | store empty | List (empty, measured) | Page | none | see the unreadable case (educational link) |
| Loading | 503 unreadable store | — | List (unavailable) | Page | no counts rendered at all | Retry |
| Loading | 403 | role ≠ superadmin | Refused | Page | none | "open a surface your role can read" |
| List | activate a row (click / Enter) | — | Incident | Page | row stays highlighted for the return | Back restores scope via URL |
| List | change severity / rule | — | List (re-filtered) | Inline | immediate; count line updates | Clear scope |
| Incident | Acknowledge | not already acknowledged | Acknowledged | Inline | 120 ms rise, **light** haptic, undo toast | Undo within the toast |
| Incident | Undo acknowledgement | acknowledged | Incident | Inline | immediate | re-acknowledge |
| Incident | Silence this rule | rule exists | Duration popover | Popover | 90 ms, anchor visible | outside click / Esc closes, focus returns |
| Popover | choose a duration | — | Confirm silence | Modal | 180 ms, focus trapped | Esc / Cancel, focus restored to trigger |
| Modal | Silence | — | Silenced (rule) | Inline badge | **medium** haptic, undo toast | Undo |
| Incident | open the rule | rule still exists | Rule → incidents | Page | none | back to the list |
| Incident | rule deleted | `rule_state: not_found` | Incident (rule absent) | Inline panel | warning banner | incident stays readable — not an error |
| Rule | counter ≠ history | `fire_count_disagrees_with_history` | Rule (disagreement) | Inline | warning banner naming both numbers | reconcile before trusting the counter |
| Deep link | incident id unknown | store answered | Not found | Page | none | back to the list; API names how many exist |
| Deep link | store unreadable | 503 | Unavailable | Page | none | Retry |
| Any | Back | URL carries the scope | Previous list | Page | none | — |

**States marked N/A, with the reason:**

| State | Why it does not apply |
|---|---|
| Offline / network lost | A browser-only prototype cannot distinguish "offline" from "server refused"; the product layer owns that (`useApi` retry policy). Not modelled rather than faked. |
| Validation | The flow accepts a documented duration from a fixed list and free text only in the reviewer's notes — there is no field to validate. |
| Permission *request* | Role is granted by an operator, not requested in-flow. Denial is modelled. |
| Expiry | Incidents do not expire. The history key carries a 30-day TTL server-side, which is a retention fact, not a user-facing state. |
| Reservation / code / offer | No such object in this flow. |
| Destructive confirmation | Nothing here destroys anything; silence is bounded and reversible. A modal appears for the *commitment*, and that is the only blocking dialog. |

## 3. Container decisions, with the reason

| Decision | Container | Why not the alternative |
|---|---|---|
| The incident itself | **Page** | It is durable, linkable and returned to; a drawer over the list would lose the deep link and the browser Back semantics the platform's record routes already established (WP-07 step 2). |
| Acknowledge | **Inline** | Reversible, cheap, single-step. A dialog would be the "confirmation dialog doing the layout's job badly" pattern the research note names. |
| Silence duration | **Popover** | A short contextual choice with the anchor visible, and the anchor's state changes after the choice. |
| Silence commitment | **Modal** | It suppresses notifications for a bounded window; the choice should cost a deliberate action. Focus is trapped, Esc closes, focus returns to the trigger. |
| Scope filters | **Inline** in the toolbar, written to the URL | Server-scoped, so the count matches the rows. Written to the URL so Back restores the view. |

## 4. Motion

| Trigger | Target | Duration | Easing | Enter | Exit | Interruption | Reduced motion |
|---|---|---|---|---|---|---|---|
| List → incident | main region | 140 ms | ease-out | opacity 0→1, translateY 2→0 px | reverse on Back | new navigation retargets | immediate swap |
| Acknowledge | status chip + toast | 120 ms | ease-out | opacity + 2 px rise | toast auto-dismiss 6 s | Undo reverses in place | immediate |
| Popover open | popover | 90 ms | ease-out | opacity | opacity | outside click cancels | immediate |
| Modal open | dialog | 180 ms | ease-out | opacity | opacity | Esc cancels | immediate |
| Loading → rows | table body | 140 ms | ease-out | opacity | — | late response retargets | immediate, no skeleton shimmer |

Reduced motion follows the OS preference **and** the review toggle. Nothing is conveyed by motion alone:
the annotation text stays, so turning motion off loses no meaning.

## 5. Haptics — annotations only

| Event | Intent |
|---|---|
| Acknowledge | `light` |
| Silence confirmed | `medium` |
| Every navigation / filter change | `none` |
| Error or unavailable store | `warning` |

**Unverified.** This is a browser prototype. `navigator.vibrate` where supported simulates the
annotation; it does not prove native haptics, and no hardware was involved. Native mapping (iOS
feedback generators, Android haptic constants) is an implementation-time decision.

## 6. What is mocked, and what that does not prove

| In the prototype | Reality |
|---|---|
| Every incident, rule and count | Fixtures shaped from responses measured on 2026-10-13 from the live endpoints. No network calls are made. |
| Acknowledge, silence, undo | Local state. The API has **no** acknowledge or silence route for incidents today (`_append_alert_history` records `event_id`, `rule_id`, `rule_name`, `severity`, `detail`, `fired_at` and nothing else). Implementing this flow needs a small backend addition or the controls get dropped. |
| `unstated` list | Real: the endpoint returns it. It is derived from what the writer records, so it stays truthful. |
| Latency, failure timing | Not modelled. Deterministic state controls replace them. |
| Browser vibration | Simulation, not native proof. |
| Contrast and spacing | The product's own tokens, but measured in this page, not in the SPA shell with its own CSS cascade. |
| Frame widths | The stage readout measures the frame; it cannot prove the real SPA renders at those widths. |
| Density tiers | Measured at 28 / 40 / 52 px in this page's own CSS, which copies the token values from `frontend/src/lib/densityPref.ts`. It does not prove the SPA's tier switch. |

**A web prototype proves interaction intent — not backend correctness, native haptics, native
navigation, permission behaviour, or production performance.**

## 7. Accessibility

- Real `<table>` with `<caption>` (screen-reader only), `<th scope="col">`, and no `div`-grid substitute.
- Every row is reachable and openable by keyboard: rows are focusable and `Enter` opens the record.
- Severity is glyph + word + colour — never colour alone (WCAG 1.4.1).
- Focus is visible on every control; the modal traps focus and restores it to the trigger on close.
- The main region is `aria-live="polite"`, so a state change announces itself.
- Skip link to content; breadcrumb uses `aria-current="page"`.
- An absent value renders as *not recorded* with the reason on `title`, never as `0`, `—` or an empty cell.

## 7b. Density and responsive rules

| Setting | Row height, measured | Type | Notes |
|---|---|---|---|
| ultra (the floor) | **28 px** | 12 px | one line per row, always |
| promax | **40 px** | 14 px | |
| comfortable | **52 px** | 16 px | |

A row is one line at every tier: secondary identification (rule id, absolute fire time) travels in the
row's tooltip and on the record, because a row that wraps to two lines breaks the tier the control
claims. Below 560 px the two columns that duplicate the record page — Rule and Fired — are dropped
rather than squeezed: five columns on a 375 px frame gives every cell about 26 px and scrolls the frame
sideways, which is worse than saying less. Dropping a column means dropping it on every row, header
included, so the remaining cells stay aligned.

## 7c. How this was verified, and what it does not prove

```bash
cd audit-2026-10/browser
LD_LIBRARY_PATH=/tmp/al2023/lib node prototype-traverse.mjs /tmp/proto-traverse.json /tmp/proto-shots
```

The harness loads this page from disk and opens all ten scenes, then prints a verdict and sets the exit
code. Twenty-eight named checks; the run on this artefact: **VERDICT: PASS, exit 0**.

| Check group | Result on this artefact |
|---|---|
| Load, page errors, console errors, off-file requests | 0 / 0 / 0 |
| Decimal value leaks (`undefined`, `NaN`, `Invalid Date`) | 0 across all ten scenes |
| Every scene renders content | 10 / 10 |
| A row button click renders once | 1 (the row itself: 1) |
| Export reports the scenes actually opened | opened 3, not opened 7, parses |
| Trader refused by name, never shown a measured zero | yes / yes |
| Density tiers | 28 / 40 / 52 px |
| Frames at their declared width | 375 / 768 / 1440 px |
| Horizontal scroll at any frame | none |
| Review chrome does not sit on the product | opener hidden while the panel is open; visible and clear of the frame once collapsed; identity chip inside the frame |

**The gate is proven able to fail.** `audit-2026-10/browser/prototype-inject-defects.py` writes a disposable copy (the real
file is untouched) with seven defects re-introduced — the row double-fire, the pre-fix wrapping/auto-layout
grid, the hard-coded scene list, a leaked `undefined`, the responsive column rule removed, and the
pre-fix two-line row. The same harness on that copy: **VERDICT: FAIL, exit 1**, nine failure lines across all seven.

Evidence: `audit-2026-10/design/wp12-prototype-traverse.json` (PASS),
`audit-2026-10/design/wp12-prototype-traverse-injected.json` (FAIL), and three rendered frames
(`wp12-prototype-frames-{list,incident,trader-refused}-1440.png`).

Running it found six defects, all fixed: the row fired two handlers; the decision payload's
`scenes_traversed` was a constant claiming all ten scenes; the clipboard fallback overwrote the
reviewer's notes; five columns at 375 px scrolled the frame; the frame labelled 1440 rendered 1580;
and the fixed "Review layer" opener was parked over the product's own topbar (measured x 1445–1568
against the identity chip at x 1526–1665 — 42 px of overlap), so it now exists only while the panel
is collapsed and the close control lives in the panel's header.

**What it still does not prove:** backend correctness (the acknowledge and silence controls are local
mocks), native haptics, native navigation, production performance, or that the real SPA renders these
layouts with its own CSS cascade. A prototype proves interaction intent.

## 8. Verdict needed

> **Do we build this flow as drawn — a page-level incident with the `unstated` panel carrying the same
> weight as the recorded facts, inline acknowledge, popover-then-modal silence, and scope that survives
> Back?**
>
> Approve / revise (with notes) / reject. Open the page, walk the ten scenes in the review layer, and use
> **Copy decision JSON** to paste the verdict back.

Recorded decision goes in `audit-2026-10/IMPLEMENTATION-BACKLOG.md` §3 (WP-12) and, on approval, this
directory is deleted as the prototype is absorbed into `frontend/src/pages/`.
