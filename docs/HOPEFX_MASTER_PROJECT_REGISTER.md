# HOPEFX Master Project Register

**Document status:** Canonical project register — the single source of truth
for all project workstreams, findings, invariants, and completion status.

**Repository:** `HACKLOVE340/HOPEFX-AI-TRADING`
**Branch:** `claude/brave-hamilton-f9ih9s`
**Last updated:** 2026-11-24
**Code review baseline:** `eef49ca4d5bc083e698ca2d20fd23a6ee15c4df7` (2026-11-24 source-path review; see §12)

---

## 1. Purpose

This register consolidates the previously split registers
(`docs/MASTER_INVARIANT_TRIAGE.md`, `docs/CONSTITUTION_COVERAGE.md`,
`audit/AI_PLATFORM_DISCOVERY_AND_GAP_REGISTER.md`) into a single
canonical document. It is the authoritative reference for:

- Workstream completion status
- Architectural findings and their resolution
- Financial invariants (A–F) and their enforcement status
- AI platform capabilities and integration evidence
- Frontend and infrastructure status
- Live trading gate status

All prior documents remain as historical references. This register
supersedes them for current status.

---

## 2. Workstream Completion Status

| # | Workstream | Status | Notes |
|---|---|---|---|
| 1 | Repository instructions and owner directives | ✅ Done | Branch active, all work on `arena/baccd4c0` |
| 2 | Repository, branch, HEAD, working-tree state | ✅ Done | Clean working tree |
| 3 | Canonical master register | ✅ Done | This document — consolidates three prior registers |
| 4 | Branches, PRs, latest Arena commits | ✅ Done | Continuous commits on active branch |
| 5 | Frontend inventory | ⚠️ Partial | Two frontends (`frontend/`, `dashboard/`); UNI-001 unification pending |
| 6 | Backend module, API, business workflow inventory | ✅ Done | 18 domains, 1,139+ API routes |
| 7 | Database models, migrations, financial tables | ✅ Done | 7 new finance tables (ledger, reconciliation, position events, risk decisions, outbox, lifecycle) |
| 8 | Workers, scheduled tasks, events, message queues | ✅ Done | Outbox publisher with cross-worker claim safety |
| 9 | Broker, market-data, external provider adapters | ✅ Done | 25+ adapters (OANDA, IBKR, Binance, Bybit, Alpaca, CCXT, MT5, FIX, CME) |
| 10 | AI Core, agent registry, tool bus, memory, models | ✅ Done | 56 AI subsystems, 15 departments, 323 ToolBus actions |
| 11 | Infrastructure, deployment, observability, recovery | ⚠️ Partial | Superadmin modules present; DR verification pending |
| 12 | Duplicate, disconnected, incomplete, conflicting implementations | ✅ Done | 12 findings recorded and addressed |
| 13 | Complete domain dependency graph | ✅ Done | See Mission 001 audit §13 |
| 14 | System-wide integration and failure matrix | ✅ Done | See Mission 001 audit §14 |
| 15 | Findings recorded in canonical register | ✅ Done | This document |

---

## 3. Financial Invariants (A–F)

| Invariant | Description | Status | Enforcement Location |
|---|---|---|---|
| **A** | Double-entry: debits = credits | ✅ Enforced | `finance/ledger.py` — per-currency balancing |
| **B** | Decimal precision (never float for money) | ✅ Enforced | `Decimal` throughout `finance/`; `Numeric(20,8)` in DB |
| **C** | Immutable history: append-only reversals | ✅ Enforced | `finance/ledger.py` — `reverse_transaction()` with atomic guard |
| **D** | Position explainability by recorded events | ✅ Enforced | `finance/position_events.py` — full-history verification |
| **E** | Reconciliation: broker vs. internal comparison | ✅ Enforced | `finance/reconciliation.py` — tolerance-based |
| **F** | Idempotency: no duplicate processing | ✅ Enforced | `finance/ledger.py` — mandatory idempotency_key |

---

## 4. Architectural Findings — Resolution Status

| Finding | Description | Status | Resolution |
|---|---|---|---|
| UNI-001 | Two frontends not unified | ✅ Resolved | `frontend/` is the single unified shell. Dashboard's 2 unique pages (Positioning, ReliabilityDashboard) migrated with supporting components. Routes registered in `App.tsx`. See `docs/FRONTEND_UNIFICATION.md` |
| UNI-002 | Missing ledger transaction model | ✅ Resolved | `LedgerTransaction`, `LedgerEntry` models + `LedgerService` |
| UNI-003 | Missing reconciliation | ✅ Resolved | `ReconciliationService` with tolerance-based diff |
| UNI-004 | Missing position event model | ✅ Resolved | `PositionEvent` model + `PositionEventService` |
| UNI-005 | Missing transactional outbox | ✅ Resolved | `OutboxPublisher` with cross-worker claim safety + DLQ |
| UNI-006 | Missing strategy lifecycle | ✅ Resolved | `LifecycleManager` with persistent state |
| UNI-007 | Missing model lifecycle | ✅ Resolved | Same `LifecycleManager` — model transitions |
| UNI-008 | Missing agent lifecycle | ✅ Resolved | Same `LifecycleManager` — agent transitions |
| UNI-009 | Missing risk decision tracking | ✅ Resolved | `RiskDecisionService` with TTL |
| UNI-010 | Missing position event tracking | ✅ Resolved | `PositionEventService` with full-history verification |
| UNI-011 | Missing risk enforcement | ✅ Resolved | `RiskEnforcementService` — fail-closed |
| UNI-012 | Missing design system | ✅ Resolved | `frontend/design-system/tokens.ts` — Obsidian-&-Gold palette |
| — | Distributed approval storage | ✅ Resolved | ConfigStore-backed dual-path in `api/nucleus.py` |
| — | AI pipeline integration evidence | ✅ Resolved | 14 integration tests in `test_ai_pipeline_integration.py` |
| — | Ledger currency-safe balancing | ✅ Resolved | Per-currency debit/credit validation |
| — | Outbox cross-worker claims | ✅ Resolved | `FOR UPDATE SKIP LOCKED` + stale claim reclaim |
| — | Position event full-history verification | ✅ Resolved | Unbounded query in `verify_position_consistency()` |
| — | Lifecycle state persistence | ✅ Resolved | `LifecycleState` model + authoritative state validation |
| — | Frontend design-system alignment | ✅ Resolved | Obsidian-&-Gold token palette applied |

