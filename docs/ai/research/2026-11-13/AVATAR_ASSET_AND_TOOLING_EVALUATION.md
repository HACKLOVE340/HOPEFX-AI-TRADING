# Avatar asset and tooling evaluation — 2026-11-13

Input to [ADR 0061](../../../decisions/0061-a-rigged-3d-character-for-the-presence-beside-the-artwork.md)
(proposed). A dated research record: every claim below was read from the
project's own README or LICENSE on **2026-11-13** (fetched from
`raw.githubusercontent.com`, default branch) unless marked otherwise.
Anything not read from a primary source is marked **UNVERIFIED**. Nothing here
was installed, run or added to the repository.

Hard rule for all of it: the presence is **superadmin only** (owner,
2026-11-13), and a tool that executes code must never run on a server or near
the trading backend.

## 1. Tools

### 1.1 Blender MCP (ahujasid/blender-mcp)

Sources: <https://github.com/ahujasid/blender-mcp> README and LICENSE, read 2026-11-13.

| Question | What the source says |
|---|---|
| Code licence | MIT ("Copyright (c) 2025 Siddharth Ahuja") |
| Affiliation | README: "This is a third-party integration and not made by Blender" |
| How it works | A Blender add-on "creates a socket server within Blender to receive and execute commands"; an MCP server connects to it. Defaults `BLENDER_HOST=localhost`, `BLENDER_PORT=9876` |
| Code execution | Tool `execute_blender_code` — "Run Python in your live Blender". README: "allows running arbitrary Python code in Blender … potentially dangerous". "By default, the AI can run any Python code in Blender"; an opt-in `BLENDER_MCP_SAFE_MODE=1` screens scripts |
| Authentication | README: "the addon's socket server has no authentication or encryption, so anyone who can reach that port can run Python inside Blender. Keep it on `localhost`" |
| Telemetry | README calls telemetry "opt-in", **but** says a minimal anonymous usage record (install ID, session ID, tool name, success, duration, versions, OS, timestamp) is collected **by default without opt-in**; `DISABLE_TELEMETRY=true` turns it off entirely |
| Network features | Optional asset imports (Poly Haven, Sketchfab, Poly Pizza) and hosted generators (Tripo, Hunyuan3D, Hyper3D Rodin, Meshy, World Labs) |
| Licence of outputs | Not stated by the README. Assets imported through it carry their own source licences (the README says Poly Haven imports record `polyhaven_licence`). Otherwise **UNVERIFIED** |
| Rigged character with blendshapes | Not a generator of its own; Blender can rig and author shape keys by hand. Whether its generators return rigged models: **UNVERIFIED** |
| Hardware | A desktop running Blender; generator tools need their vendors' accounts |
| Browser fit | Indirect: a developer exports glTF/GLB from Blender for the R3F runtime |

**Security posture (required):** an unauthenticated socket that executes
arbitrary Python. It may run **only on a developer's own machine, bound to
localhost, with `DISABLE_TELEMETRY=true`**, never on a server, never in the
deployment, never on a host that holds broker keys, database credentials or
the trading backend, and never reachable from the AI presence or any ToolBus
tool. Its outputs enter the repository only as reviewed asset files with a
recorded licence.

### 1.2 Microsoft TRELLIS and TRELLIS.2

Sources: <https://github.com/microsoft/TRELLIS> and <https://github.com/microsoft/TRELLIS.2>, README and LICENSE, read 2026-11-13.

| Question | TRELLIS | TRELLIS.2 |
|---|---|---|
| Code/model licence | MIT ("TRELLIS models and the majority of the code are licensed under the MIT License") | MIT ("This model and code are released under the MIT License") |
| Dependencies with other licences | README names diffoctreerast and modified FlexiCubes as differently licensed. diffoctreerast's LICENSE (read 2026-11-13) permits use "for research purposes … 'non-commercially'" | README names nvdiffrast and nvdiffrec as separately licensed. nvdiffrast's LICENSE.txt (read 2026-11-13) limits use to "non-commercially", meaning "research or evaluation purposes only" |
| Licence of generated outputs | Not stated in the README — **UNVERIFIED** | Not stated in the README — **UNVERIFIED** |
| Output | "Radiance Fields, 3D Gaussians, and meshes"; a GLB "containing the extracted textured mesh"; Gaussians as PLY | "image-to-3D"; GLB with "full PBR materials" |
| Rig / skeleton / facial blendshapes | The README does not mention rigging, skeletons, animation or blendshapes — outputs are **static** meshes | Same: no mention of rigging or blendshapes; static PBR assets |
| Hardware | Linux only tested; "An NVIDIA GPU with at least 16GB of memory"; verified on A100 and A6000; CUDA 11.8 / 12.2 | Linux only tested; "at least 24GB of memory"; verified on A100 and H100; CUDA 12.4 recommended |
| Browser fit | A GLB can load in three.js, but it would need rigging and shape keys added (e.g. in Blender) before it could talk or move | Same |

