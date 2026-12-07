# Arena recovery — 2026-12-07

Branch `claude/arena-recovery`, cut from `origin/main` at `d47aaaf5e`.
This is a record of what happened to every unmerged piece of "Arena" work that was
found. Each source commit or file ends in one of four outcomes:

* **landed** — the new commit id on this branch;
* **superseded** — main already has it, or has something stricter (says where);
* **deferred** — real work, but not recoverable without new scope or an owner decision (says why);
* **dropped** — not worth landing (says why).

Every commit went through the pre-commit hooks: no `--no-verify`, no `SKIP=`, no
`SKIP_COVERAGE_GATE`. Commit 7 (eefebcce1) raised `COVERAGE_MODULE_TIMEOUT_SECONDS`
to 900 because `brokers/base.py` timed out at the default under host load; its
coverage threshold is unchanged. "Red" below means the commit's new tests were run
against main's source and failed there before the change was applied.

No conflict touched a risk or execution file. The only conflicts were in
`docs/REGISTRY.toml` (resolved as the union), `api/nuclear.py` (one signature line;
the gate was taken) and the generated `docs/API_ENDPOINTS.md` (regenerated).

## Input 1 — `origin/claude/arena-batch1` (21 commits, 3 merges)

| Source | Subject | Outcome |
|---|---|---|
| f7240a5dd | mobile v2 order route through the REST order path (D1) | landed in **96578a1df** (with e6ce3738f, 87cbe9e7d); 76 tests passed |
| e6ce3738f | drop the mobile route from the order-gate OPEN_BASELINE | landed in **96578a1df** |
| 87cbe9e7d | register the mobile order handler through core | landed in **96578a1df** |
| 7af6a1c65 | unknown broker equity refuses engine startup (WP-A) | landed in **8ae1e646a**; red 9/9; 16 engine files 314 passed |
| 88937d2cb | contract_spec lot definition; paper commission (D7, D6) | landed in **b9d393d3e** |
| 5a51d9f3d | REST / paper margin (WP-H) | landed in **b9d393d3e** |
| 7a0a0af38 | BTC/ETH/XAG lot sizes; margin marked placeholder | landed in **b9d393d3e**; red 15/15; 156 files 4212 passed |
| 4d8468721 | risk/manager reads dict orders by key or refuses (K2) | landed in **f5523a31b** |
| bd632a6c3 | a dict order cannot self-report data quality (K2 fix) | landed in **f5523a31b**; red 8/11; 89 files 1793 passed |
| 758146cdc | unadopted broker positions keep the risk latch set (K5) | landed in **8c29b7d37** |
| 4655cb53e | broker-proven partial reduce lowers tracked quantity (D4, partial) | landed in **8c29b7d37**; red 10/22; 59 files 1648 passed |
| 358bbb6f8 | FIXRouter fills reach the risk gate's RiskManager (D5) | landed in **722759feb** |
| c8f0f50f9 | only a proven FIX fill becomes fill_confirmation (WP-E) | landed in **722759feb** |
| 581521a4e | OANDA/OMS keep transaction ids, side and client id (WP-F, WP-J) | landed in **722759feb**; red: collection error + 8/8; 109 files 3592 passed (1 IBKR backoff test flaky under load, passes alone) |
| de6885c96 | IBKR partial / post-submit / timeout not collapsed to rejected (WP-C) | landed in **eefebcce1** |
| 8e48606d3 | Binance unstated outcome raises outcome-unknown (WP-D) | landed in **eefebcce1**; red 10/14; 102 files 3484 passed |
| c5839beff | paper /account reports unmeasured CVaR as null (F-D17) | landed in **07e540c03** |
| 9b58dbb62 | a ledger reversal nets the balance to zero | landed in **07e540c03**; red 3/13; paper lifecycle (52 files) 764 passed on 3.12, plus 13 new files 858 passed on 3.11.18 |
| d5c443455 | broker Connect unification audit and design (doc) | landed in **1209b66cf**; REGISTRY.toml conflict resolved as the union |
| ec5e62688 | regenerate the correction register | **superseded**: `correction_register.py --check` on main reports the document agrees (252 findings) |
| 5bc87a805 | "fix the four pre-existing gate failures" | **partly landed** in **b5b9fd2a5**; the rest is superseded (below) |
| 6ba05676f | merge claude/wp-b-mt5 | **superseded**: both parents are on main or landed above |
| 1ab90fee5 | merge brave-hamilton (52be8328f) | **superseded**: 52be8328f is on main |
| 36e4c0ee1 | merge brave-hamilton (c930efdb6) | **superseded**: c930efdb6 is on main |

