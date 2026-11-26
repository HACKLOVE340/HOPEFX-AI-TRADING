> **Handover snapshot, written during the 2026-11 consolidation.** Figures and claims are as of that
> date and may be stale; the scripts and registers (`python scripts/backlog_report.py`,
> `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the source of truth, not this file.
> The same owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were added
> 2026-11-26). Content below is unchanged from the original.

# Plugin / MCP / skill survey for a 3D AI presence

Date 2026-11-12. Read-only. Only some skills were loaded (see coverage); the rest are listed by description only and marked UNVERIFIED.

## 1. Skills (loaded = read instructions)
| Skill | Offers | Needs | Plain browser, no install? |
|---|---|---|---|
| playcanvas:find-examples (LOADED) | Fetches official PlayCanvas engine example .mjs files via `gh api` from github playcanvas/engine at the installed tag; Web Components and React example pages | PlayCanvas engine (not three.js), gh CLI, node | No: different engine than our three@0.186.1; example assets must be fetched from the repo |
| playcanvas:inspect-glb (LOADED) | node script that reports GLB dims, bounds, clips, joints, morphs | node (`scripts/inspect.mjs`) | Dev-time tool only; engine-agnostic, useful to vet a GLB before embedding |
| playcanvas:assemble-scene, light-scene, configure-animation, calibrate-model, load-assets, bake-lighting (NOT loaded, by name/description) | Scene assembly, lighting, animation setup for PlayCanvas | PlayCanvas | UNVERIFIED; wrong engine |
| animation-studio (LOADED) | Canvas-2D film maker: hand-drawn characters (`Ch.person`, gestures, lip-sync), renders mp4 | node 22, ffmpeg, Chrome; output is video | No: 2D, not real-time 3D, not PBR |
| car-image:car-3d (LOADED) | Paid API (100 credits per model) producing GLB/USDZ of real vehicles | Car Image account/API key | Vehicles only; not characters; paid |
| meta-vr:*, unity:*, unreal-engine-skills-for-claude-code:* (NOT loaded) | Quest/Unity/Unreal workflows | Those engines/SDKs | UNVERIFIED; clearly not a plain-browser path. `meta-vr:hz-iwsdk-webxr` is WebXR but VR-focused (UNVERIFIED) |
| design-superpowers, figma:* (figma-shaders, figma-implement-motion), remotion:*, huggingface-skills:transformers-js, CADBuildr:*, vectorlab-ux-skills, ui-ux-pro-max, frontend-design (NOT loaded) | 2D design / video / ML / CAD guidance | various | UNVERIFIED; no 3D character or scene templates expected from names |
| No three.js/WebGL skill exists in the skill list (searched by name: none). `anthropic-skills:web-artifacts-builder` and `algorithmic-art` are generic (UNVERIFIED). |

## 2. MCP tools
- **Three_js_3D_Viewer**: responds. `learn_threejs` returns docs only: globals THREE (r181), OrbitControls, EffectComposer, RenderPass, UnrealBloomPass. Examples are a rotating cube and OrbitControls sphere. No scene gallery, no model catalogue, no GLTFLoader or glTF assets exposed (GLTFLoader global UNVERIFIED; not in the listed globals). `show_threejs_scene` not exercised (it only renders code in a host widget).
- **UX_Pilot**: responds. `list-community-templates` returned 20 2D UI templates (Datalyze, Bloom, Ledger Noir, Sleek Concert Stage, "OpenAI Astra Shape Cue - particle shapes for websites and React apps"). None 3D-character. The particle-shape template is the only loosely relevant item (shape-shifting forms, but 2D/particles; contents UNVERIFIED, not opened).
- **Figma**: `whoami` responds (starter team, View seat). Tools exist for shaders (`create_shader`, `list_shaders`) and motion, but no 3D character library; not probed further.
- Failed to connect (from session header, exact text): many plugin servers, e.g. 3doptix, a1-gallery, animatedwebs, adobe-for-creativity, ai-video-editor: `ERR_PROXY_TUNNEL "Proxy refused to open a tunnel: 403 Forbidden"`; adb-mcp, 1password: `ENOENT "Executable not found in $PATH: stdio"`; accelbyte, activecampaign: `INVALID_CONFIG`; agent-memory: `CONNECTION_CLOSED`. 229 more not listed in the header, so UNVERIFIED which of those might have been 3D relevant.
- Needing OAuth: Synapse_org, datadog, bigquery, gitlab (irrelevant).

## 3. The Xbot / Michelle / Soldier hint
No connected plugin exposes those or any character gallery. The three characters match the three.js repo's `examples/models/gltf/` (Xbot.glb, Michelle.glb, Soldier.glb) used by `webgl_animation_skinning_blending` / `webgl_loader_gltf` style examples; that is from general knowledge, UNVERIFIED here (no network fetch of the repo done). The owner most likely saw them in the three.js examples site, not a plugin. The Three_js_3D_Viewer connector shows none of them.
Licence (UNVERIFIED, from memory): three.js code is MIT; Soldier, Michelle and Xbot originate from Mixamo and the three.js examples README notes per-model attribution. Mixamo terms permit use in projects but restrict redistributing the raw assets standalone. Verify the exact text in `three.js/examples/models/gltf/` before bundling; I did not quote it because I did not read it.

## 4. Viable options
1. **three.js repo example models via jsdelivr** (cdn.jsdelivr.net/gh/mrdoob/three.js@r1xx/examples/models/gltf/...). Saves: real skinned PBR characters with clips (Xbot walk/idle, Soldier idle/walk/run, Michelle dance). Cost: runtime fetch from CDN violates "no external fetches"; to comply, embed as data URI (sizes UNVERIFIED, Michelle/Soldier are on the order of a few MB, base64 inflates 33%). Licence ambiguity above. Needs GLTFLoader + SkeletonUtils + optionally DRACO none. Fit: ok if embedded and size under budget.
2. **Build procedurally in three@0.186.1 (no assets)**: platform, five curved glass panels (CylinderGeometry arc segments + MeshPhysicalMaterial transmission), rooms as group transitions, shape-shifting via morph targets/instanced points, secondary physics via simple verlet on hair/cape bones. Cost: our own work; saves licence and size problems; fits every constraint. Character stays stylised.
3. **UX Pilot "OpenAI Astra Shape Cue" template** for shape-shifting inspiration only; contents UNVERIFIED, particle-based. Marginal.

## 5. Recommendation
- Use option 2 as the base. Add option 1 only for one character, after verifying licence text and embedding one GLB as a data URI, accepting the size cost.
- Optionally use `playcanvas:inspect-glb` script (engine-agnostic) to vet any GLB's clips and size before embedding.
- Do NOT bother with: Three_js_3D_Viewer (no catalogue, docs only), playcanvas:* build/assemble/light skills (wrong engine, runtime we do not use), animation-studio (2D video), car-image:car-3d (cars, paid), meta-vr/unity/unreal skills (engines we lack), UX Pilot/Figma templates (2D).
