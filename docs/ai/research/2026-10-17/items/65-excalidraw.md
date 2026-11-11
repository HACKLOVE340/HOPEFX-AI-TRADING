# Excalidraw — HOPEFX AI Hub reference

**Inspection date:** 2026-10-17\
**Reference:** [excalidraw/excalidraw](https://github.com/excalidraw/excalidraw)\
**Assessment:** Adopt selectively as an embedded interactive diagram/whiteboard editor, not as an art-animation, 3D, charting, or autonomous generation engine.

## Relevance and capability class

Excalidraw is an open-source virtual whiteboard/editor for manually authored hand-drawn-style diagrams, wireframes, and sketches. Its README describes an infinite canvas with shapes, lines, arrows, free-draw, eraser, image support, libraries, zoom/pan, undo/redo, dark mode, and PNG/SVG/clipboard export. It is explicitly a canvas-based whiteboard.[1] The npm package is an embeddable React component; the hosted excalidraw.com app is described as a showcase with offline/PWA support, real-time collaboration, encryption, local-first autosave, and shareable read-only links.[1]

**Visual class:** static diagram/illustration authored interactively in 2D. It is not articulated 2D/2.5D animation, a skeletal/rigged 3D system, or a scene/character runtime. It can display user-added images, but the reviewed sources do not establish image animation or 3D rendering. Do not conflate drawing/rendering with generation, editing, or execution: the editor lets a human create and edit scene elements; export utilities render/export that scene; source evidence does not establish an AI image/scene generator or an animation/game execution engine. Mermaid-to-Excalidraw appears among package dependencies, but that alone is not evidence of general-purpose AI generation.[4]

## Interaction, API, and rendering

The main interaction pattern is direct manipulation on an infinite canvas: users select drawing tools, create and edit geometric/freehand elements, pan/zoom, undo/redo, and optionally work collaboratively in the hosted app.[1] The public component API supports `initialData`, an `onChange(elements, appState, files)` callback, pointer/scroll callbacks, view-mode controls, UI customization, and an exposed API callback. This permits host applications to supply or persist scene data and respond to edits.[2]

**Rendering method (verified):** The project README explicitly calls it canvas-based. The documented export API produces an `HTMLCanvasElement` through `exportToCanvas`, then can produce a blob via `canvas.toBlob`; separate `exportToSvg` and clipboard helpers are documented.[1][3] The package manifest lists `roughjs` and `perfect-freehand` as dependencies, consistent with the hand-drawn stroke style, but no specific internal renderer algorithm is asserted here.[4] Rendering concerns presentation of existing scene data; export functions do not imply generative capability. PNG/SVG and editable `.excalidraw` JSON are supported.[1][3]

The integration guide demonstrates React imports and browser embedding, and explicitly says server-side rendering is unsupported: render client-side, using a dynamic import with SSR disabled in Next.js.[2] The live app page itself was reachable, but textual fetch exposed only a warning that drawings are stored in browser storage and may be cleared; no hands-on runtime interaction or visual audit was performed.[5]

## Recommendation

**Adopt** the package where HOPEFX needs a user-editable 2D canvas for flow diagrams, system maps, annotations, or hand-drawn planning artifacts. Its callbacks, scene model, export tools, and React integration are useful building blocks.[2][3]

**Adapt** the UX and persistence layer to the host product: explicitly save scene JSON and binary files to HOPEFX-managed storage, add product-specific controls, and manage import/export and collaboration deliberately. Excalidraw's hosted app browser storage warning is a concrete reason not to treat browser autosave as durable storage.[5]

**Reject** it as a renderer for trading charts with dense time-series semantics, a 2D/2.5D articulated animation system, rigged 3D, or an autonomous generation/execution subsystem. Its documented capability is an interactive diagram editor and renderer, not those other classes.[1][3]

## Licence and attribution

The repository and package declare **MIT**. Exact repository licence text (including required notice and disclaimer):

> MIT License\
> Copyright (c) 2020 Excalidraw\
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:\
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.\
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.[6]

For distribution, retain the above copyright and permission notice in copies or substantial portions. The MIT text does not require a marketing attribution or visible in-product credit; crediting Excalidraw is still appropriate but is not represented as a licence condition. The repository license applies to repository software; separately audit dependency licences and any bundled assets before redistribution.[4][6]

## Mobile, accessibility, and performance

The inspected sources do not give verified mobile touch-gesture, screen-reader, keyboard-conformance, or accessibility certification findings. The editor is a canvas-oriented rich interaction surface, so test mobile controls, focus/keyboard navigation, semantic alternatives, and touch targets in the actual target app rather than assuming compliance. README lists zoom/panning but does not specify mobile behavior.[1] No benchmark, frame-rate guarantee, bundle-size measurement, or large-scene limit was verified. Rendering to canvas and shipping the React package plus its dependencies creates client-side runtime/bundle cost; measure with representative HOPEFX scenes. Browser support declared in the package manifest excludes older browsers (e.g., Safari below 12 and Chrome below 70 in its production list), but this is a package targeting declaration, not a performance guarantee.[4]

## Integration cost and limitations

**Cost:** moderate for a basic React embed, higher for a polished product integration. Install React/ReactDOM and `@excalidraw/excalidraw`, import its CSS, provide a sized container, and dynamically load it client-side where SSR frameworks are used. The library targets React 17, 18, or 19 according to its package peer dependency declaration.[2][4] Host integration must handle persistence via scene callbacks, lifecycle, file assets, app theming/UI, permissions, and export. Collaboration and offline/local-first features described in the README belong to the hosted showcase app; README says these are not yet drop-in plugins for the npm package, so do not assume they arrive with the component.[1]

**Limitations:** no SSR; React-specific integration; canvas-first interaction; no verified accessibility/mobile guarantees; no evidence of 2.5D/3D, animation rigs, or AI generation. Browser-local persistence can be cleared unexpectedly.[2][5]

## References

[1]: https://github.com/excalidraw/excalidraw "Excalidraw repository README"\
[2]: https://docs.excalidraw.com/docs/@excalidraw/excalidraw/integration "Excalidraw integration documentation"\
[3]: https://docs.excalidraw.com/docs/@excalidraw/excalidraw/api/utils/export "Excalidraw export API documentation"\
[4]: https://raw.githubusercontent.com/excalidraw/excalidraw/master/packages/excalidraw/package.json "Excalidraw package manifest"\
[5]: https://excalidraw.com/ "Excalidraw hosted app"\
[6]: https://raw.githubusercontent.com/excalidraw/excalidraw/master/LICENSE "Excalidraw MIT licence"\
[7]: https://docs.excalidraw.com/docs/@excalidraw/excalidraw/api/props "Excalidraw component props API"