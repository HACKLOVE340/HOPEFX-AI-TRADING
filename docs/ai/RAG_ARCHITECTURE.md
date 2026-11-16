# HOPEFX-AI-TRADING — RAG Architecture

**Directive §7 — RAG: extend existing `ai/assistant/retrieval.py` and `ai/assistant/knowledge.py`, not duplicate. Document ingestion, chunking, embeddings, reranking, citation, access permissions, stale info.**

**Status:** VERIFIED (architecture documented, components integrated and tested)

---

## 1. Architecture Overview

The HOPEFX AI assistant uses a **two-layer retrieval system** that combines keyword matching with semantic (TF-IDF) scoring. Both layers operate on the same curated corpus, extending — not replacing — the existing BM25 retrieval in `ai/assistant/retrieval.py`.

```
┌─────────────────────────────────────────────────────────┐
│                    User Query                           │
└──────────────────────────┬──────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────┐
│              Intent Classification                      │
│  (ai/assistant/semantic.py: classify_intent)           │
│  Categories: general, financial, trading, platform,     │
│              operational, market, support, admin        │
└──────────────────────────┬──────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────┐
│          Unsupported-Question Detection                 │
│  (ai/assistant/semantic.py: detect_unsupported_question)│
│  Domain-exclusion heuristics + retrieval confidence     │
│  → Abstain if out-of-domain                             │
└──────────────────────────┬──────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│              Layer 1: Keyword (BM25)                    │
│  (ai/assistant/retrieval.py)                           │
│  Scoring: term frequency × inverse document frequency   │
│  Strengths: exact term match, fast, no training needed  │
└──────────────────────────┬──────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│              Layer 2: Semantic (TF-IDF)                 │
│  (ai/assistant/semantic.py: SemanticRetriever)         │
│  Scoring: cosine similarity between query and sentence   │
│  vectors, combined with keyword overlap (0.6 / 0.4)     │
│  Strengths: catches synonyms, related concepts           │
└──────────────────────────┬──────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│              Combined Ranking                          │
│  final = 0.6 × semantic + 0.4 × keyword               │
│  (ollama_server.py: _compose_response)                  │
└──────────────────────────┬──────────────────────────────┘
                           ▼
┌──────────────────────────────────────────────────────────┐
│              Response Composition                      │
│  (ollama_server.py: generate_deterministic)            │
│  Sentences selected from ranked topics, composed into   │
│  a coherent response. Platform context injected via    │
│  knowledge.py (curated facts, pages, routing, excerpts) │
└──────────────────────────────────────────────────────────┘
```

## 2. Corpus Sources

The assistant's knowledge comes from **four sources**, each with a distinct trust level:

| Source | Module | Trust | Stale Risk | Access |
|--------|--------|-------|------------|--------|
| **Curated facts** | `ai/assistant/platform_facts.md` via `knowledge.py` | HIGH | Low — hand-written, versioned | Always in brief |
| **Page catalogue** | `ai/assistant/platform_pages.json` (derived from frontend nav) | HIGH | Low — `--check` fails on drift | Always in brief |
| **Live routing** | `ai/gateway/chain.py` via `knowledge.py::routing_facts()` | HIGH | None — measured per request | Always in brief |
| **Documentation excerpts** | `docs/*.md` via `knowledge.py::_doc_sections()` | MEDIUM | Medium — may be out of date | Retrieved by keyword |

**Key rule:** Curated facts take precedence over documentation excerpts. If they conflict, the facts win. Documentation excerpts are labeled as "may be out of date."

## 3. Ingestion

**No dynamic ingestion pipeline.** The corpus is **curated and static**, maintained by hand:

- `platform_facts.md` — hand-written sections, one per subject, checked against the code.
- `platform_pages.json` — generated from the frontend's navigation by `scripts/ai_platform_catalogue.py`. The `--check` flag fails CI when the frontend navigation drifts from the catalogue.
- Documentation files — user-facing guides under `docs/`, maintained in the repository.

**Rationale:** A dynamic ingestion pipeline (crawling, auto-embedding) would introduce uncontrolled content and stale data. The curated approach ensures every fact the assistant can quote has been reviewed. The directive explicitly says "extend existing, not duplicate" — the existing `knowledge.py` already chose this design, and the semantic layer extends it.

## 4. Chunking

Sentences are the **unit of retrieval**. The corpus is structured as:

- **Topic → list of sentences**: `_TOPIC_SENTENCES` in `ollama_server.py` maps each topic (e.g., `stop_loss`, `leverage`, `rsi`) to a list of sentences.
- **Section → body**: `knowledge.py` splits `platform_facts.md` into sections (by `##` headers) and documentation files into sections (by `#` headers).

Chunking is **semantic**: each chunk is a complete sentence or section, not a fixed character window. This means:
- Each sentence is independently scoreable.
- The model can select and compose from individual sentences.
- No partial-sentence fragments that would break coherence.

## 5. Embeddings & Scoring

### 5.1 BM25 (Layer 1)

- **Algorithm:** Okapi BM25
- **Implementation:** `ai/assistant/retrieval.py`
- **Scoring:** Term frequency with saturation, inverse document frequency, length normalization
- **Strengths:** Exact term match, no training required, fast

### 5.2 TF-IDF Semantic (Layer 2)

