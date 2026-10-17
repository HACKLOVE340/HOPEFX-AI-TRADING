# OpenHands — HOPEFX AI Hub reference assessment

**Inspection date:** 2026-10-17\
**Reference requested:** [All-Hands-AI/OpenHands](https://github.com/All-Hands-AI/OpenHands)\
**Current canonical repository identity observed:** OpenHands/OpenHands. GitHub content identifies the Agent Canvas project and related repositories; repository ownership has moved from All-Hands-AI to OpenHands. [1] [2]

## Relevance to HOPEFX AI Hub

OpenHands is a software-agent platform/control center, not an asset-generation or visual-effects library. Its useful precedent is a human-facing workspace for starting agent conversations, monitoring ongoing work, viewing tool activity and artifacts, and routing to one or more agent backends. The README describes Agent Canvas as a local/self-hosted UI, with optional remote/cloud backends and automation integrations. This can inform HOPEFX's operational interface for invoking AI jobs and inspecting their execution, but it does not supply trading-specific data visualization, image creation, animation, or compositing capability. [1] [3]

**Interaction pattern:** user selects/creates a conversation and backend, sends a task, then follows conversation/events and related terminal, browser, files, settings, or automation surfaces. UI actions translate to Agent Server API calls; an optional automation server schedules or event-triggers runs. The frontend itself does not execute the agent work. The SDK/Agent Server owns agents, tools, conversations, workspaces, events, REST/WebSocket API. [2] [3]

## Rendering and media classification

- **Static image:** Not a static-image generation/viewer reference. No such capability was verified in the inspected README, architecture document, or package manifest.
- **Articulated 2D/2.5D:** Not an articulated character/scene system; no such capability verified.
- **Rigged 3D:** Not a rigged 3D pipeline; no such capability verified.
- **Verified rendering method:** Web application frontend implemented with React and TypeScript, with React Router/Vite build and browser UI; architecture explicitly assigns conversation, terminal, browser, files, settings, and automation UI rendering to Agent Canvas. This describes interface rendering, not generated visual output. [2] [4]
- **Generation/editing/execution distinction:** OpenHands agents can perform coding tasks through tools and workspaces; that is agent execution/editing of software artifacts, not evidence of generative image/video capability. The frontend renders status and interaction; the Agent Server/SDK executes conversations. [2] [3]

No live runtime/demo was launched during this inspection. README gives local installation and run instructions and directs users to `http://localhost:8000`; runtime behavior is therefore documented, not independently demonstrated here. [1]

## Evidence level

**Docs + source/configuration (no runtime verification).** Evidence includes the project README, architecture documentation, `package.json`, canonical SDK README, and repository license. This verifies stated interaction and React/TypeScript framework at documentation/config level. No accessibility audit, real-device mobile test, performance benchmark, or live session was conducted. API ownership and REST/WebSocket support are documented by the SDK README; detailed endpoint-by-endpoint behavior was not inspected. [1]–[5]

## Recommendation: ADAPT the interaction model; reject as a visual-rendering dependency

Adapt the focused agent-workbench concepts: conversations as durable job sessions, visible execution/event history, clear backend selection, reviewable output/files, and an explicit boundary between UI, orchestration, and execution. For HOPEFX, bind those patterns to task-specific generation/editing workflows and add provenance, approvals, and risk controls appropriate to its domain. Do not adopt OpenHands as a renderer or assume it handles images, articulated 2D/2.5D, or 3D assets; no support for those modalities was verified. Reuse of its UI code/components is possible in principle but carries framework and backend coupling, and is not a drop-in visual subsystem. [2] [3] [4]

## Licence and attribution

The inspected repository `LICENSE` states **MIT License**, copyright © 2025 OpenHands contributors. MIT permits use, copying, modification, distribution, sublicensing, and sale, provided the copyright notice and permission notice are included in copies or substantial portions; it disclaims warranty and liability. Preserve the complete copyright and permission notice in redistributed copies/substantial portions. The package manifest also declares `MIT`. This assessment concerns the repository-level license only; verify licenses of any separately sourced assets, dependencies, or other OpenHands repositories before reuse. [5] [4]

Suggested attribution when redistributing copied code: **“Based on OpenHands (OpenHands contributors), licensed under the MIT License.”** Retain the actual notice from the LICENSE file rather than relying solely on this shorthand.

## Mobile, accessibility, and performance

The inspected material establishes a browser-based React application and responsive operation is plausible, but **mobile support was not verified**. No documented mobile-specific interaction, device screenshots, or mobile test results were inspected. The package includes `eslint-plugin-jsx-a11y`, but its presence is not proof of conformance or usable keyboard/screen-reader behavior; accessibility compliance is **unverified**. Performance characteristics and bundle/runtime benchmarks are **unverified**. The manifest includes substantial interface dependencies (including Monaco editor, xterm terminal, markdown rendering, and animation/UI packages), which implies an integration should measure bundle size and render cost rather than assume a lightweight widget. [2] [4]

## Integration cost and limitations

**Moderate-to-high** if integrating the actual interface, lower if borrowing only interaction ideas. Agent Canvas is a React 19/TypeScript application built around React Router and Vite; manifest states Node.js `>=24`. It depends on OpenHands TypeScript client and expects Agent Server/API-compatible backends. Architecture lists embeddable library entrypoints (browser, conversation, files, settings, sidebar, terminal, i18n) and a `build:lib` path, which can reduce UI integration effort, but those modules remain coupled to the OpenHands API/types and React peer dependencies. [2] [4]

The SDK, Agent Canvas, and automation server are separate repositories with distinct responsibilities; integration requiring execution or scheduling means operating or adapting more than the frontend. Running locally can grant an agent access to host files; README warns of this and discusses Docker isolation and deployment hardening. Third-party models/agents and remote/cloud backends introduce provider configuration, credentials, network/security, and compatibility concerns. OpenHands does not itself provide HOPEFX-specific rendering or media generation based on evidence reviewed. [1] [2] [3]

## References

[1]: https://github.com/All-Hands-AI/OpenHands "Requested OpenHands repository URL and README"\
[2]: https://raw.githubusercontent.com/OpenHands/OpenHands/main/docs/architecture.md "Agent Canvas architecture"\
[3]: https://github.com/OpenHands/software-agent-sdk "OpenHands Software Agent SDK and Agent Server responsibilities"\
[4]: https://raw.githubusercontent.com/OpenHands/OpenHands/main/package.json "Agent Canvas package manifest"\
[5]: https://raw.githubusercontent.com/All-Hands-AI/OpenHands/main/LICENSE "OpenHands repository MIT license"
