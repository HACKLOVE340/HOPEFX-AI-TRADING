# Runtime validation record

**Date:** 2026-11-02
**Branch / base commit:** `arena/eeb9ce1b-hopefx-ai-trading` / `6dd78e2ecbc54089d578f65e97353e0c10a51da5`
**Validated code commits:** `75abbc6` (`Fail closed on unverified model and health state`) and `c9fb8ea` (`Make health readiness fail closed for unknown freshness`). This validation documentation remains in the worktree. This is not a deployed build or release approval.
**Safety:** live trading remained disabled; no real broker order, staging deployment, billed workflow, PR or merge was initiated. Repository `.env` values were not inspected. The local app startup did initiate unauthenticated Yahoo/yfinance lookup attempts (recorded in the startup log) and returned no bars; whether any request reached the provider is unproven. Provider fetching was not repeated after discovery.

## Current validation evidence

| Check | Result | Exact evidence and limits |
|---|---|---|
| Environment | Python 3.11.2; Node v22.22.3; npm 10.9.8. PostgreSQL/`psql`, Redis, Docker and Podman are unavailable. | `artifacts/reports/production-baseline.txt`; installation details in `runtime-environment-install.log`. Python 3.11 differs from the Dockerfile's Python 3.12 runtime. The disposable Python env omitted the `hdwallet` line per its native-extension compatibility constraint; this dependency was not independently tested. |
| Frontend install | `cd frontend && npm ci --legacy-peer-deps` succeeded (757 packages); npm reported 20 audit findings (2 low, 18 moderate). | `artifacts/reports/frontend-install-current.log`. Audit findings have not been triaged. |
| Frontend build | `cd frontend && npm run build` passed, including `tsc --noEmit`, Vite production bundle and PWA generation. | `artifacts/reports/frontend-build-current.log`. Non-fatal warnings: `app-superadmin` chunk 1,346.94 kB, ineffective `handRuntime.ts` dynamic import, and Vite `__dirname` warning. No browser deployment was tested. |
| Frontend tests | `cd frontend && npm test -- --reporter=dot` passed **257 files / 3,507 tests** in 356.83s. | `artifacts/reports/frontend-test-current.log`. Test warnings include jsdom canvas limitations and Three.js deprecation; this is not browser/API acceptance. |
| Focused Python regression and operator-path suite | **70 passed**: API health migration driver resolution, API health readiness fail-closed behavior, health-check freshness/readiness, auth route flow and brokerless paper lifecycle. | `artifacts/reports/runtime-auth-readiness-paper.log`; command: `/tmp/hfx-runtime/bin/python -m pytest -q tests/unit/test_api_health_db_driver_resolution.py tests/unit/test_api_health_readiness_fail_closed.py tests/unit/test_health_check_service_readiness.py tests/integration/test_auth_flow.py tests/integration/test_paper_user_lifecycle_contract.py`. Local SQLite and brokerless tests only. |
| Isolated readiness regression baseline | **13 passed** before the API health fixes. | `artifacts/reports/baseline-readiness.log`; command: `/tmp/hfx-runtime/bin/python -m pytest -q tests/unit/test_health_check_service_readiness.py`. |
| Isolated auth/paper baseline | **44 passed** before the API health fixes. | `artifacts/reports/baseline-auth-paper.log`; command: `/tmp/hfx-runtime/bin/python -m pytest -q tests/integration/test_auth_flow.py tests/integration/test_paper_user_lifecycle_contract.py`. |
| Full backend suite | Not run to completion in this validation; no complete `pytest -q` summary is available. Earlier notes record a timeout, but the historical log they reference is absent from the current report inventory and is not treated as current evidence. | Current bounded groups are useful evidence only; they do not establish a complete backend-suite pass. |
| Local API startup and readiness | Ran `python app.py` as a subprocess with an isolated test-only environment, loopback bind, paper broker mode, live gate false, and PostgreSQL/Redis deliberately pointed at `127.0.0.1:1`. `/api/health/live` returned 200 with `trading_mode=paper`; `/api/health/ready` returned 503 with `database`, `ml_model` and `db_pool` in `failed_critical`; `/health/ready` also returned 503. Redis was reported down, not healthy. `db_migrations` reported a psycopg2 connection refusal, not a false migration success. | Structured responses and probe setup: `artifacts/reports/local-startup-current.log`. This deliberately degraded local probe verifies truthful refusal behavior only; it is not PostgreSQL, Redis, provider, broker, worker or staging proof. The temporary app was terminated after the probes. |
| Model readiness | The artifact existed, but no active predictor was loaded in the local process. The health endpoint now reports this as critical `degraded`, not healthy from file presence. A loaded predictor state can report healthy, but the health response explicitly says it does not exercise inference. | Probe response in `local-startup-current.log`; seven fail-closed/model-status cases in the focused test log. Valid prediction, model identity in staging, staleness and abstention remain unverified. |
| Migration probe driver | The migration health helper now converts implicit/async PostgreSQL DSNs to the installed `psycopg2` driver. Six transformations are covered. Against the unavailable local DB, it reports connection refused. | `api/health.py`, `tests/unit/test_api_health_db_driver_resolution.py`, `artifacts/reports/local-startup-current.log`. No migration was executed. |
| Dependency-free health/readiness behavior | `api.health.readiness` now requires every critical component to be exactly `healthy`; `unknown` is non-ready. `health_check_service` regressions cover degraded/missing critical checks and unknown freshness for untimestamped ticks. | `tests/unit/test_api_health_readiness_fail_closed.py`, `tests/unit/test_health_check_service_readiness.py`, and `runtime-auth-readiness-paper.log`. A real local `/health/ready` dependency-loss response was 503; provider stale-feed runtime was not available. |
| Authentication and paper lifecycle | SQLite auth-route tests plus a brokerless paper account lifecycle pass; no order was submitted to a real broker. | `runtime-auth-readiness-paper.log`; these tests do not prove PostgreSQL durability, browser session or protected order approval. |
| PostgreSQL migrations / durable restart | Not run. | PostgreSQL and Docker are unavailable. No clean install, upgrade, transactional paper order or restart/recovery proof. |
| Redis / Celery / workers | Not run. | No Redis server or worker/beat process. The local app was configured to an intentionally closed loopback port; queue persistence/recovery is unknown. |
| Provider / browser / staging / rollback / backup | No authorized provider validation, browser test, deployment, rollback or restore was run. | The isolated app was passed no provider credentials. Its startup scheduler initiated Yahoo/yfinance lookup attempts for XAU_USD; the process log records no bars fetched, and it is unknown whether a request reached the provider. This was not successful provider validation and was not repeated. See `provider_activity` in `local-startup-current.log`. |

