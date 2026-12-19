# What the repo's Claude and Anthropic material asks of HOPEFX, and what is built

**Tier:** T3 — dated research record · **Owner:** hacklove340 · **Date:** 2026-12-19
**Snapshot:** main at `fd7b9da`. Every status below was checked by reading or
grepping the code on that tree, not taken from a document. Where a document
claimed something runs, the check was whether anything outside tests calls it.

## Why this file exists

The owner asked (2026-12-19, voice) that the Claude and Anthropic material in
the repository be used for the whole application, not only the assistant's
behaviour rules. Draft PR #555 already turned the behaviour rules into the
assistant's character file, prompt, training examples and eval questions; this
file covers everything else.

## Sources read

About 110 documents mention Anthropic, Claude, constitutional rules, red teams,
model cards or the related terms (`grep -rliE` over `docs/`, `.claude/`,
`AGENTS.md`, `CLAUDE.md`). These 22 carry the ideas; the rest cite them:

| Document | What it contributes |
|---|---|
| `docs/ai/research/ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` | The verified Anthropic research ledger, three invariants (measurement honesty, verification scales with generation, isolation everywhere) and the gateway gap map |
| `docs/ai/AI_OPERATING_SYSTEM.md` | AI-layer rules: no trade authority, honest "I don't know", independent verification, data curation |
| `docs/ai/CHAT_CONTRACT.md` | What a chat answer must carry |
| `docs/ai/specs/GROUP4_CONSTITUTION.md`, `docs/CONSTITUTION_COVERAGE.md` | The platform constitution and its invariant coverage |
| `docs/AI_PROVIDER.md`, `docs/ai/MODEL_CATALOGUE.md` | Provider and model choices |
| `docs/decisions/0062-*.md`, `docs/decisions/0063-*.md` | AI-authored PR bounds; local red-team attack model (proposed) |
| `docs/audit/RED_TEAM_MASTER_SPEC.md`, `docs/audit/AI_CORE_SPEC.md`, `docs/audit/AI_CORE_REMAINING.md` | Red-team and AI Core plans |
| `docs/ai/research/2026-11-26/CAPABILITY_GAP_ANALYSIS.md` | AI capability gaps A-01 to A-11 |
| `docs/ai/OWNER_DIRECTIVES.md` | The owner's standing rules for the app and the AI |
| `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md`, `docs/frontend/CAPABILITY_MAP.md` | How every page must behave |
| `docs/ai/AI_HUB_REMAINING_PLAN.md`, `docs/ai/AI_UNIFICATION_AUDIT.md`, `docs/ai/REFERENCE_UTILIZATION.md` | AI hub plan and reference use |
| `docs/ai/presence/OWNER_PAGE_VOICE.md`, `docs/ai/presence/OWNER_REQUEST_2026-12-01_ACTION_SCOPE.md`, `docs/ai/presence/research/R01-R99` | Presence behaviour and its research |
| `docs/audit/plans/2026-12-07-generative-ui-audit.md` | Generative UI rules |

## Count

55 distinct ideas (32 about the AI system, 23 about the application; the iframe
item appeared in both lists and is counted once).

| | Built before this PR | Partly built | Missing |
|---|---:|---:|---:|
| AI system | 11 | 9 | 12 |
| Application | 13 | 6 | 4 |
| **Total** | **24** | **15** | **16** |

This PR builds or fixes 6 of them (marked **this PR**). 11 more are safe to
build next (marked *next*). The rest need the owner (marked **owner**) or are
off on purpose.

## AI system

