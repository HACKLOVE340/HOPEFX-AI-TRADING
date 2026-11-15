# R-11 audit — Three.js — HOPEFX AI Hub deep inspection

**Date:** 2026-10-25
**Repository:** `/home/ubuntu/HOPEFX-AI-TRADING`
**Branch:** `arena/eeb9ce1b-hopefx-ai-trading`
**Audit mode:** read-only repository audit. No code was edited, no dependencies were installed, no providers were called, and no live trades were run.

## Structured disposition

| Field | Evidence-backed result |
|---|---|
| `id` | `R-11` |
| `title` | `Three.js — HOPEFX AI Hub deep inspection` |
| `local_record` | `docs/ai/research/2026-10-17/deep/11-31.md` (indexed path; **missing in this checkout**) |
| `upstream_sources` | The exact URLs are listed below. The index concatenates them without separators; they were split at each `https://`. |
| `capability` | Three.js-informed HOPEFX AI Hub spatial presentation: a lazy-loaded procedural WebGL backdrop and a React Three Fiber jointed presence figure, with DOM/accessibility overlay and a 2D fallback. This is a local presentation capability, not evidence that upstream Three.js supplies HOPEFX trading, model, broker, or risk runtime capability. |
| `implementation_paths` | `frontend/src/hub/AIHubThreeScene.tsx:1-5,26-55,150-212,215-268,284-395` (direct Three.js scene, procedural geometry, `WebGLRenderer`, render loop, cleanup and catch/fallback); `frontend/src/hub/LivePresence3D.tsx:1-29,61-132,216-253` (React Three Fiber figure, pose application, WebGL detection, fallback and accessible button); `frontend/src/hub/PresenceStage.tsx:27-40,683-696,880-948` (lazy loading, reduced-motion and stage mounting); `frontend/src/hub/themeTokens.ts` (theme-token bridge for Three.js colors); `ai/spatial/world.py:4-18,49-51,130-278` (renderer-independent graph model, explicitly not a Three.js renderer); `frontend/src/hub/sceneGraph.ts`, `frontend/src/hub/spatial.ts`, and `frontend/src/hub/sceneFrom.ts` (native measured spatial/layout abstractions). |
| `routes` | `/ai` redirects to `/ai-core` in `frontend/src/App.tsx:602`; `/ai-core` renders `AICore` behind `superAdminOnly` in `frontend/src/App.tsx:710-713`; the authenticated Super Admin-only presence overlay is mounted by `frontend/src/App.tsx:742-748`. No separate Three.js-specific backend route was found; the 3D layer is a frontend presentation component. |
| `tests` | `frontend/src/test/hub_live_presence_3d.test.tsx:1-64` tests no-WebGL fallback/no-canvas behavior and presence-state reasons in jsdom; `frontend/src/test/hub_live_presence_figure_identity.test.ts` statically checks figure identity/source; `frontend/src/test/hub_spatial_reaches_the_plane.test.tsx:1-135` tests spatial panel behavior, zoom, breadcrumbs and measured-position honesty; `frontend/src/test/hub_scene_reaches_the_plane.test.tsx`, `frontend/src/test/hub_scene_reference.test.ts`, `frontend/src/test/hub_surface3d.test.tsx`, and `frontend/src/test/hub_a11y_guard.test.ts` cover adjacent Hub scene/surface/accessibility behavior; `tests/unit/test_spatial_world.py`, `tests/unit/test_spatial_assurance.py`, `tests/unit/test_spatial_capabilities.py`, `tests/unit/test_spatial_playback.py`, `tests/unit/test_spatial_simulation.py`, `tests/unit/test_spatial_timeline.py`, and `tests/unit/test_spatial_compare.py` cover backend/native spatial logic. No test source proves a real browser WebGL render, GLTF loading, WebGPU, or upstream Three.js example compatibility. Tests were not executed in this audit. |
| `runtime_requirements` | Frontend Node/npm toolchain declared in `frontend/package.json:6-26`; `three: 0.186.1` and `@react-three/fiber: 9.8.2` declared in `frontend/package.json:39,56`, with `@types/three` at `:81`; React/Vite/browser runtime and an authenticated Super Admin route are required; WebGL is optional because `LivePresence3D.tsx:216-219` and `AIHubThreeScene.tsx:312-385` fall back when unavailable; live Hub source reads and authorization are separate prerequisites, as described by the surrounding AICore/presence implementation. Frontend dependencies are not installed in this checkout, so declared dependencies are not executable evidence here. |
| `status` | `partial` |
| `verification_level` | `static` |
| `missing_work` | Restore/supply the exact indexed local record; run focused frontend tests in an environment with declared dependencies; run a real browser/WebGL pass for `/ai-core` and the presence overlay, including fallback, reduced motion, resize, focus/keyboard behavior and mobile layout; if R-11 is intended to mean the upstream Three.js feature set rather than local presentation, define and test any required GLTF/animation/WebGPU adapter (none is currently present); preserve and document Three.js MIT attribution/license evidence before redistribution; capture runtime evidence instead of inferring capability from configuration or source. |
| `blockers` | `docs/ai/research/2026-10-17/deep/11-31.md` is missing; frontend dependencies are not installed; no browser/WebGL execution or live canary was performed; no GLTFLoader, AnimationMixer, InstancedMesh, SkinnedMesh, WebGPURenderer, or animation-retargeting adapter was found in the inspected repository; upstream provider/runtime capability is not established by static source. |
| `evidence_summary` | R-11 has substantial local Three.js presentation code and declared dependencies, but the evidence is source-level only. `AIHubThreeScene.tsx` directly constructs a procedural `THREE.WebGLRenderer` scene, while `LivePresence3D.tsx` uses `@react-three/fiber` primitives and pose updates. `PresenceStage.tsx` lazy-loads both and preserves a DOM/2D path. The indexed research record is absent, the native Python spatial model explicitly says it is not a renderer, browser tests were not run, and the repository does not implement the upstream GLTF/animation/WebGPU examples named by the reference. Therefore `partial` / `static` is the strongest supported disposition. |

