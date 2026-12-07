# AI Presence command center

**Status (2026-11-06, ADR 0045):** built and reachable, but **no longer the
default face of `/ai-core`**. The owner reversed the composition the same week:
the presence's face is the approved artwork (`composition="stage"`), and the
chamber is a caller-selectable composition whose ambient-field measurements are
still pinned by tests that select it explicitly. This document stands as the
record of the 2026-11-03 build; everything below about `PresencePanel` passing
`composition="command_center"` describes those three days, not the present.

**Owner decision:** approved 2026-11-03, with two amendments — the wordmark is
`SUMMON INTO WORKSPACE`, and the panels are **not** a fixed five. That second
amendment is the reason this document leads with the engine contract rather
than with a layout.

Reference art: `docs/ai/assets/ai-presence-command-center.png`.

---

## 1. What was built

A composition in which a translucent humanoid hologram stands at the centre of
a dark circular chamber, ringed by floating dark-glass panels, with the chamber's
rings, haze and floor reflected beneath it.

Three files carry it:

| File | Responsibility |
| --- | --- |
| `frontend/src/hub/presence/panelField.ts` | Which panels exist, where each sits, what state each may claim. Pure — no React, no network. |
| `frontend/src/hub/presence/CommandCenter.tsx` | The composition: figure, panel field, chrome, live region. |
| `frontend/src/hub/PresenceStage.tsx` | `composition="command_center"` selects it for the idle plane. Default stays `stage`. |

`frontend/src/components/ai/PresencePanel.tsx` — the panel behind `/ai-core` —
passes `composition="command_center"` and the facts it has measured. That is the
only production change of behaviour: `/ai-core` with nothing summoned now shows
the command center instead of the static reference artwork. Summoned surfaces
still render through the existing, unchanged surface renderer.

## 2. The panel count is the AI's decision

The owner's words: *"It should be any type of any style the AI wants at that
moment. It can pop up more than one panel, several panels, so it depends on what
the AI wants at that current time."*

This is already the architecture. `hub/workspace.ts` is a generative surface
engine: it decides which surfaces exist, at what `priority`, with what `span`
out of 12, how many may coexist (`maxSurfaces`), and which one is evicted when
the ceiling is reached. The renderer decides only how they *look* — §23's rule
that the layout engine is independent of the content engine.

So `CommandCenter` takes `surfaces: readonly Surface[]` and renders one panel per
surface, titled from `surface.kind` and captioned from `surface.meaning`. The
five named panels in the brief are **kinds**, not a layout: they are what the
plane shows when the engine has issued nothing, i.e. ambient context.

```
surfaces.length > 0  →  one panel per surface, ordered as the engine ranked them
surfaces.length == 0 →  the ambient five, each in whatever state it was measured
```

### Ceilings and overflow

`slotsFor(count)` holds hand-chosen geometry for 0–6 panels, each a CSS grid
placement rather than absolute coordinates, so the field reflows without any
measurement code. Above 6 it throws:

```
the command center holds at most 6 panels; the AI asked for 8.
Collapse or prioritise before rendering — dropping panels silently would hide
what it meant to show.
```

