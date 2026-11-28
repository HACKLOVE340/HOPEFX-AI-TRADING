# HOPEFX AI — Deployment Guide

**Section:** §16 — Deployment Configuration
**Status:** VERIFIED
**Date:** 2026-11-16

## 1. Overview

The HOPEFX AI Trading platform deploys via Docker Compose with a multi-stage
Dockerfile (React frontend + Python backend in one image) behind an Nginx
reverse proxy. The stack includes PostgreSQL, Redis, Celery workers, Ollama
inference, Prometheus, Grafana, and optional Langfuse for LLM observability.

## 2. Prerequisites

- Docker 24+ and Docker Compose v2
- Python 3.11+ (for local development)
- Node.js 20+ (for frontend development)
- PostgreSQL 15+ (if not using Docker)
- Redis 7+ (if not using Docker)

## 3. Environment Configuration

### 3.1 Generate Secrets

```bash
# Generate required secrets (do NOT use these values in production)
python3 -c "import secrets; print('SECURITY_JWT_SECRET=' + secrets.token_urlsafe(36))"
python3 -c "import secrets; print('CONFIG_ENCRYPTION_KEY=' + secrets.token_urlsafe(36))"
python3 -c "import secrets; print('HOPEFX_KILL_SWITCH_TOKEN=' + secrets.token_urlsafe(36))"
python3 -c "import secrets; print('HOPEFX_MASTER_KEY=' + secrets.token_urlsafe(32))"
python3 -c "import secrets; print('HOPEFX_SALT=' + secrets.token_urlsafe(16))"
python3 -c "import secrets; print('DB_PASSWORD=' + secrets.token_urlsafe(24))"
python3 -c "import secrets; print('REDIS_PASSWORD=' + secrets.token_urlsafe(24))"
```

### 3.2 Create .env

```bash
# Generate one. Do NOT copy the template: `.env.example` ships fourteen
# `CHANGE_ME_*` placeholders, the startup validator rejects them, and the
# container comes up unhealthy with no pointer to the variable you missed.
bash deployments/gen_env.sh <your-domain>        # production: generate + verify + paste files
python scripts/bootstrap_env.py                  # the same generator, without the wrapper
python scripts/bootstrap_dev.py                  # local development only
```

`gen_env.sh` refuses to overwrite an existing `.env` (use `--force`, which backs the
old one up first), then verifies the result and writes `.env.paste.txt` for hosting
panels that read every line as a variable name. Those two paste files contain live
secrets, are gitignored, and should be deleted once pasted.

Key required settings:

| Variable | Description |
|----------|-------------|
| `HOPEFX_DOMAIN` | Your domain (e.g., `hopefx.io`) |
| `POSTGRES_PASSWORD` | Database password |
| `REDIS_PASSWORD` | Redis password |
| `SECURITY_JWT_SECRET` | JWT signing key (48+ chars) |
| `CONFIG_ENCRYPTION_KEY` | Encryption key (48+ chars) |
| `HOPEFX_KILL_SWITCH_TOKEN` | Kill switch token |
| `APP_ENV` | Set to `production` |
| `ALLOWED_ORIGINS` | Explicit HTTPS origins (not `*`) |

### 3.3 AI-Specific Settings

| Variable | Description | Default |
|----------|-------------|---------|
| `DEEPEVAL_JUDGE_MODEL` | DeepEval judge model | `llama3` |
| `DEEPEVAL_OLLAMA_HOST` | Ollama host for judge | `127.0.0.1` |
| `DEEPEVAL_OLLAMA_PORT` | Ollama port for judge | `11434` |
| `DEEPEVAL_USE_LOCAL_MODEL` | Use HOPEFX local judge | `true` |
| `LANGFUSE_ENABLED` | Enable Langfuse tracing | `false` |
| `LANGFUSE_PUBLIC_KEY` | Langfuse public key | (empty) |
| `LANGFUSE_SECRET_KEY` | Langfuse secret key | (empty) |
| `LANGFUSE_HOST` | Langfuse server URL | `http://localhost:3000` |
| `LIVE_TRADING_ENABLED` | **MUST be `false`** | `false` |
| `OLLAMA_HOST` | Ollama bind address | `127.0.0.1:11434` |

## 4. Deployment Steps

### 4.1 Build and Start

```bash
# Build and start all services
docker compose up -d --build

# Check health
curl http://localhost:8000/api/health/live
```

### 4.2 Enable Nginx Reverse Proxy

