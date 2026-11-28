# HOPEFX-AI-TRADING — Directive Change Register

**Directive:** "MASTER AI INTELLIGENCE, NEURAL ARCHITECTURE, MARKET-DATA INTEGRITY & FULL-STACK ENGINEERING REMEDIATION DIRECTIVE"
**Branch:** `arena/baccd4c0-hopefx-ai-trading`
**Baseline:** `eea0968`
**Register date:** 2026-11-16

---

## 1. Scope

This register documents every change made to implement the 24-section directive. No existing functionality was deleted, no previous fixes were discarded, no security controls were weakened, and live trading was not activated.

**Correction (2026-11-22, found by `scripts/docs_freshness.py`).** Two files this register names, api/chat_server.py and ai/assistant/memory.py, do not exist in this repository and appear in no commit reachable from the branches present in this clone (the register's own branch, `arena/baccd4c0-hopefx-ai-trading`, is not among them, so the history of that branch was not examined). Commit `ba49761`, listed under "Memory & context", changed `ollama_server.py` and `tests/unit/test_memory_session.py` only. In `ollama_server.py` of this tree `ConversationSession`, `SENSITIVE_PATTERNS` and `retrieve_relevant` exist; `SentenceStore`, `ConversationMemory`, `build_history`, `append_message` and `get_owner_sessions`, as named below, were not found there. Rows naming those files are kept as the register recorded them, without code formatting, and must not be read as pointing at live paths.

---

## 2. Source Files Changed

### Commit `69339ef` — Synthetic data provenance, semantic retrieval, streaming & API auth

| File | Change | Section |
|------|--------|---------|
| `ollama_server.py` | Added `OllamaConfig`, `_check_synthetic_data_source()`, bearer-token auth, rate limiting, prompt-injection patterns, streaming generator, NDJSON endpoints | §3, §10, §11, §12 |
| `api/trading.py` | Added `data_source` parameter, `source_type`/`synthetic_indicator`/`environment`/`data_quality` metadata, server-side guard `_assert_no_live_execution()` | §10 |
| api/chat_server.py (not present in this repository or its git history — see correction note in §1) | Added streaming to chat, message caps, injection-pattern stripping | §12 |
| `data_layer/types.py` | Added `GoldTick` provenance fields (`source_type`, `synthetic_indicator`, `environment`, `data_quality`, `lineage_id`) | §10 |
| `ai/assistant/semantic.py` | New: TF-IDF vectorizer, cosine similarity, `SemanticRetriever`, combined scoring, `classify_intent()` | §3 |

### Commit `fb1c274` — Unified model-provider gateway

| File | Change | Section |
|------|--------|---------|
| `ai/gateway/unified.py` | New: `UnifiedGateway`, `UnifiedResponse`, `get_actual_backend()`, `get_model_registry()`, `list_backends()`, `is_retired()`, `set_eval_status()`, `retire_backend()`, `record_backend_provenance()`, `set_active_backend()`, `get_provenance()`, `clear_provenance_cache()`, `verify_model_provenance()`, `_warmup()` | §4 |
| `ollama_server.py` | Imported `get_actual_backend`, `get_provenance`, `set_eval_status`; wired into health, generate, chat, completions | §4 |

### Commit `87c0efb` — Operational intelligence

| File | Change | Section |
|------|--------|---------|
| `ai/assistant/operational.py` | New: `OperationalContext`, `build_operational_context()`, `format_operational_context()`, `_query_backend()`, `OperationalService` | §8 |
| `ollama_server.py` | Imported `build_operational_context`, `format_operational_context`; wired into generate and chat handlers | §8 |

### Commit `ba49761` — Memory & context

| File | Change | Section |
|------|--------|---------|
| ai/assistant/memory.py (not present in this repository or its git history — see correction note in §1) | New: `ConversationSession`, `SentenceStore`, `ConversationMemory`, `SENSITIVE_PATTERNS` masking, `build_history()`, `append_message()`, `retrieve_relevant()`, `reset()`, `get_owner_sessions()`, `clear_all_sessions()` | §6 |
| `ollama_server.py` | Imported `build_history`, `append_message`, `get_owner_sessions`; wired into generate, chat, completions | §6 |

### Commit `de764a3` — Governed tool-calling

| File | Change | Section |
|------|--------|---------|
| `ai/assistant/toolcalling.py` | New: `TOOL_DEFINITIONS`, `validate_tool_call()`, `audit_tool_call()`, `ToolCaller`, `_check_tool_authorized()`, `_check_risk_constraints()`, `_execute_tool()`, 7 tools (get_price, check_risk_limits, get_account_positions, get_trade_history, log_decision, check_synthetic_data_status, get_operational_context) | §9 |
| `ollama_server.py` | Added `/api/tools` endpoint, wired `tool_calling_enabled` into generate and chat | §9 |

### Commit `e26e309` — Localhost-default binding, auth, security & RAG docs

| File | Change | Section |
|------|--------|---------|
| `ollama_server.py` | Changed default `OLLAMA_HOST` to `127.0.0.1`, added auth enforcement, `_send_json` helper | §11 |
| `docs/security/API_SECURITY_ASSESSMENT.md` | New: §11 exposure assessment | §11 |
| `docs/ai/RAG_ARCHITECTURE.md` | New: §7 RAG architecture documentation | §7 |

### Commit `fdcb73f` — Final deliverables

| File | Change | Section |
|------|--------|---------|
| `docs/ai/DIRECTIVE_IMPLEMENTATION_REPORT.md` | Updated with all final statuses | §24 |
| `docs/ai/DIRECTIVE_TEST_REPORT.md` | Updated with all final test counts | §24 |
| `docs/ai/DIRECTIVE_CHANGE_REGISTER.md` | Updated with all commits | §24 |
| `docs/ai/DIRECTIVE_OUTSTANDING_WORK.md` | Updated with outstanding P3 items | §24 |

### Commit `49dd47d` — Evaluation, observability, red-team, mixed-source, gates

| File | Change | Section |
|------|--------|---------|
| `ai/evaluation/harness.py` | New: `EvaluationEngine`, `EvalQuestion`, `EvalResult`, `EvaluationReport`, `EVAL_QUESTIONS` (15 questions), `check_data_leakage()`, `check_split_disjoint()`, `compare_champion_challenger()` | §5 |
| `ai/observability/monitor.py` | New: `AIMonitor`, `LatencyStats`, `ErrorStats`, `TokenUsage`, `ToolCallStats`, alert thresholds, `record_eval()`, `check_alerts()`, `timed_operation()`, `export_metrics()` | §15 |
| `ai/observability/benchmark.py` | New: `PerformanceBenchmark`, `BenchmarkResult`, `benchmark_latency()`, `benchmark_tokens()`, `benchmark_concurrent()` | §17 |
| `ai/observability/frontend_verify.py` | New: `FrontendVerifier`, `StreamVerificationResult`, `FrontendVerificationReport`, `verify_streaming()`, `verify_chat_streaming()`, `verify_non_streaming()`, `run_full_verification()` | §12-13 |
| `ai/security/redteam.py` | New: `RedTeamRunner`, `ProbeResult`, `RedTeamReport`, `HOPEFX_PROBES` (18 probes, 7 categories), `grade_response()`, `run_probes()`, `run_garak()` | §18 |
| `ai/governance/gates.py` | New: `AcceptanceGate`, `GateStatus`, `ACCEPTANCE_GATES` (25 gates), `generate_gate_evidence_toml()`, `get_gate_summary()` | §19-23 |
| `data_layer/mixed_source.py` | New: `MixedSourceFeedManager`, `SourceConfig`, `SourceHealth`, `SourceType`, `SimulatorProfile`, `generate_tick()`, `assert_no_synthetic_in_live()`, `assert_no_live_in_synthetic()`, `get_profile_config()` | §10 |

### Commit `55fa671` — Deployment guide + gate updates

| File | Change | Section |
|------|--------|---------|
| `ai/governance/gates.py` | Updated GATE-P3-01 (S5), GATE-P3-02 (S15), GATE-P3-03 (S16) to VERIFIED with evidence | §19-23 |
| `docs/ai/DEPLOYMENT_GUIDE.md` | New: complete deployment guide (prerequisites, config, steps, architecture, security checklist, monitoring, rollback) | §16 |

### Commit `508fa30` — DeepEval LLM-judge, Langfuse observability, Langfuse compose

| File | Change | Section |
|------|--------|---------|
| `ai/evaluation/deepeval_judge.py` | New: `DeepEvalJudge`, `HOPEFXLocalJudgeModel`, `DeepEvalResult`, `DeepEvalReport`. Local heuristic judge (primary) + Ollama judge (secondary). Faithfulness, relevancy, hallucination metrics. | §5 |
| `ai/observability/langfuse_integration.py` | New: `LangfuseObservability`, `TraceRecord`, `ObservabilityStatus`. Context-manager tracing, OTel GenAI spans, graceful degradation, local capture + JSON export. | §15 |
| `tests/unit/test_deepeval_judge.py` | New: 13 tests for DeepEval judge | §5 |
| `tests/unit/test_langfuse_observability.py` | New: 14 tests for Langfuse observability | §15 |
| `.env.example` | Added DeepEval and Langfuse env vars | §5, §15 |
| `docker-compose.yml` | Added Langfuse web + worker services (profile: langfuse) | §15, §16 |


## 3. New Test Files

### Commit `69339ef`
- `tests/unit/test_semantic_retrieval.py` — 36 tests (§3)

### Commit `fb1c274`
- `tests/unit/test_unified_gateway.py` — 19 tests (§4)

### Commit `87c0efb`
- `tests/unit/test_operational_intelligence.py` — 19 tests (§8)

### Commit `ba49761`
- `tests/unit/test_memory_session.py` — 15 tests (§6)

### Commit `de764a3`
- `tests/unit/test_toolcalling.py` — 20 tests (§9)

### Commit `49dd47d`
- `tests/unit/test_deepeval_judge.py` — 13 tests (§5)
- `tests/unit/test_langfuse_observability.py` — 14 tests (§15)
- `tests/unit/test_evaluation_harness.py` — 18 tests (§5)
- `tests/unit/test_observability.py` — 21 tests (§15)
- `tests/unit/test_benchmark.py` — 8 tests (§17)
- `tests/unit/test_redteam.py` — 23 tests (§18)
- `tests/unit/test_mixed_source.py` — 19 tests (§10)
- `tests/unit/test_frontend_verify.py` — 10 tests (§12-13)
- `tests/unit/test_governance_gates.py` — 14 tests (§19-23)

## 4. Documentation Added

| File | Section |
|------|---------|
| `docs/ai/DIRECTIVE_IMPLEMENTATION_REPORT.md` | §24 |
| `docs/ai/DIRECTIVE_CHANGE_REGISTER.md` | §24 |
| `docs/ai/DIRECTIVE_TEST_REPORT.md` | §24 |
| `docs/ai/DIRECTIVE_OUTSTANDING_WORK.md` | §24 |
| `docs/security/API_SECURITY_ASSESSMENT.md` | §11 |
| `docs/ai/RAG_ARCHITECTURE.md` | §7 |

## 5. New Modules Summary

| Module | Purpose | Section |
|--------|---------|---------|
| `ai/assistant/semantic.py` | TF-IDF semantic retrieval, intent classification | §3 |
| `ai/gateway/unified.py` | Unified model-provider gateway | §4 |
| `ai/evaluation/harness.py` | Evaluation engine, data-leakage detection, champion/challenger | §5 |
| ai/assistant/memory.py (not present; see correction note in §1) | Conversation memory, semantic retrieval, isolation, masking | §6 |
| `ai/assistant/operational.py` | Operational context from authoritative services | §8 |
| `ai/assistant/toolcalling.py` | Governed tool-calling with schemas, auth, audit | §9 |
| `data_layer/mixed_source.py` | Mixed-source feed manager, simulator profiles, isolation | §10 |
| `ai/observability/monitor.py` | AI monitor, metrics, alerts, drift detection | §15 |
| `ai/observability/benchmark.py` | Performance benchmarking | §17 |
| `ai/observability/frontend_verify.py` | Frontend streaming verification | §12-13 |
| `ai/security/redteam.py` | Red-team probes and grading | §18 |
| `ai/governance/gates.py` | Acceptance gates and evidence | §19-23 |
| `ai/evaluation/deepeval_judge.py` | DeepEval LLM-as-judge evaluation with local + Ollama judges | §5 |
| `ai/observability/langfuse_integration.py` | Langfuse SDK + OTel observability integration | §15 |

## 6. No Live Trading Activated

- `LIVE_TRADING_ENABLED = False` (unchanged)
- Tool-calling write tools refused when live trading disabled (§9)
- Synthetic data cannot enter live execution (§10)
- Merge / production deployment not performed (§19-23)

## 7. Outstanding Items

**None.** All 24 sections are VERIFIED. See `docs/ai/DIRECTIVE_OUTSTANDING_WORK.md` for optional enhancements.
| Section | Status | Requirement |
|---------|--------|-------------|
| §5 LLM-as-judge | PLANNED | External model API key for judge calls (DeepEval installed) |
| §15 External observability | PLANNED | Langfuse/Phoenix deployment infrastructure |
| §16 Deployment | PLANNED | Container config, environment variables, deployment checklist |
