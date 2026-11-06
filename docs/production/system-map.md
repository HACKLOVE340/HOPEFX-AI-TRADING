# Production system map

**Inventory date:** 2026-11-02
**Branch / base commit:** `arena/eeb9ce1b-hopefx-ai-trading` / `6dd78e2ecbc54089d578f65e97353e0c10a51da5`
**Status:** source/infrastructure inventory plus one isolated local startup probe; validated code fixes `75abbc6` and `c9fb8ea`. No production or staging integration is implied.

## Entrypoints and deployment shapes

| Surface | Entrypoint / manifest | Current role and evidence |
|---|---|---|
| Root API application | Root `Dockerfile` uses `scripts/preflight.sh && python app.py`; root `docker-compose.yml` app inherits image command. `app.py` defines the root FastAPI app and lifespan. | Canonical repository image path. `python app.py` was started locally with a sanitized test-only env; `/api/health/live` returned 200 and dependency-unavailable readiness returned 503. Preflight and container startup were not run because Python 3.12+, Docker and Compose are unavailable. |
| Secondary API factory | `api/server.py` (`create_api_app`, `start_api_server`) | Separate app factory with independent lifespan/health/router wiring. No production reference found outside itself in inspected source; staging command remains unconfirmed. |
| Health/readiness | `api/health.py` mounted through `core/router_registry.py`; `health_check_service.py` mounted from `app.py` at `/health/*`; other health helpers exist. | Multiple overlapping probes exist. Local runtime returned 503 from `/api/health/ready` and `/health/ready` with DB/pool/model issues. The API health probe now treats all critical non-`healthy` statuses, including `unknown`, as non-ready. |
| Trading engine | `core/main_loop.py`; compose `trading` service | Event-driven market ingestion/strategy/gatekeeper path; no service start in this environment. |
| Worker / scheduler | `celery_app.py`; compose `celery-worker` and `celery-beat` | Redis-backed asynchronous work/scheduled tasks; no Redis, worker or beat runtime proof. |
| Frontend | `frontend/` (Vite/React), generated static assets | Production SPA build passes locally (TypeScript, Vite, PWA). Full Vitest passes 257 files / 3,507 tests. No browser/API-connected proof. |
| Secondary dashboard / mobile | `dashboard/`; `mobile-app/` (Expo) and `mobile/` modules | Separate app/client surfaces; no connected API or mobile acceptance run. |
| Deployment | `docker-compose.yml`, `Dockerfile`, `deployments/`, `deployment/`, `helm/`, `k8s/` | Overlapping manifests; authoritative staging target remains unknown. |

## Operator critical path and runtime seams

| Concern | Source paths / seams | Required runtime proof |
|---|---|---|
| Startup and identity | `scripts/preflight.sh`, `app.py`, `core/startup_factories.py`, `config/startup_validator.py`, `auth/router.py`, `auth/service.py`, `auth/jwt.py`, `auth/dependencies.py`, `api/auth.py` | Exact deployed entrypoint; configuration failures exit; login, refresh/revocation, protected routes, tenant/role scope and WebSocket auth. Local auth route tests pass, but no PostgreSQL/browser/staging session proof. |
| Market data | `data_layer/feeds/`, `data_layer/market_ingest.py`, `data_layer/tick_store.py`, `data_feed/`, `api/trading.py` | Authorized provider → validated source timestamp → durable/stream storage → API/UI freshness; stale/missing input must stop actionable signals. Only local freshness tests ran; local app reported feed not initialized. |
| Signal/model | `core/decision/`, `core/signal_engine.py`, `ml/live_inference.py`, `ml/inference_engine.py`, `ml/saved_models/`, `api/trading.py` | Active artifact/version, verified load, real inference, source freshness, error/abstention and risk interpretation. Health no longer treats artifact existence alone as model health; it requires a loaded predictor and explicitly does not exercise inference. |
| Paper action | `api/trading.py` (`place_order`, `_admit_order_safety`, `_apply_risk_checks`, `_route_to_broker`, `_record_fill`), `execution/engine.py`, `brokers/paper_trading.py` | Auth → approval/risk → freshness → idempotency → paper fill → durable balance/position → audit/history; verify rejection before any route and prove live execution disabled. Brokerless lifecycle tests pass, but no protected order action was attempted. |
| Persistence/migrations | `database/connection.py`, `database/async_connection.py`, `database/repositories/`, `alembic/`, `api/health.py::_sync_migration_database_url` | PostgreSQL clean install/upgrade, atomic writes, migration head, restart recovery. Health probe's sync URL now selects installed `psycopg2`; real migration/DB proof unavailable. |
| Audit/history | `audit/`, `core/outbox.py`, `core/ledger/`, `api/trading.py` | Durable action-linked event visible only to authorized user; no success before durable completion; verify after restart. Local contract tests only. |
| Jobs/recovery | `celery_app.py`, `ai/jobs/`, `jobs/`, Redis | Submission/status, retries, cancellation, Redis/worker loss, duplicate delivery, durable result and recovery. Not run. |
| WebSockets / operator UI | `api/ws_live.py`, `api/ws_public.py`, `frontend/src/` | Authenticated subscription, source provenance, stale state, disconnect/reconnect and responsive operator journey. Not run in browser. |
| Observability | `monitoring/`, `grafana/`, `prometheus/`, `api/health.py` | Alerts for readiness, data age, model errors, queue lag and rejected actions; exercise alerts and runbooks. Not verified. |

## Infrastructure and local proof boundaries

Current sandbox: Python 3.11.2, Node 22.22.3 and npm 10.9.8. Dockerfile targets Python 3.12-slim. `docker`, Docker Compose, `psql`, PostgreSQL and `redis-server` are unavailable. The temporary app used an explicit isolated test environment with dummy DB/Redis loopback port 1, paper mode and `FEATURE_LIVE_TRADING=false`; it did not source `.env`. No provider or broker credentials were provided. App startup initiated unauthenticated Yahoo/yfinance lookup attempts and returned no bars; whether any request reached Yahoo is unknown, and no further provider access was attempted. Liveness 200 and readiness 503 are recorded in `artifacts/reports/local-startup-current.log` and do not constitute production readiness.

## Open architecture decisions / evidence gaps

1. Confirm staging image digest, effective command and authoritative deployment manifest; root, `deployment/`, `deployments/`, `docker/`, Helm and Kubernetes variants exist.
2. Identify the supported non-broker quote provider and operator-visible live/delayed/stale status.
3. Prove which durable schema owns paper fills, positions, balance, idempotency and audit, and that those writes are atomic.
4. Exercise active model identity and inference plus actual signal abstention on missing/stale inputs; artifact existence is not acceptance evidence.
5. Prove workers, Redis, migrations, restart, backup/restore and rollback against owner-approved disposable infrastructure.