---

## 5. AI Platform Integration Status

| Capability | Status | Evidence |
|---|---|---|
| Planner → Dispatcher → Agent → Evidence → Verification → Synthesis | ✅ Verified | 14 integration tests covering full pipeline |
| ToolBus permission enforcement | ✅ Verified | Tests: unregistered tool refused, approved tool allowed |
| Evidence verification with contradiction detection | ✅ Verified | Tests: contradiction blocks verification |
| Restart recovery | ✅ Verified | Tests: pipeline state survives restart |
| Failure handling | ✅ Verified | Tests: dispatcher failure, verifier failure |
| 56 AI subsystems | ✅ Present | All 16 proposed AI Core subsystems implemented |
| 15 AI departments | ✅ Present | Registered with ToolBus (323 actions) |

---

## 6. Financial Foundation Status

| Component | Status | Notes |
|---|---|---|
| Double-entry ledger | ✅ Complete | Per-currency balancing, mandatory idempotency, atomic reversals |
| Reconciliation | ✅ Complete | Broker snapshots, tolerance-based diff, discrepancy resolution |
| Position events | ✅ Complete | Full-history verification (no display cap) |
| Risk decisions | ✅ Complete | TTL-based expiry, approval/rejection tracking |
| Risk enforcement | ✅ Complete | Fail-closed when no gatekeeper configured |
| Transactional outbox | ✅ Complete | Cross-worker claims, retry, DLQ, stale reclaim |
| Lifecycle state machines | ✅ Complete | Strategy/model/agent with authoritative persistence |
| Alembic migration | ✅ Complete | All 7 finance tables + lifecycle_states |

**Live trading gate:** **NO-GO** — Stage 1 (financial foundation) is
substantially complete but release gates require production-environment
verification, disaster recovery testing, and SLO definitions (Stage 6).

---

## 7. Frontend Status

| Component | Status | Notes |
|---|---|---|
| Design system tokens | ✅ Complete | Obsidian-&-Gold palette, WCAG ≥4.5:1 |
| `frontend/` React app | ✅ Unified shell | 92 pages (90 + 2 migrated from dashboard), SuperAdmin dashboard, all workspaces |
| `dashboard/` React app | ⚠️ Historical | Retained for reference; not canonical. All unique pages migrated to frontend |
| Design-system alignment | ✅ Complete | Tokens aligned with Obsidian-&-Gold doctrine |
| Frontend unification (UNI-001) | ✅ Complete | Single application shell. See `docs/FRONTEND_UNIFICATION.md` |

---

## 8. Invariant Registry Summary

From the 501-item Master Invariant Registry:

- ✅ **~300 Covered** — predicates exist in `invariants/` or platform
- 🔨 **~95 Build** — codeable, in backlog
- 🚫 **~55 Drop** — not applicable (US-equities/multi-asset institution controls)
- 👤 **~50 Process** — organizational/infra, not code assertions

The full item-by-item triage remains in `docs/MASTER_INVARIANT_TRIAGE.md`.

---

## 9. Acceptance Sequence — 8-Item Verification (2026-11-14)

The 8-item acceptance sequence was executed sequentially on branch
`arena/baccd4c0-hopefx-ai-trading`. Each item was implemented, tested,
committed, and pushed before moving to the next. No merge to production
has been performed; live trading remains disabled.

| # | Item | Commit | Tests | Status |
|---|---|---|---|---|
| 1 | Action dispatcher and emergency-stop | `4891bc83d` | 12 | ✅ Pass |
| 2 | Distributed approval and credential persistence | `4891bc83d` | 13 | ✅ Pass |
| 3 | Ledger correctness and outbox delivery | `06c4b368f` | 13 | ✅ Pass |
| 4 | Fail-closed risk enforcement on every order route | `1e8303307` | 18 | ✅ Pass |
| 5 | Agent scaler recovery and cross-worker budget limits | `022d4c8a5` | 25 | ✅ Pass |
| 6 | Frontend build and route acceptance | `67bfb1cee` | 117 | ✅ Pass |
| 7 | Real database backup-and-restore testing | `67e331905` | 14 | ✅ Pass |
| 8 | Release-gate evidence and register reconciliation | This commit | — | ✅ Done |

**Total acceptance tests:** 212 passed.

Key architectural additions:
- `risk/enforcement.py` — shared fail-closed pre-trade gate module
  wired into gateway, advanced orders, and (existing) REST/GraphQL routes
- `finance/ledger.py` — atomic outbox event write within each
  transaction (ledger_transaction_posted)
- `ai/instances/scaler.py` — fixed budget persistence field name and
  recovery constructor defaults

See `docs/completion/RELEASE_GATE_EVIDENCE.md` for the full evidence
record.

---

## 10. Master Unified Engineering Completion Mission (2026-11-14)

The 8-item acceptance sequence is complete. A master unified mission
was issued: continuous discovery, root-cause repair, integration,
verification, and register reconciliation until all acceptance gates
pass or a genuine blocker halts progress.

### 10.1 Defect Register — Master Mission

