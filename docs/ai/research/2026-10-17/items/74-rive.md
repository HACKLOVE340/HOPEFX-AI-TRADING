# 74 — Rive WASM runtime

**Inspection date:** 2026-10-17\
**Reference:** [rive-app/rive-wasm](https://github.com/rive-app/rive-wasm)

## Finding and relevance to HOPEFX AI Hub

Rive’s WebAssembly/JavaScript runtime is a **player and interaction runtime for pre-authored `.riv` assets**, not a generative model, image generator, editor, or asset-authoring service. The repository describes both a high-level JS/TypeScript API for connecting simple interactions and animations and a low-level API for controlling the render loop, including multiple artboards, animations, and state machines in one canvas. Rive design and editing occur in Rive’s separate editor; the runtime loads and executes the resulting file. [1] [2]

For a trading/AI hub, its useful role is polished, compact motion UI: an interactive mascot, onboarding or status illustrations, button/empty-state feedback, and controlled UI animation. It is not a suitable means to generate financial charts, real-time AI visuals, or trading data visualizations; those require application code/data visualization or a separate generative system. Avoid using animation as the only presentation of important market/financial information.

## Asset classes and rendering (verified distinctions)

- **Static image:** The runtime is not a general-purpose static image renderer or image-generation method. It loads `.riv` content, which may contain still-looking vector artwork, but the repository/docs do not establish that arbitrary raster images are an intended output format. Use ordinary image formats for static art unless there is a clear benefit to bundling it into a Rive composition. [1] [2]
- **Articulated 2D / 2.5D:** This is the well-supported fit. Rive files can contain vector artwork, artboards, timeline animations, state machines, listener-driven interactions, and node/bone transforms. WebGL2 uses the Rive Renderer and supports authored Rive features including Vector Feathering. The low-level docs explicitly describe reading transform values on nodes/bones and advancing artboards, animations and state machines. [2] [3] [4]
- **Rigged 3D:** Do not treat the conventional runtime as a general 3D engine. As of the inspected docs, experimental **GPU Canvas** enables Rive files to render 3D and shader content, but requires `@rive-app/webgl2` v2.42.0+, is opt-in, is not supported by Canvas2D packages, and requires a separate WebGL context per canvas. This is experimental and its API may change in a minor release. Evidence establishes 3D/shader content rendering, not arbitrary imported 3D model rigging, general-purpose scene authoring, or generation; those broader capabilities are **unverified**. [5]

## Interaction and execution pattern

The high-level flow is to install a runtime package, create a `<canvas>`, instantiate `Rive` with a `.riv` URL/buffer or loaded `RiveFile`, optionally select an artboard and state machine, and enable autoplay as needed. Rive Listeners can map pointer/touch input to authored state-machine transitions; state machine inputs/data binding provide app-controlled behavior. Runtime options include touch-scroll behavior and optional multitouch. A deliberate integration should name the intended state machine rather than rely on the current fallback behavior of playing the first linear animation. [2] [6]

The low-level pattern loads WASM, creates a Canvas2D or WebGL renderer, loads a file, creates artboard/state-machine/linear-animation instances, advances them in a controlled frame loop, draws, then deletes native-backed instances when finished. This suits a bespoke game loop but adds lifecycle responsibility. [4]

**Rendering method:** Verified in documentation, not measured here on an actual mobile device. The `@rive-app/webgl2` package draws through Rive Renderer/WebGL2. `@rive-app/canvas` draws through the browser Canvas2D renderer. Both expose the same API but feature support/performance tradeoffs differ. The WASM module binds a C++ runtime to JS, according to Rive’s FAQ and low-level docs. [3] [4] [7]

## Evidence level

**Docs/source:** High for repository purpose, runtime API, renderer choices, interaction concepts, accessibility semantics, and the explicitly stated GPU Canvas limitations: repository README plus first-party Rive runtime documentation inspected directly. The repository’s README was fetched and read, rather than relying on search snippets. **Runtime/demo:** No live application or device benchmark was executed in this inspection; performance statements below are source-reported, not independently measured. The HTML docs link examples/demos but the present note does not claim a specific demo was run. Repository file source confirms the MIT license. [1]–[7]

## Recommendation: ADAPT

**Adapt for interactive visual polish, not as an AI generation capability.** Use small, purposeful, pre-authored Rive assets for optional UI interaction/feedback where animation improves comprehension or delight. Keep balances, prices, alerts, and trading state available as normal DOM text and accessible controls. Prefer high-level APIs for simple UI animation; adopt the low-level API only if a custom shared render loop or multi-artboard scene justifies manual object lifecycle management. Compare Canvas2D vs WebGL2 on actual target devices and with the final authored files. Do not enable experimental GPU Canvas for a core interface without targeted browser/device testing and a fallback.

## License and attribution

The repository’s [`LICENSE`](https://github.com/rive-app/rive-wasm/blob/master/LICENSE) is **MIT License, Copyright (c) 2020–2021 Rive**. Exact material requirements: include the copyright notice and permission notice in all copies or substantial portions of the software. The license grants use, copying, modification, merging, publication, distribution, sublicensing, and sale, subject to that condition; it is provided “AS IS,” without warranty or liability. Reproduce the full MIT text from the source license in any distributed copy of the runtime or substantial portions. No separate Rive runtime attribution is mandated beyond the notice in this license. This finding applies to the repository runtime code; it does **not** establish a license for `.riv` design files, artwork, fonts, or other content. Obtain/verify rights for each asset independently. [8]

## Mobile, accessibility, and performance

Rive says the web runtime can be used in all major browsers, but this inspection did not verify a browser/version matrix or test devices. Canvas2D may be meaningfully faster for blend-heavy graphics on mobile because the current WebGL2 MSAA path may incur additional frame reads for non-normal blend modes; conversely, WebGL2/Rive Renderer supports the full authored feature set including Vector Feathering. Measure with the final assets on target phones. Multiple WebGL canvases are constrained by per-browser/device context limits; `useOffscreenRenderer: true` can share a context for ordinary WebGL2 instances, but this is **incompatible with GPU Canvas**, which requires its own context per canvas. [3] [5]

Canvas alone is opaque to assistive technology. The Web JS runtime offers semantic overlays when semantic roles, labels, values, states, and actions are authored in the editor and semantics are enabled; it builds a synchronized DOM tree with ARIA roles/attributes and keyboard handlers. However, interactive overlay nodes receive `tabindex="-1"`, so sighted keyboard-only users cannot tab into individual graphic elements. Pair Rive interactions with accessible DOM controls and verify VoiceOver, TalkBack, and desktop screen readers. Do not assume accessibility is automatic if the asset lacks editor-authored semantics. [9]

Performance/setup considerations include loading and compiling WASM, fetching/parsing `.riv` and referenced assets, high-DPI canvas sizing, responsiveness, context use, and disposal of instances. The docs recommend cleanup and describe caching/reusing parsed files where applicable. CSP policies blocking `unsafe-eval` may need `wasm-unsafe-eval`; `.riv` hosted cross-origin needs suitable CORS headers. `canvas-lite` trades away text, layout, audio, and scripting engines. [2] [3] [7]

## Integration cost and limitations

**Cost:** Low-to-moderate for one high-level canvas and simple authored interaction; moderate-to-high for an accessible, multi-instance, responsive integration or bespoke render loop. The JS package is installed through npm or script tag; Rive assets must be designed/exported separately and hosted/bundled. Runtime/API hookup is only part of the work: designers must supply properly named artboards/state machines, and frontend work must bind events, resize surfaces, manage loading/errors, handle CORS/CSP, test browsers, and clean up instances. [2] [4] [6] [9]

**Limitations:** It executes authored `.riv` files; it does not create/edit them or generate arbitrary artwork at runtime. Renderer feature compatibility varies (Canvas2D omits some editor features). WebGL context caps and mobile blend-mode performance can constrain scaling. GPU Canvas 3D/shader support is experimental and has stricter context/file reuse constraints. Accessibility depends on authored semantics and has a keyboard tab-order limitation. No independently measured bundle-size figure, benchmark, precise browser/version matrix, license for supplied art, or arbitrary rigged-3D workflow is verified in this inspection. [1] [3] [5] [9]

## References

[1]: https://github.com/rive-app/rive-wasm "Rive WebAssembly and JavaScript runtime repository"
[2]: https://rive.app/docs/runtimes/web/web-js "Rive Web runtime getting started"
[3]: https://rive.app/docs/runtimes/web/canvas-vs-webgl "Rive Canvas versus WebGL2"
[4]: https://rive.app/docs/runtimes/web/low-level-api-usage "Rive low-level Web API usage"
[5]: https://rive.app/docs/runtimes/web/gpu-canvas "Rive GPU Canvas"
[6]: https://rive.app/docs/runtimes/web/rive-parameters "Rive Web runtime parameters"
[7]: https://rive.app/docs/runtimes/web/faq "Rive Web runtime FAQ"
[8]: https://github.com/rive-app/rive-wasm/blob/master/LICENSE "Rive WASM runtime MIT license"
[9]: https://rive.app/docs/runtimes/web/semantics "Rive Web runtime semantics and accessibility"
