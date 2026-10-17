# Mozilla Hubs — source archive / HOPEFX AI Hub relevance

**Inspection date:** 2026-10-17\
**Reference requested:** [MozillaReality GitHub organization](https://github.com/MozillaReality)\
**Classification:** Interactive, browser-based multi-user 3D virtual space platform. This is not an image-generation model or a standalone rendering API.

## What it does and relevance

Mozilla Hubs is an open-source client for shared online 3D rooms. Its characteristic interaction is joining a room by URL, moving around a scene as an avatar, and communicating with other participants through spatialized audio; users can share media and 3D content in the room. Official docs describe browser access on desktop, tablet and mobile in 2D, and VR when supported. Spoke is described as a browser-based scene editor for assembling environments from uploaded 3D models, images and other files. This makes Hubs relevant as an interaction/experience reference for a HOPEFX AI Hub—e.g. shared immersive rooms, avatar presence, spatial media, or an optional virtual showroom—not as a direct answer to generating AI images or financial content. Docs warn that a significant portion is outdated, so use claims about specific current product behavior cautiously. [1] [2]

Mozilla's hosted Hubs service ended on 2024-05-31: the demo server and Hubs Cloud instance creation are no longer available. The MozillaReality organization itself is marked archived and unmaintained; its page directs users to Hubs Foundation repositories. Thus, a working Mozilla-hosted demo was not available/verified on inspection date. The Hubs Foundation docs describe Community Edition as the maintained path and say it has the same user experience. [1] [3]

## Capability and rendering classification

- **Static image:** Not the core product. Images can be placed/shared as room media, but Hubs is not a static-image renderer or image-generation service. [2]
- **Articulated 2D/2.5D:** Not the core rendering method. Desktop/mobile 2D access is documented as a way to explore the 3D space, not evidence of a separate 2.5D renderer. [2]
- **Rigged 3D:** 3D virtual spaces and avatars are part of the experience. Documentation supports customizable/uploaded avatars and environments; specific avatar rig format/retargeting behavior was not verified from inspected sources, so do not assume a particular rig pipeline. [2]
- **Verified rendering method:** Client dependency manifest directly includes A-Frame and a customized Three.js fork, plus WebXR polyfill and physics-related dependencies. This supports describing the client as WebGL/Three.js-based 3D with A-Frame scene framework and WebXR integration. This is source/dependency evidence, not a runtime profiling result. [4]
- **Generation/editing/execution distinction:** Hubs primarily renders and runs a real-time, multi-user scene. Spoke is the scene authoring/editor component. Neither inspected source establishes AI generation. It does not itself create/edit financial analyses or execute trades; those functions would need separate HOPEFX services and interfaces.

## Interaction and integration pattern

The documented user journey is browser-based room access via URL with no app-store install, avatar presence, movement/exploration, spatial audio, and sharing media/3D objects. Spoke supports scene preparation. The client repository directs self-hosters to Community Edition; its development quick start requires Node.js 16.16.0, `npm ci`, and `npm run dev`, and warns that the local client still connects to development Reticulum services unavailable outside localhost. The README identifies Reticulum as the Phoenix backend for state/presence, Networked A-Frame, and Hubs-Ops infrastructure. These signals mean this is not a drop-in widget: operating the complete platform entails coordinating client, backend and deployment/infrastructure. [2] [4] [5]

## Evidence level and confidence

**Docs/source/runtime:** Documentation and source inspected; **runtime not verified**. The GitHub client README and package manifest were readable. Mozilla's hosted service is explicitly discontinued, so no official live demo could be tested. We did not build or run the self-hosted stack. Rendering classification is inferred from direct package dependencies, not a frame capture or browser GPU inspection. Current docs explicitly flag outdated content. [1] [2] [3] [4]

## Recommendation

**Adapt selectively; reject as a direct rendering/generation dependency.** The useful design patterns are link-based room joining, avatar presence, shared spatial media, and a browser scene editor for optional immersive collaboration. Reuse should be considered only if HOPEFX has a clear need for multi-user spatial interaction and is willing to own a sizable, separate service stack. For standard financial dashboards, AI chat, charting, static visuals, or generated assets, Hubs is overpowered and operationally mismatched. Do not treat the archived MozillaReality organization or shutdown Mozilla demo as an available managed service. Evaluate the currently maintained Hubs Foundation Community Edition independently before committing to it.

## Licence and attribution

The Hubs client repository README states **Mozilla Public License 2.0**, and `package.json` declares `MPL-2.0`; the repository LICENSE contains the complete MPL 2.0 text. MPL 2.0 permits use, modification, distribution and inclusion in a larger work subject to its conditions. In particular, distributed covered source modifications must remain under MPL and recipients must be told how to obtain the licence; executable distribution must make covered source available; preserve existing licence notices. Separate files in a Larger Work can be under other terms. The license grants no trademark rights. Include the MPL 2.0 text and preserve upstream notices if redistributing covered code; assess bundled dependencies and assets separately rather than assuming they share this licence. Suggested attribution: “Mozilla Hubs client, Hubs Foundation, licensed under MPL 2.0” (adapt to actual files and notices used). [4] [6]

## Mobile, accessibility and performance

Docs explicitly say desktop, laptop, tablet and mobile can explore in 2D, and headset users can use VR; specific supported browsers are linked from the docs but were not independently tested here. This is evidence of intended platform coverage, not a guarantee on every handset. Real-time 3D, networked presence, audio/video and user-supplied models/media imply meaningful GPU, bandwidth, battery and server requirements; this is an engineering implication, not a measured benchmark. No performance numbers were found in inspected sources. The material inspected did not provide an accessibility conformance statement or verified keyboard/screen-reader audit; accessibility compliance therefore remains unverified. [2] [4]

## Integration cost and limitations

**Cost/complexity: high** for a complete deployment. The client alone is insufficient; the repository points to Reticulum backend services, Networked A-Frame and Hubs-Ops/AWS infrastructure. Development setup has legacy Node version requirements, local hostname/HTTPS configuration, and README notes that developer infrastructure is “not operational anymore.” Mozilla hosted offering is gone. Hubs Foundation provides the Community Edition route, but the reviewed pages do not establish its current cloud cost, service-level commitments, deployment effort for HOPEFX, or compatibility with an existing product. That needs a separate implementation proof-of-concept. Large 3D scenes and live communication also create asset optimization, moderation, privacy, security and operational responsibilities absent from a static graphics integration. [1] [2] [4] [5]

## References

[1]: https://docs.hubsfoundation.org/ "Hubs Foundation documentation overview"
[2]: https://docs.hubsfoundation.org/ "Hubs documentation on collaboration, supported devices, and Spoke"
[3]: https://support.mozilla.org/en-US/kb/end-support-mozilla-hubs "Mozilla support notice on end of Hubs support"
[4]: https://github.com/Hubs-Foundation/hubs "Hubs client repository README and source"
[5]: https://github.com/Hubs-Foundation/hubs-ops "Hubs-ops infrastructure repository"
[6]: https://github.com/Hubs-Foundation/hubs/blob/master/LICENSE "Hubs client MPL 2.0 licence file"
[7]: https://github.com/MozillaReality "Archived MozillaReality GitHub organization"
[8]: https://raw.githubusercontent.com/Hubs-Foundation/hubs/master/package.json "Hubs client package manifest"