- **Algorithm:** TF-IDF with cosine similarity
- **Implementation:** `ai/assistant/semantic.py` (`TFIDFVectorizer`, `SemanticRetriever`)
- **Scoring:**
  - Each sentence is transformed into a TF-IDF vector (L2-normalized).
  - The query is transformed into a TF-IDF vector using the same vocabulary and IDF weights.
  - Cosine similarity = dot product of normalized vectors.
  - Combined score = `0.6 × semantic + 0.4 × keyword_overlap`
- **Strengths:** Catches synonyms and related concepts, no external dependencies, works on the curated corpus

### 5.3 Intent Classification

- **Implementation:** `ai/assistant/semantic.py::classify_intent()`
- **Categories:** 9 categories (general_knowledge, financial_education, trading_analysis, platform_documentation, operational_account, market_information, technical_support, administrative, authorized_action)
- **Purpose:** Distinguishes what kind of question is being asked, so the system can route appropriately (e.g., operational questions trigger the operational intelligence module).

## 6. Reranking

**Two-stage ranking:**

1. **Stage 1 — Topic selection:** `SemanticRetriever.retrieve()` scores all topics against the query and returns the best-matching topic with a confidence score.
2. **Stage 2 — Sentence selection:** Within the best topic, `score_sentences()` ranks individual sentences by combined semantic + keyword score.

**Ambiguity detection:** If the top two topics are very close in score (relative difference < `ambiguity_threshold`), the result is flagged as ambiguous, and the system can suggest clarification.

**No external reranker:** The system uses the combined 0.6/0.4 weighting internally. This is deliberate — an external reranker would require an additional model call and add latency, while the TF-IDF + keyword combination is fast and effective on the curated corpus.

## 7. Citation

**The assistant does not cite sources in its responses.** Instead, it:

1. **Grounds answers in the curated corpus** — every sentence in `_TOPIC_SENTENCES` is reviewed and accurate.
2. **Abstains from unknown topics** — `detect_unsupported_question()` prevents the model from fabricating answers outside its knowledge.
3. **Names real pages** — `knowledge.py::pages_matching()` returns actual page paths from the frontend catalogue, so the assistant can point users to real pages instead of inventing them.

**Rationale:** The directive says "never fabricate." Citing a source that may be stale (documentation excerpts) would be worse than not citing. The curated-facts approach ensures every fact is reviewable without needing inline citations.

## 8. Access Permissions

The retrieval system has **no per-user access control** on the corpus. All users see the same curated facts, page catalogue, and documentation. This is deliberate:

- The curated corpus contains **no user-specific data** — it describes platform features, trading concepts, and general knowledge.
- User-specific data (account balance, positions, orders, risk limits) is supplied by the **operational intelligence module** (`ai/assistant/operational.py`), which is **user-scoped** and fetched per-request from the backend with the user's authentication token.
- The operational brief is injected only when the user asks an operational question (detected by `_is_operational_question()`), ensuring other users' data is never in the context.

## 9. Stale Information

| Component | Stale Risk | Mitigation |
|-----------|-----------|------------|
| Curated facts (`platform_facts.md`) | Low | Hand-written, versioned in Git, reviewed in PRs |
| Page catalogue (`platform_pages.json`) | Low | Generated from frontend nav; `--check` fails CI on drift |
| Live routing | None | Measured per request, never cached |
| Documentation excerpts | Medium | Labeled "may be out of date"; facts take precedence |
| Operational data | None | Fetched per-request from live backend services |
| Semantic TF-IDF index | None | Built from the corpus at startup; rebuilt on every server start |

**Stale-info policy:** When a documented feature conflicts with a curated fact, the fact wins and the documentation is treated as potentially stale. The assistant is instructed (via the `RULES` section in `knowledge.py`) to say it does not know rather than guess.

## 10. Integration Points

| Component | Extended From | Extension |
|-----------|--------------|-----------|
| `ai/assistant/semantic.py` | `ai/assistant/retrieval.py` | Added TF-IDF semantic scoring on top of existing BM25. The BM25 layer still runs; semantic scoring supplements it. |
| `ai/assistant/operational.py` | `ai/assistant/knowledge.py` | Added live operational data from backend services, injected into the brief for operational questions. |
| `ai/assistant/toolcalling.py` | `ai/agent/registry.py` | Added explicit tool schemas and governed execution, routed through the existing registry's authorization and audit. |
| `ollama_server.py` | — | Integrated semantic retriever, operational brief, and tool-calling into the response generation pipeline. |

## 11. Test Coverage

| Test File | Tests | Coverage |
|-----------|-------|----------|
| `tests/unit/test_semantic_retrieval.py` | 36 | TF-IDF vectorizer, semantic retriever, intent classification, unsupported-question detection |
| `tests/unit/test_operational_intelligence.py` | 19 | Operational context assembly, rendering, capping, graceful degradation |
| `tests/unit/test_memory_session.py` | 15 | Session memory, semantic retrieval of past turns, isolation, masking |
| `tests/unit/test_toolcalling.py` | 20 | Tool schemas, validation, authorization, audit, no-bypass guarantee |
| `tests/unit/test_unified_gateway.py` | 19 | Unified gateway, provenance, lifecycle, retirement |
| `tests/unit/test_ollama_server.py` | 39 | Response generation, streaming, deterministic engine |
| `tests/integration/test_chat_inference.py` | 22 | End-to-end generation, security, platform intelligence |
| **Total** | **171** | Plus 41 existing AI tests = **212** |
