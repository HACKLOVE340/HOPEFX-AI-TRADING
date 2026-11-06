# Review Strategy

## Scope and evidence

Before reviewing, capture the repository, branch, commit, working-tree state, target subsystem, and requested depth. For a cross-repository audit, inventory every named repo and open PR, but distinguish inventory from source review. Read the authoritative workflows and tests for the target before running commands.

Do not promise an exhaustive audit unless every file in the declared scope was reviewed. For large systems, use a risk-led review of end-to-end flows and high-impact boundaries, supplemented by automated checks. Label this as a bounded or screening review and list excluded areas. Never sample silently while claiming full coverage.

Discover the actual stack and package roots rather than assuming one:

```bash
find . -maxdepth 3 \( -name pyproject.toml -o -name package.json -o -name Cargo.toml -o -name go.mod \) -print
find .github/workflows -maxdepth 1 -type f -print
```

Inspect the repository’s CI/test scripts before choosing equivalent local commands. Avoid executing scripts whose side effects are unclear.

## Lifecycle-first review

Trace at least the relevant path from user/system input to persisted state and final effect. For financial systems, prioritize:

1. identity, authorization, approval, and separation of duties;
2. input/schema validation, provenance, and replay/idempotency;
3. model and strategy input quality, freshness, and limitations;
4. pre-trade risk controls, sizing, limits, kill switch, and fail-closed behavior;
5. order creation/submission/cancellation and broker acknowledgements;
6. timeout, retry, duplicate, partial-fill, restart, reconciliation, and recovery behavior;
7. credential isolation, logs, artifact integrity, operator visibility, and audit trail;
8. deployment network/resource boundaries and environment-specific configuration.

For non-financial systems, replace these with the relevant user harm, trust, data, and recovery boundaries.

## Review categories

Apply categories that fit the target: security/authz, data integrity, concurrency/idempotency, business logic and boundaries, error handling/recovery, resource/timeouts, API/input contracts, dependency/supply chain, observability/auditability, tests/CI, accessibility/UX where relevant, and documentation/skills drift.

Use static scans as leads, not verdicts. Verify reachability, trust boundary, environment, guard behavior, and tests before assigning severity. A workflow failure before checkout or with no step logs is an unresolved infrastructure signal, not proof of a source-code failure.

## Finding record

For every material finding, record:

```text
ID: <stable identifier>
Evidence: <file:lines, test, workflow/run, PR, or external status>
Certainty: <confirmed | reported-but-unverified | unknown>
Category: <security | reliability | lifecycle | data | quality | CI | docs | other>
Severity/Priority: <level plus rationale>
Impact: <specific affected user/system boundary>
Mitigation: <concrete change or owner decision>
Closure evidence: <test, attestation, check, or review that would resolve it>
```

Deduplicate only when findings share the same root cause and remediation. Keep unresolved owner decisions distinct from confirmed defects. Do not report a model as intelligent, profitable, robust, or production-ready without suitable validation evidence.
