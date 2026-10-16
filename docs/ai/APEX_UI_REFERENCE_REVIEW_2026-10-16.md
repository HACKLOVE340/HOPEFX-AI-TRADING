# APEX-UI reference review — the AI Hub's visual composition

Date: 16 October 2026 (Africa/Lagos). HOPEFX baseline: branch `arena/340fc2bc-hopefx-ai-trading`, `3ac11634d`.
Owner directive it serves: §4C of the combined prompt — *"the user specifically selected APEX-UI's layout,
layered rendering and dimensional background"*.

| Field | Value |
|---|---|
| Repository | https://github.com/RubenM1990/APEX-UI |
| Pinned commit | `a8732fad1078a809cadfa810cb0d89cf4445dbed` |
| Commit date / author | 2026-09-11T09:38:36Z, `RubenM1990` — message: *"State up front that the Apex Humanoid is not part of this repo"* |
| Commit signature | **unverified** (GitHub reports `verification.verified: false`) |
| Licence | **MIT** (`license.spdx_id` from the repository API; root `LICENSE` + `CREDITS.md`) |
| Default branch / state | `main`, not archived, last push 2026-09-11 |
| HOPEFX role | Primary **visual-composition reference for the AI Hub** — layered ambience, central identity, agent constellation, contextual panels |

## What this review actually did — and did not do

**Done by this programme, recorded here:** the pin was verified through the GitHub API (commit exists, its
date, author, message and signature state recorded above); the repository's licence field and `CREDITS.md`
were read at the pin; `package.json` at the pin was read; the component inventory at the pin was listed.

**Done by the owner's review** (16 October 2026, pinned to the same commit): reading the application
composition and all eight visual components, orb CSS/global styles, page/layout, the weather route, the
dependency manifest, `LICENSE` and `CREDITS`; and inspecting the deployed demo in a cloud browser, where the
dark stage, golden ring, agent graph, clock/weather HUD and status cluster rendered, the accessible Finance
button opened the Finance overview, its Close worked, keyboard activation of the core produced a PROCESSING
label, and WebGL context-creation failures meant the 3D particles and shader were **not** visually verified.
Those observations are quoted here as **the owner's review**, not as this programme's runtime evidence.

**Not done:** no local build, no benchmark, no HOPEFX implementation, no device test, no GPU measurement.
Nothing in this repository was copied from APEX-UI. The deployed demo is not proven to be built from exactly
this commit — source pinning establishes the source, not the deployment.

## Inventory at the pin (source-confirmed)

`components/` contains exactly: `ApexWorld.tsx` (composition), `ShaderBackground.jsx`, `ApexOrb.jsx`,
`ApexHeroOrb.tsx`, `ApexCore3D.jsx`, `ReasoningWeb.jsx`, `OrbStatusBar.jsx`, `ApexOverviewPanel.tsx`,
`apex-orb.css`.

Dependencies at the pin: `next 15.3.8`, `react ^19.0.0`, `react-dom ^19.0.0`, `lucide-react ^0.511.0`,
`three ^0.184.0`, `@react-three/fiber ^9.6.1`, `@react-three/postprocessing ^3.0.4`.

**Compatibility finding (measured here, not assumed):** HOPEFX's own `frontend/package.json` declares
`react ^19.2.6` / `react-dom ^19.2.6`, so the reference's React-19 generation of React Three Fiber is the
compatible generation for this tree. The obstacle is **not** React; it is that HOPEFX installs no `three`,
`@react-three/fiber` or `@react-three/postprocessing` at all, and that the reference is a Next.js app while
HOPEFX is React + Vite. Porting is therefore a component-level adaptation, not a framework move — which is
what §4C already requires ("do not migrate the app to Next merely to use this reference").

## Attribution (`CREDITS.md` at the pin, source-confirmed)

APEX-UI itself builds on two MIT-licensed community components from 21st.dev — the shader background
(`components/ShaderBackground.jsx`) and the overview lamp panel (`components/ApexOverviewPanel.tsx`) — and its
`CREDITS.md` asks a fork to keep the attribution **and to fill in the exact upstream component URLs, which the
file itself still carries as placeholders** (`<21st.dev component URL / author>`). Everything else — the SVG
orb, the reasoning-web graph, the status bar and the app wiring — is stated to be original to that project.

**Consequence for HOPEFX:** if any of these components is ported, the attribution obligation travels with it,
and the placeholder provenance is an open item — HOPEFX must not invent an author. Because the placeholders are
unresolved upstream, **HOPEFX will re-implement the composition from the described behaviour rather than copy
the two community files verbatim**, and record that decision in the composition directive. This also removes
the "traced provenance unknown" risk from the port. Nothing else from APEX-UI is vendored.

## The humanoid is not in scope

