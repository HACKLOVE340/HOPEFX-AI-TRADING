# AI Core Evidence Explanation Ledger — Phase 2

## Goal

Add a production-safe explanation ledger inside the existing AI Core Overview workspace. It must let an operator move through **Observed → Conclusion → Why → Unknowns → Next safe step** using the existing read-only defensive intelligence response.

## Constraints

The ledger is an evidence summary, not hidden chain-of-thought. It must never claim access to private model reasoning, expose prompts or credentials, invent measurements, convert unknown to zero, or add an executable control. It must reuse `DefensiveIntelligenceData`, remain read-only, preserve the current Presence/Workbench surfaces, and keep external execution explicitly refused.

## Implementation

1. Create `EvidenceExplanationPanel` with typed props from `DefensiveIntelligenceData` and an optional callback for navigating to Governance.
2. Derive deterministic copy from `status`, `evidence`, detector rows, capability readiness, `unmeasured`, `agent`, `decisions`, and `proof`.
3. Render one step at a time with accessible step buttons, progress, Previous/Next, and explicit state badges.
4. Show measured source/freshness/digest, bounded conclusion, supporting detector/capability reasons, unknowns, refusal boundary, and next safe review step.
5. Add it to the existing `Overview` tab beside the defensive intelligence panel; no new route or navigation item.
6. Add focused component tests for measured, degraded, unmeasured, and refusal states; prove no execution or targeting button appears.
7. Record the phase evidence in `docs/audit/AI_CORE_EVIDENCE_EXPLANATION_LEDGER_2026-10-10.md`, update the registry, run typecheck/build/focused tests, commit, and push the active branch.

## Acceptance boundary

This phase does not add model-generated explanations, backend writes, review-task creation, tool execution, speech-provider work, haptics, avatar assets, or persistent decision storage. Those require separate contracts and approval.
