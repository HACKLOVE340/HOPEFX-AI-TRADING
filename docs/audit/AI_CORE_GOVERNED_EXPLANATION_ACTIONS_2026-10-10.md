# AI Core Governed Explanation and Action Loop — 2026-10-10

## Delivered

The existing `/ai-core` workspace now has a bounded governed action loop:

- `POST /api/ai-core/explanation` sends an allowlisted defensive evidence projection through the existing gateway chain and returns model/provider attribution, cache state, and an evidence digest.
- `GET/POST /api/ai-core/review-tasks` creates and lists operator-scoped review tasks.
- `POST /api/ai-core/review-tasks/{id}/decision` records accepted, deferred, or rejected human review decisions in the existing Decision Ledger.
- `POST /api/ai-core/tools/{tool}` invokes only a fixed allowlist of existing read-only ToolBus actions, with no caller-supplied tool arguments.
- `GET /api/ai-core/presence-capabilities` reports browser speech, optional cloud voice, opt-in haptics, and local avatar forms.

The frontend presents these as an inline AI Core panel: generate explanation, create a review task, record a decision, run service health through ToolBus, choose robot/human/neutral presentation, speak only on request, and opt into a completion haptic cue.

## Persistence and degradation

Review records use the repository database key-value store when available and keep a bounded process-local fallback when it is not. The response always reports `durable: true|false`. Missing durability is never rendered as success.

## Safety proof

The model prompt contains only a constructed allowlist projection: status, source/freshness/confidence, detector summaries, capability counts, unmeasured reasons, approval requirement, and refusal boundary. It does not contain credentials, raw prompts, private chain-of-thought, or external target instructions.

Tool execution is fixed to read-only actions: platform status, recent incidents, feed health, broken-import checks, service health, and voice status. The route refuses every other tool before ToolBus invocation. No shell, arbitrary code, external scanning, payload generation, credential access, exfiltration, persistence, trading, order placement, or broker control is exposed.

Speech is not automatic. The browser fallback is preferred, cloud TTS remains optional, and haptic feedback is opt-in and reduced-motion aware. Avatar selection reuses the existing local-only presentation-form contract and does not create biometric likenesses.

## Verification

- Backend AI Core contracts: 55 passed.
- Frontend governed action, evidence ledger, and AI Core regression suite: 16 passed.
- TypeScript check: passed.
- Production Vite build: passed.
- Repository documentation checks: passed.
- Bounded-action safety scan: clean.
- Public AI Core route: previously verified HTTP 200; this phase changes the committed route wiring and requires the normal authenticated app session to exercise protected actions.

## Deferred by design

No unrestricted tool registry, shell access, live trading, broker mutation, external target control, autonomous background execution, model-written code execution, or automatic speech was added.
