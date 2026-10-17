# APEX-UI — reference assessment

**Inspected:** 2026-10-17\
**Repository:** [RubenM1990/APEX-UI](https://github.com/RubenM1990/APEX-UI)

## Relevance to HOPEFX AI Hub

APEX-UI is a front-end reference for presenting an autonomous-agent concept as a visually prominent orb paired with a multi-agent reasoning constellation. Its demo interaction is intentionally illustrative: activating the orb cycles idle → thinking → speaking → idle; the web/status visual responds, and selecting an agent opens an overview card. The project describes itself as UI only; it does not provide the separate Apex Humanoid, real conversational voice, or the private story content. It is therefore relevant as a presentation/interaction pattern, not as an AI, trading, orchestration, or agent-execution capability. [1]

## Interaction pattern and verified rendering

The interaction model combines (a) a central keyboard-focusable orb control that cycles three states and resets to idle after eight seconds, (b) an 18-agent constellation that opens agent overview cards, and (c) a parallel visually hidden list of real buttons for keyboard/screen-reader access. The overview panel supports Escape-to-close, moves focus into the panel and returns focus on close, and is marked as a modal dialog. Its drag behavior is implemented with mouse events; touch dragging is not demonstrated in the inspected source. [2]

**Rendering classification:**

- **Static image:** No evidence that the core visual is a pre-rendered static image. The backdrop includes a CSS radial gradient, and the project describes an animated WebGL shader background. [1] [2]
- **Articulated 2D/2.5D:** Yes. The ring, waveform and constellation are hand-written SVG/CSS, with state-driven animation and interactive SVG graph elements; the visual language gives depth through glow, layered rings and parallax-like effects rather than a 2D character rig. [1] [2] [3]
- **Rigged 3D:** No rigged character or humanoid is included. The cyan orb core is a Three.js/react-three-fiber point-particle scene with a bloom postprocessing effect, not a skeletal/rigged 3D character. Source initializes particle buffers and updates positions in `useFrame`; the Canvas uses WebGL. [1] [4]

This is **rendering and UI state animation**, not generation, editing, or execution of AI agents. The demo's visual state cycle is locally driven UI state; repository documentation explicitly distinguishes it from the production spoken-voice layer and private narrative. Do not represent the orb or constellation as proof that a model is reasoning or that agents have executed work. [1] [2]

**Evidence level:** README and repository source provide documentation/source evidence for implementation and behavior. The project’s linked Vercel demo was reachable and returned agent overview labels, providing runtime availability evidence only. No interactive browser session or visual/performance audit was performed; runtime behavior, accessibility conformance, and device performance are not independently verified. [1] [5]

## Recommendation: adapt selectively

**Adapt** the high-level information design: a clear central assistant/status affordance, an explicit state indicator, a selectable agent roster, and concise capability/overview panels. Rebuild it with HOPEFX-specific terminology and data, and connect state to truthful product events (e.g. request accepted, tool running, response ready) rather than copying the demo’s pretend speaking state. Consider keeping graph decoration separate from accessible controls as this repository does.

**Do not adopt wholesale** the branded Apex character/identity or assume the visuals implement reasoning. The project states the Apex Humanoid is outside the repo, and its MIT grant does not license the “Apex” name or Reznikov Engineering branding. [1]

## Licence and attribution

The repository’s `LICENSE` identifies the **MIT License**, copyright **Copyright (c) 2026 Ruben Mouradian (Reznikov Engineering)**. Exact required notice: **“The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.”** The grant allows use, copying, modification, merging, publication, distribution, sublicensing, and sale, subject to that condition, and includes the standard “AS IS” warranty/liability disclaimer. Preserve the full copyright and permission notice in redistributed copies or substantial portions. [6]

README says the name “Apex” and Reznikov Engineering branding are not part of the license. A link back is appreciated, not required. It also identifies the shader backdrop and overview lamp panel as MIT community components from 21st.dev (see CREDITS), and says runtime dependencies Three.js/react-three-fiber/postprocessing and lucide-react are MIT-licensed. The CREDITS page could not be extracted during inspection, so the precise third-party component authors/notices and any asset-level attribution requirements remain unverified. Review the repository’s current CREDITS and dependency notices before copying those portions; do not infer that the repository MIT notice supersedes component-level notices. [1] [6] [7]

## Mobile, accessibility, and performance

README claims controls are focusable, the graph is mirrored by a keyboard-navigable visually hidden list, and reduced-motion preference is respected. The inspected source supports those claims for the central orb and list; it also detects `prefers-reduced-motion` and omits the animated shader background when reduction is requested. However, the decorative graph nodes themselves are not keyboard targets; the parallel button list supplies the equivalent access path. The source’s draggable panel uses mouse-specific handlers, so touch operation is not verified. No WCAG audit or assistive-technology runtime test was conducted. [1] [2]

Performance is a meaningful integration consideration: the visual uses a WebGL Canvas, per-frame particle position work, additive point rendering, bloom, and an animated shader backdrop. Source sets device pixel ratio to `[1, 1.5]`, includes a reduced-motion path, and has WebGL context-loss/restoration handling. It also includes a special frame-throttling path in the particle code. These are signs of deliberate performance handling, not a benchmark or guarantee on mobile hardware. No frame-rate, battery, memory, or low-end-device measurements are published in the inspected materials. [2] [4]

## Integration cost and limitations

This is a Next.js 15 + React 19 project intended to install with npm and run/build as a standalone application; incorporating it into another app means adapting component styles/layout, dependencies and client-side rendering rather than embedding a finished widget by configuration. The particle core adds Three.js, react-three-fiber, postprocessing and WebGL requirements. The overview weather panel includes an Open-Meteo proxy and Vercel geo-header behavior that would be irrelevant or require replacement for a trading hub. Agent roster and copy are hard-coded maps in `ApexWorld.tsx`, so they need data-model integration. Source comments describe imperative SVG graph hit areas and the hidden accessible-list counterpart. [1] [2] [4]

The repo is UI-only: no model inference, agent scheduler, trading data integration, execution controls, risk management, or voice system is supplied. Its demo’s state transitions are a UI simulation, not an API contract. Scope the work as a visual reference/reimplementation, not as an integration of Apex’s backend or humanoid. A careful adaptation of the visual design may be moderate effort; adopting the full visual stack and making it production-quality across mobile/accessibility/performance would require additional engineering and testing. [1]

## References

[1]: https://github.com/RubenM1990/APEX-UI "APEX-UI README and repository overview"
[2]: https://github.com/RubenM1990/APEX-UI/blob/main/components/ApexWorld.tsx "ApexWorld interaction and accessibility source"
[3]: https://raw.githubusercontent.com/RubenM1990/APEX-UI/main/components/ApexOrb.jsx "ApexOrb SVG source"
[4]: https://raw.githubusercontent.com/RubenM1990/APEX-UI/main/components/ApexCore3D.jsx "ApexCore3D particle renderer source"
[5]: https://apex-ui-xi.vercel.app "APEX-UI live demo"
[6]: https://github.com/RubenM1990/APEX-UI/blob/main/LICENSE "APEX-UI MIT License"
[7]: https://github.com/RubenM1990/APEX-UI/tree/main/components "APEX-UI component files and CREDITS reference"
