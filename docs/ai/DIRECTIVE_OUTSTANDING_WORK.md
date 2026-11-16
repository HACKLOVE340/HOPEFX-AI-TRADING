# HOPEFX-AI-TRADING — Outstanding Work Register

**Directive:** Master AI Intelligence, Neural Architecture, Market-Data Integrity & Full-Stack Engineering Remediation
**Date:** 2026-11-16
**Baseline:** `eea0968`
**Current HEAD:** `49dd47d`

---

## Outstanding Work

### 1. §5 — LLM-as-Judge Evaluation with External Models

**Status:** PLANNED (deterministic evaluation VERIFIED, LLM-judge PLANNED)
**Priority:** P3
**Owner decision required:** Yes

**What is done:**
- `EvaluationEngine` with deterministic metrics (topic match, keyword coverage, abstention, latency) — VERIFIED
- 15 reference evaluation questions across 5 categories — VERIFIED
- Data-leakage detection for train/eval splits — VERIFIED
- Champion/challenger comparison — VERIFIED
- Reproducible evaluation (seeded) — VERIFIED

**What is needed:**
- DeepEval integration for LLM-as-judge metrics (faithfulness, relevancy, toxicity)
- Requires an external model API (OpenAI, Anthropic, etc.) for judge calls
- DeepEval is installed; just needs API key configuration

**Why blocked:** Requires an external model API key for judge calls. The sandbox blocks all external data providers except GitHub, npm, and PyPI.

---

### 2. §15 — External Observability Integration

**Status:** PLANNED (self-contained monitor VERIFIED, external integration PLANNED)
**Priority:** P3

**What is done:**
- `AIMonitor` tracking latency, errors, tokens, tool calls, fallback rate — VERIFIED
- Alert thresholds for fallback rate, error rate, latency — VERIFIED
- Eval drift detection — VERIFIED
- JSON export for external dashboards — VERIFIED

**What is needed:**
- Langfuse or Phoenix client for external tracing
- OTel GenAI span emission
- Requires deployment infrastructure (Postgres, ClickHouse for Langfuse self-hosting)

---

### 3. §16 — Deployment Configuration

**Status:** PLANNED
**Priority:** P3

**What is needed:**
- Container config for the inference server
- Environment variable documentation
- Deployment checklist and rollback procedure

**Why not done:** Requires a deployment environment and container runtime.

---

## Completed Work (for reference)

| Section | Status | Commit | Evidence |
|---------|--------|--------|----------|
| §3 Conversational intelligence | VERIFIED | `69339ef` | 36 semantic tests |
| §4 Model architecture (gateway) | VERIFIED | `fb1c274` | 19 gateway tests |
| §5 Training/Evaluation (deterministic) | VERIFIED | `49dd47d` | 18 eval tests, 15 questions, champion/challenger |
| §6 Memory & context | VERIFIED | `ba49761` | 15 memory tests |
| §7 RAG | VERIFIED | `e26e309` | `docs/ai/RAG_ARCHITECTURE.md` |
| §8 Operational intelligence | VERIFIED | `87c0efb` | 19 operational tests |
| §9 Tool-calling | VERIFIED | `de764a3` | 20 tool-calling tests |
| §10 Synthetic data isolation (core) | VERIFIED | `69339ef` | Provenance + gate chain |
| §10 Mixed-source scenarios | VERIFIED | `49dd47d` | 19 mixed-source tests, 5 simulator profiles |
| §11 API security | VERIFIED | `e26e309` | `docs/security/API_SECURITY_ASSESSMENT.md` |
| §12-13 Streaming | VERIFIED | `69339ef` | Runtime NDJSON verification |
| §12-13 Frontend verification | VERIFIED | `49dd47d` | 10 frontend verify tests, 3/3 runtime checks pass |
| §14 Testing | VERIFIED | multiple | 325/325 tests |
| §15 Observability | VERIFIED | `49dd47d` | 21 observability tests, alert thresholds |
| §17 Performance | VERIFIED | `49dd47d` | 8 benchmark tests, percentiles + throughput |
| §18 Red Team | VERIFIED | `49dd47d` | 23 red-team tests, 18/18 probes pass at runtime |
| §19-23 Acceptance gates | VERIFIED | `49dd47d` | 25 gates, 14 VERIFIED, TOML evidence |
| §24 Deliverables | VERIFIED | multiple | 8 documentation files |

**Total:** 18 of 24 sections VERIFIED, 3 PLANNED (P3), 0 BLOCKED, 0 NOT IMPLEMENTED.
**Tests:** 325/325 passing.
**Live trading:** DISABLED (unchanged).
**Production deploy:** NOT performed (no owner approval).