### 5bc87a805, item by item

| Item | Outcome |
|---|---|
| `ollama_server.py` GGUF/LSTM reply streamed once, masked, recorded | landed in **b5b9fd2a5**, renamed to main's constants; red: `test_ollama_stream_response.py` 3/10 |
| `scripts/measure_always_long_baseline.py` refuses n < 2 | landed in **b5b9fd2a5** with its test |
| `test_ollama_server_http_contract.py`, `test_osiris_adapter_http_outcomes.py` | landed in **b5b9fd2a5** (coverage; pass on main) |
| strict xfail on `test_gguf_reply_is_streamed_exactly_once` | removed in **b5b9fd2a5**: it now passes. `docs/assurance/WEAK_TEST_REGISTER.md` is a generated snapshot and still lists the row until it is next regenerated |
| credential revocation tests | **superseded**: main raises `RevocationNotPersisted` and fails closed, which is stricter |
| code_analyzer `.mean()` flagging and suppression comments | **superseded**: main's analyzer is already clean (3c4466318) |
| evidence verifier "Registry entry not found" | **superseded**: main rewrote `evidence.py` |
| scaler / langfuse log wording | **dropped**: wording only |
| conftest provider-pool fixture | **superseded**: main resets the pool at `tests/conftest.py:202` |
| `ml/temporal_calibration.py` / `tests/conftest.py` merge content | **superseded**: same as the two rows above |

Also in b5b9fd2a5: the mobile test's revocation-unavailable case now asserts exactly
503 instead of `in (401, 503)`, because the test-quality ratchet's RANGE-OK-5XX ceiling
was exceeded.

## Input 2 — 34 formerly untracked tests (`origin/claude/arena-wip-untracked`, 0e11f7305)

All 34 are byte-identical to test files added on `arena/340fc2bc`. Each was collected
and run against this branch:

| Test | Outcome |
|---|---|
| `test_ai_core_governed_action_paths.py` | landed in **95ed5826f** (12 passed) |
| `test_the_nuclear_snapshot_requires_a_token.py` | landed in **95ed5826f** together with its fix (below) |
| the other 32 | **deferred** with input 4: they import or assert modules, routes, scripts or frontend files that exist only on 340fc2bc (`ai.hub.kit_verifier`, `ai.media.scene`, `ai.assistant.subagents`, `backtesting.symbol_history`, `ml.runtime_status`, `api.symbol_catalogue`, `execution-kits/runner`, the symbol universe, the drilldown and caller censuses, `audit-2026-10/` probes, `frontend/src/features/chart-bot/lib/*`). Landing them without their subjects would only add failing tests. |

## Input 3 — `origin/arena/baccd4c0` (9187c2d87, F280)

**Superseded.** Main's `data_layer/tick_bars.py:177-179` already imports
`orchestrator as _singleton`, main has the attach test, and the gap register is already on main.

## Input 4 — `origin/arena/340fc2bc` (triage only)

Merge base da63e4009; 287 commits, 212 of them not on main (`git cherry`); 307 added
paths, none deleted on main. Roughly: 151 under `frontend/src`, 45 under
`audit-2026-10/browser`, 34 tests (input 2), 14 under `docs/ai`, plus
`execution-kits/runner`, `releases/` and `kits/`, `ai/media`,
`ai/departments/model_intelligence.py`, `api/docs_library.py`,
`api/symbol_catalogue.py`, `backtesting/symbol_history.py`, `ml/runtime_status.py`,
and three scripts (`build_kit_catalog.py`, `build_approved_snapshots.py`,
`frontend_symbol_source_ratchet.py`).

One backend security fix was recovered from it:

* **76be82371** → landed in **95ed5826f**. `GET /api/nuclear/snapshot` served the
  deployment's quote, nuclear level, risk block and decision trace to unauthenticated
  callers. It now requires `trader`, like its sibling `/status`. No frontend code calls
  the route. Red: 3/4 on main. The frontend half of 76be82371 (nuclear protocol reader,
  timeframe state, the `.gitignore` `lib/` fix) is **deferred** with the rest of 340fc2bc.

The rest of 340fc2bc is **deferred** as a separate follow-up batch. It is new frontend,
runner and catalogue scope, not a recovery of something main lost.

