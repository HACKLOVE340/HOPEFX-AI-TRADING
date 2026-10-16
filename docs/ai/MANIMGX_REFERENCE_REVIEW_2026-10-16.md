# ManimGX reference review — 2026-10-16

**Reference:** https://github.com/academa-labs/manimgx
**Pinned commit:** `cfd33af5aa7cc0d6aa7dfe13919744e2124629dc` (committed 2026-10-15; signature status
reported by GitHub as *unverified* — a commit hash, not a signing claim)
**Artifact checked:** `manimgx` **0.1.1** on PyPI — seven files published: `cp313-abi3` wheels for
macOS 11+ (arm64, x86_64), manylinux_2_28 (aarch64, x86_64), Windows amd64 and
`pyemscripten_2026_0_wasm32` (the browser build), plus an sdist. All declare `Requires-Python: >=3.13`.
**Licence:** own code **MIT**; the project's own README states the **native wheels include x264 and are
GPL-3.0-or-later as a whole**, while the pinned `pyproject.toml` carries a long aggregated expression
(`MIT AND GPL-2.0-or-later AND LGPL-2.1-or-later AND … GPL-3.0-or-later WITH Font-exception-2.0 …`) with
`LICENSE`, `LICENSE-THIRD-PARTY`, `LICENSE-LAVAPIPE` and `LICENSE-DXC`. **Two of those statements are not
the same statement** — see "Not established" below.
**Reviewed by:** source/document review at that commit (manifest, browser README, root README, package
metadata) plus the published-artifact inventory. **Not** an installation, render, benchmark, device test,
dependency audit, licence opinion or HOPEFX integration. Nothing from this repository is vendored here.

## What the pinned source actually says

| Area | Source-confirmed at the pinned commit | Status |
|---|---|---|
| Core | Python scenes with a Manim CE-style API, Rust/wgpu renderer, 2D/3D objects, cameras, typesetting | **source-confirmed** (manifest, README) |
| Version / interpreter | `version = "0.1.1"`, `requires-python = ">=3.13"`, Pyodide pin `314.0.7` | **source-confirmed** |
| Published artifact | PyPI `manimgx` 0.1.1 — cp313-abi3 wheels + wasm32 + sdist, all `>=3.13` | **source-confirmed** (PyPI metadata, not an install) |
| Native output | `manimgx` CLI renders MP4, previews, storyboard/layout inspection | **advertised** |
| Browser output | `<manimgx-player>` custom element; `player.source = <Python module>`; Pyodide runs the scene in a **Web Worker**, WebGPU draws it | **source-confirmed** (`browser/README.md`) |
| Browser cost | First film downloads Pyodide (~6 MB) + ManimGX (~20 MB) ≈ **26 MB**, then cached | **source-confirmed** (project's own estimate) |
| Device support | Needs WebGPU with **float32 blending** and `depth32float-stencil8`; listed: Chrome/Edge 113+, Safari 26, Firefox 141+ on Windows | **source-confirmed** (project's claim; **not measured on a device here**) |
| Headless/server | Linux wheels bundle **lavapipe** for CPU Vulkan rendering (with its own notice file) | **source-confirmed** (project states it; performance unmeasured) |
| Voice | `self.say()` can synchronise speech; the documented default voice calls a **fal.ai service with `FAL_KEY`** | **source-confirmed** → not free bundled inference |
| Execution model | The native loader **runs scene files as Python modules**; the browser API **accepts Python source** | **source-confirmed** → a scene is code execution, and a Web Worker is not by itself a security boundary |
| Licence | Own code MIT; native wheels "GPL-3.0-or-later as a whole" (project README) | **source-confirmed**, with a **discrepancy** recorded below |

## Role and boundary in this programme

**Role.** A candidate renderer for *visual explanations of already-verified evidence*: an order
lifecycle, a replayed fill sequence, a model's feature relationships, a dependency graph — labelled from
a recorded trace, not from a model's imagination.

**Boundary.** It is not an operational trading UI, not a charting engine for live data, not a permission
boundary, not an orchestration layer, and not a source of truth. Playback must never mutate trading
state. ManimGX supplies *pictures of facts that already exist elsewhere*; the HOPEFX surface it might sit
inside remains the thing that has controls, drill-downs and audit records.

## What this review does **not** establish

- **No install, no render, no device test.** Nothing here was executed. "MP4 output", "Safari 26
  support" and the lavapipe fallback are the project's claims, not this programme's measurements.
- **The official documentation site was not reachable from this sandbox.** `manimgx.academa.ai`
  (including its `llms.txt`) is outside the egress allowlist available to the reviewing agent, so the
  assessment rests on the pinned repository, its READMEs and published package metadata only.
- **No licence opinion.** Two statements in the pinned source disagree in effect — the README's
  "native wheels … are GPL-3.0-or-later as a whole" versus the manifest's long `AND` expression — and the
  browser bundle's licence is not inferred from the native wheels either. Any distribution decision needs
  the exact artifact's notices read by someone competent to conclude it; that is not this document.
- **No compatibility result.** The published wheels are `cp313-abi3` and require Python ≥3.13; this
  environment provides **3.11.2** only (the same measured blocker as REF-01).
- **No visual requirement was found waiting for it.** The deferred queue's open items are data-truth,
  accounting and integration repairs (F-207's OHLC violations, the replay/accounting comparison). None
  of them requires animation to be correct, so under the owner's feature freeze ManimGX work is
  **deferred**, not started.

## Rules this review adds to the policy

R-15 … R-18 in `docs/ai/REFERENCE_INTEGRATION_POLICY.md`. In short: a scene is executable code, so it
runs only from reviewed templates with validated structured data under the existing sandbox and job
controls; a render is an artifact of a validated trace, never a place where numbers are authored; paid
voice stays behind the existing provider controls and silent rendering must always work; and the exact
artifact and its notices are recorded before anything is shipped.