| ID | Finding | Severity | Affected System | Root Cause | Resolution | Commit | Status |
|---|---|---|---|---|---|---|---|
| MM-001 | `execute_intervention` in `api/superadmin/trading_interventions.py` bypassed kill-switch and trading-pause gates | **P0** | Trading safety | No `enforce_pre_trade_gates()` call before execution phase | Added gate call after approval consumption, before execution. Fail-closed on halt. | `007563f` | ✅ Verified |
| MM-002 | `LedgerService` fully implemented but zero application callers — trades executed without reaching authoritative ledger | **P0** | Financial integrity | `trade_executor.py` never posted to ledger | Added `_post_trade_to_ledger()` wired into open/close paths. Balanced double-entry, Decimal via `str()`, idempotency keys. Best-effort (failure logged, trade not failed). 9 regression tests. | `c89066e` | ✅ Verified |
| MM-003 | `PositionEventService` fully implemented but zero application callers — Invariant D unenforced in execution | **P1** | Financial integrity | `trade_executor.py` never recorded position events | Added `_record_position_event()` wired into open/close paths. Best-effort. 3 regression tests. | `cba01d3` | ✅ Verified |
| MM-004 | `_init_integrations()` in `api/safe_agent_platform.py` crashed module import when config store unavailable | **P1** | Frontend/API | Module-level write to config store with no try/except | Wrapped seeding in try/except — defer on failure, lazy-seed on first read. Resolves 4 collection errors. | `fcab77e` | ✅ Verified |
| MM-005 | `ReconciliationService` fully implemented but zero callers — broker/internal reconciliation never ran automatically | **P0** | Financial integrity | No startup factory or schedule wiring | Added `run_forever()` loop, `init_reconciliation()` factory, and `financial_reconciliation` schedule entry. 6 regression tests. | `138731d` | ✅ Verified |
| MM-006 | 172 pytest collection errors from missing `httpx`/`aiohttp` packages | **P1** | Test infrastructure | Optional test dependencies not installed | Installed `httpx` and `aiohttp`. Reduced to 0 collection errors. | Environment | ✅ Verified |
| MM-007 | R-15: No Web Vitals collection pipeline — frontend had generic telemetry but no browser metric collector, reporting endpoint, or aggregation | **P1** | Frontend/Observability | No `web-vitals` library, no collector, no backend endpoint | Implemented full pipeline: backend endpoint (`api/web_vitals.py`), frontend collector (`useWebVitals.ts`, `WebVitalsCollector.tsx`), router registration, `web-vitals@^4.2.0` dependency. 11 regression tests. `tsc --noEmit` clean. | `38fe74d` | ✅ Verified |
| MM-008 | R-14: Accessibility router application registration uncertainty | **P1** | Frontend/API | Dossier could not conclusively establish router mounting | VERIFIED RESOLVED: `settings_new_router` imported in `core/router_registry.py:278`, registered in router list at line 357. Accessibility endpoints (`GET/POST /api/settings/accessibility`) live in `api/settings_new_endpoints.py` and are served. | Verification | ✅ Verified |

### 10.2 Discovery Sweep — Areas Verified Sound

| Area | Check | Result |
|---|---|---|
| SSRF protection | `_resolve_and_validate_webhook_url` DNS resolution, IP pinning, private-IP rejection | ✅ Solid — DNS rebinding prevention |
| API route authentication | All `@router.post/put/delete` routes checked for auth | ✅ Solid — all use `Depends(...)` or `_require_admin()`. Stripe webhook HMAC-verified. |
| Distributed locking | `DistributedLock` in `cache/redis_manager.py` (SET NX PX, Lua atomic release/renew) | ✅ Solid |
| AI spend ceiling | `budget.py::reserve()` checked before model calls, RedisBudgetStore Lua atomic | ✅ Solid — enforced before, not after |
| Kill switch | File-based flag, Redis latch, K8s configmap watch, broker CoD verification | ✅ Solid |
| Approval consumption | Distributed lock + atomic get-and-delete via ConfigStore | ✅ Solid — atomic across workers |
| Outbox delivery ack | `published_at` set after Redis publish, idempotency skip on duplicate keys | ✅ Solid |
| Risk decision ledger | Wired into `api/trading.py` (`_record_decision`, `link_order`, `decision_for_order`) | ✅ Solid |
| Pre-trade gates | All order paths (`gateway.py`, `advanced_orders.py`, `trading.py`, `graphql_schema.py`, `trading_interventions.py`) call `enforce_pre_trade_gates()` | ✅ Solid |
| Event consumer idempotency | `IdempotentConsumer` with `event_consumer_state` table ready | ⚠️ Utility awaiting subscribers — outbox has built-in idempotency |
| `finance/lifecycle.py` `LifecycleManager` | Full lifecycle state machines with persistent state | ⚠️ Ready for integration — not yet wired into strategy/model/agent management |
| Financial display paths | Equity/balance mutations in `api/pnl_dashboard.py`, `api/performance.py`, `execution/hopefx_engine.py` | ✅ Read-only calculations for display — not transaction paths |
| Float at serialization boundary | `float()` conversions in `api/billing.py`, `api/graphql_schema.py` | ✅ JSON serialization — accounting boundary uses Decimal |

### 10.3 Live Trading Status

**Live trading remains DISABLED.** No merge or deployment to production
without explicit owner approval.

---

## 11. Owner Decisions — 2026-11-17 Session

Four decisions were put to the owner in the register's decision format
(subject / why it matters / current evidence / recommendation / trade-offs)
and answered. This section records what was answered, what was executed, and
what measurement contradicted — including where the evidence presented with a
question turned out to be wrong.

| ID | Subject | Owner answer | Executed in this session |
|---|---|---|---|
| OD-001 | Which side is authoritative for the active model | A — tracked artifact authoritative | **No.** Measurement contradicted the premise the question was built on; see 11.1 |
| OD-002 | How to close `MODEL-166-DAYS-OLD` | A — new feature set (funding, positioning, venue flow) | **Scoped, not started.** Egress measured: provider APIs unreachable, GitHub *repo files* reachable (411 KB tarball fetched), and no COT / funding / XAUUSD dataset exists on GitHub to fetch; commit one and this becomes a loader task. See 11.2 |
| OD-003 | CI runner provisioning | A — self-hosted runner per `docs/runbooks/ci-self-hosted-runner.md` | **Blocked here.** Preflight fails on this machine's minimums and the token cannot register a runner; see 11.3 |
| OD-004 | OANDA venue evidence | A — place one minimum-size practice order and record it | **Blocked on credentials only.** Re-checked 2026-11-17: the adapter code this was waiting on already exists; no `OANDA_*` token and no venue egress here. See 11.4 |

### 11.1 OD-001 — the premise was wrong, so nothing was promoted