## Local startup probe details

The startup probe used only an explicit test environment passed to a temporary child process (it did not source `.env`): `APP_ENV=test`, `BROKER_TYPE=paper`, `TRADING_MODE=paper`, `FEATURE_LIVE_TRADING=false`, `API_HOST=127.0.0.1`, `API_PORT=18765`, and DB/Redis endpoints at loopback port 1. It invoked `python app.py` directly; it did **not** run `scripts/preflight.sh` or a container. The process was terminated after collecting liveness, readiness, and component responses.

The final result is deliberately **not ready**. In particular, the app's liveness being 200 proves only that the local process answered; it is not a production-readiness claim. The `/api/health/components` report endpoint itself returned HTTP 200 while its body reported `overall=degraded`; operators and probes must use the dedicated readiness endpoint for traffic gating. The startup scheduler also initiated public Yahoo/yfinance lookup attempts for XAU_USD intervals; it logged no bars fetched. Whether those requests reached Yahoo is unknown, so this is not provider evidence. No provider fetch was repeated after discovery.

## Environment safety

- A repository `.env` file exists, but its contents were not displayed, copied or recorded.
- No production credentials, provider credentials, broker credentials or actual secrets were passed to the child process; the JWT value was a disposable test-only value.
- Database and Redis endpoints were intentionally unreachable; no database writes or Redis jobs were possible.
- `BROKER_TYPE=paper` and `FEATURE_LIVE_TRADING=false`; no broker order was sent. The app startup scheduler did initiate public Yahoo/yfinance lookup attempts (no bars returned); external receipt is unconfirmed, and no provider access was repeated.
- No hosted workflow was triggered and no staging/production deployment was performed.

## Required next validation

1. In owner-approved disposable infrastructure, run the root Dockerfile/compose path with PostgreSQL and Redis, migrations and required workers; preserve image digest and effective command.
2. Verify full suite completion and rerun exact staging health/readiness under startup, dependency loss, stale provider data and recovery.
3. With an authorized non-broker market-data sandbox, verify provider identity/timestamps/freshness and signal abstention; prove active model identity and actual inference through API/UI.
4. Exercise authenticated human-approved paper action, rejection-before-route, idempotent replay, durable balance/position/audit/history and restart recovery; prove no external broker route.
5. Run browser/mobile acceptance, backup/restore, monitoring/alert and rollback drills before any release claim.

See `blocker-ledger.md` for evidence-ranked closure criteria and `release-gates.md` for the current NO-GO decision.