The reference repository states up front (in the commit message itself) that the humanoid figure is **not**
part of it. HOPEFX's own approved head and gold/charcoal identity stay as they are; APEX-UI supplies the
*stage*, the constellation, the panel behaviour and the motion relationships — not a replacement identity.

## What is reference, what is proof

| Claim | Standing |
|---|---|
| The layered composition (radial stage → shader ambience → light cast → SVG constellation → identity → HUD → context panel) | **source-confirmed** at the pin, and **runtime-seen** by the owner's review |
| The 3D particle core and the shader's visual behaviour | **source-confirmed**, **not** runtime-verified (WebGL context creation failed in the owner's cloud browser and no local GPU measurement exists) |
| Agent graph edges representing agent communication | **not established** — the published page passes no trace and no AI socket is wired; the reference's own top-level agent state, role text and request chips are static |
| Reduced motion, render throttling, cleanup, timer lifecycle, scoping, panel semantics, keyboard reveal, responsive behaviour, type/API drift, metadata drift | **source findings in the owner's review**, listed as things to repair *while adapting*; they are not this programme's reproductions |
| That a HOPEFX implementation exists | **not established.** Nothing has been built yet. The composition directive states the prototype-first path required by the repository's own prototype rule. |

## The mechanisms, read first-hand — and what HOPEFX takes from each

The owner's standing instruction is explicit: **do not copy the hub; understand how it works and how it can
improve HOPEFX.** These are the mechanisms read in the pinned source by this programme (file and line), with
the transferable idea stated next to the thing that must *not* travel with it. No file, asset or identifier
from the reference is vendored — the transfer is the idea, re-implemented against HOPEFX's own registries and
tokens.

| Mechanism (source-confirmed) | What it actually does | What HOPEFX takes | What must not travel |
|---|---|---|---|
| `ShaderBackground.jsx` — one full-screen quad, four uniforms: `iResolution`, `iFlow`, `iVoiceIntensity`, `iGold` (line 23-26); `gold` is a Boolean prop (`gl`/cyan), `voiceActive` a Boolean driving amplitude | Depth on a flat surface: procedural ribbons, no geometry, no navigation | **Technique:** make depth a *function of state*, cheaply — one canvas per workspace, uniform-driven, with a CSS fallback | Hard-coded colours inside the shader. HOPEFX passes tokens; the shader has to read them from one place |
| Same file, line 142: `gl.deleteShader(shader)` on a compile failure, and two effects keyed on `[voiceActive]`, `[gold]` | Compile failure is handled; re-creation happens on prop change | **Technique:** a decorative layer must survive its own failure and re-creation | Silent re-creation with no disposal of the previous program/buffers, and no visibility when the effect is gone. HOPEFX reports the tier it fell back to |
| `ReasoningWeb.jsx` lines 30-40 — an 18-row table of `[id, label, kind, x, y, …, radius]` with `kind` in `consultant`/`doer` | The constellation is **static data in the component**; the published page passes no trace, so the drawing is composition | Nothing of this table. HOPEFX's equivalent input already exists: `ai/departments/__init__.py` declares 13 departments, 22 agents and their actions, and `agent_capability_matrix()` prints the grants | A hand-maintained roster in a view. Any edge drawn without a verified delegation/tool event must look decorative — never like activity (R-20) |
| `ApexHeroOrb` — a 900×900 design stage with a `ResizeObserver`-driven scale; `ReasoningWeb` fills a separate `viewBox`; the status bar its own SVG | Three independently-sized coordinate systems | **Technique:** put identity, constellation and panel anchors in **one** shared coordinate model so they stay aligned when a panel opens | Fixed pixel geometry as the only layout: it is what breaks on a phone and on panel reflow |
| `ApexCore3D` — 1 200 particles in typed arrays updated per frame, additive sprites, depth writes off; an error boundary hides the core after failures and retries up to three times | Cheap-looking 3D from points, plus a bounded failure path | **Technique:** bounded retries *and* a deliberate static identity when the GPU path is gone — never an unexplained empty ring | Per-panel 3D contexts and unbounded retry loops. One scene per workspace; every control stays usable in the static tier |
| Overview vs conversation mode — the identity is centred when idle, and the panel takes the space when a task is open | The same surface serves two jobs by *moving* the decoration, not by stacking two pages | **Technique, and the owner's page rule in miniature:** one route, one job; the ambient layer yields to work | "Five pages in one page". HOPEFX splits or links; it does not stack |

**The improvement this implies for HOPEFX is therefore not a look.** It is: state-driven depth with a
declared fallback, a constellation whose nodes and edges come from the platform's own registry and event
records, one coordinate model, one scene per workspace, and a status strip that only says what a real event
said. Those are the acceptance items the composition directive carries, and the page-level repairs under the
same directive (the operating-page census) are the work that pays for them.
