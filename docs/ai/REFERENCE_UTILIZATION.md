# Reference utilisation: what HOPEFX's AI actually uses, measured from code

**Date:** 2026-11-08 · **Branch:** `work-refs` (from `origin/claude/hopefx-60-domain-register` at `fdd4ace3`).
**Method:** every reference in `docs/ai/research/REFERENCE_REGISTER_91.md` (R-01…R-91),
`REFERENCE_REPOSITORIES_2026-10-18.md`, `PINNED_REFERENCE_GAP_MAP_2026-10-23.md`,
`AI_CORE_BOPS_PARITY_2026-10-23.md`, `CAPABILITY_REACHABILITY_2026-10-23.md`,
`QUANT_VALIDATION_RESEARCH_2026-10-09.md`, `MODELOPT_MACROCYCLES_SPEC_2026-10-18.md` and the vendored
skills under `.claude/skills/` (incl. `_vendor/modelopt-d7cbff34`) was checked against **code**
(`grep` + file read), not against the documents' own claims. Where a document and the code disagree,
the code is recorded.

## Findings the documents get wrong

1. **research/validation/ does not exist.** `QUANT_VALIDATION_RESEARCH_2026-10-09.md` §4 states that
   `research/validation/{sharpe,purged_cv,pbo}.py` were built with 49 passing tests. `git log --all -- research/validation`
   returns nothing and test_research_validation_sharpe.py (under tests/unit) is absent. The only DSR in the tree was
   an untested in-script helper (`scripts/research/a0_target_research.py:718`). No PBO and no purged k-fold existed.
   **Built in this change as `ml/validation/` (see below).**
2. **`scripts/ai_reference_audit.py` is network-dependent.** Run here it printed `blocked 78, reference-only 12,
   partial 1`; the committed register says `blocked 1, partial 6, reference-only 84`. Without GitHub API access
   a row degrades to `blocked`. Its JSON should say *unmeasured (no network)*, not `blocked`, so the two cannot
   be confused. Not changed here (the register is generated; regenerate with network access).
3. **`scripts/static_reference_audit.py` cannot run as checked in:** `--catalogue` is required and no catalogue
   file is in the repository; the 91 audit reference reports (audit/reference-NN.md) were generated from a file that is not here.
   Its "Repository evidence" lists every file containing a title word (e.g. `.coveragerc` for OpenHands): it is a
   word-hit inventory and must not be read as usage.
4. **Local research records: 0 of 91** exist (the 2026-10-17 research directory under docs/ai/research is absent), as the register says.
5. **OTel GenAI (R-64)** was marked "dependency declared" (`opentelemetry-api/sdk`) but no `gen_ai.*` attribute
   existed anywhere. **Built in this change** (see below).

## AI-relevant references: used where, gap, action

Relevance key: LLM · RL · ML · agents · loop (learning loop) · presence · perception · ops (AI observability).
"Pattern" means re-implemented natively; no upstream code is in the tree unless stated.