```bash
# If no other proxy owns ports 80/443
docker compose --profile standalone-proxy up -d

# Configure TLS with Certbot
certbot --nginx -d your-domain.com -d www.your-domain.com
```

### 4.3 Enable Langfuse Observability (Optional)

```bash
# Start Langfuse web + worker
docker compose --profile langfuse up -d

# Set Langfuse env vars in .env
export LANGFUSE_ENABLED=true
export LANGFUSE_PUBLIC_KEY=pk-lf-...
export LANGFUSE_SECRET_KEY=sk-lf-...
export LANGFUSE_HOST=http://localhost:3000

# Restart app with Langfuse enabled
docker compose up -d app
```

### 4.4 Run Database Migrations

```bash
docker compose exec app alembic upgrade head
docker compose exec app alembic current
```

### 4.5 Verify Deployment

```bash
# Health check
curl http://localhost:8000/api/health/live

# Verify live trading is disabled
curl -s http://localhost:8000/api/health | python3 -c "
import sys, json
d = json.load(sys.stdin)
print('Status:', d['status'])
print('Backend:', d['inference']['backend'])
print('Auth:', 'enabled' if d.get('auth_enabled') else 'disabled')
"

# Run test suite
docker compose exec app python -m pytest tests/unit/ -q --tb=short
```

## 5. Service Architecture

```
                    ┌─────────────┐
                    │   Nginx     │  (ports 80/443, optional profile)
                    │ reverse proxy│
                    └──────┬──────┘
                           │
                    ┌──────┴──────┐
                    │   App       │  (port 8000, non-root, read-only)
                    │ FastAPI     │
                    │ + React     │
                    └──────┬──────┘
                           │
           ┌───────────────┼───────────────┐
           │               │               │
     ┌─────┴─────┐   ┌─────┴─────┐   ┌────┴────┐
     │ PostgreSQL │   │  Redis    │   │ Ollama  │
     │  (data)    │   │  (data)   │   │ inference│
     └───────────┘   └───────────┘   └─────────┘
                           │
                   ┌───────┴────────┐
                   │  Celery        │
                   │  worker/beat  │
                   └────────────────┘

  Optional (profile: langfuse):
  ┌─────────────────────────────────────────┐
  │  Langfuse web (port 3000) + worker      │
  │  Uses existing PostgreSQL and Redis      │
  └─────────────────────────────────────────┘
```

## 6. Security Checklist

- [ ] `LIVE_TRADING_ENABLED=false` (must remain disabled)
- [ ] `OLLAMA_HOST` bound to `127.0.0.1` (not `0.0.0.0`)
- [ ] All secrets generated with `secrets.token_urlsafe()`
- [ ] `ALLOWED_ORIGINS` set to explicit HTTPS domains (not `*`)
- [ ] `APP_ENV=production`
- [ ] Nginx security headers enabled (HSTS, X-Frame-Options, CSP, etc.)
- [ ] Database ports bound to `127.0.0.1` only
- [ ] Redis ports bound to `127.0.0.1` only
- [ ] Containers run as non-root (`user: "1001:1001"`)
- [ ] Containers are read-only (`read_only: true`)
- [ ] `no-new-privileges` and `seccomp:default` enabled
- [ ] All capabilities dropped (`cap_drop: ALL`)
- [ ] TLS enabled (TLS 1.2+ only)
- [ ] Rate limiting enabled at Nginx level

## 7. Monitoring

### 7.1 Prometheus + Grafana

The stack includes Prometheus and Grafana for infrastructure monitoring.
Access Grafana at `http://localhost:3000` (configure admin password in `.env`).

### 7.2 AI Observability (Langfuse)

When Langfuse is enabled, LLM calls are traced with:
- Input/output content
- Model name and latency
- Token counts
- OTel GenAI spans

Access the Langfuse dashboard at `http://localhost:3000`.

### 7.3 AI Monitor (Built-in)

The `AIMonitor` (`ai/observability/monitor.py`) tracks:
- Latency statistics (p50, p95, p99)
- Error rates
- Token usage
- Tool call statistics
- Fallback rates
- Eval drift detection

## 8. Rollback Procedure

```bash
# Stop current stack
docker compose down

# Roll back to previous image tag
docker compose up -d --build

# If database migration is the cause:
docker compose exec app alembic down one
```

## 9. No Live Trading

**Live trading remains disabled.** The `LIVE_TRADING_ENABLED` environment
variable defaults to `false`. The trading engine refuses to execute live
orders when this flag is not set to `true`, and the kill switch token
provides an additional manual override mechanism.

No production deployment should be performed without explicit owner approval.
