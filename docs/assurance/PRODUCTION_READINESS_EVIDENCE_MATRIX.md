# Production-readiness evidence matrix

One row per gate, with the command or artifact that produced the status. **No gate is marked
PASS on the strength of a plan, a document or a test count** — the rule that a blocked or
unmeasured gate may not be passed is enforced by writing BLOCKED and naming the dependency.

| gate | subject | status | evidence / what is missing |
|---|---|---|---|
| G0 | Reproducible build and complete tests | **PARTIAL** | `tests/unit` + `tests/integration` run green in this sandbox; `.venv` must be rebuilt per environment and `requirements-ci.txt` cannot install `hdwallet` here (needs Python headers) |
| G1 | Production startup verified | **PARTIAL** | the startup gate in `core/middleware.py` (`_STARTUP_GATE_ALWAYS_ALLOW`), pinned by `tests/unit/test_the_startup_gate_serves_both_forms_of_a_namespace.py`; no gate script under `scripts/ci/` boots a production startup (the one this row cited never existed); see the gate-sweep table below |
| G2 | PostgreSQL migrations and upgrades | **BLOCKED** | needs a real PostgreSQL plus an upgrade-from-previous-release fixture; migration rollback untested |
| G3 | Health and readiness verification | **PARTIAL** | startup gate plus the status routes; liveness and drain untested |
| G4 | Authentication and authorization | **PARTIAL** | auth, the 2FA claim split, revocation and the authority ladder are tested; session-expiry UX, CSRF and field-level authorisation are not |
| G5 | Real market-data freshness | **PARTIAL** | freshness/provenance tests exist; `api/data_layer.py` now reports `price_source: unverified` rather than omitting the simulated-feed badge |
| G6 | Actual model inference | **BLOCKED** | `python -m ml.verify_model` is red: `ml/saved_models/trade_evidence.json` absent. Criterion is the promoted artifact's own cost-adjusted realized ledger at Sharpe ≥ 1.0, SE ≤ 0.10 (owner data) |
| G7 | Risk and approval-controlled actions | **PARTIAL** | nuclear controls now report the venue instead of their own flag; the risk-override key is still read by nobody at trade time |
| G8 | Ledger, idempotency and durability | **PARTIAL** | transfer, withdrawal, 2FA and marketplace writes refuse when they do not land; concurrent overspend under a real DB is untested |
| G9 | Redis, Celery and worker resilience | **PARTIAL** | Redis-outage fail-closed tests; no Celery worker or queue is exercised |
| G10 | Browser and mobile acceptance | **NOT RUN** | no browser runner in the gates; the Vitest suite is not integrated with these APIs |
| G11 | Deployment and rollback | **NOT RUN** | no deployment target exercised; the container is never built here |
| G12 | Backup and restoration | **PARTIAL** | `database/backup.py`, exercised by `tests/unit/test_real_backup_restore_cycle.py`; there is no backup gate under `scripts/ci/` (the one this row cited never existed); point-in-time recovery untested |
| G13 | Monitoring and operational handover | **NOT RUN** | no SLO or alert-delivery test; runbooks untested |
| G14 | Security and dependency remediation | **BLOCKED** | 165 Dependabot alerts open on the default branch (11 critical, 74 high; 2026-11-30), of which 66 critical/high are stale against pins `main` already fixed and 6 are chromadb/ecdsa with no upstream fix (`docs/audit/evidence/dependency-triage-2026-11-30.md`); no CI gate consumes the alert list; pen-test not authorised |

## Gate sweep, as executed

| gate | status | exit |
|---|---|---|
| `gate_a_auth_coverage` | passed | 0 |
| `gate_b_env_consistency` | passed | 0 |
| `gate_background_task_handles` | passed | 0 |
| `gate_broken_imports` | passed | 0 |
| `gate_c_docker_compose` | passed | 0 |
| `gate_candidate_model` | needs_args | 2 |
| `gate_capability_execution_boundary` | passed | 0 |
| `gate_chroma_embedded_only` | passed | 0 |
| `gate_d_model_accuracy` | failed | 1 |
| `gate_dependency_audit_report` | needs_args | 2 |
| `gate_e_dead_files` | passed | 0 |
| `gate_f_doc_consistency` | passed | 0 |
| `gate_frontend_artifact` | passed | 0 |
| `gate_frontend_initial_payload` | passed | 0 |
| `gate_g_import_discipline` | passed | 0 |
| `gate_h_wordmap_schema` | passed | 0 |
| `gate_i_migration_chain` | passed | 0 |
| `gate_j_circular_imports` | passed | 0 |
| `gate_k_requirements_consistency` | passed | 0 |
| `gate_l_safety_invariants` | passed | 0 |
| `gate_m_ml_edge` | passed | 0 |
| `gate_package_ownership` | passed | 0 |
| `gate_requirements_traceability` | passed | 0 |

Recorded summary: `{"failed": ["gate_d_model_accuracy"], "needs_args": ["gate_candidate_model", "gate_dependency_audit_report"], "passed": 20, "total": 23}` at `e22b3c0c5cec885f3568a740a62a2c148bf54b86` (generated 2026-11-19T13:03:16.257984+00:00).

Read the sweep as **N of the runnable gates**, never as a count of all gates: some need
arguments and are reported as such by `scripts/ci/gate_sweep.py`.

## Evidence recorded per claim, as the blueprint requires

The twenty evidence fields of §5 are not stored per test for 36k tests. They are stored **per
claim**, in the two ledgers this programme treats as authoritative:

- `docs/audit/CORRECTION_REGISTER.md` (generated by `scripts/correction_register.py`; there is no
  JSON export of it under `artifacts/`) — one entry per finding,
  each with a probe that re-verifies the behaviour rather than the wording, and a status of
  FIXED / PARTIAL / OPEN / OWNER. `scripts/correction_register.py --check` fails if the
  document and the probes disagree.
- `docs/TESTING_TRACEABILITY.md` / `artifacts/requirements_traceability.json` — requirement →
  tests, with risk class and the COVERED / WEAK / ABSENT verdict.

Mock and fake identification lives where the double is installed: every fake in the money-path
suite is named and commented at its seam, and `tests/support/` holds the shared ones so a
stub cannot be mistaken for a dependency.

- weak-test inventory at generation time: 1525 findings over 1813 modules
- route-truthfulness findings still open: 0