## Exact reference identity and upstream URLs

The supplied reference index identifies R-11 at `/home/ubuntu/upload/Pasted_content_07.txt:642-645`:

> R-11 — Three.js — HOPEFX AI Hub deep inspection
> Local record: `docs/ai/research/2026-10-17/deep/11-31.md`

The local record does not exist in this checkout (`ls`/`sed` returned “No such file or directory”). The index’s `Full GitHub source URLs` value is concatenated. Split exactly, it contains:

1. `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/main/ARCHITECTURE.md`
2. `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/main/ai/hub/contracts.py`
3. `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/main/ai/spatial/assurance.py`
4. `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/main/ai/spatial/playback.py`
5. `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING/blob/main/ai/spatial/world.py`
6. `https://github.com/mrdoob/three.js`
7. `https://github.com/mrdoob/three.js/blob/dev/LICENSE`
8. `https://github.com/mrdoob/three.js/blob/dev/README.md`
9. `https://github.com/mrdoob/three.js/blob/dev/examples/jsm/loaders/GLTFLoader.js`
10. `https://github.com/mrdoob/three.js/blob/dev/examples/webgl_animation_skinning_morph.html`
11. `https://github.com/mrdoob/three.js/blob/dev/examples/webgpu_animation_retargeting.html`
12. `https://github.com/mrdoob/three.js/blob/dev/src/animation/AnimationMixer.js`
13. `https://github.com/mrdoob/three.js/blob/dev/src/core/Object3D.js`
14. `https://github.com/mrdoob/three.js/blob/dev/src/objects/InstancedMesh.js`
15. `https://github.com/mrdoob/three.js/blob/dev/src/objects/LOD.js`
16. `https://github.com/mrdoob/three.js/blob/dev/src/objects/SkinnedMesh.js`
17. `https://github.com/mrdoob/three.js/blob/dev/src/renderers/WebGLRenderer.js`
18. `https://github.com/mrdoob/three.js/blob/dev/src/renderers/webgpu/WebGPURenderer.js`

The index also cross-references `mrdoob/three.js` with R-11/R-46 at `/home/ubuntu/upload/Pasted_content_07.txt:1288`. This audit uses the supplied URLs to identify the reference; it does not treat upstream source existence as local runtime evidence.

## Local implementation inspection

### Direct Three.js backdrop

`frontend/src/hub/AIHubThreeScene.tsx:1-3` imports React hooks and `* as THREE from 'three'`. The file builds procedural geometry using `Object3D`, `Vector3`, `BufferGeometry`, `LineLoop`, `Mesh`, `Shape`, `ExtrudeGeometry`, lights, and materials (`:26-147`). `createWorld` and `createChamber` build orbital lines, spheres, arches, pillars, a platform, portal rings, and deterministic stars (`:150-268`). The component constructs a real `THREE.WebGLRenderer` (`:306-330`), scene/camera/lights (`:332-348`), resize handling (`:351-367`), animation/render loop (`:369-376`), and cleanup/failure behavior (`:377-395`). This is evidence of local WebGL source implementation, not a browser-run result.