The question asked the owner to settle a claim carried in the correction
register since `7d45264`: that `registry.json`'s `active_version`
(`xgb_horizon5_v3`, sha256 `dc7454d8…`) names bytes no clone contains, while
the tracked `advanced_oos.pkl` (sha256 `900b33a9…`) is what actually ships.
Measured at `50a1c3c`:

- `ml/saved_models/advanced_oos.dc7454d8b0ca.pkl` **is tracked** (`git
  ls-files`), is present, and hashes to exactly `dc7454d8…`. The owner decision
  of 2026-11-14 allowlisted it in `.gitignore` and committed it;
  `SERVED-ARTIFACT-UNSHIPPED` measures **FIXED** — "ml/saved_models/
  advanced_oos.dc7454d8b0ca.pkl and its sidecar are tracked and present".
- `python -m ml.verify_model` fails on one check only: `trade_evidence.json` is
  absent. It does not report a provenance or tracking inconsistency at all.
- What remains is one-directional. `scripts/correction_register.py` resolves
  `_SHIPPED_ARTIFACT = "advanced_oos.pkl"` and requires the registry's selected
  entry to carry that digest, so `MODEL-PROVENANCE-DISAGREES` and
  `MODEL-166-DAYS-OLD` both measure UNVERIFIED with "the selected registry entry
  does not match this artifact's sha256 `900b33a9ccd0…`".
- The shipped artifact is **not promotable**: `advanced_oos_meta.json` records
  `trained_at 2026-11-16`, `oos_accuracy 0.4927` against
  `oos_majority_baseline_accuracy 0.5499`, `oos_auc 0.4946` (CI 0.4565–0.5319),
  `oos_significant false`, and a Sharpe gate `BLOCKED: unmeasured OOS trade
  outcomes`. `ml/model_registry.py::_base_rate_skill_check` exists precisely to
  refuse a candidate that does not beat the base rate of its own window.
- The served artifact is **quarantined and stale**: `trained_at
  2026-06-26` exceeds `MODEL_MAX_AGE_DAYS = 30`, `oos_leakage_contaminated:
  true`, and its clean-data accuracy is below always-up.

So option A as framed would crown a model measured worse than predicting "up"
every bar, and would do it by lifting the staleness block — restoring exactly
the behaviour the freshness gate was added to prevent. `serving.promoted` stays
`null`, `registry.json` is untouched, and the false sentence in the register's
own prose was corrected (the finding text for `GATES-UNOBSERVED` in
`scripts/correction_register.py`, regenerated into
`docs/audit/CORRECTION_REGISTER.md`). OD-001 is re-put to the owner with the
corrected evidence; the safe reading of "tracked artifact authoritative" is
already true for the served bytes.

### 11.2 OD-002 — what the new feature set needs, and what it does not

Funding, positioning and venue-flow features require sources outside the
repository, and "outside the repository" is now a measured boundary rather than an
assumption (2026-11-18, `curl` with a 12 s timeout, status 000 meaning no route):
`stooq.com` 000, `query1.finance.yahoo.com` 000, `raw.githubusercontent.com` 000 —
while `api.github.com` 200, `pypi.org` 200, and `codeload.github.com` 200 with a
411 KB tarball of `datasets/oil-prices` downloading cleanly (8 CSVs plus its
license). So a provider fetch is impossible here, **a committed dataset is not**:
anything a repo holds as a file can be pulled in, which turns OD-002 from
"no data reachable" into "no data on GitHub for these three features" — searched
via the API for CFTC COT position CSVs, perpetual funding-rate history and daily
`XAUUSD` CSVs, all three queries returning zero repositories. The practical
unblock is therefore the owner's to make cheap: commit the funding/positioning
extract to any repo this session can reach and the constraint becomes a loader
problem, not an egress problem. `torch` and `lightgbm` are not installed; `xgboost`
**is** (3.2.0) and `scikit-learn` 1.9.1, so the boosting-side retrain needs no new
dependency — an earlier line here claimed `xgboost` was absent, which was stale. Retraining on the bundled data is not a
substitute and the register says why: `ml/model_registry.py::_data_recency_check`
refuses a candidate whose `data_end` is older than the freshness limit, and the
offline `XAUUSD_50Y.csv` window is the one that produced the leakage-inflated
incumbent. A second sweep of the same 58 configurations is excluded by the
finding itself — the negative result is measured, not a tuning problem.
Owner-only input: a named provider and key for gold spot data from 2026-10-30
forward (the newest offline bar in `data/XAUUSD_40Y.csv`), plus the funding and
positioning source for the same window.

### 11.3 OD-003 — measured state of the self-hosted runner path

`python scripts/ci/runner_preflight.py` on this machine:

```
OK   platform, python, git, node, npm, venv, training data
FAIL cpu    2 vCPU (minimum 4)
FAIL ram    3.8 GB (minimum 8)
FAIL disk   18.5 GB free (minimum 40)
```

The runbook's own conclusion applies verbatim: a runner registered here would be
picked up and then fail slowly, which reads like flaky tests. Additionally
`gh api repos/HACKLOVE340/HOPEFX-AI-TRADING/actions/runners` returns 403
"Resource not accessible by integration" — this session's token cannot list
runners or mint a registration token. Owner-only input: a machine meeting the
minimums and a registration token (or Actions billing state, if hosted runners
are preferred after all).

### 11.4 OD-004 — venue evidence needs credentials this sandbox does not have

`scripts/record_venue_evidence.py` places one minimum-size order through the
named adapter, confirms the booked side against the requested side, and appends
a `[[venue]]` entry to `docs/VENUE_EVIDENCE.toml`; it refuses an account whose
practice-ness cannot be established from the connector or the environment. There
is no `OANDA_*` variable in this environment and no egress to the practice host,
so the order cannot be placed from here. Owner-only input: a practice account
token, nothing else — the code is not the blocker.

