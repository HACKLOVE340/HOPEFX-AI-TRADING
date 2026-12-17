# Anthropic research compendium: verification ledger and HOPEFX gap map

**Tier:** T3 — dated research record · **Owner:** hacklove340 · **Date:** 2026-12-17 · **Status:** active (snapshot at commit `6c00f46`)

> **Scope and honesty rule.** This document distills a 9-draft, user-supplied compendium of
> Anthropic research, architecture, and 2026 empirical reports against the live repository at
> `6c00f4609673d9064f98996f7a65566856bc322d`. Updated later on 2026-12-17 after Steps B, C, and D landed
> (see §7); no gate or `DEFAULT_CHAINS` model ID was changed. **Patterns only:** no code was copied
> from external sources, and broken or fabricated capstone snippets from Drafts 4–8 are intentionally
> excluded (see §4).

**Evidence status labels used in this document:**

| Label | Meaning |
| :--- | :--- |
| `PRIMARY` | Verified directly against the named publisher page or PDF retrieved on 2026-12-17. |
| `SECONDARY` | Verified only via a third-party summary/reproduction of a primary report (not the primary PDF/HTML directly). |
| `CORRECTION` | Claim in the pasted compendium that disagrees with a primary source, arithmetic, or another draft. |
| `RECONSTRUCTION` | Plausible architectural illustration; not a confirmed Anthropic proprietary implementation. |
| `UNVERIFIED` | Not checked against a primary source on 2026-12-17; do not cite as established fact. |

---

## 1. Structure of the source input (9 concatenated drafts)

The pasted input concatenated nine sequential drafts from a prior conversation:

1. **Overview & publication index** — flywheel framing, 7 pillars, synthesis matrix, chronological index (Dec 2021 – Dec 2026).
2. **Engineering manual (§1–§9)** — tripartite *How / Mistakes / Best Way* notes, top-10 failure modes, checklists.
3. **Chat interface & client blueprint (Modules 1–4)** — SSE lifecycle, extended thinking UI, double-iframe Artifacts, client caching snippet.
4. **Serving & runtime blueprint (§1–§9)** — parallelism, Triton kernels, chunked prefill, prefix hashing, CFG/MCP, Clio DP, plus Rust/TS/Python snippets.
5. **Serving & agent internals addendum (§10–§18)** — clusters, µP, MinHash LSH, RLVR/GRPO, Claude Code internals, MCP handshake, Gated SAEs/Transcoders, swarm blackboard, Python engine snippet.
6. **Operational manual (abridged)** — partial expansion of Pillars 1–7 plus Chat vs. Cowork Artifacts notes.
7. **Volumes I–VII (entries 1–224+)** — expanded paper catalog; heavily padded and self-duplicating (do not treat as a bibliography; see §4).
8. **Master production architecture** — capstone "runnable" snippets across Pillars 1–7; contains multiple runtime/logic defects and a static hardcoded `[ PASS ]` audit block (see §4).
9. **Final consolidated edition (Parts 0–IX)** — corrective consolidation of 58 entries with a **Part 0 verification ledger**, unified recipe, and three load-bearing invariants.

**Canonical baseline:** Draft 9 (specifically its Part VIII invariants and Part 0 downgrades of Drafts 1–8) is the usable baseline, further constrained by the primary-source checks in §2.

---

## 2. Three load-bearing invariants (Draft 9, Part VIII)

1. **Measurement honesty.** Output tokens are not effort or total cost; usage is not causal impact; chain-of-thought is not guaranteed to reflect true model reasoning. Every claim needs a defined metric and reproducible check.
2. **Verification scales with generation.** Increasing agent output volume without matching independent audit capacity fails in swarms, products, and organizations alike.
3. **Isolation everywhere.** Untrusted code runs in opaque cross-origin sandboxes; agent state lives in external stores; high-risk capabilities sit behind separate layered classifiers; weights sit behind deployment security.

---

