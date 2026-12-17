# AGENTS.md — HOPEFX AI Trading

> **Owner directives (2026-10-23).** Read `docs/ai/OWNER_DIRECTIVES.md` before any AI or design work. AI Core is the one AI surface, and the AI Hub is retired. Design references are in `docs/ai/research/DESIGN_REFERENCES_2026-10-23.md`. Use them, do not substitute defaults.


Agent and AI-assistant guidance for this repository.

---

## Project Overview

HOPEFX is a Python/FastAPI + React/Vite AI trading platform for XAUUSD (gold).
The backend is a FastAPI application with ML inference, risk management, and
multi-broker execution. The frontend is a React/TypeScript SPA served by Vite.

**Current status:** Paper trading active. Live OANDA run is the next milestone.

### Joining work already in progress? Start with these three

```bash
python scripts/backlog_report.py     # what is left to build or fix, measured now
python scripts/gate_evidence.py      # which safety gates are proven able to fail
```

| I need to know | Where it is answered |
|---|---|
| What should I work on? | `python scripts/backlog_report.py`, then `docs/ai/MASTER_OUTSTANDING.md` §B |
| What is blocked on the owner? | `docs/ai/MASTER_OUTSTANDING.md` §A — four decisions, each costed both ways |
| What rules bind every change? | `docs/ai/specs/GROUP4_CONSTITUTION.md` — **T0**, twelve Articles, INV-01…21 |
| How is the specification organised? | `docs/ai/BACKLOG_GROUPS.md` — four groups, one-group rule |
| How do I recover the database? | `docs/runbooks/database-restore.md` |
| How are multi-symbol retrain candidates packaged, and why are they not active? | `scripts/ci/package_model_bundle.py` · `docs/runbooks/model-bundle-promotion.md` · MASTER_OUTSTANDING §A0 |
| Which skills apply, and when? | `CLAUDE.md` — 72 skills under `.claude/skills/` (excluding `_vendor`), with trigger conditions; full Q&A routing in `docs/ai/CLAUDE_ROUTING.md` |

**A document's numbers are a snapshot; a script's numbers are today's.** Where
they disagree the script is right — fix the document, do not work around it.

### The four rules that govern this repository

They are stated in full in `docs/ai/specs/GROUP2_platform_engineering_operations_governance.md`
§0, and they decide most arguments:

1. **A control that cannot fail is not a control.** Every gate ships with evidence
   it can return a negative result, produced by injecting the defect it exists to
   catch. Eight controls here have been found unable to fail; every one was found
   by breaking it, none by reading it.
2. **An unmeasured value is absent, never zero.** Report `unmeasured` and why —
   never render a missing measurement as `0`, which looks like success.
3. **Fail closed on anything that spends, trades or exposes.** If a control cannot
   determine that an action is safe, it refuses.
4. **Evidence that resolves is not evidence that runs.** A registry entry that
   points at real code says nothing about whether anything calls it.

### And a fifth, from the owner: documentation ships with every push

**Never push code without updating the documents it makes stale.** The failure
this guards against is not a missing file — it is a document that still looks
current while carrying a figure that stopped being true, which a reader then
acts on without checking.

`python scripts/doc_metrics.py --check` runs in pre-commit and blocks when a
living document states a figure that no longer matches its measuring script. It
covers arithmetic; the rest is yours:

| You changed | Update |
|---|---|
| What a gate, registry or ledger measures | Every document stating its figure — `doc_metrics.py --check` blocks on the verifiable ones |
| A file a contributor must be able to find | `CLAUDE.md` routing table and `ARCHITECTURE.md` entry points |
| A ranked gap you closed | Strike it through **with its evidence** in the Group 2/3 gap list, and update `docs/ai/MASTER_OUTSTANDING.md` |
| A safety control | `docs/GATE_EVIDENCE.toml` — see *Add a gate, guard, or any other safety control* below |

The commit message carries the reasoning; the documents carry the state. A
successor gets both or neither.

---

## Repository Layout