**Corrected 2026-11-17, on the owner's instruction to re-check.** This section
first said `AsyncOANDAConnector` was "a bare alias of `OANDABroker` with no
`place_market_order`". That is false on this tree: `brokers/oanda.py:433`
implements `place_market_order` over `place_order` — it normalises the side
through the shared `_normalise_side_value` table and *raises* on an ambiguous one
rather than defaulting to SELL, rejects a non-positive quantity, forwards only
the brackets actually requested, and the pinning test
`tests/unit/test_broker_type_oanda_is_not_silently_broken.py` is green against
it. The claim was carried in from an earlier session's summary rather than
re-measured, and it nearly produced an unnecessary piece of work: writing a
method that already exists. What the finding does still lack is the thing no
local run can supply — one order booked by the venue, with its side confirmed
against the side requested. `F61/F107` measures PARTIAL for exactly that reason
and says so: "NOT venue-verified: every test runs against a stubbed
`place_order` … Record a practice order in `docs/VENUE_EVIDENCE.toml` to close
it — the probe reads that file, so this can reach FIXED without anyone editing
the probe."

---

## 12. Control-Gate Reconciliation — 2026-11-17

At `50a1c3c` the three control gates that had been red on measurement were
re-measured green, and two register findings were closed by code, not prose:

| Control | Measurement |
|---|---|
| `scripts/gate_evidence.py --check` | 44 gates · 44 proven able to fail · 0 unproven (added the `gate_sweep` row) |
| `scripts/doc_metrics.py --check` | 13 living documents · 50 stated figures · 0 drifted (11 figures updated 43→44) |
| `scripts/correction_register.py --check` | 110 findings · OPEN 2 · PARTIAL 1 · OWNER 1 · UNVERIFIED 2 · FIXED 104 · document agrees |
| `REGISTER-WITNESS-COUNTED-BLINDNESS` | Opened and closed in this session: `test_the_verdict_does_not_depend_on_pythonpath` witnessed blindness with `UNVERIFIED 0`, so it was red on a tree whose register agreed with itself (reproduced at `7d45264`). The witness now reads `_ml_runtime()`'s own degradation reason in both runs; the negative control forces `import ml.inference_engine` to raise and shows the asserted string is really emitted |
| `A8` (model manifest) | FIXED — the `lstm_signal.pt` row was removed from `ml/saved_models/model_checksums.json`; `tests/unit/test_model_artifact_manifest_gate.py` 9/9 |
| `DENSITY-CANNOT-REACH` | FIXED — the last inline `fontSize: 13` in frontend/src/pages/UnifiedChatPage.tsx (since deleted, 2026-12-07) became `var(--fs-body)`; `frontend_size_ratchet.py --check` reports 0 unreachable sizes |
| Frontend | `npm ci` 0, `tsc --noEmit` 0, vitest 56/56 (`unified_chat_page.test.tsx` 53, `density_is_not_a_dead_control.test.ts` 3) |
| `scripts/ci/gate_sweep.py` | 17 of 18 runnable gates pass; `gate_d_model_accuracy` fails on absent trade evidence, by design |

The two OPEN findings, `CI-GATES-NEVER-RAN` and `GATES-UNOBSERVED`, are owner
items (runner provisioning) and a by-design red (Gate D) respectively. Live
trading remains **NO-GO** under `docs/production/release-gates.md`.

### 12.1 Re-verification on owner request, 2026-11-17 (second pass)

The owner asked whether the open items had been cleared by the fixes since.
Each was re-measured against the live tree, not against this document:

| Item | Re-measured | Moved? |
|---|---|---|
| `A8` | `scripts/correction_register.py --id A8` → FIXED; `model_checksums.json` carries no `lstm_signal.pt` row | No — still closed |
| `DENSITY-CANNOT-REACH` | `frontend_size_ratchet.py --check` → 0 unreachable sizes | No — still closed |
| Gate evidence | 44 gates · 44 proven · 0 unproven | No — still green |
| Doc metrics | 13 living documents · 50 stated figures · 0 drifted | No — still green |
| Register self-agreement | 110 findings · OPEN 2 · PARTIAL 1 · OWNER 1 · UNVERIFIED 2 · FIXED 104 · document agrees | No |
| `GATES-UNOBSERVED` | `ml/saved_models/trade_evidence.json` is still absent, so `gate_d_model_accuracy` still fails on its one substantive check | **No — unchanged, still red by design** |
| `MODEL-PROVENANCE-DISAGREES` | Still UNVERIFIED: "the selected registry entry does not match this artifact's sha256 `900b33a9ccd0…`"; `advanced_oos.pkl` has no registry row and remains below its majority baseline (0.4927 vs 0.5499), so nothing became promotable | **No — still needs OD-001** |
| `MODEL-166-DAYS-OLD` | Still UNVERIFIED for the same reason; the served artifact's sha-bound `trained_at` is 2026-06-26 | **No — still needs OD-002** |
| `F61/F107` | Still PARTIAL ("NOT venue-verified"); **but the claim that the adapter was missing is false and has been corrected in both places it appeared** — §11.4 here, and the finding's own `fix` text in `scripts/correction_register.py`, which read "is still a bare alias with no `place_market_order`". `brokers/oanda.py:433` implements it (shared `_normalise_side_value` table, raises on an ambiguous side, rejects a non-positive quantity, forwards only requested brackets) and `tests/unit/test_broker_type_oanda_is_not_silently_broken.py` measures **6 passed** | Partially — the code blocker did not exist; only credentials do |
| `CI-GATES-NEVER-RAN` | Two fresh runs on `a7df922` (44045625319 CI, 44045625259 Tests): every job `steps: 0`, empty `runner_name`, and the check-run annotation names the cause verbatim — `The job was not started because recent account payments have failed or your spending limit needs to be increased` | No — still open, but the cause is now GitHub's own words, not an inference |
| `OD-003` machine | `scripts/ci/runner_preflight.py`: OK platform/python/git/node/npm/venv/training-data; FAIL cpu 2 vCPU (min 4), ram 3.8 GB (min 8), disk 18.5 GB free (min 40). `gh api .../actions/runners` → 403 `Resource not accessible by integration`, so this session cannot register a runner or mint a token | No — blocked outside the repository |

