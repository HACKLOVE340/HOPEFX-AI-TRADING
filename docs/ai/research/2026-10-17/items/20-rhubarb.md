# Rhubarb Lip Sync

**Inspection date:** 2026-10-17\
**Primary source:** [DanielSWolf/rhubarb-lip-sync](https://github.com/DanielSWolf/rhubarb-lip-sync)

## Relevance and capability

Rhubarb Lip Sync is a desktop command-line tool that analyzes a voice recording and emits timed mouth-cue data for 2D character animation. It is relevant to HOPEFX AI Hub as an **offline audio-to-lip-sync-data generator** for an articulated/pose-based 2D character pipeline, not as a general-purpose AI character renderer. Its documented intended use includes games and animated cartoons. The project describes integrations for Adobe After Effects, Moho, OpenToonz, Spine, Vegas Pro, and Visionaire Studio. [1]

It maps speech timing to six required mouth poses (A–F) and up to three optional poses (G, H, X). The output is a sequence of time/shape cues, exportable as TSV, XML, or JSON; Moho/OpenToonz-compatible `.dat` switch files are also documented. Example CLI usage is `rhubarb -o output.txt my-recording.wav`. Supported input audio formats documented in the README are WAV and Ogg Vorbis. A plain-text transcript can be supplied to improve recognition. [1]

**Category distinction:** this is not a static-image generator, and it does not create or edit character artwork. For **articulated 2D/2.5D**, it generates timing/pose-selection data that an external runtime or animation editor can apply to mouth drawings/layers. It does not provide the drawings, scene composition, camera/parallax, or a complete 2.5D renderer. For **rigged 3D**, no native 3D mesh, blendshape, skeletal animation, or renderer output is documented; any conversion from the mouth-cue stream to a 3D rig would be custom integration, so native rigged-3D suitability is unverified and should not be assumed. Rhubarb performs **generation of cue data** from audio; rendering is delegated to the downstream application. It is not itself a runtime execution environment for HOPEFX Hub. [1]

## Interaction pattern and rendering

Verified interaction is CLI-based: provide an audio file, optionally a transcript and export options, then read the generated cue file. The program can report errors through stderr and nonzero exit status. The repository documents a graphical Spine utility as an application integration, plus editor-specific extras. No browser API, callable library/API contract, hosted service, or embedded mobile SDK was verified in the primary source. [1]

Rendering method: **not rendered by Rhubarb**. It outputs named mouth shapes at timestamps / intervals. A consumer must map cue identifiers to pre-existing mouth art or animation states and display/interpolate them. The README example describes timestamps and mouth poses, including in-between mouth shapes; this supports switching/pose animation, but no claim of pixel rendering, GPU rendering, or live real-time playback is supported. [1]

## Evidence level and review status

Evidence is **primary-source documentation level**: repository README and the repository's license document were opened and read. The documented command/output examples and integration claims are supported at the docs level. A local binary run, source-code/API review of implementation internals, and live integration demo were **not performed or verified**. The README links a demo video and editor integrations, but those were not relied on as runtime evidence. [1] [2]

## Recommendation: adapt for batch/preproduction; do not adopt as a renderer

**Adapt** the cue-generation concept for an optional offline authoring workflow if HOPEFX Hub needs simple 2D talking-character support: ingest voice audio (and preferably its transcript), convert emitted cue timestamps into the Hub's own normalized mouth-state track, then let the Hub's renderer play appropriate authored mouth poses. The stable, compact cue format is potentially useful as an interchange boundary. Validate output quality, timing behavior, and licensing of the exact shipped build/dependencies before implementation.

**Do not adopt** it as HOPEFX Hub's character-rendering layer, a static-image solution, a rigged-3D lip-sync solution, or an assumed live/browser/mobile capability. It does not render characters or provide an integrated runtime. For multilingual speech, the README distinguishes PocketSphinx, which recognizes English, from a language-independent phonetic recognizer whose results are described as usually less precise. That quality tradeoff should be tested against HOPEFX's actual languages and audio before choosing it. [1]

## Licence and attribution

The repository's `LICENSE.md` says Rhubarb Lip Sync is under the **MIT License**, and gives the exact copyright notice **Copyright (c) 2015-2016 Daniel Wolf**. For copies or substantial portions of the software, include the copyright notice and permission notice; the license also disclaims warranty and liability. The repository summarizes dependencies as MIT, BSD, or similar permissive terms, but the license file contains separate third-party notices (including Boost, CMU Sphinx acoustic model, C++ Format, Flite, and others). Preserve and review the notices for the precise version/package bundled rather than treating the project-level MIT statement as a replacement for dependency compliance. The license document states generated lip-sync data belongs to the user; treat that as the project's license summary, not independent legal advice. [2]

Attribution for a redistributed copy/substantial portion: retain the license text and notice, including “Copyright (c) 2015-2016 Daniel Wolf.” No endorsement is implied. The precise release artifact's dependency inventory and whether a proposed packaging method triggers any additional notices were not independently inspected.

## Mobile, accessibility, performance

The README lists Windows, macOS, and Linux desktop availability. It does not document Android/iOS packages, a browser/WASM build, accessibility features, or mobile-specific performance. Therefore mobile support is **unverified**, not established. CLI invocation and file-based outputs are authoring/backend-friendly but imply packaging or a server/worker bridge for app use; do not execute untrusted uploads without isolation and resource limits.

Accessibility is primarily determined by the consuming application and the authored poses. No screen-reader, captions, keyboard, or accessibility support is claimed by Rhubarb. Mouth cues alone are not captions or a transcript; provide independent captions/text and accessible controls in the host product.

The program uses multithreading and by default creates workers based on CPU core count; the CLI permits lowering the worker count. Documentation says more workers than CPU cores are not recommended and short files may use fewer workers. There are no verified benchmark figures or memory/latency guarantees. [1]

## Integration cost and limitations

**Estimated integration cost: moderate for offline 2D; high for a polished production/live workflow.** A minimal prototype needs a supported host binary, audio-file staging, process invocation, exit/error handling, and a parser for TSV/XML/JSON. A production integration additionally needs version/platform packaging, cancellation/timeouts, safe temporary-file cleanup, progress/log handling, transcript management, cue-to-art asset mapping, frame-rate/timebase conversion where applicable, and QA for pronunciation/accent/noise. If distributing the executable, retain relevant license notices and audit the included third-party notices. [1] [2]

Limitations evidenced by docs: WAV and Ogg Vorbis inputs; desktop CLI distribution; the two recognizer choices have language/accuracy tradeoffs; users need compatible authored mouth shapes; output is cues, not rendered animation; and outputs may be improved by transcript input. No verified service API, streaming/live-audio interface, web/mobile package, 3D rig adapter, automatic artwork creation, or guaranteed recognition accuracy was found in the inspected primary source. [1]

## References

[1]: https://github.com/DanielSWolf/rhubarb-lip-sync "Rhubarb Lip Sync repository and README"
[2]: https://github.com/DanielSWolf/rhubarb-lip-sync/blob/master/LICENSE.md "Rhubarb Lip Sync licence and third-party notices"
[3]: https://github.com/DanielSWolf/rhubarb-lip-sync/releases "Rhubarb Lip Sync releases"
