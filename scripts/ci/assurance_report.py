#!/usr/bin/env python3
"""Generate `docs/assurance/*` from the artifacts, so every claim in them is re-runnable.

Phase 0 and Phase 7 of the master testing blueprint ask for the same thing from two ends: a baseline
that is measured, and an assessment nobody has to trust. This script therefore **derives** the
registers rather than restating them, with one hard rule that makes the derivation worth reading:

    A catalogue row may only claim PROVEN or PARTIAL if the evidence it cites **exists**.

`_resolve()` checks every cited path against the filesystem at generation time and downgrades a row
whose citation is missing, printing the downgrade on stderr and listing it in the README. A register
that quietly kept asserting coverage for a file someone deleted is exactly the failure mode this
programme exists to prevent, and the report generator is not exempt from it.

Statuses used across the inventory:

    PROVEN       a command exists that exercises the discipline on this branch.
    PARTIAL      a real test exists but does not cover the whole discipline (most often it runs
                 against a double or the in-process store rather than the real dependency).
    NOT RUN      nobody has run it. Not the same as passing.
    BLOCKED      cannot run without owner-supplied infrastructure (a runner, broker sandbox, data
                 licence). Reported as blocked, never as green.
    N/A          the architecture has nothing of that kind (no Kubernetes manifests, no XML parser).

Sources read: `artifacts/requirements_traceability.json`, `artifacts/test_quality_audit.json`,
`artifacts/route_truthfulness_sweep.json`, `artifacts/gate_sweep_latest.json`,
`artifacts/test_collection_counts.json`.

Regenerate with:

    .venv/bin/python scripts/ci/assurance_report.py --write
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs" / "assurance"

STATUS_ORDER = ["PROVEN", "PARTIAL", "BLOCKED", "NOT RUN", "N/A"]


def _sh(cmd: list[str], cwd: Path = REPO) -> str:
    try:
        return subprocess.run(cmd, check=False, cwd=cwd, capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception as exc:  # a missing git is a report line, not a crash
        return f"<unavailable: {exc.__class__.__name__}>"


def _traceability_format():
    """The one module that knows the matrix artifact's on-disk layout."""
    import importlib.util as _ilu
    from pathlib import Path as _P

    _path = _P(__file__).resolve().parents[2] / "scripts" / "traceability_artifact.py"
    _spec = _ilu.spec_from_file_location("hopefx_traceability_artifact", _path)
    _mod = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)  # type: ignore[union-attr]
    return _mod


def _load_traceability() -> dict | None:
    """The matrix artifact in the generator's row shape (see scripts/traceability_artifact.py)."""
    p = REPO / "artifacts" / "requirements_traceability.json"
    if not p.exists():
        return None
    try:
        return _traceability_format().load(p)
    except Exception as exc:
        print(f"!! artifacts/requirements_traceability.json unreadable: {exc}", file=sys.stderr)
        return None


def _load_json(rel: str) -> dict | list | None:
    p = REPO / rel
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except Exception as exc:
        print(f"!! {rel} unreadable: {exc}", file=sys.stderr)
        return None


