# Phase 3 next steps — explicit blockers and verification plan

**Status:** committed as the next implementation step after phase-2 hardening.

This document records work that was **not falsely marked complete**. No gate may be weakened, no threshold may be lowered, and no live-trading or production path may be enabled to make a test pass.

## Required corrective work

1. **Resolve four executor/order-safety regression failures**
   - Enrich synthetic test fixtures with explicit finite notional and exposure proof, or implement an explicitly reviewed adapter contract.
   - Keep the canonical safety kernel fail-closed when proof is absent.
   - Re-run the complete executor/order safety suite.

2. **Integrate approval persistence into the canonical Alembic chain**
   - Add a reversible Alembic migration for approval records and revocation state.
   - Verify empty-database upgrade, downgrade, and deployment migration ordering.
   - Require durable backed-up storage in production; refuse ephemeral approval storage.

3. **Produce and verify CI deployment evidence**
   - Add a CI producer artifact containing commit identity, image digest, provenance/SBOM references, and test conclusions.
   - Require that artifact for manual and automatic deployment paths, with commit/digest matching.
   - Verify protected-environment reviewers and deployment configuration in hosted GitHub, not only static YAML.

4. **Complete evidence-chain reports**
   - Restore truthful reports for phase2-04, phase2-10, phase2-12, phase2-13, phase2-14, phase2-15, and phase2-17.
   - Each report must cite actual files and commands, distinguish pass/refusal/blocker, and never infer runtime verification from static tests.

5. **Install the declared verification environment and rerun blocked suites**
   - Provide the project’s optional dependencies, including `python-multipart`, `websockets`, `psutil`, `scipy`, `xgboost`, `redis`, and other repository-declared test dependencies as appropriate.
   - Re-run full trading collection, Gate M, model-promotion tests, and lifecycle tests.
   - A missing dependency must remain a failed/blocked result, never a skip override.

6. **Execute runtime verification in an authorized disposable environment**
   - Verify Docker/Compose security controls, network namespace and egress policy, read-only mounts, resource limits, seccomp, health failure, rollback, and restart behavior.
   - Verify registry publication, digest immutability, SBOM/provenance, Kubernetes/Helm rendering/admission, ArgoCD consumption, and shellcheck.
   - No broker, secret, production, or live order access is permitted for this verification.

7. **Close distributed durability risks**
   - Validate runner locking/journaling on the actual supported filesystem/runtime.
   - Define ownership/fencing and recovery behavior for multi-worker or clustered execution, or explicitly restrict deployment to a verified single-process boundary.
   - Keep malformed journal and uncertain terminal state fail-closed.

8. **Resolve remaining frontend and lifecycle compatibility debt**
   - Fix pre-existing frontend lint errors without suppressing rules.
   - Repair stale signal-engine fixtures and provide Redis-backed lifecycle dependencies in the declared test environment.
   - Re-run the complete lifecycle and frontend verification suites.

## Acceptance rule

Phase 3 is complete only when each item has executable evidence, the relevant negative tests pass, and an integration review confirms that no safety gate, threshold, authorization boundary, paper/live restriction, or truthfulness rule was weakened. Static local evidence alone does not authorize deployment or live trading.