| Ref | Reference | Relevance | Used where (file:line) | Gap | Action |
|---|---|---|---|---|---|
| R-02/54 | LangGraph | agents | Adapter only: `ai/frameworks/langgraph_bridge.py:33` (`build_governed_graph`), package not installed | No production caller | None until an agent needs a graph runtime; keep behind `GovernedToolset` |
| R-55 | AutoGen | agents | `ai/frameworks/autogen_bridge.py:14` | Same | Same |
| R-56 | CrewAI | agents | `ai/frameworks/crewai_bridge.py:18` | Same | Same |
| R-01/57 | OpenHands | agents | Pattern: draft-only code improvement `api/admin_jobs.py` (ADR 0022) | No sandboxed patch execution, by decision | None (ADR 0022) |
| R-60 | SWE-agent | agents | Same pattern as above | Same | None |
| R-58/59 | Browser Use / BrowserGym | agents | Plan contract only: `ai/automation/plan.py:68` | No browser handler registered | Owner decision before any handler |
| R-61 | MCP spec | agents | `ai/tools/mcp_readonly.py:55` (`tools/list`, read-only), `POST /api/ai-core/mcp` | Read-only only, by decision | None |
| R-62 | Composio | agents | none | Connectors missing (BOPS row 8) | Owner vendor decision |
| R-04/63 | AgentOps | ops | none; agent audit is `ai/agent/loop.py` + `ai/gateway/audit.py` | No session replay | Covered in part by the GenAI spans below |
| R-64 | OTel GenAI semconv | ops/LLM | **New:** `ai/gateway/genai_semconv.py`, hooked at `ai/gateway/client.py` `_record_audit` | Agent/tool spans (`invoke_agent`, `execute_tool`) not emitted | WP-R4 |
| R-08/37 | OpenAI Realtime | LLM/presence | none | No realtime speech-to-speech | Out of scope (presence is in flight) |
| R-38 | ElevenLabs | presence | `api/voice.py:56,77` (TTS) | — | None |
| R-39 | Whisper | perception | `api/voice.py:93` (`whisper-1` STT via OpenAI) | Local Whisper not used | Optional, owner |
| R-40/41 | Piper / Coqui | presence | none | GPL/MPL; local TTS absent | Patterns only (Piper GPL) |
| R-31–35 | OpenVoice, Wav2Lip, MuseTalk, SadTalker, Rhubarb | presence | none | Lip sync absent | Presence in flight (`frontend/src/hub`) — not touched |
| R-07/22–28 | D-ID, Synthesia, HeyGen, Tavus, ACE, MetaHuman, Inworld | presence | none | Hosted avatars; several have no licence grant | Reference only |
| R-11/46/47 | Three.js / R3F | presence | `frontend/src/hub/LivePresence3D.tsx`, `pages/superadmin/ImproveRoom3D.tsx` | — | In flight |
| R-09/30 | LiveKit Agents | presence | none | No WebRTC voice agent | Reference only |
| R-21 | BOPS | agents | Patterns: `ai/council/session.py:108`, tool-bus tiers, `ai/telephony/agentphone.py:37` | FSL: patterns only | See `AI_CORE_BOPS_PARITY_2026-10-23.md` |
| R-17 | REA | agents | Evidence locators `ai/hub/capabilities.py` | No evidence chain on explanations | WP-R5 |
| — | Bailey & López de Prado DSR/PSR (2012, 2014) | ML/loop | **New:** `ml/validation/selection_bias.py`; old helper `scripts/research/a0_target_research.py:718` | Not yet read by `ml/loop/promotion.py` (in flight) | WP-R1 done; WP-R3 wires it |
| — | Bailey et al. CSCV / PBO (2017) | ML/loop | **New:** `ml/validation/selection_bias.py::probability_of_backtest_overfitting` | Same | Same |
| — | López de Prado purged k-fold + embargo (AFML ch. 7) | ML/loop | Walk-forward purge `ml/shared_learning.py:274`; split check `ml/leakage_safe_evaluation.py:167`; **new** k-fold `ml/validation/purged_cv.py` | Trainers do not use k-fold yet (`ml/trainers` in flight) | WP-R3 |
| — | Newey–West effective sample size | ML | **New:** `ml/validation/selection_bias.py::effective_sample_size` | — | Done |
| — | Trial log for DSR's N (QUANT §6.1) | ML/loop | **New:** `ml/validation/trials.py` over `ml/experiment_tracker.py` | Runs must record `n_obs/skew/kurtosis` | WP-R3 |
| — | Bradley–Terry reward model (RLHF reward half) | RL/LLM | `ml/label_efficiency/`, used by `ai/assistant/rerank.py` | No real feedback yet | None |
| R-19 | NautilusTrader | RL/ML | Patterns: event bus `ai/bus/` | Backtest/live not one code path | Owner decision |
| — | Freqtrade protections | trading | `execution/stoploss_guard.py:24` | LowProfitPairs absent | Not AI; owner |
| — | LEAN risk models | trading | `risk/currency_exposure.py:199` | — | Done (Build 4) |
| — | NVIDIA ModelOpt (vendored skills) | LLM | `.claude/skills/modelopt-*`, `_vendor/modelopt-d7cbff34` (Apache-2.0); `ml/compression/` int8 is native | No GPU host: not executable | Spec contracts (claim record, task envelope) not built — WP-R6 |
| — | ModelOpt spec "scientific claim record" | agents/LLM | none (`grep claim_record` = 0) | Absent | WP-R6 |
| R-12–15, 42–45, 49–53, 65–90 | UI/a11y/charting/media references | presence/UI | Not AI-model techniques | — | Out of scope for this audit |