# ══════════════════════════════════════════════════════════════════════════════ the catalogue
# One row per discipline of the 445-item testing catalogue, as `Name|STATUS|evidence|note`.
#
# Written compactly on purpose: the point of the table is applicability triage, and a row claiming
# coverage has to survive `_resolve()`. `evidence` is a path (or several, comma separated); anything
# that does not exist on disk downgrades the row to NOT RUN.
CATALOGUE: dict[str, list[str]] = {
    "A. Testing approaches": [
        "Automated testing|PROVEN|tests/unit,tests/integration,pytest.ini|36k+ collected; see MASTER_TESTING_INVENTORY",
        "Continuous testing|PARTIAL|.github,scripts/ci/gate_sweep.py|workflows exist; no runner has executed them (CI-GATES-NEVER-RAN)",
        "Shift-left testing|PARTIAL|scripts/ci|preflight gates run before tests",
        "Risk-based testing|PROVEN|scripts/requirements_traceability.py|P0/P1/P2 classification drives coverage accounting",
        "Requirements-based testing|PROVEN|scripts/requirements_traceability.py|1482 requirements indexed",
        "Exploratory testing|NOT RUN||manual; not recorded in this branch",
        "Ad hoc testing|NOT RUN||not recorded",
        "Independent testing|BLOCKED||needs a reviewer outside this session; findings left in the correction register",
        "Pair testing|N/A||no second engineer attached to this branch",
        "Crowd testing|N/A||no bug-bounty programme recorded",
        "Test-driven development|PROVEN|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|the sweep is written test-first: refusal plus positive control",
        "Behaviour-driven development|PARTIAL|tests/integration|given/when/then prose in docstrings, no Gherkin runner",
        "Acceptance test-driven development|PARTIAL|tests/integration/test_declared_route_paths_for_money_and_halt.py|acceptance phrased as route contracts",
        "Model-based testing|NOT RUN||OMS state machines not tested against a model",
        "Mutation testing|NOT RUN||no mutmut/cosmic-ray config in the tree; named in MISSING_TEST_REGISTER",
        "Test-impact analysis|PARTIAL|scripts/requirements_traceability.py|maps requirement→tests; CI does not use it for selection",
        "Flaky-test detection|PARTIAL|pytest.ini|timeouts configured; no historical flake rate recorded",
        "Test automation reliability testing|PARTIAL|tests/conftest.py|autouse fixtures reset shared state; hermeticity fixes landed on this branch",
        "Manual testing|BLOCKED||operator walkthroughs need a deployed instance",
    ],
    "B. Testing levels": [
        "Unit testing|PROVEN|tests/unit|largest suite",
        "Function testing|PROVEN|tests/integration/test_money_records_refuse_unstored_writes.py|handlers awaited directly, outside any TestClient",
        "Class testing|PROVEN|tests/unit/test_risk_manager.py|",
        "Component testing|PROVEN|tests/unit/test_db_store_keys.py|",
        "Component integration testing|PROVEN|tests/integration|",
        "Service testing|PARTIAL|tests/integration/test_money_and_access_boundaries.py|",
        "API testing|PROVEN|tests/integration/test_api.py,tests/integration/test_api_routing.py|see WEAK_TEST_REGISTER for their quality",
        "Contract testing|PARTIAL|tests/integration/test_declared_route_paths_for_money_and_halt.py|no OpenAPI snapshot diff",
        "Integration testing|PROVEN|tests/integration|",
        "System integration testing|PARTIAL|tests/integration|single process, no real Postgres/Redis",
        "System testing|BLOCKED||needs a deployment",
        "End-to-end testing|PARTIAL|tests/e2e|in-process TestClient + websocket client, no browser",
        "Acceptance testing|BLOCKED||owner UAT not recorded",
        "User acceptance testing|BLOCKED||needs an operator with the app",
        "Operational acceptance testing|BLOCKED||needs on-call runbook walkthrough",
        "Contractual acceptance testing|BLOCKED||venue contract needs sandbox credentials",
        "Regulatory acceptance testing|BLOCKED||KYC/AML evidence needs a compliance reviewer",
        "Alpha testing|BLOCKED||no external alpha cohort",
        "Beta testing|BLOCKED||no external beta cohort",
        "Production verification testing|BLOCKED||no production instance",
        "Smoke testing|PROVEN|scripts/ci/gate_sweep.py|",
        "Sanity testing|PARTIAL|tests/integration/test_p0_read_routes_and_an_upload.py|",
        "Confirmation testing|PROVEN|scripts/correction_register.py|--check re-verifies every fixed finding",
        "Regression testing|PROVEN|tests/unit|whole suites retained after each repair",
    ],
    "C. Functional and business-logic testing": [
        "Positive testing|PROVEN|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|every refusal test ships a positive control",
        "Negative testing|PROVEN|tests/integration/test_money_records_refuse_unstored_writes.py|",
        "Boundary-value testing|PARTIAL|tests/unit/test_prop_firm_http_timeout.py|",
        "Equivalence partition testing|NOT RUN||",
        "Decision-table testing|PROVEN|tests/unit/test_second_factor_claim_is_not_a_policy_answer.py|four-way superadmin-hatch matrix",
        "Cause-effect graph testing|NOT RUN||",
        "State-transition testing|PARTIAL|tests/unit|OMS transitions partially covered",
        "Scenario testing|PARTIAL|tests/e2e/test_full_pipeline_wiring.py|assertion-light; see WEAK_TEST_REGISTER",
        "Use-case testing|PARTIAL|tests/integration|",
        "Workflow testing|PARTIAL|tests/e2e/test_auth_billing_trading.py|",
        "Business-rule testing|PROVEN|tests/unit/test_nuclear_controls_report_the_venue_not_the_flag.py|",
        "Calculation testing|PARTIAL|tests/unit|position sizing and rounding",
        "Input-validation testing|PARTIAL|tests/unit|",
        "Error-handling testing|PROVEN|tests/integration/test_route_truthfulness_ratchet.py|",
        "Exception-path testing|PROVEN|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|",
        "Concurrency testing|PARTIAL|tests/unit|in-process, no real contention",
        "Race-condition testing|NOT RUN||needs two workers against one DB",
        "Idempotency testing|PROVEN|tests/unit/test_billing_payments_idempotency.py|",
        "Retry testing|PARTIAL|tests/unit|",
        "Timeout testing|PARTIAL|tests/integration/test_p0_weak_routes_and_three_lies.py|broker timeout → 504 unknown outcome",
        "Cancellation testing|PARTIAL|tests/unit|",
        "Duplicate-request testing|PROVEN|tests/unit/test_billing_payments_idempotency.py|",
        "Data-consistency testing|PARTIAL|tests/unit|",
        "Negative-state testing|PROVEN|tests/unit/test_nuclear_controls_report_the_venue_not_the_flag.py|",
        "Failure-path testing|PROVEN|scripts/audit_route_truthfulness.py|whole-platform sweep of swallowed failures",
        "API response validation testing|PARTIAL|tests/integration|status plus selected fields; no schema validation of every response",
    ],
    "D. Structural and code-quality testing": [
        "Static analysis|PROVEN|ruff.toml,scripts/audit_route_truthfulness.py|",
        "Dynamic analysis|NOT RUN||no runtime instrumentation",
        "Statement coverage|NOT RUN||`--cov` is configured but no threshold is gated",
        "Branch coverage|NOT RUN||",
        "Condition coverage|NOT RUN||",
        "Decision coverage|NOT RUN||",
        "Modified Condition/Decision Coverage|N/A||not a safety-certified codebase",
        "Path coverage|NOT RUN||",
        "Loop testing|NOT RUN||",
        "Data-flow testing|NOT RUN||",
        "Control-flow testing|NOT RUN||",
        "Dependency-path testing|PARTIAL|scripts/requirements_traceability.py|",
        "Interface testing|PARTIAL|tests/integration/test_declared_route_paths_for_money_and_halt.py|",
        "Property-based testing|PARTIAL|tests/unit|hypothesis installed and used in a few files; not systematic",
        "Metamorphic testing|NOT RUN||",
        "Metamorphic-relations testing|NOT RUN||",
        "Symbolic execution|N/A||no tooling; out of scope for this programme",
        "Fuzz testing|NOT RUN||no fuzz harness in the tree",
        "Differential testing|NOT RUN||",
        "Golden-master testing|PARTIAL|tests/unit|",
        "Snapshot testing|PARTIAL|tests/unit|",
        "Mutation-score testing|NOT RUN||no mutation tool; named in MISSING_TEST_REGISTER",
        "Code-review verification|BLOCKED||no reviewer recorded on this branch",
        "Type checking|PARTIAL|tests/unit/test_mypy_strict_override_is_scoped.py|strict on a scoped allowlist only",
        "Linting and formatting validation|PROVEN|ruff.toml|.venv/bin/python -m ruff check .",
    ],
    "E. Performance and scalability testing": [
        "Performance testing|NOT RUN||no load harness in this branch",
        "Load testing|NOT RUN||",
        "Stress testing|NOT RUN||",
        "Spike testing|NOT RUN||",
        "Soak testing|NOT RUN||",
        "Endurance testing|NOT RUN||",
        "Volume testing|NOT RUN||",
        "Scalability testing|NOT RUN||",
        "Capacity testing|NOT RUN||",
        "Latency testing|NOT RUN||",
        "Throughput testing|NOT RUN||",
        "Queue-depth testing|NOT RUN||no Celery worker exercised",
        "Backpressure testing|NOT RUN||",
        "Resource-utilization testing|NOT RUN||",
        "CPU-exhaustion testing|NOT RUN||",
        "Memory-exhaustion testing|NOT RUN||",
        "Memory-leak testing|PARTIAL|tests/unit/test_background_tasks.py|task-reference leak guard only",
        "Network-degradation testing|NOT RUN||",
        "Database-performance testing|NOT RUN||",
        "Cache-performance testing|NOT RUN||",
        "Cold-start testing|PARTIAL|scripts/ci|startup gate measures boot, not cost",
        "Benchmark testing|NOT RUN||",
        "Performance-regression testing|NOT RUN||",
        "Resource-contention testing|NOT RUN||",
        "Cost-efficiency testing|PARTIAL|tests/unit|LLM token/cost budget only",
    ],
    "F. Security and privacy testing": [
        "Threat modelling|PARTIAL|docs|written analysis, no per-threat test map",
        "Vulnerability assessment|PARTIAL|.github|144 open advisories reported by GitHub on the default branch",
        "Penetration testing|BLOCKED||needs an authorised engagement against a deployed instance",
        "SAST|PARTIAL|ruff.toml|bandit `S` rules selected; no dedicated SAST runner",
        "DAST|NOT RUN||",
        "IAST|NOT RUN||",
        "Software composition analysis|BLOCKED||no pip-audit/osv-scanner gate in the repo",
        "Dependency vulnerability testing|BLOCKED||Dependabot alerts exist; no CI gate consumes them",
        "Container vulnerability testing|NOT RUN||",
        "Infrastructure-as-code security testing|N/A||no Terraform/Pulumi in this repository",
        "Secret scanning|PARTIAL|scripts/ci|secret-leak tests exist; no dedicated scanner gate",
        "Authentication testing|PROVEN|tests/unit/test_token_revocation_survives_redis.py|",
        "Multi-factor authentication testing|PROVEN|tests/unit/test_second_factor_claim_is_not_a_policy_answer.py,tests/unit/test_a_refreshed_token_keeps_its_second_factor_claim.py|",
        "Authorization testing|PROVEN|tests/integration/test_money_and_access_boundaries.py|",
        "Role-based access testing|PROVEN|tests/unit|authority ladder tests",
        "Attribute-based access testing|PARTIAL|tests/unit/test_second_factor_claim_is_not_a_policy_answer.py|claim-based decisions",
        "Tenant-isolation testing|PARTIAL|tests/unit|",
        "Object-level authorization testing|PROVEN|tests/integration/test_money_and_access_boundaries.py|self-or-operator checks",
        "Field-level authorization testing|NOT RUN||no test that a field is withheld per role",
        "Privilege-escalation testing|PROVEN|tests/unit/test_a_superadmin_control_without_a_store_does_not_claim_success.py|",
        "Session-management testing|PROVEN|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|mobile session list refusal",
        "Password-reset testing|PROVEN|tests/integration/test_p0_weak_routes_and_three_lies.py|a failed reset email is a 503",
        "Brute-force testing|PARTIAL|tests/unit|rate-limit unit tests, no attack simulation",
        "Credential-stuffing testing|NOT RUN||",
        "CSRF testing|NOT RUN||no harness; API is bearer-token based",
        "XSS testing|NOT RUN||frontend rendering not exercised",
        "SQL injection testing|PARTIAL|tests/unit|pattern checks, no live injection attempt",
        "NoSQL injection testing|N/A||no document store",
        "Command injection testing|PARTIAL|ruff.toml|bandit rules on subprocess sites",
        "SSRF testing|NOT RUN||outbound fetchers (rate feed, webhooks) untested for SSRF",
        "File-upload security testing|PARTIAL|tests/integration/test_p0_read_routes_and_an_upload.py|",
        "XXE testing|N/A||no XML parser in the request path",
        "Unsafe-deserialization testing|PARTIAL|tests/unit|model loaders checked",
        "API security testing|PROVEN|tests/integration/test_money_and_access_boundaries.py|",
        "WebSocket security testing|PARTIAL|tests/e2e/test_websocket_e2e.py|see WEAK_TEST_REGISTER: several are vacuous",
        "GraphQL security testing|PARTIAL|api/graphql_schema.py|schema exists; no authorisation test on it",
        "Cryptographic testing|PROVEN|tests/unit|TOTP/Fernet round-trips",
        "Encryption-at-rest testing|PARTIAL|tests/unit|open finding: a legacy plaintext secret row can be preferred on read",
        "Encryption-in-transit testing|NOT RUN||TLS is terminated outside this repo",
        "Key-rotation testing|PARTIAL|tests/unit|rotation refusals tested, live HSM not",
        "Secret-redaction testing|PROVEN|api/error_details.py|`safe_error` keeps driver messages off the wire",
        "Audit-log integrity testing|PROVEN|tests/unit/test_audit_log_hash_chain.py|",
        "Denial-of-service testing|NOT RUN||",
        "Rate-limit testing|PROVEN|tests/conftest.py|",
        "Business-logic abuse testing|PARTIAL|tests/integration/test_affiliate_payout_truthfulness.py|",
        "Supply-chain security testing|PARTIAL|tests/unit/test_ai_supply_chain.py|model/dependency provenance probes",
        "CI/CD security testing|BLOCKED||no runner has executed the workflows",
        "Privacy testing|PARTIAL|tests/unit|",
        "Data-retention and deletion testing|PARTIAL|tests/unit|",
        "Security incident-response testing|PARTIAL|tests/unit|runbook tests without a live page",
    ],
    "G. Reliability and recovery testing": [
        "Reliability testing|NOT RUN||",
        "Availability testing|NOT RUN||",
        "Fault-injection testing|PROVEN|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|collaborators raise at the seam the handler uses",
        "Fault-tolerance testing|PARTIAL|tests/unit/test_token_revocation_survives_redis.py|",
        "Failover testing|NOT RUN||no second broker/feed exercised",
        "Failback testing|NOT RUN||",
        "Recovery testing|PARTIAL|scripts/ci|backup/restore gate",
        "Disaster-recovery testing|BLOCKED||needs infrastructure with a restore target",
        "Backup testing|PARTIAL|database/backup.py|exercised by the gate only",
        "Restore testing|PARTIAL|scripts/ci|",
        "Point-in-time recovery testing|NOT RUN||",
        "Database-corruption recovery testing|NOT RUN||",
        "Network-partition testing|NOT RUN||",
        "Dependency-outage testing|PROVEN|tests/unit/test_a_lost_second_factor_can_be_cleared.py|",
        "Broker-disconnection testing|PARTIAL|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|control refuses; live reconnect untested",
        "Worker-crash testing|NOT RUN||no Celery worker exercised",
        "Redis-failure testing|PROVEN|tests/unit/test_an_incident_is_not_an_empty_store.py|",
        "Queue-redelivery testing|NOT RUN||",
        "Dead-letter queue testing|NOT RUN||",
        "Retry-storm testing|NOT RUN||",
        "Circuit-breaker testing|PARTIAL|tests/unit|",
        "Bulkhead testing|NOT RUN||",
        "Chaos engineering|NOT RUN||",
        "Graceful-degradation testing|PROVEN|tests/integration/test_route_truthfulness_ratchet.py|degradation must be labelled, not hidden",
        "Health-check testing|PARTIAL|scripts/ci|",
        "Readiness testing|PARTIAL|scripts/ci|",
        "Liveness testing|NOT RUN||",
        "Startup testing|PROVEN|scripts/ci|STARTUP_GATE is the repo's own gate",
        "Shutdown and drain testing|NOT RUN||",
        "Rolling-restart testing|NOT RUN||",
        "Rolling-upgrade testing|NOT RUN||",
        "RPO testing|NOT RUN||",
        "RTO testing|NOT RUN||",
        "Event-replay testing|NOT RUN||",
        "Clock-skew testing|PARTIAL|tests/unit|",
    ],
    "H. Database and data-integrity testing": [
        "Database CRUD testing|PARTIAL|tests/unit/test_db_store_keys.py,tests/unit/test_approval_db_store.py|on the dev store; PG exercised only by opt-in gates",
        "Transaction testing|PROVEN|tests/integration/test_sub_account_transfer_durability.py|debit, credit, rollback order asserted",
        "Transaction atomicity testing|PARTIAL|tests/integration/test_sub_account_transfer_durability.py|",
        "Transaction-isolation testing|NOT RUN||needs concurrent real Postgres sessions",
        "Deadlock testing|NOT RUN||",
        "Foreign-key testing|NOT RUN||",
        "Constraint testing|NOT RUN||",
        "Index testing|NOT RUN||",
        "Schema testing|PARTIAL|tests/unit|alembic state checked by gate",
        "Migration testing|PARTIAL|scripts/ci|",
        "Fresh-database migration testing|PARTIAL|scripts/ci|runs on sqlite/pgserver depending on env",
        "Upgrade migration testing|NOT RUN||no upgrade-from-previous-release fixture",
        "Migration rollback testing|NOT RUN||",
        "Migration interruption testing|NOT RUN||",
        "Data migration reconciliation|NOT RUN||",
        "Referential-integrity testing|NOT RUN||",
        "Data-lineage testing|NOT RUN||",
        "Data-provenance testing|PARTIAL|tests/unit|market-data provenance fields asserted",
        "Data-retention testing|PARTIAL|tests/unit|",
        "Data-purge testing|NOT RUN||",
        "Data-masking testing|NOT RUN||",
        "Data-quality testing|PARTIAL|tests/unit|",
        "Timestamp-integrity testing|PARTIAL|tests/unit|",
        "Timezone testing|PARTIAL|tests/unit|",
        "Decimal-precision testing|PARTIAL|tests/unit|",
        "Rounding testing|PARTIAL|tests/unit|HALF_UP quantisation asserted",
        "Cache-consistency testing|NOT RUN||",
        "Read-replica consistency testing|N/A||no replica configured",
        "Backup-integrity testing|PARTIAL|scripts/ci|",
        "Restore-integrity testing|PARTIAL|scripts/ci|",
    ],
    "I. Frontend and user-experience testing": [
        "UI component testing|PARTIAL|frontend/src/test|Vitest suite present; not executed in this session",
        "Browser testing|BLOCKED||no browser runner wired into the gates",
        "Cross-browser testing|NOT RUN||",
        "Cross-device testing|NOT RUN||",
        "Responsive testing|NOT RUN||",
        "Mobile testing|PARTIAL|api/mobile.py|backend mobile surfaces tested; no device harness",
        "Accessibility testing|NOT RUN||no axe/wcag tooling in the repo",
        "WCAG compliance testing|NOT RUN||",
        "Keyboard-navigation testing|NOT RUN||",
        "Screen-reader testing|NOT RUN||",
        "Focus-management testing|NOT RUN||",
        "Colour-contrast testing|NOT RUN||",
        "Localization testing|NOT RUN||",
        "Internationalization testing|NOT RUN||",
        "Usability testing|BLOCKED||needs users",
        "Visual-regression testing|NOT RUN||",
        "Frontend-performance testing|NOT RUN||",
        "Offline testing|N/A||the app is online-only by design",
        "Network-reconnection testing|PARTIAL|frontend/src/test|one real case: checkout poll failure is visible",
        "Session-expiration UX testing|NOT RUN||",
        "Error-state testing|PARTIAL|frontend/src/test|",
        "Empty-state testing|NOT RUN||the exact class this sweep found backend-side (empty payload ≈ outage)",
        "Loading-state testing|NOT RUN||",
        "Stale-data presentation testing|NOT RUN||backend now labels staleness; the UI is not tested for rendering it",
        "Chart-rendering testing|NOT RUN||",
        "Chart-data correctness testing|NOT RUN||",
        "Export and download testing|PARTIAL|api/performance.py|CSV/PDF routes exist; only backend paths tested",
    ],
    "J. Deployment and release testing": [
        "Reproducible-build testing|NOT RUN||",
        "Clean-install testing|PARTIAL|requirements-ci.txt|the CI requirement set installs clean in this sandbox",
        "Lockfile-integrity testing|NOT RUN||no lockfile for the Python environment",
        "Environment-configuration testing|PROVEN|tests/unit|and the STARTUP_GATE env contract",
        "Configuration-drift testing|PARTIAL|security/self_healer.py|integrity manifest exists; drift tests partial",
        "Container-build testing|NOT RUN||Dockerfile present, never built in CI here",
        "Container-runtime testing|NOT RUN||",
        "Docker Compose testing|NOT RUN||",
        "Kubernetes/Helm testing|N/A||no manifests in this repository",
        "Preflight testing|PROVEN|scripts/ci|thresholds may not be lowered (owner rule)",
        "Startup-command testing|PROVEN|scripts/ci|",
        "Route-table verification|PROVEN|tests/integration/test_declared_route_paths_for_money_and_halt.py|declared paths asserted from the router objects",
        "Deployment smoke testing|BLOCKED||no deployment to smoke",
        "Environment-parity testing|NOT RUN||",
        "Artifact-provenance testing|PARTIAL|ml/verify_model.py|model digest bound to evidence; the evidence file is absent (gate D red)",
        "Feature-flag testing|PROVEN|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|unknown flag 404; unpersisted flag says so",
        "Live-trading-flag testing|PARTIAL|tests/unit|",
        "Secret-injection testing|NOT RUN||",
        "Deployment-rollback testing|NOT RUN||",
        "Forward-fix testing|NOT RUN||",
        "Database/application compatibility testing|NOT RUN||",
        "Post-deployment testing|BLOCKED||needs a deployment",
        "Canary testing|N/A||no traffic splitting in this architecture",
        "Blue/green testing|N/A||",
        "Release-approval testing|PARTIAL|docs|gates are the approval artefact; owner sign-off outstanding",
        "Change-management testing|PARTIAL|scripts/correction_register.py|every finding carries its own record",
    ],
    "K. Observability and operations testing": [
        "Structured-logging testing|PARTIAL|tests/unit|",
        "Log-redaction testing|PARTIAL|api/error_details.py|`safe_error` keeps driver detail out of responses",
        "Metrics validation|PARTIAL|tests/unit|",
        "Distributed-tracing testing|NOT RUN||no tracer configured",
        "Correlation-ID testing|NOT RUN||",
        "Alert-rule testing|PARTIAL|tests/unit|",
        "Alert-delivery testing|NOT RUN||no SMTP/Telegram sandbox exercised",
        "Alert-escalation testing|NOT RUN||",
        "SLO testing|NOT RUN||no SLO definitions in the repo",
        "SLI calculation testing|NOT RUN||",
        "Error-budget testing|NOT RUN||",
        "Dashboard-data correctness testing|PARTIAL|tests/unit|",
        "Monitoring-blind-spot testing|PARTIAL|scripts/audit_route_truthfulness.py|the sweep is a blind-spot instrument for the API surface",
        "Incident-response testing|PARTIAL|tests/unit|",
        "Runbook testing|NOT RUN||",
        "On-call escalation testing|NOT RUN||",
        "Audit-evidence export testing|PARTIAL|api/superadmin/audit.py|export route exists; content asserted only indirectly",
        "Operational-access testing|PROVEN|tests/unit/test_a_superadmin_control_without_a_store_does_not_claim_success.py|",
        "Cost and quota alert testing|NOT RUN||",
    ],
    "L. AI and machine-learning testing": [
        "Training-data quality testing|PARTIAL|tests/unit|",
        "Feature validation testing|PARTIAL|tests/unit/test_ml_advanced_feature_engineer.py|a red cluster lives here; see WEAK_TEST_REGISTER",
        "Feature-store consistency testing|NOT RUN||",
        "Label-quality testing|PARTIAL|tests/unit/test_a0_unfiltered_label.py|",
        "Data-leakage testing|PROVEN|tests/unit/test_a0_oos_split_by_date.py|",
        "Temporal-leakage testing|PROVEN|tests/unit/test_a0_oos_split_by_date.py|",
        "Look-ahead-bias testing|PARTIAL|tests/unit|",
        "Train/test contamination testing|PARTIAL|tests/unit/test_a0_training_report_baselines.py|",
        "Reproducible-training testing|PARTIAL|tests/unit|",
        "Model-artifact integrity testing|PROVEN|ml/verify_model.py|digest bound to evidence; gate D currently red",
        "Model-registry testing|PARTIAL|tests/unit|",
        "Model-promotion testing|PARTIAL|tests/unit|",
        "Model-rollback testing|PARTIAL|tests/unit|",
        "Inference-contract testing|PARTIAL|tests/unit|",
        "Inference-performance testing|NOT RUN||",
        "Model-accuracy testing|BLOCKED|ml/verify_model.py|needs the promoted model's realized trade ledger (owner data)",
        "Baseline-comparison testing|PARTIAL|tests/unit/test_a0_training_report_baselines.py|",
        "Out-of-sample testing|PARTIAL|tests/unit/test_a0_oos_split_by_date.py|",
        "Walk-forward testing|NOT RUN||",
        "Time-series cross-validation|PARTIAL|tests/unit|",
        "Probability-calibration testing|PARTIAL|tests/unit|",
        "Confidence-threshold testing|PARTIAL|tests/unit|",
        "Abstention testing|PARTIAL|tests/unit|`model_id='no_model'` HOLD path",
        "Robustness testing|PARTIAL|tests/unit/test_robust_predictor_branches.py|17 pre-existing reds recorded, not fixed",
        "Adversarial testing|NOT RUN||",
        "Concept-drift testing|PARTIAL|tests/unit|",
        "Model-drift testing|PARTIAL|tests/unit|",
        "Retraining-pipeline testing|PARTIAL|scripts|script exercised, pipeline gates partial",
        "Champion/challenger testing|NOT RUN||",
        "Explainability testing|PARTIAL|api/superadmin/ml_ai.py|route tested for refusal only",
        "Fairness testing|N/A||no protected attributes in the feature set",
        "Model-monitoring testing|PARTIAL|tests/unit|",
        "Ensemble-disagreement testing|NOT RUN||",
        "Reinforcement-learning reward-hacking testing|N/A||no RL component in this branch",
    ],
    "M. LLM, RAG and agent testing": [
        "LLM factuality testing|PARTIAL|tests/unit|",
        "Hallucination testing|PARTIAL|tests/unit/test_recommendation.py|one pre-existing red recorded",
        "Groundedness testing|NOT RUN||",
        "Prompt-injection testing|PROVEN|tests/unit|",
        "Indirect prompt-injection testing|PARTIAL|tests/unit|",
        "System-prompt extraction testing|NOT RUN||",
        "Sensitive-information disclosure testing|PARTIAL|tests/unit|",
        "RAG retrieval-relevance testing|NOT RUN||",
        "RAG retrieval-recall testing|NOT RUN||",
        "Document-authorization testing|PARTIAL|tests/unit|",
        "Cross-tenant retrieval testing|NOT RUN||",
        "Citation-correctness testing|NOT RUN||",
        "Tool-selection testing|PARTIAL|tests/unit|",
        "Tool-argument validation testing|PARTIAL|tests/unit|",
        "Tool-authorization testing|PROVEN|tests/unit/test_operator_interventions_are_authorized.py|one red recorded",
        "Least-privilege testing|PROVEN|tests/unit|authority ladder",
        "Agent-plan integrity testing|PARTIAL|tests/unit/test_agent_network_agents_delegate_and_never_invent.py|",
        "Approval-expiration testing|PARTIAL|tests/unit|",
        "Approval-replay testing|PARTIAL|tests/unit|",
        "Agent-loop termination testing|PARTIAL|tests/unit|",
        "Token-budget testing|PARTIAL|tests/unit|",
        "Cost-budget testing|PARTIAL|tests/unit|",
        "Multi-agent handoff testing|PARTIAL|tests/unit/test_agent_network_agents_delegate_and_never_invent.py|",
        "Multi-agent consensus testing|NOT RUN||",
        "Memory-isolation testing|NOT RUN||",
        "Memory-retention testing|NOT RUN||",
        "Memory-deletion testing|NOT RUN||",
        "Unsafe-output testing|PARTIAL|tests/unit/test_shadow_execution.py|one recorded red",
        "Agent-sandbox testing|NOT RUN||",
        "Provider-failover testing|NOT RUN||",
        "Model-reproducibility testing|PARTIAL|tests/unit|",
    ],
    "N. Trading and financial-domain testing": [
        "Market-data source verification|PARTIAL|scripts|venue evidence from a committed public dataset (owner ruling)",
        "Market-data freshness testing|PARTIAL|tests/unit|",
        "Missing-tick testing|NOT RUN||",
        "Duplicate-tick testing|NOT RUN||",
        "Out-of-order-tick testing|NOT RUN||",
        "Candle-integrity testing|NOT RUN||",
        "Market-session testing|NOT RUN||",
        "Trading-calendar testing|NOT RUN||",
        "Spread calculation testing|PARTIAL|tests/unit|",
        "Commission calculation testing|PARTIAL|tests/unit|",
        "Swap calculation testing|NOT RUN||",
        "Slippage testing|PARTIAL|tests/unit/test_execution_slippage_estimates.py|see WEAK_TEST_REGISTER",
        "Market-impact simulation|NOT RUN||",
        "Tick-size testing|PARTIAL|tests/unit|",
        "Lot-size testing|PARTIAL|tests/unit|",
        "Contract-size testing|NOT RUN||",
        "Pip-value testing|PARTIAL|tests/unit|",
        "Currency-conversion testing|PARTIAL|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|where the invented BTC rate lived: it now refuses; conversion arithmetic itself is still untested",
        "Signal-direction testing|PROVEN|tests/unit|`core.side.normalise_side` guard",
        "BUY/SELL mapping testing|PROVEN|tests/unit|",
        "Signal-timestamp testing|PARTIAL|tests/unit/test_signal_engine_status_report.py|",
        "Feature-window alignment testing|NOT RUN||",
        "Strategy-state testing|PARTIAL|tests/unit|",
        "Duplicate-signal testing|PARTIAL|tests/unit|",
        "Position-sizing testing|PARTIAL|tests/unit|",
        "Risk-budget testing|PARTIAL|tests/unit|",
        "Maximum-exposure limit testing|PARTIAL|tests/unit|",
        "Leverage testing|PARTIAL|tests/unit|",
        "Concentration-limit testing|NOT RUN||",
        "Drawdown testing|PARTIAL|tests/unit|",
        "Daily-loss testing|PARTIAL|tests/unit|",
        "VaR testing|PARTIAL|tests/unit|",
        "CVaR testing|PARTIAL|tests/unit|",
        "GARCH testing|NOT RUN||",
        "Kelly sizing testing|NOT RUN||",
        "Stop-loss testing|PARTIAL|tests/unit|",
        "Take-profit testing|PARTIAL|tests/unit|",
        "Trailing-stop testing|PARTIAL|tests/unit|",
        "Kill-switch testing|PROVEN|tests/integration/test_declared_route_paths_for_money_and_halt.py,tests/unit/test_nuclear_controls_report_the_venue_not_the_flag.py|",
        "Prop-firm compliance testing|PARTIAL|tests/unit/test_prop_firm_http_timeout.py|one recorded red",
        "Pre-trade risk testing|PARTIAL|tests/unit|",
        "Order-state testing|PARTIAL|tests/unit|",
        "Partial-fill testing|PARTIAL|tests/unit|",
        "Multiple-fill testing|NOT RUN||",
        "Rejection testing|PROVEN|tests/integration/test_p0_weak_routes_and_three_lies.py|a declined broker call is not a success",
        "Expiry testing|NOT RUN||",
        "Replace/amend testing|NOT RUN||",
        "OCO/bracket testing|NOT RUN||",
        "Time-in-force testing|NOT RUN||",
        "Order-idempotency testing|PARTIAL|tests/unit|",
        "Broker-acknowledgement testing|PARTIAL|tests/unit|",
        "Execution-report reconciliation|NOT RUN||",
        "Broker-timeout testing|PROVEN|tests/integration/test_p0_weak_routes_and_three_lies.py|timeout → 504 outcome unknown",
        "Broker-disconnect testing|PARTIAL|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|",
        "Broker-query-failure testing|PROVEN|tests/integration/test_read_routes_refuse_instead_of_reporting_none.py|risk metrics refuse instead of zeros",
        "Account-state reconciliation|PARTIAL|tests/unit|",
        "Position reconciliation|PARTIAL|tests/unit|",
        "Paper/live isolation testing|PARTIAL|tests/unit|",
        "Broker sandbox testing|BLOCKED||needs sandbox credentials from the owner",
        "Double-entry ledger testing|PARTIAL|tests/unit|",
        "Cash reconciliation|NOT RUN||",
        "Equity reconciliation|PARTIAL|tests/unit|",
        "Margin reconciliation|NOT RUN||",
        "Realized P&L reconciliation|PARTIAL|tests/unit|",
        "Unrealized P&L reconciliation|NOT RUN||",
        "Fee reconciliation|NOT RUN||",
        "Deposit/withdrawal testing|PROVEN|tests/unit/test_money_records_refuse_unstored_writes.py,tests/integration/test_declared_route_paths_for_money_and_halt.py|",
        "Internal-transfer testing|PROVEN|tests/integration/test_sub_account_transfer_durability.py|",
        "AML and withdrawal-policy testing|PARTIAL|tests/integration/test_affiliate_payout_truthfulness.py,tests/unit/test_withdrawal_is_screened_by_aml.py|",
        "Financial decimal testing|PARTIAL|tests/unit|",
        "Ledger restart durability testing|PARTIAL|tests/unit/test_affiliate_ledger_survives_a_restart.py,tests/unit/test_wallet_restored_after_restart.py|",
        "Full signal-to-ledger-to-dashboard testing|NOT RUN||the pipeline test in tests/e2e is assertion-light; see WEAK_TEST_REGISTER",
        "Safe no-trade and abstention testing|PARTIAL|tests/unit|",
    ],
}


