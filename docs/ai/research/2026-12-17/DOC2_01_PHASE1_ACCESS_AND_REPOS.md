# Document 2 — Phase 1: Repository Access & Dependency Inventory

**Date:** 2026-12-17 · **Evidence basis:** Direct `git`, `gh`, and `git grep` output in `/home/user/HOPEFX-AI-TRADING`.

---

## 1. Local & Remote Repository State

| Field | Value |
|---|---|
| Local path | `/home/user/HOPEFX-AI-TRADING` |
| Remote `origin` | `https://github.com/HACKLOVE340/HOPEFX-AI-TRADING.git` (fetch & push) |
| Current local branch | `arena/7787a2c8-hopefx-ai-trading` |
| Local `HEAD` | `6c00f4609673d9064f98996f7a65566856bc322d` (`Merge pull request #543 from HACKLOVE340/track1/fix-crawl-ui-bugs`) |
| Local `main` & `origin/main` | `fd7b9da6a8abb81c7a7389269e53ab87a8e92190` (`chore: regenerate assets/cover.png [skip ci]`) |
| Remote `arena/7787a2c8-hopefx-ai-trading` | **Absent** from `git ls-remote --heads origin` (PR `#551` merged at `2026-12-17T11:33:13Z`, merge commit `bfb3b061ff36a3731564053324afd4b1cfcd1bb2`, head `27ed978e40e3a77140e3448e9763653a85e8f139`) |
| Working tree clean? | **No** — 16 modified + 4 untracked files matching the exact 20 files of PR `#551` (restored by sandbox snapshot on top of `6c00f46`), plus untracked `docs/ai/research/2026-12-17/` |
| Other directories under `/home/user/` | None (only `HOPEFX-AI-TRADING`) |
| GitHub auth | Logged in as `HACKLOVE340` via `GH_TOKEN` (HTTPS protocol; `viewerPermission: ADMIN` on `HOPEFX-AI-TRADING` only) |
| Git submodules | None (`.gitmodules` does not exist) |

### Access Matrix

- `HACKLOVE340/HOPEFX-AI-TRADING`: Read ✅ · Write (local) ✅ · Commit/Push capability ✅ (`ADMIN`, held back pending owner approval & git-sync decision on `fd7b9da` vs `6c00f46`).
- All other `HACKLOVE340/*` repositories: `gh repo list HACKLOVE340` returned **only** `HOPEFX-AI-TRADING`.

---

## 2. Discovered Related Repositories & External Services

