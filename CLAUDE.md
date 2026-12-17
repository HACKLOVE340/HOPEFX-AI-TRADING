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

The full Q&A routing table lives in
**[`docs/ai/CLAUDE_ROUTING.md`](docs/ai/CLAUDE_ROUTING.md)** (the single
authoritative copy; search it before grepping the tree, and add new
contributor-facing files there). High-frequency starting points:

| Topic | Start here |
|---|---|
| Post-2026-12-04 handover & current truth | `docs/ai/HANDOVER_2026-12-04.md` |
| Ranked findings & what to fix next | `docs/audit/CORRECTION_REGISTER.md` (`python scripts/correction_register.py`) |
| Outstanding work & owner-only decisions (§A) | `docs/ai/MASTER_OUTSTANDING.md` |
| Frontend & AI-presence handover | `docs/audit/FRONTEND_HANDOVER.md` |
| Programme sequence & effort | `docs/ai/PROGRAMME_PLAN.md` |
| Local CI, hosted sharding & ruff debt | `docs/LOCAL_CI.md` · `docs/RUFF_DEBT.json` |
| Safety gates & route auth matrix | `docs/GATE_EVIDENCE.toml` · `docs/ROUTE_AUTH_MATRIX.json` |
| Document registry & ADRs | `docs/REGISTRY.toml` · `docs/decisions/` |
| Full Q&A routing table | [`docs/ai/CLAUDE_ROUTING.md`](docs/ai/CLAUDE_ROUTING.md) |
| Dated change notes (2026-10-05 to 2026-12-13) | [`docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md`](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md) |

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
   (`docs/ai/CLAUDE_ROUTING.md`) and in `ARCHITECTURE.md`.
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
   you touch; the repository as a whole is NOT yet clean — on 2026-12-04 ruff
   0.16.0 reported 364 findings across 102 files. That debt is recorded in
   `docs/RUFF_DEBT.json` and held by `scripts/ruff_ratchet.py` (pre-commit hook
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

---

## Dated change notes (archived)

Historical change and session notes are kept out of `CLAUDE.md` so this file
stays concise. Append new dated notes to a dated file under `docs/ai/handover/`
(registered in `docs/REGISTRY.toml`) rather than at the bottom of this file.

The 43 notes from **2026-10-05 to 2026-12-13** were moved verbatim to
**[`docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md`](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md)**:

- [Broker-free personal paper lifecycle — 2026-10-05](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#broker-free-personal-paper-lifecycle--2026-10-05)
- [AI execution score boundary — 2026-10-05](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#ai-execution-score-boundary--2026-10-05)
- [Memory governance repair — 2026-10-05](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#memory-governance-repair--2026-10-05)
- [Order cancellation requires broker confirmation — 2026-11-11](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#order-cancellation-requires-broker-confirmation--2026-11-11)
- [Broker-adopted positions use BUY/SELL and are never invented — 2026-11-11](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#broker-adopted-positions-use-buysell-and-are-never-invented--2026-11-11)
- [An ambiguous broker outcome keeps the Idempotency-Key reserved — 2026-11-11](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#an-ambiguous-broker-outcome-keeps-the-idempotency-key-reserved--2026-11-11)
- [Modify, partial close, close and close-all require broker confirmation — 2026-11-11](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#modify-partial-close-close-and-close-all-require-broker-confirmation--2026-11-11)
- [Hedge, engine and router outcomes require broker confirmation — 2026-11-11](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#hedge-engine-and-router-outcomes-require-broker-confirmation--2026-11-11)
- [SmartRouter runs a large order as an algo only when fully wired — 2026-11-25](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#smartrouter-runs-a-large-order-as-an-algo-only-when-fully-wired--2026-11-25)
- [The FIX adapter refuses synthetic fills outside development — 2026-11-12](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#the-fix-adapter-refuses-synthetic-fills-outside-development--2026-11-12)
- [Owner rule changes — 2026-11-12](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#owner-rule-changes--2026-11-12)
- [Verified-defect repairs (journal, scan approvals, tool bus, vision copy) — 2026-11-12](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#verified-defect-repairs-journal-scan-approvals-tool-bus-vision-copy--2026-11-12)
- [The trading service's order router refuses without a gate and obeys the kill switch — at default config it routes nothing — 2026-11-22](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#the-trading-services-order-router-refuses-without-a-gate-and-obeys-the-kill-switch--at-default-config-it-routes-nothing--2026-11-22)
- [GraphQL placeOrder takes an idempotency key; the hedge route checks KYC and the order rate limit — 2026-11-24](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#graphql-placeorder-takes-an-idempotency-key-the-hedge-route-checks-kyc-and-the-order-rate-limit--2026-11-24)
- [A reversing fill is a close plus an open — 2026-11-24](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#a-reversing-fill-is-a-close-plus-an-open--2026-11-24)
- [Invalid equity halts the RiskManager; an unmeasured pre-trade check refuses — 2026-11-29](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#invalid-equity-halts-the-riskmanager-an-unmeasured-pre-trade-check-refuses--2026-11-29)
- [The live-order gates follow the broker the account resolves to, not env vars — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#the-live-order-gates-follow-the-broker-the-account-resolves-to-not-env-vars--2026-12-06)
- [Lifting a risk halt through `/authority/execute` needs the operator-held token — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#lifting-a-risk-halt-through-authorityexecute-needs-the-operator-held-token--2026-12-06)
- [A live order needs a PROVED second factor, not an enrolled one — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#a-live-order-needs-a-proved-second-factor-not-an-enrolled-one--2026-12-06)
- [The market-data WebSocket needs a token like the REST routes beside it — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#the-market-data-websocket-needs-a-token-like-the-rest-routes-beside-it--2026-12-06)
- [Live tick bars are epoch seconds, so `/api/trading/ohlcv` no longer answers 500 — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#live-tick-bars-are-epoch-seconds-so-apitradingohlcv-no-longer-answers-500--2026-12-06)
- [Code-analyzer findings driven to zero; credential revocation fails closed — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#code-analyzer-findings-driven-to-zero-credential-revocation-fails-closed--2026-12-06)
- [MTF volatility-regime features no longer read future bars — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#mtf-volatility-regime-features-no-longer-read-future-bars--2026-12-06)
- [Gold research 2026-12-06: no direction edge; volatility sizing stays off](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#gold-research-2026-12-06-no-direction-edge-volatility-sizing-stays-off)
- [Hosted CI ran for the first time on this branch; what it found — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#hosted-ci-ran-for-the-first-time-on-this-branch-what-it-found--2026-12-06)
- [Codex findings: synthetic provenance and unproven opposite fills — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#codex-findings-synthetic-provenance-and-unproven-opposite-fills--2026-12-06)
- [A missing revocation module no longer accepts the token; the training-window pin no longer depends on the CPU — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#a-missing-revocation-module-no-longer-accepts-the-token-the-training-window-pin-no-longer-depends-on-the-cpu--2026-12-06)
- [Volatility-targeted sizing is T10's recipe, and stays OFF — 2026-12-06](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#volatility-targeted-sizing-is-t10s-recipe-and-stays-off--2026-12-06)
- [Second hosted run: thirteen failures, and hosted CI stopped again — 2026-12-07](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#second-hosted-run-thirteen-failures-and-hosted-ci-stopped-again--2026-12-07)
- [The correction register measures in parallel, hermetically, and writes stable evidence — 2026-12-07](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#the-correction-register-measures-in-parallel-hermetically-and-writes-stable-evidence--2026-12-07)
- [Lineage rows can pin a git revision; the quarantined record passes `check` again — 2026-12-07](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#lineage-rows-can-pin-a-git-revision-the-quarantined-record-passes-check-again--2026-12-07)
- [Lint edits and coverage tests for five modules; `finance/__init__.py` held back — 2026-12-07](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#lint-edits-and-coverage-tests-for-five-modules-finance__init__py-held-back--2026-12-07)
- [No geopolitical data is no geopolitical signal — 2026-12-07](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#no-geopolitical-data-is-no-geopolitical-signal--2026-12-07)
- [Portfolio volatility target that can only reduce paper size — 2026-12-13](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#portfolio-volatility-target-that-can-only-reduce-paper-size--2026-12-13)
- [Rows are tagged real or synthetic; training and Gate M drop the synthetic ones by default — 2026-12-13](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#rows-are-tagged-real-or-synthetic-training-and-gate-m-drop-the-synthetic-ones-by-default--2026-12-13)
- [Macro data reaches a bar only once it was public — 2026-12-12](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#macro-data-reaches-a-bar-only-once-it-was-public--2026-12-12)
- [Vol-targeted trend study: no development evidence — 2026-12-12](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#vol-targeted-trend-study-no-development-evidence--2026-12-12)
- [Data-layer features fill one row, and nothing live is zero-filled — 2026-12-12](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#data-layer-features-fill-one-row-and-nothing-live-is-zero-filled--2026-12-12)
- [Unmeasured inputs are refused or left missing, not zero-filled — 2026-12-13](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#unmeasured-inputs-are-refused-or-left-missing-not-zero-filled--2026-12-13)
- [Paper TEST SIGNAL: a labelled moving-average cross drives the paper lifecycle — 2026-12-13](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#paper-test-signal-a-labelled-moving-average-cross-drives-the-paper-lifecycle--2026-12-13)
- [A live order needs a second person's single-use approval for that exact order — 2026-12-13](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#a-live-order-needs-a-second-persons-single-use-approval-for-that-exact-order--2026-12-13)
- [Live-order approval queue: a trader asks, a second person approves, the order spends it once — 2026-12-13](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#live-order-approval-queue-a-trader-asks-a-second-person-approves-the-order-spends-it-once--2026-12-13)
- [Standing limits for live orders, and a solo-owner approval behind its switch — 2026-12-13](docs/ai/handover/CLAUDE_LOG_2026-10-05_to_2026-12-13.md#standing-limits-for-live-orders-and-a-solo-owner-approval-behind-its-switch--2026-12-13)
