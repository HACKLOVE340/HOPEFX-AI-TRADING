# WebXR Device API

**Inspection date:** 2026-10-17\
**Reference:** [MDN WebXR Device API](https://developer.mozilla.org/en-US/docs/Web/API/WebXR_Device_API)

## Capability and relevance

WebXR is a web platform API for connecting a web application to compatible virtual- and augmented-reality hardware. The Device API supplies session/device access, pose and view information, a frame loop, and XR input sources; app code renders the scene and submits it for presentation. MDN labels it **Limited availability**, **Experimental**, and secure-context-only (HTTPS). It is a technology foundation, not an AI image/model generator or an off-the-shelf visual asset. [1]

Relevance to HOPEFX AI Hub is **conditional**: potentially useful for an optional immersive 3D market/education experience, spatial data inspection, or XR presentation. It is not a replacement for conventional responsive trading dashboards, and the documentation does not supply a trading interface, trading logic, or AI capabilities.

## Rendering and interaction (verified distinctions)

- **Static image:** Not the core capability. WebXR can present image-based content (the official sample list includes a 360-degree stereo photo), but this API does not create or edit images. [3]
- **Articulated 2D/2.5D:** Not an asset/articulation system. It can present a rendered scene to an XR device and optionally mirror output to a 2D display; the application must implement the visual content. [1]
- **Rigged 3D:** The API enables presentation and tracked viewpoints/input for a 3D scene; it does not generate, rig, or edit 3D assets. W3C describes per-view poses/projection data, with each view rendered by the application, and XR input sources such as controllers, tracked hands, and gaze. [2]
- **Verified rendering method:** MDN describes per-eye perspective images composed in a framebuffer and sent to the XR device. The W3C standard specifies view poses/projection matrices and an XR compositor; an official sample specifically demonstrates a WebGL scene in an `immersive-vr` session. This supports **WebGL application rendering**, not a claim that WebXR itself is a renderer. [1] [2] [3]
- **Generation/editing/execution:** None. It is a browser runtime/device API used by application code; it does not create assets, edit them, or execute AI inference. Session execution requires compatible browser, OS, hardware, permissions, and secure context.

## Interaction pattern and evidence

Typical pattern: query `navigator.xr`/session support; request an XR session in response to user intent; establish a reference space and graphics binding; use the XR session animation callback and frame pose/views to render; accept select/controller/hand/gaze input; end the session and fall back to normal page UI. W3C explicitly warns not to assume the window animation loop and XR session loop can schedule one another; immersive content may obscure the document. [2]

The Immersive Web sample site reports an immersive VR/WebGL demo and AR/WebGL demo, inline sessions, controller and hand input, hit testing, anchors, and performance scaling examples. Its live page was inspected, but the response showed “VR support not detected” and “AR support not detected” in this environment. Thus **sample behavior is documented and the sample index inspected; actual headset runtime behavior was not verified here**. [3]

**Evidence level:** Docs/spec/source listing. MDN article read directly, W3C Recommendation read directly, and official sample landing page/repository inspected. No runtime headset test or independent source-code walkthrough was possible in the available environment; do not treat runtime support on target devices as verified. [1] [2] [3]

## Recommendation

**Adapt, as an optional progressive-enhancement module; otherwise reject as a core dependency.** Prototype a separate immersive visualization only where user research establishes XR value. Keep a complete 2D interface and controls available. Use the WebXR API to provide device/session/view/input access while retaining a chosen graphics engine and application-owned chart/scene rendering. Do not describe it as generating or editing visual assets. Its limited browser/device coverage and secure-context requirement make it unsuitable as a universal trading workflow dependency. [1] [2]

## Mobile, accessibility, and performance

Mobile phones with positional tracking can be XR devices, and official samples describe immersive AR on AR-enabled phones. This is not a guarantee of support on every mobile browser/OS/device. Test `navigator.xr` and requested session features at runtime; provide a usable non-XR fallback. HTTPS is required. Permissions/security and user intent matter. [1] [2] [3]

XR headsets and immersive sessions can obscure the HTML page, so ordinary page controls cannot be assumed visible or operable throughout an immersive session. Provide explicit entry/exit, keyboard/touch alternatives where applicable, clear instructions, and an equivalent non-spatial workflow; WebXR does not itself make content accessible. These are integration recommendations, not claims of built-in accessibility. The standard calls for low-latency immersive interaction and separate compositor behavior. App-side rendering still must meet device frame budgets; samples explicitly demonstrate fixed and dynamic framebuffer/viewport scaling as quality/performance trade-offs. [2] [3]

## Cost and limitations

**Integration cost:** Medium to high for production XR: HTTPS deployment, feature/session negotiation, WebGL (or compatible renderer) integration, XR-specific render loop/viewports, input and reference-space handling, target-device testing, performance tuning, and fallback/accessibility UX. The API does not remove the need to build the scene or acquire/create 3D content. [1] [2] [3]

**Limitations:** MDN explicitly marks the API experimental and not Baseline. Device availability, browser support, OS, hardware, permissions, and optional features vary. XR runtime availability and real-device performance remain unverified for HOPEFX deployment targets. No universally reliable cross-device experience should be assumed. [1] [2]

## License and attribution

The MDN documentation is, unless otherwise indicated, **CC BY-SA 2.5 or any later version**. Reuse requires attribution to “Mozilla Contributors,” the page title and link, a note of modifications, and distribution of reused/adapted documentation under the same license. MDN code sample licensing is not wholly determinate: samples added on/after 2010-08-20 are CC0, earlier ones MIT, and MDN says the current platform does not make this distinction reliably ascertainable. Do not assume a particular MDN snippet's license without identifying its provenance. [4]

The official Immersive Web samples repository uses the **MIT License**, copyright “Copyright 2018 The Immersive Web Community Group”; include the copyright and permission notice in copies or substantial portions. Repository notice: https://github.com/immersive-web/webxr-samples/blob/main/LICENSE. Individual 3D models are sourced from Poly and have per-model attribution in repository media/gltf folders; check each asset's notice before reuse. [3] [5]

The W3C specification is a standards document; this investigation does not rely on it as a reusable code/asset license. No sample model, image, or code was copied into HOPEFX. [2]

## References

[1]: https://developer.mozilla.org/en-US/docs/Web/API/WebXR_Device_API "WebXR Device API MDN"\
[2]: https://www.w3.org/TR/webxr/ "WebXR Device API W3C Recommendation"\
[3]: https://immersive-web.github.io/webxr-samples/ "Immersive Web WebXR samples"\
[4]: https://developer.mozilla.org/en-US/docs/MDN/Writing_guidelines/Attrib_copyright_license "MDN attribution and copyright licensing"\
[5]: https://github.com/immersive-web/webxr-samples/blob/main/LICENSE "WebXR samples MIT License"