| Name / Reference | Classification | Exact Evidence | Probe Result / Access | Minimum Access Needed |
|---|---|---|---|---|
| `HACKLOVE340/hopefx-ai-job-runner` | `Confirmed` (referenced) / `Blocked` | `ARCHITECTURE.md:121`, `docs/audit/AI_CORE_JOB_RUNNER_INTEGRATION_2026-10-10.md:6` (private, branch `main`), `docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md:59`, `AI_CONCERNS_AUDIT.md:416,422,507` | `gh repo view` → `GraphQL: Resource not accessible by integration (repository)` | Read-only repo access (or reviewable archive) + image/commit provenance, port, API/auth contract, mounts, UID, capabilities, network policy |
| `HACKLOVE340/hopefx-ai-execution-kits` | `Confirmed` (referenced) / `Blocked` | `ai/job_runner_client.py:24–33` (`SOURCE_REPOSITORY = "HACKLOVE340/hopefx-ai-execution-kits"`, `SOURCE_REVISION = "2412e62056a82a0048049c63861196cc15131621"`, `SOURCE_TREE_SHA256 = "bf916e61..."`, 4 kits: `report:v1.0.0`, `backtest:v1.0.0`, `walk_forward:v1.0.0`, `monte_carlo:v1.0.0`), `tests/unit/test_ai_core_jobs.py:45,87` | `gh repo view` → `GraphQL: Resource not accessible by integration (repository)` | Read-only access to verify pinned commit `2412e620...`, kit handlers, `runner/allowlist.json` SHA-256, and bundled fixture SHA-256 |
| **Crunchies** | `Unresolved` | `git grep -in "crunchies\|crunchie"` → **0 matches**. Broader `crunch` matched only `.vscode/extensions.json:20` (`"42crunch.vscode-openapi"`, a VS Code OpenAPI linter extension) | Not listed in GitHub integration | Owner to supply exact repo URL/name and confirm whether it interacts with `HOPEFX-AI-TRADING` |
| 4th repository ("two other repositories") | `Unresolved` | No additional `HACKLOVE340/*` repo references found outside `HOPEFX-AI-TRADING`, `hopefx-ai-job-runner`, `hopefx-ai-execution-kits`, and container images | Not listed | Owner to supply exact repo URL/name |
| `ghcr.io/hacklove340/hopefx-api` & `hopefx/ai-trading` | `Confirmed` (container image) | `.github/workflows/release.yml:205–206,226,244`, `k8s/k8s-deployment.yaml:71` (`@sha256:${HOPEFX_RELEASE_DIGEST}`), `tests/unit/test_image_provenance_hardening.py` | Built by `release.yml` (not pulled in sandbox) | Read-only registry access if auditing pushed digests |
| Vendored skills (`modelopt-d7cbff34`) | `Confirmed` (vendored in-repo) | `.claude/skills/_vendor/modelopt-d7cbff34/` | Readable on disk | None |
| External LLM / AI / Observability services | `Confirmed` (optional/configured) | `ai/gateway/adapters.py` (Anthropic, OpenAI, Gemini, Ollama), `ai/observability/langfuse_integration.py`, `docker-compose.yml:547,729,751`, `ai/hf_models/` + `ai/data_platform/hf_bucket*.py` | Offline/uncredentialed in sandbox | Only needed for live integration tests (not unit tests) |
| External broker APIs | `Confirmed` (configured; `paper` default) | `brokers/` (OANDA, IBKR / FIX, MT5, Alpaca, Binance, Bybit, CCXT, CME/COMEX, prop firms, Paper) | Offline/uncredentialed | **Do not enable live credentials** |

---

## 3. Infrastructure, CI/CD & Dependency Manifests Discovered

- **GitHub Actions (`.github/workflows/`, 23 files):** `ci.yml`, `codacy.yml`, `codeql.yml`, `deploy.yml`, `docker-compose-smoke-test.yml`, `docker-smoke.yml`, `docs.yml`, `fortify.yml`, `gates-self-hosted.yml`, `generate_tutorials.yml`, `jekyll-docker.yml`, `load-test.yml`, `lockfile.yml`, `ml-lineage.yml`, `quarterly_retrain.yml`, `release.yml`, `retrain.yml`, `scale-concurrency.yml`, `security-scan.yml`, `slow-tests.yml`, `summary.yml`, `tests.yml`, `update_docs.yml`. *(Note: `AGENTS.md:304` says 19.)*
- **Containers & Orchestration:** `Dockerfile` (`node:20-alpine` frontend builder + `python:3.12-slim` backend per `AGENTS.md`), `docker-compose.yml` (13 services, 2 networks: `default`, `data` [`internal: true`]), `docker-compose.lowlatency.yml`, `docker-compose.sentinel.yml`, `docker-compose.smoke.yml`, `deployments/docker-compose.{caddy,hostinger,no-alerting}.yml`, `deployments/k8s/`, `k8s/` (13 manifests incl. `argocd-app.yaml`, `network-policy.yaml`, `kill-switch-configmap.yaml`, `k8s-secrets.yaml` [template only]), `helm/hopefx/`, `nginx/`, `hopefx-trading.service`, `deployments/Caddyfile`.
- **Python manifests (`requires-python = ">=3.11,<3.13"`, version `11.0.0`, `AGPL-3.0-only`):** `pyproject.toml`, `setup.py`, `setup.cfg`, `requirements.txt` (116 pkgs), `requirements.lock` (300 pkgs), `requirements-ci.txt` (111 pkgs), `requirements-ci.lock.txt`, `requirements-{cpu,dev,finetune,frameworks,optional,perception,voice}.txt`. (`Gate K` verified consistency.)
- **Frontend manifests:** `frontend/package.json` + `frontend/package-lock.json` (plus `dashboard/` and `mobile-app/`).
- **Database migrations:** `alembic.ini`, `alembic/versions/` — **60** migrations, linear chain `1b0666c43575` → `84b09a0e15f5` (`Gate I` passed).
