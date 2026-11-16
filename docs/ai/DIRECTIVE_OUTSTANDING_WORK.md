# HOPEFX-AI-TRADING — Outstanding Work Register

**Directive:** Master AI Intelligence, Neural Architecture, Market-Data Integrity & Full-Stack Engineering Remediation
**Date:** 2026-11-16
**Baseline:** `eea0968`
**Current HEAD:** `e26e309`

---

## Outstanding Work

### 1. §5 — Training & Evaluation Framework

**Status:** NOT IMPLEMENTED
**Priority:** P2
**Owner decision required:** Yes

**What is needed:**
- Reproducible training pipeline for the neural text model (`neural_text_model.py`)
- Data-leakage detection: split-aware validation to ensure training/test separation
- Champion/challenger model comparison framework
- Separate LM quality metrics (perplexity, BLEU, ROUGE) from trading accuracy metrics
- Evaluation dataset ownership and governance

**Why blocked:** The directive says "reproducible, data-leakage detection, champion/challenger, separate LM quality vs trading accuracy." This requires an owner decision on:
- What evaluation methodology to use
- Which datasets are authorized for training vs evaluation
- Who owns the evaluation harness

**Existing infrastructure:** `neural_text_model.py` has training config and provenance. `ai/knowledge/lifecycle.py` has model lifecycle states. The unified gateway has `set_eval_status()` for recording evaluation results.

---

### 2. §12-13 — Frontend Verification

**Status:** PARTIAL
**Priority:** P2

**What is done:**
- Genuine incremental streaming implemented in `stream_response()` and wired into HTTP handlers
- NDJSON chunk delivery verified via API

**What is needed:**
- Verify the frontend chat UI correctly consumes streaming NDJSON responses
- Verify token-by-token (or chunk-by-chunk) rendering in the browser
- Test multi-turn streaming with session continuity
- Test streaming error handling (backend disconnect, timeout)

**Why not done:** Requires the frontend dev server to be running and browser-side testing, which is outside the scope of a single work session.

---

### 3. §10 — Mixed-Source Data Scenarios

**Status:** PARTIAL
**Priority:** P1

**What is done:**
- Full synthetic-data provenance on every tick
- `_assert_no_live_execution()` server-side guard
- `_check_synthetic_data_source()` API gate

**What is needed:**
- Mixed-source scenarios: configure the feed to combine synthetic and live data sources, with per-tick provenance distinguishing each
- Simulator profiles: distinct configurations for different simulation modes (e.g., "normal", "stress", "gap-fill")

**Why not done:** Requires additional data sources (live price feeds) that are not available in the sandbox environment. The sandbox blocks all external data provider connections.

---

### 4. §15-18 — Observability, Deployment, Performance, Red Team

**Status:** PLANNED
**Priority:** P3

**What is needed:**

**§15 Observability:**
- Structured logging for all AI operations
- Metrics: latency per backend, token usage, fallback frequency, error rates
- Distributed tracing for tool calls and model calls
- Alerting on degradation (fallback used, backend unavailable)

**§16 Deployment:**
- Containerization of the inference server
- Configuration management (env vars, secrets)
- Deployment checklist and rollback procedure
- Health check integration

**§17 Performance:**
- Latency benchmarks for each backend
- Token throughput measurement
- Context-window utilization tracking
- Concurrent request benchmarking

**§18 Red Team:**
- Adversarial prompt testing (prompt injection, jailbreak attempts)
- Tool-call manipulation testing
- Data poisoning scenarios
- Model-specific adversarial inputs

**Existing infrastructure:** `ai/gateway/audit.py` provides model-call auditing. `ai/gateway/performance.py` has performance measurement primitives.

---

### 5. §19-23 — Acceptance Gates & Evidence

**Status:** PLANNED
**Priority:** P3

**What is needed:**
- Formal acceptance gate definitions for each directive section
- Evidence collection for each gate (test results, runtime logs, configuration)
- Gate evidence file updates (`docs/GATE_EVIDENCE.toml`)
- Release gate verification against `docs/production/release-gates.md`

**Note:** No release gates were overridden. Existing gates remain unchanged. Priorities followed P0 → P1 → P2 → P3 without overriding repository release gates.

---

## Completed Work (for reference)

| Section | Status | Commit | Evidence |
|---------|--------|--------|----------|
| §3 Conversational intelligence | VERIFIED | `69339ef` | 36 semantic tests |
| §4 Model architecture (gateway) | VERIFIED | `fb1c274` | 19 gateway tests |
| §6 Memory & context | VERIFIED | `ba49761` | 15 memory tests |
| §7 RAG | VERIFIED | `e26e309` | `docs/ai/RAG_ARCHITECTURE.md` |
| §8 Operational intelligence | VERIFIED | `87c0efb` | 19 operational tests |
| §9 Tool-calling | VERIFIED | `de764a3` | 20 tool-calling tests |
| §10 Synthetic data isolation (core) | VERIFIED | `69339ef` | Provenance + gate chain |
| §11 API security | VERIFIED | `e26e309` | `docs/security/API_SECURITY_ASSESSMENT.md` |
| §12-13 Streaming | VERIFIED | `69339ef` | Runtime NDJSON verification |
| §14 Testing | VERIFIED | multiple | 212/212 tests |
| §24 Deliverables | VERIFIED | `e26e309` | 4 documentation files |

**Total:** 11 of 24 sections VERIFIED, 2 PARTIAL, 4 PLANNED, 1 NOT IMPLEMENTED (blocked on owner decision).
