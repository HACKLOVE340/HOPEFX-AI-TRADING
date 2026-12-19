# Document 2 — Phase 2: Governing Instructions, Doc Inventory & Conflicts

**Date:** 2026-12-17 · **Status:** Read-only inspection. No instruction file was modified or overwritten.

---

## 1. Instruction Files Found (Precedence Order)

1. **Platform & environment instructions** (Arena Agent Mode system prompt + current branch `arena/7787a2c8-hopefx-ai-trading` + owner's direct session instructions: study first, save raw, hold edits/commits/PRs until approved).
2. **`docs/ai/specs/GROUP4_CONSTITUTION.md`** (T0, 12 Articles, `INV-01…21` — referenced by `AGENTS.md:656`; **not yet read line-by-line** in this pass).
3. **`CLAUDE.md`** (`684` lines, `47,422` bytes — layered in PR `#551`; read lines `1–300` in this pass).
4. **`AGENTS.md`** (`669` lines, `30,320` bytes — read **all** lines `1–669`).
5. **`frontend/src/hub/AGENTS.md`** (`45` lines, `2,777` bytes — read **all** lines `1–45`; governs AI Core head & OwnerPageStage).
6. **`docs/ai/OWNER_DIRECTIVES.md`** (`561` lines, `47,538` bytes — read lines `1–200`, directives `1–27`; directives `28+` not yet read).
7. **`docs/decisions/0081-owner-decisions-d1-d7.md`** (`34` lines — read **all**; dated 2026-12-15, unregistered in `docs/REGISTRY.toml`).
8. **`.github/copilot-instructions.md`** (`294` lines, `9,057` bytes — read **all**; heavily stale, see §2).
9. **`AGENTS-IMPROVEMENT-SPEC.md`** (`10,442` bytes — read lines `1–20`; historical pre-`AGENTS.md` audit stating `AGENTS.md` is missing).

*(No `AGENT.md` or lowercase `agent.md` or `.cursorrules` or `GEMINI.md` or `CODEX.md` files exist within depth 4.)*

---

## 2. Confirmed Conflicts & Staleness Across Instruction Files (8 Items)

| # | Conflict / Drift | Source A | Source B | Resolution / Precedence |
|---|---|---|---|---|
| **C-1** | Sub-agent `Agent` tool mandate | `CLAUDE.md:199–221` ("never do the work yourself — always dispatch a sub-agent" via `Agent` tool) | Arena Agent Mode toolset (no `Agent` tool exposed) | Platform instruction / capability takes precedence; work directly in this session. |
| **C-2** | Solo-owner self-approval scope (financial vs. non-financial) | `OWNER_DIRECTIVES.md:119–124` (ADR 0079/0080, **2026-12-13**): owner may approve their own **live order** & standing limits with fresh TOTP when `HOPEFX_SOLO_OWNER_APPROVALS=on` | `docs/decisions/0081-owner-decisions-d1-d7.md:12–15` (ADR 0081 D1, **2026-12-15**): "fresh TOTP is required for governed self-approval **(non-financial only)**" | **Owner clarification required** (`F-12`): confirm ADR 0081 D1 did not intend to revoke ADR 0079/0080 live-order approval. |
| **C-3** | `DRIFT_BLOCK` code default | `AGENTS.md:252,276` claims code default is **`false`** at `ml/inference_engine.py:120` | `ml/inference_engine.py:131` sets `_DRIFT_BLOCK = os.getenv("DRIFT_BLOCK", "true").lower() == "true"` | Code wins (`AGENTS.md` is stale). |
| **C-4** | `data/` vs. `data_layer/` | `AGENTS.md:185` says `data_layer/ (use this, not data/)` | `CLAUDE.md:127–161` & `AGENTS.md:198` (ADR 0013): `data/` is live runtime streaming/serving; `data_layer/` is market-data access | ADR 0013 / `CLAUDE.md` wins (`AGENTS.md:185` is stale). |
| **C-5** | Installed skill count | `AGENTS.md:32,622` says `55` skills | `CLAUDE.md:231` & `AGENTS.md:600` say `71` skills (`74` entries) | `71` wins (`AGENTS.md:32,622` stale). |
| **C-6** | GitHub Actions workflow count | `AGENTS.md:304` says `19` workflows | `ls -1 .github/workflows/` shows **23** workflows | Disk count (`23`) wins (`AGENTS.md:304` stale). |
| **C-7** | `websocket/manager.py` & `copilot-instructions.md` | `AGENTS.md:199` lists `websocket/manager.py` as legacy; `.github/copilot-instructions.md` cites Python 3.8+, Flask 3.0, FastAPI 0.109, Black 88, flake8, pylint, MongoDB, "Do Not Modify `.env.example`" | `CLAUDE.md:118` (`websocket/` is deleted); `pyproject.toml:35` (`>=3.11,<3.13`), FastAPI only, Black 100 / ruff 120, Postgres/Redis | `CLAUDE.md` + `AGENTS.md` + `pyproject.toml` win; `.github/copilot-instructions.md` needs full refresh or retirement. |
| **C-8** | `brain/llm_agent.py` sandboxing claim | `AGENTS.md:290` says it "runs in a subprocess sandbox" | `brain/llm_agent.py:82–89,588–591`: subprocess only **smoke-tests instantiation**; parent re-imports and `exec()`s in-process (guarded OFF by `LLM_CODE_EXECUTION_ENABLED=false`) | Code wins; update `AGENTS.md:290` so readers don't rely on subprocess containment when enabling the flag. |

*(Also noted: `AGENTS.md:250` says active model is `107 days old` as of `2026-10-11`; on `2026-12-17` it is **174 days old**. `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` §6 also has stale pre-Step-C/D lines for `CLAUDE.md`, `MAX_TOKENS_CEILING`, and guardrails — see `DOC1_01_REPO_AUDIT_TOPICS.md` `T-22`.)*

---

## 3. Document Inventory & Case-Insensitive Search (`"ai"` / `"a high"`)

- **Corpus size:** `1,100` files in `docs/` (`457` files in `docs/ai/`), plus root docs (`README.md`, `ARCHITECTURE.md`, `AI_CONCERNS_AUDIT.md`, `CHANGELOG.md`, `CONTINUATION_HANDOFF_PROMPT.md`, `CONTRIBUTING.md`, `DEPLOYMENT.md`, `UNFINISHED_WORK.md`), `audit/`, `audit-2026-10/`, and `docs/decisions/`.
- **Search for `"a high"` / `"a-high"` / `"a_high"` filenames (depth ≤ 4):** **0 matches** (the phrase appears to be voice-to-text for `"AI"`).
- **Pre-existing unregistered files on disk (flagged by `scripts/docs_registry.py --check`):**
  1. `docs/ai/ASSISTANT_LOCAL_MODEL.md` (read lines `1–20`; dated 2026-12-14, local Ollama/GGUF assistant spec)
  2. `docs/decisions/0081-owner-decisions-d1-d7.md` (read all `34` lines; dated 2026-12-15)
  *(Plus our 3+ new untracked files under `docs/ai/research/2026-12-17/`.)*
- **Key documents read vs. not yet read:**
  - **Read (full or partial):** `CLAUDE.md` (1–300), `AGENTS.md` (full), `frontend/src/hub/AGENTS.md` (full), `.github/copilot-instructions.md` (full), `docs/ai/OWNER_DIRECTIVES.md` (1–200), `docs/decisions/0081-owner-decisions-d1-d7.md` (full), `docs/ai/MASTER_OUTSTANDING.md` (1–160), `UNFINISHED_WORK.md` (full), `AGENTS-IMPROVEMENT-SPEC.md` (1–20), `docs/ai/ASSISTANT_LOCAL_MODEL.md` (1–20), `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` (full), `docs/REGISTRY.toml` (1–25 + `2026-11-27` sample).
  - **Referenced / grep-inspected only (not read end-to-end):** `docs/ai/specs/` (Groups 1–4), `ARCHITECTURE.md` (67 KB), `AI_CONCERNS_AUDIT.md` (210 KB), `docs/audit/CORRECTION_REGISTER.md`, `docs/ai/HANDOVER_2026-12-04.md`, `docs/ai/MODEL_CATALOGUE.md`, `docs/audit/AI_CORE_JOB_RUNNER_INTEGRATION_2026-10-10.md`, `docs/ai/CLAUDE_ROUTING.md`, `docs/HARDENING_BACKLOG.md`, `CONTINUATION_HANDOFF_PROMPT.md`.
