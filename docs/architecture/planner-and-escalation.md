# Planner slot, small-to-big escalation and the guard-model gate

Status: unit-tested code, additive, **off and unwired**. No model runs here,
nothing calls the network, and nothing in chat, trading or app startup imports
these modules. `ai/gateway/chain.py`, risk, staleness, drift and kill-switch
behaviour are unchanged. Evidence is unit tests with fake hosts, toy models and
injected samplers/verifiers only.

| Module | Role |
|---|---|
| `ai/gateway/planner_slot.py` | `Planner` protocol, `PlannerRegistry` (candidates tagged local/hosted with a tier and hardware need), `select_planner`, `PlanProposal`, `dispatch_proposal` |
| `ai/gateway/escalation.py` | `cascade` (smallest eligible tier first, climb only on a failed check), `consistency`, `EscalationConfig`, and the design-only `plan_speculative` |
| `ai/guardrails/guard_model_gate.py` | The owner's adoption rule for a guard classifier: `decide`, `decide_from_evidence` |

## Planner slot

Any model, hosted or local, may fill the slot; policy (`PlannerMode`:
`local_only`, `hosted_only`, `local_first`, `hosted_first`) chooses. Selection is
a pure function of an injected host report and an injected egress state (the
dict `ai.gateway.chain.egress_policy_state()` returns). It never calls a
planner or reaches out.

* A hosted planner is refused unless the policy permits hosted AND
  `egress_state["hosted_allowed"] is True`. A missing or malformed state fails
  closed. **Hosted planners therefore stay blocked until the owner's egress
  decision (a superadmin saving the platform configuration, §A22) is made.**
* A local planner is refused when its tier's hardware need is not met on this
  host, with the reason recorded.
* When nothing qualifies the result is an explicit refusal with reasons, not a
  weaker fallback.

A `PlanProposal` is frozen data and has no execute surface. Its only route to
execution is `dispatch_proposal`, which hands each step to the existing
`GovernedToolset` (approved `AgentSpec` re-resolved on every call, tools limited
to the spec, then `ToolBus.invoke` with no approval). It stops at the first
refusal. Arguments named `approved`, `operator`, `approval_context`,
`allowed_actions` or `tool` are refused when a step is built and again at
dispatch. There is no second execution path.

## Escalation

`TIER_ESCALATION_ENABLED` must be exactly `true` (default off; `True`, `1`, ` true`
do not count). The cascade starts at `tier_router.choose_tier`'s cheapest
eligible tier and accepts an answer only if both hold: the modal answer's share
across `k >= 2` samples from the caller's sampler is at least
`agreement_threshold`, and the caller's verifier accepts it. Otherwise
`tier_router.escalate` supplies the next eligible higher tier. Each step is
recorded with its reason. It **refuses** (never returns a rejected answer) when
nothing higher is eligible on this host, `max_escalations` is spent, or the next
step's cost (`k` samples at the tier's relative cost) would exceed the budget,
which is checked before sampling. A sampler or verifier exception fails that
tier.

`plan_speculative(draft, verifier, tokenizers)` returns a plan object only if
the verifier tier is above the draft tier and both models' tokenizer name and
vocab hash are present and equal; otherwise a refusal with reasons. The plan has
no execute method and `executed` is always `False`.

## Guard-model gate

Adopt a guard classifier as an ADDITIONAL check only if, on one named evaluation
set measured for both models, F1 gain over the incumbent is at least 0.05 AND
the false-positive rate on safe prompts is at most 0.15. The result is `ADOPT`,
`REJECT` or `UNMEASURED` (missing side, no positives or negatives, differing or
unnamed sets). The false-positive rate's upper 95% Wilson bound is reported as
a note, not used to decide.

Recorded evidence, read not re-measured:
`docs/audit/evidence/hf-adoption/chat-safety-eval-2026-11-30.json`
(Aegis 2.0 test, 120 prompts, seeded). Recomputed from its counts, strict
Qwen3Guard-Gen-0.6B gives F1 0.885 vs the incumbent's 0.091 (gain 0.794) and FPR
0.050 (Wilson upper 0.137): verdict **ADOPT** as an additional check. The loose
variant (FPR 0.233) is **REJECT**. Caveats that travel with the verdict: the
incumbent screens injection and financial-promotion abuse, not general content
safety, so its low Aegis F1 is expected; the sample is 120; CPU cost was about
4.2 s per prompt. The verdict is not a wiring: no guard model is on the chat
path, and whether one warns, blocks or only records is an owner decision.

## Not built

* No planner model, sampler, verifier or guard model is run or loaded here.
* Nothing is wired into chat, trading, startup or the gateway chain.
* Hosted planners need the owner's egress decision; this code only reads it.
* Speculative decoding is a plan object; no inference engine executes it.
* The guard verdict rests on one 120-prompt measurement from a prior step.

Tests: `pytest --noconftest tests/unit/test_planner_slot.py tests/unit/test_tier_escalation.py tests/unit/test_guard_model_gate.py`