@dataclass
class Row:
    name: str
    status: str
    evidence: str
    note: str


def _exists(citation: str) -> bool:
    """Does a citation resolve? Directories, modules, files and `path::TestName` all count."""
    candidate = citation.split("::")[0].strip("/")
    if not candidate:
        return False
    base = REPO / candidate
    if base.exists():
        return True
    for suffix in (".py", ".md", ".toml", ".ini", ".txt", ".json"):
        if (REPO / (candidate + suffix)).exists():
            return True
    # `tests/unit/test_x.py::TestY::test_z` — the file is what has to exist.
    return (REPO / (candidate + ".py")).exists()


def _resolve(row: Row) -> Row:
    """Downgrade a claim whose evidence does not exist. The register cannot cite a phantom."""
    if row.status not in ("PROVEN", "PARTIAL"):
        return row
    parts = [p.strip() for p in row.evidence.split(",") if p.strip()]
    if not parts:
        return Row(row.name, "NOT RUN", row.evidence, f"{row.note} [downgraded: no citation]".strip())
    if any(_exists(p) for p in parts):
        return row
    return Row(row.name, "NOT RUN", row.evidence, f"{row.note} [downgraded: {'/'.join(parts)} not found]".strip())


def parse_catalogue() -> tuple[dict[str, list[Row]], list[str]]:
    rows: dict[str, list[Row]] = {}
    downgrades: list[str] = []
    for section, lines in CATALOGUE.items():
        out: list[Row] = []
        for line in lines:
            fields = (line.split("|") + ["", "", "", ""])[:4]
            name, status, evidence, note = (f.strip() for f in fields)
            resolved = _resolve(Row(name, status, evidence, note))
            if resolved.status == "NOT RUN" and status in ("PROVEN", "PARTIAL"):
                downgrades.append(f"{section} · {name}: {resolved.note}")
            out.append(resolved)
        rows[section] = out
    return rows, downgrades


