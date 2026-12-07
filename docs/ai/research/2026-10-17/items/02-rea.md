# REA — reference assessment

**Inspection date:** 2026-10-17\
**Reference:** [morluto/rea](https://github.com/morluto/rea)\
**Inspected revision:** `11bcf44252cc095a77a4c6d10290df48f491fdde` (shallow clone, repository default branch at inspection)\
**Category:** Developer/agent reverse-engineering tooling, not an AI-generated visual asset or rendering library.

## Relevance and capability

REA (distributed as `rea-agents`) connects an AI agent to CLI/MCP tools that inspect native binaries, JavaScript/Electron apps, .NET assemblies, websites, Android applications, and other artifacts. Its stated workflow is to inspect a target, return evidence and limitations, and let the agent explain behavior or implement a similar feature. It is therefore relevant to HOPEFX only as a possible software-inspection workflow or tooling precedent; it does not provide a trading UI, avatar, visual character, image-generation service, or ready-made interface component. The repository README describes local analysis, evidence-backed findings, and agent use through MCP; it distinguishes static analysis from runtime capture that may run or interact with a target under the user's permissions. [1]

The interaction pattern is an installed local CLI/MCP server with registered tools and agent workflow instructions. Setup uses `npx rea-agents setup`; manual CLI use includes `rea --help`, while browser tools can attach to an existing browser endpoint. Source registers named browser operations (including `capture_web_screenshot` and `compare_web_screenshots`) as MCP tools, dispatches parsed input to implementations, and returns evidence-bearing results. This is tool invocation for inspection—not a conversational user-facing visual control. [2] [3]

## Rendering classification and method

REA is **not** a static-image, articulated 2D/2.5D, or rigged-3D asset. None of those categories applies to the product itself. Its screenshot feature captures a rendered target webpage; it does not generate or edit that page's graphics. In the verified CDP implementation, the tool issues `Page.captureScreenshot` with PNG format, `fromSurface: true`, and `captureBeyondViewport: false`, after authorizing the current frame against allowed origins. The source comment says this captures the current viewport without navigation, evaluation, or page mutation. This is browser-engine raster capture of an existing webpage, not REA's own scene renderer. A separate Playwright scenario path also captures PNG step artifacts. [3] [4]

Keep the distinction clear: **rendering** is performed by the target's browser; **generation/editing** of visuals is not a REA capability shown here; **execution/inspection** consists of static reads and, in specifically opted-in runtime flows, process/browser/device interactions. The README explicitly warns that runtime capture runs or interacts with selected targets, while static JavaScript and .NET inspection read supplied files without running the application. [1]

## Evidence level

**Docs + source; no independent runtime/demo verification.** I directly inspected the primary repository README, `LICENSE`, package metadata, browser observation docs, tool registration code, screenshot implementation, and the pinned clone revision. The README links to a project website and case studies, but this inspection did not execute setup, connect to a browser, install native analysis providers, or verify a live demo. Consequently, actual end-to-end behavior in a particular HOPEFX environment remains unverified. GitHub's primary-source files are linked below. [1]–[5]

## Recommendation

**Adapt selectively; do not adopt as a visual asset or product feature.** If HOPEFX later needs evidence-oriented inspection of its own web UI, the useful pattern is a local agent-accessible tool that observes a current viewport, labels evidence/provenance, makes scope explicit, and treats screenshot capture separately from actions or target execution. REA is a substantial reverse-engineering product, not a drop-in HOPEFX dependency for charting, animation, image generation, or trading execution. Avoid incorporating its code unless its broad toolchain, maintenance burden, and supply-chain implications are separately justified. [1] [2] [3]

## Licence and attribution

The root `LICENSE` declares the **MIT License** and exact notice `Copyright (c) 2026 morluto`. MIT permits commercial use, modification, distribution, private use and sublicensing, subject to including the copyright and permission notice in copies or substantial portions; it disclaims warranty and liability. If any repository code is copied or redistributed, preserve the full MIT notice from the source `LICENSE`; a short credit alone is not a substitute for the required notice. No separate asset licence was identified because this repository is tooling, not an asset pack. [5]

## Mobile, accessibility, and performance

REA is a Node.js CLI/MCP developer tool, not a mobile end-user UI. Its package metadata requires Node.js `^22.19.0 || ^24.11.0 || >=26.0.0`; the README lists target- and host-specific dependencies, including Chrome-family browser access for website analysis and optional existing native analysis engines. Mobile app inspection exists through Android/APK/device tooling, but that does not establish a mobile-native REA interface. [1] [2]

The browser-observation documentation includes accessibility-related capture options and cautions that selected accessibility text can contain application secrets and enter returned evidence. The inspected source also supports screenshot capture. This is not evidence that REA's own CLI/MCP interaction is accessible under WCAG; no compliance claim or keyboard/screen-reader audit was verified. [3]

For screenshot comparison, docs describe bounded local PNG pixel comparison without OCR or external services, and source applies an estimated 256 MiB working-memory admission budget; docs clarify the estimate excludes caller-owned strings, parsing/validation, transport buffers, garbage collection, and other runtime memory, so it is not a process-wide memory guarantee. Screenshot capture is limited to the visible viewport in the CDP implementation. [3] [4]

## Integration cost and limitations

Integration requires a compatible Node/npm runtime, setup or manual MCP registration, agent configuration/restart, and managing the CLI/package lifecycle. Website inspection requires an accessible Chrome-family browser endpoint; deeper native analysis may require Hopper, Ghidra, or IDA, while many target classes have additional tools or platform restrictions. Some runtime features act on caller-selected processes/devices/pages and operate with user permissions, so least-privilege review and explicit scope/consent are material. REA's tool scope is broad; adopting it merely to capture or compare HOPEFX screenshots would be disproportionate. Static findings and screenshots are evidence bounded by target coverage and tool/provider limitations; they do not themselves prove full behavioral equivalence. No integration into HOPEFX was attempted. [1] [2] [3]

## Direct sources

[1]: https://github.com/morluto/rea "REA repository README"
[2]: https://github.com/morluto/rea/blob/main/package.json "REA npm package metadata"
[3]: https://github.com/morluto/rea/blob/main/docs/browser-observation.md "REA browser observation documentation"
[4]: https://github.com/morluto/rea/blob/main/src/browser/CdpScreenshot.ts "REA CDP screenshot implementation"
[5]: https://github.com/morluto/rea/blob/main/LICENSE "REA MIT license"
