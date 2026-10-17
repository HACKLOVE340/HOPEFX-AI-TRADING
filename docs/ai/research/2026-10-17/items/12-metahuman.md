# Unreal Engine MetaHuman — HOPEFX AI Hub reference note

**Inspection date:** 2026-10-17\
**Reference:** [MetaHuman](https://www.metahuman.com/)\
**Scope:** The named MetaHuman reference and its linked official Epic documentation/repository only. This is a digital-human character creation, rigging, animation, and integration technology assessment, not a claim that MetaHuman provides an AI trading avatar product.

## Relevance and capability

MetaHuman is relevant as a source of high-fidelity, customizable human-character assets for a future HOPEFX experience that needs a human presenter, guide, or character. Epic describes it as creating and animating bespoke digital humans for 3D projects. The current creation workflow is in Unreal Engine: MetaHuman Creator is an editor for face, body, hairstyle, clothing, and materials, and produces game-ready assets fully rigged for animation. UE 5.6 integrated Creator into the engine; the prior web Creator is no longer accepting new users. [1] [2] [3]

The tool supports **generation/authoring** of a character from presets, scans, sculpts, or custom meshes; **editing** includes blending, sculpting, transforming, and customizing appearance. MetaHuman Animator supports driving animation from capture inputs and audio according to Epic’s product pages/release information. This is not itself a conversational agent, speech-understanding system, trading-data interface, or execution engine. Any AI dialogue, market-data access, decision logic, authentication, and order execution would be a separate application/backend responsibility. [2] [3] [4]

## Visual class and rendering

- **Primary classification: rigged 3D.** Epic documents fully rigged characters and a 3D Unreal Engine asset workflow. OpenRigLogic’s runtime rig evaluation is also described as the same evaluation used in Unreal Engine. [2] [5]
- **Static image:** Not the product’s defining output or interaction; images shown on the marketing site are promotional examples. No static-image-only rendering method was verified.
- **Articulated 2D/2.5D:** Not verified or offered as the reference workflow. Do not classify MetaHuman itself as a 2D avatar system.
- **Rendering method:** For characters in the Unreal workflow, real-time 3D rendering in Unreal Engine is supported by the documentation and product description. Outside Unreal, OpenRigLogic provides rig evaluation libraries, not a complete renderer; host application/rendering pipeline must supply character drawing, materials, and scene rendering. The reference says characters can be deployed with a chosen engine/rendering environment, but it does not document a turnkey browser renderer. [1] [5]

The official site demonstrates this primarily through marketing content and use-case showcases. I did not verify a playable browser demo or inspect a live interactive MetaHuman runtime; the former web Creator is no longer accepting new users. Thus the evidence supports documented capability, not hands-on runtime performance for HOPEFX. [3]

## Interaction pattern and evidence level

**Pattern:** Character authoring through an editor and asset pipeline; subsequent character animation is driven by performance capture or audio/animation systems. Viewer-side interaction is determined by the host application. MetaHuman does not establish a chat widget, click-to-speak control, or trading workflow in the inspected source.

**Evidence:**
- **Docs/source:** High confidence for character authoring, rigging, supported workflow, licensing statements, and OpenRigLogic library scope based on Epic documentation and its GitHub repository. [2] [3] [5]
- **Runtime:** Not independently exercised. Site examples and promotional material do not establish real-time behavior or device performance in this research session.
- **Licence/source:** Official MetaHuman licensing page and Epic’s published Unreal license summary checked; repository MIT license text checked. [6] [7] [8]

## Recommendation: adapt selectively; do not adopt as the whole avatar stack

**Adapt** MetaHuman if HOPEFX has a justified need for a premium, close-up, expressive 3D character and can support the 3D asset pipeline. Use the actual UE character/animation workflow for a UE-based product, or investigate OpenRigLogic for a non-UE native integration where custom rig evaluation is useful. Its principal value is expressive 3D character assets and facial/body rig behavior, not an out-of-the-box web component.

**Reject as a default for a lightweight web/mobile trading interface** unless the visual requirement warrants the production and runtime cost. It introduces an Unreal project/asset pipeline or a substantial custom non-UE integration, and does not provide the application logic for safe financial interaction. A simpler 2D or lightweight 3D avatar may be more proportionate, but that is a product choice rather than a capability claim about MetaHuman.

## Licence and attribution

Epic’s MetaHuman licensing page says MetaHuman is included in the standard Unreal Engine license, free for users making under **US$1 million revenue**, and standard Unreal Engine terms apply above that threshold. Epic’s current Unreal license summary describes a **5% royalty on lifetime gross revenue above $1 million directly attributable to a UE product** that relies on engine code at runtime and is licensed to third-party end users; Epic Games Store revenue is royalty-free. The precise use case and applicable license version should be checked against the full governing agreement before release. The MetaHuman page states that MetaHuman-related technology and tools provided within Unreal Engine are Licensed Technology under the Unreal Engine license. [6] [7]

**OpenRigLogic code is separately MIT licensed.** The repository’s license text says copyright © 2026 Epic Games, Inc.; permission is granted to use, copy, modify, merge, publish, distribute, sublicense, and sell, subject to including the copyright and permission notice in copies or substantial portions. It is provided “AS IS” without warranty. This MIT grant applies to the code, not automatically to MetaHuman character assets, textures, sample assets, or related third-party content. The repository says its separate sample assets and Faceboard Control Rig are acquired from Fab under the Fab Standard License. [5] [8]

**Attribution:** Preserve the OpenRigLogic MIT copyright and license notice if distributing its code or substantial portions. No marketing-page attribution requirement for MetaHuman assets was identified in the inspected license summary; do not infer that omission waives asset/engine agreement obligations. Check the applicable UE EULA and asset-specific license, including Fab terms, for the intended distribution. [5] [6] [8]

## Mobile, accessibility, and performance

Epic’s 5.8 announcement says Experimental MetaHuman Collections can scale crowds to hundreds of characters on mobile and thousands on higher-end platforms using a distance-based transition between high-fidelity Actors and lower-fidelity Instanced Skinned Meshes, with optional lower-memory scalable face normal maps. That is a crowd workflow, not evidence that a full-fidelity individual MetaHuman runs smoothly on every phone. OpenRigLogic describes broad platform support including mobile, consoles, Windows, Linux, and macOS, but this speaks to its rig library, not a guaranteed complete MetaHuman renderer on all those targets. [4] [5]

For Unreal Engine 5, Epic recommends 32 GB RAM and 8 GB or more graphics RAM, with DirectX 12-compatible graphics for its stated recommended workstation baseline. Advanced features such as Lumen and Nanite have additional GPU/API requirements. These are engine-level development/rendering requirements, not a guaranteed minimum for every MetaHuman target. Benchmark the exact assembled character, hair, clothing, lighting, animation, and target device; use appropriate LODs and profile GPU, CPU, memory, and thermal behavior. [9]

**Accessibility:** No MetaHuman-specific accessibility conformance or screen-reader guidance was located in the reviewed primary sources. A rendered character is not a substitute for accessible text, keyboard-operable controls, captions/transcripts, contrast, reduced-motion options, or a non-avatar path to critical trading information and actions. HOPEFX must implement these at the host-product level.

## Integration cost and limitations

- **UE-native path:** Requires Unreal Engine installation, MetaHuman Creator Core Data, project/plugin setup, character creation, asset assembly, integration into a level, and deployment/testing. Epic documents this workflow directly. This is substantial compared with embedding a web avatar asset. [2]
- **Non-UE path:** OpenRigLogic is native C++ with Python bindings for DNA reading/writing and optimized real-time rig evaluation. CMake 3.14+ and a C++11+ compiler are listed. Integration requires the developer to build the library and implement/own the surrounding character, animation, renderer, and content pipeline. [5]
- **Asset caveats:** The repository says the DCC export includes head/body DNA and textures, but groom and clothing information are not currently included in that package. Sample assets are separately licensed through Fab. [5]
- **Versioning:** OpenRigLogic uses experimental `main` and version-matched stable branches; the README recommends a numbered branch for production compatibility. Mixing branches and assets can create compatibility risk. [5]
- **Operational limitation:** Creator is now Unreal-integrated; new users cannot start with the old web application. The inspected reference does not provide an embeddable web character viewer or turnkey conversational-avatar SDK. [3]

## References

[1]: https://www.metahuman.com/ "MetaHuman official home page"
[2]: https://dev.epicgames.com/documentation/en-us/metahuman/metahuman-creator "MetaHuman Creator documentation"
[3]: https://www.metahuman.com/creator-download "MetaHuman Creator download and web-app status"
[4]: https://www.metahuman.com/news/metahuman-5-8-is-now-available "MetaHuman 5.8 release announcement"
[5]: https://github.com/EpicGames/OpenRigLogic "Epic Games OpenRigLogic repository and integration README"
[6]: https://www.metahuman.com/license "MetaHuman licensing"
[7]: https://www.unrealengine.com/license "Unreal Engine license summary"
[8]: https://github.com/EpicGames/OpenRigLogic/blob/main/LICENSE "OpenRigLogic MIT License"
[9]: https://dev.epicgames.com/documentation/unreal-engine/hardware-and-software-specifications-for-unreal-engine?lang=en-US "Unreal Engine hardware and software specifications"
[10]: https://www.metahuman.com/uses "MetaHuman use cases"
[11]: https://www.metahuman.com/devkit "MetaHuman Devkit overview"
