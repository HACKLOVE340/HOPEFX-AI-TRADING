# Production release gates

**Status date:** 2026-11-02
**Current decision:** **NO-GO**. Evidence below is local validation only. No claim may be inferred from docs, mocks, static inspection, or a local analogue. Every P0 gate needs appropriate runtime evidence; live trading stays disabled.

| Gate | Acceptance evidence | Status | Current evidence / remaining dependency |
|---|---|---|---|
| G0. Reproducible source/build | Clean install; supported backend/frontend build/type checks; complete relevant suite summaries. | **PARTIAL** | Frontend install/build pass and Vitest passes 257 files / 3,507 tests. Focused Python operator-path suite passes 70 tests. Full backend `pytest -q` has no complete current summary. Local Python 3.11 differs from Docker's 3.12. |
| G1. Supported startup path | Identify deployed image, exact command/manifest and fail-closed startup; prove health route table. | **PARTIAL** | Root Dockerfile path is traced. `python app.py` started locally with isolated test env; preflight/container/staging path not run. |
| G2. Clean schema and upgrade | Empty PostgreSQL migration and previous-release upgrade; verify constraints/indexes and compatibility. | **BLOCKED** | No PostgreSQL, Docker or Compose runtime. |
| G3. Truthful health/readiness | Live/startup/readiness against PostgreSQL, Redis, provider and required workers; dependency loss is non-ready; recovery is observable. | **PARTIAL — local only** | Real local app gave `/api/health/live` 200 and `/api/health/ready` 503 with DB, pool and model failures; `/health/ready` also 503. Unknown critical checks now fail readiness; missing/stale/undated check has unit regression coverage. No real provider/DB/Redis recovery drill. |
| G4. Operator identity and protected dashboard | Login, refresh/expiry/revocation, anonymous denial, role/tenant isolation, protected UI and authorized WebSocket; secret/config handling verified. | **PARTIAL — local API only** | Auth integration tests pass in isolated SQLite. No PostgreSQL persistence, browser session, WebSocket or staging secret handling. |
| G5. Market data freshness | Provider/source identity and timestamps; live/delayed/stale/unavailable distinct; stale or missing input prevents actionable signal. | **PARTIAL — no provider** | Local readiness tests cover stale and missing timestamps; actual local app reported feed not initialized. No authorized data-provider runtime or connected UI. |
| G6. Signal/model status | Active provenance/version, loaded model, actual inference and error/abstention visible; missing/stale inputs do not appear healthy/actionable. | **PARTIAL — inference open** | Health previously treated an existing artifact as healthy. It now requires a loaded predictor and returns degraded when the artifact is merely present; local probe correctly returned `ml_model=degraded`. The health probe explicitly does not exercise inference. |
| G7. Risk/approval-controlled paper action | Reject unauthorized, unapproved, over-limit and stale-input actions before routing; live path remains disabled. | **PARTIAL — local contracts only** | Focused groups pass 166 paper/action safety tests and 163 OMS/TradeExecutor authorization/approval-exception and live-gate tests; brokerless lifecycle also passes. No protected API approval action against PostgreSQL or external-route rejection drill. |
| G8. Idempotency and durable ledger | Duplicate key produces one action; order/fill/balance/position/audit are atomic and history remains consistent after restart. | **OPEN** | PostgreSQL unavailable; no approved action or restart attempted. |
| G9. Worker/job resilience | Redis/worker loss, duplicate delivery, retries, restart and recovery are safe and observable. | **BLOCKED** | Redis and workers unavailable. |
| G10. Frontend/mobile states | Browser/mobile journey for login, loading, stale/unavailable/denied and recovery/reconnect states, including small viewports. | **OPEN** | Frontend build/tests pass only; no browser/API/mobile acceptance. |
| G11. Deployment/rollback | Owner-approved staging deployment of exact candidate; no secrets in image/logs; health verified; rollback and data compatibility checked. | **OPEN** | No staging deployment authorized/performed. |
| G12. Backup/restore | Restore disposable backup and verify users, paper ledger, idempotency and audit integrity; record RPO/RTO. | **OPEN** | No backup or restore drill. |
| G13. Monitoring/operational handoff | Alerts for stale data, readiness, provider/model errors, queue lag and rejected actions; owner/runbooks defined and alerts exercised. | **OPEN** | No monitoring/runtime drill. |
| G14. Security/dependency triage | Review npm findings and backend security/release configuration; document remediations and residual exposure. | **OPEN** | npm reported 20 audit findings (2 low, 18 moderate); triage not completed. |

## Release rule

Release is **NO-GO** until G0–G14 have appropriate evidence and every P0 blocker in `blocker-ledger.md` is closed. Infrastructure-only gates remain blocked/owner action required, not fabricated as complete. Keep live execution disabled. No PR, merge to `main`, staging deployment or billed workflow is part of this work.
