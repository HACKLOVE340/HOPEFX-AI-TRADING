# 53 — Plotly.js

**Inspection date:** 2026-10-17\
**Reference:** [Plotly.js on GitHub](https://github.com/plotly/plotly.js)\
**Category:** Interactive data visualization / chart rendering library, not an image, animation, or 3D-asset generator.

## Relevance and capability

Plotly.js is a standalone, declarative JavaScript graphing library. It accepts structured data and chart configuration (trace/data, layout, and optional config) and renders interactive charts in a browser DOM container. The project documents dozens/40+ chart families, including financial charts, statistics, scientific plots, maps, and 3D plots. For HOPEFX AI Hub, this is a strong candidate for dashboards, price/indicator charts, portfolio/risk views, and interactive analytical output. It does not itself generate or edit trading content or imagery, execute trades, provide market data, or run AI models; those would be separate application/data services. [1] [2]

## Interaction and rendering verified

The primary README gives a working code pattern: load a Plotly bundle and call `Plotly.newPlot(div, data, layout)` to draw an interactive figure. The official event docs confirm graph-div events such as `plotly_click`, `plotly_hover`, `plotly_selected`, and `plotly_relayout`, with point/event data and examples of restyling in response. This supports click/hover/selection/zoom-driven application interactions and linked views; application logic must bind handlers and implement downstream actions. [1] [3]

Rendering is chart-rendering, not asset generation or editing. The official documentation says most plots use SVG, while `scattergl` uses WebGL/stack.gl for faster dense 2D scatter plots; all 3D charts use WebGL. The SVG path offers vector export and browser compatibility, while SVG DOM element counts impose scaling limits. WebGL is GPU accelerated and has browser/device/context limits. These statements are documentation evidence; no independent benchmark or local runtime demo was executed in this inspection. [2]

**Visual category distinction:**

- **Static image:** Not the product category. Plotly can export chart outputs, but it is not a stock-image/illustration generator.
- **Articulated 2D/2.5D:** Not applicable; charts may be interactive but are not character/art rigs or 2.5D animation.
- **Rigged 3D:** Not applicable. Plotly’s 3D charts are interactive data plots rendered in WebGL, not rigged models, animation authoring, or scene generation. [2]

## Recommendation

**ADOPT for interactive financial/data visualization**, especially conventional 2D price/time series, indicators, scatter/correlation plots, and analytical dashboards. Its JSON-style chart schema, built-in chart interactions, event API, official bundles, and MIT licence suit an embedded browser dashboard. Use custom/bundled subsets and WebGL chart types selectively where payload size or point counts matter. Do not adopt it as a media-generation system, trading execution engine, or a replacement for a specialized charting/execution platform when required market-specific behaviors are absent. [1] [2] [3]

## Mobile, accessibility, and performance

The official responsive-layout guide documents `config: {responsive: true}` for resizing figures as the browser window changes and specifically notes mobile viewing. This is responsive resizing, not proof that every chart is optimal on narrow/touch screens; the application should test touch interactions, dense axes/legends, and layout at target sizes. [4]

No affirmative accessibility conformance or screen-reader/keyboard guarantee was verified in the inspected official materials. Treat accessibility as an integration responsibility: test keyboard navigation, focus, screen-reader interpretation, contrast, and provide a text/table alternative for essential financial information. Do not assume a visual plot alone communicates the data accessibly.

Performance is workload-dependent. Official docs warn of SVG DOM element limitations and identify `scattergl` as the faster option for dense scatter use; 3D charts all use WebGL. WebGL availability/context/resource limits can constrain devices and simultaneous plots; the README points to `virtual-webgl` for certain multiple WebGL 1-graph cases. Benchmark representative HOPEFX data volumes and device/browser combinations rather than relying on the documentation’s qualitative speed claim. [1] [2]

## Integration cost and limitations

**Cost: moderate** for a frontend team familiar with JavaScript and structured market data. A basic chart is a `newPlot` call, but production work includes data normalization, time-zone and missing-data handling, financial-specific interaction design, responsive sizing, event-to-application state wiring, lifecycle cleanup, accessibility fallbacks, bundle choice, and tests. Official install guidance recommends `plotly.js-dist-min`; custom bundles can be built to reduce included modules. Pin an explicit version when using the CDN: the README warns `plotly-latest` remains at v1.58.5 and does not track v2+. [1]

Plotly.js is client-side visualization rather than a backend. The inspected materials do not establish a built-in market feed, persistence, authentication, trade routing, or financial correctness guarantees. SVG-heavy plots may slow with many rendered elements; WebGL is not universal in capability and consumes GPU resources. MathJax support requires loading MathJax separately. Consider the full bundle's size and use custom/partial bundles if only a subset of chart types is needed. [1] [2]

## Licence and attribution

The repository identifies the code as **MIT License**. The exact licence file states: **“Copyright (c) 2016-2024 Plotly Technologies Inc.”** It permits use, copying, modification, publication, distribution, sublicensing, and sale, subject to including the copyright notice and permission notice in all copies or substantial portions. It includes the standard “AS IS” warranty disclaimer and limitation of liability. Preserve the MIT notice and include the full licence text in distributions that contain the software or substantial portions. No separate runtime chart-credit/attribution requirement was found in the inspected README/licence; that is not a conclusion about every dependency's separate licence obligations. [1] [5]

## Evidence level

- **Docs/source:** High for stated project purpose, getting-started API, chart families, interaction event API, rendering methods, responsive configuration, and MIT licence. The repository and official Plotly documentation were opened and read; source package metadata was also inspected. [1]–[5]
- **Runtime:** Not verified. No live chart was executed or tested in a browser in this inspection. Performance comparisons and accessibility behavior are not independently validated here.

## References

[1]: https://github.com/plotly/plotly.js "Plotly.js repository README"
[2]: https://plotly.com/javascript/ "Plotly.js official JavaScript documentation"
[3]: https://plotly.com/javascript/plotlyjs-events/ "Plotly.js event handlers"
[4]: https://plotly.com/javascript/responsive-fluid-layout/ "Plotly.js responsive layouts"
[5]: https://github.com/plotly/plotly.js/blob/main/LICENSE "Plotly.js MIT licence"
[6]: https://raw.githubusercontent.com/plotly/plotly.js/master/package.json "Plotly.js package metadata"
