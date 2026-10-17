# 70 — Web Vitals

**Inspection date:** 2026-10-17\
**Reference:** [Web Vitals](https://web.dev/articles/vitals)\
**Capability classification:** Web performance metrics, user experience measurement and reporting guidance. This is not an image, animation, 3D, generative, editing, or execution tool.

## Relevance and interaction pattern

Web Vitals is directly relevant as an engineering quality framework for HOPEFX AI Hub web pages, especially trading dashboards and interactive AI workflows where slow loading, delayed input response, or unexpected layout movement can interfere with user tasks. The reference describes Core Web Vitals as loading (LCP), interactivity (INP), and visual stability (CLS). Its good thresholds are LCP ≤2.5 seconds, INP ≤200 ms, and CLS ≤0.1, assessed at the 75th percentile and segmented by mobile and desktop. It also identifies field and lab measurement tooling, and explicitly says lab scores do not replace real-user field measurement. [1]

**Interaction pattern:** Instrument the page in client-side JavaScript; callbacks report metric objects, which the application can send to its own analytics endpoint (the page example uses `navigator.sendBeacon()` with a `fetch()` fallback). Aggregate observations to diagnose and monitor page experience. This is measurement/telemetry, not a user-facing widget or animation. The article supplies a verified API sample importing `onCLS`, `onINP`, and `onLCP` from `web-vitals`. [1]

## Rendering and media classification

- **Static image:** None; no image-generation or image-rendering behavior is part of this reference.
- **Articulated 2D / 2.5D:** None.
- **Rigged 3D:** None.
- **Rendering method:** Not applicable as an asset or visual renderer. The web-vitals JavaScript library reads browser performance APIs (including `PerformanceObserver`) and reports metric data; it neither renders visual content nor generates, edits, or executes trading actions. [2]

## Evidence level

- **Docs:** Verified from the requested web.dev article. It defines metrics/thresholds and percentile segmentation, explains field/lab tooling, and provides code for reporting metrics to analytics. [1]
- **Source/API:** Verified from the GoogleChrome/web-vitals project README and LICENSE. The project documents npm installation, standard and attribution builds, callback APIs, buffered performance entries, browser support, and API limitations. [2] [3]
- **Runtime/demo:** No live demo or runtime instrumentation was executed in this research. API statements are documented-source evidence, not a runtime test of HOPEFX AI Hub.

## Recommendation: Adopt

Adopt the metric framework and consider integrating the `web-vitals` library for real-user monitoring on production pages. Track all three Core Web Vitals and aggregate by route/page and device class; prioritize data at p75, while retaining more granular internal telemetry where useful. Use field metrics for outcomes and lab tests during development to catch regressions. This gives the product evidence about whether dashboards and interactions remain usable across actual device and network conditions. It does not itself improve performance; metric regressions require separate diagnosis and code changes. [1] [2]

The recommended integration is a single instrumentation setup per page load, forwarding metric name/value and suitable page context to an owned analytics endpoint. Avoid repeatedly registering observers: the project notes each invocation creates a `PerformanceObserver` and event listeners. The attribution build can provide diagnostic data but adds about 1.5 KB brotli over the standard build, so use it only if its diagnostic fields are consumed. [2]

## Mobile, accessibility, and performance

The source recommends evaluating the 75th percentile separately for mobile and desktop. That is useful for mobile-first trading access, where device and network differences can materially affect experience. Thresholds are performance/user-experience signals, not a complete accessibility audit; the reference does not claim to test keyboard access, screen-reader semantics, color contrast, or other accessibility criteria. Keep dedicated accessibility testing alongside Web Vitals. [1]

The project describes the standard library as approximately 3 KB brotli and supports deferring its loading because buffered `PerformanceObserver` entries allow it to observe entries from before the library loaded. Prefer bundling/self-hosting over an example CDN for reliability/security/performance; the README cautions that unpkg, jsDelivr, and cdnjs are unaffiliated and makes no guarantee of continuity. [2]

The README reports code tested in Chrome, Firefox, and Safari, but metric APIs differ: `onCLS()` is documented as Chromium-only; `onFCP()`, `onINP()`, `onLCP()`, and `onTTFB()` support Chromium, Firefox, and Safari. Soft-navigation Core Web Vitals support is documented for Chromium 151+. Browser capability must therefore be handled as a coverage limitation, not assumed uniform across all user agents. The library/API also cannot observe iframe content, including same-origin frames, so measured values may differ from CrUX; same-origin frame coverage requires loading the library in frames and aggregating via `postMessage()`. [2]

## Integration cost and limitations

**Cost:** Low-to-moderate client integration: add the npm package, register callbacks once, send measurements to an endpoint, and build or extend analytics aggregation/reporting. The page’s sample illustrates beacon/fetch delivery but does not specify a backend schema, retention, privacy policy, dashboard, or HOPEFX-specific implementation. Those remain application work. The basic library is small; attribution adds size. [1] [2]

**Limitations:** INP may not be reported if a visitor never interacts; CLS/FCP/LCP may not be reported for background-loaded pages. Callbacks may run more than once (including visibility changes and back/forward-cache restores), so ingestion should tolerate repeated updates and use the library’s metric identifiers/API semantics appropriately. Core Web Vitals are field outcomes; lab measurements cannot capture all real device, network, process, and interaction variation. Iframe visibility and cross-browser API differences are material coverage caveats. [1] [2]

## License and attribution

The `GoogleChrome/web-vitals` repository LICENSE is **Apache License 2.0**, with the file’s boilerplate attribution `Copyright 2020 Google LLC`. When redistributing the library or derivatives, comply with Apache-2.0 terms, including supplying the license, retaining applicable notices, and marking modified files. [3] This is the verified license for the library source, not a blanket license grant for the web.dev article or other Google assets. The article’s own content license was not established from the inspected page/repository material; do not assume its prose or graphics can be republished under Apache-2.0. Acknowledging Google/web.dev as the source of guidance is appropriate, but does not replace checking content-specific reuse terms.

## Direct sources

[1]: https://web.dev/articles/vitals "Web Vitals guidance"
[2]: https://github.com/GoogleChrome/web-vitals "GoogleChrome web-vitals source and README"
[3]: https://github.com/GoogleChrome/web-vitals/blob/main/LICENSE "web-vitals Apache License 2.0"
[4]: https://www.apache.org/licenses/LICENSE-2.0 "Apache License 2.0"
