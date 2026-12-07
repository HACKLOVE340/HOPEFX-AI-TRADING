# 75 — Lottie web player (lottie-web)

**Inspection date:** 2026-10-17\
**Reference:** [airbnb/lottie-web](https://github.com/airbnb/lottie-web)\
**Capability:** Browser-side runtime player for JSON animation data exported from Adobe After Effects via Bodymovin. It is an execution/rendering runtime, not an animation-generation or authoring/editing tool. The export workflow is separately provided by Bodymovin/After Effects.

## Relevance to HOPEFX AI Hub

Useful when an interface needs small, authored motion graphics—e.g. status indicators, onboarding, empty states, or explanatory overlays—where vector-like scalable animation and code-controlled playback are preferable to a GIF/video. It is not itself a method for creating market animations, generating visual assets, editing compositions, or executing trading logic. Do not treat an animation as data visualization or a real-time financial signal without separately validating data binding and truthful representation.

## Rendering and interaction (verified in project documentation)

`lottie.loadAnimation({container, renderer, loop, autoplay, path})` loads a JSON animation into a DOM container and returns a controllable instance. The documented renderer choices are `svg`, `canvas`, and `html`; the code path and host DOM element determine how it draws. SVG uses DOM/SVG elements; Canvas uses the 2D canvas context; the project labels its third renderer HTML. No GPU/WebGL or 3D rendering claim is made. The player renders exported keyframed animation data in real time; it does not generate or edit the underlying animation.

Typical interaction is autoplay/loop, or explicit playback control through play, stop, goToAndStop, setSpeed, and setDirection; event listeners include complete, loopComplete, enterFrame, data_ready, data_failed, DOMLoaded, and destroy. `destroy` removes the animation DOM content. `setQuality`, freeze/unfreeze, and resize are also documented. The README recommends gzipping player and JSON in production. [1]

### Representation category

- **Static image:** Not the primary capability. JSON can include image assets and the player supports image layers, but those remain assets within an animation.
- **Articulated 2D/2.5D:** Best fit. After Effects compositions with shapes, text, masks, images, precomps, and limited 3D-layer support can be represented as animated layers. The project’s feature matrix says 3D layers are unsupported by SVG and Canvas and partially supported by HTML. This is not a general articulated-rig engine; support is determined by the exported feature subset. [1] [2]
- **Rigged 3D:** Not a suitable 3D scene/rig renderer. There is no evidence in the inspected docs of mesh, skeletal rig, camera, or WebGL scene support. “3D layers” in its matrix should not be conflated with rigged 3D rendering. [2]

## Evidence and limitations

**Evidence level: documentation/source.** The primary GitHub README and feature wiki were read; package metadata was inspected. No live demo/runtime was executed in this research, so platform-specific performance and visual fidelity are not independently measured. README documents partial support for some masks and expressions, and specifically warns that masks can impose a large performance hit. It notes unsupported video, audio, and image sequences. Excessive shape nodes/large shapes can reduce performance. [1] [2]

The wiki’s renderer feature matrix is explicitly feature-by-renderer: precomps, solids, images, shapes, trim paths, dashes, and time remapping are marked supported across SVG/Canvas/HTML; other masks and expressions are partial; expanded masks and track mattes are absent from SVG/Canvas; 3D layers are partial only in HTML. Treat individual After Effects features as compatibility risks and inspect the Bodymovin report/export rather than assuming full After Effects parity. [2]

## Mobile, accessibility, and performance

The reference is the **web** player. The README identifies separate native mobile Lottie libraries, so do not infer this exact browser package is a native iOS/Android player. Responsive sizing/resize is documented. Its playback methods support user-controlled pause/stop and reduced-motion integration can be implemented by the host application, but automatic reduced-motion behavior was not verified in the inspected docs.

README documents SVG `rendererSettings.title` and `description` that add SVG `<title>` and `<desc>` elements. This helps label an animation but does not by itself establish complete screen-reader behavior, keyboard interaction, or accessibility compliance. Provide an equivalent textual status/meaning outside the motion and controls when relevant. [1]

Performance is real-time and depends on animation complexity and renderer. Project advice: reduce unnecessary After Effects content and shape nodes; avoid huge shapes used only as small masks; masks may be expensive; gzip JSON and player; `setQuality` offers a quality/performance tradeoff. No benchmark or guaranteed frame rate was found. [1]

## Recommendation

**Adapt.** Use for bounded, decorative or explanatory 2D motion when a compatible Bodymovin export exists and the animation is materially better than CSS or a static asset. Prefer a static fallback/poster, provide pause/stop for nonessential motion, and test target browsers/devices with the actual exported JSON. Select SVG/Canvas/HTML based on required feature compatibility and measured behavior. Reject it as a generation/editing system, trading execution engine, general 3D renderer, or substitute for accessible textual information.

## Integration cost and limitations

Moderate web integration cost: install `lottie-web` (README also documents Bower and direct player script), supply JSON or a path plus a container, choose renderer, and manage lifecycle/events. The player API is straightforward, but producing assets requires a compatible After Effects/Bodymovin workflow or existing JSON exports. Asset QA is the larger risk: After Effects feature support varies by renderer; external image assets may need to accompany JSON; repeated use of animationData with repeaters requires deep cloning per README; Safari SVG mask references may require `setLocationHref`. Avoid assuming the documented historical feature matrix covers every current browser/runtime combination. [1] [2] [3]

## Licence and attribution

The inspected `package.json` declares **MIT** (`"license": "MIT"`). Attribute the library as **lottie-web, Airbnb, MIT License**, and retain the copyright and permission notice when redistributing copies or substantial portions. The repository’s LICENSE endpoint could not be extracted by the text fetcher in this inspection; exact year/name wording in the license file was therefore not independently verified. The package metadata is the primary verified licence declaration. This covers the player package, not the separately created animation content, After Effects/Bodymovin tools, or third-party assets; verify those rights independently. [3] [4]

## References

[1]: https://github.com/airbnb/lottie-web/blob/master/README.md "lottie-web README"
[2]: https://github.com/airbnb/lottie-web/wiki/Features "lottie-web feature support matrix"
[3]: https://raw.githubusercontent.com/airbnb/lottie-web/master/package.json "lottie-web package metadata"
[4]: https://raw.githubusercontent.com/airbnb/lottie-web/master/LICENSE "lottie-web license file"
