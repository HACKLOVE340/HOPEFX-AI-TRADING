# 38 — React Flow

**Inspection date:** 2026-10-17\
**Primary reference:** [xyflow/xyflow](https://github.com/xyflow/xyflow) · [React Flow documentation](https://reactflow.dev/)

## Relevance to HOPEFX AI Hub

React Flow is a strong candidate for **interactive workflow/agent graphs, strategy pipelines, data lineage, and configurable AI-tool orchestration canvases**. It supplies a React component for building node-based editors and interactive diagrams, with custom React node contents and edge types. Its documented built-ins include dragging, panning, zooming, selection, adding/removing elements, minimap, controls, custom toolbars and resizing. [1] [2]

Its purpose is **graph UI rendering and interaction**. It does not itself generate AI nodes, edit media, execute a trading workflow, or provide a generative-image/video renderer; those behaviors would be application logic connected to its UI events and data. This distinction is important: connecting nodes visually does not establish executable semantics or safe financial execution.

## Interaction and rendering classification

**Interaction pattern:** Users manipulate a 2D canvas: drag nodes, pan and zoom, select one or multiple nodes/edges, create connections by dragging between handles, delete and resize nodes, inspect minimap/controls, and use custom node/edge components. Examples document connection validation, save/restore, undo/redo, collaboration with Yjs, touch connection by tapping two handles, and hundreds of rendered nodes/edges as an example scenario. [2] [3]

**Rendering method (verified):** React Flow renders nodes as React components and exposes custom node and edge component types. Its API renders nodes and edges within its React component; its examples include SVG-style edge/path customization and DOM content within nodes. The evidence supports a **browser-based 2D DOM/SVG graph canvas**—not a 3D renderer. [1] [2] The documentation also offers PNG export examples via html-to-image and server-side static graph images through Puppeteer; these are graph snapshot/export paths, not generative rendering. [2]

**Asset distinctions:**
- **Static image:** Not an image-generation tool. It can export a rendered graph image in documented examples. [2]
- **Articulated 2D/2.5D:** The graph itself is interactive 2D; nodes and edges can have custom components, CSS, transforms, and animated transitions. It does not provide an articulated character/scene authoring or 2.5D animation system. [2]
- **Rigged 3D:** No rigged 3D capability verified; reject this category for this reference.

## Evidence level

**Docs/source, with live demo/example catalog inspected.** The project README gives installation and working React usage, including `@xyflow/react`, CSS import, node/edge arrays, state hooks, `addEdge`, and built-in `MiniMap`, `Controls`, and `Background`. [1] Official API reference verifies node/edge types, viewport settings, keyboard options, ARIA configuration, and render-visible-elements option. [4] Official documentation and examples were reachable and read. The example catalog describes interactive demos, but this inspection did not execute a browser session or independently benchmark runtime behavior; hence runtime performance and accessibility conformance are not independently certified here.

## Recommendation: ADAPT

Adapt React Flow as an **interactive graph editor/canvas layer** if HOPEFX AI Hub needs node-based authoring or inspection. Keep business semantics, AI generation, permissions, execution, persistence, audit trails, and trade-risk checks in separate application services and explicitly map graph operations to validated commands. Implement HOPEFX-specific node designs and interaction rules using custom React components. Do not treat its graph UI as an execution engine or as an image/3D generator.

## License and attribution

The upstream repository declares **MIT License**, copyright **© 2019–2025 webkid GmbH**. The license grants broad rights to use, copy, modify, merge, publish, distribute, sublicense, and sell, subject to including the copyright and permission notice in copies or substantial portions; it is provided without warranty or liability. [5] The project site says React Flow is MIT licensed. [2]

React Flow renders a small project attribution linking to xyflow by default. The API documentation says anyone may remove it, whether or not a Pro subscriber, and points to a removal guide; this is a request to consult the guide, not a license condition. [4] Retain the MIT notice in distributions containing substantial portions of the library. The inspected license text does not impose a separate attribution-in-product requirement. Confirm the exact license file at the chosen release/tag before shipping, because this inspection checked the current `main` license path.

## Mobile, accessibility, and performance

**Mobile:** Official touch example supports connecting nodes by tapping two handles consecutively and recommends increasing handle hit area; `connectOnClick` can disable the behavior. [3] This verifies a touch-specific connection interaction, not comprehensive mobile usability testing. Responsive layout, small-screen node design, gesture conflicts, and touch target adequacy still require HOPEFX testing.

**Accessibility:** Official guide documents keyboard/screen-reader support: focusable nodes and edges, Tab navigation, Enter/Space selection, Escape deselection, arrow-key node movement, automatic pan to focused node, configurable ARIA labels/descriptions, and localization. It describes default group roles and ARIA live updates. [6] These are capabilities, not a guarantee that a custom node’s controls meet WCAG; test the final custom graph with keyboard and assistive technology and provide suitable semantics.

**Performance:** Official guidance recommends memoizing custom node/edge components and callbacks, avoiding broad subscriptions to frequently changing node/edge arrays, collapsing large nested trees, and simplifying expensive CSS effects. The API offers `onlyRenderVisibleElements` to render only visible nodes/edges, while warning it can add overhead. [4] [7] Example catalog mentions rendering hundreds of nodes and edges but supplies no benchmark figures. [2] Establish dataset-specific profiling and interaction thresholds; no maximum supported graph size is verified.

## Integration cost and limitations

**Moderate integration cost** for a React application: install `@xyflow/react`, import its CSS, define node/edge data and state, and wire callbacks. Custom node components and external graph layout engines (examples mention dagre/elkjs) add design and integration work. [1] [2] The library is React-specific; it is not a drop-in canvas for a non-React frontend. Large or complex graphs require careful state subscriptions, memoization, possible viewport culling, and custom profiling. It supplies visual editing primitives rather than domain modeling, durable persistence, collaboration backend, authorization, AI orchestration, or trading execution. Collaboration is shown as an example with Yjs, but the app must supply the collaboration architecture. [2] Mobile and accessibility support need verification against HOPEFX custom nodes and flows.

## References

[1]: https://github.com/xyflow/xyflow "xyflow repository README and React Flow usage"
[2]: https://reactflow.dev/ "React Flow official site and examples"
[3]: https://reactflow.dev/examples/interaction/touch-device "Touch Device example"
[4]: https://reactflow.dev/api-reference/react-flow "ReactFlow API reference"
[5]: https://github.com/xyflow/xyflow/blob/main/LICENSE "MIT license"
[6]: https://reactflow.dev/learn/advanced-use/accessibility "Accessibility guide"
[7]: https://reactflow.dev/learn/advanced-use/performance "Performance guide"
