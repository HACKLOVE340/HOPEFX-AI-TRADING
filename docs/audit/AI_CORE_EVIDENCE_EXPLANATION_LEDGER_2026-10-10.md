# AI Core Evidence Explanation Ledger — 2026-10-10

## Delivered

The existing AI Core Overview now includes a production-safe Evidence Explanation ledger. It uses the live read-only `/api/ai-core/defensive-intelligence` response and moves through five explicit steps: Observed, Conclusion, Why this follows, Unknowns, and Next safe step.

The ledger shows source, freshness, status, digest, confidence, detector evidence, capability verification, proof classes, unmeasured reasons, and the refusal boundary. It links to the existing Governance tab for review context and adds no new external action.

## Honesty and safety

The heading explicitly says the ledger is not hidden chain-of-thought. It summarizes observable evidence and bounded conclusions only. Missing telemetry remains unknown; unavailable evidence is never rendered as zero, healthy, or complete. The next-step card states that external execution is refused and that human approval is required where the backend reports it.

## Verification

The focused ledger suite passes: 2 tests. The existing AI Core page suite passes: 12 tests. TypeScript passes. The production build remains the required follow-up check before the implementation commit.

## Deferred

Model-generated explanation prose, persistent review decisions, backend mutations, native speech, haptics, avatar assets, and real-time target movement remain separate future contracts. This phase is intentionally deterministic and read-only.
