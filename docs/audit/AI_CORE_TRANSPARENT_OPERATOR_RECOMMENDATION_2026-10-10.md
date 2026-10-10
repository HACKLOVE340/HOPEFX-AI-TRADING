# AI Core Transparent Operator Recommendation — 2026-10-10

## Recommendation in one sentence

Keep `/ai-core` as the single AI interface, but make it an **evidence-led operator presence**: the AI explains what it observed, why it reached a bounded conclusion, what it does not know, and what the operator can do next; it can present itself as a robot or human-style guide without changing the underlying state, permissions, or safety policy.

## What already exists and should be extended, not replaced

The current AI Core already has the right foundations. `PresencePanel` derives its state from provider reachability, feed freshness, jobs, kill-switch state, voice state, and review tracking. `PresenceStage` already measures panel positions, understands scene layers, focuses the surface being explained, supports multiple projections, and uses a shared workspace. `useVoice` publishes speech progress through `speechBus`, so the presence can animate while it speaks. `headModes.ts` already separates measured states such as speaking, listening, refusing, worried, detection, reaction, awareness, and dormant. `AICore` already has live read surfaces for the model chain, spend, calls, governance, defensive evidence, bounded agent trace, and defensive references.

The correct direction is therefore an extension of the existing state machine and workspace—not another `/hub`, another avatar implementation, a decorative “mood” setting, or a second data source.

## The experience to build

### 1. Transparent explanation mode

Every explanation should be a compact evidence card, not hidden chain-of-thought. The card should show:

| Field | Meaning | Source boundary |
|---|---|---|
| **What I observed** | The measured signals or source records used | Live API, audit record, telemetry, or user input |
| **What I think** | A concise conclusion or classification | Model response with model/provider identity |
| **Why** | 2–4 grounded reasons, ordered by contribution | Evidence references, not private reasoning tokens |
| **What could change this** | Counter-evidence, missing measurement, or expiry | Readiness, freshness, drift, calibration, or policy |
| **What I will not do** | Refusal, permission, or safety boundary | Server capability and policy response |
| **Next safe step** | Explain, compare, refresh, create review task, or ask a human | Existing permitted capabilities only |

The AI should never claim a live value from an empty response. “Unknown because the sequence window was not measured” is a valid answer; “0% drift” is not.

### 2. Robot and human presentation modes

Use one shared `PresenceState`, one `HeadSignals` contract, and one explanation transcript. Only the presentation adapter changes:

- **Robot form:** the current holographic/head treatment, precise telemetry language, stage labels, evidence IDs, and explicit state markers such as `MEASURED`, `DEGRADED`, `REFUSED`, and `UNMEASURED`.
- **Human guide form:** a warmer face/voice register, shorter sentences, visible “I may be wrong” language, and the same evidence IDs, confidence, refusal, and source links.
- **Neutral form:** compact status glyph and text-only explanation for dense or accessibility-first workspaces.

The form selector is a presentation preference, not a truth or capability selector. It must not change the model, permissions, tool list, telemetry, or conclusion. There should be no fake emotional slider; expression remains derived from real states.

### 3. Explain-and-follow behavior

When the AI explains a generated layer, it should visibly connect the explanation to the panel that produced it:

1. The selected panel receives a focus outline and an `aria-current` explanation target.
2. The presence moves along a short, measured path using the existing scene graph and `SurfaceView` positioning.
3. The explanation card appears adjacent to the target panel, with an evidence connector naming the source.
4. The panel's relevant row or mark receives a non-colour focus treatment.
5. Speech progress highlights the sentence currently being spoken; keyboard and screen-reader users receive the same sequence through a live region.
6. Stop, pause, next evidence, previous evidence, and return-to-overview are always available.
7. If a panel is unavailable, off-screen, stale, or permission-gated, the AI says so and does not move into a fabricated position.

This should feel like the AI is walking the operator through the workspace, but the movement must always be an explanation of a real scene position—not an animation pretending that the model is physically navigating the interface.

### 4. Stronger capabilities to add

| Capability | User value | Safe implementation boundary |
|---|---|---|
| **Explain this panel** | Turns any generated surface into a guided explanation | Read-only, anchored to measured panel data |
| **Explain the change** | Compares the latest state with the previous measured snapshot | Requires snapshot IDs and a stated comparison window |
| **Show the evidence path** | Displays source → transformation → conclusion | Redacts prompts/secrets; exposes digests and source labels |
| **Ask a follow-up** | Lets the operator ask “what would change your mind?” | Existing chat/tool bus, read-only tools, bounded lookups |
| **Compare two panels** | Shows disagreement between model, telemetry, and policy | No forced consensus; disagreement stays visible |
| **Review queue** | Creates a human review task or acknowledges a finding | Existing proposal/review gates; no automatic execution |
| **Replay explanation** | Replays a past explanation with its original evidence timestamp | Read-only audit record; refuses if evidence expired or missing |
| **Export explanation** | Produces a report for review or audit | Digest/source metadata only; no raw prompt or credential export |
| **Voice controls** | Speak, pause, change speed, switch voice, stop | Existing `useVoice`, speech bus, voice preferences, and cancellation |
| **Embodied attention** | Move/focus the presence on the generated layer being discussed | Existing workspace/scene graph; reduced-motion fallback is instant focus |
| **Operator corrections** | “That explanation is wrong” or “mark this for review” | Append-only feedback/review record; never silently retrains or changes policy |