| # | Idea | Source | Status on `fd7b9da` | Evidence | Next step |
|---|---|---|---|---|---|
| A1 | Prompt caching, `system` field, cache-token costing, adaptive thinking | GAP_MAP §7 | Built (opt-in) | `ai/gateway/adapters.py` cache multipliers; Anthropic `supports_system` | — |
| A2 | Multi-turn `messages` with signed thinking blocks passed back | GAP_MAP §7 | Missing | every adapter sends one user message | needs a live API key to verify |
| A3 | `system` on non-Anthropic adapters | GAP_MAP §7 | Missing | base class `supports_system=False` | needs vendor keys |
| A4 | `anthropic-version: 2026-10-21` | GAP_MAP §7 | Missing | still `2023-06-01` | changes API behaviour; test with a key |
| A5 | Refresh `PRICING` / model IDs (Opus 5 priced 3× high, Sonnet 5 legacy) | GAP_MAP §5 | Partly (Haiku fixed) | `adapters.py` PRICING | **owner** (GAP_MAP says so) |
| A6 | Catalogue said "the `reasoning` role decides trades" | MODEL_CATALOGUE vs AI_OPERATING_SYSTEM | Contradiction | `docs/ai/MODEL_CATALOGUE.md` | **this PR**: wording now matches the no-trade rule |
| A7 | Split `CLAUDE.md` for context hygiene | GAP_MAP §7 Step D | Built | `docs/ai/CLAUDE_ROUTING.md` | — |
| A8 | Summarise long context instead of dropping | GAP_MAP §6 | Missing on purpose | drop-based pruning avoids summary hallucination | — |
| A9 | Jailbreak screening on live chat input | CAP_GAP A-02 | Partly (denylist screen on every prompt) | `ai/gateway/client.py` `screen_input`; `ai/redteam/jailbreak.py` has no chat caller | *next*: log-only score in the chat span |
| A10 | Runtime guard model (Qwen3Guard) | GAP_MAP §6 | Missing on purpose | `guard_model_gate.py` imported only by tests | **owner** |
| A11 | Prompt versions and hashes on every answer | CAP_GAP A-03 | Built | `ai/assistant/service.py` knowledge sha256 + `prompt_contract`; audit `prompt_sha256` | *next*: test that pins the hash so prompt changes show in PRs |
| A12 | AI incident runbook | CAP_GAP A-04 | Missing | 13 runbooks, none for AI | **this PR**: `docs/runbooks/ai-chat-incident.md` |
| A13 | Labelled feedback and reranker | CAP_GAP A-11 | Built (reranker off until enough feedback) | `POST /api/chat/feedback`; `ai/assistant/rerank.py` | — |
| A14 | Confidence calibration watcher | AI_CORE_REMAINING | Built; the doc said it wasn't | `ai/awareness/watchers.py::_watch_confidence_calibration` | **this PR**: stale line corrected |
| A15 | Honest "I don't know" | AI_OPERATING_SYSTEM | Built | `ai/assistant/retrieval.py` `MIN_CONFIDENCE`; abstention eval | — (PR #555 adds training data) |
| A16 | Answers checked against cited sources | GAP_MAP §6 | Partly (flag-gated) | `ai/assistant/enhanced_inference.py` `CitationVerifier` | turning it on changes cost and latency |
| A17 | Red team structurally independent of the agents | GAP_MAP §6 | Partly: the import scan missed submodule, parent-package and relative imports | `ai/redteam/independence.py` | **this PR**: every spelling caught, 17 cases tested |
| A18 | Agent output checked by an independent verifier | AI_OPERATING_SYSTEM | Built | `api/nucleus.py` `VerificationChecker`; no self-verification in `ai/skills_learning/skills.py` | — |
| A19 | AI-authored PRs: protected paths, workflow files, caps, draft, "NOT REVIEWED", run id, digest | ADR 0062 item 4 | Missing in the publisher | `security/github_pr_publisher.py` | **this PR** |
| A20 | Local unrestricted red-team attack model | ADR 0063 (proposed) | Missing | — | **owner** (model download) |
| A21 | Scheduled eval runs | AI_CORE_REMAINING | Off by owner decision | `ai/evals/schedule.py` | **owner** (spend) |
| A22 | Chat-safety eval in CI | `scripts/eval_chat_safety.py` | Missing from CI | no workflow runs it | needs a dataset download |
| A23 | Cost measured per call | GAP_MAP §2 | Built (estimate) | `ai/gateway/audit.py` `cost_usd` | *next*: label `/budget` figures "estimated" |
| A24 | Curated fine-tune data, eval kept out of training | AI_OPERATING_SYSTEM | Built | `scripts/build_assistant_sft_data.py`; promotion needs `owner_approved` | — |
| A25 | Model card for the fine-tuned assistant | GAP_MAP (model cards) | Missing | only the trading model has a card | *next*, after PR #555 lands (it edits the same doc) |
| A26 | Sandbox untrusted iframes | GAP_MAP §6 | Partly: Academy video frame had none | `frontend/src/pages/Academy.tsx` | **this PR** |
| A27 | Code sandbox as a VM, not a subprocess | GAP_MAP §6 | Partly | `ai/sandbox/runner.py` | needs infrastructure |
| A28 | Per-role tool allowlist, fail-closed bus | AI_OPERATING_SYSTEM | Built | `ai/tools/bus.py` `enforce_agent_action` | — |
| A29 | Read-only MCP surface | GAP_MAP §6 | Built | `ai/tools/mcp_readonly.py` | — |
| A30 | Runtime evidence for AI capabilities (0 of 320 verified) | CAP_GAP A-01 | Missing | `scripts/ai_capability_crosswalk.py` | *next*: record evidence for 3 rows |
| A31 | Constitution invariants still partial (owners, KPIs, outcome memory) | GROUP4_CONSTITUTION | Partly | INV-03, INV-04, INV-13 | owner assignment is docs-only |
| A32 | Consensus that keeps dissent | GAP_MAP §3.2 | Partly (opt-in path) | `ai/swarm/consensus.py` | — |

## Application

| # | Idea | Source | Status on `fd7b9da` | Evidence | Next step |
|---|---|---|---|---|---|
| B1 | Status strip, never green by default | PAGE_STANDARD | Built (mobile too; the doc says not) | `components/system/StatusStrip.tsx`, `App.tsx` | *next*: doc fix |
| B2 | Paper/live mode from the server | PAGE_STANDARD | Built | `LiveBanner` + test | — |
| B3 | Every figure names its source or says "Unavailable" | PAGE_STANDARD | Partly (AI pages only) | `test/ai_pages_show_no_fake_live_figures.test.ts` | large |
| B4 | Page header: last updated, refresh, export | PAGE_STANDARD | Missing | `components/system/PageShell.tsx` | *next* |
| B5 | Loading, empty, error, stale, unavailable states | PAGE_STANDARD D5 | Partly (5 of 94 pages use `DataAge`) | — | page by page |
| B6 | Error banner names the route and HTTP status | PAGE_STANDARD D5 | Missing (the doc says built) | `components/ErrorBanner.tsx` takes `message` only | *next* |
| B7 | Empty state says why and what to do | PAGE_STANDARD | Built | `components/EmptyState.tsx` | — |
| B8 | Money and destructive actions confirm with the figures, never `window.confirm` | PAGE_STANDARD D3 | Partly: 3 plain `confirm()` left | `CopyTrading.tsx`, `settings/TradingSection.tsx`, `WhitelabelAdmin.tsx` | *next* (needs vitest run) |
| B9 | Every timestamp shows its time zone | PAGE_STANDARD D7 | Missing (130 bare `toLocaleString`) | no shared formatter | *next* |
| B10 | Blotter sort, filter, CSV, totals, row drawer | PAGE_STANDARD D1 | Partly | `components/DataTable.tsx` (row drawer used by 0 pages) | page by page |
| B11 | Every control has an accessible name | PAGE_STANDARD | Built | `frontend/a11y-debt.json` empty | — |
| B12 | No dead controls | AI_HUB_REMAINING_PLAN | Built and tested | `test/no_page_is_a_dead_end` | — |
| B13 | No decorative model picker | PAGE_STANDARD | Built | route badge | — |
| B14 | AI never decides trades; chat is read-only | gen-UI audit | Built | `ai/assistant/caller.py` GET only | — |
| B15 | Generative UI: typed schema, closed registry, validator, fallback, audit | gen-UI audit | Built | `ai/generative_ui/*`, `/api/chat/ui-events` | — |
| B16 | Untrusted text never goes back into a prompt | gen-UI audit | Built | `genui/cards.tsx` | — |
| B17 | Security policy blocks the external frames (`frame-src 'self'`) | `core/middleware.py`, `nginx/nginx.conf` | Defect | Geopolitical map likely blank in production; Academy videos will be when published | **owner** to allow a frame host; *next*: show "open in a new tab" when blocked |
| B18 | Presence read-only until a new ADR | OWNER_REQUEST_2026-12-01 | Built (by not building it) | — | **owner** |
| B19 | AI proposals need two approvers | AI_HUB_REMAINING_PLAN | Built | `ai/improve/proposal.py` | — |
| B20 | No fabricated presence thinking or speaking | OWNER_DIRECTIVES | Built | measured-signal head modes | — |
| B21 | Agent and tool tracing spans | REFERENCE_UTILIZATION | Partly (inference spans only) | — | *next* |
| B22 | Every backend route owned by a page | CAPABILITY_MAP | Partly (761 of 1429 unowned) | — | large |
| B23 | AI hub accessibility | AI_HUB_REMAINING_PLAN | Built | `hub/a11y*.ts` | — |

## Needs the owner

1. Repricing and model-ID changes in the gateway (A5), and the API version move (A4).
2. Whether to wire the Qwen3Guard runtime guard model (A10) and ADR 0063's local attack model (A20).
3. Whether to spend on scheduled eval runs (A21).
4. Whether to allow the worldmonitor.app and video hosts in the frame policy (B17). Today the security policy allows frames from this site only, so those frames are blocked.
5. ADR 0062 makes AI-authored PRs refuse protected paths. Most auto-heal targets (`api/auth.py`, `security/*`) are protected, so after this PR the auto-heal publisher refuses them. That is what ADR 0062 says; it is stated here so it is not a surprise.