```
app.py                  FastAPI application factory (entry point)
hopefx_engine.py        Standalone trading engine entry point
run.py                  CLI runner (--mode paper | live | api | backtest)
start.sh / start.ps1    Local launchers: generate .env, seed users, start API (docs/LOCAL_DEVELOPMENT.md)
quickstart.py           BROKEN leftover generator (exits 1) — removal candidate, see DEPLOYMENT.md

api/                    FastAPI routers (REST + WebSocket + GraphQL)
core/                   Decision engine, startup factories
brain/                  Signal aggregation, nuclear supervisor, LLM agent
ml/                     Inference, training, RL agent, drift monitoring
risk/                   GARCH VaR, CVaR, Kelly sizing, kill switch
execution/              OMS, smart router, FIX adapter, TCA
data_layer/             Canonical market data pipeline (use this, not data/)
strategies/             Backtestable strategy classes (use this, not strategy/)
backtesting/            Canonical backtest engine (use this, not backtest/)
frontend/               React + TypeScript + Vite SPA

tests/                  All tests (unit/, integration/, e2e/, system/)
scripts/                Dev utilities (bootstrap_dev.py, etc.)
docs/                   Documentation (archive/ holds superseded docs)
```

### Canonical vs. Legacy Directories

| Domain | Use | Do NOT add code to |
|--------|-----|--------------------|
| Backtesting | `backtesting/` | `backtest/` (re-exports shim) |
| Strategies | `strategies/` | `strategy/` (live ML engine only) |
| Data pipeline | `data_layer/` for market-data *access* | *(nothing — `data/` is live; see CLAUDE.md)* |
| WebSocket | `api/ws_live.py` | `websocket/manager.py` (standalone server) |

---

## Development Environment

The devcontainer (`.devcontainer/devcontainer.json`) provides Python 3.12,
Node 20, and Redis.

**GitHub Codespaces — nothing to type.** `postStartCommand` runs
`.devcontainer/start-services.sh` on every start and resume: Redis, `.env` and
seed users, a frontend build if `static/assets` is missing, then the API. It
waits for the startup gate to open and prints the seed passwords. Port **8000**
auto-opens and is the whole application — the backend serves the built SPA, so
5173 matters only when you want Vite's hot reload while editing the frontend.
Ports stay **private** by default; the seeded superadmin account is why, and
changing that should be a decision made in the Ports panel, not a default.

**Gitpod** reads `.gitpod/automations.yaml` instead, and there the services are
started through its own CLI:

```bash
gitpod automations service start redis     # Redis on :6379
gitpod automations service start backend   # FastAPI on :8000
gitpod automations service start frontend  # Vite dev server on :5173
```

Those three lines used to sit here unqualified, under a heading about the
devcontainer. They are Gitpod-only: Codespaces reads neither the `gitpod` CLI
nor `automations.yaml`, so following them there produced `command not found`
after a Codespace had already built the entire environment and served nothing.

Either way, run it by hand any time — the script is idempotent:

```bash
bash .devcontainer/start-services.sh
```

Bootstrap (run once, idempotent):
```bash
python scripts/bootstrap_dev.py
```
This generates `.env` with random secrets and seeds three dev users:
- `superadmin@hopefx.io` / `admin@hopefx.io` / `trader@hopefx.io`

---

## Key Entry Points

| File | Purpose |
|------|---------|
| `app.py` | FastAPI factory, startup/shutdown lifecycle |
| `hopefx_engine.py` | NuclearStreamer → Brain → Risk → Broker pipeline |
| `data_layer/orchestrator.py` | All price data and ML features flow through here |
| `strategies/strategy_brain.py` | 5-phase signal pipeline |
| `core/decision/HOPEFXDecisionEngine.py` | Central 5-phase decision pipeline |
| `ml/inference_engine.py` | Live inference with stale/drift checks |
| `risk/manager.py` | Pre-trade gate, VaR, CVaR, Kelly, kill switch |
| `execution/oms.py` | Order Management System |
| `api/server.py` | FastAPI router aggregator |

---

## Coding Conventions

### Python
- **Formatter:** `black` (line length 100 for Python, 120 for ruff)
- **Linter:** `ruff` — run `ruff check .` before committing
- **Type checker:** `mypy` — strict on `risk/analytics`, `api/`, `ml/inference_engine`
- **Python version:** 3.12 — it is what `Dockerfile` runs (`python:3.12-slim`) and
  what the retrain workflows use, so committed `.pkl` artifacts are pickled on the
  same interpreter that loads them in production. CI tests 3.11 and 3.12. If you
  change the Dockerfile's Python, change the retrain workflows in the same commit.
