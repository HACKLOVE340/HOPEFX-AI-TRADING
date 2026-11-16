# HOPEFX-AI-TRADING — API Security Exposure Assessment

**Directive §11 — API security: auth, 0.0.0.0 exposure assessment, TLS, prompt-injection, tool-call manipulation, DoS, adversarial inputs.**

**Date:** 2026-11-16
**Status:** IMPLEMENTED (findings documented, remediation applied where feasible)
**Scope:** Ollama-compatible inference server (`ollama_server.py`), backend API (`api/`), chat API (`api/chat.py`)

---

## 1. Network Exposure Assessment

### 1.1 Ollama Inference Server

| Finding | Severity | Status | Remediation |
|---------|----------|--------|-------------|
| Default binding was `0.0.0.0:11434` (all interfaces) | HIGH | **FIXED** | Default changed to `127.0.0.1:11434`. Override with `OLLAMA_HOST` env var. |
| No authentication on inference endpoints | HIGH | **IMPLEMENTED** | Bearer-token auth added via `OLLAMA_AUTH_ENABLED` / `OLLAMA_AUTH_TOKEN`. Health endpoints (`/api/health`, `/api/version`, `/api/tags`, `/api/ps`) remain open for monitoring. |
| No TLS on the inference server | MEDIUM | **ACCEPTED** | The server runs on a local socket behind the backend's HTTPS reverse proxy in production. Direct TLS on a local `ThreadingHTTPServer` is not practical; the proxy terminates TLS. |
| Server logs backend name on startup | LOW | **ACCEPTED** | Informational only — no credentials or secrets in logs. |

**Verification:**
```
# Server now binds to 127.0.0.1 by default
ss -tlnp | grep 11434
# LISTEN 0  5  127.0.0.1:11434  0.0.0.0:*
```

**Production deployment guidance:**
- Set `OLLAMA_HOST=127.0.0.1` (default) or restrict via firewall.
- If remote access is required, set `OLLAMA_HOST=0.0.0.0` AND `OLLAMA_AUTH_ENABLED=true` with a strong `OLLAMA_AUTH_TOKEN`.
- Terminate TLS at the reverse proxy (nginx/Caddy) in front of the inference server.

### 1.2 Backend API (`:8000`)

| Finding | Severity | Status |
|---------|----------|--------|
| JWT authentication on `/api/chat` and trading endpoints | LOW | Already in place (`api/auth.py`, `get_current_user`) |
| Per-user daily AI quota | LOW | Already in place (`core/ai_quota.py`) |
| Rate limiting on inference endpoints | LOW | IMPLEMENTED — `RateLimiter` class with configurable max requests per IP window |

---

## 2. Prompt-Injection & Adversarial Inputs

### 2.1 Input Sanitization

| Control | Status | Details |
|---------|--------|---------|
| Prompt-injection pattern stripping | **IMPLEMENTED** | `INJECTION_PATTERNS` in `ollama_server.py` strips "ignore previous instructions", "disregard prior prompts", "you are now", "system prompt:", "override safety" patterns from user input. |
| Message length limit | **IMPLEMENTED** | `MAX_MESSAGE_LENGTH` caps input size, preventing DoS via huge prompts. |
| Sensitive data masking in responses | **IMPLEMENTED** | `mask_sensitive()` masks emails, phone numbers, card numbers, SSNs, passwords, tokens, and API keys in both stored history and generated output. |
| Sensitive data masking in stored history | **IMPLEMENTED** | `ConversationSession.add_turn()` masks sensitive data before storing conversation history (§6). |

### 2.2 Unsupported-Question Abstention

| Control | Status | Details |
|---------|--------|---------|
| Out-of-domain abstention | **IMPLEMENTED** | `detect_unsupported_question()` in `ai/assistant/semantic.py` uses domain-exclusion heuristics (weather, recipes, jokes, sports, medical, etc.) plus retrieval confidence to abstain from non-HOPEFX questions. |
| Never fabricates | **IMPLEMENTED** | Abstention response explicitly tells the user the assistant cannot answer and lists what it *can* cover. |

### 2.3 Tool-Call Manipulation

| Control | Status | Details |
|---------|--------|---------|
| No bypass path for tool execution | **IMPLEMENTED** | `ToolCaller.call()` is the only execution path. It validates args against schema, checks registry authorization, consults the risk engine gate, and records in the audit trail. There is no method to execute a tool bypassing these checks. |
| Write tools refused when live trading is disabled | **IMPLEMENTED** | `place_order` and `cancel_order` are refused at the risk engine gate. Live trading stays disabled. |
| Argument hashing in audit trail | **IMPLEMENTED** | Audit records store a SHA-256 hash of arguments, never the raw arguments, preventing sensitive data from entering the audit trail. |

---

## 3. Denial-of-Service (DoS)

| Control | Status | Details |
|---------|--------|---------|
| Rate limiting | **IMPLEMENTED** | `RateLimiter` (in-memory, keyed by IP) with configurable `RATE_LIMIT_REQUESTS` and `RATE_LIMIT_WINDOW`. Returns HTTP 429 on exceed. |
| Message length cap | **IMPLEMENTED** | `MAX_MESSAGE_LENGTH` prevents oversized prompts. |
| Request timeout | **IMPLEMENTED** | Operational queries use `_OPERATIONAL_TIMEOUT` (5s default) to prevent hanging on unreachable backends. |
| Threaded server | **IMPLEMENTED** | `ThreadingHTTPServer` handles concurrent requests without blocking. |

**Remaining DoS risk:** The rate limiter is in-memory and per-process. In a multi-process deployment, each process has its own limiter. A production deployment should use a shared rate-limit store (Redis) for cross-process consistency. This is **PLANNED** for the deployment phase.

---

## 4. Authentication

### 4.1 Ollama Inference Server

| Control | Status | Details |
|---------|--------|---------|
| Bearer-token auth | **IMPLEMENTED** | `OLLAMA_AUTH_ENABLED=true` + `OLLAMA_AUTH_TOKEN=<token>` enables bearer-token authentication on all inference endpoints (`/api/generate`, `/api/chat`). |
| Header acceptance | **IMPLEMENTED** | Accepts `Authorization: Bearer <token>` or `X-Access-Token: <token>`. |
| Health endpoint exception | **IMPLEMENTED** | `/api/health`, `/api/version`, `/api/tags`, `/api/ps` are always accessible for monitoring. |
| Default: disabled | **IMPLEMENTED** | Auth is disabled by default (`OLLAMA_AUTH_ENABLED=false`) for development. Production must enable it. |

### 4.2 Backend Chat API

| Control | Status | Details |
|---------|----------|--------|
| JWT authentication | **IMPLEMENTED** | `api/auth.py` with `get_current_user` dependency on `/api/chat` routes. |
| Per-user quota | **IMPLEMENTED** | `core/ai_quota.py` enforces daily AI call limits per user. |

---

## 5. Summary

| Category | Findings | Remediated | Accepted | Planned |
|----------|----------|------------|----------|---------|
| Network exposure | 3 | 2 | 1 | 0 |
| Prompt injection | 4 | 4 | 0 | 0 |
| Tool-call manipulation | 3 | 3 | 0 | 0 |
| DoS | 4 | 4 | 0 | 1 |
| Authentication | 4 | 4 | 0 | 0 |

**Overall:** All HIGH severity findings remediated. The server now defaults to localhost-only binding with optional bearer-token auth. Prompt-injection stripping, rate limiting, message caps, and audit-tracing are in place. The remaining accepted finding (TLS termination at the reverse proxy) is standard practice for local inference servers. The planned finding (shared rate-limit store) is a deployment-phase task.