## Consolidate backups (`claude/backup-consolidate-2026-11-28`, `…-snapshot-2026-11-30`)

The six files absent on main are byte-identical on both backups.

| File | Outcome |
|---|---|
| `tests/unit/test_mcc_kill_switch_closes_the_book.py` | landed in **95ed5826f**: 10 passed on 3.12 and 3.11; adds sync/async and in-loop/out-of-loop coverage that `test_mcc_unit.py` does not have |
| `tests/unit/test_auth_revocation_store_settings_are_read_safely.py` | landed in **95ed5826f** (8 passed) |
| `tests/unit/test_inference_feature_build_fallbacks.py` | landed in **95ed5826f** (8 passed) |
| `tests/unit/test_config_store_atomic_getdel.py` | **superseded**: it asserts the backup's SELECT … FOR UPDATE / DELETE RETURNING shape (6 of 8 fail here). Main retires keys with a DELETE-rowcount `_db_take` and has its own race test, `test_config_store_redis_and_status_paths.py::test_two_takers_of_one_key_get_it_once` |
| `scripts/traceability_artifact.py` + `tests/unit/test_traceability_artifact_format.py` | **deferred**: a compact on-disk format for `artifacts/requirements_traceability.json` (741 KB on main, test limit 512 KB) that also needs the readers changed. 6 of 8 fail against main's artifact. A format change, not a recovery |
| `core/config_store.py` diff | **superseded** by main's `_db_take` (above) |
| `api/superadmin/_shared.py` diff | **must not land**: the backup adds a development 2FA bypass (`_superadmin_without_2fa_allowed`); main is stricter by owner decision 2026-11-23 |
| `api/nuclear.py` diff (backup) | **superseded**: main's version is newer and logs |
| `gates-self-hosted.yml`, `scale-concurrency.yml` diffs | **dropped**: comment-only |

## Found while recovering

`scripts/api_documentation_generator.py` marked `POST /mobile/api/v2/orders` as
unauthenticated once D1 moved the route to `_verify_trader_claims`. That helper
reaches `auth.jwt.decode_access_token` through a direct call, not a `Depends`. The
route was gated throughout: its tests pin 401, 403 and 503. Only the static detector
missed it, and D1 had not regenerated the doc. The detector now recognises
`*verify_claims` (fixed in **95ed5826f**), and `--check` is clean.

## Arena gap register — P0 status

Located in code on this branch. **None of this is runtime-verified.**

| P0 | Status |
|---|---|
| ARENA-OMS-ROUTES-DIVERGE | **partly addressed**: the mobile route now converges on the REST order path (96578a1df). The hedge route still bypasses the order route's gates, ledger and Idempotency-Key, which is an owner decision already recorded in CLAUDE.md. |
| ARENA-LEDGER-NOT-A-BALANCE-SUBLEDGER | code present on main: `ledger_account` column (`database/models.py:1048-1081`); a reversal now nets to zero (07e540c03) |
| ARENA-RECONCILIATION-NOT-LEDGER-BASED | code present on main: `finance/reconciliation.py:46` `ledger_account_figures` |
| ARENA-LEDGER-BEST-EFFORT-AND-CLOSE-GAP | code present on main: close paths post to the ledger (`execution/trade_executor.py:1483`, `api/trading.py::_post_rest_close_to_ledger`), and there are ledger outbox tests |
| P0 evidence infrastructure | **open**: no hosted CI run, PostgreSQL, Redis or Docker environment was used here |

## Owner decisions raised

1. The mobile order route (96578a1df) is now usable with canonical access tokens.
   It is a new live order entry point, and it needs owner review.
2. `core/contract_spec.py`: `paper_margin_rate` 0.02 is a placeholder, and the
   commission and margin values need owner confirmation.
3. The hedge route still bypasses the order route's risk checks, ledger and Idempotency-Key.
4. D4 is half done: a broker-proven partial reduce is tracked, the rest of D4 is not.
5. Whether to schedule 340fc2bc (frontend, runner, kits, symbol universe) as its own batch.
6. Whether `artifacts/requirements_traceability.json` should move to the compact format.

## Verification

* Python 3.12 (`/tmp/hopefx-venv`) for every commit's targeted suites. Python 3.11.18
  (`.local_ci` venv, no xdist) for the paper lifecycle set plus batch-1 tests, the
  ollama suite, and every recovered test.
* No live trading, broker, Redis, PostgreSQL or hosted-CI run.