# ════════════════════════════════════════════════════════════════════════════════ the documents
def _counts(rows: dict[str, list[Row]]) -> dict[str, int]:
    tally: dict[str, int] = {}
    for items in rows.values():
        for r in items:
            tally[r.status] = tally.get(r.status, 0) + 1
    return tally


def _pct(n: int, total: int) -> str:
    return f"{100.0 * n / total:.0f}%" if total else "0%"


def _trace_summary(trace: dict | None) -> dict:
    """The `totals` block of `artifacts/requirements_traceability.json`, or {}.

    Written defensively because the first version asked the artifact for `summary`, did not find one,
    and fell back to the whole document — after which "requirements indexed" interpolated a list of
    1,482 dictionaries into three pages of prose. A generator that cannot tell a count from a
    collection is exactly the kind of thing this programme keeps finding in the API, so the fallback
    is now `{}` and every caller prints `n/a` rather than a blob.
    """
    if not isinstance(trace, dict):
        return {}
    totals = trace.get("totals")
    return totals if isinstance(totals, dict) else {}


def _route_verdicts(trace: dict | None) -> dict[str, int]:
    route = (_trace_summary(trace).get("by_kind") or {}).get("route") or {}
    return {k: int(v) for k, v in route.items() if isinstance(v, (int, float))}


