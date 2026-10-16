# APEX-UI AI Hub composition directive — the operational-workspace standard

Date: 16 October 2026 (Africa/Lagos). HOPEFX baseline: branch `arena/340fc2bc-hopefx-ai-trading`, `3ac11634d`.
This document is the maintained instruction for the AI Hub's composition **and** for the standard every page
in the application is now held to. It is referenced from the standing directive (§4C), `AGENTS.md`,
`CLAUDE.md`, the reference-integration policy (`REF-07`), the backlog and the handover — one maintained
policy, pointed at rather than copied.

Evidence for the reference itself: `docs/ai/APEX_UI_REFERENCE_REVIEW_2026-10-16.md` (pin, licence, inventory,
attribution and what was not established).

## 1. The owner's instruction, in the owner's terms

> *"Most pages in the user interface are write-up. I want them to be operational workspaces. Some parts might
> be 3-D or any other annotation — I want us to have less write-up in pages. I want operational working-space
> pages, elite standard, and I don't want five pages packed up inside one page."*

Three requirements, and each one is measurable:

1. **Operational, not descriptive.** A page's main content is controls, data and results — not paragraphs
   explaining what the platform could do. Prose is metadata: a caption, a tooltip, a sentence under a figure
   that is actually measured.
2. **One page, one job.** A route that carries five other pages stacked inside it gets split: the route keeps
   its own work, and the rest either becomes a real route, a panel the reader opens on purpose, or is deleted
   from the page rather than duplicated on it. Directive C still applies — **nothing is deleted from the
   product**; it moves to where it is operable.
3. **Elite standard.** A working surface, at the level of the reference the owner brought: dense, calm,
   layered, and honest about state.

## 2. What already measures this

The audit's own operating-page test (`audit-2026-10/browser/drilldown.mjs` → `browser/score-drilldown.py`)
answers exactly the question requirement 1 and 2 are about: **does a click produce its result on this page?**

| | baseline (28 routes, 151 clicks) | after the dashboard repair (first 10 routes, 51 clicks) |
|---|---|---|
| left the page without saying so | **59 (39.1 %)** | **12 (23.5 %)** |
| left the page through a control that named the destination | 0 | 6 |
| stayed and answered | 60 (39.7 %) | 26 (51.0 %) |
| stayed and did nothing at all | 32 (21.2 %) | 7 (13.7 %) |

"Stayed and did nothing" is the write-up signature: a control that exists to look operable. It is a defect
under this directive, and it is now counted.

## 3. The composition standard for the AI Hub

Back to front, in HOPEFX's own tokens — **no colour literals** (the colour ratchet holds this at 425):

| Layer | What it is | HOPEFX rules |
|---|---|---|
| Stage | A radial ground, gold centre fading into charcoal edges | `var(--…)` tokens only; content contrast preserved; a CSS-only fallback that is not a blank panel |
| Ambience | An optional, pointer-transparent decorative layer (shader or equivalent) | Off by default on low-power/`prefers-reduced-motion`; never over text or numbers; one instance per workspace, never per panel |
| Identity | HOPEFX's **approved head**, framed and lit | The approved head is not replaced, redrawn or humanoid-substituted |
| Constellation | Registered departments/agents as a spatial map | Nodes come from the canonical registry (`ai/departments/__init__.py`), never a hardcoded roster; edges come from **verified** delegation/tool events or they are not drawn as activity |
| Context panel | The operational inspector: the real task, its run id, its tools, its result, its errors | Actions offered are the ones canonical APIs implement (open result, cancel, retry where safe, review an approval). No "online" label that nothing measured |
| Status strip | Connection, microphone, current task, approvals | Every state derived from real session/job/audio events |

### The state contract (typed, shared, not per-component)

`disconnected · ready · listening · processing · tool_execution · awaiting_approval · speaking · interrupted ·
cancelled · failed`. Derived from HOPEFX session/agent/job/audio events. **The reference's demo behaviour is
forbidden in production**: no tap-to-fake-thinking cycle, no eight-second fake completion, no hardcoded
"online", no chips that look like buttons and are spans.

### Two modes, and no third

* **Overview** — the identity centred, a sparse constellation of real departments, a compact status strip. No
  paragraphs of feature description.
* **Task/conversation** — the identity shrinks to a reserved area; the space belongs to the conversation,
  the working artifact and the task controls.

### Rendering tiers — all three keep every control

| Tier | Used when | Must still work |
|---|---|---|
| full | capable GPU, motion allowed | everything |
| reduced-effects | weak GPU or `prefers-reduced-motion` | every control, every number, static state |
| static | no WebGL / context lost | every control, every number, an explicit "effects unavailable" state |

One motion policy governs CSS, SVG and GPU layers together. Decorative work stops when the surface is hidden.
GPU resources, listeners, timeouts and animation frames are disposed on unmount and on context loss.

## 4. Order of work, and the gate before it

The repository's prototype rule is not waived: the composition is prototyped in isolation with clearly marked
fixtures before it replaces a production surface. Then, in order:

1. **Reconcile before building** — inventory what HOPEFX already has for each layer (workspace engine, panel
   pin/dock/restore, agent registry, event transport, job records) and extend it. **No second UI/state system,
   no second agent registry, no second event transport.**
2. **One real workflow end to end** — request → coordinator → authorized specialist/tool → streamed progress →
   a result in a real panel; then cancellation, failure, reconnect and restoration.
3. **Replace descriptive cards with operational inspectors** on the surfaces this touches.
4. **Accessibility and devices** — keyboard and screen-reader paths, touch/pointer panels, portrait/landscape,
   reduced motion, no-WebGL, context loss. Real devices, not a viewport emulation alone.
5. **Measurement** — cold load, frame time, memory, input/voice latency, panel counts. Targets proposed for
   review: 60 fps on a capable desktop, a stable 30 fps reduced tier on the target tablet, zero decorative work
   while hidden, no growth across open/close cycles. **Targets are not results** and are reported separately.

## 5. What this directive does *not* authorize

* Live trading, model promotion, gate weakening, credential exposure, production deployment, merge to `main`.
* Any change to the workspace engine's existing behaviour, the approved head, the golden identity or the
  prototype-review rule.
* A new animation/media platform: ManimGX stays a renderer of already-verified evidence for a *bounded*
  artifact (no open acceptance item needs it today), and animation playback never mutates trading state.
* Weather, social or other reference-demo content that HOPEFX's approved scope does not carry.

## 6. Status — what is built, what is not

| Item | State |
|---|---|
| Reference pinned, licence and attribution reviewed | **done** (this document + the review) |
| Policy wired to entry points, capability catalogue and backlog | **done** — `REF-07`, `AGENTS.md`, `CLAUDE.md`, standing directive §4C, handover |
| Composition prototype (labelled fixtures) | **not built** |
| Ambient shader / identity stage / constellation in production | **not built** |
| One end-to-end workflow through the new shell | **not built** |
| Page-level repair under requirement 1–2 | **started, measured**: the dashboard's figures answer where they are asked (`60ded4a5f`), and the census continues route by route |