Fit: at most a source for **static props or a base mesh**, generated on a
separate GPU machine, then rigged by hand. The non-commercial dependency
licences make its use in a commercial pipeline an owner/legal question.
This build environment has no such GPU.

### 1.3 Nerfstudio

Source: <https://github.com/nerfstudio-project/nerfstudio> README and LICENSE, read 2026-11-13.

| Question | What the source says |
|---|---|
| Code licence | Apache License 2.0 |
| Purpose | Training and viewing NeRF scenes from captures; export of videos and point clouds ("NeRF models are not designed to generate point clouds, it is still possible") |
| Hardware | "You must have an NVIDIA video card with CUDA installed"; tested with CUDA 11.7 / 11.8; Python ≥ 3.8; uses tiny-cuda-nn (its licence **UNVERIFIED** here) |
| Network | Its viewer is reached through a websocket port (default 7007) that remote use port-forwards |
| Rig / blendshapes | None — it reconstructs scenes, not characters |
| Licence of outputs | Not stated — **UNVERIFIED** |
| Browser fit | Point clouds or videos, not a rigged character |

Fit: **not suitable** for the presence character.

## 2. Asset sources for a rigged GLB/VRM character with ARKit-style blendshapes

Requirement: rigged, facial blendshapes (ARKit-style names or mappable to
visemes), and a licence that permits **shipping inside a commercial web app**
(the browser downloads the file, so serving it is distributing it).

| Candidate | What was verified on 2026-11-13 | Status |
|---|---|---|
| **Mixamo** (Michelle, Xbot in the owner's prototype) | Adobe community "Mixamo FAQ" (<https://community.adobe.com/questions-696/mixamo-faq-licensing-royalties-ownership-eula-and-tos-589400>): use is free for commercial or non-commercial projects, but "the only thing you can't do is distribute the raw character and animation files". A web app serving a GLB to every browser plausibly is distributing the raw file. Michelle.glb is also published in the three.js repository's examples (HTTP 200 on 2026-11-13); no licence file next to it was found | **Known problem: redistribution terms unclear for a web app.** Private review only (ADR 0060, directive 19) |
| **VRoid Studio** (VRM) | <https://vroid.com/en/studio/guidelines> (search excerpt, not a full read): "Any individual or corporation may sell or use for commercial purposes any mesh, texture, or preset item provided by VRoid Studio … provided that no special clauses are indicated in the license"; models you make are yours and you set their terms (<https://vroid.com/en/studio>) | Promising for an **in-house** character; blendshape set and ARKit compatibility **UNVERIFIED**; full terms (pixiv policies) not read |
| **@pixiv/three-vrm** (loader, not an asset) | LICENSE: MIT, "Copyright (c) 2019-2026 pixiv Inc." | Loader licence verified; R3F integration effort **UNVERIFIED** |
| **Ready Player Me** | Third-party reports (genies.com, pocketgamer.biz, avatarsdk.com) say the public service shut down on 2026-01-31 after a Netflix acquisition | **Not a source.** Primary announcement not read |
| Commissioned or in-house model (Blender, rigged with shape keys) | — | Cleanest licence (work for hire); cost and timeline **UNVERIFIED** |
| CC0 libraries (e.g. Quaternius), Sketchfab CC-BY models | Not read | **UNVERIFIED** — licence per asset; facial blendshapes rarely present (**UNVERIFIED**) |

## 3. Recommendation

1. **Runtime:** stay on R3F (`three` 0.186.1, `@react-three/fiber` 9.8.2);
   add a glTF/VRM loading path only when ADR 0061 is accepted. Port the vanilla
   Three.js prototype; do not embed it.
2. **Asset:** for anything that ships, use an in-house or commissioned model
   (VRoid Studio or Blender) whose licence the owner holds, with facial
   blendshapes mapped to visemes. Keep Michelle and Xbot private-review only.
3. **Blender MCP:** acceptable only as a developer-workstation tool on
   localhost with telemetry off — never on a server or near the trading
   backend, never callable by the presence.
4. **TRELLIS/TRELLIS.2:** optional, for static props on a separate GPU machine,
   after the owner rules on the non-commercial dependency licences.
5. **Nerfstudio:** not for this use.

## 4. Owner decisions

- Choose option (a), (b) or (c) in ADR 0061.
- Approve an asset route: in-house VRoid, Blender-authored, or commissioned.
- Rule on whether TRELLIS's non-commercial dependencies are acceptable even for
  internal asset generation.
- Approve Blender MCP on a developer machine (localhost, telemetry off), or not
  at all.
- Name who verifies and records each shipped asset's licence.
