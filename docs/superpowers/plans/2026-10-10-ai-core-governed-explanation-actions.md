# AI Core Governed Explanation and Action Loop — Phase 3

## Approved scope

Extend the existing `/ai-core` surface with bounded model-generated explanations, durable review-task creation, persistent decision records, safe ToolBus execution, speech-provider status, haptic feedback hooks, and governed avatar presentation.

## Safety contract

- Model explanations use only an allowlisted defensive evidence projection. Prompts contain no credentials, raw user prompts, private chain-of-thought, market order instructions, or external target data. The gateway owns routing, budgets, guardrails, audit, and fallback.
- Backend writes are limited to operator-scoped review tasks and decision records. They never mutate trading, broker, credentials, model routing, or security controls.
- Tool execution is limited to existing ToolBus actions with `read_only` risk and no approval bypass. No shell, arbitrary code, external target scanning, payload, persistence, credential, exfiltration, or trading tool is exposed.
- Speech uses the existing voice-provider capability contract and returns status; generated explanation audio is opt-in and bounded by the existing TTS endpoint, with browser-native speech as fallback.
- Haptics are browser-local, user-preference-controlled `navigator.vibrate` cues only; no device control or background behavior.
- Avatar presentation reuses the approved Presence stage form selector and adds explanation state, focus, and refusal labels; no biometric likeness or external asset dependency.

## Implementation steps

1. Add `ai/core/review_store.py` with capped operator-scoped task storage backed by `api.db_store`, honest durability reporting, and an in-memory fallback.
2. Add `api/ai_core_actions.py` for:
   - `POST /api/ai-core/explanation` — model-generated bounded explanation with provider/model attribution and evidence digest;
   - `GET/POST /api/ai-core/review-tasks` — list/create local review tasks;
   - `POST /api/ai-core/review-tasks/{id}/decision` — record accept/defer/reject decisions in the existing decision ledger and update the task;
   - `POST /api/ai-core/tools/{tool}` — invoke only an explicit read-only ToolBus allowlist and return the permission/audit result;
   - `GET /api/ai-core/presence-capabilities` — voice/haptics/avatar capability status.
3. Register the router and policy rows; preserve `api/ai_core.py` as the read surface.
4. Add frontend API methods and an `AI Core Governed Action Panel` with generate explanation, create review task, decision controls, safe-tool picker, and presence capability controls. Keep disabled/unknown states honest.
5. Add speech and haptic hooks that are opt-in, cancellable, reduced-motion aware, and never auto-speak on page load.
6. Add focused backend/frontend tests and a durable evidence document. Run repository gates, typecheck, focused suites, build, diff/safety scans, commit, and push.

## Explicitly deferred

No arbitrary tool arguments, custom tool registration from the UI, model-written code execution, shell/terminal access, external target actions, order placement/cancellation, credential access, autonomous background agents, or irreversible writes.