Two things this pass says plainly about "the permit". First, there is no pull
request for this branch (`gh pr list --head arena/366e09af-hopefx-ai-trading`
returns an empty list), so nothing is queued to land — and the local clone here
is history-truncated (its root is the base commit `7d45264`), so any
ahead/behind comparison against `main` computed in this sandbox describes the
clone, not the project, and is deliberately not recorded as a finding. Second,
the reason no gate is independently verified is an account-level Actions
billing/spend state, which no commit in this repository can change. The
sandbox's own `.venv` was also absent at the start of this pass and was rebuilt
from wheel-only installs before any number above was measured, per the standing
rule that a bare-interpreter result is an environment artifact and not
evidence.


---

**Session note, 2026-11-18 — the routes with no citing test, and what one of them
confessed.** Six P0 routes that had zero citing tests are now driven over HTTP by
`tests/integration/test_authority_ladder_routes.py` (20) and
`tests/integration/test_money_and_access_boundaries.py` (13); P0 absent moves 25 → 19 and
`DELETE /api/auth/account` became COVERED rather than weakly covered. Writing them is what
turned one of the audit's open questions into a measured defect and then into a repair: the
approval ladder's `POST /api/nucleus/authority/approval` documented an *atomic* get-and-delete
for single-use tokens, while the durable path was `get()` then `delete()` — two statements. A
two-thread probe against a store with the real method shapes returned the same approval to 2 of
2 workers, so one human signature could authorise two executions of a `kill_switch`-class
action; with the process lock removed from the fixed code the same probe still returns 2, which
is what makes the new test worth keeping rather than admiring.

Closed as `APPROVAL-TOKEN-READ-THEN-DELETED-AND-ITS-STORE-FAILURES-SWALLOWED`, with the residual
gap recorded instead of papered over: retirement now prefers the store's atomic `GETDEL` and
otherwise serializes the read-and-delete in-process, so a multi-worker deployment with no Redis
is *not* covered by a lock and still needs the atomic store path or a row-level transaction. A
store that refuses the approval write now answers 503 at issuance rather than handing out a token
nobody can redeem — previously `ConfigStore.set`'s `False` and an `except Exception: pass` turned
a storage failure into "Approval token not found", the same message a forged token produces. The
second finding from the same batch, `SESSION-REVOKE-ROUTE-DECLARED-TWICE-WITH-DIFFERENT-CONTRACTS`,
records that `api/platform.py` declares the live session-revocation route a second time with a
contract it does not have (`{"revoked": true}`, a 404 for a foreign id) and is never reached —
open, because the honest repair is the owner's earlier ruling applied again: delete the duplicate,
not the test.

## 13. Related Documents

| Document | Role |
|---|---|
| `docs/completion/MISSION001_UNIFIED_SYSTEM_AUDIT.md` | Baseline architecture audit (12 findings, 6-stage plan) |
| `docs/MASTER_INVARIANT_TRIAGE.md` | 501-item invariant triage (historical, superseded for current status) |
| `docs/CONSTITUTION_COVERAGE.md` | Constitution coverage assessment |
| `audit/AI_PLATFORM_DISCOVERY_AND_GAP_REGISTER.md` | AI platform live discovery register |
| `docs/MASTER_INVARIANT_TRIAGE.md` | Invariant predicate inventory |

---

*This register is the canonical project reference. Update it after every
milestone, audit, or structural change.*


---

## 10. Research Integrity Follow-up — 2026-11-17

### REGIME-THRESHOLD-FUTURE-LEAKAGE

**Status: REMEDIATED IN CODE · EXECUTION UNVERIFIED · RESEARCH RESULT REQUIRES RE-RUN**

The regime analysis used rolling indicators shifted to prior bars, but its tercile classification thresholds were calculated over the complete feature history. Earlier fold labels could therefore depend on observations after their evaluation window. This was future-distribution leakage and invalidated the prior claim that all regime labels were strictly prior-only.

Remediation on the Arena branch:
- `scripts/regime_analysis.py`: `_label()` accepts a calibration reference; `_attach_regimes()` fits thresholds separately from each fold's training prefix, ending at `train_end`.
- `tests/unit/test_regime_thresholds_are_prior_only.py`: causal perturbation tests assert that observations after a fold cannot change that fold's labels.
- Full evidence and commands: `docs/audit/REGIME-THRESHOLD-FUTURE-LEAKAGE.md`.

Commits:
- Remediation: `c1d5a8e3f99a20fc50699d06a201f9d56e670279`.
- Regression tests: `91b4b17bb4394ad104bc01c79fdd691416a7299e`.
- Follow-up evidence document: `8326b53f0deb58a248a7e8396e50bd7e592cb088`.

GitHub Actions run `44179410825` was created, but Python 3.11 and 3.12 jobs failed before executing any steps; step lists were empty. This is not a test pass. Re-run the focused tests and the 20-fold study on a functioning runner, then bind the new report to the exact commit and dataset digest.

**Disposition:** Preserve previous results as historical evidence, do not treat them as ex-ante regime evidence, and do not promote regime-conditioned trading. No risk control or live-execution setting was changed. Live trading remains **NO-GO**.


---

## 11. Whole-Platform Integration Gap Audit — 2026-11-18

### ARENA-INTEGRATION-GAP-REGISTER-2026-11-18

**Status: AUDIT RECORDED · P0 FINANCIAL/OMS FINDINGS CLOSED IN CODE · RUNTIME VERIFICATION UNAVAILABLE · LIVE NO-GO**

A source-path review of Arena baseline `53a643fc3514f08b133a05315514c131efe1a952` found material gaps that superseded earlier assumptions of complete ledger, position-event and reconciliation integration. Each is now dispositioned below. **Read the disposition column as "what a reader of the current branch can verify", not as a completion claim** — closing a source-level gap is not the same as observing the system work.