- Use `from __future__ import annotations` in all new modules
- Async-first in `api/` — use `async def` for all route handlers
- Domain-specific numeric literals (RSI levels, ATR multipliers, confidence scores)
  do not need named constants — `PLR2004` is suppressed project-wide

### TypeScript / React (frontend/)
- Formatter: Prettier (configured via VSCode settings)
- Component files: PascalCase `.tsx`
- Hooks: `use` prefix, camelCase

### Imports
- Do not import directly from `data_layer/` internal sub-packages.
  Use the public surface: `data_layer.orchestrator`, `data_layer.tick_store`,
  `data_layer.feeds.*`

---

## Testing

```bash
# Run all tests
pytest

# Unit tests only (fast, no external deps)
pytest tests/unit/ -m "not slow"

# Integration tests (requires Redis)
pytest tests/integration/ -m "not e2e"

# Skip slow ML training tests
pytest -m "not slow and not e2e"

# With coverage
pytest --cov=. --cov-report=term-missing
```

Test markers: `unit`, `integration`, `e2e`, `slow`, `requires_redis`, `asyncio`

- `e2e` tests require live broker/network — always skipped in CI
- `slow` tests run real ML training — skipped in CI
- Per-test timeout: 120 s (covers XGBoost walk-forward on CI hardware)

---

## ML Models

