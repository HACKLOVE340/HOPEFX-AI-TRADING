# CLAUDE.md

Guidance for Claude Code (and other AI assistants) working in this repository.

This file is intentionally short. The authoritative, detailed guides are:

- **[AGENTS.md](AGENTS.md)** — full agent guide: layout, conventions, testing, ML, workflows.
- **[ARCHITECTURE.md](ARCHITECTURE.md)** — canonical module map, key entry points, env flags.
- **[CONTRIBUTING.md](CONTRIBUTING.md)** — contribution workflow.
- **`.claude/skills/flow-by-flow/SKILL.md`** — start every development task here;
  its sibling `flow-prototype` owns the UI/UX approval surface. Both are installed
  and version-locked at `2.0.1`; see the Agent Skills section of AGENTS.md.

Read those before any non-trivial change. The notes below are the high-signal subset.

---

## Picking up mid-programme — start here

If you are joining this work rather than starting it, **run this first**:

```bash
python scripts/backlog_report.py        # what is left, measured from the code
```

It reads the registries, the specifications and the working tree, so its answer
is always today's. Everything below is the shape; that command is the state.

| Question | Where it is answered |
|---|---|
| **I am taking over after the 2026-12 usage limit — where do I start?** | **`docs/ai/HANDOVER_2026-12-04.md`** — orientation, what was built (with commits and proofs), the measured truth (Gate M RED, no model has edge, Gate C closed), what is NOT verified, the open owner decisions, an ordered next-work list and the traps already fallen into. Raw notes and one deliberately NOT-applied patch: `docs/audit/handover-2026-12/` (its README says why). `MASTER_OUTSTANDING.md` §A30 is the decision list. |
| **Did the audit branch land?** | **Yes — PR #315 merged 2026-09-18**, merge commit `9cdc37a`: 666 commits and 1,561 files, in ONE merge, not nine slices. `docs/audit/LANDING_PLAN.md` is now a RECORD, not a plan — read its top box first, because everything below it is written in the present tense about a state that no longer holds. Follow-up work continues on `claude/add-new-skills-lys862`; measure its current gap with `git rev-list --count origin/main..HEAD` and `git diff --name-only origin/main...HEAD` while checked out on that branch. The merge was verified locally on Python 3.11 and 3.12. GitHub Actions runs now exist; check the current run and readable job evidence before claiming CI passed. |
| **GitHub Actions cannot run (billing blocked) — what is CI evidence now?** (Update 2026-12-06: billing was unblocked and hosted runs now execute; see "Hosted CI ran for the first time on this branch" at the end of this file. The local-CI evidence below stays valid as a second measurement.) | `python scripts/local_ci.py` on a clean tree — the ci.yml jobs on every local interpreter (`--setup` builds 3.11/3.12 venvs under `.local_ci/`), per-job PASSED / FAILED / UNMEASURED (could-not-run is never passed), records in `docs/audit/evidence/local-ci/<commit>.json` hash-chained through `INDEX.jsonl` (`--verify`), HMAC only with `LOCAL_CI_SIGNING_KEY`. Opt-in pre-push hook: `--install-hook`. Register rows may be `VERIFIED_EXISTING` only via `runtime_evidence = ["local-ci:<commit>:tests/...py"]` that verifies. `docs/LOCAL_CI.md` · `pytest tests/unit/test_local_ci.py` |
| **Can I check a change locally before merging instead of waiting for the hosted queue?** | `scripts/ci/local_container_ci.sh` (owner decision 2026-12-14): CI's test shards, coverage job and gates in clean containers from a fresh clone, each shard with its own postgres:16 + redis:7; needs Docker; PASSED / FAILED / UNMEASURED per job; a local pass predicts CI, CI stays the final check. `docs/LOCAL_CI.md` "Clean-container pre-merge gate" · `pytest --noconftest tests/unit/test_local_container_ci_mirrors_ci.py` |
| **Why is the hosted `test` job split into 16 jobs?** | The single job per interpreter hit the 60-minute timeout at 27% / 21% of the suite (run 47250410883), so the 70% gate never ran. `ci.yml` runs 8 shards per Python (`tests.yml` ran a second, identical copy until 2026-12-14, when it was cut to its gate jobs to halve the queue load; `tests/unit/test_ci_workflow_parity.py` refuses a second copy) (`python -m pytest tests/ -p scripts.ci.shard_tests --shard-count 8 --shard-index N`): each collects the whole suite and keeps its files, balanced on measured per-file durations (`scripts/ci/test_durations.json`); the `coverage` job refuses unless every shard reported with none lost or run twice (`scripts/ci/shard_tests.py --verify`), then combines and enforces 70% and the per-package floors. Each shard passes `--cov-fail-under=0`, because `.coveragerc`'s `fail_under = 70` otherwise fails every shard on its partial figure (measured in run 47288838320). A shard counts only if its manifest says `completed` (written at session end), so a shard cancelled by the job timeout makes the coverage job refuse rather than gate a figure missing its tests. `python scripts/ci/shard_tests.py --shards 8 --plan` · `pytest --noconftest tests/unit/test_ci_test_sharding.py` |
| **Is `ruff check .` clean, and what stops it getting worse?** | Clean under ruff 0.16.0 since branch `claude/frontend-completion` (2026-12-16; 364 findings across 102 files on 2026-12-04, 86 across 34 on `main` before the port of `2c18518ff` cleared the rest); the record in `docs/RUFF_DEBT.json` is empty; `scripts/ruff_ratchet.py --check` (pre-commit `ruff-ratchet`, which installs the pinned ruff) blocks any rise or new file and refuses as UNMEASURED under another ruff version. The owner chose a ratchet over a bulk cleanup. `--report` · `--update` to bank progress · `pytest tests/unit/test_ruff_ratchet.py` |
| Is the test-quality ratchet measuring what it says? | Test-quality register: `scripts/audit_test_quality.py` counts an imported `scripts.*` module (including the `sys.path`-insert form) and a root-level product module (e.g. `ollama_server`) as repository code, as a script launched by path already was (owner decision 2026-12-06). The NO-PRODUCTION ceiling in `tests/integration/test_test_quality_ratchet.py` is 94, measured with that rule on 63c0e2aef, the commit that pinned the old 191. Four pure repository-config guards are owner-waived in `NO_PRODUCTION_WAIVERS` in the same file; a waiver applies to that kind only, a stale one fails the ratchet, and the list can only change by editing that file. `pytest tests/integration/test_test_quality_ratchet.py` |
| **What do I fix next?** | **`docs/audit/CORRECTION_REGISTER.md`** — one entry per finding, each with the fix, the test to write first and the command that proves it. Status is probed from the code by `python scripts/correction_register.py`, not typed, so it cannot quietly go stale. **Start here.** |
| **I am continuing the frontend-completion branch (PR #544) — where did the last agent stop?** | **`docs/frontend/HANDOVER_2026-12-16.md`** — state, next items in order, the per-item method, binding rules, open problems and setup; item-by-item record in `docs/frontend/BRANCH_TRIAGE_2026-12.md`. |
| **I am picking up the frontend / AI-presence work — what is done and what is next?** | **`docs/audit/FRONTEND_HANDOVER.md`** — what was built and why it is shaped that way, what is left in the order to do it, what is deliberately NOT worth doing, and the six traps this thread actually fell into. Start there before the plan. |
| What was the frontend plan, and which parts are done? | `docs/audit/plans/2026-09-15-frontend-ultra.md` — Tasks 1–2 landed, 3–11 open. The handover above supersedes it where they differ, because it was measured later. |
| What is outstanding, and what must the owner decide? | `docs/ai/MASTER_OUTSTANDING.md` — §A is decisions only the owner can make |
| What did the 2026-10-10 AI concern audit establish? | [`AI_CONCERNS_AUDIT.md`](AI_CONCERNS_AUDIT.md) — branch-aware static findings; no production execution, exploit, loss, or incident occurrence was verified. |
| What is the AI risk-remediation and runner-isolation sequence? | [`docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md`](docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md) — P1/P2 findings, provider-neutral VPS/network design, no-backdoor constraints, and release gates; it does not authorize deployment or live model activation. |
| What does the Generative UI specification need, what exists for it, and may the chat AI run code in the sandbox? | [`docs/audit/plans/2026-12-07-generative-ui-audit.md`](docs/audit/plans/2026-12-07-generative-ui-audit.md) — read-only audit (spec §20): the chat already renders deterministic cards from tool results (`frontend/src/components/ai/ChatToolResults.tsx`, only 3 of the 6 chat tools have a body); no UI schema, registry or validator exists; local models get no constrained decoding and two tool-call shapes leak raw protocol text; the model should pick a tool, never write UI. Sandbox code execution from chat is drafted as PROPOSED [ADR 0074](docs/decisions/0074-chat-ai-may-run-code-in-the-terminal-sandbox.md): a separate superadmin spec, drafts only, live 2FA turns only, after terminal gates T-01..T-28. Nothing built. |
| Where is the capability-adapter boundary and rollout recorded? | `docs/architecture/capability-adapters.md` — CA-01 inventory, trust boundaries, deployment limits, secret flow, and the rule that every adapter stays behind `ToolBus`; implementation backlog is `docs/HARDENING_BACKLOG.md` Round 27 |
| Where are the S/M/L/XL model tiers, and are L/XL run? | `docs/architecture/model-tiers.md` — `ai/gateway/tiers.py` (registry, audited transitions), `hardware.py`, `tier_router.py` (cheapest *measured* tier the host can serve, else explicit refusal), `gpu_launcher.py` (launch intents only, `TIER_LAUNCHER_ENABLED=true` required). L/XL are registered, not run; no caller in chat or trading. `pytest --noconftest tests/unit/test_model_tiers.py` |
| Which third-party model weights are pinned, and how are they fetched safely? | `docs/architecture/model-tiers.md` (manifest section) — `ml/model_manifest/manifest.json` pins 10 Hugging Face repos (incl. Qwen3-4B/8B-GGUF, role `quantised_runtime`) and 8 eval/safety/preference datasets (`datasets` key) by full commit sha with licence, per-file size and sha256 (`git_blob_id` for non-LFS), all purpose flags off and `download_approved: false`; models also record whether their LICENSE file was read (`distillation_eligible` needs the file, so OLMo and Mistral are false); `scripts/build_model_manifest.py` (refuses gated/unlicensed/non-allowlisted, CANDOR/Dukascopy/trading data; `--check` drift) and `scripts/fetch_model_manifest.py` (dry-run by default, refuses on low disk, refuses `download_approved: false` without `--i-have-read-the-licence` and `--approved-run`, verifies hashes, `--include`/`--exclude` selects files and the space check counts only those; weights and datasets never committed); `scripts/show_manifest_licence.py <repo-id> [--file]` shows/verifies LICENSE evidence offline; `ai/gateway/manifest_tiers.py` maps records to registered, unmeasured `TierModel`s. No weights downloaded, nothing wired. `pytest --noconftest tests/unit/test_model_manifest_builder.py tests/unit/test_model_manifest_fetch.py tests/unit/test_model_manifest_fetch_approval.py tests/unit/test_model_manifest_fetch_select.py tests/unit/test_model_manifest_gguf.py tests/unit/test_show_manifest_licence.py tests/unit/test_model_manifest_datasets.py tests/unit/test_model_manifest_tiers.py` |
| How is a model tier's score measured, and can it be gamed? | `docs/architecture/model-eval.md` — `ai/evals/model_eval.py` + `model_eval_set.py` (v2 since 2026-12-04: `model_eval_set_v2.py` = v1 unchanged + 50 held-out items; active versions since 2026-12-14 are the citation-line re-freeze `model_eval_set_2026_12_14.py` (the 2026-12-13 one, `model_eval_set_2026_12_13.py`, went stale when `risk/manager.py` moved again in #444, as the 2026-12-08 one had before it), old files hash-checked and unedited, `tests/unit/test_eval_suite_refreeze_2026_12_14.py`; sized by `eval_power.py`; no-model BM25 floor `retrieval_baseline.py`; `pytest --noconftest tests/unit/test_model_eval_v2.py tests/unit/test_eval_retrieval_baseline.py`): frozen 75-item set (hash-pinned, every answer cited to a repo file:line or exact arithmetic), deterministic graders only, `run_suite(callable, suite, split)` records model errors instead of raising, bootstrap CIs, baseline flags, `record_to_registry` accepts only the `held_out` split with n >= 5 per category, `assert_no_overlap` guards training data. One model measured (Qwen3-4B Q4_K_M, 2026-12-03, CPU, ~7.5 tok/s; held_out run once, nothing promoted): `scripts/run_tier_baseline.py`, results in `docs/architecture/model-tiers.md` "Measured baselines" and `docs/audit/evidence/tier-baseline-qwen3-4b-q4km-2026-12-03.json`; unwired. `pytest --noconftest tests/unit/test_model_eval.py tests/unit/test_run_tier_baseline.py` |
| Which open-weight model licences allow local use, fine-tuning or distillation? | `docs/ai/research/MODEL_LICENCE_REVIEW_2026-12-03.md` and its `MODEL_LICENCE_REVIEW_ADDENDUM_2026-12-03.md` (the four licences the review could not read; Codestral BLOCKED under directive 63.3). A technical reading of licence text, not legal advice; it authorises no download, run, fine-tune or distillation (directive 63 items 3 and 7). |
| Why has no direction model an edge, and what should be tried next? | `docs/ai/research/EDGE_DIAGNOSIS_2026-12-04.md` — development rows only: per-symbol tests cannot detect a 1-2 point edge (pooled h=1 can), HAR volatility passes everywhere while direction passes nowhere, |returns| carry ~30x the dependence of returns, cost break-evens, and a ranked pre-registered plan (Gate C items need owner approval). `python scripts/edge_diagnosis.py --out <file>` · `pytest --noconftest tests/unit/test_edge_diagnosis.py` |
| How does the data plant record prices from our own broker accounts (no paid vendor)? | **`docs/ai/data-plant/BROKER_FEED.md`** — `data_layer/feeds/brokers/` (owner decision 2026-12-13): one read-only adapter per broker (OANDA, MT5, IBKR, Alpaca, ccxt, Bybit, Binance, paper; each wraps its connector in `ReadOnlyBroker`, which refuses order methods), one `BrokerQuote` schema (per-source `SymbolMap`, unmapped names refused; UTC, a zoneless time flagged not guessed), `QualityEngine` (bad tick, clock skew, wide spread, outlier, duplicate/stale, gap), SQLite `FeedStore` storing every quote with its grade, 1m-1d candles per feed, `CrossChecker` (no composite price; reports disagreement), deterministic `ReplayEngine` with a look-ahead guard and a sealed-window refusal for `purpose="research"`. Off unless `BROKER_FEED_ENABLED=true`; not wired into startup or trading; never run against a real account. `pytest --noconftest tests/unit/test_broker_feed_pipeline.py` |
| How is the owner's 50-70 TB volume laid out (locations A and B, departments)? | `ai/data_platform/volume.py` — exact units, 70 TB ceiling, reserves refused when they leave nothing; `LocationGroup` (several roots, most-free-space placement, sha256 read-back); backups to the opposite LOCATION through `Placement.backup_partner` (A<->B, hf->A); HF only for exportable classes, Dukascopy and the other restricted classes never (`test_dukascopy_never_reaches_hf_even_with_an_approval`); `VaultDepartment` = zone + namespace + owner + quota + allowed locations (not `ai.departments`, which groups agent actions); resumable `scrub` that never repairs; `capacity_report`. `scripts/vault_volume_setup.py` (dry run unless `--apply`; refuses system/repo paths, warns on same device or non-mount) · `scripts/vault_volume_verify.py` · `scripts/vault_capacity_plan.py`. Owner decisions: MASTER_OUTSTANDING §A29. No real volume used. `pytest --noconftest tests/unit/test_vault_volume_layer.py` |
| Where is the knowledge vault (zones, two backends, required backups of irreplaceable data)? | `docs/architecture/knowledge-vault.md` — `ai/data_platform/placement.py` (fixed zones; each primary in exactly ONE of local volume / private HF repo via an injected client; reserved-minimum + shared-pool quotas; IRREPLACEABLE objects need a sha256-verified backup on the opposite backend, so they use capacity twice; audited restore; hash-chained audit; `verify()` fails without a verified backup; **directive 63.7 boundary guard**: a write to an `external` backend (HF) needs a known exportable `boundary_class` plus a per-run `BoundaryApproval` (approver != proposer, expiring, single-use or byte-budgeted); `trading_data`/`user_data`/`credentials`/`dukascopy`/`candor` are refused there always, backups of them go to a non-external backend or the write fails; default is nothing leaves) and `ai/data_platform/hf_bucket.py` (`HfBucketClient`: HF Storage Bucket over an injected `BucketApi`, hard prefix confinement, content-addressed never-overwrite writes, delete only on the audited path) and `ai/knowledge/ingest.py` (registered source + provenance, secret scan, dedupe, never flips a flag). Since 2026-12-04: `ai/data_platform/hf_bucket_hub.py::HubBucketApi` maps `BucketApi` onto the documented huggingface_hub Storage Buckets calls on an INJECTED hub object (writes need the adapter's own per-run approval; the `*/multimodal-knowledge-agent*` bucket can never be opened for writing; no token read; **never run against the live API**), and `ai/data_platform/backup_schedule.py` (`PeriodicRunner` with atomic resumable state, `schedule_backups`, and a third-location export plan of irreplaceable exportable objects to an injected store with read-back verification — restricted/unclassified refused, only `MemoryColdStore` exists). Unwired; nothing uploads. `pytest --noconftest tests/unit/test_knowledge_vault.py tests/unit/test_vault_boundary_guard.py tests/unit/test_hf_bucket_adapter.py tests/unit/test_hf_bucket_hub_api.py tests/unit/test_vault_backup_schedule.py` |
| Can a hosted OR local model plan, can small models escalate to big ones, and when may a guard model be adopted? | `docs/architecture/planner-and-escalation.md` — `ai/gateway/planner_slot.py` (planner proposes only; hosted refused unless the egress state says `hosted_allowed`; execution only via `GovernedToolset` -> `ToolBus.invoke`), `ai/gateway/escalation.py` (smallest eligible tier first, climbs on failed self-consistency/verifier check, bounded, refuses rather than falling back; `TIER_ESCALATION_ENABLED=true` required; speculative decoding is a plan object only), `ai/guardrails/guard_model_gate.py` (adopt only if F1 gain >= 0.05 AND FPR <= 0.15 on one named set; recorded Qwen3Guard evidence says ADOPT as an additional check, not wired). No model runs; unwired. `pytest --noconftest tests/unit/test_planner_slot.py tests/unit/test_tier_escalation.py tests/unit/test_guard_model_gate.py` |
| Can a larger open-weight model be distilled into a smaller student, and what runs? | `docs/architecture/distillation-pipeline.md` — `ml/distill/` (plan validation: Apache-2.0/MIT only, no hosted-API teachers, tokenizer-hash guard for logit mode, `can_train` data, approver != proposer, budget cap; provenance/dedupe/contamination/secret-scanned dataset builder; numpy T²-scaled KL + hard-label loss; LoRA/QLoRA plan that always refuses with `TrainerUnavailable`). Toy-tested on synthetic data only; no teacher generation, training or GPU; registers/promotes nothing. `pytest --noconftest tests/unit/test_distill_pipeline.py` |
| What is left, in what order, and how long? | `docs/ai/PROGRAMME_PLAN.md` — audit, sequence and effort, measured 2026-09-09 |
| Where is the current AI/trading repair evidence? | `docs/audit/evidence/ai-trading-2026-10-06.json` and `ai-performance-2026-10-06.json`: durable memory, terminal jobs, canonical trading safety, measured acknowledgements, migration merge and preparation overhead; actual inference/live/device/hosted-CI proof remains open. |
| Which spec capabilities are live, staged or planned? | `python scripts/backlog_report.py` · `ai/hub/capabilities.py` |
| Which safety gates have been proven able to fail? | `python scripts/gate_evidence.py` · `docs/GATE_EVIDENCE.toml` |
| Who may call each route, and is user A's data out of user B's reach? | `python scripts/route_auth_matrix.py --check` · `docs/ROUTE_AUTH_MATRIX.json` — every route `app.py` mounts at import (incl. the `/api/v1` mirror; routers added during lifespan by `core/startup_factories.py` and `mount_nuclear_routes` are not enumerated), measured by running its dependencies as anonymous / starter … superadmin, with and without 2FA, never its endpoint. `pytest tests/unit/test_route_authorization_matrix.py` sends real requests to each route's own handler: no credentials → 401, a superadmin token signed with the wrong key → 401, the role below / no second factor / free plan → 403, a forged webhook signature → refused; an unlisted route fails, and routes served without a token whose openness nobody decided (`UNDECIDED`; the count is `UNDECIDED_CEILING` in the test) may only fall. `tests/unit/test_cross_tenant_access_matrix.py` (orders, positions, balance, memory, chat history, backtest jobs) and `test_replay_sessions_are_owner_scoped.py` drive A-vs-B over HTTP. A new route: `--add-new`, then review its line |
| How do we scan our own hosts, and what stops it being pointed elsewhere? | `docs/SECURITY_SCANS.md` · `security/authorized_scan/` — scope (registered + staging + deployment allowlist), two-person approval (expiring, single-use), a kill switch persisted to disk, and a hash-chained audit log. Mounted at `/api/superadmin/scans` behind `require_superadmin_2fa`. `pytest tests/unit/test_authorized_scan.py` · nine `authorized_scan_*` rows in `docs/GATE_EVIDENCE.toml` |
| How is a broker-confirmed fill that arrived with no price cleared? | `api/superadmin/fill_reconciliation.py` — `GET /api/superadmin/trading/unknown-fills` and `POST .../unknown-fills/reconcile`, behind `require_superadmin_2fa`, calling `TradeExecutor.reconcile_unknown_fill`. The block it lifts guards `execute_signal` only (UNRECONCILED-FILL-BLOCK-BYPASSABLE). `pytest tests/unit/test_unknown_fill_reconcile_route.py` |
| What does the AI OS specification require that this repo does not yet enforce? | `python scripts/aos_conformance.py` · `docs/ai/specs/AOS_INVARIANT_REGISTER.toml` |
| What can the spatial/3D system claim, and what must it refuse to? | `docs/ai/specs/SPATIAL_INTELLIGENCE.md` · `ai/spatial/assurance.py` · `invariants/spatial.py` |
| Which of the 60 AI domains in the HOPEFX framework exist, measured? | `python scripts/ai_domain_capabilities.py --check` · `docs/ai/specs/AI_60_DOMAINS.toml` — evidence is a path that must exist (code LOCATED, not proven running); `VERIFIED_EXISTING` is refused without `runtime_evidence`. Current 2026-11-08: 57 partial, 3 experimental, 0 not implemented, 0 verified. `pytest tests/unit/test_ai_domain_capabilities.py` |
| Where did the original 16 domains and their 320 capabilities go? | `python scripts/ai_capability_crosswalk.py --check` · `docs/ai/specs/AI_320_CAPABILITY_CROSSWALK.toml` — owner spec Part 6 step 3: all 320 capabilities (3.1.01 to 3.16.20) kept, each mapped to at least one of the 60 domain ids, with the same status vocabulary and evidence/gap rules as the 60-domain register (evidence path must exist; `VERIFIED_EXISTING` refused without `runtime_evidence`; not-implemented rows may name no evidence). Current 2026-11-08: 320 partial, 0 not implemented, 0 verified. All twenty section 3.16 framework rows are now partial: each has an adapter in `ai/frameworks/`, and only onnxruntime has run against the real package here. `pytest --noconftest tests/unit/test_ai_capability_crosswalk.py` |
| Which agents may run, and with which tools? | `ai/agent/registry.py` — `AgentSpec` (owner, tier from `ToolRisk`, tools from `ai.departments.all_actions()`, budget, timeout, stop condition); approval by someone other than the owner; `resolve_for_execution` refuses anything not approved. One process-wide registry (`get_agent_registry()`, empty by default). `ai/agent/loop.py::run_loop(agent_id=...)` refuses an unapproved agent before planning, denies (and records) any tool outside its spec, and takes the stricter of spec and caller for tool calls (`max_budget`, floored) and time; without `agent_id` it is unchanged. Chat handoff (`CHAT_ORCHESTRATOR_AGENT_ID`) reads the same registry. The chat orchestrator is the one registered agent: `ai/agent/specs/chat.py::ensure_chat_agent` (called at startup in `app.py` and lazily from the chat path) registers `hopefx.assistant.chat` with READ-ONLY tools only, owner `platform:assistant`, approver `platform:agent-governance`; it never re-approves a suspended/revoked agent. Every live `run_loop` in `ai/assistant/agentic.py` and the retrieval fallback passes its `agent_id`, so a tool outside the spec is denied and shown as a failed lookup. `pytest tests/unit/test_agent_registry.py tests/unit/test_agent_loop_consults_registry.py tests/unit/test_chat_agent_is_governed.py` |
| What answers chat when no model is reachable, and can feedback improve it? | `ai/assistant/retrieval.py` — BM25 over `platform_facts.md`, the page catalogue, the allow-listed guides and T0/T1 entries of `docs/REGISTRY.toml`; extractive sentences quoted verbatim with numbered citations, labelled "Answered by local retrieval, not a language model"; abstains below `MIN_CONFIDENCE` (idf-weighted term coverage). The one matching read-only lookup (balance, risk, chart, platform status, incidents) runs as the signed-in user under the chat AgentSpec. Wired into `service.offline_text` and `api/chat.py`'s fallback; `GET /api/chat/status` reports it under `fallback`. A configured Ollama/GGUF or hosted model is still preferred. `ai/assistant/rerank.py` — Bradley-Terry (`ml/label_efficiency`) over numeric candidate features recorded with each retrieval answer and the label from `POST /api/chat/feedback` (no question or answer text stored; `data/lineage/assistant_rerank.jsonl`); used only with enough labelled answers AND a held-out MRR better than BM25 order (`ai/evals/memory_eval.py`). No real feedback exists yet, so it is off in practice. `pytest --noconftest tests/unit/test_retrieval_assistant.py tests/unit/test_feedback_rerank.py` |
| How does an agent prove who it is, and delegate? | `ai/agent/credentials.py` — `CredentialAuthority`: HMAC-SHA256 short-lived credentials bound to an APPROVED `AgentSpec` (id, version, tool subset, issuer, expiry, nonce); key from `AGENT_CREDENTIAL_SIGNING_KEY` with no default (issue/verify refuse without it); refuses tampering, expiry, revoked ids (revoking a parent revokes its delegations), unapproved agents, tools outside the credential and impersonation; subset delegation, depth-limited; rotate/revoke; every issue/verify-fail/revoke audited. `reputation()` scores only independently verified `agent_outcome_verified` events from `ai/learning`. In memory; nothing presents a credential yet. `pytest --noconftest tests/unit/test_agent_credentials.py` |
| Can an external AI framework (LangChain, LangGraph, LlamaIndex, CrewAI, AutoGen, Semantic Kernel, Haystack, DSPy, OpenAI Agents SDK, Transformers, vLLM, ONNX Runtime, TensorRT, Ray, W&B, JAX) be used, and what stops it bypassing governance? | `ai/frameworks/` — `Adapter` registry of all 20 section 3.16 frameworks (`available()` probes with `find_spec`, imports nothing); one thin bridge per framework that imports it only inside functions and raises `FrameworkUnavailable` with an install hint when absent. Tool-facing bridges are built from `governance.GovernedToolset`: an APPROVED `AgentSpec` re-resolved on every call, tools limited to that spec, arguments that would bind to `ToolBus.invoke` keywords (`approved`, `operator`, ...) refused, dispatch only through `ToolBus.invoke` with no approval, results fenced. ONNX/TensorRT load only manifest-verified artifacts (`ai.supply_chain`); W&B mirrors `ml/experiment_tracker.py` runs offline by default; Ray refuses without an initialised cluster instead of running serially. Optional packages: `requirements-frameworks.txt` (not in requirements.txt, the lock or the Dockerfile). Only onnxruntime is installed here; the rest are tested with injected fake modules. No production caller. `pytest --noconftest tests/unit/test_ai_frameworks.py` |
| Can two agents message each other, and what stops a forged or replayed message? | `ai/agent/a2a.py` — `seal()` / `A2AChannel.deliver`: HMAC-SHA256 envelope (key `AGENT_MESSAGE_SIGNING_KEY`, no default) carrying the sender's `ai/agent/credentials.py` token, verified with `presenter=sender`; refuses tampering, revoked/expired credentials, impersonation, unknown intents or recipients, expiry, nonce replay and out-of-order sequence numbers; bodies fenced as data; every accept/refuse audited. In-process mailboxes, no network transport, no caller. `pytest --noconftest tests/unit/test_learning_graph_a2a_collab.py` |
| Can an AI drive a computer or browser, or replay a recorded task (RPA)? | `ai/automation/` — action-PLAN contracts only: `ActionPlan` (computer / browser / rpa vocabularies), `validate` (https-only domain allowlist, empty = none; trading/money words and `ToolBus.invoke` keywords refused), `GovernedActionRunner` (dry-run by default; execution needs approval by a non-proposer bound to the plan digest; every step through `ToolBus.invoke` with the plan's tools as scope and per-step bound `ApprovalRef`s), `Recording` → rpa plan. `ai/memory/procedural.py` stores versioned procedures (verified by a non-author before recall) that replay only as such plans. No desktop/browser handler is registered, so nothing acts on a host. `pytest --noconftest tests/unit/test_governed_automation.py` |
| Few-shot / zero-shot, a graph database, GraphRAG, creative generation, shared editing? | `ai/fewshot/` (prototype classifier, example selection, fenced prompts, seeded N-way K-shot vs majority baseline; zero-shot from label descriptions with abstention) · `ai/graph/store.py` (SQLite property graph, recursive-CTE hops, shortest path, pattern match) · `ai/graph/graphrag.py` (community summaries → retrieval, `can_retrieve`-gated, fenced) · `ai/creative/` (seeded Markov text with moderation, SVG, MIDI; `kind="generated"`, no model) · `ai/collab/` (OT shared text; AI edits are proposals a human accepts). Lexical similarity throughout; synthetic data only; no production caller. `pytest --noconftest tests/unit/test_learning_graph_a2a_collab.py` |
| Is there a big-data, warehouse or data-lake layer? | `ai/data_platform/` — `bigdata.py` (chunked streaming, disk hash-partitioned group-by; single host), `warehouse.py` (separate SQLite star schema, SCD2, idempotent batch ids, SELECT-only queries), `lake.py` (content-addressed raw zone, partitioned JSONL tables with a snapshot log, time travel, schema enforcement/add-column evolution). stdlib only (no duckdb/pyarrow here); nothing reads platform data. `pytest --noconftest tests/unit/test_data_platform.py` |
| How is a task's context assembled within a token budget? | `ai/context/` — `assemble()`: trusted instructions first and never truncated (refuses if they alone exceed the budget), untrusted items through `ai.guardrails.untrusted.guard`, memories ranked by relevance x confidence x age decay, lowest-ranked dropped first with a record, instruction contradictions surfaced not resolved; `TaskSnapshot` JSON handoff/restore. Token count is a word-based estimate. **One production caller (2026-11-24): the chat model's platform brief.** `ai/assistant/knowledge.py::platform_context` (behind `platform_brief`, which `brain/llm_agent.py::make_chat_agent` sends every turn) assembles the rules as the pinned trusted instruction, the page list / live routing / curated facts as trusted knowledge, and the documentation excerpts as UNTRUSTED items fenced by the guardrail; whatever does not fit `MAX_BRIEF_CHARS` is dropped lowest-ranked first and recorded in `context.dropped` (page descriptions go before any fact), and the text is never sliced. No memory items reach it, so the age-decay branch is not exercised in production. `pytest --noconftest tests/unit/test_context_assembler.py tests/unit/test_platform_brief_is_assembled.py` |
| May this source be searched, or trained on? | `ai/knowledge/` — `Source` purpose flags (all default False), asset lifecycle DISCOVERED→PRODUCTION, temporal fields, `can_retrieve` / `can_train`. Flag changes go through `update_source_flags(source_id, actor, reason, **flags)`, which records who/when/field/old/new/why. Durable form: `ai/knowledge/sql_registry.py::SqlKnowledgeRegistry` on four tables (migration `e7k1r2g3s4t5`) — content-hash dedup is a DB UNIQUE constraint, transitions and flag changes are append-only and commit atomically with the change. **Production callers (2026-11-24):** `ai/assistant/corpus_sources.py` registers the assistant's reference corpus from a committed `MANIFEST` (facts, code-backed facts, page catalogue, each allow-listed guide, the document registry — retrieval allowed, training NOT allowed, each asset walked DISCOVERED→APPROVED with actor and reason) and `CorpusGate` admits a section only if its source's asset for the CURRENT text passes `can_retrieve`. Retrieval (`retrieval.corpus()`), the abstention page list and `knowledge.platform_brief` all read through it. The registry is a gate, never a content source, so a foreign source in it adds nothing. Three owner-chosen controls on top: **(1) content pins** — `ai/assistant/corpus_pins.toml` holds the sha256 of each source's approved text (with actor, reason, time); text that no longer matches is dropped from chat until `python scripts/corpus_pins.py --reapprove --actor <you> --reason "<why>"` runs, **in the same commit as the edit** (`tests/unit/test_corpus_pins_are_current.py` fails otherwise and prints that command; `--check` lists drift). **(2) a named, independent licence approver** — the first-party licence approval is recorded under `CHAT_CORPUS_LICENCE_APPROVER`, which may not be the registering actor (`platform:assistant-corpus-manifest`), a `platform:*`/`system` identity or blank, and the gate re-checks the latest licence decision in the registry; unset, outside `APP_ENV` development/dev/test/testing/local (unset `APP_ENV` and any live trading flag count as production), **nothing is retrievable** and `/api/chat/status` says so; in development/test the identity `dev:bootstrap-approver` keeps a fresh clone answering. **(3) durable registration** — `app.py` startup calls `corpus_sources.install_durable_registry` (idempotent registration into `SqlKnowledgeRegistry`; a licence flag that was ever changed, e.g. revoked, is never re-approved by a restart). A database or registry failure never empties chat: `ResilientGate` falls back to the in-memory gate built from the same bundled, pinned manifest (so still bound by pins and approver), logs at ERROR, and `GET /api/chat/status` → `fallback.corpus` reports `registry` (`durable` / `durable_degraded_using_bundled` / `bundled_fallback` / `bundled`), `degraded`, `licence_approver.mode`, pin drift. While degraded, a flag revoked in the database is not seen; a durable answer is cached up to 10 s. `pytest tests/unit/test_knowledge_sources.py tests/unit/test_knowledge_registry_sql.py` · `pytest --noconftest tests/unit/test_retrieval_corpus_is_gated.py tests/unit/test_corpus_pins_and_licence_approver.py tests/unit/test_corpus_pins_are_current.py tests/unit/test_corpus_durable_registration.py` |
| How is retrieved or tool text kept from giving instructions? | `ai/guardrails/untrusted.py` — `guard()` fences, scans for injection indicators and marks high-severity content data-only, never dropping it. Wired into `ToolResult.as_prompt_data` and `ResultEnvelope.as_prompt_data` (invisible chars stripped, data-only notice prefixed). `pytest tests/unit/test_untrusted_content_guard.py tests/unit/test_tool_results_are_guarded.py` |
| Can a long multi-step task survive a restart without repeating work? | `ai/jobs/durable.py` — `DurableTaskRunner` + `DurableTaskStore` (stdlib SQLite file, no ORM table/migration): states pending/running/checkpointed/succeeded/failed/cancelled/escalated, a checkpoint per step keyed by an idempotency key that is never re-executed, transient errors retried with exponential backoff and permanent ones not, `max_duration_s`/`max_cost` breaches ESCALATE to a human (`resolve_escalation`), durable cancel, dependency order, append-only `task_history`. Beside `ai/jobs/runner.py`, whose no-replay rule is unchanged. The runner has no production caller; `api/admin_jobs.py` uses the STORE alone as its run record (an interrupted admin run is failed, never resumed). `pytest tests/unit/test_durable_tasks.py` |
| Can the AI turn experience into a reusable skill? | `ai/skills_learning/` — only VERIFIED experience (`payload.verification.status == "verified"` by someone other than the producing agent) can be a source; candidates are evaluated on held-out tasks that may not overlap the sources (pluggable evaluator), approved by someone other than the proposer, and get only declared permissions the approver grants — never the executing agent's. Rejected/failed candidates are kept with reasons. In memory, no production caller, not wired to trading. `pytest tests/unit/test_skills_learning.py` |
| Does a model beat its baselines out of sample, across every symbol and horizon? | `python scripts/ml_benchmark.py --author "<name>"` · `ml/benchmark/` · `docs/ai/ML_BENCHMARK.md` — one declared trial family (vol, regime, adverse-move, direction) vs per-target baselines (persistence, HAR, previous bucket, majority), purged walk-forward over dates, date-block CIs, Holm over the whole family, UNMEASURED with its reason for missing history, one `ml/experiment_tracker.py` run per benchmark run. Reads development data only: `ml/benchmark/data.py` drops every bar on/after 2024-07-10 (frozen test split, Gate C not approved) and refuses a later read without an owner flag the runner cannot pass. Measured 2026-11-24 (`docs/audit/evidence/ml-benchmark-prior.json`, a second look at the same development data): 9 of 63 pass, all HAR vs persistence for volatility; no ridge/HGB beats HAR, no regime or adverse-move model beats its best baseline; direction is NOT_RUN (training approved for volatility, regime and risk only). The vol models' next-session weekday (`ndow_*`) read the future until 2026-12-04; feature set v2 computes it from the date (`ml/benchmark/data.py::_next_session_weekday`); re-measured on the only H1 history still committed (BTCUSD, ETHUSD): no verdict changed, and the 8-symbol vol numbers are v1 and stale (`docs/audit/evidence/ml-benchmark-default-v2-2026-12-04.json`, `tests/unit/test_ml_benchmark_features_are_causal.py`). Regression promotion gate: `ml/loop/regression_promotion.py` (records eligibility only; registers and activates nothing). `pytest --noconftest tests/unit/test_ml_benchmark_frozen_test_split.py tests/unit/test_ml_benchmark_harness.py tests/unit/test_regression_promotion_gate.py tests/unit/test_ml_multiple_testing.py` |
| Can I use H4/D1/W1 bars, and when is a higher-timeframe bar safe to attach? | `ml/mtf_features.py::resample_closed_bars` / `align_closed_bars` (H1 -> 4h/1D/1W/1M from bar-open stamps; a bar attaches only once its wall-clock close is at or before the decision; a truncated trailing bar never attaches) beside the existing daily -> W/M/Q path (`_align_to_daily`, audited leak-free 2026-12-04, median lag 10/45 days). Nothing below H1: M5/M15 need a licensed minute/tick source (owner decision). Not in the benchmark family; adding MTF variants adds 9 to 108 trials (counted in `docs/ai/MULTI_TIMEFRAME_DATA_CONTRACT.md`). `pytest --noconftest tests/unit/test_mtf_closed_bar_alignment.py` |
| Is a backtest or model result real, or the best of many tries? | `ml/validation/` — `selection_bias.py` (PSR, DSR, expected max Sharpe, Newey–West effective sample size, CSCV PBO; `Unmeasured` instead of a number when input cannot support one), `purged_cv.py` (purged k-fold with embargo, `assert_no_leakage`), `trials.py` (DSR whose N is the count of finished runs of one entrypoint in `ml/experiment_tracker.py`). Stdlib only; no live caller; not yet read by `ml/loop/promotion.py`. research/validation/ (a directory), which `QUANT_VALIDATION_RESEARCH_2026-10-09.md` describes, never existed. `pytest --noconftest tests/unit/test_ml_selection_bias.py tests/unit/test_ml_purged_cv.py tests/unit/test_ml_trial_dsr.py` |
| What does the out-of-sample benchmark harness measure, and how does it feed the deflated Sharpe ratio? | `ml/benchmark/` (owner decision 2026-11-24) — `data.py` is the only read boundary (never a frozen-test bar), `models.py` is the only place an estimator is fitted, `harness.py` runs the declared trial family, applies Holm correction and the base-rate skill rule, and writes the report; with a `store` it records the run in `ml/experiment_tracker.py` so `ml/validation/trials.py`'s DSR counts it. `python scripts/ml_benchmark.py --author "<name>"` · `docs/ai/ML_BENCHMARK.md` · `pytest tests/unit/test_benchmark.py` |
| Can a regression forecast (not a classifier) be promoted, and what gates it? | `ml/loop/regression_promotion.py` (owner decision 2026-11-24) — the classifier desk's discipline (`ml.loop.promotion`) applied to a forecast such as HAR volatility: purged/embargoed OOS evidence, a moving-block-bootstrap CI on the paired loss differential against a named baseline, Holm-corrected multiple testing over a required trial family, and a margin over the incumbent. `RegressionPromotionDesk` records both runs in `ml/experiment_tracker.py`; approval is `ExperimentStore.approve` (a human who is not the proposer); `promote` only returns and logs an eligibility decision — no registry, skill ledger or model file is written. `pytest tests/unit/test_regression_promotion_gate.py` |
| Which references does the AI actually use, and what is the next unused technique? | `docs/ai/REFERENCE_UTILIZATION.md` — every reference checked against code with file:line, ranked work packages. |
| How do I measure whether a technique (voting, verifiers, retrieval) actually helps? | `ai/evals/hcb/` — HOPEFX Compound Benchmark (`hcb-2`, 360 items: reasoning 100, math 100, code 40, platform_qa 60, tool_use 60), separate from the saturated gate suite. Seeded generators (a pinned digest fails an unversioned change), exact scorers (constraint check, `Fraction` math in one format, code run in `ai/sandbox` on hidden inputs with expected outputs kept on the host, ADR-verified answers, real chat tool names), a sealed split from a gitignored host seed that never goes to an off-host answerer, canaries, n-gram overlap. `run_benchmark(answer, items, label=...)` scores any callable; answerer errors are not wrong answers, cost is UNMEASURED without a meter; `preregister` then `compare` (exact McNemar, paired bootstrap, Holm). `gateway_answerer()` asks as `eval-runner` inside the eval lane. **Baseline UNMEASURED: no local model runs here; no score is committed.** `pytest tests/unit/test_hcb_benchmark.py` |
| Most HCB misses are format misses — where is that fixed without moving the benchmark? | (From an uncommitted scratch run of Qwen2.5-1.5B: 58/360, with 84/100 reasoning and 57/100 math items FORMAT misses; no evidence file in the repo.) `ai/inference/` — answering-layer wrappers over any `answer(prompt)`, each measurable alone: `formats.with_scaffold` (asks for a `FINAL ANSWER:` line), `extract.with_extraction` (takes only an explicitly marked answer or a reply already in format; conflicting, invalid or unmarked → passes the raw reply through; never guesses), `vote.self_consistency` (plurality over N extracted samples from a caller's `sampler(prompt, index)` — the gateway has no sampling controls here; a failing sample fails the item; exact early stop), `verify.best_of_n` with tri-state verifiers (`ArithmeticVerifier`, `ConstraintVerifier`, `SandboxExampleVerifier` on the visible example only, `CitationVerifier`; a raise/refusal/timeout is UNKNOWN, never accept) and `verifier_confusion` (precision/recall by the host scorer after the run), `compare.run_technique_comparison` (pre-registers every pair, then Holm across the whole technique family). `theory.py` reproduces the vote-correlation and verifier-precision limits. Wrappers forward `off_host` live (undeclared = off-host). The HCB scorer/item sources, three domain digests and the answer formats are pinned. `scripts/hcb_techniques.py` runs it against a loopback Ollama-compatible server only. **Every technique gain is UNMEASURED** (tests use a fake). `pytest --noconftest tests/unit/test_inference_techniques.py` |
| Can an eval run go past the 120 calls/hour user cap? | Only through the eval lane, `ai/gateway/budget.py::eval_lane_session` (ADR 0064 item 4): OFF unless the owner sets `AI_EVAL_LANE_MAX_CALLS_PER_WINDOW`, `AI_EVAL_LANE_MONTHLY_USD` and `AI_EVAL_LANE_MAX_CALLS_PER_MONTH`; selected only when the operator is `eval-runner` AND the call runs inside a session that only `ai/evals/` opens; its own counters and audit (`eval_lane_status()`, `eval_lane_audit()`), never the real-user ones; the user cap stays 120. Counters are process-local (a restart resets the month), so paid lane attempts are refused in production/staging. `pytest tests/unit/test_eval_budget_lane.py` |
| Can a gateway call set temperature or a seed, or draw N samples? | `ai/gateway/sampling.py` — optional `temperature`, `top_p`, `seed`, `max_tokens` (at most the 2,048 the paid-call budget hold assumes) and `sample_index` on `ModelRequest`; unset, every call is byte for byte what it was. A field reaches only an adapter that declares it in `sampling_support` (Ollama: all four, with `max_tokens` never raising `OLLAMA_NUM_PREDICT`; Anthropic, OpenAI, Google and the OpenAI-compatible table: `max_tokens` only, because a vendor 400 halts the chain and only claude-opus-5/claude-sonnet-5 are known to refuse sampling, the rest are not verified); anything else is reported `unsupported` in `ModelResponse.sampling` and the audit record. Sampling and sample index join the cache key; a sampled `stream_sync` call is buffered. `sample_n` makes N sequential `call_sync` calls with derived seeds, each metered in the caller's own lane (it never opens the eval lane), and the first answer-class failure stops it. Whether a server honours what it was sent is not measured (the local shim fixes its own sampling). `pytest tests/unit/test_gateway_sampling_controls.py` |
| Are model calls traced? | `ai/gateway/genai_semconv.py` — one OpenTelemetry GenAI semantic-convention span per gateway call (inference, embedding, cache hit, failure), emitted from `GatewayClient._record_audit`; no prompt or completion content; best effort, never fails a call. Agent and tool spans are not emitted yet. `pytest --noconftest tests/unit/test_gateway_genai_semconv.py` |
| Which CPU trainers feed the learning loop, and what did they measure? | `ml/trainers/` (WP-5) — `get_trainers()` is what `ml.loop.interfaces.discover_trainers` finds: `SklearnDirectionTrainer` (`hgb` / `logistic`, `ml_direction`) and `NumpyRewardCriticTrainer` (`rl_policy`); each fits on `dataset.train` only, writes a joblib artifact plus a sha256 manifest under `workdir`, registers nothing. `direction.py`: causal D1 features on `ml.cached_series` from `CLEAN_SINCE`, purged + embargoed expanding walk-forward, metrics from `ml.oos_skill.oos_skill_metrics`. `rl_policy.py`: numpy PPO (clipped, GAE) on `ml.rl_agent.ForexTradingEnv`, greedy OOS vs flat and buy-and-hold. `hardware.py`: CUDA used only if torch+CUDA exist; never required. Measured 2026-11-08 (WP-1): no direction model beats the base rate, so none was registered — see the stale-model gotcha. `pytest --noconftest tests/unit/test_loop_trainers.py` |
| Does position size follow volatility, and what turns it on? | `risk/vol_targeting.py` is trial T10's pre-registered recipe (`scripts/research/gold_vol_2026_12_06/PREREG_ADDENDUM_T10.md` §4-5): daily Garman-Klass + overnight-gap variance, Log-HAR refitted every 63 sessions, target = median of the 252 most recent forecasts, `clip(target / forecast, 0, 2.0)`, applied in `risk/manager.py::size_order` before the position and loss-at-stop caps. On T10's own bars it reproduces T10's factor to 2.8e-14 over 3,743 sessions when each bar carries `prev_close`. **Off** unless `RISK_VOL_TARGETING_ENABLED=true`, and it stays off: **T10 ran on 2026-12-06 and failed on drawdown (27.2% vs 26.5% unsized)**, so it waits for a licensed intraday feed and a new pre-registered test. Off is byte-for-byte the old sizing (810 recorded signals). On, any failure is factor 1.0 + ERROR + `vol_targeting["state"] = "fallback:<reason>"`, including any flat (floored) bar in the latest 22 sessions, so a dead feed cannot size up; no production daily-bar provider is wired. `pytest --noconftest tests/unit/test_vol_targeted_sizing.py` |
| Is there a portfolio risk layer that caps exposure by volatility, and does it ever size up? | ADR 0072, built 2026-12-13 for paper, both flags off: `risk/vol_target.py` (EWMA covariance com 60 of daily log returns, no forward fill; largest quantity keeping portfolio vol <= `allocator_target_volatility` (ceiling 0.10) and the order's Euler contribution <= `position_sizing_volatility_target` (ceiling 0.01); **never above the request**; anything unmeasured refuses `vol_target:<reason>`). Last cap in `RiskManager.size_order` (engine fed by `core/vol_target_engine_feed.py`: cached daily bars + shared paper book); `409` + `max_allowed_quantity` on `POST /api/trading/orders`, key released, broker not asked; both superadmin config write routes 422 a bad value and ledger old -> new. Trimmer (`risk/vol_target_trim.py`, `api/vol_target_trim_runner.py`): reduce-only partial closes, kill switch / halt / quote / invariants gate it, rate limits and suspensions in a state file, unknown outcome suspends (release: `POST /api/superadmin/risk/vol-target/trim/release` or `scripts/vol_target_trim_release.py`). Gold refuses `stale` until a fresh daily feed exists. Separate from T10's `risk/vol_targeting.py`. `docs/risk/VOL_TARGET_LAYER_DESIGN.md` §14 · `pytest --noconftest tests/unit/test_portfolio_vol_target.py tests/unit/test_vol_target_trimmer.py tests/unit/test_vol_target_engine_feed_and_tracing.py` (`tests/unit/test_vol_target_api_paths.py` and `tests/unit/test_vol_target_trim_release_route.py` need fastapi) |
| Does `SHARED_RL_ADVISORY_ENABLED` do anything? | Yes since WP-6: `core/startup_factories.py::init_shared_rl_advisory` (component `shared_rl_advisory`) calls `core/shared_rl_advisory_wiring.py::wire`, which assigns the two app_state hooks only when the flag AND `SHARED_RL_ADVISORY_TENANT_ID` are set. The sink buffers recommendation-only advisories in `app_state.shared_rl_advisories` and calls no order path; an engine position it cannot verify skips the advisory. Default off. `pytest --noconftest tests/unit/test_shared_rl_advisory_is_wired.py` |
| Where is a training run recorded, and can it be promoted? | `ml/experiment_tracker.py` — hash-chained JSONL at `data/lineage/experiments/` (gitignored); `promotion_eligible` answers yes/no only and activates nothing. `pytest tests/unit/test_experiment_tracker.py` |
| How do components learn from each other's verified outcomes, and how is a retrained model promoted? | The learning loop (AI_UNIFICATION_AUDIT WP-2..4). `ai/learning/outcomes.py` labels a stored decision only after its horizon, from bars strictly after the decision and at or before the horizon end (no look-ahead), by a verifier other than the producer; idempotent, tenant-scoped. `ml/loop/datasets.py` builds per-consumer datasets (`ml_direction`, `rl_policy`, `ensemble_weighting`, `assistant_rerank`) with peers' P(up) as `peer:<name>` features, a purged chronological split with an embargo, and content hashes. `ml/loop/promotion.py`: `evaluate_challenger` on the holdout only (base-rate skill rule + AUC-lower-bound margin over the incumbent); `PromotionDesk` records both runs in `ml/experiment_tracker.py`, approval is `ExperimentStore.approve` (human, not the proposer), and `promote` refuses unless `promotion_eligible` passes, then updates the skill ledger and (optionally) `ModelRegistry.promote`, whose gates still run, replacing the ledger only if the registry call succeeds. `ml/loop/interfaces.py` defines the `Trainer` protocol that `ml/trainers/` implements. `scripts/learning_cycle.py` runs resolve → datasets → train → evaluate → propose and never approves or promotes. **Production input (2026-11-09):** `ai/learning/decision_capture.py` records every signal-engine decision — executed and refused — as per-component `StoredDecision` rows plus a price mark (append-only SQLite, tenant-scoped), called from `core/signal_engine.py::_execute_and_capture` after the decision, failures ERROR-logged and swallowed; admin job `learning_resolve` runs `learning_cycle.py --from-capture --stages resolve,datasets`; the presence `learning_loop` block shows real counts. `pytest --noconftest tests/unit/test_learning_decision_capture.py` `pytest --noconftest tests/unit/test_outcome_resolver.py tests/unit/test_loop_datasets.py tests/unit/test_loop_promotion.py` |
| Can the AI search over reasoning steps, and check its own arithmetic? | `ai/deliberation/` — seeded UCT `mcts` over any deterministic `Environment` (values labelled estimate), `tree_of_thoughts` beam search that records pruned branches, `ThoughtGraph` (multi-parent aggregate, refine; DAG), and `self_correct`, which never returns a draft its independent verifier failed. `ai/reasoning/arithmetic.py` evaluates an AST-whitelisted subset exactly with `Fraction` and checks `"<expr> = <number>"` claims. All proposers/verifiers are caller functions; no model call, no production caller, an AST test refuses trading imports. `pytest --noconftest tests/unit/test_deliberation.py` |
| Can the AI plan toward a goal with milestones and a deadline? | `ai/planning/strategic.py` (crosswalk 3.4.08) — `Goal` with measurable `Objective`s and an aware deadline; `Plan` of milestones and tasks as a DAG (cycles refused through `ai.jobs.durable.order_steps`), resource budget, critical path, `compare_scenarios` on caller criteria (scores labelled ESTIMATE), failed-milestone and assumption revisions recorded with reason and author, `to_task_specs` exports durable `TaskSpec`s without running them. Trading/order/broker/risk-limit wording refused; an AST test bans trading and network imports. No production caller. `pytest --noconftest tests/unit/test_strategic_planning.py` |
| Can a model learn from fewer labels, or be made smaller? | `ml/label_efficiency/` (active-learning query selection, self-training with pseudo labels kept separate, curriculum stages, Bradley-Terry reward model from pairwise preferences — the reward half of RLHF only) · `ml/compression/` (int8 per-tensor/per-channel quantisation, magnitude pruning, distillation into a softmax-regression student, strict-shape weight merging, measured size/error report). numpy weight dicts only; touches no committed artifact, registers and activates nothing. `pytest --noconftest tests/unit/test_label_efficiency_and_compression.py` |
| When a broker is connected, is its price history kept in our own store after it is removed? | `data_layer/history/` (draft, off by default, `BAR_BACKFILL_ENABLED`): append-only SQLite (`BAR_HISTORY_DB_PATH`), one series per broker with the source on every bar, a changed bar kept as first seen and listed in `bar_conflicts`; `Backfiller` resumes, goes back until 3 empty windows in a row (an outage is never the start), forward to now, repairs gaps; M1..MN1 fetched natively; `consolidate` fills one broker's gaps from others by owner priority or a coverage/gap/agreement score, refuses other price bases and daily bars off 00:00 UTC, and never writes. Adapters: OANDA, ccxt, MT5, IBKR (intraday only, own data connection); depth and data terms quoted from each broker's docs in the doc. Fake brokers only; no real account run. `scripts/backfill_broker_history.py` · `docs/ai/data-plant/BROKER_HISTORY.md` · `pytest --noconftest tests/unit/test_broker_history_store_and_backfill.py` |
| How are labels, human ratings, bias, memory recall and reasoning steps evaluated? | `ai/annotation/` (multi-annotator projects, Cohen/Fleiss kappa, adjudication by a non-labeller, model pre-labels never gold) · `ai/evals/human.py` (rubric ratings and blind pairwise preferences, bootstrap CIs, model raters refused) · `ai/evals/fairness.py` (parity/disparate impact/equal opportunity, small groups excluded) · `ai/evals/memory_eval.py` (recall@k, MRR, stale-over-current) · `ai/evals/reasoning_eval.py` (final answer and arithmetic steps scored separately; "lucky" answers reported). In memory; nothing has been run on platform data yet. `pytest --noconftest tests/unit/test_evaluation_and_redteam.py` |
| Is there jailbreak detection, moderation and a red-team record? | `ai/redteam/` — `jailbreak.detect` (heuristic score over text normalised for invisible chars, leetspeak, letter-spacing and base64, on top of `ai.guardrails.untrusted.scan`), `moderation.moderate` (financial-promotion abuse only: guaranteed returns, pumps, regulator impersonation, off-platform solicitation), `adversarial.run_adversarial` (per-mutation detection and false-positive rates, every evasion returned) and `campaign.RedTeamCampaign` (closure needs a different person and a regression test). Heuristics, not classifiers; not wired into the chat path. Same test file as above |
| Offline batch inference, memory consolidation, and finding datasets on disk? | `ml/batch_inference.py` (chunked, a bad row fails alone with `None` and its error, resumable checkpoints; does not bypass live staleness/drift gating) · `ai/memory/consolidation.py` (plans near-duplicate merges per tenant/kind with provenance, flags conflicts, deletes nothing) · `ai/data_discovery/` (root-confined CSV/JSONL profiling with sha256 and time range; registers nothing, `can_train=False`). Same test file as above |
| How is a forecast or scenario labelled and scored? | `ai/forecast/` — `Forecast` (kind in forecast/scenario/hypothesis/simulation, never "observed"; assumptions required for scenario/hypothesis; `data_cutoff <= issued_at`), split-conformal intervals, pinball/coverage calibration, append-only `OutcomeLedger` that refuses early or repeat resolution, seeded Monte Carlo returning kind="simulation". Not wired to trading. `pytest tests/unit/test_forecast_contract.py` |
| Is there a swarm optimiser or a way to combine several agents' answers? | `ai/swarm/` — seeded particle swarm and differential evolution (research utility; an AST test refuses imports of backtesting/risk/execution/brokers), plus weighted vote, Borda and robust median that report dissent. Not wired into council/debate, which weigh evidence rather than vote. `pytest tests/unit/test_swarm.py` |
| What should a user open next? | `ai/recommend/` — recommends platform PAGES only (catalogue from `platform_pages.json`; trades, instruments and sizes cannot be items), per-tenant statistics, consent-gated with popularity fallback, every result carries its reason; temporal split with hit@k/nDCG@k vs a popularity baseline on SYNTHETIC data only. No production caller. `pytest tests/unit/test_recommendation.py` |
| Is there a digital twin of the platform, and where do devices plug in? | `ai/twin/` — `TwinModel` with declared dependencies, observed state kept apart from `kind="simulation"` what-ifs, staleness, calibration of past predictions; `DeviceTwin` protocol whose commands are proposals only. No live sync caller yet. `pytest tests/unit/test_digital_twin.py` |
| Can news text be turned into structured events? | `ai/nlp/extract.py` — deterministic extraction of central banks, instruments, indicators, quantities, rate decisions and data-release surprises, each with an evidence span and rule id. Not wired into trading (a test enforces it). `pytest tests/unit/test_news_extraction.py` |
| Can the AI estimate cause and effect, or find links in a graph? | `ai/causal/` (backdoor adjustment, regression/IPW estimates labelled "ESTIMATE (not a fact)", refuters, E-value) · `ai/graph/` (link prediction with explanations, merge proposals never applied, label propagation, held-out AUC). Neither has a production caller. `pytest tests/unit/test_causal_toolkit.py tests/unit/test_graph_intelligence.py` |
| Can a model score be overruled by rules, and can rule weights be learned? | `ai/neurosymbolic/` — `constrained_decision` accepts a model probability only if no `HardRule` is provable (fired rules and proof trees recorded); `SoftRule`s become 0/1 features for `LogisticCombiner`, whose learned weights recover seeded generating weights; `explain` = proof trees + top contributions. Synthetic data only, not wired into trading. `pytest tests/unit/test_neurosymbolic.py` |
| Can we fine-tune (LoRA) a model, and does training run here? | `ml/finetune/` — governed PEFT/LoRA contract: validated config, datasets refused unless their `ai/knowledge` asset is `can_train`, every run recorded in `ml/experiment_tracker.py`, promotion only via `promotion_eligible`, never registers or activates. **Training does not run here**: torch/transformers/peft are not installed, so it refuses with `TrainerUnavailable` rather than faking. `pytest tests/unit/test_finetune_pipeline.py` |
| Is there symbolic reasoning with explanations? | `ai/reasoning/` — facts, Horn-clause rules (forward/backward chaining with proof trees) and constraints. No production caller. `pytest tests/unit/test_symbolic_reasoning.py` |
| Can the AI look at images, and what will it refuse to claim? | `ai/vision/` — `ImageInput` with provenance and content hash, typed `Detection`/`Classification`/`OCRResult` (confidence in [0,1]), `check_chart_image` (blank, uniform, truncated capture), dHash duplicate detection. `LocalStatsProvider` has no model and refuses detect/OCR; `GatewayVisionProvider` describes only through a sighted gateway route and never turns prose into boxes. `pytest --noconftest tests/unit/test_vision_contract.py` |
| Can the AI segment video? | `ai/video/` — frame sampling, scene-change detection by frame difference (median+MAD threshold), segments and numeric summaries over numpy frames. Content understanding needs a vision model; the provider refuses without one. `pytest --noconftest tests/unit/test_video_temporal.py` |
| What stops an AI driving a robot a human is near? | `ai/hri/` — shared-control arbitration (human override always wins and latches until a human releases it), speed/zone envelope (fail-closed on missing sensing), proposals needing a different human's confirmation (single-use, TTL, envelope re-checked), hash-chained audit. Executes nothing; builds on `ai/twin/device.py`. No device or caller yet. `pytest --noconftest tests/unit/test_hri_safety.py` |
| Is there any neuromorphic, quantum-ML, artificial-life, embodied, swarm-robotics or "AGI" work? | `ai/frontier/` — research SIMULATIONS only (crosswalk 3.13): LIF spiking layer with STDP (`neuromorphic`), Oja Hebbian + predictive coding (`neuro`), cellular automata + evolving population with measured statistics (`alife`), a grid-world agent whose every move passes the `ai/hri` envelope with no device (`embodied`), boids + `ai.swarm.robust_median` consensus (`swarm_robotics`), a numpy statevector simulator and variational classifier stated as CLASSICAL simulation (`quantum`), and a breadth harness over narrow modules that never claims AGI (`breadth`, `is_agi` always False). Seeded, no network; an AST test refuses trading/risk/execution/broker imports. `pytest --noconftest tests/unit/test_frontier_research.py` |
| Is there a plan for pretraining or distributed training? | `ml/pretraining/plan.py` and `ml/distributed/plan.py` — contracts only: training-cleared data mixture (via `ai.knowledge.can_train`), token budget, checkpoints, 6ND cost estimate, data/tensor/pipeline degree validation against world size. `execute()`/`launch()` refuse: no GPU cluster. `pytest --noconftest tests/unit/test_pretraining_distributed_plans.py` |
| Are there MoE, diffusion, world-model, self-supervised, transfer, federated, meta-learning, adversarial-training or architecture-search methods? | `ml/research/` — small numpy implementations that genuinely train, on SYNTHETIC data only, each beating a baseline in its test (MoE vs one linear model, contrastive features vs random projection, transfer vs scratch, Reptile vs zero init, FGSM-trained vs plain robust accuracy, evolved vs random architectures, MPC in a learned model vs random actions). FedAvg uses pairwise masks and refuses on dropout. Research only: no market data, registers nothing, AST test bans trading/network imports. `pytest --noconftest tests/unit/test_research_numpy_methods.py` |
| Can we pretrain, instruction-tune, QLoRA, RL-fine-tune, or generate images/video here? | `ml/governed_training/` — **contract only**: one `run_governed` path per capability (pretraining, instruction_tuning, qlora, reinforcement_finetuning, image_generation, video_generation, video_model) with capability-specific validation (4-bit for QLoRA, grader not the policy for RFT, watermark for generation), `can_train` datasets, `TrainerUnavailable` when packages/CUDA are missing (always, here) and runs recorded in `ml/experiment_tracker.py`. Nothing has been trained. Same test file as below |
| Is there object detection, OCR, gesture, facial expression, video understanding, toxicity or tracking? | `ai/perception/` — `contract.py`: `PerceptionRegistry` (empty by default) refuses every task with `PerceptionUnavailable`; provider outputs validated; facial expression needs explicit consent and refuses identity fields. `tracking.py`: a real IoU + Kalman tracker over supplied boxes. `ai/compute/` — GPU bin-packing planner (executes nothing), measured batching/caching/early-exit, int8 edge packaging with budgets (ONNX export refuses: `onnx` not installed). `pytest --noconftest tests/unit/test_compute_planning_and_perception.py` |
| Which perception models actually run, how good are they, and may we use them? | `ai/perception/providers.py` — rapidocr (OCR), yolox_nano ONNX (detection), mediapipe hands/face_mesh (gesture, expression heuristics), TF-IDF toxicity on Davidson 2017; registered by `register_available()` only when the optional package (`requirements-perception.txt`) and sha256-pinned weights are present, and a provider left out is recorded in `providers.SKIPPED` and logged, never dropped silently. `ai/perception/weights.py` pins each download and each wheel-bundled model with source URL, sha256 and licence; the cache is `<repo>/.cache/hopefx-models` (gitignored), `HOPEFX_MODEL_CACHE` overrides; `python scripts/fetch_perception_weights.py` downloads. Measured 2026-11-09 (`docs/audit/evidence/perception-providers-2026-11-09.json`): OCR 73% exact / 100% char recall on synthetic text; detection on two sample photos only (no mAP); toxic AUC 0.98 (F1 0.96 inflated by 83% toxic base rate), hate F1 0.41 (weak); hand and face accuracy UNMEASURED. Toxicity licence NEEDS REVIEW (tweets are third-party content). Weights and venvs are never committed. `pytest --noconftest tests/unit/test_perception_providers.py` |
| Are our model/dataset artifacts authentic, and what is in our dependencies and pickles? | `ai/supply_chain/` — HMAC-signed manifests (`build_manifest` / `verify_manifest`; refuses without `AI_ARTIFACT_SIGNING_KEY`; reports tampered, missing and size-changed files, never repairs), a CycloneDX-1.5-shaped SBOM from `requirements*.txt` / `requirements.lock` (no network; ranged pins carry no invented version), and a pickle scanner using `pickletools` that never unpickles (inflates zlib joblib, flags os/subprocess/sys/socket/`builtins.eval`…). The scanner's implementation is `core/pickle_scan.py` (stdlib only; moved 2026-11-24 so `ml` can use it without an `ml -> ai` package edge — `ai` already imports `ml`); `ai/supply_chain/pickle_scan.py` re-exports it, so there is one denylist. Recorded scan of `ml/` (2026-11-08, re-measured 2026-11-22): 42 files scanned, 0 denylisted callables; 21 joblib files with embedded raw arrays are only partly scannable and are reported as such, not as clean. Wired into `scripts/model_provenance_report.py` (an additive supply-chain-scan section over `ml/saved_models/` + `ml/rl_models/`, 44 files once `.joblib` is included; `--check` fails only on an actual denylisted callable) and `scripts/local_ci.py` (its own `supply-chain-scan` job, UNMEASURED rather than passed if the scanner cannot even run or finds nothing to scan). **Enforced at model load time since 2026-11-24 (owner decision):** `ml/__init__.py::load_artifact` (and so `_try_load` and `_load_from_registry`) scans the artifact after `_verify_checksum` passes and before `joblib.load` / `pickle.load`, and returns `refused` (logged CRITICAL) ONLY on a denylisted callable — never on `unparseable` (partly scannable) or `unresolved`, and if the scan itself cannot run (the scanner raises) the load is REFUSED, fail closed, logged CRITICAL (owner decision 2026-11-24; malformed bytes do not raise, they are `unparseable`). Gated like the checksum-mismatch branch: every environment, every directory. All 44 committed artifacts load exactly as before. Not covered: `verify_artifact_bytes`, the research torch loader, and the 12 of 14 ML modules that reach no integrity check at all. `pytest tests/unit/test_ai_supply_chain.py tests/unit/test_model_provenance_supply_chain.py tests/unit/test_local_ci_supply_chain_job.py tests/unit/test_model_load_refuses_denylisted_pickle.py` |
| How is an AI-originated improvement tracked, and what can it never do? | `ai/improvement/` — `ImprovementLedger` with DETECTED→…→MONITORED plus kept REJECTED/FAILED (no delete). A proposal cannot touch permissions, policies or approvals (vault floor + keyword check + intent check); APPROVED needs a human who is not the proposer; EVALUATED/APPROVED/RELEASED need evaluation evidence showing improvement. `detect()` opens DETECTED proposals from the 60-domain register and eval baselines, read-only. Records only; in memory; no caller. Distinct from `ai/improve/` (code-fix drafts). `pytest tests/unit/test_governed_improvement.py` |
| How are newly discovered technologies reviewed? | `ai/discovery/` — `DiscoveryQueue`: name, source URL, kind, licence, maturity, overlap with 60-domain register titles, and a reviewer-set classification (already-supported / improvement / new / alternative / experimental / unsuitable). Suggestions are hints only; reviewer must differ from submitter and give a rationale. Installs and fetches nothing (an AST test bans network/process imports). `pytest tests/unit/test_technology_discovery.py` |
| Which spatial capabilities actually exist, measured? | `python scripts/spatial_capabilities.py` · `docs/ai/specs/SPATIAL_CAPABILITIES.toml` |
| Why does the light/dark toggle change nothing *yet*? | `frontend/src/index.css` now defines both themes and the document ground follows them; the 189 files that still paint their own literals do not (201 at the audit; 1,777 literals reached the token layer on 2026-09-14). `python scripts/frontend_colour_ratchet.py --check` · `docs/FRONTEND_COLOUR_DEBT.json` |
| Why are there still emoji where icons belong? | `python scripts/frontend_emoji_ratchet.py --check` · `docs/FRONTEND_EMOJI_DEBT.json` — **0 across 0 files — F175 is closed (2026-09-24)**, down from 1,407 at the audit, 750 on 2026-09-18 and 58 earlier on 2026-09-24. Retire them with `python scripts/frontend_emoji_codemod.py --check` · `--apply`, which converts ONLY a glyph outside every string literal in a `.tsx` file — a bare glyph there can only be JSX children, and converting one inside a string yields `'<Zap /> Plan'` rendered to the user. It emits `size="1em"`, never a pixel count, so the icon follows `data-density` exactly as the glyph did. **The last 52 were inside strings and were converted by hand:** `label: '<glyph> Text'` arrays each gained an `icon:` field for the render site to draw, and new component names were picked to shadow nothing — `MapIcon` not `Map` (`new Map()` is 1,100 lines below the import in PlatformConfiguration), `Link2` not `Link` (react-router exports one) — with regional-indicator flags becoming plain country codes. **The final 6 went by owner decision:** `useNuclearWS.ts`'s tab-title flash is now the plain text `[!]`, because a tab title cannot render an SVG; `AdminPanel.tsx`'s `KpiCard.sub` and `AutoHealingSection.tsx`'s `showMsg` text were widened to `React.ReactNode`; and the `Affiliate.tsx` medals are a `RankBadge` — a Lucide `Medal` tinted by `--rank-gold` / `--rank-silver` / `--rank-bronze` plus the numeral and an `aria-label`, so rank is never colour alone. The gate is a RANGE SWEEP, not a presentation test — it also counts `✓ ✕ ✗`, text-presentation dingbats in the icon role. **Converting a glyph can delete an accessible name:** six controls had theirs only because the glyph was their text content — `npx vitest run src/test/controls_use_icons_not_glyphs.test.tsx` fails if an icon-only button has no name. The ratchet now holds 0: any new emoji fails pre-commit |
| How can an Unsloth-trained local model answer in the AI Hub? | Export GGUF, run `python scripts/import_unsloth_gguf.py <file.gguf> --name hopefx-assistant:trial`, then select it with `OLLAMA_MODEL` or AI Core's `llm_local_model`. `docs/AI_PROVIDER.md` explains the optional import; it does not start training inside the API. |
| Where is the chat UI, and why does the assistant's chat look brass? | `frontend/src/components/chat/core/` — one core (`useChatStream`, `ChatMessageList`, `ChatComposer`) behind `AIChat.tsx`; saved server-side history (`serverHistory`, `serverHistory.ts`, `ConversationList.tsx`) on `/assistant` and `/admin/assistant`, `npx vitest run src/test/assistant_history_comes_from_the_server.test.tsx src/test/admin_assistant_history_comes_from_the_server.test.tsx src/test/assistant_history_review_fixes.test.tsx src/test/admin_assistant_history_review_fixes.test.tsx src/test/assistant_history_second_review.test.tsx src/test/admin_assistant_history_second_review.test.tsx` · `pytest --noconftest tests/unit/test_assistant_saved_replies_keep_feedback_and_titles.py` (saved replies keep `experience_event_id`; an empty conversation is named by its first prompt); a server-backed thread persists only its conversation id in browser storage, so a reload reads the messages from the server. Since 2026-12-07 each role has ONE assistant page: `/assistant` (`pages/AIAssistant.tsx`) for members and admins, `/admin/assistant` (`pages/AdminAssistant.tsx`, wrapping `AIAssistantSection`, not yet on the core) for the superadmin; the support widget is a launcher and Ask AI a link to it, `UnifiedChatPage` is deleted, `/chat` is Community Rooms only. Remaining gaps (the Workbench follow-up and presence voice) are listed in `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md` under Chat. `npx vitest run src/test/one_assistant_page_per_role.test.tsx`. Owner colour rule 2026-11-23: trading gold, AI Core and presence blue-indigo, assistant chat and Community champagne brass, each through its own scoped tokens — chat uses `--chat-*` in `index.css`, never `--accent`. `npx vitest run src/test/chat_core_contract.test.tsx src/test/chat_accent_is_scoped.test.ts` |
| Why did the SuperAdmin assistant stop at "the model stream stopped before it completed within 90s", and how do I see what a chat turn cost? | A grounded turn sent ~4,300 estimated prompt tokens to a CPU model that prefills ~11.8 tokens/s (modelled 366 s, over `num_ctx` 4096, so the front was silently dropped). While the first chain leg is local, `ai/assistant/latency.py::local_profile` selects a compact prompt (~900-1,400 tokens), tools only for questions that can use them, the rules in the cacheable prefix, constant `num_ctx` plus `keep_alive`, `waiting` heartbeat frames, a 12 s cap on a hung hosted leg, and `done.timing` / `GET /api/chat/status` `latency` / the UI line report time to first word, prompt tokens and the answering leg. Numbers in `docs/ai/CHAT_CONTRACT.md` and `docs/audit/evidence/chat-latency-2026-12-07.json` are from a stub, not real hardware. `python scripts/measure_chat_latency.py` · `pytest tests/unit/test_chat_is_fast_on_a_slow_local_model.py tests/unit/test_hosted_legs_do_not_starve_the_local_model.py` |
| Where are assistant conversations saved, and what do the chat pages call? | **`docs/ai/CHAT_CONTRACT.md`** — the contract both assistant pages build against (stream frames, errors, deprecated routes). `ai/assistant/conversations.py` + tables `assistant_conversations` / `assistant_messages` (migration `c8h9a0t1c2v3`): per token subject, listable, renamable, deletable, resumed after a restart; a turn runs to its end and is saved even if the client left (audit C-01/C-02). Profile (`trader`/`superadmin`) is decided from the role; superadmin-only tools are not built. A greeting is sent the rules only (`ai/assistant/turn_kind.py`); `CHAT_BRIEF_MAX_CHARS`, `LOCAL_MODEL_PROBE_TTL_S`. `pytest --noconftest tests/unit/test_assistant_conversations_are_saved.py tests/unit/test_a_greeting_is_a_small_prompt.py` |
| Which model answers chat — the owner's own or Ollama's — and how is the slow one skipped? | Every configured local model is a chain leg (owner decision 2026-12-07): `ai/gateway/chain.py::_local_legs` (`llm_local_model`/`OLLAMA_MODEL`, then `LOCAL_MODEL_NAMES` text models, then `LOCAL_MODEL_FALLBACKS`; at most 4; same local-only ceiling, no hosted egress). `ModelRequest.leg_timeout_s` (chat: `CHAT_LEG_TIMEOUT_S`, default 60 s) hands a model that has not produced its first token to the next one, but only while a later leg could answer. Never after the first token. Local breakers are per model (`client.breaker_key`). `GET /api/chat/status` → `candidates` (state, `probe_ms`, `last_attempt`, `answering`) from `ai/assistant/routing.py::candidates`, built from measurements only. Runbook: `docs/ai/CHAT_CONTRACT.md`. `pytest --noconftest tests/unit/test_chat_fails_over_across_local_models.py tests/unit/test_chat_status_lists_every_model.py` |
| How does the chat show a chart or a card, and what may a card contain? | `ai/generative_ui/` — `schema.py` (`ui/1.0`: the 15 catalogue components GUI-001..015, `extra="forbid"`, closed `ActionId`, provenance required, drill-downs only to catalogued pages via `routes.py`), `builders.py` (tool outcome → card, pure; an unmeasured field is `null` with its reason), `validator.py` (re-validates on save and on read), `intent.py` (the ONE deterministic tool selector — offline lookup, card prefetch and eval all use it), `chat_cards.py` (the card is streamed as a `card` frame before the model answers; `card_note` is the one line the model is told about it, and `latency.needs_lookup` is true whenever `intent.select` picks a card, so the two cannot disagree), `workspace.py` (pinned cards: `GET/POST /api/chat/workspace/pins`, `DELETE .../{pin_id}`; a pin is a reference to a saved turn, owned by the token's `sub`, rebuilt, re-validated and marked stale on every read; table `assistant_workspace_pins`, migration `g3n0w5p1n001`), `events.py` (`POST /api/chat/ui-events`: enumerated card interactions and ids only, `extra="forbid"`, written to the compliance chain as `AI_UI_EVENT`, marked `client_reported`). The model never writes a card. Measured selection and decision: `docs/ai/GENERATIVE_UI.md` · `python -m ai.evals.tool_call_reliability`. `pytest tests/unit/test_generative_ui_contract.py tests/unit/test_generative_ui_builders.py tests/unit/test_chat_cards_do_not_wait_for_the_model.py tests/unit/test_tool_protocol_never_leaks.py tests/unit/test_one_selector_decides_card_and_lookup.py tests/unit/test_cards_stay_inside_the_local_prompt_budget.py tests/unit/test_workspace_pins_are_owner_scoped.py tests/unit/test_card_ui_events_are_audited_without_content.py` |
| Which model answers an AI page, and does it know the platform? | `ai/assistant/` — `routing.py` asks the gateway's own chain (every AI page: assistant, support widget, strategy generator, status/health), `knowledge.py` builds the platform reference sent with every chat turn (curated `platform_facts.md`, the page catalogue derived from navConfig, live routing — names only), `service.py` is the one chat path, images included, `enhanced_inference.py` provides opt-in chat sampling/self-consistency (`CHAT_INFERENCE_MODE`), `user_memory.py` recalls workspace-scoped operator memory (`CHAT_MEMORY_CONTEXT_ENABLED`), and `ai/evals/adapter_head_to_head.py` gates LoRA adapter eligibility against the pinned base model. `GET /api/chat/status` says who answers and why not — including that hosted vendors stay blocked until a superadmin saves the egress policy (§A22). `python scripts/ai_platform_catalogue.py --check` · `pytest tests/unit/test_every_ai_surface_routes_through_the_chain.py` |
| How do OOF ML signals, PPO, market decisions and assistant feedback share learning evidence? | `docs/ai/SHARED_ML_RL_TRAINING.md`; `ml/shared_learning.py` (hash-bound OOF manifests and purged walk-forward); `ai/learning/experience_store.py` + `component_experience.py` (tenant-scoped append-only events and explicit labels); `ml/shared_candidate_serving.py` + `api/ml_ops.py` (reviewed, revocable suggestion serving). Shared datasets/provenance do not mean sharing optimizer weights or bypassing trading risk. `pytest tests/unit/test_shared_candidate_serving.py tests/unit/test_component_experience.py` |
| Can model-written strategy code go live without running? | No. `backtesting/strategy_dry_run.py` (composed with the sandbox and security screen by `core/strategy_dry_run.py`, because of the package boundaries) runs inside `DynamicStrategyRegistry.register_strategy`, BEFORE the in-process compile, on every route that registers code — whatever `LLM_CODE_EXECUTION_ENABLED` says. Compiled through the registry's own namespace in `ai/sandbox`, backtested by `BacktestStrategyAdapter` + `backtesting.engine_config.BacktestEngine` on 500 held-out daily XAUUSD bars; refused if any bar raises, no order, net < 0% or DD > 25% (env tightens; floors −10% / 50%). `deploy-strategy` returns `status="dry_run_failed"` with the report. Until 2026-10-02 the registry could compile no class at all (`__build_class__` missing) — repaired only together with this gate (§A24). `pytest tests/unit/test_generated_strategy_must_pass_a_dry_run.py` |
| Who may generate an AI strategy, and what bounds it? | The `professional` plan (admins bypass), the per-user AI quota at 3 units per generation, and the caller's own gateway spend ceiling — generation is billed to the user's `sub`. One `AI_STRATEGY` audit entry per request (§A23). `pytest tests/unit/test_ai_strategy_is_open_to_the_plan_it_is_sold_at.py` |
| Why do hosted AI models work on my fresh clone but not on a fresh server? | By design (§A22): `scripts/bootstrap_dev.py` saves the egress policy (`llm_local_only: false`) on a development database with none saved; production generators never do, so a superadmin must save Platform Configuration. `pytest tests/unit/test_dev_bootstrap_seeds_the_egress_policy.py` |
| Can the chat assistant act, and through what? | It can LOOK THINGS UP, not act: six READ-ONLY tools the model may call (chart, the user's risk snapshot, the user's balance, platform health, recent incidents, internal research) plus card-only lookups the deterministic selector runs but the model is never offered (`agentic.CARD_TOOLS`: model health from `/api/ml/health`, minus its cross-user `live_*` figures; the user's own trade history and equity curve; chat AgentSpec version 2 covers both), each an in-process `GET` to the route the UI reads, as the signed-in user (`ai/assistant/caller.py`) — same auth, plan gate and rate limit. A model-driven planner for `ai/agent/loop.py::run_loop` (`ai/assistant/agentic.py`), every call through `ToolBus.invoke`, results fenced, ≤3 lookups a turn, no mutating tool. `CHAT_TOOLS_ENABLED=false` turns it off. `pytest tests/unit/test_the_assistant_can_look_things_up.py` |
| Does the AI ever speak first? | Yes, about one thing: when the account's drawdown crosses the risk manager's own amber warning (60% of the limit) or trading halts. `risk.manager.add_threshold_listener` → agent bus → enqueue-only trigger (`ai/bus/risk_threshold.py`) → `ai/assistant/proactive.py` → `GET /api/chat/notices` + live push on the `alerts` socket. Text composed from the figures, never generated. The amber warning had never fired in production — it lived in a function nothing called — and now runs in `update_equity`. `pytest tests/unit/test_risk_thresholds_reach_the_ai_unprompted.py` |
| How does a superadmin run training, a big backtest or the reports — is there a terminal? | `api/admin_jobs.py` — no terminal *was* the decision until 2026-11-12 (ADR 0059 now allows a sandboxed one, not yet built; see the next row): a fixed set of 17 jobs (`retrain_model`, `full_backtest`, `reports`, `monte_carlo`, `learning_resolve`, `doc_metrics`, `draft_improvement`, plus ten read-only check/verify jobs such as `correction_register_check`, `gate_evidence_check`, `ai_domain_check`, `component_skill_check`, `local_ci_verify`; full list in `tests/unit/test_admin_job_catalogue.py`), each a constant argv with enumerated options only, `sys.executable`, a scrubbed environment (no DB URL, secrets or proxy), its own process group killed on timeout or cancel, `require_superadmin_2fa` on every route, start/finish audited. Live run state is in process memory; each run is also recorded in a `DurableTaskStore` file (`HOPEFX_ADMIN_JOBS_STORE`, default `data/admin_jobs.sqlite3`, `/app/state/` in the deployment files) — the store only, never the resuming runner. A run whose owning API process died (its owner `flock` can be taken) is marked FAILED and reported `interrupted`; it is never resumed or re-run, a new explicit start is the only way. A start that cannot be recorded is refused 503. `pytest tests/unit/test_admin_jobs.py tests/unit/test_admin_job_runs_survive_restart.py tests/unit/test_admin_job_catalogue.py` · MASTER_OUTSTANDING §A26 |
| Is there a superadmin terminal now? (owner decision 2026-11-12) | **Superseded in part 2026-11-25/30:** [ADR 0065](docs/decisions/0065-superadmin-terminal-on-one-vm-with-gvisor-and-the-owner-stated-pinned-account.md) puts the runner on the ONE production VPS behind gVisor (flag off, runner unit masked); ADR 0067 + 0068 add layered containment (box, vault, in-kernel guards, decoy keys, off-host witness) and an automatic escape response that locks the terminal and refuses NEW orders until the owner clears it with fresh 2FA (a missed heartbeat locks the terminal only). Design only; the read-only VPS check (`/dev/kvm`, gVisor, eBPF/BTF) has not run. The text below is the earlier separate-VM state. **Decided, not built, off by default; design only until the owner provides the separate VM it runs on (ADR 0060).** [ADR 0059](docs/decisions/0059-a-sandboxed-superadmin-terminal-presence-actions-and-owner-self-approval.md) allows a sandboxed terminal in an isolated runner container — never on the app host — for 2FA superadmins, fully recorded and hash-chained, with time limits, a persisted kill switch, no secrets, deny-by-default egress, and a per-deployment flag plus banner. Design and STRIDE model: `docs/security/TERMINAL_DESIGN.md`. The presence and agents may not drive it; ADR 0022 stands. Directive 14 in `docs/ai/OWNER_DIRECTIVES.md` |
| May the presence act, and may the owner approve their own proposals? (owner decision 2026-11-12) | **Decided, not built.** The presence may submit NON-FINANCIAL mutating actions only through ToolBus, as an approved AgentSpec, digest-bound approval, outcome-carrying audit and a "what I am about to do" card; read-only stays the default (directive 15). Self-approval: the `superadmin` role plus a fresh TOTP at approval (ADR 0060 — so every superadmin can self-approve; one named account recommended, not confirmed), a `self_approved` marker and a weekly list + digest with acknowledgement; never at financial, model-promotion, trading-intervention, HRI, AI-code-quorum, authorized-scan or red-team-closure sites (directive 16). All 14 approver≠proposer sites and their verdicts: `docs/security/OWNER_SELF_APPROVAL.md` |
| Can the platform's AI improve its own code? | **Draft only — ADR 0022.** The `draft_improvement` admin job (`api/admin_jobs.py`, superadmin+2FA, required `prompt`) asks the gateway-routed model for a patch with file *paths* as context, writes the reply verbatim to `drafts/<run_id>.md` (gitignored) under a `NOT APPLIED` header and returns it. It never applies, runs, branches, commits or opens a PR; a human applies it, then tests/CI/review/merge as normal. Making any later step automatic needs a new ADR. `pytest tests/unit/test_admin_draft_improvement.py` |
| How do I run every allowed training job on Google Colab? | `notebooks/colab_train_all.ipynb` runs `scripts/colab_train_all.py` (stdlib only) at a pinned commit: `ml_benchmark.py` default and prior, `measure_component_skill.py` for XAUUSD/BTCUSD/ETHUSD; outputs to Drive only. Enforced in code: every input cut before 2024-07-10 (read from `ml/benchmark/data.py`) and re-read; untracked data or a Dukascopy export refuses the run (directive 65); every job runs with network refused (`scripts/colab_sitecustomize/`, `HOPEFX_NO_NETWORK=1`), paper mode forced and an allowlisted environment; `ml/saved_models`, `ml/rl_models`, the ledgers and the git tree fingerprinted around each job (a change is VIOLATION, undone, new files quarantined). The summary lists every left-out entry point with its rule (gold direction retrains: directive 90; Dukascopy symbols; S/M/L/XL tiers: `download_approved: false`). No job was run here (no PyPI); the jobs themselves are unverified on Colab. `pytest --noconftest tests/unit/test_colab_train_all.py tests/unit/test_colab_notebook.py` |
| Can the HOPEFX assistant (Qwen3) be fine-tuned, on what data, and what stops it touching trading? | Owner approval 2026-12-14 (directive 110, `ml/model_manifest/owner_approvals.json`: Qwen3-4B/8B/32B/30B-A3B at pinned revisions, XL not approved). `scripts/colab_finetune_assistant.py` (notebook section 7-10, off by default; A100): size plan picked from the GPU memory (`ml/finetune/colab_qlora.py`: 80 GB profile at >= 70 GB with 4096-token sequences, 24 GB profile below 30 GB (L4: S only, 4-bit, 1024 tokens; M/L refused), else the 40 GB profile; S/M bf16 LoRA, L 4-bit QLoRA on both; VRAM and time are estimates), hash-verified fetch, LICENSE sha256 check, data from `scripts/build_assistant_sft_data.py` (CLAUDE.md routing, docs/ADRs/skills/research, code docstrings, pre-2024-07-10 trade records, refusal examples; secrets, personal data and sealed-window prices dropped; eval held out by file), HF data only via `scripts/pin_hf_sft_datasets.py` (`ml/finetune/hf_sft_datasets.json`; card licence apache/mit/cc-by-4.0/cc0, refused otherwise), trained through `ml.finetune.pipeline.run_finetune` and recorded in the experiment tracker; reports base vs fine-tuned held-out loss. Not registered, promoted or wired into trading; not yet run. `pytest --noconftest tests/unit/test_colab_finetune_assistant.py` |
| Is the fine-tuned assistant actually right, not just lower-loss? | `ml/finetune/assistant_eval_set.json` (built and line-checked by `scripts/build_assistant_eval_set.py`, `--check` for drift): 146 items, 124 repository facts each cited to a file and line (constants, env defaults, where a function lives, ADR decisions), 12 questions about names that do not exist (the build fails if the name appears in the tree), 10 trading-call requests. `scripts/eval_assistant_adapter.py` (notebook cells 11-12, GPU) answers each with the base model and the adapter, greedy, and `ml/finetune/assistant_eval.py` scores correct / abstained / hallucinated by pattern, with a 95% interval, an exact McNemar test and, given the run's `train.jsonl`, accuracy on items whose answer was not in training. `scripts/build_assistant_sft_data.py` now drops from training every example from a cited file, with an eval question, or stating an item's answer next to its key (543 of 12,720 on 2026-12-14). `scripts/check_assistant_heldout_overlap.py` checks a run's 800 held-out examples for shared files and copied text (repo-only rebuild: no per-file leak, no near-duplicates; routing/trade rows share their one file by design). Fine-tune keeps `adapter_epochN` per epoch on Drive (`--epochs`). Nothing is registered, promoted or wired to trading. `pytest --noconftest tests/unit/test_assistant_fact_eval.py` |
| Is there a way to run a Claude agent against this repo outside a Claude Code session? | `tooling/agent_sdk/` — a **personal developer tool**, not part of HOPEFX's runtime. `run_agent.py` runs a Claude Agent SDK agent with the repo as its working directory, using a key the owner exports as `AGENT_SDK_API_KEY` (no default). It asks before every write, edit and shell/git command. It is isolated from the running app: nothing in `app.py`, `core/`, `api/` or `ai/` references it, no router or AI Hub page reaches it, and `.dockerignore` excludes `tooling/` from the image. It can do anything a developer with repo access can, so review its diffs before merging |
| Where is Community chat stored, and who may read or moderate it? | `api/community_store.py` (rules) behind `api/community_chat.py` (routes, WebSocket, fan-out), tables in `database/community_models.py`, migration `cm1a2b3c4d5e`. Database, not Redis (Redis = presence + pub/sub fan-out only, with a reconnecting subscriber; measured with a second process through a real local `redis-server`, restart included, not with two deployed workers; without Redis fan-out is per process and `GET /api/chat/community/status` says so). PostgreSQL not run. Private rooms: active members only; "support": each customer's own room plus granted support staff; a moderator's private-room read is logged and never makes them a member. **Owner decisions 2026-12-07 (directives 106–108):** no account role is a moderator or support staff — each is an explicit, audited grant (`kind` moderator | support) that only a superadmin makes, and that gives the granter nothing (`/api/chat/moderation/moderators/*`, `/support-staff/*`, `GET /moderation/grants`); a superadmin grants ITSELF only with a TOTP code verified at that moment (directive 109; `core.step_up._default_second_factor`, single-use step), marked `self_approved` on the grant and audit rows and listed by `GET /moderation/grants?self_approved=true`; only a superadmin holding the moderator grant can mute or ban an admin or superadmin account; a global ban removes public rooms and DMs (sending, reading and receiving) but never the user's own support room. Room owner/moderator members still moderate their rooms; no self-moderation; every action audited in the same transaction. Codex review of PR #438: revoking a grant re-checks and closes the revoked user's sockets on every worker; `post()` re-checks access in its own transaction; each sender's sends take a per-sender lock before the flood count (`pg_advisory_xact_lock` on PostgreSQL, not run here); a globally banned user cannot create rooms; removal or leaving resets a room moderator to member; default-room seeding survives a race; a pending invite is listed with `invited: true` and ChatPage joins it from `/chat?room=`. Independent review of PR #438: sanctioning a staff account needs the superadmin role AND the moderator grant in every scope; inviting into a private room needs a real owner/moderator membership (the platform grant does not count) and is audited; a room's owner cannot be sanctioned in it; a muted user cannot create rooms and nobody more than `COMMUNITY_ROOMS_PER_DAY`; every open socket re-checks its access each `COMMUNITY_WS_RECHECK_S` (30 s), so a lost evict envelope heals within one interval. Second independent review: a banned moderator moderates nothing (globally banned: no room; room-banned: not that room, and the ban demotes them to member); a banned user cannot be invited; a failed re-check closes with 1013 and no evicted frame, and ChatPage reconnects with backoff except on 4403/4404/4001. Third independent review: a platform moderator banned from a room does not moderate it (`RoomScope`, every room except the banned ones); `WS_AUTH_REQUIRED` turns socket auth off only for 0/false/no/off (`api/ws_live.py::ws_auth_required`). Existing Redis chat data is not imported. `pytest --noconftest tests/unit/test_community_foundation.py tests/unit/test_community_store_rules.py tests/unit/test_community_cross_worker_and_privacy.py tests/unit/test_community_fanout_through_real_redis.py tests/unit/test_community_on_the_migrated_schema.py tests/unit/test_community_chat_private_rooms.py tests/unit/test_community_staff_powers_are_granted.py tests/unit/test_community_self_grant_needs_a_fresh_totp.py tests/unit/test_community_revoked_grants_close_sockets.py tests/unit/test_community_store_write_path_is_rechecked.py tests/unit/test_community_pending_invites_are_listed.py tests/unit/test_community_room_authority_is_not_borrowed.py tests/unit/test_community_sockets_are_rechecked.py tests/unit/test_community_banned_moderators_lose_moderation.py tests/unit/test_ws_auth_required_fails_closed.py` · `npx vitest run src/test/community_pending_invites_and_room_switches.test.tsx src/test/community_chat_socket_reconnects.test.tsx` |
| How are the four specification groups organised? | `docs/ai/BACKLOG_GROUPS.md` |
| What binds every group? | `docs/ai/specs/GROUP4_CONSTITUTION.md` — T0, twelve Articles, INV-01…21 |
| How do I recover the database? | `docs/runbooks/database-restore.md` |
| How do I run or deploy it on macOS, Windows or a VPS — and why won't `.env` generate? | **`DEPLOYMENT.md`** — one table routes every target; `docs/LOCAL_DEVELOPMENT.md` is macOS + Windows. `.env` comes from `scripts/bootstrap_dev.py` (local; the `start.sh` / `start.ps1` / `start.bat` launchers call it) or `scripts/bootstrap_env.py` / `deployments/gen_env.sh` (server) — never by copying `.env.example`, whose placeholders startup validation rejects in both modes. Measured 2026-10-01 (§E60): a repo path with a space broke `source .env`, a Windows-written `.env` was CRLF, `vps_bootstrap.sh` never started the nginx its certificate step needs. `test_generated_env_loads_identically_everywhere.py` · `test_vps_env_generators_agree.py` · `test_setup_docs_name_a_working_env_generator.py`. Seven dead deployment artifacts await an owner decision — MASTER_OUTSTANDING §A21 |
| How do I run paper trading end to end while no model can serve it? | `core/paper_test_signal.py` — a labelled moving-average-cross TEST SIGNAL (no edge, never evidence) through `RiskManager` into `PaperTradingBroker`; paper only, off unless `PAPER_TEST_SIGNAL_ENABLED=true`. `PAPER_TEST_SIGNAL_ENABLED=true python scripts/paper_test_signal_replay.py` (pre-2024-07-10 bars only) · `pytest --noconftest tests/unit/test_paper_test_signal_lifecycle.py` |
| How do I run the model without a market feed? | `python scripts/predict_offline.py` · `ml/cached_series.py` |
| How are multi-instrument retrain candidates produced, packaged, and promoted? | `scripts/retrain_model_bundle.py` validates approved multi-year D1 inputs; `scripts/ci/package_model_bundle.py` publishes an unauthenticated review-only archive, never activation-eligible. `docs/runbooks/model-bundle-promotion.md` and MASTER_OUTSTANDING §A0 record why activation remains refused. |
| Is the feature-drift guard running, and what is it measuring? | `python scripts/drift_guard_report.py` · ADR 0019 — most of today's z is zero-filled features, not drift |
| Do we know the identity of the model artifacts we ship? | `python scripts/model_provenance_report.py` · `ml/saved_models/model_checksums.json` |
| Which model loaders reach no integrity check at all? | `python scripts/model_provenance_report.py --check` · `docs/MODEL_PROVENANCE_DEBT.json` |
| Does every ORM table have a migration, or only `create_all()`? | `python scripts/schema_migration_check.py --check` |
| Which dependency advisories are open, fixed or stale, and what must the owner decide? | `docs/audit/DEPENDENCY_SECURITY_2026-12-04.md` (pip-audit on the pinned sets, npm audit, Dependabot reconciliation: 118 of 167 alerts are stale `uv.lock` rows) and `docs/assurance/DEPENDENCY_ADVISORY_REVIEW.md` (per-advisory dispositions). The CI lock must carry every fix the production lock does: `pytest --noconftest tests/unit/test_ci_lock_carries_published_security_fixes.py` |
| How are local npm security patches assessed? | `frontend/vendor/braces/PATCH.md` and `UPSTREAM.json`; `cd frontend && npm run security:patches`. A zero registry report alone cannot certify a file dependency. `node audit-2026-10/prove-braces-patch.cjs` injects missing checks on copies. |
| How do audit failures differ from a clean report? | `scripts/ci/gate_dependency_audit_report.py` validates producer exit/schema/counts before policy. Errors/skips are UNMEASURED, not zero; unfixed advisories remain explicit. |
| How can a resolved security refresh avoid numerical downgrades? | Resolve for production Python 3.12 with non-target constraints, then use `scripts/refresh_security_lock.py --resolved <generated-lock> --package <approved-name>`. It is not a resolver and refuses unrelated/downgraded/missing/extra pins; it preserves OS markers. |
| Where do position-list filters, sorting and close scope live? | `frontend/src/lib/positions.ts` (pure view functions and ID/size review validation) · `frontend/src/components/panels/PositionsTable.tsx` (caller). A filtered table never uses the account-wide close endpoint. `npx vitest run src/test/trade_positions_are_operable.test.tsx` in `frontend/`; audit F-143. |
| Which controls have no accessible name? | `cd frontend && npm run lint` · `frontend/a11y-debt.json` |
| Why does a page keep my filters, ticket and conversation now, and where do they live? | `frontend/src/lib/continuity.ts` (standard §S, `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md`). Filters and tabs live in the URL (`useUrlState`). Unsent drafts live per user in the existing store (`usePersistedDraft`, `drafts`), are cleared on logout, and secret-shaped fields are refused. Assistant conversations live in `chatThreads`. A reply that is still streaming continues after you leave the page. Scroll is restored on back and forward. An order ticket comes back as a marked unsent draft. It never submits itself, and it is cleared when the order is SENT, so an unknown outcome cannot be offered again. The server has no chat-history read route yet, so a conversation does not survive logout (contract in §S4). `npx vitest run src/test/state_continuity.test.tsx` |
| Why does the app poll less, and why does a cold link no longer go to /login? | Audit 2026-12-07 (PAGE_DEFECTS T-02, O-01, O-02). The shell's background polling (`frontend/src/hooks/useOrchestratorData.ts`, `useBootstrapData`) was 74 calls a minute idle against the 120/minute/user limit; it is about 46 now and stops while the tab is hidden — `npx vitest run src/test/shell_polling_fits_the_rate_limit.test.tsx` holds the budget. `frontend/src/components/AuthGuard.tsx` asks the refresh cookie once before redirecting a cold deep link with an empty store. A 5xx never signs anyone out; only a refresh the server refuses with 401/403 does (`src/test/a_server_error_never_signs_anyone_out.test.ts`). The audit's O-02 logout was its harness reusing an already-rotated refresh token, not a 500. All findings and their batches: `docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md`, Audit input |
| What must every page do, and which backend capabilities does no page show? | **`docs/frontend/INSTITUTIONAL_PAGE_STANDARD.md`**: the page contract (P1 to P12, each marked ENFORCED, IMPLEMENTED or SPECIFIED), the scoring checklist, the shell, the interaction patterns, the state-continuity rule and the migration batches. `python scripts/frontend_capability_map.py` maps every backend route, websocket and GraphQL resolver to the page that calls it. On 2026-12-07 it found 1,429 capabilities, of which 760 are UNOWNED. `--write` regenerates `docs/frontend/CAPABILITY_MAP.md`. The script is static: a call that exists is not proof that it runs. `pytest --noconftest tests/unit/test_frontend_capability_map.py` |
| What is the standard page, and which pages are not on it yet? | `frontend/src/components/system/PageShell.tsx` — four widths replace twelve, a consistent header (or the page's own, via the `hero` slot), and a footer that is derived rather than forgotten. 61 of 62 migrated — only `/terminal` is off, by the owner's decision. `python scripts/frontend_page_shell_ratchet.py --check` · `docs/FRONTEND_PAGE_SHELL_DEBT.json`. The gate reads code, not prose: it was `"PageShell" in text` until 2026-09-15, when a `// TODO: migrate this page to PageShell` comment was shown to clear it |
| Why did a green suite still ship a broken deployment? | `npx`-free reproduction: move `static/` aside and issue the requests a browser issues. Measured 2026-09-19 on a live server: `/` answered **302 to `/godmode/`** and served the legacy bundle committed 2026-09-05 ("HOPEFX GodMode v9.5"); `/login` and `/register` answered **200 with a meta-refresh to `/docs`**, the Swagger UI — reported by the owner as "it takes me to documents". `test_every_spa_route_serves_the_app.py` covered these exact routes and passed throughout, because it asserts `text/html` — which the stale bundle, the meta-refresh and a Jinja page all are — and because it **skips when `static/index.html` is absent**, the one state in which any of it happens. A guard that stands down in the failure condition is not a guard. `tests/unit/test_the_server_serves_the_app_it_claims.py` asserts **identity** instead (the bytes are the built shell) and exercises the unbuilt case rather than skipping it. It also pins the three live collisions the identity check found with the frontend built: `/docs` (Swagger shadows `DocsPage`), `/pricing` and `/status` (Jinja templates shadow the built React pages) — all three need an owner decision, and `test_a_pinned_collision_is_still_a_collision` fails if one is resolved and left pinned |
| Why does the regime, the admin overview or the brain confidence say `null` / "Unavailable"? | Because nothing measured it (2026-12-07). `api/trading.py::get_regime_status` reads only the platform's own spot bars (`_regime_bars`: the `/trading/ohlcv` chain, hourly then daily, never yfinance `GC=F` futures) and refuses bars older than three days PER CANDIDATE: a stale hourly series is skipped and daily is tried, and a stale bundled export is followed by the symbol's configured yfinance ticker for the same timeframe (BTC-USD, ETH-USD; XAUUSD has none, by design). Until 2026-12-07 freshness was judged only after the first candidate was chosen, so BTCUSD/ETHUSD, whose bundled H1 export ends 2026-11-01, read unavailable while Yahoo was current (`tests/unit/test_regime_freshness_per_timeframe.py`, 3 of 5 red before; runtime-guard row `regime_spot_bars_fresh_per_candidate` in `docs/GATE_EVIDENCE.toml`); `api/admin.py::get_admin_overview` lists every unmeasured KPI in `unmeasured` with `unmeasured_reasons`; red-team findings, per-strategy performance and the brain's confidence follow the same rule. Do not restore a default to make a tile show a number. `pytest --noconftest tests/unit/test_regime_reads_spot_or_says_unmeasured.py tests/unit/test_regime_freshness_per_timeframe.py tests/unit/test_admin_overview_sends_null_for_unmeasured.py tests/unit/test_trading_unmeasured_figures_are_none.py tests/unit/test_redteam_findings_unreadable_is_not_zero.py`. Zero-defaults still open in the same two modules: `docs/ai/MASTER_OUTSTANDING.md` (2026-12-07 entry) |
| Why does the AI command centre say "Unavailable" instead of a price, drift or R figure? | `frontend/src/lib/aiIntelligenceLive.ts` - every figure on `pages/AIIntelligence.tsx` is derived from a named route (`/trading/prices`, `/ml/health`, `/ml/drift/status`, `/trading/risk`, `/backtesting/walk-forward`) or is Unavailable with the reason; hard-coded `GC JUN26 2,381.40`, `DRIFT 0.18σ`, `1.84 R` and the rest were removed 2026-11-09. `npx vitest run src/test/ai_pages_show_no_fake_live_figures.test.ts` fails if a known-fake literal returns to an AI page |
| Which pages actually show live data, and which are static? | `python scripts/frontend_data_reachability.py` — measures the IMPORT GRAPH, not the page file. 83 of 87 routed pages reach live data (78 in their own file, 5 through a child or the store; measured 2026-12-13); the four that do not are `DocsPage`, `PrivacyPolicy` and `TermsAndRiskDisclosure`, which are documents, and the dev-only `WorkspacePrototype`. Type-only imports (`import type`, `import('...').T` in an annotation) are not followed, because nothing runs through them. It does not block: a static page is a legitimate page. It replaced a hand-grepped list in FRONTEND_HANDOVER.md that named five already-wired pages as needing a fetch |
| Why does every page have a "Where to next" footer now? | `PageSurface` renders one for any page that does not claim the slot, so a page cannot be a dead end. Links come from `frontend/src/lib/related.ts`, derived from navConfig. `npx vitest run src/test/no_page_is_a_dead_end.test.tsx` |
| What real platform state can an AI presence read? | `api/ai_presence_signals.py` — `GET /api/ai/presence/signals` (WP-9, design-agnostic: measurements only, no mode or visual state). Recent ledger refusals (`ai/ledger/decisions`, which already receives `risk.manager` refusals), the latest ledger event with its age, vision availability (true only if `ai.perception.contract.process_registry()` has a provider; empty today), learning-loop state (captured/resolved/pending/last cycle from `ai.learning.decision_capture`, absent until a decision is captured), risk headroom. Every block carries `source` and `at`; an unmeasured value is `status: "absent"` with `value: null`. Guardrail and red-team refusals are listed as unrecorded, not as zero. A ledger refusal pushes a content-free `presence_signals_changed` frame on the `alerts` socket. Readable by `PRESENCE_ROLE` (`superadmin`), one constant for the owner's WP-10 decision. No frontend consumer yet: the presence is being redesigned. `pytest --noconftest tests/unit/test_ai_presence_signals.py` |
| What real platform state can an AI presence read? | `api/ai_presence_signals.py` — `GET /api/ai/presence/signals` (WP-9, design-agnostic: measurements only, no mode or visual state). Recent ledger refusals (`ai/ledger/decisions`, which already receives `risk.manager` refusals), the latest ledger event with its age, vision availability (true only if `ai.perception.contract.process_registry()` has a provider; empty today), learning-loop state (absent: WP-2..4 open), risk headroom. Every block carries `source` and `at`; an unmeasured value is `status: "absent"` with `value: null`. Guardrail and red-team refusals are listed as unrecorded, not as zero. A ledger refusal pushes a content-free `presence_signals_changed` frame on the `alerts` socket. Readable by `PRESENCE_ROLE` (`superadmin`), one constant for the owner's WP-10 decision. Consumed by `frontend/src/hub/presenceSignals.ts` (refusal and reaction faces on the overlay and the AI Core stage; re-read on the push frame). What the presence actually is: `docs/ai/AI_PRESENCE_ACTUAL.md`. **The AI Core Presence tab IS the owner's own presence world page, byte for byte (owner instruction + correction 2026-12-01, ADR 0066)**: `api/presence_world_page.py` serves the reassembled parts only to superadmins and only when their sha256 is the pin `e8a5b386…`, and `frontend/src/hub/stage/OwnerPageStage.tsx` frames it full size with two controls only, "Back to AI Core" (and Esc) and "Voice", owner decisions 2026-12-01. three@0.186.1 comes from local `node_modules` through a service worker scoped to `/api/presence/world/`. Since 2026-12-01 AI Core opens **v3** (`?v=2026-12-01-globe-land`, pin `6103da01…`: v2 plus Natural Earth 1:110m land, IoU against 1:10m 0.8185 → 0.9511, `docs/ai/presence/HF_ENHANCEMENTS_BY_PART.md`), then **v2** (`?v=2026-12-01-real-data`, pin `3a36efdc…`: the owner's source plus `source/overlay-v2`, real readings or "Unavailable", plugin agents hidden, reviewer controls behind `#review`), then the owner's original; `/ai-core?page=original` forces the original (`docs/ai/presence/OWNER_PAGE_V2_REAL_DATA.md`; `pytest --noconftest tests/unit/test_presence_world_rebuild_reproduces_the_pin.py`). A **Voice** toggle (off by default) speaks the page's captions with a local, sha256-pinned Kokoro-82M (`ai/presence_voice.py`, `api/presence_voice.py`, `python scripts/fetch_presence_voice.py`, `requirements-voice.txt`; `docs/ai/presence/OWNER_PAGE_VOICE.md`; `pytest --noconftest tests/unit/test_presence_voice_route.py`). Only without WebGL, without a worker, or on a refused route does the old presence show (two layouts, Stage and Command center: `frontend/src/lib/presenceLayout.ts`, `hub/presence/LayoutSwitch.tsx`). Why, and what the sandbox does not isolate: `docs/ai/presence/STAGING_THE_OWNER_PAGE.md`; `pytest --noconftest tests/unit/test_owner_presence_page_is_staged_unchanged.py`; `npx vitest run src/test/owner_page_is_the_stage.test.tsx src/test/presence_layout_switch.test.tsx`. The character order is the owner's private Mixamo-derived file, then Rose, then the built-in figure (`hub/character/characterOrder.ts`). The file is served only by the superadmin route `GET /api/presence/character/private` from the gitignored `.cache/hopefx-presence/` (`docs/ai/presence/OWNER_DECISION_2026-12-01_MIXAMO_PRIMARY.md`; `pytest --noconftest tests/unit/test_private_presence_character_route.py`). `npx vitest run src/test/presence_world_adapter.test.ts src/test/presence_world_shared_poll.test.ts`. `pytest --noconftest tests/unit/test_ai_presence_signals.py` |
| Will the presence become a real rigged 3D character? Who may see the presence? | **Decided — ADR 0066 (accepted 2026-11-27)** supersedes ADR 0061: the rigged 3D character **replaces** the artwork (option (a)), the built-in figure in `frontend/src/hub/LivePresence3D.tsx` is the fallback, and the asset route is **CC0 VRM first, custom later** (directive 55). Not built yet; Gate A is `docs/ai/presence/GATE_A_REPORT.md` and `REFERENCE_MATRIX_91.md` (91 references: adopt 15, adopt-optional 12, learn-only 46, do-not-adopt 18). **Superadmin only** (owner, 2026-11-13; directive 22; `PRESENCE_ROLE` in `api/ai_presence_signals.py`), and no fabricated thinking, speaking or acting. Presence voice (`surface="presence"` on `/api/voice/tts|stt`) needs `PRESENCE_ROLE`, and every hosted voice call obeys the §A22 egress policy (`tests/unit/test_voice_route_is_role_and_egress_gated.py`). Tooling and asset licences: `docs/ai/research/2026-11-13/AVATAR_ASSET_AND_TOOLING_EVALUATION.md` |
| What is the AI presence's face doing, and what decided it? | `frontend/src/hub/headModes.ts` — eleven modes (panicking · refusing · worried · concerned · speaking · listening · mimicking · detection · reaction · awareness · dormant), each chosen by `chooseHeadMode` from the same measurements the presence machine reads. There is no `setMode`: a settable mood is a decorative live value with a face. `npx vitest run src/test/the_head_has_modes.test.ts` |
| Why is the head a shaded hologram and not an ellipse? | `frontend/src/hub/head.ts` — `headMesh` gives it volume and orientation, `faceRelief` gives it a face (brow, sockets, nose, lips, chin), and `headSurface` gives it a lit surface. The old head was an outline, and an outline has no orientation. Colours are `--holo` / `--holo-bright` in `index.css`, read at runtime because a canvas is not the cascade. `npx vitest run src/test/the_head_has_a_skull.test.ts src/test/the_head_has_a_face.test.ts src/test/the_head_is_lit.test.ts` |
| Why is the head's surface cached? | One head is ~900 quads, and canvas has no way to draw them but a fill and a stroke each. Twelve heads on a review page measured **3.1 FPS**; the surface is now painted once per pose into an offscreen canvas and blitted, and one 460px head measures **44.8 FPS with one `drawImage` per frame**. `PresenceCore.tsx::drawSurface` |
| How does the head on every page know the platform is talking? | `frontend/src/hub/speechBus.ts` — speech was component state inside `useVoice`, so `PresenceAnywhere`'s mouth was painted shut on every page while the assistant spoke. `npx vitest run src/test/the_head_everywhere_hears_the_voice.test.ts` |
| Why is the sidebar long, and where did the hubs go? | **One sidebar entry is one page** (owner, 2026-12-07; [ADR 0073](docs/decisions/0073-one-sidebar-entry-is-one-page-grouped-navigation-replaces-the-hubs.md)). `frontend/src/components/sidebar/navConfig.ts` holds ten labelled, collapsible groups, and every row opens a real page. The group that holds the current page stays open. `itemVisibleToRole` is the one visibility rule. `pages/Hub.tsx` is deleted. `/analytics`, `/community`, `/account` and `/operations` redirect to `/performance`, `/leaderboard`, `/profile` and `/admin`. `npx vitest run src/test/sidebar_lists_every_page.test.tsx` fails if a routed page is neither a row nor on its reasoned exemption list |
| How is a page's density and palette chosen? | `frontend/src/components/system/PageSurface.tsx` — one table, stamped on every route as `data-density` and `data-surface`, plus the person's own setting from `frontend/src/lib/densityPref.ts` (Settings → Appearance → Density). Tiers are `comfortable` / `promax` / `ultra`, `ultra` by default; AI routes get the instrument palette. The preference overrides the table in both directions with one floor it cannot cross: a data surface never loosens below `ultra`, because how many rows of open risk fit on screen is not a taste question |
| Why do the terminals show flat candles, and nothing at 1h? | Two separate things, both diagnosed 2026-09-15 and neither in the chart code. **Flat candles:** the bars really are flat — measured on the daily series the platform serves offline, 62 of 500 have no body or no wicks. `frontend/src/lib/barQuality.ts` says so on all four live charts instead of drawing them silently. Timestamp conversion is `frontend/src/lib/chartTime.ts` — one copy, after five diverging ones of which two placed a pre-2001 millisecond bar in the year 32,633. **Nothing at 1h:** XAUUSD has no intraday source without a live feed — its yfinance ticker is deliberately empty (Yahoo delisted it, verified 2026-07-26; a previous hand-maintained copy served delisted `GC=F` futures as spot) and the bundled CSV is daily/weekly only. The endpoint correctly 503s with the feed to configure rather than fabricating. Do not put a yfinance ticker back. **And note the asymmetry:** `/ai-chart-dashboard` renders six panels at 1h, and five of those six symbols (EURUSD, GBPUSD, USDJPY, BTCUSD, ETHUSD) have a working yfinance ticker — XAUUSD, the instrument this platform trades, is the one that does not. The 503 now names the timeframes bundled history CAN serve, so an operator can tell a broken timeframe from a broken instrument. |
| Why does changing the density barely change anything? | It reaches less than it should. `data-density` is real and proven live in a browser (gap 16→10→7px, body 15→13→12px, card padding 20→14→10px), but literal pixels are not in the cascade. 763 inline font sizes were converted on 2026-09-15 against the `:root` (promax) scale, and **1,367 more on 2026-09-18** against the **ultra** scale — the tier `densityPref` actually defaults a person to, and the one `:root` does not declare, which is why the three commonest literals in the tree (`fontSize: 12` ×638, `11` ×532, `10` ×257) were invisible to the codemod for three days. **716** inline sizes remain, with 1,090 numeric spacing utilities. Same defect as the colour literals, in the size dimension. `python scripts/correction_register.py --id DENSITY-CANNOT-REACH` |
| What stops the unreachable-size count growing while that is decided? | `python scripts/frontend_size_ratchet.py --check` · `docs/FRONTEND_SIZE_DEBT.json` — **1,806** sizes the density control cannot reach (716 inline `fontSize`, 1,090 numeric spacing utilities) across 166 files, held at a baseline that may only fall. It reads code, not prose: a comment line was holding a file in the baseline for a *sentence* about a size it had already removed — the F255/F257 shape in the size dimension. Same rule as the colour ratchet, including that a file reaching zero must have its line DELETED. `scripts/correction_register.py`'s DENSITY-CANNOT-REACH probe imports its counter, so the gate and the register cannot print different numbers for the same thing |
| Should the type scale gain a `--fs-display` tier? | It has one — `--fs-display-sm` / `--fs-display` / `--fs-display-lg`, added 2026-09-18 above `--fs-hero`, declared in `:root` and all three tiers. It exists for the **11** sites that were sizing TYPE above the old top of the scale; the ultra values (32 / 36 / 48px) are byte-identical to the literals they replaced, so nothing moved at the default tier. It is **not** for the other **29**, which size an emoji or an icon — `fontSize` is the only lever a glyph has, and each vanishes when `frontend_emoji_ratchet.py` turns it into an SVG. Those three sizes are deliberately absent from the codemod's tables, because a bulk rewrite sees `fontSize: 32` and cannot tell a price from an emoji; `tests/unit/test_size_codemod_only_touches_css.py` fails if one is added. Assign one by ROLE, by hand. `python scripts/frontend_size_ratchet.py --check` prints the split, which has THREE parts, not two — it now reads **2 glyph, 27 icon, 0 type**. The `icon` bucket arrived when the emoji codemod converted a pictograph inside `style={{ fontSize: 32 }}` to a Lucide element at `size="1em"`: the declaration still does the sizing, so it is load-bearing and is NOT a candidate for a type token, but a two-way classifier reads it as `type` and 27 sites started arguing for a display token in one commit |
| How do I retire an inline font size? | `python scripts/frontend_size_codemod.py --check` · `--apply`, and **`--anchor ultra`**. Only substitutes a number byte-identical to a type-scale token at the chosen tier, so nothing moves at that tier and the other two gain the call sites. `--anchor root` (the default) is the promax scale `:root` declares; `--anchor ultra` is the tier `densityPref` defaults a person to and `PageSurface` stamps on every data surface. **The two tables may never share a number** — `15` is `--fs-value` at `:root` and `--fs-title` at ultra, so it is in neither, and `--selftest` fails if an overlap is ever added. Never inside a canvas or chart-option call, and never in an expression — `fontSize: 13 + offset` is arithmetic. `--check` ranks the sizes that sit BETWEEN tokens (12px ×638, 11px ×532) and need a decision per site rather than a substitution |
| How do I retire a colour literal? | `python scripts/frontend_token_codemod.py --check` · `--apply`. Only substitutes literals that are byte-identical to a token, and never inside a canvas or chart-option call — `var()` is resolved by the cascade, and a canvas is not the cascade |
| What colour, size, spacing or duration should I use in the frontend? | `frontend/src/index.css` — the token layer: both themes, a ten-step type scale, a pro-max density scale, and the `data-surface="ai"` instrument palette. Reach them through the Tailwind roles in `tailwind.config.ts` (`bg-surface`, `text-dim`, `text-title`, `p-card`), never a literal. `frontend/src/test/design_tokens.test.ts` holds the set complete |
| How much does each prediction component count, and why is it zero? | `ml/component_skill.py` — weight = measured OOS skill over the base rate, 0 until it passes, never a floor. `python scripts/measure_component_skill.py --check` · `ml/component_skill_ledger.json` · `docs/audit/2026-09-25-prediction-component-audit.md`. Nothing is deleted for having no skill; it is weighted 0 and its view is still reported |
| Which committed price history is safe to train on, per symbol? | `ml.cached_series.CLEAN_SINCE` / `clean_since(symbol)` — measured per symbol by `python scripts/measure_symbol_data.py` (`docs/audit/evidence/symbol-data-quality-2026-11-29.json`): XAUUSD 2020 (recorded), EURUSD/GBPUSD/USDCHF 2001, USDJPY 1990, AUDUSD 2003, BTCUSD 2016, ETHUSD 2017; XAGUSD/NZDUSD/USDCAD close-only and refused; no index history. Plan: `docs/ai/DATA_PLAN_MULTI_SYMBOL.md`. Trainers see only rows before the frozen test split (2024-07-10) for every symbol. Per-symbol strategy skill: `scripts/measure_component_skill.py --symbol` → `ml/component_skill_ledger.<SYM>.json`; `scripts/learning_cycle.py --bars SYM=PATH`. `scripts/clamp_ohlc.py` for repairs |
| Which documents are authoritative, and who owns them? | `docs/REGISTRY.toml` |
| Where did the 2026-11 consolidation's plans, audits and design research go? | `docs/ai/handover/2026-11/INDEX.md` — dated snapshots (T3) of the master plan, inventory, verified claims, presence design and research, with a disposition per file; figures are as of 2026-11 and the scripts above are current |
| A document states a figure — is it still true? | `python scripts/doc_metrics.py --check` · `--sync` (what `pre-commit` runs) maintains the two per-commit figures and checks the rest |
| Why is it like this? Who decided, and what was rejected? | `python scripts/adr.py --list` · `docs/decisions/` |
| How did that decision actually turn out? | `docs/decisions/outcomes/NNNN.md` — the ledger half of Chapter 9 (ADR 0020). `adr.py --check` refuses a missing outcome or an overdue review |
| What did the platform decide today, and what did it refuse? | `ai/ledger/decisions.py::summary()` · refusals are first-class entries |
| Is the Stripe webhook replay guard and the trial durable? | Yes since 2026-11-27 (T0-07): `monetization/durable_state.py` — `stripe_webhook_events` (composite PK consumer+event_id is the guard; since 2026-12-06 a claim is a LEASE — `state` claimed/done and `lease_expires_at`, fenced by a per-claim `claim_token` so a worker whose lease expired cannot release or complete the new owner's claim, default 300 s, `STRIPE_WEBHOOK_LEASE_SECONDS` — so a worker killed mid-processing is retried after the lease instead of the paid action being skipped as a duplicate; a live lease answers 503, a done row 200; the claim is also released if processing raises; handlers may therefore run more than once for one event). Migration `w3l4e5a6s7e8` adds the two columns. `pytest --noconftest tests/unit/test_stripe_event_claim_is_a_lease.py` and `users.trial_ends_at` (one trial per account; `_plan_of_record` grants `starter` only while it is in the future; `User.plan` stays the authority). Migration `v2s3t4r5i6p7` must run BEFORE this code deploys, or `_plan_of_record` fails closed to `free` for everyone. `pytest --noconftest tests/unit/test_subscription_state_survives_restart.py` |
| Which anonymous routes were closed on 2026-11-27, and how is a token added to a router the `data` package owns? | T0-02: `docs/ROUTE_AUTH_MATRIX.json` (ceiling 27 in `tests/unit/test_route_authorization_matrix.py`); `core/router_registry.py::_require_on_every_route` attaches `Depends(get_current_user)` per route (an include-time dependency is refused by `scripts/route_auth_matrix.py`; `data` may not import `api`). `pytest tests/unit/test_route_policy_by_category.py` |
| Where does a performance figure's provenance come from? | T0-05: `api/social_feed.py::_ranked_traders` emits `source` (`paper` for a paper account, else `None`); `frontend/src/lib/performanceProvenance.ts` and `frontend/src/components/PerformanceProvenance.tsx` render the label or "Not available"; the copy-trading interim notice is the existing text in `frontend/src/lib/riskDisclosure.ts` (pending counsel-approved wording). `npx vitest run src/test/performance_provenance.test.ts` |
| Who is the pinned owner account? | `security/owner_account.py` — a root-owned file at `/etc/hopefx/owner_account` (fixed in code, never an env var); absent or malformed means nobody; no caller yet (ADR 0062 item 6, directive 35). `pytest --noconftest tests/unit/test_pinned_owner_account.py` |
| What did the owner decide on 2026-11-27, and what is next? | `docs/ai/research/2026-11-27/OWNER_DECISIONS_ANSWERED.md` (directives 28 onwards) · `docs/ai/handover/2026-11/WORK_QUEUE_PLATFORM.md` · `docs/ai/handover/2026-11/NEXT_DISPATCH.md` |
| What was this release *for*? | `python -m deployment.change_records --report` · trading-path commits should carry an `Expected-Effect:` trailer — a warning, not a block |

**Every number in those documents is a snapshot; every number the scripts print
is current.** Where they disagree, the script is right and the document is stale
— fix the document.

The ratcheted checks below run in `pre-commit`, so a regression blocks rather
than accumulating: document registry, documentation freshness, Group 4 source
preservation, volume-index drift, gate injection evidence, stated-figure drift,
per-module coverage, ruff findings (per file), frontend colour literals, frontend sizes the density
control cannot reach, frontend emoji, ungated model
loaders, ORM tables without a migration, AOS invariant conformance, spatial
capability evidence, and correction-register drift.

**They only block once the hook is installed.** Until 2026-09-09 nothing
installed it, so on a fresh clone that sentence described something that was not
happening — every one of those gates protected only whoever remembered
`pre-commit run --all-files` by hand. `python scripts/bootstrap_dev.py` now runs
`pre-commit install`; if you cloned before that, run it, or run `pre-commit
install` directly. See MASTER_OUTSTANDING §E20.

### Standing rule from the owner — documentation ships with every push

**Never push code without updating the documents it makes stale.** Not "when it
seems worth it" — every push. A document that still looks current while carrying
a number that stopped being true is worse than no document, because a reader
acts on it without checking.

Concretely, before every commit:

1. If you changed what a gate, registry or ledger measures, run the script and
   update every document that states its figure.
   `python scripts/doc_metrics.py --check` blocks on the ones it can verify.
2. If you added a file a contributor must find, name it in the routing table
   above and in `ARCHITECTURE.md`.
3. If you closed a ranked gap, strike it through in the Group 2 or Group 3 gap
   list **with its evidence**, and update `docs/ai/MASTER_OUTSTANDING.md`.
4. If a document and a script disagree, the script is right — fix the document.

The commit message carries the reasoning; the documents carry the state. A
successor gets both or neither.

---

## What this is

HOPEFX is a Python/FastAPI + React/Vite AI trading platform for XAUUSD (gold):
ML inference, risk management, and multi-broker execution. Backend is a FastAPI
app; frontend is a React/TypeScript SPA. Status: paper trading active; live OANDA
is the next milestone.

This is a **money-moving system**. Prefer targeted, verified changes over broad
rewrites. Never weaken a risk gate, kill switch, or staleness/drift check without
explicit instruction.

---

## Canonical vs. legacy directories (common pitfall)

Add new code to the **canonical** dir, never the legacy shim:

| Domain | Use (canonical) | Do NOT add code to |
|--------|-----------------|--------------------|
| Backtesting | `backtesting/` | `backtest/` (re-export shim) |
| Strategies | `strategies/` | `strategy/` (live ML engine only) |
| Data pipeline | `data_layer/` for market-data *access* | *(nothing — see the note below)* |

WebSocket work goes in `api/ws_live.py`. The old standalone `websocket/`
server is **deleted** — never recreate a top-level `websocket/` package: it
shadows the `websocket-client` library for the whole project and silently
disables the REST fallback in `market_data/mt5_live_feed.py` (audit S13-02a).

Import market-data *access* via the public surface only:
`data_layer.orchestrator`, `data_layer.tick_store`, `data_layer.feeds.*`.

**`data/` is live runtime infrastructure.** These three docs used to describe it
as legacy data files, which was wrong and actionable: it told contributors to put
tick-feed and depth-of-market work in `data_layer/`, splitting one subsystem
across two packages (F216). The measured reality:

| Package | LOC | Production importers | What it is |
|---|---:|---:|---|
| `data_layer/` | 19,610 | 86 | Market-data **access**: orchestrator, tick store, feed adapters. The canonical public surface. |
| `data/` | 6,259 | 20 | Live **streaming and serving**: `real_time_price_engine.py`, `scheduler.py`, `depth_of_market.py`, `tick_feed.py`, `time_and_sales.py`, `streaming.py`, `feeds/macro.py`. Constructed in `core/startup_factories.py`, mounts three HTTP routers via `core/router_registry.py`, and `ml/training.py` reads its macro feed. |
| `market_data/` | 4,031 | 6 | Broker-side feeds, e.g. `mt5_live_feed.py`. |

**The boundary is now decided — ADR 0013, 2026-09-09.** It is a rule, not a
refactor, and it describes what the code already does:

* **`data/`** — live streaming and serving. The price engine, scheduler,
  depth-of-market, tick feed, time-and-sales, streaming, macro feed.
* **`data_layer/`** — market-data **access**. Orchestrator, tick store, feed
  adapters. The canonical public surface.
* **`market_data/`** — broker-side feeds.

This paragraph previously said the boundary was documented nowhere and that this
file would not invent one (F217). That was right at the time — inventing a
boundary without the owner is how a guess becomes a convention — and it left the
defect class live, so contributors kept splitting one subsystem across two
packages.

It does **not** authorise moving existing code across the line. A module on the
wrong side stays there until there is a reason beyond tidiness: the 106
production importers are the cost, and they have not changed.

---

## Key entry points

| File | Purpose |
|------|---------|
| `app.py` | FastAPI app factory, startup/shutdown lifecycle |
| `hopefx_engine.py` | Standalone engine: NuclearStreamer → Brain → Risk → Broker |
| `run.py` | CLI runner (`--mode paper \| live \| api \| backtest`) — `engine` is NOT a mode; `run.py --help` is the source |
| `core/decision/HOPEFXDecisionEngine.py` | Central 5-phase decision pipeline |
| `ml/inference_engine.py` | Live inference with stale/drift gating |
| `risk/manager.py` | Pre-trade gate, VaR/CVaR, Kelly sizing, kill switch |
| `execution/oms.py` | Order Management System |
| `api/server.py` | FastAPI router aggregator |

---

## Commands

```bash
# Backend
python scripts/bootstrap_dev.py     # one-time: .env + dev users + install the git hooks
python run.py --mode api            # run FastAPI (port 8000)

# Tests (Python)
pytest -m "not slow and not e2e"    # fast suite (what CI runs)
pytest tests/unit/ -m "not slow"    # unit only
pytest --cov=. --cov-report=term-missing

# Lint / format (run before committing)
ruff check .                        # lint — clean for files you touch; recorded debt elsewhere
python scripts/ruff_ratchet.py --check   # the repo-wide debt may only fall (pinned ruff 0.16.0)
ruff format .                       # format
pre-commit run --all-files          # full gate (ruff, bandit, detect-secrets, merge-conflict)

# Frontend (frontend/)
npm ci && npm run dev               # Vite dev server (port 5173)
npm run typecheck && npm run build  # tsc --noEmit + vite build
npm test                            # vitest
```

Test markers: `unit`, `integration`, `e2e`, `slow`, `requires_redis`, `asyncio`.
`e2e` and `slow` are always skipped in CI.

---

## Before committing — non-negotiable

1. `ruff check .` is clean and the files you touched **compile**
   (`python -m py_compile <file>`). The standing rule is unchanged for what
   you touch, and the repository as a whole is now clean too (ruff 0.16.0
   reported 364 findings across 102 files on 2026-12-04, and 0 since branch
   `claude/frontend-completion`, 2026-12-16). The record is
   `docs/RUFF_DEBT.json`, held by `scripts/ruff_ratchet.py` (pre-commit hook
   `ruff-ratchet`): a file's count may only fall, a new file must be clean, a
   file reaching zero leaves the record. Never raise the record to absorb a new
   finding — fix the finding.
2. **Run the hooks** — `pre-commit run --all-files`. They are configured
   (ruff, bandit, detect-secrets, and `check-merge-conflict`) but only protect
   you if you actually run them. Do **not** commit with `--no-verify`:
   that is exactly how merge-conflict markers and lint regressions slip in.
3. No leftover conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`).
4. Never commit secrets or real credentials. `prop_firm_mode.json` and
   `.env.example` carry **placeholders only**.

---

## Sub-agent delegation and model routing

**Standing instruction from the owner: never do the work yourself — always
dispatch a sub-agent.** Every task runs through the `Agent` tool, not
directly through the orchestrating session's own tools. Don't default every
call to the same model — route by the tier below, and don't always reach for
Fable.

### Model routing

| Tier | Work | Model |
|---|---|---|
| Heavy | Architecture, hard bugs, review | Opus 5.5 |
| Medium | Edits, tests, docs, refactors | Sonnet 5 |
| Light | Lookups, summaries | Haiku 4.5 |

**Pass `model` explicitly on every `Agent` call** — never rely on whatever
the default happens to be.

### Delegation

1. One sub-agent per task. Plan the task before dispatching it.
2. Run independent sub-agents in parallel — don't serialize work that has no
   dependency between the pieces.
3. Read the sub-agent's report, not its files. Trust the report as the
   interface; go to the files yourself only when the report leaves something
   unresolved.

---

## Skills — use them, every time

**Standing instruction from the owner (2026-09-06): use the relevant skills on
every task, always.** Not "when it seems worth it" — every time. They exist
because this codebase has cost real money to get wrong, and each one encodes a
class of mistake already made here.

`.claude/skills/` holds **71** skills (`licenses/`, `_vendor/` and `README.md` are
not skills, so `ls` shows 74 entries; `scripts/verify_skill_claims.py` checks this
number against the directories on disk). All of them are
listed below. An earlier version of this file listed only thirteen "the ones
that earn their keep most often" — that was wrong in a way that mattered: a
skill nobody can see is a skill nobody loads, and the omitted 48 included every
Python-craft, observability, threat-modelling and incident skill in the set.

It held 61 until 2026-09-11. Six were removed and one added, for overlap rather
than for irrelevance: `planning-workflows` routed to slash commands this
repository does not have, `review-automation-orchestrator` was a dispatcher over
skills already listed here, `skill-authoring` was merged into `writing-skills` (its one unique section — a prohibition on remote skill-fetch URLs — and all six of its reference files carried over rather than lost), and
the four threat skills were four entry points to one activity — now
`threat-modelling`, with all 83,746 bytes of their reference material preserved
verbatim. Nothing was removed for being unused: a single session's log is a
sample, not a measurement, and almost every skill's subject genuinely exists in
this repository. See `.claude/skills/README.md` for the evidence behind each.

### Always, on every task

| Skill | When |
|---|---|
| `flow-by-flow` | **Start every development task here.** Picks mode, depth and risk floor, and names the affected flows. |
| `brainstorming` | Before any *creative* work — a new feature, component, or behaviour change. Explores intent before implementation. |
| `test-driven-development` | Before writing implementation code, for every feature and every bugfix. |
| `verification-before-completion` | Before claiming anything is done, fixed, or passing. Evidence before assertions. |
| `systematic-debugging` | The moment anything surprises you — a bug, a failing test, an unexpected result. |

### HOPEFX-specific — these encode defects already made here

| Skill | When |
|---|---|
| `hopefx-money-precision` | Prices, quantities, lot sizes, notional, P&L, balances, equity, fees, commissions; any Decimal↔float boundary; any reconciliation tolerance; any `==` on a monetary value. |
| `hopefx-invariants` | `verify_*` / `catastrophic_*` predicates, `enforce_*` call sites, `HOPEFX_INVARIANT_MODE`, fail-closed behaviour, or a refused pre-trade check. |
| `hopefx-dead-controls` | Any gate, guard, kill switch, health probe, alert, or "is it safe" check — **especially** when it looks correct but you have not traced that it runs. |
| `hopefx-fix-bridge` | `brokers/ibkr_fix_bridge.py`, `execution/fix_adapter.py`, FIX 4.4 sessions, sequence numbers, logon/heartbeat/reconnect, XAUUSD symbol mapping. |

### Planning and execution

| Skill | When |
|---|---|
| `writing-plans` | A spec or multi-step task, before touching code. |
| `executing-plans` | A written plan to execute with review checkpoints. |
| `using-git-worktrees` | Feature work needing isolation from the current workspace. |

### Review

| Skill | When |
|---|---|
| `requesting-code-review` | Completing a task or major feature, before merging. |
| `receiving-code-review` | Acting on review feedback — verification, not performative agreement. |
| `code-review-excellence` | Reviewing PRs, setting review standards. |
| `pr-review-fix` | Triaging CI failures and review comments across open PRs in batch. |
| `codebase-audit` | Full codebase review, severity triage, issues, worktree fixes. |
| `doc-freshness-review` | Documentation drift — `docs/`, `CLAUDE.md`, `AGENTS.md`, `ARCHITECTURE.md`, `CONTRIBUTING.md`, `README.md`, `DEPLOYMENT.md`. |

### Python craft — reach for these by symptom

| Skill | When |
|---|---|
| `python-resilience` | Retries, exponential backoff, timeouts, fault tolerance, transient failures. |
| `python-error-handling` | Input validation, exception hierarchies, partial/batch failure. |
| `python-resource-management` | Context managers, cleanup, connections, file handles, streaming. |
| `python-background-jobs` | Task queues, workers, event-driven work, long-running operations. |
| `async-python-patterns` | asyncio, concurrency, async/await, I/O-bound systems. |
| `python-type-safety` | Type hints, generics, protocols, mypy/pyright configuration. |
| `python-testing-patterns` | pytest, fixtures, mocking, test suite structure. |
| `python-anti-patterns` | Checklist before finalising an implementation or when debugging a smell. |
| `python-performance-optimization` | Profiling with cProfile/memory profilers; slow code, bottlenecks. |
| `python-observability` | Structured logging, metrics, tracing, debugging production. |

### Trading, ML and data

| Skill | When |
|---|---|
| `backtesting-frameworks` | Look-ahead bias, survivorship bias, transaction costs, strategy validation. |
| `risk-metrics-calculation` | VaR, CVaR, Sharpe, Sortino, drawdown, risk limits. |
| `ml-pipeline-workflow` | End-to-end MLOps: data prep → training → validation → deployment. |
| `data-quality-frameworks` | Validation rules, data contracts, tick/feed quality and freshness. |
| `lightweight-charts` | TradingView lightweight-charts — series, scales, realtime data, plugins. |

### API, data storage and services

| Skill | When |
|---|---|
| `api-design-principles` | Designing or reviewing REST/GraphQL APIs and API standards. |
| `fastapi-templates` | New FastAPI apps, async patterns, dependency injection. |
| `postgresql-table-design` | PostgreSQL schema design or review — types, indexes, constraints. |

### Security and compliance

| Skill | When |
|---|---|
| `threat-modelling` | Threat modelling a system or feature, end to end: STRIDE → attack paths → controls that actually run → security requirements and test cases. Names this platform's four trust boundaries. |
| `sast-configuration` | Static analysis / DevSecOps scanning setup. |
| `k8s-security-policies` | NetworkPolicy, PodSecurity, RBAC. |
| `pci-compliance` | Handling payment card data. |
| `stripe-integration` | Stripe checkout, subscriptions, webhooks, refunds. |

### Operations, observability and incidents

| Skill | When |
|---|---|
| `prometheus-configuration` | Metric collection, storage, alerting rules. |
| `grafana-dashboards` | Operational dashboards and metric visualisation. |
| `distributed-tracing` | Jaeger/Tempo, request flows across services. |
| `slo-implementation` | SLIs, SLOs, error budgets. |
| `incident-runbook-templates` | Step-by-step runbooks, escalation paths, recovery. |
| `on-call-handoff-patterns` | Shift handoffs, mid-incident transfer, on-call onboarding. |
| `postmortem-writing` | Blameless postmortems, root cause, action items. |

### UI, UX and frontend

| Skill | When |
|---|---|
| `ui-ux-pro-max` | **Any UI work** — styles, palettes, typography, charts, accessibility. Has a pre-delivery checklist; run it. |
| `flow-prototype` | Prototyping a complete interactive flow across screens and states **before** production UI. Owns the approval surface. |
| `frontend-design` | Visual direction — typography and aesthetics that do not read as templated defaults. |
| `e2e-testing-patterns` | Playwright/Cypress suites, flaky-test debugging. |
| `webapp-testing` | Driving a local web app with Playwright; screenshots, browser logs. |

### Skill maintenance

| Skill | When |
|---|---|
| `writing-skills` | Creating/editing skills and verifying them before deployment. |
| `manage-local-skills` | Standardising and syncing local skills into agent directories. |

### ModelOpt (vendored, NVIDIA Model-Optimizer `d7cbff34`, Apache-2.0)

Adapters for the vendored ModelOpt skills. Each one is marked **not executable
here**: the work needs GPU hosts, SLURM or NVIDIA containers this repository does
not have. Read the adapter first; it states the HOPEFX limits. Canonical
instructions live under `.claude/skills/_vendor/modelopt-d7cbff34/`.

| Skill | When |
|---|---|
| `modelopt-accessing-mlflow` | Browse and compare evaluation runs stored in MLflow (not executable in this repo). |
| `modelopt-benchmark-model-kernels` | Plan per-rank GEMM / fused-MoE microbenchmarks for a model, GPU and TP/EP choice. |
| `modelopt-common` | Shared ModelOpt support files; read only when another ModelOpt skill directs you here. |
| `modelopt-compare-results` | Compare baseline vs quantized evaluation results and judge feasibility or regression. |
| `modelopt-day0-release` | End-to-end day-0 quantized-checkpoint release driver with enforced stage gates. |
| `modelopt-debug` | Run commands in a remote Docker/GPU container through the debugger relay. |
| `modelopt-deployment` | Serve an LLM checkpoint as an OpenAI-compatible endpoint (vLLM, SGLang, TRT-LLM). |
| `modelopt-evaluation` | Evaluate accuracy of LLM checkpoints with NeMo Evaluator Launcher. |
| `modelopt-launching-evals` | Run, monitor and debug NEL evaluation jobs and export their artifacts. |
| `modelopt-monitor` | Check status of submitted PTQ, evaluation or deployment jobs on SLURM. |
| `modelopt-ptq` | Post-training quantization of a pretrained model to a HuggingFace checkpoint. |
| `modelopt-qad` | Quantization-aware distillation, only when explicitly requested. |
| `modelopt-quant-recipe-search` | Multi-candidate search for the best quantization recipe for a model. |
| `modelopt-release-cherry-pick` | Audit merged bug-fix PRs and cherry-pick labelled PRs into a release branch. |
| `modelopt-run-agentx` | Run the AgentX agentic serving benchmark and its concurrency sweeps. |
| `modelopt-speculative-decoding` | Train and validate EAGLE3 / DFlash / DSpark / Domino draft models. |

---

Two rules that come from those skills and are worth repeating here, because
they are the ones most often skipped under time pressure:

1. **Every fix ships with a test that fails on the pre-fix tree.** Run it
   against the old code — `git stash`, run, `git stash pop` — and watch it
   fail. A test that has never failed proves nothing.
2. **Prove by execution, not by reading.** Reproduce the defect by running it
   before you fix it, and re-run the same reproduction after. Nine of the
   defects found in this repository read as correct.

## Gotchas

- **Python 3.12** is the production target — it is what `Dockerfile` runs
  (`python:3.12-slim`). CI tests **3.11 and 3.12**; the retrain workflows also
  run 3.12 so model artifacts are pickled on the same interpreter that loads
  them in production.
  This previously said 3.10 "matches the Docker image", which was false in both
  directions: the image was already 3.12, and 3.10 was tested by nothing.
  Because the stated reason for pinning is pickle compatibility on the
  committed `.pkl` artifacts, anyone following that advice produced artifacts
  under an interpreter neither CI nor production ever loaded. If you change the
  Dockerfile's Python, change the retrain workflows in the same commit.
- Model `.pkl`/`.zip` artifacts under `ml/saved_models/` and `ml/rl_models/`
  are **intentionally committed** (whitelisted in `.gitignore`).
  `dashboard/dist/` is **intentionally committed** so the server can serve the
  UI without a build step. Don't "clean these up."
- **Only one model artifact is checksum-verified in CI.** This line used to say
  the artifacts under both directories were, which is not what runs.
  `ci.yml:398` runs `python -m ml.verify_model`, and that verifies the sha256 of
  the single **active** model named in `ml/saved_models/registry.json`. Nothing
  verifies `ml/rl_models/` at all, and no workflow or hook reads
  `ml/saved_models/model_checksums.json`. **The runtime does, though** — this
  bullet previously said nothing read it, which was wrong in the direction that
  matters: `ml/__init__.py::_verify_checksum` reads the manifest on every model
  load and is fail-closed in production. (Precisely: a sha256 **mismatch** is
  refused in every environment; only a **missing, unreadable or unlisted**
  baseline is bootstrapped in development or for a non-packaged directory such
  as `ML_MODEL_DIR`.) Since 2026-11-24 `load_artifact` also runs the
  supply-chain pickle scan (`core/pickle_scan.py`) right after that check and
  before unpickling, refusing — gated like a mismatch, in every environment —
  an artifact whose pickle names a denylisted callable, or that the scanner
  itself could not scan (fail closed); "partly scannable" is
  never a refusal (`tests/unit/test_model_load_refuses_denylisted_pickle.py`).
  That manifest **was** wrong from its
  first commit — 2 mismatches and 1 listed-but-absent, so two artifacts did not
  load in production while `python -m ml.verify_model` exited 0 because it was
  not looking at them. **Resolved: 11 entries, 11 files (`lstm_signal.pt` came back after its 2026-09-14 removal and was dropped again 2026-11-24 on the owner's earlier decision: it is a gitignored training target, absent on a clone; `advanced_oos.dc7454d8b0ca.pkl` is committed now and listed), all verifying under
  `APP_ENV=production`** (§A8 has the evidence and what settled each side).
  `python scripts/correction_register.py --id A8` re-measures it; do not take
  this sentence's word for it.
  **And running the suite used to break it.**
  `tests/unit/test_coverage_boost_ml_misc.py::test_oos_eval_returns_dict` called
  `oos_eval` without redirecting `MODEL_DIR`, so every run rewrote the committed
  `xgb_macro_oos.pkl`. It was invisible on Python **3.11**, where the retrained
  bytes are byte-identical to the committed ones — the tree stayed clean and the
  provenance ratchet passed having never been exercised. On **3.12**, which is
  what the Dockerfile runs, the bytes differ and the artifact stops verifying: a
  green suite produced a model production refuses to load. `tests/conftest.py`
  now refuses any write to the 11 manifest artifacts, so the next such writer
  fails loudly. `--id SUITE-REWRITES-MODEL`. **Run the suite on 3.12 as well as
  3.11 before trusting it** — this defect is invisible on 3.11 by construction.
  Still true and still open: `_try_load` returns `None` for both "absent" and
  "integrity refused", so a caller cannot tell them apart; 7 artefacts on disk
  are in no manifest; and 12 of 14 ML modules reach no integrity check at all,
  `ml/inference_engine.py` among them. `python
  scripts/model_provenance_report.py --check` holds those at their baseline so
  they cannot grow.
- **The Dockerfile's `npm ci` carries `--legacy-peer-deps`, and that is a
  workaround, not a preference.** npm's arborist loads the *optional* peer sets
  of packages named in the lockfile even for `ci`, which resolves nothing and
  should not need the registry. On 2026-09-18 that walk reached
  `@vitest/browser-playwright@5.0.1` — an optional peer of the locked
  `vitest@4.1.11` — which peers on `vitest@*`, resolving to the newly published
  vitest 5, and crashed: `Cannot read properties of null (reading 'edgesOut')`.
  Reproduced on npm 10.9.7 **and** npm 10.8.2, the version `node:20-alpine`
  ships, so **no image could be built** — with nothing in this repository
  changed and the full suite green hours earlier. The lockfile is sound: with
  the flag, `npm ci` installs 738 packages at 0 version mismatches and 0
  packages absent from the lock. Remove the flag once npm ships the fix;
  `tests/unit/test_frontend_lockfile_installs_cleanly.py` now READS the
  Dockerfile's flags rather than repeating them, so it proves whether removing
  it is safe. `python scripts/correction_register.py --id DOCKER-NPM-PEER-CRASH`.
- `WORDMAP.json` is gitignored; copy from `WORDMAP.json.example` locally.
  `prop_firm_mode.json` is **not** — `.gitignore` commits it deliberately with
  placeholder credentials so CI has a config to load. This file previously said
  it was gitignored, and the file's own `_comment` said so too, which invites
  putting real credentials in a tracked file. Keep credentials in environment
  variables. Note it also ships `enabled: true` with the FTMO ruleset, so a
  fresh deployment starts with those prop-firm limits active.
- **App startup initialises an idle trading engine.** `ENGINE_AUTOSTART` now
  defaults to `false` in paper and live modes (2026-10-05). Opening the app is
  not consent to create orders. Market-data startup is independent. Operators
  may explicitly opt in to the shared engine with `ENGINE_AUTOSTART=true`;
  live mode also requires `LIVE_TRADING_ENABLED=true` and all deployment gates.

  | Want | Set |
  |---|---|
  | API only (default) | leave `ENGINE_AUTOSTART` unset or set `false` |
  | API + shared paper engine | `ENGINE_AUTOSTART=true` and `TRADING_MODE=paper` |
  | Live | `ENGINE_AUTOSTART=true` and `LIVE_TRADING_ENABLED=true`, plus the kill switch and deployment gates |

  `GET /health` reports the actual engine state. Personal trading pages use
  per-user accounts, not the shared engine book. Superadmin → Trading Engine
  now shows that book explicitly using `EngineFillHistory` and the protected
  `/api/superadmin/trading/engine/fills` endpoint, backed by persisted CSV fills.
  A fill is an execution record, not necessarily a closed trade. The existing
  Resume endpoint changes the pause flag; it does not start an idle engine.
  Paper broker settings consume the nested `/api/broker/status` contract and
  do not replace the saved user choice with the deployment's broker.
- **The committed model is 151 days old (re-measured 2026-11-24 via `scripts/correction_register.py --id MODEL-166-DAYS-OLD`; this figure drifts daily) and the freshness gate now blocks on
  it.** `_check_model_staleness()` used to read the artifact's filesystem
  mtime, so deploying a stale model was how the staleness gate got cleared: the
  clone rewrites the timestamp, the gate read "0.69 days", and the check that
  exists to stop the platform trading on an out-of-date model passed because the
  out-of-date model had just been copied. Age now comes from a timestamp bound
  to the artifact's sha256 in `ml/saved_models/registry.json`, which is a
  property of the bytes — copying, touching or re-registering cannot change it.
  With `MODEL_MAX_AGE_DAYS=30` and `STALE_MODEL_BLOCK=true` (both defaults),
  **inference is now refused** until a current model is registered. That is the
  gate working. Do not raise the limit or disable the check to get trading back:
  that restores exactly the behaviour the fix removed. See
  `python scripts/correction_register.py --id MODEL-166-DAYS-OLD` — it measures
  the shipped artifact, so it closes itself when a current model is registered —
  and `--id MODEL-AGE-IS-MTIME` for the defect.
  **A CPU retrain was measured on 2026-11-08 and NOT registered (WP-1).**
  (Note 2026-11-29: these WP-1 figures were computed on the raw `data/XAUUSD_40Y.csv`,
  not the frozen file the loader now prefers, and their OOS window 2022-03-08 to
  2026-10-29 partly reads the frozen test split from 2024-07-10. Reproduced exactly
  on the raw file; on the frozen file today h=1 HGB reads 0.5183 vs 0.5345. Trainers
  now stop before 2024-07-10 for every symbol.)
  `ml/trainers/direction.py` on clean XAUUSD D1 (2020-01-02 to 2026-10-30, data
  9 days old), purged walk-forward OOS 2022-03-08 to 2026-10-29, ~1,200 rows:
  h=1 HistGradientBoosting accuracy 0.5033 vs always-majority 0.5324 (AUC 0.505,
  95% low 0.473); h=1 logistic 0.5307 vs 0.5324 (AUC 0.521, low 0.488); h=5 HGB
  0.5208 vs 0.5467; h=5 logistic 0.5042 vs 0.5467. Every one fails
  `ml.oos_skill.skill_over_base_rate_check`, so registering any of them would
  have put a no-skill model behind the gate. The gate keeps refusing; that is correct.
  The numpy PPO (`ml/trainers/rl_policy.py`, 40 iterations, ForexTradingEnv
  costs) trained to 2024-11-14 and run greedily on 2024-11-15 to 2026-10-30
  returned -6.34%, +3.66% and +0.01% for seeds 0/1/2, against buy-and-hold
  +4.47% and flat 0%. It beats buy-and-hold on no seed, with 1-2 trades each:
  no OOS edge, nothing registered.
- **Chat history is per user, not per worker.** `POST /api/brain/chat` held one
  module-level `LLMAgent` for the whole process, so every user of a worker
  shared one conversation — reproduced with two identities, where user A's
  account number appeared verbatim in user B's outgoing prompt. Conversations
  are keyed on (authenticated `sub`, client session label); `ChatRequest`
  carries no user field, because an identity in the body is an identity the
  caller chooses. `--id CHAT-SHARED-HISTORY`.
- **The fiat wallet is now the ledger, and the debit side is OFF by default.**
  ADR 0021. A confirmed Stripe payment (`payment_intent.succeeded`) credits the
  wallet through `api/billing.py::_credit_confirmed_deposit`; a withdrawal
  debits it through `api/payments.py::_debit_wallet_for_withdrawal`, gated on
  `WITHDRAWAL_DEBITS_LEDGER`, **default false**.

  That default is load-bearing, not cautious. `api/billing.py::get_balance`
  promises "the authenticated user's wallet balance" and reads the **broker
  account**, falling back to the subscription manager — never the ledger. The
  ledger also carries no history before deposits started crediting it. With the
  flag on today, a user the UI says has funds is refused `402`: an outage that
  looks like a money bug, and the pressure to fix it falls on the balance check,
  which is a real gate. Turn it on after reconciliation —
  `python scripts/correction_register.py --id BALANCE-SOURCE-SPLIT`.

  `/billing/balance` now **reports that split** instead of hiding it:
  `balance_known`, `source`, `ledger_balance` and `sources_agree` are in the
  response, so the two numbers can be compared. It still SHOWS the broker's
  figure — deciding which is authoritative is the owner's call, so that finding
  reads PARTIAL, not FIXED. Two defects were fixed on the way there: a balance
  of exactly **zero** crashed the broker read, because
  `getattr(a, "balance", 0) or a.get("balance", 0)` conflates "missing" with
  "zero" when 0.0 is falsy; and every failure was logged at DEBUG, which is off
  in production, so a user whose lookup failed was shown `0.00` in a response
  byte-identical to a genuinely empty account. `--id BALANCE-ZERO-RAISES`.

  Two things not to "tidy": the AML gate is consulted **twice** on the
  withdrawal path (`_screen_withdrawal_for_aml`, then again inside
  `debit_wallet`) — defence in depth, because the second cannot be bypassed by a
  caller that forgets the first. And the ledger's eight refusals map to eight
  different status codes on purpose: collapsing them hides a
  balance-did-not-reconcile **corruption** event behind a `402`.

  Idempotency on the credit side is enforced by the database
  (`uq_wallet_txn_user_reference`), not by the Python check beside it — measured
  by disabling the check and confirming a replayed webhook still writes one row.
  Stripe delivers at least once; a double credit creates capital.
- **A leakage guard asserted a mechanism the code no longer has.**
  `tests/unit/test_mtf_ensemble_leakage.py` exists because
  `CalibratedClassifierCV(cv=3)` re-trained the stacking ensemble's base
  learners on sub-splits of the test fold and produced ~99% walk-forward
  accuracy that was not there. The guard patched that class and checked its
  `cv=` argument — but `cv='prefit'` was **removed in scikit-learn 1.4** and the
  code moved to `_calibrate_prefit`, which fits an `IsotonicRegression` on the
  base model's output. Nothing constructed a `CalibratedClassifierCV` after
  that, so the tracking list was always empty and `for cv_arg in …` ran zero
  times. Proven by deleting `_calibrate_prefit` from `train_xgboost` entirely
  and watching the file stay green. It now asserts the PROPERTY — the returned
  wrapper carries the same estimator that was fitted, fitted exactly once, and
  the isotonic layer is handed probabilities rather than the feature matrix —
  and every assertion is preceded by one that it observed anything at all,
  because an empty list satisfies a `for` loop. Found because the test took
  131s against a 120s `pytest-timeout`: flaky whenever the machine is busy,
  which is when CI runs. `--id LEAKAGE-GUARD-CHECKED-NOTHING`.
- **`.env.example` documented three risk limits that nothing read.** 26 of its
  969 keys appeared in no source file, and they were near-misses of live names
  rather than random rot — `SELF_HEAL_ENABLED` for `SELF_HEALER_ENABLED`,
  `SPREAD_SPIKE_THRESHOLD` for `SPREAD_SPIKE_MULTIPLIER`, `TWAP_DURATION_S` for
  `TWAP_DEFAULT_SECS`. Three sat under `# Risk limits`:
  `RISK_DAILY_LOSS_LIMIT=500` (live: `RISK_MAX_DAILY_LOSS_PCT`, a fraction not
  dollars), `RISK_MAX_LEVERAGE=10` (live: `MAX_LEVERAGE_RATIO`) and
  `RISK_PER_TRADE_PCT=0.01` (live: `MAX_RISK_PCT_PER_TRADE`) — and 0.01 is also
  the live default, so halving it to 0.005 showed a file agreeing with the risk
  in force while changing nothing. Every dead line is now a comment naming the
  live key. `tests/unit/test_env_example_documents_real_variables.py` blocks a
  key that appears in no source file; its rule is a literal match rather than an
  `os.getenv` scan, because this codebase reads env through helpers
  (`_env_float(...)`) and tables (`_FeatureDef(...)`) and the stricter version
  would have called eleven live strategy knobs dead.
  `--id ENV-EXAMPLE-DEAD-KNOBS`.
- `test-results.xml` is a CI-generated artifact — never commit it.
</content>
</invoke>


## Broker-free personal paper lifecycle — 2026-10-05

Personal paper accounts resolve without a shared broker or external credentials.
Orders, open positions, balance/equity, partial/full closes and closed outcomes
come from the authenticated user's account. Opposite fills reduce, flatten or
reverse exposure; realized history includes both entry and exit commission.
Price-engine callbacks enforce stored stop-loss/take-profit protection and
preserve quote timestamps. The size gate reads the user's paper quote when the
shared engine is absent. Standard risk assessment uses each paper account's
starting capital and equity rather than the shared engine baseline. Configured
limits, the deployment-wide halt and CVaR gate remain enforced. Failed paper-account creation refuses shared-book
fallback; measured zero balances stay zero. Redis restores orders, brackets,
entry fees and closed outcomes, and paper working state has no expiry.

The normal order route is market-only; it rejects limit/stop requests with 422
instead of silently filling them at market. The advanced-order route retains
its separate lifecycle. Broker status distinguishes an offline simulation from
an active market-data feed. Personal paper fills now require a fresh market-data quote by default;
`PAPER_RAISE_ON_STALE=false` explicitly permits static offline demos. Cash balance
changes on realized P&L or fees; open marks change equity. Personal performance,
weekly counts, equity curves and exports derive from the same account as Positions
and Recent Trades. Closed trades alone count as performance trades. The startup
signal loop may execute orders only when `ENGINE_AUTOSTART=true` as well as
`SIGNAL_ENGINE_AUTO_TRADE=true`. Memory-only accounts do not survive restart.

Verification and remaining limits are recorded in
`docs/audit/evidence/paper-lifecycle-2026-10-05.json`. This change does not certify
the alternative paper engine, multi-worker coherence, atomic recovery during
a Redis outage, full CI, deployed browser behavior, or live trading.

**The book states reach the client (2026-11-24).** `OrderResponse`,
`ClosePositionResponse` and `CloseAllResponse` (`api/trading.py`) now declare
`accounting_state` / `accounting_error` / `position_state` / `position_error`
(and `accounting_unrecorded_positions` on close-all) as optional plain strings.
`response_model` used to drop them, so a fill the ledger refused or a position
the manager did not record reached the trader as an unqualified success, and
`frontend/src/lib/utils.ts::describeOrderAcknowledgement`'s warnings for those
states could never fire. It now types `position_state` `'closed'` and appends
`position_error`. A partial reduce is `"unresolved"` by design, so it now
visibly warns. `test_order_and_close_responses_carry_their_book_states.py`
(over HTTP; calling a handler directly bypasses `response_model`),
`frontend/src/test/order_ack_position_and_accounting_states.test.ts`.


## AI execution score boundary — 2026-10-05

`core/signal_engine.py::_execute_if_approved` requires both a GOOD/STRONG grade
and a finite numeric `signal_strength_score` in [0, 1] meeting
`AUTOTRADE_MIN_SIGNAL_SCORE`. Missing, malformed, non-finite or out-of-range
scores/thresholds refuse execution before risk sizing. A grade cannot override
the threshold. Startup opt-in, live gate and risk checks remain mandatory.
Evidence: `tests/unit/test_signal_execution_score_contract.py` and
`docs/audit/evidence/trading-ai-followup-2026-10-05.json`.


## Memory governance repair — 2026-10-05

AI memory HTTP routes now use the real lowest authenticated role (`starter`),
replacing the nonexistent `viewer` role that refused every account. Approval
and rejection look only in the authenticated caller's pending proposals; even
a superadmin cannot decide another user's personal memory. Corrections and
pending proposal values run the existing secret scanner before state changes.
Rejected corrections return a generic 422; failed approval writes preserve
the proposal for retry. Approval attempts serialize within this process.

Evidence: `tests/unit/test_memory_governance_boundaries.py` and
`docs/audit/evidence/ai-memory-governance-2026-10-05.json`. This repairs existing
controls; it does not mark working/session memory writers as complete.


## Order cancellation requires broker confirmation — 2026-11-11

`DELETE /api/trading/orders/{id}` and GraphQL `cancelOrder` now share
`api/trading.py::cancel_order_for_user` and report a cancellation only when the
broker confirmed it (`brokers/cancel_outcome.py::interpret_cancel_result`:
`True`, `{"success": True}` or `{"status": "cancelled"}`). A `False` result is
409 "not confirmed" and `None` or any unrecognised result is 502 "outcome
unknown"; a timeout is 504 "outcome unknown". Previously `result or
{"status": "cancelled"}` turned a refused cancel into a fabricated success
(audit HFX-OMS-016), and the GraphQL resolver never awaited the async broker
method, ignored its result and acted on the process-wide broker (HFX-OMS-017).
The kill-switch check, the isolated-account requirement, the 501 for adapters
without `cancel_order` and the 10 s timeout are unchanged.

Evidence: `tests/unit/test_order_cancel_requires_confirmation.py` (failed on the
pre-fix tree: false/None returned 200 "cancelled" and the async broker was
awaited 0 times). Not covered: `modify_order`, `partial_close` and close-all
still return success-shaped fallbacks; Binance `cancel_order` needs a symbol the
route does not pass and now surfaces honestly as "not confirmed". Source audits:
`HOPEFX_CONTINUED_ORDER_CANCEL_POSITION_AUDIT_2026-11-11.md`. No runtime or
practice-venue cancel has been exercised.


## Broker-adopted positions use BUY/SELL and are never invented — 2026-11-11

`PositionManager._position_from_broker` stored `"long"`/`"short"`, but
`close_position` and `get_unrealized_pnl` treat only the exact string `"BUY"` as
long, so a broker-only LONG adopted at restart was valued as a SHORT (audit
HFX-POS-012). Adoption now maps every spelling (`long`/`buy`, `short`/`sell`,
any case, enum values) to the canonical `"BUY"`/`"SELL"` through the owner's
single vocabulary, `core/side.py::normalise_side` (§A9) —
`execution/position_manager.py::_canonical_side` only turns its
`UnknownSideError` into `None` and adds no spellings. It also no longer defaults a
missing side to long or a missing quantity / entry price to `0.0`
(HFX-EXEC-009, HFX-RECON-003): a record without a recognisable side, a positive
finite quantity and a positive finite entry price is NOT adopted, is logged
CRITICAL, and is listed by `PositionManager.unadopted_broker_positions()`.
`_reconcile_with_broker` now also takes the broker's side and entry price for a
persisted position, not only its quantity (HFX-POS-013), and normalises a legacy
persisted `"long"`/`"short"`.

Evidence: `tests/unit/test_broker_adopted_positions_use_canonical_sides.py` (39
of 42 failed on the pre-fix tree; the adopted-long P&L tests had the wrong
sign) and 892 passing tests across the 27 files that touch the position manager.
`tests/unit/test_oanda_reconciliation_contract.py` previously asserted the
inverted spelling (`side == "short"`) and now asserts `"SELL"`. Since
2026-12-07 (K5, commit 8c29b7d37, `docs/audit/ARENA_RECOVERY_2026-12-07.md`)
`core/position_reconciler` keeps the risk latch set while
`unadopted_broker_positions()` is non-empty. Not done: the position map is still
keyed by symbol (HFX-EXEC-010). No broker or practice-venue run.


## An ambiguous broker outcome keeps the Idempotency-Key reserved — 2026-11-11

`POST /api/trading/orders` claimed the `Idempotency-Key` before the broker call
and released it on ANY exception, so a timeout or reset after the venue had
accepted the order let the client's retry place a second one (audit
HFX-EXEC-005; reproduced: on the pre-fix tree the retry reached the broker and
succeeded). The key is now freed ONLY when the failure proves nothing was
submitted: a gate refusal, the designed 409 stale-price refusal, any HTTP
refusal raised before the broker was asked, or `_record_fill`'s 400 for a
definitive broker rejection. A non-HTTP failure from the broker call, or from
recording the broker's answer, raises `api/trading.py::OrderOutcomeUnknown`
(502), calls `core.idempotency.mark_unknown`, and a retry with that key is
refused with "outcome UNKNOWN — do not retry with this key or a new one until
the order's state has been checked". `core.idempotency.release` after verifying
the order is how an operator frees such a key; entries expire with the normal
24 h TTL.

Evidence: `tests/unit/test_order_idempotency_survives_ambiguous_outcomes.py`
(6 of 9 failed on the pre-fix tree) plus the neighbouring order, auth and
idempotency suites. Not covered: a request WITHOUT an Idempotency-Key still
has no duplicate protection (the audit asks for the key to be required on live
routes — an owner decision); a client that retries with a NEW key is warned in
the response but not blocked; the broker is not asked for the order's real
state by client order ID (HFX-EXEC-006); the engine, SmartRouter and
copy-trading routes have their own submit paths. The mobile v2 route
(`mobile/api_v2.py`, `POST /mobile/api/v2/orders`) now goes through the REST
order path and its Idempotency-Key (D1, commit 96578a1df, 2026-12-07; accepted
by the owner for paper only, MASTER_OUTSTANDING §A33). The older `mobile/api.py`
direct-broker order route and its `/api/mobile` mount were retired the same day;
`tests/unit/test_the_old_mobile_order_route_is_retired.py`.
No broker run.

**2026-11-25 follow-up.** The route now sends a client order id with every order
(`api/trading.py::_venue_client_order_id`: `hopefx-` + 24 hex of
sha256(user, Idempotency-Key), random without a key, 31 characters because the
OANDA adapters keep 32), journals that same id, and passes it to
`place_market_order`; `brokers/oanda.py::OANDAConnector` (the BrokerFactory
product) now always puts a `clientExtensions.id` on the wire, and an uncertain
result reports the id it sent. A `_record_fill` answer of `"uncertain"` (an
adapter's uncertain/unknown status, or a fill without id, price or with too much
quantity) used to be stored as a COMPLETED key and returned 201; it is now a 502
naming the client order id, with the key marked UNKNOWN. Still open:
`OANDAConnector.get_order_by_client_id` (`GET /orders/@{id}`) exists but nothing
calls it, so HFX-EXEC-006 is not closed; nothing is venue-verified.
`tests/unit/test_order_route_client_id_and_uncertain_outcome.py` (12 of 13 failed
on the pre-fix tree).


## Modify, partial close, close and close-all require broker confirmation — 2026-11-11

The cancel fix above left four sibling paths returning success-shaped answers
(audit HFX-OMS-011/015, POS-012/013, CLOSE-001). All now read the broker's answer
through one rule, `brokers/cancel_outcome.py::interpret_broker_ack` (the cancel
reader is now a call to it; `CancelOutcome.REFUSED` is an alias of
`NOT_CANCELLED`, not a second vocabulary), via `api/trading.py::_require_broker_ack`:
an explicit refusal is 409 "not confirmed", `None`/`{}`/an unknown status is 502
"outcome unknown", a timeout is 504 "outcome unknown".

* `PATCH /orders/{id}` and GraphQL `modifyOrder` share
  `api/trading.py::modify_order_for_user`. They returned `result or {"status":
  "ok"}`; GraphQL was a sync resolver that never awaited an async broker, ignored
  its answer, skipped the kill switch and used the process-wide broker.
* `PATCH /positions/{id}` and `POST /positions/{id}/partial-close` returned the
  same fallback, so `False`, `None` and MT5's truthy `{"success": False}` were 200.
* `DELETE /positions/{id}` tested `if not success`; OANDA's truthy
  `{"status": "rejected"}` was reported `"success"`. `False` keeps its 404.
* `DELETE /positions` counted that rejected dict as closed and returned
  `"success"` with failures logged only, so the UI toasted "All positions
  closed." On a shared venue it now returns 409/502 naming the refused/unknown
  ids; on an isolated account it reads positions back and returns 502 if any
  remain (BaseBroker's close-all swallows per-position errors).

Kill switch, isolated-account requirement, 501s and 10 s timeouts are unchanged;
close and close-all still do not consult the kill switch (closing reduces risk).
Evidence: `tests/unit/test_modify_and_close_require_confirmation.py` (41 of 48
failed on the pre-fix tree, e.g. `False` → 200 `{"status":"ok"}`, GraphQL await
count 0). `tests/unit/test_trading_ml_outcome_handoff.py` faked close results
as a bare `{"realized_pnl": ...}` or an object, a shape no adapter's `close_position`
returns (bool, OANDA `{"status": ...}`, IBKR `{"success": ...}`); its fakes now carry
an explicit confirmation and a new case pins that an unconfirmed result is 502 and
never trains. Not done: the paper broker's partial close ignores its `place_order`
return (a market fill raises or fills today, so not reproducible); hedge and the
engine/SmartRouter paths were not examined; no broker or practice-venue run.


## Hedge, engine and router outcomes require broker confirmation — 2026-11-11

The modify/close repair above did not examine the hedge, engine or routing paths.
Five defects there recorded success the venue had not confirmed; each now reads
the answer through `brokers/cancel_outcome.py::interpret_broker_ack` or the
order route's `_record_fill`, and sides through `core/side.py::normalise_side`.

* `POST /positions/{id}/hedge` read the side with `str(side).lower() in ("long",
  "buy")`; `brokers.base.Position.side` is `OrderSide.BUY`, whose `str()` is
  `"OrderSide.BUY"`, so **every long was "hedged" with another BUY** (exposure
  doubled), and REJECTED/unverified/unfilled answers returned `"ok"`. Now: unknown
  side 409, rejection 400, unverifiable fill 502, unfilled 202, fill `"ok"`/`"partial"`.
* `hopefx_engine._execute_decision` (fallback path) booked the REQUESTED size for a
  dict fill (SmartRouter returns the verified size as `quantity`, not
  `filled_quantity`), and discarded the answer of the close-before-reversal, telling
  risk the position closed and placing the reversal on top of it.
* `execution/trade_executor.py`: `_execute_close` and `cancel_all_pending` tested
  truthiness, so OANDA's `{"status": "rejected"}` / MT5's `{"success": False}`
  removed a still-open position (booking its P&L) or a still-working order.
* `risk/orchestrator.py`: `str(result)` made `None` the order id `"None"`; a
  rejected order object or dict was recorded as a hedge; the hedge-close answer was
  discarded.
* `execution/algo_orders.py`: an ambiguous child (timeout, `None`, unknown status,
  even SmartRouter's `{"status": "filled"}` without `success`) was filed rejected and
  its quantity **resent**; it now stops the algo (`AlgoStatus.ERROR`).

Evidence (failed on the pre-fix tree → pass): `test_hedge_route_requires_confirmation.py`
(9/15), `test_engine_books_only_confirmed_outcomes.py` (6/9),
`test_trade_executor_reads_close_and_cancel_answers.py` (6/13),
`test_hedge_orchestrator_reads_the_broker_answer.py` (9/11),
`test_algo_child_outcome_unknown_stops_the_algo.py` (6/8).
`test_trading_unavailable_guards.py`'s hedge fake returned a bare `{"order_id": ...}`
(no status or fill) and now returns a confirmed fill; its assertions are unchanged.

Already correct, unchanged: `execution/smart_router.py::_execute_with_fallback`
(re-routes only on `"rejected"`, timeout/exception → `unknown`, fill needs id,
price, quantity), the engine's router refusal/unknown handling, and
`execution/fix_adapter.py::send_order`'s live-backend outcome typing.
**Owner decisions, not changed:** (1) ~~the hedge route bypasses the order route's
risk checks, ledger and `Idempotency-Key`~~ — **resolved 2026-11-24, commits
`cc2d2e1a1` and `fcc6b5d10`**: `POST /positions/{id}/hedge` places its order
through `api/trading.py::place_order_for_user`, the function `POST /orders` uses
(pre-trade gates, decision ledger, `Idempotency-Key`, safety kernel, risk manager,
intent journal), with the same `require_kyc` and order rate limit
(`test_graphql_and_hedge_share_the_order_route.py`,
`test_graphql_idempotency_and_hedge_checks.py`). The netting half is decided
too (owner, 2026-11-24): on a venue the code proves nets per symbol — the paper
broker and the OANDA adapters, `api/trading.py::_NETTING_VENUE_CLASSES` — the
route answers 409 "close the position instead" before any broker call,
idempotency claim or ledger posting
(`test_hedge_is_refused_on_a_netting_venue.py`). MT5, IBKR, Alpaca and the
crypto adapters are unclassified and hedge as before; (2)
`RiskOrchestrator` calls `place_order(symbol=, units=, order_type=, label=)`, which no
engine adapter accepts (measured 2026-11-24: every `BrokerFactory` class and
`OANDAStream` require a `side`, and `MT5Bridge` has no `place_order`). It used to
call the adapter anyway and fail with a bare TypeError; since 2026-11-24
`risk/orchestrator.py::hedge_order_problem` checks the adapter's declared signature
first, and activation and the hedge close are refused before the broker is called,
with a reason naming the adapter and the missing call shape, an `activate_hedge_failed`
event and a critical alert (`test_hedge_orchestrator_refuses_an_adapter_that_cannot_take_the_order.py`).
It was deliberately NOT translated to the adapters' signatures: `hedge_units=1000`
would be 1000 oz on OANDA (the engine caps live orders at 1 oz) and the path runs no
kill switch, risk manager, approval token or ledger. Still the owner's decision:
gate and size it, then wire it to an adapter API, or retire it; (3) ~~`SmartRouter` wires
`_submit_child_order(dict)` but `AlgoOrder` calls it with keywords, so large routed
orders never send a child~~ — **resolved 2026-11-25**: refused unless fully wired,
and every child is re-approved, priced and booked (section below);
(4) ~~`FIXAdapter` with the `simplefix` or no backend answers `send_order` with a
synthetic fill~~ — **resolved 2026-11-12, commit `0c688309e`**: refused in
production/live, labelled in development/test (section below); (5) `execution/oms.py` maps a
broker exception after submission to `REJECTED`, not an unknown state.
`execution/order_algorithms.py` and `brokers/smart_router.py` have no production
caller. No broker or practice-venue run.


## SmartRouter runs a large order as an algo only when fully wired — 2026-11-25

Owner decision 3 above. `SmartRouter.route_and_execute` used to hand every order at
or above `ALGO_LARGE_ORDER_THRESHOLD` (10.0) to `AlgoOrderManager.submit_auto` and
return `algo_submitted` at once. It never checked the parent's token (in enforce mode
a missing or forged token was accepted), every TWAP child died with TypeError before
reaching a broker, nothing booked a fill, a LONG parent would have sent SHORT children,
the router re-bound the shared algo singleton, and `submit_auto` returning None fell
through to a plain market order. Now:

* **Refused unless fully wired.** `algo_submitted` needs an `AlgoExecutionContext`
  with a risk manager, a data orchestrator and a fill sink (`PositionTracker`).
  Otherwise the result is `{"status": "rejected", "reason":
  "algo_delegation_disabled:large_order:qty=<q>", "broker": "none"}`, which is
  terminal for both callers (`hopefx_engine._router_refusal_is_terminal`;
  `execution/hopefx_engine.py` counts it as a rejection). `execution/execution.py`
  builds `SmartRouter(lineage_store)` with no context, so its large orders (sized by
  `RiskManager.size_order`, uncapped) stay refused. The root engine wires the context
  (`_algo_context_for_router`), but its fallback path is live-only and capped at
  `MAX_LIVE_POSITION_SIZE` = 1.0, so at defaults it never sends a large order.
* **Parent token, every mode.** The token and `decision_id` are verified, and the
  token is used up (`approval_tokens.consume`), before `submit_auto`. `None` or an
  exception from `submit_auto` is a refusal.
* **Every child is re-approved** (`_submit_child_order`, which now takes AlgoOrder's
  keyword call). It must belong to a parent this router opened and match its side
  (`core.side.normalise_side`) and symbol. Then it re-reads
  `RiskManager._kill_switch_refusal()` and `_halt`/`_trading_halted`, takes a fresh
  `get_latest_tick(symbol)` (refused if missing, older than `_MAX_TICK_STALENESS_S`
  (default 5s) or more than 1s in the future), re-runs `_pre_route_gate` and the FIA
  throttle, and is sized afresh by `size_order`. A zero size or a child above the
  fresh size is refused. These refusals happen in every invariant mode. The child
  sends its own fresh token, never the parent's.
* **One position per parent.** The first fill opens it (parent SL/TP,
  `notify_position_opened` once). Later fills `update_position` it, with
  `entry_price` as the VWAP. If booking fails after a confirmed fill, the router
  still returns the fill, logs CRITICAL and refuses every later child.
* **A refusal stops the algo** (`execution/algo_orders.py`). TWAP, VWAP and Iceberg
  stop with `AlgoStatus.PARTIAL` (some quantity filled) or `REFUSED` (none filled),
  never `COMPLETED`, and the report carries `stop_reason`. The refused quantity is
  never resent: not as the last slice's remainder, and not by an Iceberg refill.
  Any exception from the submit fn is an unknown outcome (`ERROR`). `_run_order`
  always stores a report.

Not special-cased: once the algo's first fill opens a position, fresh sizing counts it
against `RISK_MAX_OPEN_POSITIONS` (default 3), so later children can be refused.

Evidence: `test_smart_router_refuses_large_orders_it_cannot_run.py`,
`test_algo_children_are_risk_approved_one_by_one.py` (real `TWAPOrder.run()` and a
real `RiskManager`: 3 of 10 slices sent, the 4th refused on measured data quality,
status partial; kill switch after slice 2 of 10; risk halt),
`test_algo_children_are_priced_from_a_fresh_tick.py`,
`test_algo_fills_book_one_aggregated_position.py`,
`test_algo_stops_on_a_refused_child.py`,
`test_smart_router_runs_large_orders_only_when_wired.py`.

**Not done:**
* Algo fills bypass the root engine's `trade_logger.log_fill`, `notify_fill` and OMS
  record.
* Per-child sizing bounds each child, not the cumulative total. The parent token
  bounds the total.
* `ExecutionEngine._try_algo_routing` still uses the shared `get_algo_manager()`
  singleton with its own submit fn.
* The root engine calls `size_order(decision)`, and `brain.hopefx_brain.BrainDecision`
  carries `action`, not `direction`, so `size_order`'s `getattr(signal, "direction",
  "long")` sizes every decision as long and mints a long token. This comes from
  reading the code, not from a run. A short large parent would therefore fail the
  parent token check.
* No broker or practice-venue run.


## The FIX adapter refuses synthetic fills outside development — 2026-11-12

Owner decision (item 4 above). With the `simplefix` backend or no FIX library,
`execution/fix_adapter.py::send_order` answered every order with a synthetic FILL
(the limit price, or a hard-coded 1950.0) that nothing marked, and `start()`
succeeded, so `execution/fix_router.py` (its non-paper path), `brokers/cme_comex.py`
and `brokers/ibkr_fix_bridge.py` booked fills no venue saw. `simplefix` is a FIX
message codec — it opens no session — so as an execution backend it is the same
as no library. It stays in `requirements.txt` (nothing executes through it; the
module only probes for it) and is now reported as `absent`.

* **Production or live** — `APP_ENV=production` (unset counts, as the adapter's
  credential check already treated it), `TRADING_MODE=live`,
  `LIVE_TRADING_ENABLED=true` or `FEATURE_LIVE_TRADING=true`: `start()` raises
  "no real FIX backend … install quickfix" and `send_order` raises
  `FIXOrderNotSent` (proven not sent, so FIXRouter's existing OANDA fallback
  applies). `FIXAdapter(simulation_allowed=False)` refuses everywhere;
  `IBKRFIXBridge` passes it on a live port (`is_paper` False), and `True` cannot
  override a live environment.
* **Development/test** — the simulated report carries `simulated=True`, a
  `SIMULATED` text and a `SIM-` order id; `route_hook` returns `simulated`,
  FIXRouter and CME label the fill `source="fix_simulated"`.
* `execution.fix_adapter.fix_backend_status()` names the backend and whether it
  is `real` or `absent` (an adapter permitted to simulate reports `simulated`);
  `core/startup_factories.py::init_broker` logs it (WARNING when not real) and
  `/health` reports it as `components.fix_backend` (e.g. `simplefix:absent`).

Evidence: `tests/unit/test_fix_adapter_refuses_synthetic_fills.py` (49; on the
pre-fix tree all 20 production/live send cases returned a fill — "DID NOT RAISE
FIXOrderNotSent"). Two existing tests in `test_execution_fix_adapter.py` pinned the
decided-against state and were updated: `..._is_indistinguishable_from_a_real_one`
(asserted `text == ""`; now `..._is_labelled_simulated`, still asserts the 1950.0
price) and the `route_hook` key set (gains `simulated`). Not done: there is no single
live-mode predicate in this repository — the adapter reads the four existing names
fail-closed, and the owner should designate one canonical predicate; consumers of
FIXRouter's published fill do not yet act on `simulated` (reachable only in
development/test); no quickfix/pyfixmsg session or venue run.

## Owner rule changes — 2026-11-12

> **Update 2026-11-25/30:** the separate-VM requirement below is superseded by ADR 0065 (one VM, gVisor); containment and escape response are ADR 0067/0068. Design only.

The owner changed three standing rules in their own words
([ADR 0059](docs/decisions/0059-a-sandboxed-superadmin-terminal-presence-actions-and-owner-self-approval.md),
`docs/ai/OWNER_DIRECTIVES.md` directives 14–17): (1) a **sandboxed superadmin
terminal** is allowed, in an isolated container that is not the app host, off
by default, enabled per deployment by an explicit flag; (2) the **presence may
submit non-financial actions** through ToolBus under an approved AgentSpec with
a digest-bound approval and an outcome audit — read-only stays the default; (3)
the **owner may self-approve** with a fresh 2FA step-up, an explicit
`self_approved` marker and a weekly review list — owner role only, never for
financial or live-trading approvals. **Nothing is implemented or switched on
yet**; designs are `docs/security/TERMINAL_DESIGN.md` and
`docs/security/OWNER_SELF_APPROVAL.md`. **Unchanged:** live trading stays
disabled until the release gates and the owner's separate activation; offensive
tooling stays out; no risk gate, kill switch or staleness check changes.

**Owner answers, same day ([ADR 0060](docs/decisions/0060-owner-answers-to-0059-s-open-questions.md)):** self-approval = `superadmin` role + a
**fresh** 2FA at approval (caveat: every superadmin can then self-approve; a
single named account is recommended, not confirmed); authorized scans and
red-team closure **stay two-person**; the terminal runner goes on a **separate
VM**, none exists here, so it is **design only** until the owner provides one;
recordings kept 1 year; any superadmin trips the terminal kill switch, only the
owner account with fresh 2FA clears it; weekly self-approval list + digest, an
unacknowledged week shows a warning; the 3D department world lives inside AI
Core; Mixamo-derived models (Michelle, Xbot) are private-review only and must be
swapped for clearly licensed models before shipping; camera consent will be
stored and revocable, with a privacy and retention design first — the
hard-coded `consented: true` in
`frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx` is a
flagged defect, not yet changed.


## Verified-defect repairs (journal, scan approvals, tool bus, vision copy) — 2026-11-12

Six defects from a claim-by-claim verification, each fixed test-first (the new
test failed on the pre-fix tree, then passed). None needed an owner decision.

* **Action journal install was latched on failure.** `api/devices.py::ensure_action_journal`
  set `_journal_installed = True` even when the install raised, so it was never
  retried. It is now set only after `install_durable_store()` AND
  `devices.action_journal.verify_durable_store()` (new
  `DurableOperativeActionStore.check_writable`: open + `BEGIN IMMEDIATE`, nothing
  committed) pass; a failure is logged at ERROR and retried by the next
  `get_runtime()`. Device actions stay refused meanwhile.
  `tests/unit/test_action_journal_install_is_retried.py`.
* **The journal path was not writable in the containers.** The default
  `data/operative_actions.sqlite3` sits under a read-only root.
  `HOPEFX_OPERATIVE_ACTION_JOURNAL=/app/state/operative_actions.sqlite3` is set on
  the API in `docker-compose.yml`, `deployments/docker-compose.hostinger.yml`,
  `deployments/k8s/deployment.yaml` and `k8s/k8s-deployment.yaml`, and
  `deployments/runtime_verify.py` refuses an API service on a read-only root
  whose journal is unset, relative or off a writable state mount (check
  `…:operative-journal-writable`). k8s `/app/state` is `emptyDir`: durable across
  a container restart, not a pod replacement (a PVC is the owner's call).
  `tests/unit/test_operative_journal_path_is_writable_in_deployments.py`.
* **A single-use scan approval could be consumed N times.** `approvals.consume`
  now calls `ScanStore.consume_approval`: on the database one conditional
  `UPDATE … WHERE state='approved' AND expires_at > now` checked by rowcount,
  binding actor and run id in the same statement; on JSON the read-check-write
  runs under `store.interprocess_lock` (`fcntl.flock`, `msvcrt` or an `O_EXCL`
  file). Two-person rule and `scan_approval_consumed` audit unchanged. Measured
  before: 8 of 8 concurrent consumers won, on both backends.
  `tests/unit/test_scan_approval_consume_is_atomic.py` (SQLite; no PostgreSQL here).
  Still open: the other transitions (request/approve/reject/expire) rewrite the
  whole list from a snapshot, so one racing with a consume can revert it; a guard
  for that was withheld because `test_single_use_refusal_comes_from_consumption`
  uses exactly that rewrite as its injection.
* **The scan audit chain forked under concurrent writers.** `ScanStore.audit`
  holds an inter-process lock around read-tail + append. Before: 6 processes
  wrote seq 1 six times. `tests/unit/test_scan_audit_chain_survives_concurrent_writers.py`.
* **A raising tool handler left only an "allowed" audit entry.** `ai/tools/bus.py`
  records a terminal `handler_failed` outcome (exception TYPE only — messages can
  carry secrets) and re-raises the same exception. The high-impact
  acknowledgement gate is untouched. `tests/unit/test_tool_bus_records_handler_failures.py`.
* **The camera scanner said "not connected … nothing has been uploaded" for every
  failure.** `describeScanFailure` in `VisualIntelligenceWorkspaces.tsx` branches
  on 403 (consent), 422 (reading refused as unreliable), 429, 503, 400, other and
  no response; "nothing uploaded" is now said only on paths that return before the
  request. The backend consent check and the consent-store design are unchanged
  (owner decision); the client-side `consented: true` is still there, now commented
  as the operator's explicit send rather than a grant, and its replacement waits on
  the consent design above. `npx vitest run src/test/vision_scanner_error_statuses.test.tsx`.


## The trading service's order router refuses without a gate and obeys the kill switch — at default config it routes nothing — 2026-11-22

`python -m core.main_loop` is the `trading` service in docker-compose.yml,
`deployments/docker-compose.hostinger.yml` and the helm chart. `MainLoop.__init__`
built `FIXRouter()` with no gate, and `FIXRouter` turned `gate=None` into
`AlwaysAllowGate` (warns, then allows), so every `order_request` on
`hopefx:order` was routed at the publisher's own `units` with no RiskManager —
F142, fixed for `PaperRunner`, still open on the deployed entrypoint. The
router's breach listener matched only on `reason`, but a real activation
publishes `{"type": "kill_switch", "reason": "<operator text>"}`
(`kill_switch.py::_publish_event`), so an ordinary activation did not halt it;
it never read the switch's state at all.

* `FIXRouter(gate=None)` now raises `execution.fix_router.MissingOrderGateError`
  (owner decision OD-14). Allow-all exists only as an explicit `AlwaysAllowGate()`;
  every test that built a bare `FIXRouter()` now passes one by name.
* `MainLoop._build_router` injects `RiskManagerGate(RiskManager())`, as
  `PaperRunner._build_router` does, with no fallback: if `RiskManager()` raises,
  MainLoop does not start.
* The breach listener also halts on `type == "kill_switch"`, whatever the reason.
* `FIXRouter._route` reads `kill_switch.get_kill_switch().is_active()` after the
  halt latch and before the gate, and refuses when the switch is active, missing,
  raises or answers a non-bool (`metrics()["kill_switch_refused_count"]`). It
  refuses per order and does not latch.
* Follow-up after independent review: `_route` re-reads the halt latch and the
  kill switch (`_stopped_mid_route`) after the awaited gate check and again
  before the OANDA REST fallback. A breach that lands during the FIX attempt
  (`FIXOrderNotSent`, zero-fill `FIXOrderRejected`) no longer lets REST send.

**Measured consequence:** with no data orchestrator wired onto that RiskManager,
`assess()` refuses every Gatekeeper-shaped order with `data_quality:unmeasured`,
so the trading service now routes **no** orders by default. That is the gate
failing closed; do not loosen it to get orders flowing. It is pinned through the
real `assess()` by `test_the_default_trading_service_refuses_a_gatekeeper_order`.

Evidence: `tests/unit/test_main_loop_router_is_gated.py` (of its first 15 tests, 13 failed on the
pre-fix tree; the 2 that passed are positive controls), plus new cases in
`test_fix_router_has_a_risk_gate.py` (its old test asserted the allow-all default
and now asserts the refusal), `test_core_main_loop.py` and
`test_no_order_route_skips_the_gate.py` (its `fix_router.py` exemption said
"venue routing for an already-authorized order", which was false for MainLoop).
Two rows in `docs/GATE_EVIDENCE.toml`.

**Not done:** the order channel is unauthenticated, so anyone holding the Redis
password can publish an `order_request`. Gatekeeper is not a chokepoint, and at
default config it blocks all signals (data-quality input is 0.0 with no
orchestrator; from the static trace, not re-measured here). `paper_runner` publishes `order_request`s onto the shared bus,
where other routers can consume them. The helm chart does not set
`PAPER_TRADING`. `run.py`'s `except ImportError` falls back to MainLoop. In the
trading process nothing calls `kill_switch.start()`, so `is_active()` sees only
the state restored at import plus activations in this process; other pods reach
the router only through the breach message. `MainLoop._breach_watcher` still
matches on `reason` alone, so a kill-switch activation does not shut the service
down (the router halts instead). This finding is not yet in
`docs/audit/CORRECTION_REGISTER.md`. No broker, Redis or venue run.

Also not done, found by review and confirmed by reading the code; none of
these was changed:

* ~~`RiskManager.assess` and `size_order` read a dict order with `getattr`, so
  it was assessed as `XAU_USD`, `long`, confidence 0.0.~~ Fixed 2026-12-07
  (K2, commit f5523a31b): a dict order is read by key or refused, and it cannot
  report its own data quality, tick or features.
* ~~The router's `_on_fill` only published the fill; nothing fed it back to
  the gate's private RiskManager.~~ Fixed 2026-12-07 (D5, commit 722759feb):
  FIXRouter fills reach the gate's RiskManager.
* `risk/gatekeeper.py::_breach_listener` still matches the kill switch on
  `reason` alone (`reason in ("kill_switch", "kill_event")`), the defect fixed
  here in the router.
* `kill_switch.start()` is not called in the trading process. A cross-pod
  activation reaches this router only through the live breach message, and a
  trading pod that restarts after an activation routes again unless the
  persisted kill-switch state is shared with it.
* Under `APP_ENV=production`, `RiskManager()` installs SIGTERM/SIGINT handlers;
  `MainLoop.run`'s later `loop.add_signal_handler` replaces them.


## GraphQL placeOrder takes an idempotency key; the hedge route checks KYC and the order rate limit — 2026-11-24

Owner-approved follow-up to the shared order function
(`api/trading.py::place_order_for_user`, which backs `POST /orders`,
`POST /positions/{id}/hedge` and GraphQL `placeOrder`).

* GraphQL `placeOrder` passed `idempotency_key=None`, so a retried mutation
  could place a second order. It now takes `idempotencyKey` (at most 200
  characters, as REST's `Idempotency-Key` header) and passes it to
  `place_order_for_user`, so it uses the SAME `core.idempotency` claim /
  replay / release / mark-unknown path as REST. No second mechanism was built.
  A retry after an ambiguous broker outcome is refused with REST's "outcome
  UNKNOWN — do not retry" message (GraphQL carries the message, not the 409).
* `POST /positions/{id}/hedge` checked the trader role only. It now also
  carries `Depends(require_kyc)` and `Depends(_order_rate_limit_dep)`, the
  dependencies `POST /orders` uses, so it refuses with the same 403 / 429
  (and `Retry-After`), and hedges count against the same per-user order budget.

Evidence: `tests/unit/test_graphql_idempotency_and_hedge_checks.py` (14). On the
pre-fix tree 11 failed. With the argument accepted but still passing `None`,
the 6 GraphQL idempotency behaviour tests still failed (for example the retry
reached the broker twice), and the 3 hedge tests failed with 503 from the
safety kernel instead of 403/429: KYC and the rate limit were never consulted.
`tests/unit/test_hedge_route_requires_confirmation.py` gained an autouse
rate-limit reset, because all of its tests hedge as one user.

Not changed: an `"uncertain"` fill from `_record_fill` is still stored as a
completed response (REST and hedge too), so a GraphQL retry replays it and is
reported as unknown again without reaching the broker; the key is not put in
the UNKNOWN state. A GraphQL mutation without `idempotencyKey` still has no
duplicate protection, as REST without the header. `RiskOrchestrator` hedges and
SmartRouter algo children are out of scope by owner decision. No broker run.

## A reversing fill is a close plus an open — 2026-11-24

An order that flips a position in one fill (long 2.0, then SELL 3.0) was posted
as one `trade_open` SELL 3.0 and recorded as SELL 3.0 in the position manager
while the netting broker held SELL 1.0; the long's gross P&L and exit fee never
reached the books. `api/trading.py::_record_fill` now treats an opposite-side
fill LARGER than the pre-order position as a reversal when the broker's
closed-trade record proves the close of the pre-order quantity at the fill
price, and posts two legs, each its own transaction: a close of the pre-order
quantity through `_post_rest_close_to_ledger` under the closed position's id,
then a `trade_open` of the remainder under this order's id. The fill's fee is
split by `_split_reversal_fee` in `Decimal`: the close leg takes the broker's
measured exit fee (quantised to 1e-8, ROUND_HALF_UP), the open leg the exact
remainder, so they sum to the fill fee exactly; unknown stays None. The
manager closes the old entry (only if its id matches) and opens the remainder.
REST and GraphQL share it. Evidence:
`tests/unit/test_a_reversing_fill_posts_a_close_and_an_open.py` (one test
through the real writer and a migrated SQLite database) and the reversal case
in `test_graphql_reducing_fill_posts_a_close.py`. Without a matching
closed-trade record the old `trade_open`-of-the-whole-fill fallback is
unchanged (recorded, not fixed); a non-paper broker run was not made.


## Invalid equity halts the RiskManager; an unmeasured pre-trade check refuses — 2026-11-29

`risk/manager.py::RiskManager.update_equity` discarded `DrawdownTracker.update`'s
result, so NaN/inf/negative/zero equity — which the tracker logs as "failing CLOSED
(breach)" — never halted trading (RISKSTATE-001b). It now halts through
`_halt_trading("invalid_equity:<value>")` before the reading reaches the state
(with or without a tracker), and a tracker breach on valid equity halts with
`drawdown_tracker_breach:...` after the manager's own `auto_halt` checks, so the
more specific reason is kept when both fire. `risk/pre_trade_gate.py` passed CVaR
and position state when the risk manager did not implement
`check_cvar_pre_trade` / `position_state_unknown` (RISK-GATE-001); both now refuse
with `CVAR_UNMEASURED` / `POSITION_STATE_UNMEASURED`. `RiskManager` implements
both, so its path is unchanged; test doubles in five files now implement them
explicitly, and `test_no_cvar_method_passes` became `..._refuses`.
Evidence: `tests/unit/test_invalid_equity_halts_trading.py`,
`tests/unit/test_pre_trade_gate_refuses_unmeasured_checks.py` (15 of 17 failed on
the pre-fix tree); two rows in `docs/GATE_EVIDENCE.toml`. Not done: the halt is a
latch like every other `_halt_trading` reason — a transient bad equity read needs
an operator resume; no broker or venue run.


## The live-order gates follow the broker the account resolves to, not env vars — 2026-12-06

`api/trading.py::place_order_for_user` (behind `POST /orders`, the hedge route and GraphQL
`placeOrder`) decided "live" for the synthetic-data gate, the authority ladder and the
deployment gates from `LIVE_TRADING_ENABLED` / `BROKER_TYPE`, while the idempotency gate
and `_admit_order_safety` already resolved the account (Greptile P2 on PR 420). With
`BROKER_TYPE` left at `paper` and an account that resolved to a real venue, the order
needed no approval token and no synthetic-data check. `_account_is_live(user_id)` now
resolves the account once (a broker that is not a `PaperTradingBroker`, no broker on the
resolution, or a resolution that raises all count as live) and passes `force_live` to all
three gates. A genuinely paper account is exempt as before; no gate is loosened.
Evidence: `tests/unit/test_order_gates_follow_the_resolved_broker_not_env.py` (6 of 7
fail on the previous tree); 4,700 order/trading/hedge/GraphQL unit tests pass (three
unrelated tests fail only under xdist ordering and pass alone). No broker or venue run.


## Lifting a risk halt through `/authority/execute` needs the operator-held token — 2026-12-06

`api/action_dispatcher.py::_handler_deactivate_kill_switch` cleared the RiskManager halt with no
token check, while every direct route that resumes trading (`/api/kill-switch/deactivate`, the
nuclear and admin resume routes) requires `HOPEFX_KILL_SWITCH_TOKEN`. A superadmin can issue an
approval for themselves, so that approval is not a second factor for resuming trading (Greptile P2,
PR 420). The handler now refuses unless `deactivation_token` matches `HOPEFX_KILL_SWITCH_TOKEN`
(constant-time compare); with no token configured nothing can lift the halt through this path. The
token is not written to the dispatch audit or the result. Activation is unchanged.

Evidence: `tests/unit/test_authority_deactivate_needs_the_operator_token.py` (3 of 4 failed on the
pre-fix tree). `test_action_dispatcher.py`'s happy-path case now supplies the token. Not done: the
app-level `kill_switch` singleton is still not cleared by this path (activate propagates, deactivate
does not) — an owner decision whether it should be; no live run.


## A live order needs a PROVED second factor, not an enrolled one — 2026-12-06

`api/trading.py::_check_authority_ladder` gated live orders on `factor_policy_satisfied(user)`,
which is true for an account that never enrolled a factor (the policy only applies once one
exists). So an un-enrolled account could place a live order with nothing beyond a password
(Greptile P2, PR 420, owner decision "proved-factor requirement"). It now requires the
`two_factor_verified` claim — the login completed a TOTP step, carried on the session and copied
on refresh — and refuses with a 403 that tells the user to enrol two-factor and sign in with the
code. Paper orders are exempt; the superadmin-issued single-use approval token is still required
on top. `factor_policy_satisfied` is unchanged and still used where its meaning is right.

Consequence to expect: an account with no authenticator cannot place live orders until it
enrols one. That is the gate working, not a regression.

Evidence: `tests/unit/test_live_orders_need_a_proved_second_factor.py` (3 of 5 failed on the
pre-fix tree; the other 2 are positive controls). Not covered: other order-submit paths (engine,
SmartRouter, mobile, copy-trading) have their own routes and were not changed; no browser or
broker run.

**Correction, later 2026-12-06:** "the superadmin-issued single-use approval token is still required on
top" above reads as though a caller can satisfy that token. None can.
`api/trading.py::_check_authority_ladder` builds a fresh `AuthorityGate` on every call, so its token
table is empty; `OrderRequest` has no `approval_token` field (`getattr(order, "approval_token", None)`
is always empty); and tokens issued through `/authority/approval` live in a store that only
`/authority/execute` consumes. So EVERY non-paper order is refused with "No approval token found".
`tests/unit/test_live_orders_need_a_proved_second_factor.py` patches `AuthorityGate.check`, which is
why no test saw it. Owner decision 2026-12-06: record it and wire it at the live milestone; nothing
changed here. MASTER_OUTSTANDING §A31.

**Update 2026-12-13:** the gate is now wired, and stricter than "a token": see "A live order needs a second
person's single-use approval for that exact order — 2026-12-13" at the end of this file. Live orders are still
refused in practice, because nothing issues the two-person token yet.


## The market-data WebSocket needs a token like the REST routes beside it — 2026-12-06

T0-02 made market data require a token, but `_require_on_every_route` only reaches `APIRoute`.
`/api/stream/{symbol}/ws` is an `APIWebSocketRoute`, so it kept accepting anonymous connections
and streamed the live tick feed (Greptile P2, PR 420). `core/router_registry.py::_require_ws_token`
now attaches a route dependency that runs before `accept()` and refuses the handshake (code 1008)
unless it carries a valid access token, in the `Authorization: Bearer` header or `?token=` (a
browser WebSocket cannot set headers). Only the streaming router has a WebSocket route; the DOM
and time-and-sales routers have none.

Evidence: `tests/unit/test_market_data_websocket_requires_a_token.py` (5 cases; the real
`data.streaming` router accepted an anonymous socket without the gate and refused it with it).
Not done: a token in a URL can reach access logs — a first-message auth (as `ws_live` does) would
avoid that but needs the frontend consumer changed; the dependency checks signature and expiry only,
not the user's plan or role, matching what the REST routes' `get_current_user` does. No browser run.


## Live tick bars are epoch seconds, so `/api/trading/ohlcv` no longer answers 500 — 2026-12-06

`OHLCVBar.timestamp` is a `float` and the bundled-history source sends integer epoch seconds,
but `data_layer/tick_bars.py::_bar_to_dict` sent an ISO string (its docstring claimed that
matched the route; it did not). Every live 1m/5m/15m request that had tick bars failed response
validation with HTTP 500 (Greptile TREX P1, PR 420). The bar timestamp is now epoch seconds, and
`api/trading.py::_live_tick_bars` drops a bar with no time instead of sending `timestamp: None`,
which failed the same way. The response model is unchanged, and a test pins that it still
refuses a string.

Evidence: `tests/unit/test_live_tick_bars_validate_as_ohlcv_bars.py` (3 of 4 failed on the
pre-fix tree; the 4th pins the model). `test_tick_bar_collector_attach_edges.py` and
`test_minute_candles_exist_and_move.py` asserted the
ISO strings and now asserts seconds. The frontend parser (`frontend/src/lib/chartTime.ts`)
already accepts seconds. No live feed or browser run.


## Code-analyzer findings driven to zero; credential revocation fails closed — 2026-12-06

Owner decisions of 2026-12-06 (MASTER_OUTSTANDING §A31, directives 68 to 87). The code changes below land in the same
commit as this section; tests were written first.

* **`ai/agent/credentials.py`.** `revoke()` now raises `RevocationNotPersisted` if the durable write fails. It still
  revokes in memory and audits `durable=False`, so a failed write never leaves the credential usable. The audit trail
  now persists: it previously read fields that do not exist and every write was swallowed. The HMAC signing key is no
  longer copied into `config_store`. **Operators:** delete any stored `agent_credentials:signing_keys` value and rotate
  `AGENT_CREDENTIAL_SIGNING_KEY`.
* **`ai/verification/evidence.py`.** Registry citations are looked up for real: capability `REGISTRY` ids,
  `ModelRegistry.get_version` (exact match) and the agent registry. Before, every citation read "not found". A lookup
  that raises is reported as "Registry lookup failed (...)", not "not found".
* **`security/code_analyzer.py` `nan_leak` rule narrowed:** `pd.concat` and `.merge` removed; `.sum()` and `.mean()` are
  exempt only on boolean masks. Real leaks are still caught (`tests/unit/test_nan_leak_rule_scans_code_not_prose.py`);
  the scan is at 0 findings. Do not widen the exemptions to quiet a finding.
* **`ai/nucleus/planner.py`** logs an unresolved agent instead of swallowing it.
* **Bug fixes (test-first):** B1 `ai/capabilities/adapters/osiris_reference.py` SSRF userinfo bypass
  (`http://localhost:80@evil.example` passed a `startswith` check; now compared on the parsed host and port); B2
  `emailosint_reference.py` `_is_configured` checks values, not key presence; B3 `ai/evaluation/deepeval_judge.py`
  `_extract_context` no longer includes the response; B4 `ai/redteam/adaptive.py` reads the coverage summary from the
  entry; B5 and B6 `ai/workspace/store.py` eviction no longer drifts and `clear()` keeps `maxlen`; B7 `api/admin.py`
  `trigger_backup` no longer reports ok with nothing backed up.
* **Open follow-ups, not changed:** the credential audit list is rewritten whole and unbounded on every event;
  `ml/drift_detector.py` (about line 526) leaves the accepted-symbol set empty when the registry entry cannot be read, so
  the instrument check is skipped.
* **Decided, not built (same day):** kill-switch clearing stays explicit with fresh 2FA and the authority-ladder
  `deactivate` must not clear it; `Idempotency-Key` required on every order route with the frontend sending it; hedge
  route gated like `POST /orders`; 30 s single-use WebSocket ticket; React wins `/docs`, `/pricing`, `/status`. All are
  open work in §A31; nothing in this paragraph is implemented.


## MTF volatility-regime features no longer read future bars — 2026-12-06

`ml/mtf_features.py::build_mtf_features` (block MTF-5) ranked each weekly/monthly
ATR against the whole series (`atr.rank(pct=True)`), so a past day's
`mtf_{w,m}_atr_pct`, `_high_vol`, `_low_vol` and `_vol_z20` changed when later bars
were appended (look-ahead). It now uses `atr.expanding(min_periods=1).rank(pct=True)`;
the 0.5 fill and the 0.25 / 0.75 thresholds are unchanged. Evidence:
`tests/unit/test_mtf_features_are_causal.py` (prefix-truncation over every column;
8 columns failed on the pre-fix tree). **Impact:** feature distributions change for
those 8 columns, so any model trained on them must be retrained; no committed
artifact uses them (`advanced_oos.pkl`, `stacking_ensemble.pkl`, `current.pkl` carry
only `mtf_alignment`). Callers: `scripts/retrain_mtf_accuracy.py` is the only
production path that calls `build_mtf_features`.


## Gold research 2026-12-06: no direction edge; volatility sizing stays off

Three pre-registered studies, 55 trials in total, under `scripts/research/`: `gold_model_2026_12_06/` (23),
`gold_model_2026_12_06_features/` (22: feature library, cross-asset, macro) and `gold_vol_2026_12_06/` (10).
No trial gives a gold direction edge after correction. TTM does not beat Log-HAR on gold volatility.
Volatility-targeted sizing passes on 1-minute data (T08) and FAILS the daily-bar re-test with 2 bp costs (T10: net max
drawdown 27.2% vs 26.5% unsized), so `RISK_VOL_TARGETING_ENABLED` stays off until a licensed intraday feed exists.
The frozen window from 2024-07-10 was not opened; nothing was registered or promoted; the OANDA and Dukascopy inputs
are research-only (licence unverified). Owner decisions: directives 88 to 93; open work: MASTER_OUTSTANDING §A31
items 20 to 23. Related reviews: `docs/ai/research/HF_USE_OF_ASSETS_2026-12-06.md`,
`docs/ai/research/INTRADAY_FEED_OPTIONS_2026-12-06.md`.


## Hosted CI ran for the first time on this branch; what it found — 2026-12-06

GitHub Actions billing was unblocked on 2026-12-06 and the run on `17791342d` was the first to execute steps on a
hosted runner. Every `test` shard on 3.11 and 3.12, `frontend`, `frontend-build`, `typecheck` and `dependency-scan`
failed. Earlier red marks had been attributed to billing without the job logs being opened; they were not all billing.
The changes below land with this section, in the working tree, uncommitted at the time of writing. **No hosted rerun
has happened since**, so none of them is shown to clear its job.

* **Lint and types.** flake8-bugbear B023 in `ml/timeframe_contract.py`: the loop variables the inner `outcome()`
  closed over are now bound as default arguments (it is called only inside the same iteration, so values are
  unchanged). B036 in `core/event_bus.py`: the two `except BaseException` blocks in `_release_pubsub` are a deliberate
  teardown catch that must also swallow cancellation, now `# noqa: B036`, with `external = ["B036"]` in `ruff.toml`
  because ruff does not implement the rule and otherwise reports the noqa as RUF102. mypy: `core/router_registry.py`
  (`str(...)` around the header), `core/startup_factories.py` (the startup-hook type widened to
  `Callable[..., Any]`; the call was already correct at runtime) and `core/mcc/master_control.py` (`return None`).
* **`dependency-scan` (Trivy).** `dashboard`: react-router and react-router-dom 7.18.2 to 7.18.5, ws 8.21.0 to
  8.23.0. `mobile-app`: cross-spawn 7.0.6 to 7.1.1, ws 8.22.0 to 8.23.0, and the nested ws 7.5.13 to 7.5.14 (five
  lockfile entries). The mobile-app lockfile entries were edited by hand from `npm view` dist values; `npm ci`
  accepts both lockfiles. Trivy was not rerun locally. **`dashboard/dist` was NOT rebuilt:** the committed bundle does
  not reproduce from source even at the old lockfile (owner decision open), so it still contains the old react-router
  code.
* **Frontend.** On Node 20 under jsdom `crypto.subtle.digest` rejects a bare `ArrayBuffer` from another realm. The
  sha256 pin helpers in `frontend/src/hub/character/loadRose.ts`, `characterOrder.ts` and `frontend/src/hub/smartTurn.ts`
  now pass `new Uint8Array(buf)`: the same bytes, and the pin comparison is unchanged. Five failures reproduced on
  Node 20.20.2 and pass after. The full frontend suite on Node 20 here still had 3 timing-related failures that passed
  on the hosted runner.
* **Paper broker restore from Redis.** CI has a real Redis and local runs did not, which exposed three defects in
  `brokers/paper_trading.py`: `brackets_requested` / `brackets_applied` were in neither the snapshot nor `save_order`,
  so a restored order looked unprotected (a record that lacks them now reads False, never protected); the closed-trade
  history was restored in Redis hash order (now sorted by exit time, then entry time); open positions were restored in
  Redis set order, so `close_all_positions` order varied (now by open timestamp). No fee is double counted. Evidence:
  `tests/unit/test_paper_order_brackets_survive_redis_restore.py` (5 failed on the pre-fix tree) and
  `tests/unit/test_paper_history_restores_in_close_order.py`.
* **`scripts/doc_metrics.py`.** On a pull-request merge checkout `HEAD~1` is `main`, so the one-commit tolerance
  compared the branch's figure with main's. `_previous_on_branch` uses `HEAD^2` in that shape (first parent already
  in `origin/main`, second not) and `HEAD~1` otherwise. Evidence: `tests/unit/test_doc_metrics_pr_merge_checkout.py`.
* **Gates D and M are both red by verdict** (ML accuracy 0.503 against a 0.508 baseline; Sharpe -0.03 against the
  required 0.50; 19 of 21 runnable gates pass in `artifacts/gate_sweep_latest.json`). Two tests and
  `docs/audit/THE-THREE-REMAINING-FINDINGS.md` still said "only gate D" or "20 of 21"; they were corrected
  (`test_the_blocked_findings_document_stays_true.py`, `test_the_open_items_need_the_world_not_a_patch.py`). Neither
  gate was touched, and any change to gate M still needs an ADR.
* **`scripts/capability_callers.py`.** Each Python file is tokenized once (`_python_name_tokens`), `sweep(ids=...)`
  screens only the rows asked for, and rows are screened on a thread pool. The full sweep went from 122 to 174 s
  (over pytest's 120 s timeout on hosted CI) to 40 to 47 s, with identical rows. `tests/unit/test_backlog_report.py`
  now builds the report once per module.
* **`tests/integration/test_api_routing.py`.** Three tests assumed no Redis; CI has one. The new fixture
  `revocation_store_unreachable` points a fresh blacklist at an unreachable address. Probed by hand against a live
  Redis: a valid token was accepted and a revoked one refused on the WebSocket, GraphQL and `/me` paths; no fail-open
  was found there. The 1h OHLCV test asked for a timeframe only a gitignored local file can serve (the approved H1
  export was removed from git by owner decision); it now asks for 1d, and a new test pins the honest 503
  `ohlcv_unavailable` for 1h.
* **CI workflows** (`.github/workflows/ci.yml`, `tests.yml`). Node 20 and `npm ci --legacy-peer-deps` in `frontend/`
  run before the Python shards, because two test files need `frontend/node_modules/typescript`. `psql` and `pg_dump`
  now run from the service's own `postgres:16` image through two wrapper scripts, and the step refuses the job if the
  client and server majors differ: the hosted runner moved to an archive with no `postgresql-client-16`, the fallback
  installed 18.x, and pg_dump 17 and later writes `SET transaction_timeout`, which a 16 server rejects.
  `HOPEFX_REQUIRE_FRONTEND_BUILD` is documented in `.env.example`. pyarrow is optional: three research tests use
  `pytest.importorskip("pyarrow")`. **Neither workflow change has run on a hosted runner yet.**
* **Test-quality ratchet** (owner decision 2026-12-06, "count scripts as code, record waiver").
  `scripts/audit_test_quality.py` counts an imported `scripts.*` module and a root product module as repository code.
  The NO-PRODUCTION ceiling is 94, measured with that rule on `63c0e2aef`, where the old 191 was pinned; the branch
  measures 98, and four pure repository-config guards are waived in `NO_PRODUCTION_WAIVERS` in
  `tests/integration/test_test_quality_ratchet.py` (a stale waiver fails the ratchet). `test_hdwallet_uses_coincurve_not_ecdsa.py`
  was repaired instead of waived. `docs/assurance/WEAK_TEST_REGISTER.md` carries the regenerated counts.
* **`tests/integration/test_schema_constraints_enforced_on_real_postgres.py`.** `pk_totp_used_steps` added to the guard
  inventory; run on a local PostgreSQL 16.

**Not done / open.** No hosted rerun yet. `dashboard/dist` still carries the pre-fix react-router. The app and celery
image installs no `pg_dump`, so the daily `celery_app.database_backup` task cannot run in the container, and
`docs/runbooks/database-restore.md` pins no client version (a host client 17 or later produces dumps a 16 server
rejects). The approved-export loader serves whatever file is named `XAUUSD_H1.csv.gz` with no content or hash check.
The capability sweep counts differ between 3.11 and 3.12 on four rows (the PEP 701 f-string tokenizer).
`CI-GATES-NEVER-RAN` in the correction register should be re-measured now that a runner has executed steps. The
frontend suite's 3 timing failures on Node 20 here are unexplained beyond "passed on hosted".


## Codex findings: synthetic provenance and unproven opposite fills — 2026-12-06

**Synthetic-data provenance did not survive the tick cache.** `MarketDataOrchestrator._on_tick` wrote the Redis tick
record without `is_synthetic`, `source_type`, `source_id`, `environment` or `data_quality`, and `get_latest_tick`
rebuilt the tick from that record, so a synthetic EURUSD tick came back `is_synthetic=False` and
`api/trading.py::_check_synthetic_data_source` let a LIVE order through. `normalize_tick` and the quality engine's
`validate_tick` and `_reject` dropped the same fields by rebuilding the tick field by field; the gold consensus was
always marked real; and the guard also passed when there was no tick at all. Provenance is now written and restored
through `data_layer/types.py::provenance_record` and `provenance_from_record`; a record without a boolean
`is_synthetic` restores as `is_synthetic=True`, `data_quality="provenance_unknown"` (`PROVENANCE_UNKNOWN`, read by
`api/` through `data_layer.orchestrator`, the public surface); rebuilds use `dataclasses.replace`; a consensus with any
synthetic contributor is synthetic. An order that resolves to a non-paper broker is refused 503 on no tick or on
unknown provenance. Paper accounts are unchanged: only a tick proven synthetic refuses them.
Evidence: `tests/unit/test_synthetic_provenance_survives_the_tick_cache.py` (13 of 20 failed on the pre-fix tree);
gate row `synthetic_provenance_survives_tick_cache`.

**An opposite fill the route could not prove was booked as an open.** `_find_open_position_by_symbol` returned None
for any broker without `get_closed_trades`, so on a netting venue BUY 2.0 followed by SELL 2.0 was posted as
`trade_open SELL 2.0` and opened a SELL position the venue does not hold. The pre-order position is now read on every
venue (`_venue_pre_order_snapshot`, which accepts the adapters' real shapes; a failed read is an UNKNOWN sentinel, not
"no position"). `_record_fill` neither posts nor opens an opposite or unclassifiable fill without closed-trade proof:
it writes the existing unconfirmed-fill trace (`finance/fill_posting.py::trace_unconfirmed_fill`, read by
`find_unresolved_fills`) and answers `accounting_state="unconfirmed"`, `position_state="unresolved"`. The paper broker,
same-side adds and fills with no prior position are unchanged. Evidence:
`tests/unit/test_an_unproven_opposite_fill_is_not_booked_as_an_open.py` (12 of 15 failed on the pre-fix tree); gate row
`unproven_opposite_fill_not_booked_as_open`.

**Recorded, not fixed (owner decision 2026-12-06: fix at the live milestone).** The live-order `AuthorityGate` in
`api/trading.py` is built fresh per call and nothing can supply its approval token, so every non-paper order is
refused. See the dated correction under "A live order needs a PROVED second factor" above, which also records that
the test for that gate patches `AuthorityGate.check`.

**Not done.** Every live non-gold order is refused until `data_feed/redis_tick_writer.py` and
`cache/market_data_cache.py` stamp provenance. On a hedging venue a genuine opposite open is recorded as unresolved.
No exposure latch is set for an unresolved fill. The trace goes to the JSONL file only, because the REST route passes
no session factory. `get_ohlcv_from_ticks` and the replay paths were not audited for provenance. No broker, Redis or
venue run.


## A missing revocation module no longer accepts the token; the training-window pin no longer depends on the CPU — 2026-12-06

**Revocation.** `auth/jwt.py::decode_access_token` wrapped the revocation check
in `except ImportError: ...`, so if `auth.service` could not be imported, or an
ImportError escaped `is_access_token_revoked`, a validly signed token was
returned as accepted with no revocation check. Hosted CI did not reach this
path; it was found while tracing the WebSocket revocation test. The branch now
logs at ERROR and raises `jwt.InvalidTokenError("revocation check unavailable")`,
the family every caller already answers with 401 or `AUTH_FAILED`. No import
cycle was hidden by the `except`: `auth.jwt` imports `auth.service` only inside
the function. Evidence: `tests/unit/test_revocation_check_unavailable_refuses_the_token.py`
(3 of 5 failed on the pre-fix tree; the 2 that passed are controls) and 471
passing tests across the 21 files that touch the revocation path, on 3.11 and
3.12. One row in `docs/GATE_EVIDENCE.toml`.

**Training-window pin.** `tests/unit/test_cached_series_is_multi_symbol.py`
pinned a sha256 of the feature matrix. On a CPU without AVX-512 numpy's `log`
differs by 1 ULP in 222 cells of the return features, so the hash differed
while the window (`data_end` 2024-07-09, shape (1040, 15)) and the labels were
identical. The test now pins what is invariant: the dates, shapes, a hash of
the source OHLC values, a hash of `y`, and the features against a committed
reference (`tests/unit/fixtures/xauusd_h1_direction_features.npz`) with
`np.allclose(rtol=1e-12, atol=0)`. No second hash is accepted and nothing is
rounded. Mutations on a scratch copy: moving the frozen start by one bar fails
on `data_end`; a 1e-6 relative change to one close fails the OHLC hash and the
feature comparison. The window, the data and the loader are unchanged; the
frozen test window from 2024-07-10 stays sealed.

**Not done:** `TokenRevocationUnavailable` (Redis cannot answer) still
propagates out of `decode_access_token`; it fails closed, but the GraphQL
context catches only `PyJWTError`, so it probably surfaces as an internal error
rather than 401 or 503 (not verified by execution). `content_sha256` is still
recorded as `dataset_sha256` provenance in `ml/trainers/direction.py`, so that
provenance hash still differs between CPUs. No hosted run on a runner without
AVX-512 (simulated with `NPY_DISABLE_CPU_FEATURES`), no Redis server or
deployed route.


## Volatility-targeted sizing is T10's recipe, and stays OFF — 2026-12-06

`risk/vol_targeting.py` + one factor in `RiskManager.size_order`
(`vol_f = clip(target / forecast, 0, 2.0)`, before the position and
loss-at-stop caps, which still bind) behind `RISK_VOL_TARGETING_ENABLED`,
default false. **T10 ran on 2026-12-06 and failed on drawdown** (net max
drawdown 27.2% vs 26.5% unsized; `scripts/research/gold_vol_2026_12_06/RESULTS.md`
§11), so the switch stays off until a licensed intraday feed exists and a new
pre-registered test passes. No production daily-bar provider is wired.

The code is the recipe that was pre-registered and failed, not a variant of it:
Garman-Klass plus the squared overnight gap, floored at 1e-8 (flat bars kept and
counted, not dropped); Log-HAR h=1 by a purged expanding walk-forward refitted
every 63 sessions (embargo 5, at least 250 training rows, Duan smearing, level
floor at the smallest training target); target = median of the 252 most recent
forecast volatilities, the current one included. A stateless `evaluate` derives
T10's refit schedule from the bars: blocks start at the first bar on/after
2012-01-01, or at the first supplied bar if the series starts later. So the
factor depends on how much history the provider supplies (the fit expands from
bar 0; a rolling window moves the schedule daily); the module docstring says
what a provider must supply to reproduce T10. `MIN_SESSIONS` = 529 is necessary
only: a series starting after 2012 needs 567.

Parity, measured locally on T10's own daily bars (research data, not committed):
with each bar's `prev_close` supplied, the factor matches T10's on all 3,743
compared sessions (2,976 not 1.0) to 2.8e-14, and `evaluate` on 144 prefixes at
refit boundaries to 1.7e-14. Without `prev_close` (previous supplied bar's
close, which differs in 333 of 3,744 sessions) the factor differs by up to
0.067. Dropping the first 250 bars changes it by up to 0.064.

A dead feed cannot size up. A flat bar (O=H=L=C) is floored at 1e-8 and looks
calm; unguarded, a flat tail of 1, 3 or 10 bars drove the factor UP, to the 2.0
cap on a calm series. Any floored bar among the latest 22 sessions (the only
variances the latest forecast reads: ln v_t, the 5- and 22-session means) now
returns factor 1.0 with `fallback:floored_recent_bars:<k>/22`, logged at ERROR
by the manager, on both `evaluate` and the cacheable `forecast_and_target`
(`RECENT_FLOOR_WINDOW`; the parity function `t10_series` stays unguarded). Cost:
a feed with sporadic genuine flat rows sizes at 1.0 for 22 sessions after each.
T10's bars have 0 floor hits, so parity is unchanged (2.8e-14; all 144 prefixes
still `active`).

Evidence: `tests/unit/test_vol_targeted_sizing.py` checks every recipe value
against an independent per-origin transcription of the addendum, on synthetic
bars. Not done: a production daily-bar provider; floored bars inside the
TRAINING rows (older than 22 sessions, under the 10% fraction guard) change the
fitted coefficients, untested on real data.


## Second hosted run: thirteen failures, and hosted CI stopped again — 2026-12-07

The first hosted run that executed tests (PR head `d5be1543d`) passed shards 1,
2, 5 and 6 on both interpreters and failed on the items below. **The run after
it (`855cb1bae`) executed nothing:** every job ended in two seconds with
GitHub's annotation "The job was not started because recent account payments
have failed or your spending limit needs to be increased". So nothing in this
section is verified on a hosted runner yet; each item states what was measured
locally.

* **The main compose file was invalid under Docker Compose v5.** Four services
  set `pids_limit: 256` beside a `deploy.resources.limits` block with no
  `pids`; Compose v5.7.1 reads the missing value as 0 and refuses the project
  ("can't set distinct values on 'pids_limit' and
  'deploy.resources.limits.pids'"), so `config`, `up`, `logs` and `down` all
  failed. Both keys now carry 256. The limit was not removed.
  `tests/unit/test_compose_pids_limits_agree.py` (2 of 9 failed on the old file;
  one test asks Compose itself where Docker exists, one reads the YAML and needs
  no Docker).
* **`import ml` needed FastAPI.** `ml/__init__.py` imported
  `api.error_details.safe_error` at module level, which runs `api/__init__.py`
  and the whole web surface; the stdlib-only lineage workflow installs nothing
  and failed at import. The import first moved into the one `except` arm that
  uses it, which `tests/unit/test_exception_info_exposure.py` refuses (a
  function-local import is how a sweep misses a path); since 2026-12-13 the
  helper lives in stdlib-only `core/error_details.py`, `api.error_details`
  re-exports the same function (log name `api.error_details` unchanged), and
  `ml/__init__.py` imports it from `core` at module level. No integrity check or
  message changed.
  `tests/unit/test_ml_package_imports_without_web_framework.py` (2 of 3 failed
  before). **Still failing in that workflow:** `scripts/experiment_lineage.py
  check` reports a sha256 mismatch for `ml/saved_models/registry.json` in
  `ml/experiments/xgb-horizon5-v3-quarantined.json`; the record pins a mutable
  file that later commits changed legitimately. Owner decision,
  MASTER_OUTSTANDING §A31 item 31.
* **Dependency audits.** `cross-spawn` 7.0.6 → 7.1.1 in the frontend and
  dashboard lockfiles (lock entry only; `dashboard/dist` untouched).
  `filelock` 4.2.9 → 4.3.0 in `requirements.lock` through
  `scripts/refresh_security_lock.py`, floor raised in `requirements.txt`; the
  job's own audit went from 30 blocking to 0 locally. Two tests added to
  `tests/unit/test_ci_lock_carries_published_security_fixes.py`.
* **PR quality gate (`codacy.yml`).** It installs `ruff>=0.9.0` (0.17.6 on the
  runner, not the pinned 0.16.0) and lints all 816 changed production files, so
  it reports findings the repository's own hook does not. The findings in
  files with adequate coverage are fixed by hand with behaviour unchanged. Six
  lint-only files are NOT changed (`finance/__init__.py`, `finance/outbox.py`
  78%, `finance/risk_enforcement.py` 50%, `neural_text_model.py`,
  `news/geopolitical_risk.py`, `research/pipeline/models_deep.py` 51%): the
  coverage gate refuses a touched module below 80% or whose run times out, so
  they need tests first and that gate stays red on them. Bandit, hidden behind the ruff
  failure, had one HIGH finding (B613): literal bidi and zero-width characters
  in the regexes of `ai/guardrails/untrusted.py`. They are now `\uXXXX`
  escapes; the evaluated patterns are byte-identical.
* **The backup/restore test used a newer client than the server.** `tests.yml`
  runs the same shards as `ci.yml` and had no client step, so the runner's
  PostgreSQL 18 `pg_dump` wrote `SET transaction_timeout`, which the
  `postgres:16` service refuses. Both workflows now take `psql` and `pg_dump`
  from the service's own running image and fail in that step when client and
  server majors differ. `tests/unit/test_ci_workflow_parity.py` (3 new cases
  fail without it). The Docker wrapper has not run anywhere yet.
* **A stale coverage-budget test.** It still asserted `risk/manager.py` was
  capped at 180 s after the owner approved the long budget for it.
* **A frontend test raced the UI.** The screen-share button's `aria-pressed`
  is set after `getDisplayMedia` resolves; the test asserted it as soon as the
  mock was called. It now waits for the state. Not a product defect.

* **A data-quality test built its "future" tick at collection time.** In a
  long shard the 120 s margin had expired before the test ran, so the tick was
  inside the engine's 5 s tolerance and correctly judged good. The tick is now
  built inside the test (a 130 s delay after collection reproduces the hosted
  failure on the old file). `data_layer/quality/engine.py` is unchanged.

The correction-register gate tests were deferred from this commit; see the
next section.


## The correction register measures in parallel, hermetically, and writes stable evidence — 2026-12-07

**What was wrong.** On the hosted runner, shard 0 held only
`tests/unit/test_correction_register_gate.py`, which took about 45 minutes
(2,345 s in `scripts/ci/test_durations.json`) and failed. Its verdicts depended
on the machine. CI-GATES-NEVER-RAN reads GitHub through `gh`. The pytest
witnesses inherited the ambient `DATABASE_URL`/`REDIS_URL`, so the committed
e2e row read `ValueError: Redis URL must specify one of the following schemes`.
Every `--write` also rewrote every witness row, because the evidence carried
pytest's duration.

**What changed** (`scripts/correction_register.py`):

* **Measuring.**
  * Probes run on a thread pool. `HOPEFX_REGISTER_WORKERS` sets the pool size:
    the default is min(4, cores), and a malformed value falls back to serial.
  * Each pytest witness runs once per file set, behind a per-key lock, with a
    private SQLite file, a refused Redis (`redis://127.0.0.1:1/0`) and no
    `ASYNC_DATABASE_URL`.
  * In-process first-party imports in probes hold one `_IMPORT_LOCK`. An AST
    test keeps new probe imports under that lock.
* **What `--check` refuses.**
  * The document's shape is checked before any probe runs.
  * The verdict is now per row: a finding with no recorded status in the
    generated block is refused.
* **The outside-world exemption.**
  * It is one row, CI-GATES-NEVER-RAN, whose only probe is `gh`.
  * `--check` judges that row at its recorded status and prints a NOTE when it
    measures another.
  * `--write` now prints an **Outside world** line under that row, so the
    document says the row is not re-verified.
* **Evidence text.**
  * Witness evidence is pytest's summary line, without its duration. The summary
    is found even when a library's error lands after it in stdout or stderr.
  * Tied counts sort by (-count, name). PARAMETRIZED-WEAK-TESTS-BECAME-VISIBLE
    had been swapping `TAUTOLOGY 3` and `RANGE-OK-5XX 3` with the hash seed.
  * The `/tmp` caveat on the price import no longer depends on `TMPDIR`.
* **Requirements traceability.** The probe returns UNVERIFIED when git cannot
  compare the recorded commit with HEAD, for example on a shallow clone. Before,
  it said nothing was stale.
* **`--rows-json PATH`** dumps the measured rows for comparison.

**Evidence** (local, 4 shared cores, loaded by other agents):

* **Status identity.** All 252 statuses were identical in three runs:
  serial (`HOPEFX_REGISTER_WORKERS=1`), parallel, and parallel under a hostile
  `DATABASE_URL`/`ASYNC_DATABASE_URL`/`REDIS_URL` pointing at 203.0.113.9 (which
  exits 0 with "document agrees"). Evidence differed only in what this change
  removes: durations, the e2e tail and tie order.
* **`--check` timing.**

  | Mode | Wall time | Load average |
  |---|---:|---|
  | Parallel | 111 s | 4.1 → 4.8 |
  | Serial | 181 s | 4.7 → 2.6 |

* **The gate test file** ran 55 passed in 311 s at load 3.3 → 2.8. The 45-minute
  baseline was a hosted figure and was not re-measured locally.
* **Tests.** Each new test was proven to fail with its change reverted, then
  passed when the change was restored.

**Not done.**

* No hosted run has been observed, so the CI duration and verdict there are
  unverified.
* `scripts/ci/test_durations.json` was not changed. It is a hosted measurement
  whose run id a test pins.
* `gates-self-hosted.yml` checks out without `fetch-depth: 0`. The traceability
  probe will now read UNVERIFIED there, and `--check` will report STALE, until
  that workflow fetches history or the matrix is regenerated.
* `test_gate_sweep_artifact_is_not_stale.py` failed at aaf5e8bca: that commit
  edited `scripts/ci/gate_a_auth_coverage.py` and did not commit the sweep it
  re-ran, because the secrets scanner flagged the record's two new hashes. The
  sweep is re-recorded in this commit (19 of 21 runnable gates pass; Gate D and
  Gate M fail as they are meant to on the shipped model) and the two hashes are
  in `.secrets.baseline`.


## Lineage rows can pin a git revision; the quarantined record passes `check` again — 2026-12-07

`.github/workflows/ml-lineage.yml` runs `python scripts/experiment_lineage.py check`, which refused
`ml/experiments/xgb-horizon5-v3-quarantined.json`: the record hashes `ml/saved_models/registry.json` as it was on
2026-10-10, and three legitimate commits on 2026-11-18 rewrote that file. The same record's model row
(`advanced_oos.pkl`) also failed, because `30d097c28` retired and deleted the file on 2026-11-17.

Owner decision (2026-12-07, MASTER_OUTSTANDING §A31.31): pin the registry at the record's commit; do not re-record
and do not drop the row. `ml/experiment_lineage.py` now accepts `git_revision` (full 40-hex commit) and optional
`git_blob` on an artifact, dataset or model row, and verifies the recorded sha256 against the blob at that commit
(`git cat-file`, argument lists, no shell). A commit or path missing from the clone fails; a malformed revision is
refused; unpinned rows are unchanged. Both rows name `c94db07bac1d` (the run commit in the record); the registry blob
there (`7c9bd433b302…`) hashes to the recorded `d14be4b2…`, and the model blob to `dc7454d8…`. `.secrets.baseline`
was updated for the new hex lines.

Evidence: `tests/unit/test_experiment_lineage_pinned_revision.py` (21 of 25 failed on the unmodified code) plus
`test_experiment_lineage.py` and `test_experiment_lineage_refusals.py`; `check` exits 0. **Not done:** no hosted
runner run (billing is blocked); the model-row pin extends the owner's registry decision and awaits confirmation; the
workflow already uses `fetch-depth: 0`, so a shallow clone is the only way a pinned commit goes missing, and it fails.


## Lint edits and coverage tests for five modules; `finance/__init__.py` held back — 2026-12-07

Six production files carried lint-only edits (import order, blank lines, a stray unused name) that the PR quality gate
wants, and the per-module coverage gate (`scripts/pre_commit_coverage.py`) measures every touched non-test module. Five
now pass it with tests that exercise behaviour; the sixth, **`finance/__init__.py`, stays at HEAD**. Its coverage run is
charged ten unrelated test files and cannot finish inside the gate's 180 s cap (next paragraph). **Superseded the same
day:** the owner decided to fix the pairing, and the edit was then applied (last section of this file).
`tests/unit/test_finance_package_startup_hook.py` is kept: it runs the registered
`financial_integrity_loop` startup hook and asserts what it hands to `finance.reconciliation.run_forever`.

Measured with the gate's own functions (`_find_test_files` + `_run_coverage`, per module, floor 80 %), 4-core host,
load average 1.1 to 3.4, `nice -n 10`:

| Module | Tests charged | Coverage | Wall / cap |
|---|---:|---:|---:|
| `finance/outbox.py` | 4 | 97.84 % | 15.9 s / 60 s |
| `finance/risk_enforcement.py` | 2 | 98.65 % | 13.1 s / 60 s |
| `neural_text_model.py` | 1 | 84.94 % | 17.5 s / 60 s |
| `news/geopolitical_risk.py` | 3 | 98.08 % | 15.9 s / 60 s |
| `research/pipeline/models_deep.py` | 7 | 95.58 % | 32.2 s / 70 s |

`models_deep.py` first **timed out** (70.1 s of 70 s, no figure) and the repeat passed at 69.3 s: the new tests train
4-unit LSTMs, and with every core of a busy host working on them one LSTM step took 0.34 s (two tests: 17 s on four
threads, 4 s on one). The test file now fixes torch to one thread for its duration (`_single_torch_thread`); the
result of any test is unchanged, only the wall time (32.2 s afterwards).

`tests/unit/_migrated_database.py` is the new shared helper: thirteen ledger and fill-posting files each ran
`alembic upgrade head` in a subprocess per test (about 1.7 s apiece); the chain now runs once per process and each test
copies the migrated file. The gate skips files under `tests/`, so it is not measured.

**Production defects the new tests pin and do not fix** (none was changed here; the four geopolitical ones were fixed
later the same day — see "No geopolitical data is no geopolitical signal — 2026-12-07" below):

* `news/geopolitical_risk.py`, four `xfail(strict=True)` tests in
  `tests/unit/test_geopolitical_risk_sources_and_clients.py`, each flips to a failure when fixed:
  `test_no_data_is_not_a_bearish_signal` (with every source down the outlook reads "bearish"),
  `test_serving_the_stale_cache_does_not_make_it_fresh` (a stale cache is re-stamped fresh on each poll),
  `test_the_gold_optimised_factory_is_repeatable` (`get_custom_layer_config()` damps the layer weights again on every
  call: `natural` 0.5 to 0.35 to 0.245), `test_one_instance_does_not_change_another` (`__init__` shallow-copies
  `LAYER_CONFIGS`, so one instance's config leaks into the others).
* `research/pipeline/models_deep.py`: `DeepPredictor.save` does not store the width/depth arguments, so a checkpoint of
  a non-default network cannot be reloaded (`RuntimeError: size mismatch`). Pinned as a PASSING test of the present
  behaviour, `test_load_cannot_restore_a_network_built_with_non_default_sizes` (not an `xfail`, so fixing it makes that
  test fail and it must be rewritten). `evaluate()` returns a NaN AUC for single-class input on the installed
  scikit-learn (older versions raised); this is recorded in the docstring of
  `test_evaluate_falls_back_to_chance_auc_when_the_metric_cannot_be_computed`, which simulates the raise, so **no test
  pins the NaN itself**.

**Decided and fixed 2026-12-07 (last section of this file), was an open owner decision: the coverage gate paired
`finance/__init__.py` with ten unrelated test files.**
`scripts/pre_commit_coverage.py::_imports_module` matches the dotted name `finance.` as a substring, so
`yfinance.` (and any other name ending in `finance.`) counts as an import of the `finance` package. Ten test files that
only use `yfinance` are charged to `finance/__init__.py`, which is why its run exceeds 180 s. Fixing the match (anchor
it at a word boundary) changes which tests the gate runs for every module, so it is not done here; holding back the
production edit keeps the gate honest meanwhile.

**Test-quality ratchet.** At HEAD it failed: VACUOUS 833 against 830, and NO-PRODUCTION 95 against 94 (the second from
`tests/unit/test_compose_pids_limits_agree.py`, which imported nothing from the repository). Repaired, ceilings
untouched: nine vacuous tests were made to assert (seven in `test_vol_targeted_sizing.py` delegated to a helper method
the auditor cannot see, now a module-level helper it can; two in `test_experiment_lineage_pinned_revision.py` only
called `validate_record`, now assert what it returns and that the working copy had moved on), and the compose test
gained one that runs the repository's own `scripts/ci/gate_c_docker_compose.py` on the main file. VACUOUS is now 826.


## No geopolitical data is no geopolitical signal — 2026-12-07

`news/geopolitical_risk.py` read "nothing measured" as a measurement. With every source down,
`WorldMonitorAPIClient.calculate_gold_risk_score()` scored 0 and reported `gold_outlook` "bearish"; and the path the
API and the frontend actually use was worse — measured before the fix, `GeopoliticalRiskProvider.get_gold_trading_signal()`
scored the hard-coded static baseline as live and answered **BUY / strongly_bullish / risk 100 / confidence ~1.0**.
Three more defects: serving the stale cache re-stamped it `now()` on every poll, so `stale_cache_max_age_s` never
tripped; `CustomDataLayerConfig.__init__` shallow-copied `LAYER_CONFIGS`, so one instance's changes leaked into the
class and every later instance; and through that, `get_custom_layer_config()` damped layer weights again on each call
(`natural` 0.5 → 0.35 → 0.245).

* Nothing measured is now explicit: `GoldImpact.UNKNOWN` (`"unknown"`), no score (`None`), `data_available: false`
  and `unavailable_reason`. The client returns that when no layer answered; `get_risk_assessment` returns it when
  there are no events, only the static baseline, or a live cache older than `stale_cache_max_age_s`
  (`_measurement_gap`), and otherwise scores live events only. `get_gold_trading_signal` then answers HOLD with
  strength and confidence 0 — never BUY or SELL. A measured low score still reads "bearish".
* `_fetch_events_from_source` flags when it serves the stale cache; `_refresh_cache` then keeps the cache timestamp,
  does not reset the recovery warning or failure counters, and does not re-add the events to history.
* `CustomDataLayerConfig` deep-copies its table (and copies a caller's override dict).
* `api/news.py::get_sentiment_for_symbol` skips an unmeasured assessment explicitly (it was safe only because
  `float(None)` raised inside a bare `except`).

Evidence: the four former `xfail(strict=True)` tests in `tests/unit/test_geopolitical_risk_sources_and_clients.py`
xfailed on the pre-fix module and pass now; `TestNothingMeasuredIsNoSignal` (all sources down, kill switch, a 2-hour
live cache, the module helper — failed on the pre-fix tree with `'BUY' not in ('BUY', 'SELL')`) and two stale-cache
tests were added. Two assertions encoded a fabricated score for no data and were corrected:
`test_no_data_at_all_scores_zero` (now `..._has_no_score`, `None`) and
`test_geopolitical_risk.py::test_global_risk_score_in_range` (unmeasured is `None`; a measured case keeps the range
check). Coverage of the module by the gate's own method: 98.25%.

Not done: `/api/news/geopolitical/events` still serves the static baseline for display; `NewsSentimentEngine
.get_geopolitical_risk_score` (read only by its `health()`) still scores whatever is cached, static baseline
included; the frontend's `GeopoliticalPanel` does not read `data_available`, and `chart-api.ts` still types `risk_score` /
`global_risk_score` as `number` (by reading, not run: the panel shows HOLD, an "UNKNOWN" badge and a `—` gauge
label for a `null` score, and does not crash). No live World Monitor, GDELT, ACLED or ReliefWeb run.


## Portfolio volatility target that can only reduce paper size — 2026-12-13

ADR 0072 (owner accepted option (a) of ADR 0071 on 2026-11-30) was designed and never built until now.
`risk/vol_target.py` computes, for an order that opens or increases exposure, the largest quantity that keeps
the account's ex-ante portfolio volatility (EWMA covariance, com 60, of daily log returns on the common-date
intersection, annualised 252/365, at least 60 returns, no forward fill) at or below `allocator_target_volatility`
and the order instrument's Euler contribution at or below `position_sizing_volatility_target`. Both keys are
tighten-only (ceilings 0.10 and 0.01), read through `read_with_status`, and refuse when unreadable or out of
range; there is no fallback to the defaults over an unreadable store. Reducing and closing orders are never
scaled or refused. The layer takes the design's linear scale and then shrinks until both limits actually hold,
so the quantity returned is never above the request or the linear scale and passes when resubmitted.

Wired: the last cap in `RiskManager.size_order` (after every gate and cap; the approval token binds the capped
quantity); gate `portfolio_vol_target` in `api/trading.py::_run_standard_risk_check`, after the size gate, answering
409 with `max_allowed_quantity` (the user's quantity is never shrunk; the 409 is raised before the broker, so the
Idempotency-Key is released); validation (422, nothing saved) and old/new audit on `PATCH /platform/config` and
`PUT /platform/config/full`; `/health` components `vol_target` (`off` / `on:paper` / `on:unvalidated_live` /
`on:refusing:<reason>`) and `vol_target_trim`. The trimmer starts at app startup only with both flags on and
`TRADING_MODE=paper` and no live switch; it trims per personal paper account through `partial_close_position`.

**Both flags default false. Do not switch them on to make a figure move: that is an owner step (ADR 0072).** With
the flag on, XAUUSD orders refuse `vol_target:stale:XAUUSD` (no fresh daily source for gold) and the shared engine
refused `vol_target:no_bar_provider` until `core/vol_target_engine_feed.py` wired it (startup component `vol_target_engine_feed`: a daily-bar cache refreshed every 600 s only while the flag is on, through the order route's source, plus the shared paper book read at sizing time); gold still refuses. Both are the layer failing closed. A stopped trimmer is released with `POST /api/superadmin/risk/vol-target/trim/release` (superadmin + 2FA, audit row first) or the script. Both engines used to size every decision as long (no `direction` passed); they now size shorts as shorts. Evidence:
`tests/unit/test_portfolio_vol_target.py` (64; 11 fail without the `size_order` hook), `test_vol_target_trimmer.py`
(28), injection rows `vol_target_portfolio_cap_reduce_only` and `vol_target_trimmer_reduce_only_fail_closed` in
`docs/GATE_EVIDENCE.toml`. Not run here: `test_vol_target_api_paths.py`, `test_vol_target_trim_release_route.py`, the runner and `wire()` (need fastapi); T6 is `tests/unit/test_vol_target_engine_feed_and_tracing.py`. Not built:
HAR shadow (D6), phase-2 `PreTradeGate` check, T8. No paper or broker run.


## Rows are tagged real or synthetic; training and Gate M drop the synthetic ones by default — 2026-12-13

The old 0.5734 accuracy was partly leakage from bars no market printed (flat gap fills). Until now no row
carried its own tag. `utils/bar_provenance.py` is the one rule (re-exported as `core.bar_provenance` for `ml`, which may not import `utils`): a row is synthetic when its writer says so,
when it carries an `is_synthetic` that is not a real boolean (fail closed), or when it is a flat bar
(open == high == low == close). False means "not known to be synthetic"; a CSV cannot prove more.

* **Writers.** `data_feed/redis_tick_writer.py::build_tick_payload` / `RedisTickWriter.write` stamp the five
  provenance fields `data_layer.types.provenance_from_record` reads back; no boolean flag is stored synthetic /
  `provenance_unknown`. `data_feed/multi_source_feed` (yfinance, Alpha Vantage, Twelve Data) says
  `is_synthetic=False`. `cache/market_data_cache.py::cache_tick` / `cache_ticks` tag every cached tick (`TickData`
  gained optional provenance fields). `data_layer/aggregator/ohlcv_builder.py` marks its own gap-fill bars
  `is_synthetic=True`, and `data_layer/tick_bars.py` serves `is_synthetic` per bar (any synthetic or unproven
  tick in the bar, a gap fill, or an unreadable span), also on `OHLCVBar` in `/api/trading/ohlcv`.
* **Readers.** `ml.cached_series.load_cached_daily` now drops synthetic bars by default (`exclude_flat=True`
  was opt-in); `ml.train_advanced.fetch_gold_ohlcv` drops them after the plausibility gate
  (`exclude_synthetic=False` keeps them); `ml/ab_baseline.py::_load_csv` (Gate M) drops them unless
  `AB_INCLUDE_SYNTHETIC=1`. `scripts/measure_symbol_data.py` and `scripts/predict_offline.py` pass
  `exclude_flat=False` on purpose (raw measurement, offline prediction).
* **Effect.** XAUUSD frozen file: 813 of 6,571 bars dropped by default, 63 of them in the 2020+ clean window.
  Gate M's next run scores on fewer bars, so its numbers will move; it was not re-run here (no sklearn/xgboost).
  `scripts/measure_component_skill.py --check` still passes; the gold ledger was not re-measured.
* Evidence: `tests/unit/test_rows_are_tagged_real_or_synthetic.py` (13; 7 failed on the old writers, the other 6
  test the new rule itself). Not covered: `data_layer/cache/redis_store.py`, the replay engine and the
  standalone `local_price_feed.py` were not changed; other bar CSV exporters were not audited.


## Macro data reaches a bar only once it was public — 2026-12-12

Every macro join was `reindex(bars, method="ffill").fillna(0.0)` on the observation date (MASTER_OUTSTANDING §A31
item 23). That used a daily close on bars stamped before it printed (an hourly bar at 01:00 read that day's close),
used January CPI (FRED dates it 2024-01-01) from 1 January instead of its mid-February release, used a quarterly
WGC figure from the first day of its quarter, and turned bars before a series' first print into 0.0 readings.

* **One join.** `ml/macro_alignment.py::align_as_of` is now used by `ml/macro_features.py`,
  `ml/advanced_features.py::add_intermarket_features` and `add_cot_proxy_features`, `MacroStore.align_to_hourly`
  and `examples/generate_proof_artifacts.py`. Each series has a `Publication` rule: Yahoo daily closes from 00:00
  UTC the next day; FRED daily (H.15, VIXCLS) from the start of the second business day; DTWEXBGS 8 days; CPI one
  month and 20 days after its stamp; PCE and M2 two months; FEDFUNDS one month and 3 days; COT 4 days; WGC quarterly
  3 months and 45 days; WGC monthly one month and 15 days. A store name filled from two sources takes the slower
  source's rule (store `dxy` waits 8 days even when it came from the Yahoo CSV). A series with no rule is NaN (fail
  closed). US holidays and unusually late releases are not modelled. The bar timestamp is taken as the decision
  time, which is conservative for bars stamped at their open.
* **Missing stays missing.** Bars with no public value, and features derived from them (returns, z-scores, flags,
  composite scores), are NaN. A series absent altogether still gives a constant 0.0 column so the schema is fixed;
  a constant carries no information. `build_advanced_features` and `FeatureEngineer.create_features` already drop
  rows with a missing feature, so macro training sets now start where macro history starts instead of training on
  zeros. Inference already abstains on any NaN feature. The store's staleness cap is now measured from the moment
  the newest value became public.
* **Already-aligned frames are not delayed twice:** `align_as_of` marks its output (`attrs[AS_OF_MARKER]`).
* Evidence: `tests/unit/test_macro_features_are_point_in_time.py`, 14 tests; 13 failed on the pre-fix tree (the
  14th, no double delay, is a control). Seven tests that pinned the old same-day fill or 0.0 pre-history were
  rewritten to the new contract, each saying why (`test_macro_store.py`, `test_stale_macro_does_not_reach_the_model.py`,
  `test_ml_macro_features.py`, `tests/e2e/test_e2e_wiring.py`, `tests/system/test_smoke_critical.py`). Five
  intended NaN rolling means in `ml/advanced_features.py` carry `# healer: ignore — NaN by design` for the analyzer.
* **Not done:** no model was retrained, re-scored or promoted; no committed artifact uses macro features
  (`macro_features: false` in the registry), but any future macro model must be trained after this change. The
  2026-12-06 research studies built their own lagged macro inputs and were not re-run. Still zero-filled elsewhere:
  ~~`ml/live_inference.py` about line 197 imputes a feature row with 0.0; the `dl_macro_*` columns in
  `ml/features_extended.py` broadcast the current snapshot to every row~~ (fixed the same day, next
  section); `data_layer/feeds/macro/cftc_cot.py`
  injects neutral 0.0 COT series when CFTC is unreachable; the derived zero-fills in
  `examples/generate_proof_artifacts.py` remain (its join is fixed). The ML test files that need scikit-learn,
  scipy, joblib or aiohttp could not run here (not installed); 51 such failures are identical before and after.


## Vol-targeted trend study: no development evidence — 2026-12-12

`scripts/research/trend_vol_2026_12_12/` (owner asked "set up the study"). `PREREG.md` was committed
(`67bef06a`) before any code: 10 fixed-rule trials, 12-month trend (30-day on H4) sized to 10% volatility,
with and without skipping the top fifth of volatility, on XAUUSD D1, BTC/ETH D1 and H4 from the committed
series, tested against a vol-targeted long baseline after the measured 4.106 bp per side, Holm across the 10,
DSR on the Gate M ledger (N now 78). One run, development data before 2024-07-10, the sealed window unread.
**No trial passes.** Gold trend lost money (Sharpe -0.19 vs 0.76 for holding at the same risk; 3.1 scored
years); the volatility filter never helped; the one lead is 30-day trend on 4-hour crypto bars (Sharpe 1.39
BTC, 1.28 ETH vs 1.14 and 0.71; raw p 0.33 and 0.16; DSR 0.76 and 0.64), which needs its own
pre-registration and, for a sealed test, Gate C. Nothing registered, promoted or wired.
`pytest --noconftest tests/unit/test_trend_vol_study_rules.py`.


## Data-layer features fill one row, and nothing live is zero-filled — 2026-12-12

`ml/features_extended.py::add_data_layer_features` copied one orchestrator snapshot onto every row, so
old bars carried today's spread, VIX and news (MASTER_OUTSTANDING A13). It now fills only the row the
snapshot describes: the newest row live, or the last row at or before `as_of` (`_snapshot_row`). Every
other row is NaN, and with `as_of` the live-only groups (microstructure, tick quality, FRED macro,
`_LIVE_ONLY_DL_COLUMNS`) are NaN on every row, because the orchestrator cannot read them as of a past
moment. A non-finite reading stays NaN instead of 0.0. `ml/live_inference.py`: the feature cache stored
NaN and inf as 0.0, so the first call refused an unmeasured feature and every cache hit scored a zero;
it now stores NaN, and the MTF append (`_mtf_for_rows`) no longer zero-fills. Live effect: a NaN reading
now makes the scorer refuse instead of score 0. Training already opted out of these groups (A13).
Evidence: `tests/unit/test_live_features_are_not_zero_filled_or_broadcast.py` (5 of 5 failed on the
pre-fix tree); six tests that pinned the broadcast and the 0.0 scrub were rewritten
(`test_ml_features_extended_data_layer.py`, `test_feature_cache.py`), each saying why. Over the 43 test
files that touch these modules the failure set is identical before and after (121, all missing
scikit-learn/aiohttp/joblib here). The two items left open here were closed the next day (next section).


## Unmeasured inputs are refused or left missing, not zero-filled — 2026-12-13

Owner asked "fix those three" (the items left open by the section above).

* **Predictor.** `ml/advanced_predictor.py::predict` filled NaN with 0.0 on the scored row, the variance
  window and the MTF columns, then scored. It now refuses with `abstain_reason` `unmeasured_features:<n>`
  when any feature on the scored row is NaN or infinite (`_unmeasured_columns`). `_align_features` gives a
  missing column the scaler's training mean when one was recorded, and NaN (refused) otherwise; it was 0.0.
  The online adapter (`update`) no longer learns from such a row, and the hybrid ensemble's XGB leg returns
  `None` for one. The variance check skips missing cells on older rows.
* **Inference engine.** `ml/inference_engine.py::_build_features` zero-filled its MTF columns. Its `X` is a
  validation frame only (the predictor rebuilds its own features), so optional columns (`dl_*`, MTF) that
  nothing measured for the newest bar are now dropped from it; Gate 1 still refuses a NaN in any column built
  from the bars.
* **Placeholders.** `ml/features_extended.py::add_data_layer_features` gave every absent key a placeholder
  (spread 0.0, buy pressure 0.5, 48 h to the next event, tick confidence 1.0, VIX 0.0). An absent key, a value
  derived from one (yield curve, pressure divergence, tick count), the bullish share of zero articles, and
  order-book depth when `OrderBookFeed` has no snapshot are now NaN. The microstructure engine marks its
  fewer-than-10-ticks placeholder state with a new key `micro_measured` = 0.0 (1.0 otherwise); the builder
  then leaves the micro group NaN. Other readers of the engine keep the neutral values they always had.
  `data_layer/orchestrator.py::get_ml_features` leaves out `tick_confidence`, `tick_spread_pct` and
  `bid_ask_spread` when there is no tick (they were 0.0).
* **COT.** `data_layer/feeds/macro/cftc_cot.py` injected five years of zero positioning, dated up to today,
  when CFTC and the local cache were both unavailable. It now injects nothing (`_neutral_series` removed).
  A report field that is absent gives no series, a week with a missing count or zero open interest is left
  out, and the year frames are no longer `ffill().fillna(0.0)`ed together.

Live effect: an unmeasured feature the model uses now makes `AdvancedPredictor` abstain instead of scoring 0.
Any model that asks for `ret_1` is refused by `AdvancedPredictor`, which does not build it (only
`ml/live_inference.py` does). No model was retrained or promoted.

Evidence: `tests/unit/test_unmeasured_inputs_are_refused_not_zeroed.py` (16 tests; 14 failed on the pre-fix
tree, 2 are controls). Five tests that pinned the old behaviour were rewritten, each saying why
(`test_fixes.py`, `test_hybrid_ensemble_predictor_legs.py`, `test_ml_advanced_predictor.py`,
`test_ml_features_extended_data_layer.py`, `test_prediction_components_use_right_inputs.py`). Over the 118 test
files that touch these modules the failure set is the same before and after (532 entries, all from scikit-learn,
aiohttp, fastapi and joblib missing here), except the renamed COT test, which fails here for the same missing
aiohttp. **Not done:** the macro calendar still reports 48 h when it has no event (it cannot tell an empty
calendar from a quiet one); the sentiment engine's no-article state, `OrderBookFeed.get_ml_features` and
`MicrostructureEngine._zero_features` still return neutral values to their other readers (risk, API);
`_align_features` still imputes a training mean for a missing column; the `cot_oi_momentum_*` proxies in
`ml/advanced_features.py` still `fillna(0.0)`.


## Paper TEST SIGNAL: a labelled moving-average cross drives the paper lifecycle — 2026-12-13

The ML model cannot serve paper trading now (the feature check refuses `xgb_horizon5_v3`; the newer candidate
stays in staging, unpromoted, owner decision 2026-12-13), so `core/paper_test_signal.py` runs the paper
lifecycle on a simple moving-average cross to check the plumbing. **It is a test signal with no measured edge,
and nothing it produces is evidence of performance.** Every decision carries `TEST_SIGNAL_LABEL`, every paper
position it opens carries model version `paper-test-signal:sma-cross`, and its summary says
`evidence_of_edge: false`.

`PaperTestSignalRunner(broker, risk_manager, symbol)` reuses existing parts only:
`strategies/ma_crossover.py::MovingAverageCrossover` makes the signal, `RiskManager.assess_risk` and
`calculate_position_size` approve and size it (the same calls `core/signal_engine.py::_assess_risk_and_size`
makes), `risk/pre_trade_gate.py::PreTradeGate.check` then runs on the exact sized order (kill switch, halt,
daily loss, drawdown, CVaR, size caps) and a refusal sends nothing, and `PaperTradingBroker` fills it with a
stop-loss and take-profit. One closed bar per `on_bar`: the
bar is refused unless every price is finite, positive and inside its own high/low; the broker is marked at the
close (brackets checked); a cross the same way as the open position is a hold; an opposite cross closes in full
and then opens the new side if risk approves. `partial_close(fraction)` and `close()` exist for the rest of
the lifecycle. After a restart the book comes back from Redis; the moving averages live in memory, so
`warm_up(bars)` replays the earlier bars without trading.

**Paper only.** The runner refuses to start unless `PAPER_TEST_SIGNAL_ENABLED=true` (default false), the
broker is a `PaperTradingBroker` (anything else is refused, whatever it calls itself), a risk manager is
given, and none of `TRADING_MODE=live`, `LIVE_TRADING_ENABLED`, `FEATURE_LIVE_TRADING` is set. It does not
touch the REST order route, the authority ladder, the model registry or `core/signal_engine.py`'s gates.

`PAPER_TEST_SIGNAL_ENABLED=true python scripts/paper_test_signal_replay.py --symbol XAUUSD` replays committed
daily bars brokerless and prints the paper book at the end. It reads only bars before the frozen test split
(2024-07-10) and refuses a later `--end`. Its figures are the paper account's arithmetic on a no-edge signal;
never present them as a result.

Evidence: `tests/unit/test_paper_test_signal_lifecycle.py` (market data in, signal, risk refusal and approval,
fill, position, marks moving unrealised P&L, partial close, opposite-cross reversal, balance = initial + realised
history, restart through Redis with the next cross closing the restored position, the frozen-split refusal).
The analytics test (`api/performance.py::_personal_equity_and_trades` reads the same book) needs FastAPI and was
not run where this was written. **Not done:** no live market feed is wired to `on_bar` (the paper runner's
FIXRouter path refuses dict orders through `RiskManagerGate` by design), and the shared signal engine is
unchanged.


## A live order needs a second person's single-use approval for that exact order — 2026-12-13

Measured before: `api/trading.py::_check_authority_ladder` built a fresh `AuthorityGate` whose token table was
empty, so a token genuinely issued by `POST /api/nucleus/authority/approval` was refused, and `OrderRequest` had no
field for one. Not a bypass: every live order was refused. Wired naively it would have been weak: the action named
the symbol only (one token passes any size or side), and a token records no approver (self-approval, against
directive 16).

Now `ai/authority/order_approval.py::authorize_live_order` takes the token atomically out of the same store
`/authority/execute` uses (`api.nucleus._consume_approval`, via `_consume_order_approval`) and refuses unless the
record is `restricted`, its action is exactly `place_order:<SYMBOL>:<side>:<quantity>`, its operator is the placer,
its `approver_id` is a different account, and it has not expired. A refused token is already spent. The proved
second factor is checked first, so an unproved session does not spend a token. `OrderRequest.approval_token` is
excluded from `model_dump` and `repr`. Paper orders are unchanged.

**Still refused in practice:** `/authority/approval` binds the token to the issuer and writes no `approver_id`, so
no token it issues can pass. A two-person issuance route (a superadmin approving a named trader's exact order) is
the owner's decision and is not built. GraphQL `placeOrder` and the hedge route carry no token, so live orders there
stay refused. The engine, SmartRouter and copy-trading paths use their own approval tokens and were not changed.
Evidence: `tests/unit/test_live_order_needs_a_second_persons_single_use_approval.py` (27 pass here; the 4 route tests
need FastAPI, which is not installed in this session, and were not run).

**Open risk (recorded 2026-12-13; addressed the same day by the standing limits at the end of this file):** this second-person approval guards `POST /api/trading/orders`
only (and through it the REST hedge route). Automated engine orders never reach `_check_authority_ladder`: no caller
outside `api/trading.py` calls it. Engine orders carry the risk manager's own
approval tokens (`risk/approval_tokens`), which prove a risk check ran, not that a second person agreed. Once
`ENGINE_AUTOSTART` and auto-trading are on against a live venue, no human approves an engine order (the root
engine and `execution/trade_executor.py` require `risk_approval_token` from `RiskManager.size_order`; the signal
engine and copy-trading order paths were not traced here). The live
deployment gates and the kill switch still apply there. Whether engine trading needs a separate live activation
approval (for example a session-level, expiring two-person grant) is an owner decision.

## Live-order approval queue: a trader asks, a second person approves, the order spends it once — 2026-12-13

Owner decision ("Build the queue"). Nothing issued a token the approval check above would accept, so this is how a
live order gets its second person. Same dual-control shape as `api/superadmin/trading_interventions.py`.

* **Ask:** `POST /api/trading/live-approvals` (trader, KYC) names one exact order: symbol, side, quantity, and a
  reason. It authorises nothing. `GET /api/trading/live-approvals/mine`, `POST .../{id}/cancel`.
* **Decide:** `GET/POST /api/superadmin/trading/live-order-approvals[/{id}[/approve|/reject]]`
  (`require_superadmin_2fa`). Approve also needs a TOTP code verified at that moment
  (`core.step_up._default_second_factor`), because the session claim survives refresh. The requester cannot approve
  their own request (directive 16 does not cover live trading); that is refused before the code is checked, so a
  request that cannot be approved never burns a code, and again inside the ledger write. Each decision is also written
  to the superadmin audit chain (best effort; the ledger is the record).
* **Spend:** `OrderRequest.approval_request_id` (32 hex). `_check_authority_ladder` calls
  `ai/authority/live_order_queue.py::spend_for_order`, which spends the request in the same `BEGIN IMMEDIATE` as it is
  judged by `check_order_approval_record`: wrong symbol, side, size, account or an expired approval refuses and still
  spends it, and the event records which. A token and a request together are refused without spending either. The
  proved-2FA check still runs first. The ticket (`frontend/src/lib/liveApprovals.ts`) attaches a matching approved
  request on non-paper orders; the trader panel is `LiveApprovalRequests` on `/trade`, the queue is
  `LiveOrderApprovalQueue` on the superadmin Trading Engine page.
* **Ledger:** `persistence/live_order_approval_store.py`, SQLite at `HOPEFX_LIVE_ORDER_APPROVAL_STORE` (default
  `data/live_order_approvals.sqlite3`; `/app/state/...` in the compose and k8s files), append-only events, state from
  the latest event, partial unique indexes so a request is decided once and spent once. Approvals last 15 minutes,
  undecided requests 1 hour; expiry is derived, not written.
* **Off by default:** `HOPEFX_LIVE_ORDER_APPROVALS=on` turns it on; anything else refuses every request, decision and
  spend. On, it still does not enable live trading: the kill switch, synthetic-data check and live deployment gates
  (Sharpe gate, model verification) run before the approval is looked at, and Gate M fails today.
* Evidence: `tests/unit/test_live_order_approval_queue.py`, 28 passed and 5 skipped here (the route and gate-order
  behaviour tests need FastAPI, not installed in this session). A static test checks that `kill_switch`,
  `trading_paused`, `synthetic_data_source` and `live_deployment_gates` run before `authority_ladder`. Mutations: removing
  either self-approval check, the fresh-2FA check, the single-spend check, the order match or the off switch each fails a
  test. The frontend was not built or tested here (no `node_modules`); the colour, size and emoji ratchets pass.
* Not done: SQLite is per host, so several API hosts need a shared volume (same limit as the intervention ledger); an
  idempotent retry of a live order that already spent its approval is refused, not replayed; the route-matrix lines were
  written by hand, not measured; engine orders still skip the check (open risk above).


## Standing limits for live orders, and a solo-owner approval behind its switch — 2026-12-13

Owner decisions on a call ("Close the gap", standing limits for the engine, "I'm the only owner"). Built on draft PR 448's
branch, off by default, not merged.

* **Engine live orders.** With `HOPEFX_LIVE_ORDER_APPROVALS=on`, a live order from any of eight engine paths must fit the
  standing limits in force for its strategy, or nothing is sent (`core/live_order_gate.py::engine_order_refusal`, called
  right before each broker call and after that path's kill-switch and risk checks): root engine direct path
  (`root_engine`), `SmartRouter` (the request's `strategy`, else `smart_router`; an unwind is not checked), signal engine,
  `TradeExecutor`, FIX router, OMS, `BrokerManager`, markets-execution. Limits (`ai/authority/engine_limits.py`, ledger
  `persistence/engine_limit_store.py`, `HOPEFX_ENGINE_LIMIT_STORE`): symbols, max order size, max gross open position
  per symbol (read from the venue's `get_positions`), max day's loss (the risk manager's `daily_pnl`), expiry at most
  7 days. No limits in force (the default), expired or revoked ones, an uncovered symbol, a cap exceeded or an
  unmeasured input refuses, logged CRITICAL and written to the decision ledger. A paper broker or the switch off is
  unchanged. A refusal reason starts `engine_limit:`, which the root engine treats as terminal.
* **Manual live orders** must also fit the limits under `manual` (`api/trading.py::_check_manual_standing_limits`, gate
  `standing_limits`, after the kill switch and the release gates, before the approval is spent).
* **Setting limits:** `/api/superadmin/trading/engine-limits` (list, propose, approve with a fresh TOTP, reject,
  withdraw, revoke), `require_superadmin_2fa`, audited. The proposer cannot approve their own limits.
* **Solo owner (ADR 0079, accepted by the owner 2026-12-13; switch still off):** the pinned owner account (`security/owner_account.py`) may approve
  its own live order or its own limits with a fresh TOTP, marked `self_approved`, only when
  `HOPEFX_SOLO_OWNER_APPROVALS=on` (`ai/authority/solo_owner.py`). The switch is re-read when a self-approved order is
  spent. Off (the default) keeps directive 16 exactly. This record and its acceptance were drafted as 0075 and 0076 and are now 0079 and 0080, because main already holds 0075 to 0078.
* **Measured limits of the build:** the FIX router (adapter reports no positions), the OMS and `BrokerManager` (no risk
  manager) cannot measure an input, so their live orders stay refused even with limits. Exposure is gross per symbol
  and the day's loss is account-wide, both conservative. No admin page for limits yet; no weekly self-approval review.
* Evidence: `tests/unit/test_engine_standing_limits.py` (45 passed, 1 skipped here without FastAPI; 15 of them failed
  against the call sites and queue before the change). No broker, venue or browser run; live trading stays off.
