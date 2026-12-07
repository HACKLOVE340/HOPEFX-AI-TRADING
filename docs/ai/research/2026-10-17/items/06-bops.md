# Bops — mascot and interface reference

**Reference inspected:** [OrgoAI/bops at pinned commit `62c7f98d8873707cf792ee518e06868d4f622cde`](https://github.com/OrgoAI/bops/tree/62c7f98d8873707cf792ee518e06868d4f622cde)\
**Inspection date:** 2026-10-17\
**Commit date:** 2026-10-16 (verified with `git log -1` after checking out the specified SHA).

## Relevance and verified interaction

Bops is an open-source Mac desktop app for teams of business-operation AI bots. The visual reference is the plush-like bot mascot “Boppy” and its variant bot characters, not an interactive avatar engine. The README describes bots working across inbox, pipeline, invoices and reports; specialists are represented as members of a bot team, with a main bot that coordinates work. The mascot's eyes change with activity: `BusyBots` context selects an awake or idle mood according to whether the bot is busy. A first-load scene shows Boppy bobbing with headphones and music notes. This is a small status/brand interaction, not user-driven character control, speech animation, or a generative character workflow. [1] [2] [3]

The source separates compact in-app mascot marks from shared image assets. The React component uses `mascotMarkup(...)` inside an inline SVG (`viewBox="0 0 40 40"`); the loading scene repeats the mascot SVG and adds CSS motion and SVG music-note shapes. A separate set of fixed PNG/JPG bot portraits is present in `cloud/public/mascot/` and `edge/public/mascot/`, with named/color variants such as `main-0A0A0A`, `otto-E9FF3B`, `penny-FF6FB5`, `rook-47C46B`, and `blob-*`. The cloud documentation says these files are served as bot pictures (including Slack icon URLs). So Bops includes both inline vector rendering for the app mark and raster portraits for integrations; it is not a 3D avatar system. [2] [3] [4]

## Rendering category and evidence

- **Static image:** Yes, accompanying bot portraits exist as PNG/JPG. Their use is identified as bot pictures/Slack icons in the cloud README. [4]
- **Articulated 2D/2.5D:** Verified 2D vector drawing. The source constructs SVG from constant markup and animates transforms/opacity with CSS keyframes. The loading sequence bobs, squashes/tilts, animates a shadow and sends musical notes outward. This is limited CSS/SVG motion, not skeletal/articulated rigging and not 2.5D. `prefers-reduced-motion: reduce` disables the mascot and shadow animation and hides the notes. [2] [3]
- **Rigged 3D:** Not found in the pinned source; no Three.js/GLB avatar pipeline or rigging is evidenced by the inspected implementation/assets.
- **Rendering versus generation/editing/execution:** Rendering is ordinary React/SVG plus CSS animation in the UI. There is no evidence that the mascot is generated, edited, or executed as a character by an AI model. Bot task execution is a separate product capability and should not be conflated with avatar rendering. The repository describes agent tasks, while the mascot component itself is deterministic UI code. [1] [2]

**Evidence level:** Primary source/code (high confidence for the implementation and license); README/docs (primary-source product/context evidence). No live runtime/demo was launched or independently tested. README includes screenshots, but appearance/runtime beyond what the source demonstrates is not treated as verified.

## Recommendation for HOPEFX AI Hub

**Adapt the interaction pattern; do not adopt Bops branding/art.** A small vector status avatar with a restrained idle/busy visual distinction can communicate agent state without turning a trading dashboard into a character-heavy experience. Keep status meaning explicit and redundant (e.g. text label or accessible name, not color/eyes alone); use a static image fallback for constrained contexts. CSS/SVG is an appropriate low-cost approach for a few simple states. Do not copy Boppy, the logo, names, or mascot drawings: Bops, its logo, and bot mascots are stated trademarks, and the code license does not grant their marks. Instead, create original HOPEFX identity and visuals. [5]

## Mobile, accessibility, and performance

The observed mark is a 40×40 viewBox that accepts a configurable size, which is naturally scalable and likely inexpensive to render compared with canvas/WebGL. The supplied CSS includes a `prefers-reduced-motion` branch for the loading scene. Those are useful patterns to adapt. The component itself has no explicit accessible label in the inspected JSX; loading scene is `aria-hidden="true"`, while its separate text label is rendered adjacent. A production integration should give informative status a semantic text/ARIA representation and preserve focus/contrast; do not infer accessibility compliance from reduced-motion support alone. No mobile viewport/runtime measurements, assistive-technology testing, or performance benchmarks were performed. Responsive small-icon suitability is a source-based inference only. [2] [3]

## Integration cost and limitations

**Estimated low cost** to reproduce the general pattern in an existing React web UI: a small SVG component, a finite state-to-expression mapping, and CSS keyframes/reduced-motion handling. This is an estimate, not a measured integration. Copying Bops implementation code would require complying with FSL terms, preserving notices and evaluating whether the intended use is a competing product. The app itself is Electron/Next.js and the published app requirement is Mac with Apple silicon; it is not evidence of a drop-in standalone avatar package or a tested mobile implementation. Fixed raster portraits can be served to channels such as Slack, but are static. The repository's source is not a character authoring tool or avatar API. [1] [4] [5] [6]

## License and attribution

The repository's root `LICENSE` identifies **Functional Source License, Version 1.1, ALv2 Future License (FSL-1.1-ALv2)** and gives the notice **“Copyright 2026 Nick Vasilescu and Organic Intelligence, Inc.”** The license allows permitted uses other than a “Competing Use”; it defines that as making the software available in a commercial product/service that substitutes for Bops, another licensor product built with it, or offers the same/substantially similar functionality. Copies, modifications and derivatives remain under these terms; redistributed versions must include the license or a link and retain copyright notices. Each version becomes available under Apache License 2.0 on its second anniversary, per the license's future-license clause. Review the exact pinned license before any code reuse; the repository README itself characterizes it as fair source, not conventional permissive open source. [5]

The project additionally says **“Bops,” the Bops logo, and bot mascots are trademarks of Organic Intelligence, Inc.** It says the license covers code, not the name or logo; redistributed modified versions/services should use a different name and logo. Therefore, even where source-code reuse is permissible, do not reuse Bops marks or mascot art as HOPEFX branding. Separately, `THIRD_PARTY_NOTICES.md` identifies `components/message-ui/` as adapted from `imessage-ui` under MIT; that notice is not a grant for the Bops mascot and does not alter the FSL/brand limits above. [5] [7]

## References

[1]: https://github.com/OrgoAI/bops/tree/62c7f98d8873707cf792ee518e06868d4f622cde "Bops repository at pinned commit"
[2]: https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/components/app/mascot.tsx "Mascot React component at pinned commit"
[3]: https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/app/globals.css "Mascot animation and reduced-motion styles at pinned commit"
[4]: https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/cloud/README.md "Cloud API and bot-picture documentation at pinned commit"
[5]: https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/LICENSE "FSL-1.1-ALv2 license text at pinned commit"
[6]: https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/README.md "Bops description, architecture and platform requirements at pinned commit"
[7]: https://github.com/OrgoAI/bops/blob/62c7f98d8873707cf792ee518e06868d4f622cde/TRADEMARK.md "Bops trademark terms at pinned commit"