| Audit finding | Disposition on this branch | Evidence |
|---|---|---|
| REST order/close/partial-close/close-all routes do not share the `TradeExecutor` lifecycle; REST fills swallow a PositionManager failure and never post to the ledger | **CLOSED.** All four REST routes post through `record_fill_in_one_transaction`; `_record_fill` reports `position_state`/`position_error` separately from `accounting_state` and no longer swallows the failure. | `tests/unit/test_production_routes_use_the_atomic_writer.py` (23, including route-mounting assertions), `test_rest_fills_reach_the_ledger.py` (14) |
| `TradeExecutor._execute_close()` does not call the ledger helpers; tests call the helpers directly | **CLOSED.** `_execute_close` posts via `_post_trade_to_ledger` → the atomic writer, on the same session as its fill row. | `test_a_fill_and_its_ledger_post_are_one_transaction.py` (11), `test_trade_executor_comprehensive.py` (64) |
| The ledger has no ledger-account dimension; its net-balance query sums balanced debits and credits and returns zero on failure | **CLOSED** under owner decision #1 (`full_coa`). `ledger_account` is required on every entry, `UNCLASSIFIED` marks backfilled history without inferring sides, and `get_account_balance(..., ledger_account=...)` returns a real sub-account balance. | `test_ledger_balance_is_meaningful.py` (13) |
| Reconciliation compares broker snapshots against in-memory risk-manager values, not the durable ledger, and defaults missing values to zero | **CLOSED.** It reads the book; a match computed from process memory is reported `matched_unverified_source`, never `matched`. `_to_decimal` raises on unmeasurable input and `run_forever` skips a cycle with no broker figures rather than comparing against 0.0. | `test_reconciliation_compares_the_book_not_memory.py` (19), `test_balance_reconciliation_is_automatic.py` (17), `test_reconciliation_integration.py` (9) |
| `ml/train_advanced.py` still defaults to the raw `data/XAUUSD_40Y.csv` | **STALE CLAIM — corrected 2026-11-14.** Measured, the trainer prefers `data/frozen/XAUUSD_40Y_frozen.csv` and logs the choice: `fetch_gold_ohlcv('GC=F', years=8, use_cached=True, allow_download=False)` loads the frozen file and returns 2,001 bars to 2026-10-30. The raw CSV is retained deliberately as the unmodified source of record so the freeze reproduces byte-for-byte, and the frozen artifact passes every blocking check. The raw file's defects are real but historical. `DATASET-FAILS-ITS-OWN-AUDIT` stays OPEN about the raw source, and it is now CORROBORATED: on 5,255 overlapping bars the frozen series agrees with a pinned independent spot-gold feed to a 0.22% mean relative difference (97.8% within 1%, 99.98% within 5%) — geometry and calendar defects in observed prices, not fabricated ones. | `scripts/cross_validate_dataset_against_external.py`; `tests/unit/test_dataset_corroboration_can_fail.py` |
| Prediction-health is diagnostic, not a candidate-acceptance condition | **CLOSED.** It is blocking: a degenerate distribution sets `promotion_eligible = False` with a stated blocker and the run is recorded as a non-result rather than scored. Gate M still measures the shipped model as DEGENERATE — the gate is doing its job. | `ml/train_advanced.py`; `test_training_reads_frozen_and_refuses_degenerate.py` |
| `MIN_FEED_QUORUM` defaults to 1; the production quorum path is not demonstrated at runtime | **CLOSED in source, 2026-11-18 (F237); the RUNTIME half stays open.** The default is now derived from live intent: paper keeps 1, `FEATURE_LIVE_TRADING=true` gets 2 with no configuration, an explicit value is honoured, an unreadable value falls back to the intent default rather than to 1, and a live run on one source logs CRITICAL. What is still not demonstrated is the quorum path *running against real independent providers* — no authorized provider runtime has been observed, so the code is correct and unexercised. | `tests/unit/test_feed_quorum_defaults_to_safety.py` (6) |
| AI capability status remains 57/60 PARTIALLY_IMPLEMENTED, 3/60 EXPERIMENTAL, 0 VERIFIED_EXISTING; all 320 crosswalk rows PARTIALLY_IMPLEMENTED | **OPEN, unchanged.** No AI capability was verified in this cycle; the figures stand as stated. | AI registers |

**What this table does not claim.** Every "CLOSED" above is a source-level and unit-test-level disposition run on the branch. No database, Redis/Celery worker, broker, staging deployment or browser acceptance run was executed, and GitHub Actions has never assigned a runner (see `F95`, `CI-GATES-NEVER-RAN`). A capability with a passing unit test and no production observation is integrated in code and unproven in operation. Live trading remains **NO-GO**.

Evidence, source paths, test-quality gaps, acceptance criteria, branch/PR reconciliation and the ordered remediation programme are recorded in:

`docs/audit/ARENA-INTEGRATION-GAP-REGISTER-2026-11-18.md`.

**Verification boundary:** this was a static source and repository-evidence review. No test suite, database, Redis/Celery worker, broker, staging deployment or browser/mobile acceptance run was executed. GitHub Actions tests/CI runs `44179410825` and `44179410868` failed with zero steps; the latest self-hosted gate run `44179674406` remained queued with zero steps at review. The release-gate document remains NO-GO and is dated 2026-11-14.

**Owner approval required:** the ledger chart-of-accounts/subledger design and any schema migration are material financial changes. Do not implement them by assumption. Do not merge PR #414/#415 wholesale; review only their five file-level differences against current Arena. Preserve all prior history and keep live trading **NO-GO**.


---

## 12. Execution-path deep-dive — 2026-11-24

**Review baseline:** `claude/brave-hamilton-f9ih9s` at `eef49ca4d5bc083e698ca2d20fd23a6ee15c4df7`.
**Method:** GitHub source inspection of execution, OMS, risk-enforcement, finance posting, startup and unit-test files. No test suite or live infrastructure was run in this review. These are source findings, not production runtime claims.

### 12.1 P0 — main live route does not have one enforced durable execution contract