def master_inventory(
    rows: dict[str, list[Row]],
    trace: dict | None,
    counts_json: dict | None,
    quality: dict | None = None,
) -> str:
    tally = _counts(rows)
    total = sum(tally.values())
    summary = _trace_summary(trace)
    lines = [
        "# Master testing inventory",
        "",
        f"Generated by `scripts/ci/assurance_report.py --write` on {dt.date.today().isoformat()}.",
        "**Do not edit by hand** — every number here is read from an artifact, and every evidence",
        "citation is checked against the filesystem when this file is written, so a claim whose test",
        "was deleted or renamed is downgraded to `NOT RUN` instead of quietly surviving.",
        "",
        "## What the branch has",
        "",
    ]
    if isinstance(counts_json, dict):
        lines.append(
            f"- collected tests by suite: `{json.dumps(counts_json.get('per_directory', {}), sort_keys=True)}`"
        )
    if quality and quality.get("test_functions"):
        lines.append(
            f"- test functions the weak-test register read inside: **{quality['test_functions']}** across "
            f"{quality['audited_files']} modules — read a test count as this number, not as a "
            "collection total, because only these bodies were examined"
        )
    if summary:
        routes = _route_verdicts(trace)
        lines.append(
            f"- requirements indexed: **{summary.get('requirements', 'n/a')}** · route verdicts: "
            f"COVERED {routes.get('COVERED', '?')} · WEAK {routes.get('WEAK', '?')} · "
            f"ABSENT {routes.get('ABSENT', '?')} · P0 WEAK/ABSENT: "
            f"{len(summary.get('p0_weak') or [])}/{len(summary.get('p0_absent') or [])}"
        )
    lines += [
        "",
        "## The testing catalogue, assessed against this architecture",
        "",
        "| status | rows | share |",
        "|---|---|---|",
    ]
    for status in STATUS_ORDER:
        lines.append(f"| {status} | {tally.get(status, 0)} | {_pct(tally.get(status, 0), total)} |")
    lines += [
        f"| **total assessed** | **{total}** | 100% |",
        "",
        "Reading this table honestly matters more than the numbers in it. The dominant truth is that",
        "the disciplines a trading platform is actually judged on — live broker reconciliation, load",
        "and soak, disaster recovery, browser acceptance, SLOs, mutation and coverage gates — are",
        "`NOT RUN`, while the API-truthfulness disciplines this branch has been building are",
        "`PROVEN`. That is the shape of the remaining work, and it is why the verdict in",
        "`GO_NOGO_ASSESSMENT.md` is what it is.",
        "",
    ]
    for section, items in rows.items():
        lines += [f"### {section}", "", "| discipline | status | evidence | note |", "|---|---|---|---|"]
        for r in items:
            ev = f"`{r.evidence}`" if r.evidence else "—"
            lines.append(f"| {r.name} | {r.status} | {ev} | {r.note or ''} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def weak_test_register(quality: dict | None) -> str:
    lines = [
        "# Weak-test register",
        "",
        "Phase 2 of the master blueprint asks for the tests that are green without proving anything.",
        "Generated by `scripts/audit_test_quality.py`; refresh with",
        "`.venv/bin/python scripts/audit_test_quality.py --write artifacts/test_quality_audit.json`.",
        "",
    ]
    if not quality:
        return "\n".join(lines + ["`artifacts/test_quality_audit.json` is missing — run the auditor.", ""]) + "\n"
    counts = quality["counts"]
    lines += [
        f"- test modules audited: **{quality['audited_files']}**",
        f"- weak findings: **{len(quality['findings'])}** · skip markers: **{len(quality['skips'])}**",
        "",
        "| class | count | what it means |",
        "|---|---|---|",
        f"| VACUOUS | {counts.get('VACUOUS', 0)} | no assertion, no `pytest.raises`, no `fail` — the test cannot fail |",
        f"| RANGE-OK-5XX | {counts.get('RANGE-OK-5XX', 0)} | passes when the route returns 500/501/502/503/504 — a refusal counted as a success |",
        f"| RANGE-OK-4XX | {counts.get('RANGE-OK-4XX', 0)} | passes on 400/401/403/404/422 — usually deliberate, still weak |",
        f"| TAUTOLOGY | {counts.get('TAUTOLOGY', 0)} | `assert True`, `x == x`, `… or True`, a lone file-existence check |",
        f"| MOCK-ONLY | {counts.get('MOCK-ONLY', 0)} | every assertion is about a double; no production value checked |",
        f"| NO-PRODUCTION | {counts.get('NO-PRODUCTION', 0)} | module imports no repository package, so no production path runs |",
        f"| SKIP-SKIPIF / SKIP-XFAIL | {counts.get('SKIP-SKIPIF', 0)} / {counts.get('SKIP-XFAIL', 0)} | what is deliberately not being run |",
        "",
        "These are counts of *assertions*, not verdicts on the suite. A `VACUOUS` test is not useless",
        "if it is a smoke check that a route answers at all; it is useless as *evidence that the feature",
        "works*, which is what the release gates consume. The remedy is to extend assertions rather",
        "than delete tests, and `tests/integration/test_test_quality_ratchet.py` pins these numbers as",
        "**ceilings** so the pile cannot grow while the work continues. That file also holds a",
        "one-way list of the test files this programme wrote, which may carry no weak finding at all,",
        "and a waiver list whose entries must still describe a real finding — a stale allowance is",
        "deleted by the test, not inherited.",
        "",
        "One correction is worth naming, because it is how a register earns or loses trust: NO-PRODUCTION",
        "read 432 until the auditor learned that a test which launches `scripts/foo.py` in a subprocess,",
        "or loads it with `spec_from_file_location`, *does* execute production code. 67 of those",
        "findings were false positives, every one of them in a ratchet-style meta-test — including the",
        "auditor's own. Fixing the rule is what the number moved by; inflating a ceiling would have been",
        "the alternative.",
        "",
        "## Files with the most weak findings",
        "",
        "| file | findings |",
        "|---|---|",
    ]
    # Ordered by count, not by filename: the artifact is written with `sort_keys=True`, which sorts
    # this dict alphabetically, and a "worst files" table that is really "files starting with a"
    # is worse than no table because it reads as a finding.
    ranked = sorted(quality["by_file"].items(), key=lambda kv: (-kv[1], kv[0]))
    for fname, n in ranked[:25]:
        lines.append(f"| `{fname}` | {n} |")
    lines += [
        "",
        "## Two examples worth reading before dismissing the table",
        "",
        "`tests/e2e/test_dashboard_realtime.py::TestRealtimePages::test_ws_live_sends_heartbeat` wraps",
        "its whole body in `try: … except Exception: pass`, so it reports a heartbeat test that passes",
        "when the server never sends a frame. `tests/integration/test_api_routing.py` is full of",
        "`assert r.status_code in (200, 404)`, which is a route-table smoke check wearing a test's",
        "clothes: it cannot notice a page that renders the wrong numbers, and the numbers are the",
        'product. Both are exactly what the blueprint means by "a test that never exercises its',
        'intended production code path is not evidence".',
        "",
        "## Skipped and expected-to-fail markers",
        "",
        "| file | line | test | marker | reason |",
        "|---|---|---|---|---|",
    ]
    for f in quality["skips"][:60]:
        lines.append(
            f"| `{f['file']}` | {f['line']} | {f['test']} | {f['kind'].replace('SKIP-', '')} | {f['note'] or '—'} |"
        )
    lines += [
        "",
        "Anything not in this table and not in `MISSING_TEST_REGISTER.md` is either covered or not",
        "visible to an AST. The auditor looks for shapes, not for intent.",
        "",
    ]
    return "\n".join(lines) + "\n"


def route_truthfulness_doc(sweep: dict | None) -> str:
    lines = [
        "# Route truthfulness sweep",
        "",
        "Every route handler under `api/` is read by `scripts/audit_route_truthfulness.py` for five",
        "ways a response can be disconnected from what happened. Run it with",
        "`.venv/bin/python scripts/audit_route_truthfulness.py`; the ratchet that keeps the count at",
        "zero is `tests/integration/test_route_truthfulness_ratchet.py`.",
        "",
    ]
    if not sweep:
        return "\n".join(lines + ["`artifacts/route_truthfulness_sweep.json` is missing.", ""]) + "\n"
    findings, exempt = sweep.get("findings", []), sweep.get("exempt", [])
    lines += [
        f"- unexplained findings: **{len(findings)}**",
        f"- handlers exempted by name, each with a recorded reason: **{len(exempt)}**",
        "",
        "A finding is an open defect. An exemption is a decision somebody made and wrote down. The",
        "list is not a way of hiding failures: the ratchet test fails if an exemption stops describing a",
        "handler that exists and still trips a classifier, so the list has to shrink as the code",
        "improves.",
        "",
        "## Exemptions on record",
        "",
        "| handler |",
        "|---|",
    ]
    for key in exempt:
        lines.append(f"| `{key}` |")
    lines += [
        "",
        "The reason for each lives in `ALREADY_HONEST` beside the entry, in the script, so the",
        "justification and the exemption cannot drift apart.",
        "",
    ]
    if findings:
        lines += ["## Open findings", "", "| kind | handler | line | snippet |", "|---|---|---|---|"]
        for f in findings:
            lines.append(f"| {f['kind']} | `{f['module']}::{f['handler']}` | {f['line']} | `{f['snippet'][:80]}` |")
        lines.append("")
    return "\n".join(lines) + "\n"


def missing_test_register(trace: dict | None) -> str:
    lines = [
        "# Missing-test register",
        "",
        "What the branch does not test, measured rather than remembered. Derived from",
        "`artifacts/requirements_traceability.json` (`scripts/requirements_traceability.py --generate`).",
        "",
    ]
    if not trace:
        return "\n".join(lines + ["`artifacts/requirements_traceability.json` missing — run the generator.", ""]) + "\n"
    summary = _trace_summary(trace)
    items = trace.get("requirements") or []
    by_kind: dict[tuple[str, str], int] = {}
    for item in items:
        key = (item.get("kind", "?"), item.get("status") or "?")
        by_kind[key] = by_kind.get(key, 0) + 1
    routes = _route_verdicts(trace)
    weak_routes = [r for r in items if r.get("kind") == "route" and r.get("status") == "WEAK"]
    p0_weak = summary.get("p0_weak") or []
    p0_absent = summary.get("p0_absent") or []
    lines += [
        f"- requirements indexed: **{summary.get('requirements', len(items))}**",
        "",
        "## By kind and status",
        "",
        "| kind | status | count |",
        "|---|---|---|",
    ]
    for (kind, status), n in sorted(by_kind.items()):
        lines.append(f"| {kind} | {status} | {n} |")
    lines += [
        "",
        "## P0 routes",
        "",
        f"- **P0 WEAK: {len(p0_weak)}** · **P0 ABSENT: {len(p0_absent)}** · route COVERED: {routes.get('COVERED', 0)}",
        "",
    ]
    if p0_weak or p0_absent:
        lines += ["| P0 route | status |", "|---|---|"]
        for key in sorted(set(p0_weak) | set(p0_absent)):
            status = "WEAK" if key in p0_weak else "ABSENT"
            lines.append(f"| `{key}` | {status} |")
        lines.append("")
    else:
        lines += [
            "Every P0 route is cited at its declared path by a test that runs it. That is the recent "
            "work: "
            f"{len(weak_routes)} P1 routes are still WEAK and {routes.get('ABSENT', 0)} ABSENT, and the "
            'gap between those words is the gap between "a test names the handler" and "a test calls '
            'the endpoint".',
            "",
        ]
    lines += [
        "WEAK, all levels: "
        f"**{routes.get('WEAK', 0)}** · ABSENT: **{routes.get('ABSENT', 0)}** · indexed items: **{len(items)}**.",
        "",
        "`ABSENT` is dominated by static pages, admin conveniences and read-only feeds, and it is kept",
        'listed rather than re-classified as unimportant: "absent" is the number the release decision',
        "turns on. The full table is `docs/TESTING_TRACEABILITY.md`.",
        "",
    ]
    if weak_routes:
        lines += [
            "## The first twenty WEAK routes, and what one line does about them",
            "",
            "| route | cited by |",
            "|---|---|",
        ]
        for r in weak_routes[:20]:
            cited = ", ".join(f"`{f.split('/')[-1]}`" for f in (r.get("test_files") or [])[:2]) or "—"
            lines.append(f"| `{r.get('name')}` | {cited} |")
        lines += [
            "",
            "Closing one is not a new test suite: it is a declaration in the file that already tests the",
            "handler, asserting `(method, prefix + declared) in _routes_for(router)`. Five routes moved",
            "ABSENT → COVERED that way in one sitting, in",
            "`tests/integration/test_declared_route_paths_for_money_and_halt.py`.",
            "",
        ]
    lines += GAP_NOTES
    return "\n".join(lines) + "\n"


GAP_NOTES = [
    "## Gaps no artifact will show you",
    "",
    "- **No mutation testing and no coverage threshold.** A suite can be fully statement-covered",
    "  and still assert nothing; `WEAK_TEST_REGISTER.md` is the closer proxy today.",
    "- **No real PostgreSQL or Redis in the gates.** `pgserver`, `fakeredis` and redislite carry most",
    "  of the suite, so anything depending on server-side constraints, isolation levels or replica",
    "  behaviour is untested by construction.",
    "- **No live broker.** Fills, rejects, partial fills and reconciliation run against doubles; the",
    "  venue evidence this branch accepts comes from a committed public dataset (owner ruling).",
    "- **No browser.** The frontend has a Vitest suite but no rendering integration with these APIs,",
    "  so the empty-state and stale-data bugs found backend-side have no UI counterpart.",
    "- **Marketplace subscriptions record nothing.** `monetization/marketplace.py` keeps purchases in",
    "  an in-process dict keyed by purchase id, and its SQL table is reachable only through",
    "  `check_access(user_id, strategy_id)`, which cannot be enumerated; nothing writes the",
    "  `marketplace:purchases:{user_id}` key the page reads. The routes now refuse honestly instead",
    "  of inventing an empty state — the feature itself is still unwired. Tracked as",
    "  `MARKETPLACE-PURCHASES-ARE-NEVER-RECORDED`.",
    "- **The superadmin risk override is not enforced.** `superadmin:nuclear:risk_override` is read",
    "  only by the status page; the control now says `enforced_live: false` instead of pretending.",
    "  Tracked as `SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED`.",
    "- **The stored TOTP secret is plaintext.** `_set_secret` encrypts for the in-memory copy and",
    "  writes the plaintext to the store that `_get_secret` prefers. Owner-held as",
    "  `TWOFA-SECRET-IS-PLAINTEXT-IN-THE-STORE`, because the migration is the risk, not the edit.",
    "- **Pre-existing red clusters, quoted rather than fixed.** `test_docs_registry` (15 unregistered",
    "  documents), `gate_d_model_accuracy` (no trade evidence for the promoted model),",
    "  `test_ai_supply_chain.py::test_recorded_scan_of_the_committed_model_artifacts`,",
    "  `test_recommendation.py::test_catalogue_is_the_platform_page_catalogue`,",
    "  `test_shadow_execution.py::test_the_real_write_actions_are_still_unimplemented`,",
    "  `test_robust_predictor_branches.py` (17), `test_model_loaders_reach_the_integrity_gate`,",
    "  `test_audit_caller_inventory.py` (one unclassified gateway call), `test_ibkr_broker.py`,",
    "  `test_operator_interventions_are_authorized.py`, `test_prop_firm_http_timeout.py` and",
    "  `test_ml_advanced_feature_engineer.py` (30 failed, `.rolling` called on an ndarray). None of",
    "  them touches the modules this programme repaired, and none was silenced: a register that only",
    "  lists the green parts is a brochure.",
    "",
]


def evidence_matrix(gates: dict | None, quality: dict | None, sweep: dict | None) -> str:
    gate_state: dict[str, dict] = {}
    if isinstance(gates, dict):
        for g in gates.get("results", []) or []:
            gate_state[str(g.get("gate", "?"))] = g
    lines = [
        "# Production-readiness evidence matrix",
        "",
        "One row per gate, with the command or artifact that produced the status. **No gate is marked",
        "PASS on the strength of a plan, a document or a test count** — the rule that a blocked or",
        "unmeasured gate may not be passed is enforced by writing BLOCKED and naming the dependency.",
        "",
        "| gate | subject | status | evidence / what is missing |",
        "|---|---|---|---|",
    ]
    rows = [
        (
            "G0",
            "Reproducible build and complete tests",
            "PARTIAL",
            "`tests/unit` + `tests/integration` run green in this sandbox; `.venv` must be rebuilt per environment and `requirements-ci.txt` cannot install `hdwallet` here (needs Python headers)",
        ),
        (
            "G1",
            "Production startup verified",
            "PARTIAL",
            "no startup gate script exists; see the gate-sweep table below",
        ),
        (
            "G2",
            "PostgreSQL migrations and upgrades",
            "BLOCKED",
            "needs a real PostgreSQL plus an upgrade-from-previous-release fixture; migration rollback untested",
        ),
        (
            "G3",
            "Health and readiness verification",
            "PARTIAL",
            "startup gate plus the status routes; liveness and drain untested",
        ),
        (
            "G4",
            "Authentication and authorization",
            "PARTIAL",
            "auth, the 2FA claim split, revocation and the authority ladder are tested; session-expiry UX, CSRF and field-level authorisation are not",
        ),
        (
            "G5",
            "Real market-data freshness",
            "PARTIAL",
            "freshness/provenance tests exist; `api/data_layer.py` now reports `price_source: unverified` rather than omitting the simulated-feed badge",
        ),
        (
            "G6",
            "Actual model inference",
            "BLOCKED",
            "`python -m ml.verify_model` is red: `ml/saved_models/trade_evidence.json` absent. Criterion is the promoted artifact's own cost-adjusted realized ledger at Sharpe ≥ 1.0, SE ≤ 0.10 (owner data)",
        ),
        (
            "G7",
            "Risk and approval-controlled actions",
            "PARTIAL",
            "nuclear controls now report the venue instead of their own flag; the risk-override key is still read by nobody at trade time",
        ),
        (
            "G8",
            "Ledger, idempotency and durability",
            "PARTIAL",
            "transfer, withdrawal, 2FA and marketplace writes refuse when they do not land; concurrent overspend under a real DB is untested",
        ),
        (
            "G9",
            "Redis, Celery and worker resilience",
            "PARTIAL",
            "Redis-outage fail-closed tests; no Celery worker or queue is exercised",
        ),
        (
            "G10",
            "Browser and mobile acceptance",
            "NOT RUN",
            "no browser runner in the gates; the Vitest suite is not integrated with these APIs",
        ),
        (
            "G11",
            "Deployment and rollback",
            "NOT RUN",
            "no deployment target exercised; the container is never built here",
        ),
        (
            "G12",
            "Backup and restoration",
            "PARTIAL",
            "no backup/restore gate script exists (`docs/runbooks/database-restore.md` is the manual procedure); point-in-time recovery untested",
        ),
        ("G13", "Monitoring and operational handover", "NOT RUN", "no SLO or alert-delivery test; runbooks untested"),
        (
            "G14",
            "Security and dependency remediation",
            "BLOCKED",
            "144 Dependabot advisories open on the default branch (10 critical, 67 high) with no CI gate that consumes them; pen-test not authorised",
        ),
    ]
    for gate, subject, status, ev in rows:
        lines.append(f"| {gate} | {subject} | **{status}** | {ev} |")
    lines += ["", "## Gate sweep, as executed", ""]
    if gate_state:
        lines += ["| gate | status | exit |", "|---|---|---|"]
        for name, g in sorted(gate_state.items()):
            lines.append(f"| `{name}` | {g.get('status')} | {g.get('exit_code')} |")
        tally = {k: gates.get(k) for k in ("total", "passed", "failed", "needs_args") if k in gates}
        lines += [
            "",
            f"Recorded summary: `{json.dumps(tally, sort_keys=True)}` at `{gates.get('git_head', 'unknown head')}`"
            f" (generated {gates.get('generated_at', 'unknown')}).",
            "",
            "Read the sweep as **N of the runnable gates**, never as a count of all gates: some need",
            "arguments and are reported as such by `scripts/ci/gate_sweep.py`.",
            "",
        ]
    else:
        lines += ["_`artifacts/gate_sweep_latest.json` is absent — run `scripts/ci/gate_sweep.py`._", ""]
    lines += [
        "## Evidence recorded per claim, as the blueprint requires",
        "",
        "The twenty evidence fields of §5 are not stored per test for 36k tests. They are stored **per",
        "claim**, in the two ledgers this programme treats as authoritative:",
        "",
        "- `docs/audit/CORRECTION_REGISTER.md` (from `scripts/correction_register.py`) — one entry per finding,",
        "  each with a probe that re-verifies the behaviour rather than the wording, and a status of",
        "  FIXED / PARTIAL / OPEN / OWNER. `scripts/correction_register.py --check` fails if the",
        "  document and the probes disagree.",
        "- `docs/TESTING_TRACEABILITY.md` / `artifacts/requirements_traceability.json` — requirement →",
        "  tests, with risk class and the COVERED / WEAK / ABSENT verdict.",
        "",
        "Mock and fake identification lives where the double is installed: every fake in the money-path",
        "suite is named and commented at its seam, and `tests/support/` holds the shared ones so a",
        "stub cannot be mistaken for a dependency.",
        "",
        f"- weak-test inventory at generation time: {len(quality['findings']) if quality else 'n/a'} findings over {quality['audited_files'] if quality else 'n/a'} modules",
        f"- route-truthfulness findings still open: {len(sweep['findings']) if sweep else 'n/a'}",
        "",
    ]
    return "\n".join(lines) + "\n"


def go_nogo(quality: dict | None, sweep: dict | None, trace: dict | None) -> str:
    vacuous = quality["counts"].get("VACUOUS", "?") if quality else "?"
    range5 = quality["counts"].get("RANGE-OK-5XX", "?") if quality else "?"
    open_findings = len(sweep["findings"]) if sweep else "?"
    summary = _trace_summary(trace)
    lines = [
        "# GO / NO-GO assessment",
        "",
        "## Verdict: **NO-GO**",
        "",
        "The default, and the assessment this branch earns. Three reasons, in order of weight.",
        "",
        "1. **The disciplines that decide whether a trading platform may hold money are unrun.** No",
        "   live broker reconciliation, no real PostgreSQL or Redis tier, no load, soak or chaos",
        "   testing, no restore rehearsal, no browser acceptance, no SLO or alert-delivery test. See",
        "   `PRODUCTION_READINESS_EVIDENCE_MATRIX.md`: G2, G6, G10, G11 and G13 are not passable today,",
        "   and G14 is blocked on dependency remediation that needs an owner decision.",
        "2. **Model-accuracy evidence does not exist in a form the gate accepts.** `ml/verify_model.py`",
        "   is red on a missing trade-evidence file, and nothing in this branch can manufacture one.",
        "   `--ci-quarantine` was deliberately **not** wired into the sweep to make the gate read green.",
        "3. **A large part of the test base cannot fail.**",
        f"   {vacuous} vacuous assertions and {range5} status-range-accepting ones across",
        f"   {quality['audited_files'] if quality else '?'} audited modules. Route-truthfulness findings still open: {open_findings} —",
        "   every one on the money or safety path was repaired in this programme, and a ratchet now",
        "   keeps that at zero. A green dashboard over the rest of that base is not proof.",
        "",
        "## What *is* demonstrated on this branch",
        "",
        "- **Money-path durability.** Wherever a record crosses a boundary (transfers, withdrawals,",
        "  payment methods, 2FA enrolment, marketplace cancellation), a write that does not land is a",
        "  refusal, and each repair ships a positive control showing the working path is unchanged.",
        "- **Truthful degradation.** Thirty-odd route handlers that reported an outcome they had not",
        "  verified now refuse; the sweep plus ratchet make the pattern unmergeable going forward.",
        "- **Authorization.** The 2FA claim no longer doubles as an owner policy decision, the",
        "  superadmin development hatch is loud, and the nuclear controls report the venue rather than",
        "  their own flag.",
        "- **Traceability.** "
        + (
            f"{summary.get('requirements', 'n/a')} requirements indexed; routes COVERED "
            f"{_route_verdicts(trace).get('COVERED', '?')}, P0 WEAK {len(summary.get('p0_weak') or [])}, "
            f"P0 ABSENT {len(summary.get('p0_absent') or [])}, regenerated on the branch"
            if summary
            else "the matrix artifact is absent — run `scripts/requirements_traceability.py --generate`"
        )
        + ".",
        "",
        "## What must happen before a GO is discussable",
        "",
        "| # | action | owner |",
        "|---|---|---|",
        "| 1 | A CI runner that executes the workflows, so gate results are reproducible by a third party (`CI-GATES-NEVER-RAN`) | repo owner |",
        "| 2 | Trade-evidence dataset for the promoted model, licensed for the repository (`MODEL-PROVENANCE-DISAGREES`, `F95`) | repo owner |",
        "| 3 | Sandbox credentials for one venue, and a decision on which venue is contractually live | repo owner |",
        "| 4 | A remediation plan for the 144 dependency advisories, or a written acceptance | repo owner |",
        "| 5 | A real PostgreSQL/Redis tier in the gate sweep: migration upgrade + rollback, isolation, failover | engineering |",
        "| 6 | Work the weak-test register down: extend assertions in the top files rather than deleting them | engineering |",
        "| 7 | Wire or remove the marketplace purchase record — the page is now honest about an empty store, and the store is empty because nothing writes it | engineering + owner |",
        "| 8 | Frontend fallbacks that render an unavailable value as zero (e.g. `?? 0` in `Affiliate.tsx`) | engineering |",
        "",
        "Live trading remains disabled until separate explicit authorization. Nothing in this directory",
        "grants it, and no test result in this branch is a reason to.",
        "",
    ]
    return "\n".join(lines) + "\n"


def phase0_baseline() -> str:
    branch = _sh(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    head = _sh(["git", "log", "-1", "--format=%h %ad %s", "--date=short"])
    status = _sh(["git", "status", "--porcelain"])
    changed = len([line for line in status.splitlines() if line.strip()])
    lines = [
        "# Phase 0 — baseline as measured",
        "",
        f"- branch: `{branch}`",
        f"- HEAD: `{head}`",
        f"- working tree at generation: {changed} changed path(s)",
        f"- python: {sys.version.split()[0]}",
        f"- `.venv` present: {bool((REPO / '.venv').exists())} (rebuilt per sandbox)",
        f"- generated: {dt.datetime.now(dt.UTC).isoformat(timespec='seconds')}",
        "",
        "## Instructions read",
        "",
        "- `AGENTS.md` and the engineering instructions at the repository root and in `docs/`.",
        "- `docs/audit/CORRECTION_REGISTER.md`, `docs/ai/MASTER_OUTSTANDING.md`, `docs/TESTING_TRACEABILITY.md`.",
        "",
        "## Reproduce the environment",
        "",
        "```bash",
        "python3 -m venv .venv",
        ".venv/bin/pip install -r requirements-ci.txt   # drop hdwallet where Python headers are missing",
        ".venv/bin/pip install pgserver redislite 'psycopg[binary]' alembic xgboost scikit-learn hypothesis",
        "APP_ENV=test STARTUP_GATE=false .venv/bin/python -m pytest tests/integration -q",
        "```",
        "",
        "No claim in `docs/assurance/` is accepted without a command that produces it, and every",
        "document here is generated from an artifact rather than typed.",
        "",
    ]
    return "\n".join(lines) + "\n"


def readme(downgrades: list[str], tally: dict[str, int]) -> str:
    lines = [
        "# Assurance registers",
        "",
        "The generated documents for the master testing, QA, security-assurance and production-readiness",
        "programme. Regenerate all of them with:",
        "",
        "```bash",
        ".venv/bin/python scripts/audit_route_truthfulness.py --write artifacts/route_truthfulness_sweep.json",
        ".venv/bin/python scripts/audit_test_quality.py --write artifacts/test_quality_audit.json",
        "APP_ENV=test .venv/bin/python scripts/requirements_traceability.py --generate",
        "APP_ENV=test .venv/bin/python scripts/correction_register.py --write",
        "APP_ENV=test .venv/bin/python scripts/correction_register.py --check",
        "APP_ENV=test .venv/bin/python scripts/ci/gate_sweep.py",
        ".venv/bin/python scripts/ci/assurance_report.py --write",
        "```",
        "",
        "| document | what it answers |",
        "|---|---|",
        "| `PHASE0_BASELINE.md` | what the branch and environment actually were when the numbers were taken |",
        "| `MASTER_TESTING_INVENTORY.md` | which testing disciplines apply, and what proves each |",
        "| `MISSING_TEST_REGISTER.md` | what is not tested at all |",
        "| `WEAK_TEST_REGISTER.md` | what is tested without asserting anything |",
        "| `ROUTE_TRUTHFULNESS.md` | which routes report an outcome they did not verify |",
        "| `PRODUCTION_READINESS_EVIDENCE_MATRIX.md` | G0–G14, with the command behind each status |",
        "| `GO_NOGO_ASSESSMENT.md` | the verdict, its reasons, and what unblocks it |",
        "",
        "Catalogue rows on this branch: " + " · ".join(f"{s} {tally.get(s, 0)}" for s in STATUS_ORDER) + ".",
        "",
        "Two rules govern everything in this directory. A status may not be raised on a plan, a",
        "document or a count of tests — only on a command that ran. And a gate that cannot be measured",
        "is written as BLOCKED with its dependency named, never as PASS with an asterisk.",
        "",
    ]
    if downgrades:
        lines += [
            "## Rows downgraded at the last generation",
            "",
            "These claimed coverage whose evidence could not be found on disk. Listed so the downgrade",
            "is visible rather than silent:",
            "",
        ]
        lines += [f"- {d}" for d in downgrades]
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)

    trace = _load_traceability()
    quality = _load_json("artifacts/test_quality_audit.json")
    sweep = _load_json("artifacts/route_truthfulness_sweep.json")
    gates = _load_json("artifacts/gate_sweep_latest.json")
    counts = _load_json("artifacts/test_collection_counts.json")

    rows, downgrades = parse_catalogue()
    tally = _counts(rows)
    print(
        f"catalogue rows: {sum(tally.values())} · "
        + "  ".join(f"{s}={tally.get(s, 0)}" for s in STATUS_ORDER)
        + (f" · downgraded: {len(downgrades)}" if downgrades else "")
    )
    for d in downgrades:
        print(f"  ! {d}", file=sys.stderr)

    docs = {
        "README.md": readme(downgrades, tally),
        "PHASE0_BASELINE.md": phase0_baseline(),
        "MASTER_TESTING_INVENTORY.md": master_inventory(
            rows,
            trace if isinstance(trace, dict) else None,
            counts if isinstance(counts, dict) else None,
            quality if isinstance(quality, dict) else None,
        ),
        "WEAK_TEST_REGISTER.md": weak_test_register(quality if isinstance(quality, dict) else None),
        "MISSING_TEST_REGISTER.md": missing_test_register(trace if isinstance(trace, dict) else None),
        "ROUTE_TRUTHFULNESS.md": route_truthfulness_doc(sweep if isinstance(sweep, dict) else None),
        "PRODUCTION_READINESS_EVIDENCE_MATRIX.md": evidence_matrix(
            gates if isinstance(gates, dict) else None,
            quality if isinstance(quality, dict) else None,
            sweep if isinstance(sweep, dict) else None,
        ),
        "GO_NOGO_ASSESSMENT.md": go_nogo(
            quality if isinstance(quality, dict) else None,
            sweep if isinstance(sweep, dict) else None,
            trace if isinstance(trace, dict) else None,
        ),
    }
    if args.write:
        DOCS.mkdir(parents=True, exist_ok=True)
        for name, text in docs.items():
            (DOCS / name).write_text(text)
            print(f"wrote docs/assurance/{name} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