The composition itself trims to the first 6 (the engine's ranking) and says so in
the polite live region — *"2 further surfaces hidden"* — rather than letting the
extra panels vanish. Zero is a supported count: the figure stands alone.

### Nothing covers the figure

Every slot is asserted, in `presence_command_center.test.tsx`, not to overlap
columns 5–8 / rows 1–5 measured from the stage. The brief's rule — never cover
the head or the chest — is therefore a test, not an intention.

## 3. State, and why refusals are loud

| State | Meaning | Rendered as |
| --- | --- | --- |
| `nominal` | measured, fresh | green pip |
| `loading` | reading now | grey pip, "Reading …" |
| `stale` | measured but old | amber pip, age in s/m/h |
| `refused` | a rule said no | red pip, **the reason**, `role="alert"` |
| `empty` | nothing measured | red pip, **which measurement is missing** |
| `error` | the read failed | red pip, **the reason**, `role="alert"` |
| `locked` | this role may not see it | red pip, panel dimmed to 0.72 |

`locked` outranks every measurement: a role that may not see the panel is not
told the panel's state either.

**A value is only rendered when a measurement stands behind it.** `ambientPanels`
shows `values[key]` only for `nominal` and `stale`; for `empty`, `error`,
`refused` and `locked` the number is absent. A command center whose Risk panel
reads `0` because nobody filled it in is worse than one that admits it is blind
— which is the same rule `core/health.py` and the risk gate hold, applied to the
surface the operator reads most.

Staleness is honest about what it does not know: `feedAgeSeconds` is optional,
and when the plane never recorded it the panel says *"This feed has stopped
updating; the time of the last update was not recorded"* rather than *"0s ago"*.

## 4. What is actually wired today

`PlaneFacts` → `sourcesFromPlane` → panel statuses, in one place:

| Fact | Source in `PresencePanel` | Panel |
| --- | --- | --- |
| `feedStale` | the page's feed subscription | Presence, Market |
| `feedAgeSeconds` | `store.lastDataAt`, ticked while stale | Presence, Market (`"Last refreshed 2m ago"`) |
| `feedFreshness` | `/presence` → `market.value.freshness` | Presence, Market (anything but `healthy` is stale) |
| `providersReachable` | summary query, `count > 0` | Model route |
| `ready` | whether those inputs arrived | Model route (`loading` until then) |
| `riskHeadroom` | measured constraints, `null` when unmeasured | Risk |
| `routeName` | the active mode's name | Model route (value) |
| `activeAgents` | `/presence` → `agents.value.running`, else the live job stream | Agents |
| `marketSymbol` | `/presence` → `market.value.symbol` (a quoted symbol) | Market |

The last two used to read **not available on this page**, and both panels said
so. They were a backend gap, not a rendering one, and they are closed:

* `agents.value.running` is the job pool's own count from
  `ai.telemetry.agents.agent_health(runner=get_runner())`. When the runner is
  absent the block reports `measured: false` with a reason and `running: null`,
  and the panel keeps saying it has not been told — an unobserved pool is never
  drawn as `0 running`. `PresencePanel` will also pass a job the live stream can
  see running, because that is a measurement too, but it never uses an empty
  stream to claim the pool is idle.
* `market.value.symbol` is the symbol a quote actually arrived with, and `null`
  when none has. `requested_symbol` names the subscription (`XAUUSD`) so the two
  facts stay distinguishable: the plane knows what it asked for even when the
  feed has not answered.


## 5. Tests

`frontend/src/test/presence_command_center.test.tsx` — 18 cases:

- slot geometry: every count 0–6 answers, 7 + negatives + non-integers throw;
- **no slot covers the head or chest**, asserted by parsing the grid lines;
- `locked` outranks `ok` and `error`; all six source states survive;
- ambient panels are the five kinds and admit they have measured nothing;
- refusal text reaches the DOM, and a refused panel carries `role="alert"`;
- surfaces decide the field: one panel per surface, `viz` never guessed from
  `kind`, a surface's own `status` respected;
- the composition: ambient five with the wordmark, exactly the opened surfaces,
  everything `locked` when the role is restricted, attention announced, overflow
  counted.

`presence_reference_cards.test.tsx` gained the clause that now guards the idle
plane: the cards are mounted only when nothing was summoned, no reference artwork
is up, **and** the command center is not occupying the plane.

## 6. Decisions recorded

- **No prototype artefacts in production.** The review surface used to get
  approval (the `ai-presence-command-center` prototype directory) is deleted now that
  the production code exists, per `flow-prototype` §5. Its reference art is kept
  here; its design brief is folded into this document.
- **`composition` is a prop, not a replacement.** Callers that embed the stage
  in a panel keep the old idle. Only `/ai-core` opts in, so the change of
  behaviour is one call site, reviewable in one diff.
- **No new animation loop.** `PresenceCore` remains the only figure renderer, so
  the avatar cannot drift from the voice and the state machine; the chamber is
  static CSS/SVG, and `prefers-reduced-motion` is honoured in both.
- **The wordmark is `SUMMON INTO WORKSPACE`.** The brief's `INT` was a
  truncation.