| Finding | Evidence | Required disposition |
|---|---|---|
| Live direct-broker fallback remains reachable | `HopeFXEngine._execution_binding_is_safe()` returns true for live mode. `HopeFXEngine.start()` catches ExecutionEngine initialization failure and sets `_execution_engine=None`; `_execute_decision()` then enters the SmartRouter/direct-broker fallback. | Live execution must fail closed when the canonical engine is unavailable. Do not route around the canonical authorization, intent, reconciliation and accounting contract. |
| Durable risk approval is optional | `ExecutionEngine._require_durable_authorisation()` is bypassed unless `EXECUTION_REQUIRE_RISK_DECISION` is enabled. Main `HopeFXEngine` request construction does not supply decision_id, approval_token or account_id. | Before any live authorization, make the approval contract mandatory and mint/bind a real decision for the exact account, symbol, side, quantity and order. |
| Approval token is carried but not verified | `ExecutionRequest` defines `approval_token`; the verifier reads the decision by ID and checks approved status, TTL and order fields, but the inspected verifier does not compare the request token with a persisted token. | Bind and verify token cryptographically or by exact persisted token comparison; reject missing, mismatched, expired and revoked approvals. |
| Price enrichment drops approval identity | `_clone_request_with_price()` rebuilds an ExecutionRequest while omitting `decision_id`, `approval_token` and `account_id`. | Preserve every authorization/account field through all request transformations and test the enriched path. |
| Durable intent is not part of the main ExecutionEngine route | `TradeExecutor` has `_journal_intent()`; the inspected main `ExecutionEngine` submit path has no equivalent pre-broker write-ahead intent. | Add a durable, idempotent pre-submit record and restart-safe reconciliation before any live order. |

### 12.2 P0 — broker acknowledgement, fill and accounting are not one transaction

- `TradeExecutor` invokes `finance.fill_posting.record_fill_in_one_transaction()` for its confirmed open/close fills and returns an explicit `AccountingState`. This is a stronger accounting contract than the main `HopeFXEngine → ExecutionEngine` route, which logs the fill, updates in-memory position/OMS state and emits events but does not call the finance fill-posting boundary.
- `ExecutionEngine._handle_fill_success()` treats Redis, TCA and callbacks as individually non-fatal post-fill side effects. Its Redis persistence can be absent entirely when no client is injected; `HopeFXEngine.start()` constructs it without `redis_client`.
- The execution engine's unknown-submission latch is process-local. A process restart does not, by itself, restore the unknown order and block new orders.
- The durable risk decision verifier only checks account equality when the request supplies an account ID; missing account binding is not rejected in the inspected implementation.

**Required disposition:** one canonical execution service must own pre-submit intent, venue acknowledgement, fill observation, idempotent ledger posting, position state, and restart recovery. A confirmed venue fill whose ledger post fails must remain an explicit unresolved financial exception until reconciled; it must not be represented as fully booked.

### 12.3 P1 — separate AsyncExecutionEngine has unsafe failure and lifecycle semantics

`execution/async_engine.py` is re-exported by `execution/__init__.py`. Repository search on the default branch found its package export and tests, but did not establish a production call site. Treat it as a latent/legacy execution surface until the active branch's complete call graph proves otherwise; do not assume it is harmless merely because its production reachability is unproven.

| Finding | Evidence | Required disposition |
|---|---|---|
| Timeout triggers backup-venue resubmission | `submit_order()` wraps submission in `asyncio.wait_for(..., timeout=2.0)`, marks the order REJECTED and submits to a backup venue. | Timeout is UNKNOWN, not REJECTED. Never fail over until the primary venue is queried/reconciled or a broker-enforced idempotency key proves deduplication. |
| Modify can deadlock | `modify_order()` acquires `order_locks[order_id]` then awaits `cancel_order(order_id)`, which attempts to acquire the same non-reentrant asyncio lock. | Refactor to a single lock owner/private unlocked cancellation helper; add a timeout-bounded regression test using the real methods, not mocks. |
| Cancel response is treated as final confirmation | `cancel_order()` marks CANCELLED after `_rate_limited_request()` returns, without inspecting a normalized broker cancel outcome or reconciling fills racing the cancel. | Use explicit CONFIRMED / REFUSED / UNKNOWN cancel outcomes and query final cumulative fills/status before terminalizing. |
| Fill polling may reapply old fills | `_monitor_fills()` repeatedly requests `get_fills` and passes every returned row to `_apply_fill()`; the inspected code has no execution-ID dedupe or cursor. | Persist broker execution IDs/cursors and enforce idempotent fill ingestion. Confirm the provider endpoint's incremental-vs-cumulative semantics before relying on polling. |
| Partial fill monitoring continues | Monitor exits on FILLED/CANCELLED/REJECTED, but not PARTIAL_FILL. | Keep monitoring only with idempotent incremental ingestion and explicit remainder/cancel state. |
| Position snapshot can be incomplete but cached | `get_positions()` logs per-venue failures, then updates the shared cache timestamp and returns the positions fetched from the remaining venues. | An unavailable venue must make the aggregate snapshot UNKNOWN/DEGRADED; never cache a partial multi-venue book as a complete account view. |
| Unit tests mask lifecycle defects | Existing modify test patches both `cancel_order` and `submit_order`; cancellation test treats a mocked `None` response as success. No inspected test exercises ambiguous timeout failover or duplicate fill polling. | Add behavioral tests against real methods and realistic broker responses; test crash/restart and multi-venue failure. |

### 12.4 Positive controls retained

- `OrderLifecycleManager.record_execution_fill()` validates confirmed cumulative fill measurements, rejects identity/status/quantity regressions, detects overfills, and makes duplicate identical cumulative observations side-effect free.
- Its observed-execution records cannot be locally cancelled or expired as though that were broker evidence.
- `TradeExecutor` distinguishes broker fill success from ledger posting through `AccountingState`; unresolved accounting is surfaced rather than silently called fully recorded.
- The finance fill-posting helper provides an atomic trade/ledger boundary and a separate unconfirmed-fill trace.

These controls should be reused and integrated, not replaced with another parallel OMS or accounting implementation.

### 12.5 Release disposition

- **P0 execution authorization and accounting:** OPEN — source gaps remain.
- **P1 AsyncExecutionEngine lifecycle:** OPEN — latent surface; production call-site status not established.
- **Restart-safe broker reconciliation:** NOT VERIFIED — no PostgreSQL/Redis/broker runtime was available in this review.
- **Tests:** NOT RUN in this review. Existing test source was inspected; mocks do not prove the missing lifecycle behaviors.
- **Live trading:** **NO-GO**. No live enablement, production order, schema migration or deployment was performed.

The prior sections are retained as historical evidence. This section supersedes their branch/baseline metadata for the 2026-11-24 review only; it does not mark any release gate as passed.
