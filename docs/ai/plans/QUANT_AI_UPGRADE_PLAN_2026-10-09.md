# Quant AI upgrade: plan (2026-10-09)

Status: **plan, not built.** Phase 0 (authorised scan runner) is built. The rest needs the decisions in §4 before work starts, because several items change live trading or retrain models, and the repository's rules require an owner decision for those.

## 1. What exists today (checked, not assumed)

| Area | State | Where |
|------|-------|-------|
| Multi-model gateway | Built. Ordered chains per role (reasoning, fast, vision, embedding), fallback on failure, spend ceiling, guardrails, audit record. Supports Anthropic, OpenAI, Google, and a local Ollama model `OLLAMA_BASE_URL`). | `ai/gateway/`, `docs/AI_PROVIDER.md` |
| API keys | Read from environment variables only `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`). Keys are never stored in the repository. | `ai/gateway/adapters.py` |
| AI core pages | Assistant, strategy generator, generation console on AI Core, and security-analysis agent exist. | `frontend/`, `ai/assistant/` |
| Evaluation | An `evals` package exists. Its coverage of quant tasks is unknown and needs measuring. | `ai/evals/` |
| Quant research gates | Leakage-safe OOS split and the ML-beats-baseline gate (Gate M). Walk-forward training and drift checks exist. | `scripts/ci/gate_m_ml_edge.py`, `ml/` |
| Live model | The authoritative registry `trained_at` is 2026-06-26; age is about 107 days as of 2026-10-11, beyond the 30-day limit. It is feature set 1, while the live code builds feature set 2, so it is refused at scoring. | `ml/saved_models/`, `docs/ai/MASTER_OUTSTANDING.md` |
| Live feature gap | Live `_build_features` lacks `ret_1`. Fixing it changes the live feature builder, so it needs retrain approval (§5 item 4). | `docs/audit/REMAINING_WORK_2026-10-09.md` |
| Terminal | Frontend pages exist. No single research terminal that combines data, backtests, model cards, and AI chat was found. | `frontend/src/` |
| Security scans | Built (Phase 0, below). | `docs/SECURITY_SCANS.md` |
| **Recorded decision: no terminal** | `CLAUDE.md` (routing row for admin jobs) and `docs/ai/MASTER_OUTSTANDING.md` §A26 record "no terminal, by decision": superadmins run a fixed set of jobs with enumerated options. ADR 0022 keeps AI self-improvement to drafts a human applies. **A shell-style terminal supersedes a recorded decision, so it needs an ADR and your approval.** | `api/admin_jobs.py` |

Known gaps in earlier work (recorded in the register, not yet fixed): the repo-wide coverage gate fails (26 modules below 80%, 11 unmeasurable, budget ran out at `data/__init__.py`); the full pre-commit run is red for that reason; the dev-bootstrap test is slow (option (b) chosen, option (a) still open); 44 PR checks were red when PR #369 was merged; the safety findings in §5 of the register stay flagged.

## 2. Principles this plan follows

These come from `AGENTS.md` and `docs/ai/specs/GROUP4_CONSTITUTION.md`:

1. **Fail closed** on anything that trades, spends, or exposes. An AI component can recommend; a human approves anything that places an order or changes a live model.
2. **Unmeasured is absent, not zero.** Every metric reports `unmeasured` with a reason when it cannot be computed.
3. **Every safety control has injection evidence**: a test that removes the control from a copy and shows the refusal disappears.
4. **No secrets in the repository.** Model keys come from the environment.
5. **Research before live.** Strategies and models go through backtest, walk-forward, and paper trading before anyone considers live use.
6. **Documents ship with code.** Each phase updates the documents it changes.

## 3. Phases

### Phase 0 — Authorised scan runner (built)

Superadmin only, staging-only, read-only, two-person approval, kill switch, hash-chained audit log, findings tracker with fix guidance. See `docs/SECURITY_SCANS.md`.

### Phase 1 — Research terminal (read-only; needs an ADR; proposed)

**Not a shell.** A shell conflicts with the recorded decision in §1 (§A26). This proposal keeps that decision: the terminal shows records and answers questions, and it runs no arbitrary commands. Built on existing data and the gateway:

- data freshness and provenance per symbol and timeframe;
- backtest and walk-forward run history, with metrics and the leakage-check result for each run;
- model cards for each model artefact: trained-at, sha256, feature set, age against the limit, and the drift status;
- AI chat that answers from these records and can run **only read-only tools** (no order placement, no config change).

Done when: the terminal shows every number from a stored record, and any missing number reads `unmeasured`.

### Phase 2 — Quant research workbench (proposed)

- Experiment tracking: each run stores its config, data hash, code commit, and seed, so it can be reproduced.
- Evaluation: Sharpe and Sortino with confidence intervals, max drawdown, turnover, and transaction-cost sensitivity. Multiple-testing corrections (deflated Sharpe, probability of backtest overfitting) when many variants are tried.
- Leakage checks run automatically before any metric is reported.
- Pre-registration: the hypothesis and the evaluation window are written down before the run.

### Phase 3 — Multi-model research assistant (proposed)

- Extend the existing gateway chains with a `research` role. Free or local options come first (Ollama), then any provider key the owner supplies through environment variables.
- Evaluation harness in `ai/evals` for research tasks: citation accuracy, arithmetic correctness, refusal on unmeasured inputs. Models are routed by measured score, not by name.
- Spend ceiling per user and per day, and an audit record for every call.

### Phase 4 — Live-affecting changes (blocked on owner decisions)

Items that change live trading or the live model. None of these start without the approval named in §4:

- Retrain the production model on current data; fix the `ret_1` feature gap and register the artefact with its sha256 and trained-at date.
- Decide the stale-model policy (§A0 of the master outstanding list).
- Decide `DRIFT_BLOCK` default and the live-trading readiness gate.

### Phase 5 — Advanced research (proposed, paper only)

Regime models, reinforcement-learning agents, and multi-asset portfolio construction. Each must pass Phase 2 evaluation and paper trading before anyone considers it. Nothing here connects to a live broker.

## 4. Decisions needed from you

| # | Decision | Recommendation |
|---|----------|----------------|
| 0 | **Terminal scope.** The repo records "no terminal, by decision" (§A26). Options: (a) keep no terminal and build the read-only research page only; (b) supersede §A26 with an ADR for a read-only records terminal; (c) supersede it for a command shell. | **(b).** It gives you the terminal you asked for and keeps the no-arbitrary-commands rule. (c) is not recommended: a shell reachable by a compromised superadmin account is the highest-impact path in this system. |
| 1 | Approve Phase 1 (read-only terminal, under option 0) to start | Yes, once option 0 is decided. It changes no trading behaviour. |
| 2 | Keys for hosted models: which providers, supplied by env vars | Start with Ollama (free, local). Add hosted keys only when you choose them. |
| 3 | Stale-model policy: retrain now, or keep the 167-day model refused | Retrain on current data, with the `ret_1` fix, as a separate reviewed change. |
| 4 | Approve retraining and the live feature change `ret_1`) | Approve only after the backtest and Gate M pass on the new artefact. |
| 5 | Dev-bootstrap speed-up: option (a), lazy routers, a production change | Keep option (b) for now. Revisit when the startup change has its own test. |
| 6 | Coverage: changed-module gate only (current), or the full repo gate | Keep changed-module scope. Full repo needs a separate multi-session effort. |

Items 3 and 4 change what the live system trades on. They need your explicit approval.

## 5. What is not in this plan

- A shell or arbitrary command execution from the terminal (see option 0).
- AI self-improvement that applies its own changes. ADR 0022 keeps it to drafts, and changing that needs a new ADR.
- Autonomous trading or order placement by the AI, at any phase, without human approval.
- Offensive security features. The scan runner is defensive only.
- Any change to live trading logic or the live feature builder without the approval in §4.
- Any secret stored in the repository.
- Unbounded compute or unlimited data. Phases run within the existing environment; large training runs need a resource decision from you.

## 6. Open item: the attached "file check"

The `text.txt` file you attached did not reach the sandbox. A pasted copy was reviewed. It is conceptual offensive-security material with operational sections, so it is not used as a capability. A defensive subset (anomaly detection, ATT&CK-based detection, incident playbooks) can feed Phase 1 once you confirm.
