# OpenTerminal — reference notes

**Inspection date:** 2026-10-17\
**Reference:** [ErTasselli/OpenTerminal](https://github.com/ErTasselli/OpenTerminal)\
**Project type:** Open-source, self-hosted financial-data terminal/dashboard; not a generative-media tool.

## Relevance and capability

OpenTerminal is relevant as a reference for a dense, configurable, keyboard-oriented finance workspace: widget panels, linked symbols, market charts, quotes, screeners, heatmap, options, crypto, news and portfolio views. Its README describes a dashboard powered by public market-data endpoints, with fallback providers and a local API/database. An optional Claude-powered assistant answers questions in the context of the selected symbol and terminal data. That assistant is a data-context Q&A feature, not image/video generation or editing. The project is explicitly not an order-execution terminal; its README warns prices may be delayed, incomplete, or wrong and says not to use it for real investment decisions. [1]

**Visual asset category:** none of the three requested content types is the project’s primary capability. It does not present a static generated image, articulated 2D/2.5D character, or rigged 3D asset. The UI itself is a dynamic data visualization/dashboard. Its chart and treemap render market data; they do not generate or edit media. The README offers no indication of an execution engine for trades. [1] [2]

## Interaction pattern

The workspace is composed of addable, removable, draggable and resizable panels; layout is persisted locally and restored on reload. Source code uses `react-grid-layout` with a `.panel-title` drag handle, 12 columns, and layout-change persistence. Panel controls can link or unlink symbol-aware widgets to the active symbol, edit a widget’s ticker, or remove it. The documented global command palette is opened with ⌘K, and ⌥1–⌥9 add widgets. Charts expose buttons for time range, chart type and indicators, and a hover legend for candle values. Heatmap cells are clickable to change the active symbol; a US/EU market selector is also visible in source. [1] [2] [3] [4]

## Rendering method (verified)

This is ordinary web-interface/data-visualization rendering, not a generated-media pipeline. The chart component imports `lightweight-charts` and creates a chart instance with `createChart`; it presents candles and other chart series and supports indicators. The heatmap builds a hierarchical D3 treemap sized by market capitalization, colors cells by percent change, and appends an SVG with rect/text elements. Workspace layout is React rendered and arranged through `react-grid-layout`. The README additionally identifies Recharts for the yield curve. These implementation details are verified in repository source and project documentation, not inferred from a screenshot. [1] [2] [3] [4]

**Static image:** no static-image generation or editing is described or verified.\
**Articulated 2D/2.5D:** no character/articulated animation pipeline is described or verified.\
**Rigged 3D:** no 3D model, rig, or 3D rendering pipeline is described or verified.\
**Generation/editing/execution distinction:** market data is fetched and visualized; an optional LLM assistant can answer contextual questions. Neither operation is image/video generation or editing. No trade execution capability was found in the inspected source/README.

## Evidence level and demo status

- **Docs:** strong for advertised functionality, stack, setup, security defaults, data-provider claims and known limitations, from the project’s README. [1]
- **Source:** strong for implementation-specific workspace, chart and heatmap interactions/rendering, from inspected `Workspace.tsx`, `ChartWidget.tsx` and `HeatmapWidget.tsx`. [2] [3] [4]
- **Runtime:** not verified. The README documents running locally at `http://localhost:3000` and an API health endpoint, but no public working demo URL was identified or launched during this inspection. Do not treat README feature claims as independently live-tested.

## Recommendation for HOPEFX AI Hub

**Adapt** the information architecture and interaction ideas if HOPEFX needs a finance-data terminal: configurable widget workspace, symbol-linked panels, keyboard command palette, contextual chart controls, and clickable market treemap. Treat these as UI patterns, not as reusable generative visual assets. Reuse or independently implement only after checking upstream dependencies and the specific data-provider terms. **Reject** this as a source for generated static imagery, animated/rigged characters, 3D assets, or trade execution; none is established by the project. The public-feed data model is explicitly indicative and unsuitable as an execution-grade source. [1]

## Licence and attribution

The root `LICENSE` is the **MIT License**, with exact copyright line **“Copyright (c) 2026 OpenTerminal contributors.”** It permits use, copying, modification, distribution, sublicensing and sale, subject to including the copyright notice and permission notice in all copies or substantial portions. It is provided “AS IS,” without warranty or liability. Preserve the complete upstream license text and notice when redistributing copied code. Attribution notice to retain: `Copyright (c) 2026 OpenTerminal contributors` and the MIT permission notice. [5]

This licence applies to the repository software as licensed there; it does **not** grant rights to underlying market-data content or provider APIs. The README says providers’ free sources may be limited to personal/research use and may prohibit commercial redistribution; verify each provider’s terms separately before any commercial integration. [1]

## Mobile, accessibility and performance

No explicit mobile support claim or accessibility conformance statement was found in the README. The UI has keyboard shortcuts and button controls, but that alone does not establish full keyboard accessibility, screen-reader semantics, touch usability, contrast compliance, or WCAG conformance. The inspected treemap uses small 8–9 px SVG labels and clickable SVG groups, which may be difficult on narrow screens and is not shown in source as having keyboard activation or accessible role/labels. A responsive `ResizeObserver` rerenders the treemap when its container changes size; that does not establish a mobile-optimized layout. [1] [2] [4]

Performance-related mechanisms described or visible include provider fallback chains, stale-while-revalidate caching, rapid quote/index refresh, and ResizeObserver-driven visualization sizing. These are documented/implemented features, not benchmark results. Dense charts and a whole-market treemap may need mobile-specific simplification, reduced refresh cadence, and tested touch/keyboard alternatives before adaptation. [1] [2] [4]

## Integration cost and limitations

This is a complete application rather than a drop-in component. It uses Next.js 15, React 19, TypeScript, Tailwind 4, Zustand, TanStack Query, `lightweight-charts`, D3, Recharts, a Node/Express API and SQLite. Running the whole project requires Node/npm, its web and server workspaces, and optionally an Anthropic API key; Docker Compose is also documented. Its API defaults to localhost and requires deliberate API host/origin/key configuration to expose it beyond the machine. [1] [2] [6]

A dashboard-only adaptation can avoid adopting the backend, but then workspace state, chart/heatmap components, styling and provider/data contracts must be extracted and integrated. Full adoption introduces a separate server/database/runtime and security configuration, plus maintenance of external endpoints. README notes two npm audit advisories it does not force-fix, and that TLS must terminate at a proxy because the app does not handle HTTPS itself. Public endpoints may be reverse-engineered, rate-limited, changed, delayed or contractually restricted; fallback does not remove those risks. [1]

## References

[1]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/main/README.md "OpenTerminal README"
[2]: https://github.com/ErTasselli/OpenTerminal/blob/main/web/components/Workspace.tsx "Workspace component source"
[3]: https://github.com/ErTasselli/OpenTerminal/blob/main/web/components/widgets/ChartWidget.tsx "Chart widget source"
[4]: https://github.com/ErTasselli/OpenTerminal/blob/main/web/components/widgets/HeatmapWidget.tsx "Heatmap widget source"
[5]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/main/LICENSE "OpenTerminal MIT license"
[6]: https://raw.githubusercontent.com/ErTasselli/OpenTerminal/main/package.json "OpenTerminal package manifest"