## Recommended information architecture

Do not add another route. Keep the existing AI Core tabs and add these capabilities inside them:

- **Presence:** robot/human/neutral presentation, explanation transcript, voice controls, and explain-and-follow focus.
- **Workbench:** generation jobs plus “explain result,” “compare result,” and “create review task” read/propose controls, all using existing safe-agent gates.
- **Overview:** live defensive evidence, bounded agent trace, and “what changed” snapshot summary.
- **Model chain:** provider/model identity, fallback reason, latency/cost, and evidence freshness.
- **Calls:** redacted call trace, provider attempts, refusal reason, and replay eligibility.
- **Governance:** capability permissions, human approval, unmeasured values, refusal ledger, and audit/export controls.

## The transparent reasoning contract

The backend should eventually expose a dedicated explanation envelope rather than making the frontend infer one from unrelated panels:

```json
{
  "explanation_id": "exp_…",
  "state": "measured|degraded|refused|unmeasured",
  "subject": { "surface_id": "…", "label": "…" },
  "observations": [{ "source": "telemetry", "field": "…", "value": "…", "observed_at": "…" }],
  "conclusion": { "text": "…", "model": "…", "provider": "…", "confidence": "…" },
  "reasons": [{ "text": "…", "evidence_ids": ["…"] }],
  "counter_evidence": [{ "text": "…", "evidence_ids": ["…"] }],
  "missing_measurements": [{ "metric": "…", "reason": "…" }],
  "refusal": { "applies": false, "reason": "…", "policy": "…" },
  "next_safe_steps": [{ "id": "refresh", "permitted": true }],
  "provenance": { "digest": "…", "freshness": "…", "retention": "…" }
}
```

This is intentionally **not** a raw chain-of-thought endpoint. It is a concise, auditable explanation with citations, counter-evidence, missing measurements, and policy boundaries.

## Safety and behavior rules

- The avatar never invents a feeling, sensor reading, confidence, or completed action.
- Human-like form is visual and vocal presentation only; it never implies personhood, authority, or independent agency.
- Robot-like form is not a license for more tools or more automation.
- Every explanation names its model/provider when available and says when that identity is unavailable.
- Every tool call is visible as a bounded step; failed, refused, timed-out, and cancelled states remain distinct.
- No hidden external calls, arbitrary commands, target scanning, credential access, payload generation, persistence, evasion, exfiltration, or automatic trading actions are added.
- All proposed actions remain behind the existing capability matrix, human approval, 2FA, spend ceiling, audit, and model-promotion gates.
- Reduced motion, keyboard navigation, live-region announcements, focus restoration, and text-only mode are first-class behavior, not a later polish pass.

## Implementation sequence

### Phase 0 — approval-gated interactive prototype

Use the repository's `flow-prototype` process and existing AI Core host. Create a throwaway, deterministic, read-only prototype covering: measured explanation, degraded explanation, refusal, unmeasured evidence, unavailable panel, robot form, human form, panel-following, pause/stop, keyboard navigation, screen-reader announcements, and reduced motion. The prototype must include developer state controls and an approval surface, then be deleted or absorbed after a decision.

### Phase 1 — explanation and provenance contract

Add typed backend/frontend explanation contracts, source citations, missing-measurement reasons, counter-evidence, replay eligibility, and snapshot IDs. Start with existing telemetry, capability, model-chain, call, and audit owners. Prove that removing the viewer gate, prompt redaction, or unknown-state branch makes a test fail.

### Phase 2 — presenter adapters

Extract a presentation adapter from `PresenceCore`: robot, human guide, and neutral/text modes all consume the same signals and speech bus. Keep geometry arithmetic and the existing frame budget. Add visible mode labels and an immediate fallback when motion, speech, canvas, or display APIs are unavailable.

### Phase 3 — explain-and-follow orchestration

Connect explanation targets to the existing `SceneGraph`, `Workspace`, `LayerStack`, `Projection`, `spokenFocus`, and `SurfaceView`. Add focus connectors, source highlighting, speech-progress synchronization, interruption recovery, and evidence-aware movement. Do not move the presence based on unmeasured coordinates.

### Phase 4 — review, compare, replay, and export

Add safe, bounded actions: compare measured snapshots, create a review task, acknowledge a finding, replay an auditable explanation, and export a redacted report. Keep mutation routes outside the AI Core read surface and reuse the existing safe-agent platform for any proposal workflow.

## Recommendation

Approve **Phase 0 only** as the next step. It will make the robot/human presentation and explain-and-follow behavior reviewable without changing production behavior. After the flow is approved, implement Phases 1–4 incrementally inside `/ai-core`, preserving all existing tabs, APIs, tests, permissions, and defensive boundaries.

The key product decision is not whether the AI should look human or robotic. It is whether every visible expression, movement, explanation, and suggested action can be traced to a measured signal, a source, or an explicitly stated unknown. That is the standard that will make the AI feel intelligent without making it misleading.