| Model | File | Status |
|-------|------|--------|
| XGBoost stacking artifact | `ml/saved_models/advanced_oos.dc7454d8b0ca.pkl` (the registry's `xgb_horizon5_v3`; the earlier `advanced_oos.pkl` was retired 2026-11-14, see `ml/saved_models/README_RETIRED_ARTIFACTS.md`) | Quarantined; not promoted for serving |
| Nuclear PPO RL agent | `ml/rl_models/nuclear_decision_ppo.zip` | Powers nuclear supervisor |
| LSTM/Transformer/TCN | `research/pipeline/models_deep.py` | Architecture complete, not trained |
| PPO RL (live forex) | `ml/rl_agent.py` | Architecture complete, not trained |

Train a candidate model (this does not promote or enable it for serving):
```bash
# Smoke test (~30 s)
python ml/train_advanced.py --smoke

# Full candidate retrain (serving stays blocked unless separately approved)
python ml/train_advanced.py --years 50 --oos-years 4 --stacking
```

Model staleness and drift are enforced at inference time. `STALE_MODEL_BLOCK=true`
blocks inference when the model exceeds `MODEL_MAX_AGE_DAYS`, and it is the code
default.

**A model's age is when it was TRAINED, not when its file was written.** Until
2026-09-14 `_check_model_staleness()` read the artifact's filesystem mtime, so
`git checkout`, `docker build`, `cp -r` or a restored backup reset it — deploying
a stale model was how the staleness gate got cleared. Age now comes from a
timestamp bound to the artifact's **sha256** in `ml/saved_models/registry.json`
(`trained_at`, falling back to `registered_at` only when the authoritative entry
has no usable training time), so it is a property of the bytes. Non-authoritative
duplicate rows do not override the active entry. Provenance that is
absent, unusable, not matching the bytes or future-dated reports **stale** —
fail-closed, because "I cannot tell you how old this model is" is not
"this model is current". When you register a retrained artifact, record its
`sha256` and a `trained_at`, or the gate will correctly refuse it.
As measured on 2026-10-11, the committed model's authoritative `trained_at` is
2026-06-26 (about 107 days old) against the 30-day limit; inference remains
blocked. See MASTER_OUTSTANDING §A0, which records the owner decision. `DRIFT_BLOCK=true` blocks signals when feature drift is detected, and it is
**not** the code default — it defaults `false` and every deployment surface overrides
it. Whether that changes is an owner decision recorded in ADR 0019, which also measures
what the guard is comparing: `python scripts/drift_guard_report.py`.

---

## Environment Variables

| Variable | Default | Notes |
|----------|---------|-------|
| `APP_ENV` | `production` | Set `development` in devcontainer |
| `BROKER_TYPE` | `paper` | `paper` / `oanda` / `ibkr` / `mt5` |
| `STALE_MODEL_BLOCK` | `true` | Block inference on stale model. Age is read from sha256-bound provenance in `registry.json`, not the file's mtime — see above |
| `DRIFT_BLOCK` | **`false`** | Block signals on feature drift. This row said `true` until 2026-09-13; the CODE default is `false` (`ml/inference_engine.py:120`), and the `true` came from `.env.example`. Every deployment surface sets `true`, so a container or CI run that sets neither trades a drifted model while this table says otherwise — see ADR 0019 |
| `WS_AUTH_REQUIRED` | `true` | Require JWT on WebSocket |
| `REDIS_FORCE_TLS` | `false` | Auto-upgrade to `rediss://` |
| `ML_HOURLY_ENABLED` | `false` | Enable hourly online learning |

Full list: `.env.example`

---

## Security Rules

- **Never commit secrets.** `.env` and `WORDMAP.json` are gitignored
  (`WORDMAP.json.example` is the tracked template). `prop_firm_mode.json` is
  **not** gitignored — `.gitignore` commits it deliberately with placeholder
  credentials so CI has a config to load, and it ships `enabled: true` with the
  FTMO ruleset. Keep real credentials in environment variables, never in that
  tracked file. `detect-secrets` pre-commit hook enforces this.
- **Never log credentials.** The LLM agent (`brain/llm_agent.py`) runs in a
  subprocess sandbox — do not bypass this.
- **Redis TLS:** `REDIS_FORCE_TLS=true` in production. Dev uses plain Redis.
- **WebSocket auth:** `WS_AUTH_REQUIRED=true` — all WS connections require JWT.
- **Prop firm rules** are encoded in `prop_firm_mode.json` — do not hardcode
  drawdown limits in application code.

---

## CI / CD

23 GitHub Actions workflows run in `.github/workflows/` (updated from 19 on 2026-12-17; was 15 until 2026-09-13):

| Workflow | What it checks |
|----------|---------------|
| `ci.yml` | pre-commit, ruff, bandit, mypy, the full pytest suite (8 shards per Python) with the 70% coverage gate and per-package floors |
| `tests.yml` | Structural gates A to N (since 2026-12-14 it no longer runs a second copy of the suite) |
| `security-scan.yml` | pip-audit, bandit, detect-secrets |
| `codeql.yml` | CodeQL static analysis |
| `docker-smoke.yml` | Docker build + smoke test |
| `quarterly_retrain.yml` | Scheduled ML model retrain |

CI skips `e2e` and `slow` markers automatically (`-m "not slow and not e2e"`).

`tests.yml` runs the structural quality gates:

| Gate | Script | What it enforces |
|------|--------|-----------------|
| Gate A | `scripts/ci/gate_a_auth_coverage.py` | Every mutating route has auth |
| Gate B | `scripts/ci/gate_b_env_consistency.py` | `.env.example` matches code expectations |
| Gate C | `scripts/ci/gate_c_docker_compose.py` | Compose files are structurally valid |
| Gate D | `scripts/ci/gate_d_model_accuracy.py` | ML model meets minimum accuracy threshold |
| Gate E | `scripts/ci/gate_e_dead_files.py` | No dead/unreferenced files in guarded packages |
| Gate F | `scripts/ci/gate_f_doc_consistency.py` | Class/function names in docs exist in code |
| Gate G | `scripts/ci/gate_g_import_discipline.py` | No imports from legacy directories |
| Gate H | `scripts/ci/gate_h_wordmap_schema.py` | `WORDMAP.json.example` schema is valid |
| Gate I | `scripts/ci/gate_i_migration_chain.py` | Alembic chain is linear with one root and one head |
| Gate J | `scripts/ci/gate_j_circular_imports.py` | No module-level circular imports in guarded packages |
| Gate K | `scripts/ci/gate_k_requirements_consistency.py` | Lock file covers all direct deps; no CI version downgrades |
| Gate L | `scripts/ci/gate_l_safety_invariants.py` | Safety-critical env defaults stay safe (`BROKER_TYPE`, `FEATURE_LIVE_TRADING`, `DRIFT_BLOCK`, `STALE_MODEL_BLOCK`, `WS_AUTH_REQUIRED`, `REDIS_FORCE_TLS`) |
| Gate M | `scripts/ci/gate_m_ml_edge.py` | ML still beats the rule baseline on the leakage-safe OOS split, and (ADR 0075, accepted by 0077) beats always-up, always-down and the rule beyond noise and makes money after the measured 4.1 bps cost |

| Broken imports | `scripts/ci/gate_broken_imports.py` | No `from x import Y` where `Y` is undefined in `x` |

`scripts/ci/gate_broken_imports.py` carries a `KNOWN_BROKEN` baseline of imports that are
still broken on purpose or awaiting implementation (see S-41/S-42 in
`docs/HARDENING_BACKLOG.md`). Every entry needs a reason and a backlog
reference. Fixing an import means **deleting its entry in the same change** — a
stale entry fails the gate, so the list cannot quietly become an excuse list.

---

## Task Workflows

### Run the full stack locally

```bash
gitpod automations service start redis     # must be first
gitpod automations service start backend   # waits for Redis ready probe
gitpod automations service start frontend  # Vite dev server on :5173
```

Check service health:
```bash
curl -s http://localhost:8000/api/health | python -m json.tool
```

---

### Add a gate, guard, or any other safety control

**Rule 1 applies and it is enforced, not advisory.** `scripts/gate_evidence.py`
runs in pre-commit, discovers gates rather than reading a list, and blocks a new
one that arrives without evidence.

1. Write the control.
2. **Inject the defect it exists to catch** — against a copied tree, never the
   working files. Watch it refuse. If it does not, you have a control-shaped
   object, not a control.
3. Make that injection a test, and assert the injection actually applied. An
   injection that silently fails to apply leaves the gate passing, which is
   indistinguishable from a gate that cannot fail. That mistake has been made
   here twice.
4. Add a row to `docs/GATE_EVIDENCE.toml` naming the test and the defect
   injected. `python scripts/gate_evidence.py --generate` adds the row skeleton
   for a gate it can discover (`scripts/ci/gate_*.py`, or a hook entry running
   one of our scripts). A runtime guard — a function inside a module — is not
   discoverable, so write its row by hand; `--generate` copies it forward
   rather than dropping it. An `evidence` value is `path` or `path::nodeid`,
   and `;` separates several references.
5. Run `python scripts/gate_evidence.py --check`.

Worked examples: `tests/unit/test_gate_l_safety_injections.py` (seven trading
incidents), `tests/unit/test_check_secrets_injections.py` (a real bypass found
and closed), `tests/unit/test_database_restore.py` (six fail-closed refusals).

---

### Add a new API endpoint

1. **Create the router file** in `api/`. Copy the structure of a nearby file
   (e.g. `api/alerts.py`). Use `async def` for all handlers. Include the
   copyright header.

2. **Add plan-gating** if the endpoint is a paid feature:
   ```python
   from monetization.subscription import require_plan
   from fastapi import Depends


   @router.get("/my-endpoint")
   async def my_endpoint(user=Depends(require_plan("professional"))): ...
   ```
   Plan tiers: `free`, `starter`, `professional`, `enterprise`, `elite`.

3. **Mount the router** in `api/server.py`:
   ```python
   from api.my_module import router as my_router

   app.include_router(my_router, prefix="/api/my-module", tags=["my-module"])
   ```

4. **Add an integration test** in `tests/integration/`:
   ```python
   @pytest.mark.integration
   async def test_my_endpoint(client):
       response = await client.get("/api/my-module/my-endpoint")
       assert response.status_code == 200
   ```

5. **Verify:** `ruff check api/my_module.py` and `mypy api/my_module.py`.

---

### Add a new trading strategy

1. **Create the strategy file** in `strategies/` (not `strategy/`).
   Subclass `BaseStrategy` from `strategies/base.py`:
   ```python
   from strategies.base import BaseStrategy, Signal, SignalType


   class MyStrategy(BaseStrategy):
       def generate_signal(self, market_data: dict) -> Signal: ...
   ```

2. **Register with StrategyBrain** if the strategy should participate in
   consensus voting. In `strategies/strategy_brain.py`, add it to the
   `_load_strategies` method alongside the existing strategies.

3. **Add a backtest** in `backtesting/`. Run it to verify the strategy
   produces sensible results before wiring it into the live engine:
   ```bash
   python backtesting/run_backtest.py --strategy my_strategy --years 5
   ```

4. **Add a unit test** in `tests/unit/`:
   ```python
   @pytest.mark.unit
   def test_my_strategy_generates_signal():
       strategy = MyStrategy(config={})
       signal = strategy.generate_signal(mock_market_data)
       assert signal.signal_type in (SignalType.BUY, SignalType.SELL, SignalType.HOLD)
   ```

5. **Do not add code to `strategy/`** — that directory is the live ML engine
   and is not the place for new backtestable strategy classes.

---

### Add a new broker connector

1. **Create the connector file** in `brokers/`. Subclass `BaseBroker` from
   `brokers/base.py` and implement all abstract methods:
   ```python
   from brokers.base import BaseBroker, Order, Position


   class MyBroker(BaseBroker):
       async def connect(self) -> None: ...
       async def place_order(self, order: Order) -> str: ...
       async def get_positions(self) -> list[Position]: ...
       async def close_position(self, position_id: str) -> None: ...
   ```

2. **Register with BrokerFactory** in `brokers/factory.py`. Add a lazy-import
   block in `_ensure_registered()` following the existing pattern:
   ```python
   try:
       from brokers.my_broker import MyBroker

       cls._brokers["mybroker"] = MyBroker
   except Exception as exc:
       logger.debug("mybroker unavailable: %s", exc)
   ```

3. **Wire into the smart router** in `execution/smart_router.py` if the broker
   should be eligible for automatic routing decisions.

4. **Add an integration test** using a mock/paper mode:
   ```python
   @pytest.mark.integration
   async def test_my_broker_place_order():
       broker = MyBroker(config={"mode": "paper"})
       await broker.connect()
       order_id = await broker.place_order(mock_order)
       assert order_id is not None
   ```

5. **Document credentials** needed in `.env.example` with a comment block
   following the existing broker sections.

---

### Train or retrain the ML model

```bash
# Smoke test — verifies the pipeline runs end-to-end (~30 s)
python ml/train_advanced.py --smoke

# Full retrain with OOS evaluation (takes 10–60 min depending on hardware)
python ml/train_advanced.py --years 50 --oos-years 4 --stacking

# Isolated candidate bundle from the currently approved multi-instrument D1 exports
python scripts/retrain_model_bundle.py \
  --manifest data/approved_sources/manifest.json \
  --output-dir /tmp/hopefx-candidate-bundle \
  --years 6 --oos-years 2 --stacking

# Multi-symbol backtest to verify generalisation
python backtest/multi_symbol_backtest.py --years 10 --oos-frac 0.3
```

The bundle command requires exactly the eight D1 symbols currently approved in
`data/approved_sources/manifest.json`, verifies each source hash, OHLCV rows,
history span and freshness, then writes one candidate per symbol outside the
serving model directory. It does **not** register or promote candidates; the
existing trade-evidence and P&L reconciliation gates remain mandatory.

For the standalone `ml/train_advanced.py` flow:
- New model is saved to advanced_oos.pkl under ml/saved_models (the trainer's output name; that file is no longer committed — the retired copy is described in `ml/saved_models/README_RETIRED_ARTIFACTS.md` — so register a new output with a digest rather than leaving it beside the served `ml/saved_models/advanced_oos.dc7454d8b0ca.pkl`)
- Metadata is written to `ml/saved_models/advanced_oos_meta.json`
- **Update `ARCHITECTURE.md`** — ML Model Facts table — with the new OOS
  accuracy, AUC, Sharpe, N, and training date from the meta file.
- Restart the backend so the inference engine loads the new model:
  ```bash
  gitpod automations service stop backend
  gitpod automations service start backend
  ```

The source of truth for current model metrics is always
`ml/saved_models/advanced_oos_meta.json`, not README or ARCHITECTURE.md.

---

### Debug a failing CI workflow

1. **Find the failing step** in the GitHub Actions log. The workflow files are
   in `.github/workflows/`.

2. **Reproduce locally** using the same command the workflow runs:
   ```bash
   # ci.yml — lint
   ruff check .

   # ci.yml — type check
   mypy risk/analytics.py api/ ml/inference_engine.py

   # tests.yml — test suite
   pytest -m "not e2e and not slow" --tb=short

   # security-scan.yml — secrets
   pre-commit run detect-secrets --all-files
   ```

3. **Common failure causes:**
   - `ruff` failure: run `ruff check --fix .` to auto-fix, then review diffs
   - `mypy` failure on `api/` or `risk/`: these modules are strict — add type
     annotations rather than suppressing with `# type: ignore`
   - `pytest` import error: check that new modules have `__init__.py` and that
     optional dependencies are guarded with `try/except ImportError`
   - `detect-secrets`: a new high-entropy string was committed — either remove
     it or add a `.secrets.baseline` allowlist entry with justification

4. **Pre-commit hooks** can be run locally before pushing:
   ```bash
   pre-commit run --all-files
   ```

---

### Update the WORDMAP.json keyword scorer

`WORDMAP.json` is gitignored. To set it up locally:
```bash
cp WORDMAP.json.example WORDMAP.json
```

Edit `WORDMAP.json` to add or adjust severity weights (0.0–10.0). The scorer
merges your file with built-in defaults — you only need to include keys you
want to override. See `ARCHITECTURE.md` — WORDMAP.json section for details.

---

## Agent Skills

**71 skills are installed** in `.claude/skills/` — `ls` there shows 74 entries,
and the three that are not skills are `README.md`, `_vendor/` and `licenses/`.
Counting `ls` and calling it a drift has already cost one pass; the arithmetic is
written down here and `python scripts/verify_skill_claims.py` checks the number
against the directories on disk. CLAUDE.md carries the full
list grouped by when to reach for each; `.claude/skills/README.md` carries the
provenance, licences, and local patches. This section previously said "two
skills are installed", naming only the two below — that was wrong in the way
that matters: a skill nobody can see is a skill nobody loads, and the other 53
include every Python-craft, observability, threat-modelling, and incident skill
in the set.

**The owner's standing instruction (2026-09-06) is to use the relevant skills on
every task, always** — not when it seems worth it. Start with `flow-by-flow`.

These two are version-locked together at `2.0.1` and must both stay present —
the orchestrator cannot complete its UI/UX approval gate without its sibling:

| Skill | Use for |
|-------|---------|
| `flow-by-flow` | Any development task: features, bugs, refactors, audits, micro changes. Start here. |
| `flow-prototype` | Throwaway, read-only interactive model of a UI flow, required before any major UI/UX change reaches production code. |

Four of the 72 are **custom to this repository** — `hopefx-money-precision`,
`hopefx-invariants`, `hopefx-dead-controls`, `hopefx-fix-bridge`. Each encodes a
defect class already made here, and every mechanically checkable claim in them is
verified against the codebase by `scripts/verify_skill_claims.py`, which runs in
CI. Re-run it after any refactor that moves a cited line:

```bash
python scripts/verify_skill_claims.py
```

`flow-by-flow` reads `references/orchestration.md` on every task, then loads only
the route that applies (`foundation`, `audit`, `build`, `delivery`, `review`,
`verification`). Its conflict hierarchy defers to this file: user instruction >
repository constitution (`AGENTS.md`) > security and data rules > flow contracts >
backend and design references > individual flow notes > builder judgment.

Two skill rules bind especially hard in this repository, which moves money:

- Never weaken a risk gate, kill switch, or staleness/drift check to make a flow
  pass. That is a stop condition, not a judgment call.
- Live broker activation, real-money order placement, production deployment, and
  destructive actions on real trade data are stop conditions requiring explicit
  authority for that exact action and target.

---

## Architecture Reference

See `ARCHITECTURE.md` for the canonical module map, ML model facts, component
status, and key environment variable flags.

See `docs/architecture.md` for the full system architecture diagram.

### The governance layer above both

| Document | Tier | What it settles |
|---|---|---|
| `docs/ai/specs/GROUP4_CONSTITUTION.md` | **T0** | Twelve Articles and INV-01…21. Above the specifications, and above code on the Articles: where code violates one, the code is the defect |
| `docs/ai/specs/GROUP4_VOLUME_INDEX.md` | T1 | All 304 titles from both Group 4 sources, routed to the group that owns each |
| `docs/ai/specs/GROUP1_advanced_intelligence_architecture.txt` | T1 | Intelligence: cognition, memory, perception, evolution |
| `docs/ai/specs/GROUP2_platform_engineering_operations_governance.md` | T1 | Platform: 35 chapters, nine Parts, and the four rules |
| `docs/ai/specs/GROUP3_documentation_knowledge_architecture_governance.md` | T1 | Knowledge: 18 chapters — how documents are governed |
| `docs/REGISTRY.toml` | T2 | Which document is authoritative on which subject, and who owns it |

Relationship rule across all of them: where an item touches another group, the
owning group is **referenced, never copied**. That is the whole defence against
duplicate specifications that disagree.