## Ranked unused techniques, as work packages

Ranked by value to the AI (honesty of model/strategy promotion first, then observability of the LLM path).
None overlaps the in-flight areas: `ml/loop`, `ml/trainers`, `ai/perception`, `frontend/src/hub`,
assistant retrieval, scripts/local_ci.py (local CI runner, not merged yet).

| Rank | WP | Technique | Files | Tests | Acceptance | Status |
|---|---|---|---|---|---|---|
| 1 | **WP-R1** | PSR, DSR, expected max Sharpe, ESS correction, CSCV PBO, purged k-fold with embargo | `ml/validation/{selection_bias,purged_cv}.py` | `tests/unit/test_ml_selection_bias.py`, `test_ml_purged_cv.py` | Constant series and 1 trial → `Unmeasured`; noise PBO ≈ 0.5, real edge < 0.1; injected purge/embargo leaks raise | **Done** |
| 2 | **WP-R2** | DSR whose N is the ledger's trial count | `ml/validation/trials.py` | `tests/unit/test_ml_trial_dsr.py` | Other entrypoints not counted; more recorded trials deflate more; missing moments → `Unmeasured` | **Done** |
| 3 | **WP-R4** | OTel GenAI inference spans on every gateway call, no content | `ai/gateway/genai_semconv.py`, hook in `ai/gateway/client.py::_record_audit` | `tests/unit/test_gateway_genai_semconv.py` | Semconv names/well-known providers; no prompt text in any attribute; removing the hook fails a test; broken tracer never fails a call | **Done** (inference spans) |
| 4 | WP-R3 | Promotion evidence: require DSR ≥ threshold and PBO ≤ threshold before `promotion_eligible` | `ml/loop/promotion.py` (in flight — hand to that owner), trainers record `n_obs/skew/kurtosis` | Injected overfit challenger refused | Owner sets thresholds before measuring | Blocked on in-flight owner + owner thresholds |
| 5 | WP-R4b | `invoke_agent` / `execute_tool` spans from `ai/agent/loop.py` and `ToolBus.invoke` | `ai/agent/loop.py`, `ai/tools/bus.py` | Span per tool call, denied tools carry `error.type` | Same no-content rule | Open |
| 6 | WP-R5 | Evidence-cited explanations (REA pattern) | `ai/assistant/` explanations cite capability evidence rows | Uncited claim rejected | — | Open (touches assistant; coordinate) |
| 7 | WP-R6 | ModelOpt spec claim record + task envelope schemas | `schemas/ai/claim_record.json`, validator | Required fields enforced | — | Open, low |
| 8 | WP-R7 | Fix `ai_reference_audit.py` to report "unmeasured (no network)" instead of `blocked`; commit the static-audit catalogue | `scripts/ai_reference_audit.py`, `scripts/static_reference_audit.py` | Offline run yields no `blocked` rows | — | Open |

## What was built here, and its limits

* `ml/validation/` — stdlib only (runs where scipy is absent). Sharpe is per period. DSR from summary moments
  is approximate when only moments were recorded. PBO assumes the configuration set is complete and blocks are
  roughly independent. Not imported by any live path; registers and promotes nothing.
* `ai/gateway/genai_semconv.py` — attribute names from `open-telemetry/semantic-conventions-genai`
  (Apache-2.0, read at `e6658f14`); no code copied. With no OpenTelemetry provider configured, the API's no-op
  tracer is used and nothing is exported. Spans are created after the call from its measured latency.
* Verified with `python3 -m pytest -q -p no:cacheprovider --noconftest -o addopts=""` on Python 3.13 (36 passed).
  `/home/claude/.venvs/hopefx312` has no `pytest`, so 3.12 was not run.

## Licences recorded

OTel GenAI semconv: Apache-2.0 (LICENSE read). Papers: cited, methods only. No upstream code vendored by this change.