### React Three Fiber presence

`frontend/src/hub/LivePresence3D.tsx:24-26` imports `Canvas`/`useFrame` from `@react-three/fiber` and Three.js types. The component uses a procedural jointed figure made from primitive capsule, sphere, and box geometry (`:137-213`), updates joint rotations from `poseFor` (`:83-132`), checks `webglAvailable()` and returns the caller fallback when unavailable (`:216-219`), and renders a Canvas with reduced-motion-aware frame loop (`:220-235`). A transparent real button exposes the presence reason for keyboard and screen-reader users (`:236-248`). The module’s own comments state that the figure is loaded lazily and that drawing itself is checked in a real browser (`:15-21`).

### Stage, route, and boundary

`frontend/src/hub/PresenceStage.tsx:36-39` lazy-loads both Three.js-backed modules. Its stage mounts the background and live figure at `:880-948` and preserves the older 2D core/fallback path. The app route table keeps `/ai` as a compatibility redirect and makes `/ai-core` Super Admin-only (`frontend/src/App.tsx:602,710-713`); the global presence mount is also limited to authenticated Super Admin users (`frontend/src/App.tsx:742-748`). No backend route was found whose purpose is “Three.js”; this reference maps to frontend presentation, not a trading or broker API.

### Native spatial code is not a Three.js adapter

`ai/spatial/world.py:4-18` explicitly defines the world as a graph “not a pile of triangles” and says it is “deliberately not its renderer.” It is pure graph/model logic with no renderer, solver, or I/O (`:49-51`). Its `World` class handles components, connections, cycle refusal, assembly order, removal impact, and bill of materials (`:130-278`). This is useful local spatial architecture but must not be counted as Three.js rendering or upstream integration.

## Dependency and configuration evidence

`frontend/package.json:39` declares `@react-three/fiber` `9.8.2`; `:56` declares `three` `0.186.1`; `:81` declares `@types/three` `0.186.0`. Build/typecheck/test/e2e scripts are declared at `:10-25`. No DCC/GLTF-specific loader package is needed for the current primitive scene, and no direct `GLTFLoader`, `AnimationMixer`, `InstancedMesh`, `SkinnedMesh`, or `WebGPURenderer` usage was found in the inspected source. The repository’s research handover explicitly limits the current scene: `docs/ai/AI_HUB_SPATIAL_REDESIGN_HANDOVER.md:23,52,58` describes a lazy procedural outer/chamber layer and says it is not a fully authored navigable 3D city/GLB interior. `docs/ai/AI_HUB_DECISIONS.md:587,602-604` records the procedural scope, full-body presence, lazy loading and fallback.

Frontend and dashboard dependencies were not installed during this audit. No dependency installation was performed, so no test/build/runtime result is claimed.

## Test evidence and verification boundary

The strongest directly relevant test source is `frontend/src/test/hub_live_presence_3d.test.tsx:1-8`, which explicitly says jsdom has no WebGL and that drawing itself is checked in a real browser. Its tests (`:28-51`) verify that the fallback appears and no canvas is created when WebGL is unavailable; they do not verify a real WebGL render. `frontend/src/test/hub_spatial_reaches_the_plane.test.tsx:1-135` exercises DOM-level spatial behaviors such as breadcrumbs, zoom and measured-position honesty, not the GPU renderer. The Python spatial tests cover the native model and assurance rules, not Three.js.

Accordingly, source/test presence is static evidence only. There is no executed focused test result, browser screenshot, WebGL canary, GLTF canary, WebGPU canary, or provider/runtime evidence in this audit.

## Final conclusion

R-11 is **partial** at **static** verification. HOPEFX contains a meaningful local Three.js-based AI Hub presentation implementation, with direct WebGL and React Three Fiber code, lazy loading, reduced-motion handling, accessibility overlay, route/role boundaries, and a no-WebGL fallback. It does not contain the indexed local R-11 record, has not been browser/runtime verified in this checkout, and does not implement the upstream reference’s GLTF/animation/WebGPU feature surfaces named in the URL list. No conclusion about live trading, broker, model, or risk capability follows from this visual layer.
