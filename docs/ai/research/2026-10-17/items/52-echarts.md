# Apache ECharts — HOPEFX AI Hub reference notes

**Inspection date:** 2026-10-17\
**Reference:** [Apache ECharts GitHub repository](https://github.com/apache/echarts)

## Relevance and scope

Apache ECharts is a JavaScript library for browser-based interactive data visualization, not a generative AI service. Its strongest relevance to HOPEFX AI Hub is rendering analytical/trading views: time-series and candlestick charts, indicators, comparisons, and interactive exploration of market or model-output data. The project README describes ECharts as an interactive, customizable charting library written in JavaScript and based on ZRender; it offers package installation and points to ECharts GL as a separate 3D extension. [1]

It can render generated data and user-provided data, but does not itself generate, edit, or execute AI models, trading strategies, or orders. ECharts provides rendering and chart interaction; the application must provide data feeds, AI inference, financial calculations, order actions, validation, and persistence.

## Interaction pattern and verified rendering

Charts are configured declaratively with options and data, then rendered into a DOM container. The official handbook verifies both Canvas and SVG rendering, selected at initialization with `echarts.init(container, null, { renderer: 'canvas' | 'svg' })`. Canvas is the default in its documented full import. Tree-shaken imports require explicitly registering the chosen renderer. [2]

Interaction includes mouse events (click, double-click, pointer movement and context menu), component selection, legend state, and `datazoom` events. The official API lists event payloads including clicked series/data indices and values. The `dataZoom` component enables interactive windowing/zooming and exposes a `throttle` option; a slider can be offered as an explicit control. The inside dataZoom API confirms percentage/value ranges and drag behavior; API docs describe datazoom emitted after zooming. [3] [4]

**Rendering category:** Static image: not the primary capability (although chart export or server-side SVG output may produce static output; not evaluated here). Articulated 2D/2.5D: **2D charts with interactive state and animation**, not character/articulated animation. Rigged 3D: not core ECharts. ECharts GL is a separate extension for 3D plots, globe visualization, and WebGL acceleration; its README demonstrates a `scatter3D` chart and lists BSD licensing. This is chart-scene 3D, not a rigged character or skeletal-animation system. [1] [5]

**Evidence level:** Documentation + source/repository inspection. The official repository README, renderer/accessibility handbook pages, ECharts event/dataZoom API documents, license file, and ECharts GL repository README were read. The examples site page was reachable but its fetch exposed only a navigation shell; no specific chart was runtime-tested. Thus runtime/demo operation is **not independently verified** in this inspection.

## Recommendation

**Adopt** for interactive 2D analytical charts in the AI Hub, especially time-series/candlestick and dense visual analysis, subject to chart-specific mobile/accessibility testing and data correctness checks. It is a mature fit for chart rendering, not a solution for model generation or trading execution. **Adapt** the interaction layer: expose clear zoom/reset controls, connect selection to contextual AI explanations, and keep data/loading/error/stale-feed state outside the chart. **Reject** it as a substitute for static illustration generation, image editing, rigged 3D, or order execution. Consider ECharts GL only if a real 3D analytical use case warrants the additional extension and WebGL constraints.

## Mobile, accessibility, performance

The official renderer guide says SVG generally uses less memory and remains sharp when zoomed, which can be useful on mobile or when many chart instances are present. It recommends Canvas for larger data volumes (its rule-of-thumb is over 1,000 points) and dense visual effects; some effects such as blending heatmaps and trails still depend on Canvas. These are guidance, not guarantees; benchmark HOPEFX's target devices, number of mounted charts, point count, and update cadence. [2]

Accessibility is supported but not automatic by default: the handbook says import/register `AriaComponent`, enable `aria.show`, and ECharts can add an `aria-label` description. It also supports decal patterns alongside color for distinguishing data. The handbook warns that automatically generated descriptions can become too long for charts with many points and recommends a tailored `aria.description`. Pair charts with accessible summaries/tables and keyboard-operable external controls; do not assume canvas/SVG marks alone provide full screen-reader or keyboard access. [6]

Responsive layouts need the application to size chart containers and manage resize lifecycle; the specific resize behavior was not independently verified from the primary docs inspected here. Avoid making small labels, tooltips, or drag-only controls the sole means of accessing critical trading information. Monitor render cost and avoid unnecessary full chart instances or excessive update frequency; use dataZoom throttling/appropriate sampling and validate the visual effect on real feeds.

## Integration cost and limitations

The project offers npm installation and JavaScript integration; custom/tree-shaken builds require selecting chart types, components, and renderer. [1] [2] Moderate integration effort: adapt market data into chart series/options, lifecycle and resize handling, event wiring, accessibility semantics, crosshair/tooltip styling, and tests across target devices. Large datasets and high-frequency updates require profiling and likely downsampling/windowing. ECharts visualizations do not validate financial meaning or guarantee market-data integrity. GL adds a separate package and WebGL/browser/device capability considerations; version compatibility must be checked (its README says GL 2.x works with ECharts 5.x and GL 1.x with ECharts 4.x). [5]

## License and attribution

The ECharts repository states Apache License 2.0. Its license text permits reproduction, derivative works, public display/performance, sublicensing, and distribution subject to conditions. When redistributing the work or derivatives, include a copy of the license, mark modified files as changed, preserve applicable copyright/patent/trademark/attribution notices, and reproduce applicable NOTICE attributions when a NOTICE file is included. The license file also flags subcomponents with separate notices/licenses, so retain dependency notices and audit the exact bundled package/version. [1] [7]

Practical attribution: retain the distributed ECharts LICENSE and applicable notices in the product's third-party notices/source distribution; identify Apache ECharts as used software. Apache 2.0 does not grant permission to use ASF trademarks except reasonable customary description. ECharts GL is separately described as BSD-licensed in its own repository; review that package's exact current license and included third-party notices before shipping it. This is compliance research, not legal advice. [5] [7]

## References

[1]: https://github.com/apache/echarts "Apache ECharts GitHub repository README"
[2]: https://echarts.apache.org/handbook/en/best-practices/canvas-vs-svg/ "ECharts handbook: Canvas vs SVG"
[3]: https://echarts.apache.org/en/llms-documents/api-parts/api.events.md "ECharts API events"
[4]: https://echarts.apache.org/en/llms-documents/option-parts/option.dataZoom-inside.md "ECharts inside dataZoom option"
[5]: https://github.com/ecomfe/echarts-gl "ECharts GL repository README"
[6]: https://echarts.apache.org/handbook/en/best-practices/aria/ "ECharts handbook: Web Accessibility"
[7]: https://github.com/apache/echarts/blob/master/LICENSE "Apache ECharts LICENSE"