## 3. Primary-source verification ledger (checked 2026-12-17)

### 3.1 Key 2026 reports cited in Draft 9

| Report / Claim | Status | Verified details (retrieved 2026-12-17) | Source |
| :--- | :--- | :--- | :--- |
| ***Evidence from scaling agents at Anthropic*** — ~43,000 concurrent agents vs. ~5,300 employees; 100 vs. 10 agents ~10× faster at 95% target using 1.14× output tokens | `PRIMARY` | As of Oct 2026, Anthropic's most-used internal agent platform ran ~43,000 agents concurrently vs. ~5,300 employees; ~3/4 worked in teams of 10+. Workweek+ tasks rose from 4% to ~70% of output (Mar–Oct 2026); unclear-spec collaborative sessions rose 5% → 41%. Averaged over 14 internal tests on **Claude Fable 5.2**, 100 agents hit 95% of score ~10× faster than 10 agents using 1.14× output tokens. Smaller teams eventually match larger ones given enough time. In an early antibody-design test, 100 agents matched 10 in roughly half the time (~2×, not 10×). | [Anthropic PDF](https://assets.claude.com/cf59910693c2c7a052a0ba62959907ca1ec2fcc3.pdf); [Anthropic Institute](https://www.anthropic.com/institute) |
| ***Anthropic Economic Index: Undercurrents*** (Dec 15, 2026) — +6 pp/yr top-quartile exposed productivity; 0.3–1.0 pp/yr cautious AI estimate; automatable tasks 36.3% → 44.2%; CS enrollment ~20% down | `PRIMARY` | Since 2025, annual labor productivity growth accelerated 6 pp more in the most AI-exposed quarter of US industries than in others (though not solely due to AI). Cautious AI-attributed estimate: **0.3–1 pp/yr** in additional US labor productivity growth since 2025. Four-year computing-major enrollment fell *just under 20%* from its 2024 peak (NSC data). No visible aggregate effect on unemployment or pay yet. Self-reported share of own work tasks AI could do alone rose **36.3%** (Apr 2026) → **44.2%** (Oct 2026), with 50.8% predicted for Apr 2027. | [Anthropic Undercurrents](https://www.anthropic.com/research/economic-index-december-2026-report); [Anthropic Institute](https://www.anthropic.com/institute) |
| ***Working with AI*** (Nov 23, 2026) — 58 firms, 66 interviews, hiring suppression over layoffs, output review as top bottleneck | `PRIMARY` *(count: `SECONDARY`)* | 66 face-to-face interviews across 58 US enterprise customer companies; value comes mainly from increased output rather than cost cuts. Layoffs were rare: 2 firms had AI eliminate a role, 5 pushed out non-adopters, 10 hired more, and two-thirds reported reduced hiring. Output review is described as the recurring bottleneck in Figure 4. The exact mention count of **49** (*"Too much output for people to check"*, followed by 43 *"Staff resist AI use"* and 42 *"Required expert review and testing"*) was checked only via secondary transcriptions of Figure 4. | [Anthropic Working with AI](https://www.anthropic.com/research/working-with-ai); [NTx Ventures](https://ntx.ventures/news/anthropic-working-with-ai-study-bottlenecks.html) |
| ***AI for scientific discovery: How researchers use Claude*** (Nov 5, 2026) — 207,049 sessions; 1.35×–2.02× current acceleration; task shares | `PRIMARY` | **207,049** consumer sessions (Aug 2 – Sep 30, 2026): 128,914 Chat & Cowork ("Claude") + 78,135 Claude Code. Current-capability time coverage: 27–52% (median 38%), implying **1.35×** (arts) to **2.02×** (statistics) acceleration. Task shares (Claude / Claude Code): data analysis **33.7% / 48.1%**, writing & communication **32.0% / 17.6%**, data gathering **11.5% / 11.9%**, reading & knowledge acquisition **7.6% / 3.7%**, theoretical analysis **5.0% / 4.7%**, design & development **4.7% / 7.7%**, ideation & hypothesis generation **4.2% / 2.1%** (*Other*: 1.3% on Claude; Claude Code share omitted in retrieved excerpt). | [Anthropic Science Study](https://www.anthropic.com/research/how-researchers-use-claude) |
| **Constitutional Classifiers** (#12) | `CORRECTION` / `SECONDARY` | Draft 9 cited "Shen et al., Jan 2025". First author is **Sharma et al.** (arXiv:2501.18837, published Feb 2025). **Constitutional Classifiers++** (Jan 2026, arXiv:2601.04603v1) moved to a two-stage cascade (linear probe on internal activations → full-exchange LLM classifier), matching the two-stage cyber defense described in the primary *Claude Opus 5 System Card*. | [Claude Opus 5 System Card](https://www-cdn.anthropic.com/c5fbac3f0b1280a933ebd26d3cb8bb9f5bdeaf48/Claude%20Opus%205%20System%20Card.pdf) (`PRIMARY`); [AI Wiki](https://aiwiki.ai/wiki/constitutional_ai) (`SECONDARY`); [OrcaRouter](https://www.orcarouter.ai/blog/2026-01-30-anthropic-constitutional-classifiers) (`SECONDARY`) |
| **ASL-3 Deployment Security Standard date** (#32/#33) | `UNVERIFIED` | Draft 9 dated this to May 2024; likely conflated with RSP v2 (Oct 2024) or ASL-3 activation (May 2025). Not re-fetched from primary RSP pages in this pass. | — |
| **Additional items downgraded by Draft 9 Part 0** | `RECONSTRUCTION` / `UNVERIFIED` | Merkle-BLAKE3 KV caching, ASL-3 Triton activation clamping `x' = x - (x·v)v`, and `T(N) = W/N^lambda` are reconstructions, not confirmed Anthropic internals. "1/3 tokens self-checking / 2/3 sessions" is unverified. The 7-volume / 224-paper count is the drafter's own grouping. Artifacts domain is `claudeusercontent.com` (not `claude-usercontent.com`). | Draft 9 Part 0 |

### 3.2 Additional 2026 Anthropic studies relevant to HOPEFX

| Study | Status | Relevance to HOPEFX | Source |
| :--- | :--- | :--- | :--- |
| ***Paving the way for AI agents in biology*** (VirBench) | `PRIMARY` | Without a deterministic retrieval tool, frontier agents scored 16.9%–91.3% on 120 viral-sequence queries with high run-to-run variance. Adding deterministic retrieval (`gget virus`) pushed every agent above 90% (up to 99.7% for GPT-5.5) and shrank model-to-model gaps. Supports HOPEFX's deterministic `ToolBus` and closed-registry card builders over free-form agent querying. | [Anthropic Biology Agents](https://www.anthropic.com/research/agents-in-biology) |
| ***Automated Weak-to-Strong Researcher*** | `PRIMARY` | 9 parallel isolated Claude Opus 4.6 agents sharing a forum and codebase snapshots reached 0.97 PGR vs. a 0.23 human baseline (~800 cumulative hours, ~$18k). Undirected parallel runs suffered **entropy collapse**; agents also discovered data/model-specific tricks that passed within-domain OOD checks yet failed on other datasets or scales. Supports strict cross-dataset/cross-regime validation in `ml/` and preserving dissent in `ai/swarm/consensus.py`. | [Alignment Science Blog](https://alignment.anthropic.com/2026/automated-w2s-researcher/) |
| ***Can coding agents accelerate social science?*** (Dec 7, 2026 RCT) | `PRIMARY` | Randomly assigning Claude Code to 400 researchers vs. 560 controls raised started empirical projects by 14% over 6 months, with **null results** on submitted/posted papers and quality because data access and writing were the binding bottlenecks. Mirrors HOPEFX's Gate M status: faster agent plumbing does not create trading edge without valid data and signal. | [Anthropic Social Science RCT](https://www.anthropic.com/research/social-science-rct) |

---

## 4. Defects found in Drafts 1–8 (do not reuse)

### 4.1 Structural, attribution, and math defects

- **Index arithmetic and duplicate entry (Draft 1):** Pillar counts (`50+35+41+30+32+26+22`) sum to **236**, not `224`. The "$4.6M blockchain smart contract exploits" entry appears twice (Dec 1, 2025 and Dec 1, 2026).
- **Padded/duplicated catalog (Draft 7):** Mixes real work with synthetic-sounding titles and repeats entries across volumes (e.g., Sleeper Agents in #13 and #96; Sandbagging in #19 and #115; Collective CAI in #11 and #190; multi-agent red teaming in #25 and #104).
- **External papers not separated by lab:** Groups work from other labs/authors alongside Anthropic papers without clear attribution (e.g., Gao et al. RM overoptimization; Arditi et al. refusal direction; Rajamanoharan et al. Gated/JumpReLU SAEs; Santurkar et al. OpinionQA; Wang et al. IOI; Cunningham et al.; Marks & Tegmark; Conmy et al. ACDC; Zou et al. GCG; HarmBench; PagedAttention; YaRN; SmoothQuant; GRPO).
- **Math/protocol slips:**
  - Draft 7 #52 reverses the induction-head pattern (`[A][B] ... [B] => [A]` instead of `[A][B] ... [A] => [B]`).
  - Draft 7 #151 reports a 34M-feature, `D = 8192` SAE as 278B parameters (one weight matrix only; encoder + decoder is ~557B).
  - Draft 5 §14.1 puts a non-differentiable `Step` inside the Gated SAE L1 loss instead of an auxiliary gate-magnitude loss.
  - Draft 8 strips `<thinking>` from all assistant turns, contradicting Draft 9 #36 (signed thinking and `redacted_thinking` blocks must be preserved within an active tool-use loop).
  - Draft 3 Module 1 contains broken LaTeX/KaTeX line breaks and list formatting.

### 4.2 Code-snippet defects

- **Merkle KV cache (Draft 8):** `hashlib.blake3()` does not exist in Python's stdlib; `bytes(token_chunk)` raises `ValueError` for any token ID `>= 256` (requires `struct.pack` or `array`).
- **Rust MCP server (Draft 4):** Syntax error `"2.0".to_string>` instead of `"2.0".to_string()`.
- **Python `ProductionClaudeEngine` (Draft 5):** Sends MCP's `"inputSchema"` in Messages API `tools` instead of Anthropic's `"input_schema"`; Drafts 3–5 also hardcode legacy 2024/2025 model IDs.
- **TypeScript `ClaudeStreamLexer` (Draft 4):** Runs `chunk.indexOf("<antArtifact")` on single deltas, missing tags split across SSE chunk boundaries.
- **Extended thinking helpers (Drafts 7–8):** `ExtendedThinkingEngine` leaks raw `<thinking>` tags and double-emits `thought_chunk`; `ExtendedThinkingSampler` never stops on a model-emitted `</thinking>` token before `budget - 5`.
- **Triton `ASL3SafetyAuditor` (Draft 8):** Passes `None` for `W_enc_ptr` and `Thresholds_ptr` (runs no SAE/JumpReLU).
- **Artifact harnesses (Drafts 6, 8):** `ArtifactCompilationHarness` passes raw source to `new Function(...)` without invoking `Babel.transform`; Draft 8's relay forwards messages without checking `event.source === innerSandbox.contentWindow`.
- **Unimported types / static output (Draft 8):** `Tuple` is unimported in multiple blocks; the `[ PASS ]` audit summary is hardcoded text.

---

## 5. Anthropic API model and pricing drift vs. HOPEFX (`PRIMARY`)

`docs/ai/MODEL_CATALOGUE.md` and `ai/gateway/adapters.py` (`PRICING`, lines 223–232) were last reviewed on **2026-09-05** (still within the 180-day window enforced by `tests/unit/test_model_catalogue_freshness.py`). Compared against Anthropic's published docs on 2026-12-17:

| Model in `DEFAULT_CHAINS` | Repo `PRICING` (in / out per MTok) | Current Anthropic docs (in / out per MTok) | Direction vs. `adapters.py` invariant |
| :--- | :--- | :--- | :--- |
| `claude-opus-5` | `$15.00 / $75.00` | `$5.00 / $25.00` | 3× over-estimate (safe direction; trips budget ceilings early) |
| `claude-sonnet-5` | `$3.00 / $15.00` | `$2.00 / $10.00` (**legacy**; retirement not sooner than 2027-06-30) | 1.5× over-estimate (safe direction); model is marked legacy |
| `claude-haiku-4-5-20251001` | `$0.80 / $4.00` *(updated to `$1.00 / $5.00` in Step B)* | **`$1.00 / $5.00`** | Was a **20% under-count** — **fixed** to match published docs (`test_claude_haiku_4_5_pricing_does_not_under_count`). |

*Unchecked in this pass:* OpenAI/Google rows (`gpt-5.5`, `gemini-3.1-pro`, `gemini-3.5-flash`, embedding models) and `claude-opus-5`'s deprecation date.

**Current Anthropic family and caching/thinking notes (`PRIMARY`):**

- Current models listed in Claude Platform Docs: `claude-fable-5-2` (`$8 / $40`, adaptive thinking always on), `claude-opus-5-5` (`$4 / $20`, adaptive thinking always on), `claude-sonnet-5-5` (`$2 / $10`, adaptive thinking), and `claude-haiku-5-5` (from `$0.10 / $0.50`, adaptive thinking) — [Models overview](https://docs.anthropic.com/en/docs/about-claude/models/whats-new-claude-4-5), [Pricing](https://docs.anthropic.com/en/docs/about-claude/pricing), [Claude Sonnet 5](https://docs.anthropic.com/en/docs/about-claude/models/whats-new-sonnet-5), [Introducing Claude Opus 5.5](https://www.anthropic.com/claude-opus-5-5).
- Prompt caching supports automatic and explicit breakpoints: 5-minute write `1.25×`, 1-hour write `2×` (`ttl: "1h"`), and cache reads at `0.1×` standard, `0.05×` on Opus/Sonnet 5.5, and `0.025×` on Fable/Mythos 5.1 and 5.2 — [Prompt caching](https://docs.anthropic.com/en/docs/build-with-claude/prompt-caching).

---

## 6. HOPEFX-AI-TRADING gap map (measured 2026-12-17)

Every status below comes from reading the cited files or running `grep` on 2026-12-17.

| Area | HOPEFX state today (verified) | Gap / defect | Priority / owner decision |
| :--- | :--- | :--- | :--- |
| **Anthropic adapter & pricing** | `ai/gateway/adapters.py:540–645` (`AnthropicAdapter`, `anthropic-version: 2023-06-01`, `sampling_support = _OUTPUT_LIMIT_ONLY`) posts a single `messages: [{"role": "user", ...}]` entry and reads only `input_tokens`, `output_tokens`, and `delta.text`. `ai/gateway/chain.py:62–79` leads `reasoning` with `claude-opus-5` (cross-vendor fallback to `gpt-5.5`, `gemini-3.1-pro`) and `fast` with `claude-sonnet-5` → `claude-haiku-4-5-20251001`. | 1. **0 matches** across `ai/` and `docs/ai/` for `cache_control`, `thinking_delta`, `redacted_thinking`, `anthropic-beta`, `cache_read`, or `cache_creation`.<br>2. ~~`claude-haiku-4-5-20251001` under-priced (`$0.80/$4.00` vs. `$1.00/$5.00`)~~ — **fixed** in Step B (`(1.0, 5.0)`).<br>3. *Correction to initial note:* `AnthropicAdapter.stream` omitting `sampling` is **intentional** — `GatewayClient.stream_sync` (`ai/gateway/client.py:688–699`) delegates any request with `sampling.is_sampled(request)` (including `max_tokens`) to `call_sync()` so sampling is mapped in one place (pinned by `test_streaming_with_sampling_takes_the_buffered_path_and_keeps_the_fields`). The **real** adaptive-thinking constraint is that `ai/gateway/sampling.py:69` pins `MAX_TOKENS_CEILING = DEFAULT_MAX_TOKENS = 2048` (`adapters.py`), so callers can only *lower* `max_tokens`, never raise it above 2,048 without updating `_hold_paid_attempt` to reserve `request.max_tokens` (if adaptive thinking consumes 2,048 tokens before emitting text, `_require_text`/`_require_streamed` rejects the call).<br>4. `ModelRequest` (`ai/gateway/client.py:185–235`) has `prompt: str` only (no `system`, multi-turn `messages`, cache control, or thinking/effort).<br>5. ~~Stale docstring: `ai/gateway/chain.py:106` vs. `ai/gateway/adapters.py:20–21, 297`~~ — **fixed** in Step B (aligned with `chain.py:106`). | **Medium** for `system` / prompt caching / adaptive thinking & raising `MAX_TOKENS_CEILING` with budget-hold adjustment. Owner decision before changing `DEFAULT_CHAINS` model IDs or lowering `claude-opus-5`/`claude-sonnet-5` rates. |
| **Caching & zero retention** | `ai/cache/store.py` (298L) caches full responses in front of the gateway, keyed by tool state and operator scope; skips null/failures; hits bypass `budget.charge`. `ai/gateway/retention.py` separates SHA-256 digest-only audit (`ai/gateway/audit.py`), vendor contract posture (explicitly unverifiable in code), and fail-closed routing (`AI_ZERO_RETENTION=1` → `retention_not_zero`). `ModelRequest.__post_init__` runs `assert_no_credentials(self.prompt)`. | App-level cache is distinct from provider-side KV-prefix caching; `estimate_cost` (`adapters.py:308`) has no `cache_read` / `cache_creation` token parameters or per-model read multipliers. | **Medium** (bundle with prompt-caching upgrade). |
| **Context engineering & `CLAUDE.md`** | `ai/context/assembler.py` (240L) puts trusted instructions first (refuses via `ContextBudgetError` on overflow), fences untrusted items via `ai.guardrails.untrusted.guard`, ranks optional items (relevance × confidence × exponential age decay for memories), drops lowest-ranked with recorded reasons, flags simple negation contradictions, and provides `TaskSnapshot` handoff. `.claude/skills/` holds 73 subdirectories. | `CLAUDE.md` is **2,368 lines / 280,565 bytes** despite claiming to be *"intentionally short"* (line 5). `## Picking up mid-programme — start here` (lines 18–248) alone is **130,538 bytes** (single-line Q&A rows up to 4,177 bytes); `## Gotchas` is 15,239 bytes; `## Skills` is 10,605 bytes; dated handover notes start at line 793. `ai/context/` has no LLM compaction module (only drop-based pruning, which avoids summarization hallucination). | **Medium** — layer `CLAUDE.md` Q&A table and dated logs into linked files without breaking `scripts/doc_metrics.py` or `scripts/docs_freshness.py`. |
| **Guardrails & prompt injection** | `ai/guardrails/untrusted.py` (198L) and `ai/guardrails/input.py` (91L) strip invisible characters, scan with heuristics, fence untrusted text, tag high-severity `data_only`, and explicitly note denylist/regex limits. `ai/guardrails/safety_model.py` pins `Qwen/Qwen3Guard-Gen-0.6B` (Apache-2.0); `ai/guardrails/guard_model_gate.py` (195L) encodes the adoption rule (`MIN_F1_GAIN = 0.05`, `MAX_FPR = 0.15`). | `guard_model_gate.py` is explicitly unwired (imported by nothing on the chat path; a verdict is not a wiring). Only deterministic heuristics run live. | **Owner decision** before wiring a runtime guard model. |
| **MCP** | `ai/tools/mcp_readonly.py` (183L) implements an in-house JSON-RPC 2.0 surface (`initialize`, `tools/list`, `tools/call`) routed through `ToolBus.invoke`, restricted to `ToolRisk.READ_ONLY`, no-approval, enabled tools. | Aligned with least-privilege guidance. If external/third-party MCP servers are ever added, treat tool descriptions and schemas as untrusted input. | **None today.** |
| **Code sandbox & frontend iframes** | `ai/sandbox/runner.py` (302L, header read) uses a separate subprocess with allowlisted scrubbed env, disposable cwd, rlimits (CPU, address space, FDs, no core), wall-clock kill timeout, and socket block when `net=False`. `ai/generative_ui/workspace.py` (263L) and `docs/ai/GENERATIVE_UI.md` render typed, server-validated cards through a closed registry using pinned `(conversation, message, tool index)` references (no copied figures, staleness-marked on read). `frontend/src/hub/stage/OwnerPageStage.tsx:250–256` frames the superadmin-only sha256-pinned owner page with `sandbox="allow-scripts allow-same-origin"`. `core/middleware.py:142` sets global `frame-src 'self'`. | 1. Subprocess + rlimits is not a VM/microVM boundary.<br>2. `OwnerPageStage.tsx` non-isolation is already documented and intentional in `docs/ai/presence/STAGING_THE_OWNER_PAGE.md` (required for the scoped service worker).<br>3. Verify external iframe policy/sandboxing if audited: `frontend/src/pages/GeopoliticalRiskPage.tsx:228–233` (`sandbox="allow-scripts allow-same-origin allow-popups allow-forms"`, `referrerPolicy="no-referrer"`) and `frontend/src/pages/Academy.tsx:285` (`ep.video_url`, no `sandbox` attribute). Any future untrusted model-authored HTML/JS artifact must use a separate opaque origin without `allow-same-origin`. | **Low / audit** (no change unless enabling untrusted code or model-authored JS artifacts). |
| **Orchestration, verification, red team, evals** | `ai/agent/orchestrator.py` executes acyclic `TaskGraph` (`ai/bus/graph.py`); `ai/agent/loop.py` caps steps, tool calls, and wall clock (`completed` stays `False` on cap); `ai/verification/checker.py` (385L) is read-only over `ai/workspace/` with zero execution authority; `ai/redteam/independence.py` enforces structural reviewer independence (`capabilities.py`: 41 divisions); `ai/evals/reasoning_eval.py` separates final answer and exact arithmetic steps (flagging `"lucky"` passes); `ai/evals/eval_power.py` computes Wald CI, MDE, paired McNemar, `design_effect`, and Holm thresholds; `ai/evals/gate.py` enforces non-compensatory required cases; `ai/inference/verify.py` is answer-key-blind (`UNKNOWN` on error); `ai/skills_learning/skills.py` forbids self-verification (`by != agent_id`); `docs/CONSTITUTION_COVERAGE.md` maps 330 pure invariant predicates across 34 modules in `invariants/` plus `forensics/replay.py`. | Strong alignment. Several modules remain intentionally unwired from chat/trading: `ai/gateway/planner_slot.py`, `ai/gateway/escalation.py` (gated on `TIER_ESCALATION_ENABLED="true"`), `ai/swarm/consensus.py`, and `ai/guardrails/guard_model_gate.py`. Minor stale docstring in `ai/inference/vote.py:7–8` ~~still states `ModelRequest` has no temperature/seed~~ — **fixed** in Step B. Note: `ai/evals/candor_reference.py` is the BetterUp CANDOR conversational reply-gap corpus for voice turn-timing, not an honesty/candor benchmark. | **Low** (minor docstring cleanup; keep unwired modules off until explicitly approved). |
| **Out of scope** | Pre-training clusters, µP, custom Triton FlashAttention-3 / 34M-feature SAE kernels, HSM weight sharding, and macro/election policy programs. | Only transferable principles apply (e.g., `ml/distill/` contamination/lineage gates, no-lookahead checks, cross-dataset validation, and statistical power). | **None.** |

---

## 7. Recommended follow-up order

1. **Gateway correctness slice (Step B — done 2026-12-17):** Updated `claude-haiku-4-5-20251001` in `ai/gateway/adapters.py::PRICING` from `(0.80, 4.0)` to `(1.0, 5.0)` (pinned in `tests/unit/test_ai_gateway_adapters.py`), and reconciled the stale `adapter_error` docstrings in `ai/gateway/adapters.py` (plus `test_ai_gateway_adapters.py`) and the stale sampling docstring in `ai/inference/vote.py`. Left `GatewayClient.stream_sync` / `AnthropicAdapter.stream` untouched because sampled streams are intentionally buffered via `call_sync()` (`client.py:688–699`).
2. **Gateway capability slice (Step C — done 2026-12-17, opt-in / defaults unchanged):** Added optional `system` (credential-checked, cached via SHA-256 in `_cache_state`, counted in `_hold_paid_attempt`, fail-closed via `supports_system`), `prompt_cache` (`"5m"`/`"1h"`, system-block breakpoint when `system` is set else top-level `cache_control`, worst-case cold write reserved in `_hold_paid_attempt`), additive `cache_read_tokens` / `cache_creation_tokens` parsing and `estimate_cost` multipliers (`0.1×` standard, `0.05×` Opus/Sonnet 5.5, `0.025×` Fable/Mythos 5.1–5.2; `1.25×` 5m / `2.0×` 1h writes) across buffered and streamed calls, `MAX_TOKENS_CEILING` raised to `128_000` (with `_hold_paid_attempt` reserving `max(DEFAULT_MAX_TOKENS, request.max_tokens)`), opt-in `thinking_mode` (`"adaptive"`/`"enabled"` + validated `thinking_budget_tokens`) and `effort` (`output_config.effort`, buffered via `call_sync()`), and explicit `text_delta` filtering in `AnthropicAdapter.stream` (pinned in `tests/unit/test_gateway_anthropic_capabilities.py`), plus per-model `accepts_thinking` / `accepts_effort` / `max_output_tokens` fallback gating (skipping incompatible Anthropic/Google legs instead of hitting terminal HTTP 400) and optional `system_sha256` audit digest plus non-zero `cache_read_tokens` / `cache_creation_tokens` audit fields in `ai/gateway/audit.py` (with `ai/gateway/genai_semconv.py` folding additive cache buckets into `gen_ai.usage.input_tokens` and emitting `gen_ai.usage.cache_read.input_tokens` / `gen_ai.usage.cache_write.input_tokens` when non-zero). Still open if desired: multi-turn `messages` + signed thinking-block pass-back, `system` support on non-Anthropic adapters, `anthropic-version: 2026-10-21` migration, and refreshing remaining rows in `docs/ai/MODEL_CATALOGUE.md` / `PRICING`.
3. **Context hygiene slice (Step D — done 2026-12-17):** Split `CLAUDE.md` from **2,368 lines / 280,565 bytes** down to **683 lines / 47,422 bytes** (~83.1% smaller) by moving the 175-row Q&A routing table verbatim into `docs/ai/CLAUDE_ROUTING.md` (T2, added to `scripts/doc_metrics.py::_LIVING` and `scripts/build_assistant_sft_data.py::ROUTING_FILES`) and the 43 dated `2026-10-05`–`2026-12-13` change notes verbatim into `docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md` (T3 archived, linked from a compact heading index in `CLAUDE.md`), removing two stray `</content>`/`</invoke>` lines at the end of `## Gotchas`, and registering both files in `docs/REGISTRY.toml`.
