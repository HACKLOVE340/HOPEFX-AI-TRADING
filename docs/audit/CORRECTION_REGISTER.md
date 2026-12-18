# HOPEFX — Correction Register

**The single list of what is left to fix.** One entry per finding, each with the
fix, the test to write first, and the command that proves it. If you are picking
up this programme, start here and nowhere else.

> **Status is measured, not remembered.** Every entry below is probed against the
> code by `scripts/correction_register.py` and regenerated from that probe. Where
> this document and the script disagree, the script is right — that is the
> repository's standing rule, and `pre-commit` enforces it here.

```bash
python scripts/correction_register.py            # status of everything, now
python scripts/correction_register.py --id A8    # one finding, in full
python scripts/correction_register.py --check    # what pre-commit runs
python scripts/correction_register.py --write    # regenerate §3 below, keeping §1-§2 and §4-§6
#   NOT `--markdown > this file`: that writes only §3 and deletes the other five.
```

---

## 1. Why this file exists

The outstanding work was spread across fifteen documents totalling about 29,000
lines: `docs/audit/REMEDIATION_PLAN.md` (80 open checkboxes), five plans under
`docs/audit/plans/`, and three prose registers — `CODE_READING_FINDINGS.md`
(9,203 lines), `HARDENING_BACKLOG.md` (7,806) and
`docs/ai/MASTER_OUTSTANDING.md` (6,359). Nothing was wrong with any of them
individually. Together they had no answer to "what do I do next".

**This file does not replace them.** They hold the evidence: how each defect was
found, what was measured, what was ruled out. That reasoning is worth keeping and
is not reproduced here. This file holds the *work*, and points at them.

### What it deliberately is not

A copy of those 80 open checkboxes. Measured on 2026-09-13, **half of them
describe work that is already done** — F135's wallet id carries a `uuid4` suffix,
F137's `amount_crypto` is `Numeric(28, 8)`, F139's kill-switch RBAC exists in both
k8s trees, F142's `FIXRouter` takes an injected `OrderGate`, F176 prints
`DECLARED` instead of `FULL COVERAGE ✅`. Copying them forward would have broken
the audit plan's own Phase 11 rule — *no previously fixed defect is re-reported as
open without evidence of regression* — and would have cost the reader their first
hour on work that does not exist.

That is why each entry carries a probe rather than a checkbox. A checkbox records
what someone believed when they typed it. A probe records what the code says when
you ask.

---

## 2. How to work an item

Do not skip to the fix. This sequence is the repository's correction protocol,
and every step of it has caught something here at least once.

1. **Read the full evidence first.** The `Full evidence` line points at the
   document that explains *why*. A fix built from this summary alone will be the
   wrong fix about a third of the time — several findings here were revised once
   someone read the original.
2. **Reproduce it.** `python scripts/correction_register.py --id <ID>` prints
   what the probe currently sees. Prove by execution, never by reading: nine of
   the defects in this repository read as correct.
3. **Write the test named in `Write this test first`, and run it RED.** Watch it
   fail, and check it fails *for the stated reason* — a test that errors on a
   fixture signature is not a red. `git stash` the fix and re-run if you need to
   be sure.
4. **Make the smallest change that turns it green.** No adjacent refactor.
5. **Expect neighbouring tests to turn red, and read them before you "fix" them.**
   Three suites in this repository encoded a defect as the requirement. If a test
   goes red under your fix, the question is not how to make it pass — it is
   whether the behaviour it asserts is one anybody would want.
6. **Run the gates.** `ruff check .`, `pre-commit run --files <changed>`, the
   affected test files, and `python scripts/correction_register.py --check`.
7. **Update the documents your change made stale**, in the same commit. If you
   changed what a gate measures, run the script and fix every document stating
   its figure.

### Two rules that are not negotiable

- **Never weaken a risk gate, kill switch, or staleness/drift check** to make a
  test pass. Widening a reconciliation tolerance to silence a failure is the same
  offence. If a check needs a bigger epsilon, it is reporting a real defect.
- **Every fix ships with a test that fails on the pre-fix tree.** A test that has
  never failed proves nothing.

### Priorities

| | Meaning |
|---|---|
| **P0** | Capital loss, data loss or corruption, auth bypass, a safety gate that cannot refuse |
| **P1** | Normal-path failure, or a control that silently does not run |
| **P2** | Correctness or consistency with bounded blast radius |
| **P3** | Minor UX, naming, cosmetic |
| **OWNER** | Not engineering's to decide — see §4 |

### Statuses

| | Meaning |
|---|---|
| **OPEN** | The probe still finds the defect |
| **PARTIAL** | The harm is contained but the capability is absent — read the entry, the remainder is usually a feature |
| **OWNER** | Blocked on a decision only the owner can make |
| **UNVERIFIED** | Cannot honestly be called open or fixed with the evidence available |
| **FIXED** | The probe confirms it is gone. Kept, not deleted — a register that forgets what it closed invites the same defect back |

---

## 3. The register

<!-- generated by scripts/correction_register.py — do not hand-edit this block -->
**252 tracked · OPEN 21 · PARTIAL 5 · OWNER 6 · UNVERIFIED 2 · FIXED 218**

### OPEN — 21

#### ASYNC-EXEC-ENGINE-UNSAFE-LIFECYCLE · execution/async_engine.py::AsyncExecutionEngine has five source-confirmed lifecycle defects (timeout-as-rejection-and-failover, a modify/cancel lock deadlock, cancel treated as final without inspecting the broker's answer, unguarded fill-polling re-application, and a multi-venue position snapshot that caches a partial book as complete) and one correction to the master register's framing of a sixth (partial-fill monitoring correctly continuing is not itself a defect); no production call site was found, so treat this as latent/P1, not a confirmed-live P0

- **Priority** OPEN · **Area** Execution
- **Measured now** no production call site for AsyncExecutionEngine found outside execution/async_engine.py itself, execution/__init__.py's try/except re-export and the test suite (git grep, this branch) — latent, not disproven. Source-confirmed lifecycle defects: submit_order() wraps venue submission in a 2.0s asyncio.wait_for, marks REJECTED on TimeoutError and resubmits to a backup venue without ever learning whether the primary venue actually accepted the order (timeout treated as rejection, not as unknown); modify_order() holds order_locks[order_id] and then awaits cancel_order(order_id), which tries to acquire the same non-reentrant asyncio.Lock, a same-task re-entrant deadlock on every call; cancel_order() sets CANCELLED unconditionally once _rate_limited_request('cancel', ...) returns, without inspecting a normalized broker cancel outcome; _monitor_fills() re-applies every row get_fills returns on every poll with no execution-id/cursor dedupe, so a fill observed twice is applied twice; and get_positions() logs a per-venue failure and still returns/caches the positions fetched from the remaining venues as the current snapshot, with no degraded/unknown marker for the account view as a whole.
- **Fix** **Reachability, independently checked, not transcribed.** The master register's own disposition (12.3, 12.5) says it "found its package export and tests, but did not establish a production call site" and to treat it as latent rather than harmless. This pass ran its own `git grep -n AsyncExecutionEngine` across the branch: every hit is either inside `execution/async_engine.py` itself, the `try`/`except ImportError` re-export in `execution/__init__.py` (which only makes the name importable, calls nothing), or the test suite. No production caller was found by this independent check either. Priority is therefore P1/latent, matching the master register, not P0: this is not a confirmed-live defect, it is an unsafe class fitted with no current wiring, which can change the moment something starts importing it.

**Six lifecycle defects, each re-read in execution/async_engine.py:**

1. `submit_order()` wraps `self._submit_to_venue(order, venue)` in `asyncio.wait_for(..., timeout=2.0)`; on `TimeoutError` it sets `order.status = OrderStatus.REJECTED` and retries on `_get_backup_venue(venue)` if one exists. A timeout proves nothing about whether the primary venue received or filled the order — treating it as REJECTED and resubmitting the same order elsewhere risks a double submission with no idempotency key shared across venues.

2. `modify_order()` does `async with self.order_locks[order_id]:` and then, inside that block, `await self.cancel_order(order_id)` — which itself opens `async with self.order_locks[order_id]:`. `order_locks` holds plain `asyncio.Lock` instances, which are not reentrant, so this is a same-task deadlock on every call to `modify_order`, not merely a race.

3. `cancel_order()` sets `order.status = OrderStatus.CANCELLED` immediately after `await self._rate_limited_request(venue, "cancel", order_id)` returns without exception, with no inspection of a normalized broker cancel outcome (CONFIRMED/REFUSED/UNKNOWN) and no check for fills that raced the cancel.

4. `_monitor_fills()` polls `get_fills` in a loop and passes every row returned to `_apply_fill()` each time, with no execution-id or cursor-based dedupe visible in the method; a fill the venue returns on two successive polls is applied twice.

5. The monitor loop's exit condition (`order.status in (FILLED, CANCELLED, REJECTED)`) correctly does NOT include `PARTIAL_FILL`, so partial fills keep being monitored rather than ending monitoring early — the master register's framing ("partial fill monitoring continues") describes correct behaviour, not a defect in isolation; the defect is that defect 4's unguarded re-application runs on every one of those continued polls.

6. `get_positions()` iterates venues, and on a per-venue exception from `_rate_limited_request(venue, "get_positions")` logs the failure and continues to the next venue; it then updates `self._position_cache_time` and returns the positions successfully fetched from the REMAINING venues as `list[dict]`, with no field or exception marking the aggregate as partial/degraded. A caller of `get_positions()` cannot tell a complete multi-venue book from one missing an entire venue's exposure.
- **Write this test first** Six tests against the real (unmocked, in-process fake-broker) AsyncExecutionEngine methods, each red on the current code: (1) a venue submission that raises TimeoutError resubmits only after confirming the primary venue's order is not live, not immediately on timeout; (2) calling modify_order() on a pending order completes within a short timeout bound instead of deadlocking; (3) cancel_order() reads a structured broker cancel outcome (not just absence-of-exception) before setting CANCELLED; (4) feeding the same fill row to two successive _monitor_fills polls applies it once, not twice; (5) is the existing positive control that PARTIAL_FILL keeps the monitor running (kept, not rewritten — the defect is in what happens during that continued monitoring, not the continuation itself); (6) get_positions() with one venue raising returns a result that is distinguishable (a flag, an exception, or a reported-degraded field) from a result where every venue answered.
- **Verify** `python3 scripts/correction_register.py --id ASYNC-EXEC-ENGINE-UNSAFE-LIFECYCLE`
- **Skills** `verification-before-completion`, `hopefx-dead-controls`, `systematic-debugging`
- **Full evidence** docs/HOPEFX_MASTER_PROJECT_REGISTER.md section 12.3, "Execution-path deep-dive — 2026-11-24"; independently re-read in this pass against claude/brave-hamilton-f9ih9s at execution/async_engine.py and execution/__init__.py, plus a repository-wide `git grep AsyncExecutionEngine` this session to re-check reachability

#### EXEC-ACCOUNTING-NOT-ONE-TRANSACTION · The canonical live route (HopeFXEngine -> ExecutionEngine) does not post confirmed fills through the same atomic ledger boundary TradeExecutor uses, and its Redis persistence is constructed with no client to persist through

- **Priority** OPEN · **Area** Execution
- **Measured now** execution/trade_executor.py calls finance.fill_posting.record_fill_in_one_transaction for its confirmed fills, but execution/engine.py's _handle_fill_success (the canonical HopeFXEngine -> ExecutionEngine route) never references fill_posting or record_fill_in_one_transaction — it only runs individually-non-fatal Redis/TCA/paper-clock/callback side-effects. hopefx_engine.py constructs that ExecutionEngine with no redis_client argument, so the one persistence side-effect this path does attempt has no client to persist through. A confirmed broker fill on the main live route updates in-memory OMS/position state and emits events, but is not posted through the same atomic ledger boundary TradeExecutor uses, and a ledger-post failure on this route has no explicit unresolved-accounting marker equivalent to TradeExecutor's AccountingState.
- **Fix** `execution/trade_executor.py` calls `finance.fill_posting.record_fill_in_one_transaction()` for its confirmed open/close fills and returns an explicit `AccountingState`, so a ledger-post failure there is a surfaced, unresolved financial exception rather than a silently-dropped one.

The main live route does not share that boundary. `execution/engine.py::_handle_fill_success` runs Redis persistence, TCA recording, paper-clock fill recording and callback notification in a loop where each step's failure is caught and logged as non-fatal — nowhere in that function, or anywhere else in `execution/engine.py`, is `fill_posting` or `record_fill_in_one_transaction` referenced. A confirmed broker fill on this route updates in-memory OMS/position state and emits events, but is never posted through the atomic trade/ledger boundary, and there is no `AccountingState`-equivalent marker distinguishing 'booked' from 'confirmed but not yet posted' on this path.

The one persistence side-effect this route does attempt (`_persist_to_redis`) is also structurally hollow in the default construction: `hopefx_engine.py:547` constructs `ExecutionEngine(broker_manager=self._broker, risk_manager=self._risk_manager, position_manager=self._position_tracker)` with no `redis_client` argument, and `ExecutionEngine.__init__` defaults `redis_client: Any = None`. So even the non-fatal Redis write this route attempts has, by default, no client to write through — it is not merely non-fatal on failure, it has nothing configured to fail against in the first place.
- **Write this test first** A test that drives a confirmed fill through ExecutionEngine (constructed the way HopeFXEngine.start() constructs it, i.e. with no redis_client) and asserts finance.fill_posting.record_fill_in_one_transaction was called exactly once with the fill's symbol/side/quantity/price — must fail on the current code, because nothing calls it on this path. A second test asserting that a ledger-post failure on this route produces an explicit unresolved-accounting state the caller can observe (mirroring TradeExecutor's AccountingState) rather than only a logged warning — must fail on the current code.
- **Verify** `python3 scripts/correction_register.py --id EXEC-ACCOUNTING-NOT-ONE-TRANSACTION`
- **Skills** `verification-before-completion`, `hopefx-money-precision`, `hopefx-dead-controls`
- **Full evidence** docs/HOPEFX_MASTER_PROJECT_REGISTER.md section 12.2, "Execution-path deep-dive — 2026-11-24"; independently re-read in this pass against claude/brave-hamilton-f9ih9s at execution/trade_executor.py, finance/fill_posting.py, execution/engine.py and hopefx_engine.py

#### LIVE-EXEC-AUTH-GAPS · ExecutionEngine's durable risk-decision contract is opt-in and its direct-broker fallback uses a separate, narrower authorization gate; the historical price-enrichment identity reset has been repaired locally

- **Priority** OPEN · **Area** Execution
- **Measured now** hopefx_engine.py: `_execution_binding_is_safe()` returns True unconditionally for live mode and the direct-broker/SmartRouter fallback remains reachable after engine initialization failure. That fallback has a separate, narrower authorization gate, not the same durable-decision and intent-journal contract. In execution/engine.py, durable-decision enforcement remains opt-in via `EXECUTION_REQUIRE_RISK_DECISION`; the earlier clone-omission marker no longer matches; clone behavior is not measured here.
- **Fix** Local update: `_clone_request_with_price` now uses `dataclasses.replace` and preserves decision_id, approval_token and account_id in focused fake-feed tests. This corrects the historical clone-reset defect in point 3 below; the point remains as history, not a claim about current behavior. The fallback and opt-in durable check remain open. A direct fallback send requires a clean enforce-mode token verdict. For a ranked SmartRouter chain that can reach a live venue, the router now consumes an in-process bound token and requires a decision ID even in monitor/off modes; it freezes venue references and sends a separate top-level request mapping to each venue. Paper-only chains retain their existing mode behavior. An automated reversal checks the proposed opening before closing an opposite position; this is non-consuming and is not an atomic close-and-open authorization. Canonical root execution now refuses an absent or mismatched executor broker, passes the executor's actual broker to standing limits and rechecks object identities after that asynchronous check; a later broker mutation remains possible. The execution engine now treats unrecognized or unreadable brokers as live for the live-confirmation guard instead of trusting names or `paper_trading` flags; a paper-class or manager claim is not venue attestation. When enabled, the durable check requires matching nonempty account fields and an explicit True validity result; this does not bind the account to the broker. Risk enforcement also now requires literal affirmative validator responses and a nonempty persisted decision ID; it does not retry a validator after an internal `TypeError`. The durable token is not verified, and no live broker order was tested.

The original deep dive recorded three source-confirmed gaps in the main HopeFXEngine -> ExecutionEngine live route, each re-read rather than transcribed.

**1. The direct-broker fallback is reachable in live mode with no re-check.** `hopefx_engine.py:1585-1588` — `_execution_binding_is_safe()` returns `True` unconditionally when `self.trading_mode == "live"`, with only the comment "Existing live authorization and risk gates still apply" to justify it. Those gates are the ones described in points 2 and 3 below, and they are not actually enforced by default, so the comment describes a contract that is opt-in, not one that holds. Separately, `hopefx_engine.py:557-562` — `start()` catches any exception constructing `ExecutionEngine` and sets `self._execution_engine = None` rather than refusing to start; `_execute_decision` then falls through to the SmartRouter/direct-broker path. **Correction to the master register's framing, found while re-reading this fallback end to end**: that path is NOT unauthorized. `invariants.enforcement.enforce_order_authorization` (fix F0-04G, `hopefx_engine.py:1990-1994`) runs on it whenever SmartRouter is not used, checking the `risk_approval_token` and `decision_id` the risk manager attached when it sized the order, and refuses on any check failure or exception. So the fallback is not an authorization bypass. What it still lacks, confirmed by the same read, is ExecutionEngine's OWN contract: no durable risk-DECISION record (points 2-3 below are specific to `execution/engine.py`'s separate mechanism, not this one), no pre-submit intent journal equivalent to `TradeExecutor._journal_intent`, and no atomic fill/ledger posting boundary (see EXEC-ACCOUNTING-NOT-ONE-TRANSACTION). The fallback is authorized by a different, narrower gate than the canonical route provides, which is a gap in CONSISTENCY — two paths to the broker, two different authorization contracts — not an unauthorized path.

**Correction to point 1:** the claim above that the fallback was not an authorization bypass was too broad. In monitor/off mode the invariant facade could allow an unverified direct or SmartRouter send, and an internal checker error could also fail open. The direct-send check now refuses those results and the SmartRouter live-capable chain consumes a token independently of the facade. Automated reversal checks the opening authorization before an opposite-position close, without consuming it, but this check and the eventual broker calls are not atomic.

**2. The durable risk-decision check defaults to bypassed.** `execution/engine.py:905` — `_require_durable_authorisation` returns `None` (no block) unless the environment variable `EXECUTION_REQUIRE_RISK_DECISION` is explicitly set to one of `{"1", "true", "yes"}` (case-insensitive). Its absence or any other value is treated as enforcement being off. Nothing in `hopefx_engine.py`'s request construction sets this variable or otherwise guarantees it is on in live mode.

**3. Historical: price-enriched clones silently reset the approval identity — a different failure mode than the master register's framing, not the one it states.** `execution/engine.py:780-795` — `_clone_request_with_price` rebuilds the `ExecutionRequest` and does not pass through `decision_id`, `approval_token` or `account_id`. The master register (section 12.1, row 4) frames this as the price-enrichment path dropping the approval fields, which could read as a bypass. Having read `ExecutionRequest`'s definition: those three fields default to the empty string (`decision_id: str = ""`, etc.), so the clone does not merely omit them — it resets them to the unapproved default on every price-enriched order, regardless of what the original request held. **Today, with EXECUTION_REQUIRE_RISK_DECISION unset (the default), this has no live effect because the whole check is skipped per point 2.** The real risk is forward-looking: if point 2 is ever turned on without this being fixed first, every price-enriched order would wrongly be treated as having no decision and be BLOCKED, including orders that were genuinely approved — a fail-closed but wrong-reason refusal on legitimate orders, not a bypass of an already-approved one. Both the bypass (point 2) and this reset (point 3) need fixing together, or turning on point 2 alone will look like 'risk enforcement now blocks everything' and invite loosening it back to opt-in.
- **Write this test first** The regression in tests/unit/test_execution_price_enrichment_preserves_authority.py constructs an ExecutionRequest carrying decision_id/approval_token/account_id and checks those fields through fake price-enrichment paths. A second test that sets EXECUTION_REQUIRE_RISK_DECISION=true, submits a request with no decision_id, and asserts it is refused — must currently PASS, proving the opt-in mechanism itself works and the defect is the default, not the check. A third test asserting _execution_binding_is_safe() in live mode consults something more than a hardcoded True — for example that it is False when the live risk-decision requirement is unset, or when the canonical ExecutionEngine is unavailable (self._execution_engine is None) — must fail on the current code, which returns True in both cases.
- **Verify** `python3 scripts/correction_register.py --id LIVE-EXEC-AUTH-GAPS`
- **Skills** `verification-before-completion`, `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** docs/HOPEFX_MASTER_PROJECT_REGISTER.md section 12.1, "Execution-path deep-dive — 2026-11-24"; independently re-read in this pass against claude/brave-hamilton-f9ih9s at hopefx_engine.py and execution/engine.py
#### NO-SERVABLE-MODEL-UNDER-CURRENT-FEATURE-SET · Every model artifact predates the current feature set, so nothing in the repository can be scored

- **Priority** OPEN · **Area** ML
- **Measured now** no artifact declares feature_set_version=2; the served model was fitted on 193 features and ml/feature_set.py refuses it (it consumes removed columns inst_poc/inst_vah/inst_val). Nothing in the repository can be scored.
- **Fix** Building a paper campaign surfaced this: the model cannot be fed.

`scripts/run_paper_evidence_campaign.py` first used `build_advanced_features` and got "The feature names should match those that were passed during fit": the served model was fitted on **193** features and that builder produces **100**. Switching to the training builder (`build_inference_features` -> `build_extended_features_with_data_layer`) produced **230**, of which the model's 193 are all present except `inst_poc`, `inst_vah`, `inst_val`.

Those three are not an oversight. `ml/feature_set.py` records feature set 2 as having **removed** them (D4: raw price levels, |corr(close)| > 0.9, replaced by ATR distances) and **redefined** ten others, including `dist_to_swing_high`/`dist_to_swing_low`/`breakout_high`/`breakout_low` where a fractal swing was used from the bar it formed, five bars before it could be confirmed. The served artifact `xgb_horizon5_v3` carries no feature-set stamp, so it is version 1, consumes all three removed columns and at least four redefined ones, and `assert_feature_set_compatible` refuses it.

That refusal is CORRECT and is wired into every scorer (`ml/live_inference.py:686`, `ml/advanced_predictor.py:641` and `:1057`, `ml/continuous_learning.py:2011`). The consequence is the finding: no artifact on disk is stamped at feature set 2, so no artifact can be scored, so there is no inference path at all. The platform does not have a weak model; it has no usable one.

This is why the paper-evidence campaign cannot accumulate a single trade. It is not a sampling problem and it is not a threshold problem — 600 trades is unreachable until a model is trained on the current feature set.

Deliberately NOT repaired here. Zero-filling the three missing columns, or pinning the builder to the old definitions, would each make the pipeline run again and each would feed the model values it was never trained on — turning a loud refusal into a quiet number that describes nothing. The repair is a retrain, and a retrain must clear the promotion gate on its own measurements; that is an owner decision about compute and expectation, not a patch.
- **Write this test first** RETRAIN DONE, MODEL STILL NOT PROMOTABLE. `xgb_horizon5_fs2` was trained on the frozen dataset with the current builder and is stamped feature set 2, so it IS scorable — the inference path exists again for the first time. It does not earn promotion: OOS accuracy 0.5876 against the window's own always-majority baseline 0.5862 (+0.0014, about 0.07 standard errors at SE 0.0189), and AUC 0.525 whose 95% lower bound of roughly 0.482 includes chance. Registered as `staging`, paper-served only, with those numbers in its notes.

The campaign now runs end to end: 83 realised paper trades over the 764-bar out-of-sample window 2023-10-24 onward, win rate 0.5904. Validated against `validate_trade_evidence` and refused for exactly one reason — 83 < 600. That is now a pure sample-size limit at 0.1086 trades per bar, needing about 5,500 bars, and it is the only thing between this repository and a real Gate D evaluation. Running that longer window is the next step; no further code change is needed to unblock it.

Two defects were found and fixed in the campaign itself on the way: `place_order` was being passed the strings "buy"/"market" rather than OrderSide/OrderType enums, which does not raise — the strings land in **kwargs, the position never opens, and the run reports zero trades with no error anywhere; and `PaperTradingBroker.connect()` restores 155 closed trades from persisted Redis history, which the campaign would have claimed as its own evidence. Both are exactly the class of silently-wrong result this work exists to remove.
- **Verify** `python3 -c "from ml.feature_set import assert_feature_set_compatible as a; from ml.model_registry import ModelRegistry as R; a(R().load_model('xgb_horizon5_v3'))"`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — found while building the paper-evidence campaign; the blocker is real, not a campaign bug

#### CI-GATES-NEVER-RAN · All 24 CI gate jobs fail before executing a single step; no runner is ever assigned

- **Priority** OWNER · **Area** CI
- **Measured now** run 47829149412 (Docker Compose Smoke Test) concluded 'failure' with 1 job(s), ZERO steps executed and no runner assigned — jobs never reached a machine. This is runner/billing provisioning, not a workflow defect: the YAML is valid or no run would exist. Needs the self-hosted runner from docs/runbooks/ci-self-hosted-runner.md (labels self-hosted,linux,x64,hopefx).
- **Outside world** this status was read outside the repository when the document was written: the probe reads GitHub's three most recent workflow runs through `gh`: the answer moves whenever a run is created, and a runner without a GitHub token cannot read it at all. `--check` does not re-verify it; it judges the row at the status recorded here and prints a NOTE whenever it measures another
- **Fix** This is F95 measured precisely. F95 said GitHub Actions 'does not run'. It does create runs: pushes to `main` and the scheduled workflows produce them, and the recent ones sit in `queued` for hours. The ones that DO complete — every scheduled workflow, and `Tests` on the branches its `on.push.branches` allowlist admits — conclude `failure` in **3-4 seconds**. Reading the jobs API gives the reason: each job has `conclusion: failure`, **zero steps**, and an empty `runner_name`. Nothing was ever assigned a machine. The failure is therefore between queueing and 'Set up job', which is runner/billing provisioning, not a workflow defect — a malformed workflow creates no run at all, and all 23 files pin their actions by SHA and name `ubuntu-latest`. A second, independent defect surfaced while measuring this: the branch allowlists in `ci.yml` (`main, develop, manus/phase3-integrated`) and `tests.yml` (`main, develop, copilot/**, claude/**`) admit no `arena/**` or `agent/**` branch, so a feature branch can be pushed indefinitely and trigger nothing. CONFIRMED WITH THE PROVIDER'S OWN WORDS 2026-11-14: the check-run annotation on a failing job reads `The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section in your settings`. Run history across all workflows: 62 failure, 37 cancelled, 1 in progress, **zero successes, ever**. That is the whole of F95 — it is an account state, not a code defect, and no commit can close it. Neither can be closed from inside the repository: the runner needs a machine and a billing state, which is the owner's. `docs/runbooks/ci-self-hosted-runner.md` provisions the one the earlier owner decision chose; `scripts/ci/runner_preflight.py` checks a candidate box against the runbook's minimums before it registers, because a 2 vCPU box picks the job up and then times out ninety minutes later looking like flaky tests. THREE of the four causes are now fixed and measurable. (3) The branch allowlists: ci.yml and tests.yml were corrected 2026-11-14 (owner decision), and gates-self-hosted.yml and scale-concurrency.yml on 2026-11-17 — each had been pinned to a single arena branch that no longer exists, so the one workflow that PROVES the gates ran on a machine was skipped on every feature branch, and a skipped run leaves no red check to read. Verified after the fix: run 44026315700 (Gates (self-hosted)) now appears on this branch and sits `queued`, which is the correct signature of the one remaining cause. (1) and (2): pushing to this branch produced the first runs it had ever had — run 44008919506 (CI, 10 jobs) and run 44008919462 (Tests, 25 jobs). Both then failed identically: **35 jobs, 0 steps executed, no runner assigned**. So the remaining cause is isolated to one thing and it is not in this repository: no machine is ever offered for these jobs. Recording that precisely matters, because 'Actions does not run' invited fixes to the workflows, and the workflows are correct — now measured on every branch rather than on main alone. **Re-measured 2026-11-14 on the current HEAD**: runs 44071650287 (CI, 10 jobs) and 44071650244 (Tests, 25 jobs), plus an earlier pair 44071151021/44071150948 — 35 jobs total, **0 steps executed, 0 with a runner_name**. The workflows trigger correctly on this branch, every job is created, and not one reaches a machine. So the single remaining cause is runner/billing provisioning, and it is outside this repository. The `gates-self-hosted` run sits `queued` with runner `NONE`.

**ROOT CAUSE NAMED BY GITHUB, 2026-11-14** (owner decision: document it precisely rather than build a substitute). `gh run view 44249847174` prints the annotation verbatim:

> The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section in your settings

That closes the question of whether any repository change could fix it: no. Every job in that run — frontend, dependency-scan, the deployment-evidence guard, both test matrices, typecheck, pre-commit, build-cpp-shim — concluded `failure` in 2-4 seconds with zero steps, and `e2e` / the evidence job were skipped. The workflows are correct and trigger correctly; the account cannot pay for a machine.

Deliberately NOT done, and why: a local 'CI equivalent' was considered and rejected. It would run on a different machine with no isolation, so a green result from it is not a CI result and must never be reported as one — and the gates already run locally via `scripts/ci/gate_sweep.py`, which is where their evidence actually comes from today. Adding a second runner that reports the same number under a better name would make the status look better without making it true.
- **Write this test first** `A `gates-self-hosted` run whose summary names the machine that ran it`, plus one green `Tests` run on a feature branch. Until then every gate result in this register is a local result.
- **Verify** `python scripts/correction_register.py --id CI-GATES-NEVER-RAN`
- **Skills** `verification-before-completion`
- **Full evidence** P2-9, 2026-11-14 — `gh run list` plus the jobs API on the live workflow history

#### APPROVAL-TOKEN-READ-THEN-DELETED-AND-ITS-STORE-FAILURES-SWALLOWED · The nucleus approval ladder promises single-use tokens with an atomic get-and-delete, but the durable path is get() then delete(), and a failed write of the record is swallowed - one human approval can authorise two executions

- **Priority** P1 · **Area** Safety
- **Measured now** a failed approval write is still not visible where it happened - the store swallows it or the route ignores the outcome, so an unrecorded approval surfaces at execution time as `Approval token not found`
- **Fix** The store has two paths. On Redis, `_consume_approval` issues one `GETDEL`, which is atomic and single-use as claimed. On the ConfigStore/DB path it issues a `get()` and a `delete()` - two statements, no lock, no transaction - and `_load_approval_store` reads an index that another worker can rewrite in between. A two-thread probe against a store with the real method shapes returned the record to 2 of 2 workers, so the comment above the function (the first delete wins, the second finds nothing) and the docstring (this prevents a race condition where two requests could both use the same approval token) describe a guarantee the code does not implement, on the path that is configured when Redis is absent. The second half is why this is hard to notice in production: `_save_approval_store` wraps its write in `except Exception: pass`, and `core/config_store.py` returns False rather than raising when the DB write fails - so the approval is lost at issue time and only surfaces minutes later as `Approval token not found`, indistinguishable from someone forging a token. Fix on the durable path with one atomic statement (Redis `GETDEL`, or `SELECT ... FOR UPDATE` / `DELETE ... RETURNING`), and make the write failure visible at the route that caused it (503 naming the store, not a silent pass).
- **Write this test first** Write the double-consume probe as the test before touching the code: two threads calling `_consume_approval` for the same token through a ConfigStore-shaped store must yield exactly one record, asserted as `len(got) == 1` with the surviving worker's dispatch recorded - the positive control being that the same race on a Redis-shaped store already passes. Then assert the durability failure at the route: with the store's `set` made to fail, POST /api/nucleus/authority/approval must not answer 200 with a token nobody can redeem.
- **Verify** `python -m pytest tests/integration/test_authority_ladder_routes.py -q`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`
- **Full evidence** This session, 2026-11-18 - found while writing the first route-level tests for GET /api/nucleus/authority, POST /api/nucleus/authority/approval and POST /api/nucleus/authority/execute, which had no citing tests at all

#### ENHANCED-PREDICTOR-LOG-RETURNS-ARE-NDARRAYS · enhanced_ml_predictor.py turns log returns into an ndarray and then calls .rolling on them

- **Priority** P1 · **Area** ML
- **Measured now** 3 site(s) still wrap np.log(...) in np.nan_to_num, which returns an ndarray
- **Fix** Three sites replaced `np.log(a / b).fillna(0.0)` with `np.nan_to_num(np.log(a / b), nan=0.0)`, which returns an ndarray, so the following `.rolling(...)` raises AttributeError, hidden from mypy by `type: ignore[attr-defined]`. The fix is prepared as `docs/audit/evidence/enhanced_ml_predictor_ndarray_fix_2026-11-19.md` (`pd.Series(np.log(a / b), index=a.index).fillna(0.0)`). It is parked, not applied: the per-module coverage hook holds this 2,075-line module at 44%, so landing even a three-line fix first needs real tests taking it past 80%. Post-merge task.
- **Write this test first** A test that runs the Parkinson / Garman-Klass volatility path of enhanced_ml_predictor.py on a small OHLC frame and asserts a finite Series — it raises AttributeError today.
- **Verify** `python scripts/correction_register.py --id ENHANCED-PREDICTOR-LOG-RETURNS-ARE-NDARRAYS`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** Consolidation 2026-11-19 — same mypy-sweep defect (97108ffcf) fixed in 68027b676 and cb40ede15

#### F240 · No prospective forward-paper campaign existed; every figure came from replay

- **Priority** P1 · **Area** Evidence
- **Measured now** the runner exists and cannot manufacture evidence, but it has observed 0 bars in 0.000 days. The 600-trade / 30-day forward-paper requirement is STARTED AND UNMET; only real elapsed time can change it, and no code change may be presented as progress on it.
- **Fix** STARTED, DELIBERATELY UNMET. `scripts/run_forward_paper_campaign.py` advances a clock, asks the live feed for the bar that has just closed, and records. It is built so it CANNOT manufacture evidence: it refuses a bar that is not newer than the last one seen, a bar dated in the future, and a bar predating the campaign start; with no live feed it records nothing rather than borrowing the frozen CSV; and its day count comes from wall-clock time, not from bar count. First run: 0 trades, 0.000 days.
- **Write this test first** Tests that pin the three time refusals, the no-CSV-fallback rule, and that 700 trades over 2 days still does not pass a 30-day bar. Mutation-verified: removing the refusals fails three, and deriving days from the bar count fails another.
- **Verify** `python3 scripts/correction_register.py --id F240`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** The external review's central evidence-limitation finding: the 82 committed trades are HISTORICAL REPLAY. The broker opened and closed them at recorded prices, so they are real paper trades, but the bars were already known when the run started. A strategy selected by looking at a window is not tested by being replayed over that same window, and no amount of re-running the campaign converts one into a forward test. The release checklist asks for >=30 days and 200+ trades of forward paper; nothing in the repository could produce it.

#### F246 · The calibration step turned a classifier into a constant, and nothing measured it

- **Priority** P1 · **Area** ML validity
- **Measured now** no A/B report is committed, so the outcome is unmeasured
- **Fix** Done, and the fix is not the one the diagnosis first suggested. Contiguous expanding-window folds replaced the shuffled ones, per-fold maps are now reported, and a guard refuses any calibrated vector whose fold floor is >= 0.5 or whose distinct-value count collapses, falling back to the raw probabilities and recording which branch ran. That guard turned out to be the load-bearing part: re-running with temporal folds STILL produced a 0.531 floor, because the floor is intrinsic to isotonic regression under weak signal and not an artifact of shuffling. Result on the frozen artifact: up-share 0.974 -> **0.553**, distinct 18 -> **756**, prediction health OK. The model is now a classifier. Acceptance criteria committed BEFORE the run in `docs/audit/CALIBRATION-FIX-ACCEPTANCE-CRITERIA.md`, separating 'became a classifier' (A1-A4, all pass) from 'has edge' (P1-P3). P1 FAILS: lift is -0.53 pp, so `ml_beats_baseline` is false and nothing is promoted. Gate M now passes on economics only, and its own message says that is a regression guard rather than evidence of edge. Gate D still fails on absent realized-trade evidence. Live trading remains NO-GO.
- **Write this test first** Tests that folds are contiguous and expanding, that no calibration index precedes a training index, that a 0.5-floor map forces the raw branch, that a collapsing map is refused separately from the floor case, and a source guard that ab_baseline still routes its metrics through the calibrator. Mutation-verified five ways.
- **Verify** `python3 scripts/correction_register.py --id F246`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** The defect diagnosed in `docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md` and re-confirmed today by reading the committed artifact directly: `CalibratedClassifierCV(cv=3)` fitted three isotonic maps, and fold 0's `y_thresholds_` were exactly `[0.500000, 0.666667]`. That map cannot emit a probability below one half, so averaging it with its siblings floored the ensemble above 0.5 for essentially every input. Measured consequence: the shipped model answers 'up' for **78%** of 2,000 rows of pure random noise and for **97.4%** of out-of-sample bars with only **18 distinct probabilities across 756 bars**. It is not a weak model, it is a constant. `CalibratedClassifierCV`'s default `cv=3` is also a SHUFFLED KFold applied to ordered, autocorrelated daily bars, so a fold can calibrate on bars that sit in the future of its own validation bars.

#### GATES-UNOBSERVED · Five gates failed on the tree they gated and nothing had ever run them

- **Priority** P1 · **Area** CI
- **Measured now** 2 of 21 runnable gate(s) fail: gate_d_model_accuracy, gate_m_ml_edge (sweep recorded 2026-12-07T02:51:06.926250+00:00). The gates are the repository's own definition of done, so this is reported rather than waived.
- **Fix** Because CI has never run (CI-GATES-NEVER-RAN), the gates had been validated by reading them. Running the identical scripts locally found five genuine failures plus one of my own. (a) `gate_a_auth_coverage`: `api/web_vitals.py`'s two report routes are unauthenticated beacons; owner decision 2026-11-14 exempted them in `KNOWN_PUBLIC` with the reasoning recorded there — a beacon must survive an expired session, it writes to a bounded deque, and it cannot read anything back. (b) `gate_b_env_consistency`: `LANGFUSE_SALT_KEY` is interpolated into the langfuse container and was undocumented; added with a note that compose's default `change-me-in-production` is a real value shaped like a placeholder. (c) `gate_broken_imports` found three: `finance/reconciliation.py` imported `get_state` from `core.startup_factories` (the accessor is `core.app_state.get_app_state`), and `tests/unit/test_risk_enforcement_routes.py` imported `Gateway` from `api.gateway` (the class is `APIGateway`) inside a helper NOTHING CALLED — so the only assertion about the gateway order route was a grep for two strings, and an engaged kill switch had never been shown to stop an order. That helper now builds a real `APIGateway`, and two tests drive a signed token through the route to prove a kill switch and an unreachable gate both refuse with 503. (d) the same file's fourth finding was mine: `ai/awareness/watchers.py:577` imported `get_health_summary` from `api.health`, which does not exist, inside `except Exception: return None` — so the watcher whose job is to notice a failing component was itself a failing check nobody could notice, and the module's own 'unmeasured is not a finding' rule made that look correct. It now reads `_run_all_checks()` (driven on a private loop when one is already running) and returns the measured answer. (e) `gate_g_import_discipline`: `local_price_feed.py` imported `data_layer.types` directly when `data_layer.orchestrator` re-exports the same names. (f) `gate_package_ownership`: one `core -> finance` edge wired the reconciliation startup task; owner decision 2026-11-14 chose the refactor over the exemption, so `core` now declares a late-bound hook table and `finance/__init__.py` registers the loop into it, putting the dependency the direction the register allows. `app.py` registers the hooks before building the registry, because EVERY finance import in `execution/` and `api/` is function-local — on a cold start nothing had loaded finance, and the fail-closed hook would have disabled the reconciliation loop it was protecting. Proved live: `[OK] financial_reconciliation 1 ms` then `Reconciliation: clean for account=paper broker=PaperTradingBroker`. The one gate still failing is `gate_d_model_accuracy`.

**CORRECTED 2026-11-18 — the paragraph this replaces was stale.** It said the gate failed because `registry.json`'s `active_version` named sha256 dc7454d8, whose file `advanced_oos.dc7454d8b0ca.pkl` was NOT tracked by git, while the tracked `advanced_oos.pkl` hashed 900b33a9. Re-measured: `advanced_oos.dc7454d8b0ca.pkl` IS tracked, its bytes DO hash to `dc7454d8b0ca…`, `advanced_oos.pkl` no longer exists in the tree, and `ml/saved_models/current.pkl` is a symlink to the dc7454d8 artifact. The provenance disagreement that paragraph described has been resolved and MODEL-PROVENANCE-DISAGREES is FIXED; citing it here would have been this register's own failure mode, an explanation that outlived the thing it explained.

Gate D's actual cause, quoted from its output: `[1] active model 'xgb_horizon5_v3' has sharpe_gate_passed=False (sharpe=0.6822, n_trades=752)`, `[2] Sharpe=0.6822 < required 1.0`, `[3] trade evidence is a 'reconstructed_from_oos_probabilities', not a record of realised trades`. Causes [1] and [2] are one measurement under the promotion gate's hardcoded annualisation factor of 10 rather than sqrt(252), which is ANNUALISATION-DECIDES-PROMOTION: the convention alone moves it from 0.6822 (fail) to 1.0830 (pass). Cause [3] needs 600 realised trades and has 82, which is F240. So the gate is not red because anything is broken — it is red because a modelled number is not an executed one, and the gate is right to say so. It stays red until that evidence exists, which no commit can supply.
- **Write this test first** Run all 20 gate scripts locally and assert zero exit 1; the two that exit 2 need arguments and are excluded. Independence is proved by the reconciliation tests, which fail if the hook is not registered (eagerly, not as an unretrieved task exception).
- **Verify** `python scripts/correction_register.py --id GATES-UNOBSERVED`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** P2-9, 2026-11-14 — all 20 `scripts/ci/gate_*.py` executed against this commit

#### SUPERADMIN-AFFILIATE-TABLE-FABRICATES-ZEROS · The payout-exposure table answers a missing ledger row with $0

- **Priority** P1 · **Area** Money
- **Measured now** 4 coercion(s) in api/billing.py answer a missing metrics row with 0 (e.g. `"referrals": metrics.total_referrals if metrics else 0,`), and the pending column a superadmin sums from these rows is therefore a count of who has a ledger row, not of who is owed money
- **Fix** `api/billing.py::get_affiliate_stats` builds each top-affiliate row with `x if metrics else 0` for referrals, conversions, commission_earned and commission_pending, so an affiliate whose metrics row is missing is indistinguishable from one who earned nothing — and the panel's pending column is summed from those rows, which turns "the ledger had no reading" into "nobody is owed anything". The headline `commissions_pending` has the same shape from the other side: it is a `sum()` over affiliates that happen to carry `paid_commissions`, and an empty sum is printed as 0.0. Fixing it is a three-file change on purpose: `frontend/src/pages/superadmin/types.ts` types all four fields `number`, and `FinancialSection.tsx` calls `a.referrals.toLocaleString()`, which throws on null — so a server-only fix trades a wrong number for a blank panel, which is why this entry names the type and the renderer as part of the repair rather than as follow-up.
- **Write this test first** a test that an affiliate with no metrics row reports nulls, not zeros, and the sibling test that an affiliate with a measured 0 still reports 0 — plus the frontend test that the row renders an em dash rather than throwing, since `toLocaleString` on null is the failure this fix would otherwise introduce
- **Verify** `python scripts/correction_register.py --id SUPERADMIN-AFFILIATE-TABLE-FABRICATES-ZEROS`
- **Skills** `hopefx-money-precision`, `hopefx-dead-controls`, `ui-ux-pro-max`
- **Full evidence** Found while repairing the affiliate page's `?? 0` fallback: the same coercion sits one layer up, in the aggregate a superadmin reads to judge what the platform owes

#### TEST-QUALITY-WEAK-ASSERTIONS-BACKLOG · Assertions that cannot fail, across a suite large enough to look like coverage

- **Priority** P1 · **Area** Testing
- **Measured now** 1266 weak assertion(s) over 37462 test functions (VACUOUS 826, RANGE-OK-5XX 49, TAUTOLOGY 98, MOCK-ONLY 293); see docs/assurance/WEAK_TEST_REGISTER.md
- **Fix** 890 vacuous test bodies, 81 assertions that accept a 5xx as a pass, 94 tautologies, 297 mock-only, over 32,040 test functions in 1,807 modules. Extend rather than delete: `tests/e2e/test_dashboard_realtime.py::test_ws_live_sends_heartbeat` is a good smoke test that happens to swallow its own exceptions, and the fix is to stop swallowing. The register's credibility has to be protected as carefully as its count — the first pass called a `@pytest.fixture def test_config()` a vacuous test and put `(200, 404)` page checks in the same bin as `(200, 503)` refusals, and both errors were fixed in the rule, not in the output file.
- **Write this test first** `tests/integration/test_test_quality_ratchet.py` already exists and holds the ceiling: it fails if any class grows, if a file this programme wrote gains a weak assertion, if a waiver stops describing a real finding, or if the artifact disagrees with the tree
- **Verify** `python scripts/audit_test_quality.py --self-test && python scripts/audit_test_quality.py --worst 10`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** Counted by `scripts/audit_test_quality.py` after the route repairs, when it became clear that a green `tests/integration` (802 passed, 9 skipped) was not the same statement as "the routes are tested"

#### UNRECONCILED-FILL-BLOCK-BYPASSABLE · The unknown-price fill block guards TradeExecutor.execute_signal only; other order paths do not consult it

- **Priority** P1 · **Area** Execution
- **Measured now** only TradeExecutor.execute_signal reads PositionTracker.unreconciled_fills(); these order paths never consult it: risk/pre_trade_gate.py, api/trading.py, core/signal_engine.py, brain/brain.py, execution/advanced_orders.py. Measured by a run: PreTradeGate.check passes a new XAU_USD order with an unknown-price XAU_USD fill tracked (with or without the executor's tracker as its position source) and RiskManager.position_state_unknown() stays (False, '')
- **Fix** `[UNRECONCILED_FILL]` lives in one place: `TradeExecutor.execute_signal` reads `self.position_tracker.unreconciled_fills()`. Measured by a run on the tip: after a priceless confirmed XAU_USD fill, `execute_signal` refuses a new XAU_USD order (broker not called), but `PreTradeGate(...).check(GateOrder('XAU_USD', 'BUY', 0.1, ...))` PASSES with or without the executor's tracker as `position_source`, and `RiskManager.position_state_unknown()` stays `(False, '')`. So every path that places on the deployment's broker without going through `execute_signal` is not refused: `POST /api/trading/orders` (+ `/order`, the hedge route and GraphQL `placeOrder`, all through `api/trading.py::place_order_for_user`, which on a live single-account venue resolves to the shared broker), the signal engine's auto-trade (`core/signal_engine.py::_place_order_and_notify`), `brain/brain.py::HOPEFXBrain._execute_signal`, `core/mcc/master_control.py` and `ai/departments/markets_execution.py` (PreTradeGate only), and the advanced-order manager (`api/advanced_orders.py` -> `execution/advanced_orders.py`). Covered: `api/gateway.py` and `HOPEFXDecisionEngine` (both call `execute_signal`). Not applicable: per-user paper accounts (their own books, which never hold a priceless fill). Not fixed here because it is not one chokepoint: the block's state is an in-memory tracker only the executor holds. Fix: make the per-symbol block a process-wide fact the shared gate reads (e.g. PreTradeGate reading a registry the executor writes, or a per-symbol RiskManager latch), and have `place_order_for_user`, the signal engine, the brain and the advanced-order manager consult it.
- **Write this test first** Failing-test sketch: build TradeExecutor with a broker that fills XAU_USD with no price; then (1) `PreTradeGate(rm, position_source=tracker).check(GateOrder('XAU_USD','BUY',0.1,price=2350.0,stop_loss=2340.0))` must raise TradeBlockedError naming the fill (passes today); (2) `place_order_for_user` for XAU_USD on a non-isolated resolution must refuse with UNRECONCILED_FILL before `_route_to_broker` (reaches the broker today); (3) the same for `_place_order_and_notify` and the advanced-order stop-limit submit.
- **Verify** `python scripts/correction_register.py --id UNRECONCILED-FILL-BLOCK-BYPASSABLE`
- **Skills** `test-driven-development`, `hopefx-dead-controls`, `hopefx-invariants`, `verification-before-completion`
- **Full evidence** Measured 2026-11-26 while building the reconcile route (RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE)

#### CACHED-SERIES-DESCRIBE-HIDES-REPAIR · describe() of the default XAUUSD series does not disclose its 441 reconstructed bars

- **Priority** P2 · **Area** ML
- **Measured now** the default XAUUSD series is data/frozen/XAUUSD_40Y_frozen.csv, which has no <stem>.provenance.json, and describe() reads only that sidecar, so it says nothing about the 441 bars scripts/clamp_ohlc.py reconstructed
- **Fix** `ml.cached_series.load_cached_daily('XAUUSD')` serves `data/frozen/XAUUSD_40Y_frozen.csv`. `CachedSeries.describe()` discloses a repair only from a `<stem>.provenance.json` sidecar; the frozen file has a `.manifest.json` instead, so the line reads like an original series although 441 highs/lows were reconstructed by scripts/clamp_ohlc.py (data/XAUUSD_40Y_clamped.provenance.json, bars_edited 441). Measured 2026-11-26: describe() prints '... 6571 bars ... XAUUSD_40Y_frozen.csv' with no repair flag. Make describe() follow the frozen manifest back to its source's repair record.
- **Write this test first** A test: describe() of load_cached_daily('XAUUSD') contains 'repaired' and the count 441.
- **Verify** `python scripts/correction_register.py --id CACHED-SERIES-DESCRIBE-HIDES-REPAIR`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** Consolidation 2026-11-19 — owner confirmed 2026-11-20 that describe() must disclose the repair

#### CHECK-MODIFY-ORDER-PIP-VALUE-DEFAULTS-DIFFER-BETWEEN-BODIES · `RiskManager.check_modify_order` defaults `pip_value` to 10.0 and delegates to `DrawdownTracker.check_modify`, which defaults it to 1.0 — so a caller that omits the argument is measured ten times differently depending on whether a tracker was constructed

- **Priority** P2 · **Area** Risk
- **Measured now** manager defaults pip_value=10.0 while the tracker it delegates to defaults to 1.0: a caller that omits the argument is measured 10x differently depending on whether a DrawdownTracker exists. `api/trading.py` passes 1.0 explicitly, so the app is unaffected today
- **Fix** Not fixed, because unifying a default changes what a standalone caller sees, which is the same deployment-visible decision as the two environment names for one ceiling recorded against `RISK-MODIFY-CHECK-MEASURED-AGAINST-AN-ENV-CEILING-THE-MANAGER-NEVER-SET`. Nothing in the app is exposed today: `api/trading.py` passes `pip_value=1.0` explicitly, and `test_the_pip_convention_is_stated_rather_than_inherited_from_whichever_body_answers` pins the resulting percentage in the refusal so dropping the argument is a changed number rather than a silent one. The residual risk is a future caller — a script or a second route — that trusts whichever default is nearest, and gets an answer that depends on an unrelated object.
- **Write this test first** Decide one convention. Either make both defaults the normalised 1.0 and audit every caller for a real pip value, or delete the defaults entirely so the question must be answered at every call site. The second is the honest one for a money path and is the one to take to the owner.
- **Verify** `python scripts/correction_register.py --id CHECK-MODIFY-ORDER-PIP-VALUE-DEFAULTS-DIFFER-BETWEEN-BODIES`
- **Skills** `hopefx-invariants`, `verification-before-completion`
- **Full evidence** This session, 2026-11-19 - found writing the route's call and having to choose a number: the manager's default is a forex pip value, the tracker's is the normalised `price distance × units`

#### DEPENDENCY-ADVISORIES-HAVE-NO-RECORDED-DISPOSITION · the repository has no place where a dependency advisory is dispositioned, so the only honest statement about the 8 measured on 2026-11-19 (10 entries over 3 production packages, plus 10 moderate npm dev advisories) is "nobody has decided yet" — and GitHub's Dependabot banner counts 144 alerts on the default branch that nobody here can even enumerate

- **Priority** P2 · **Area** Security
- **Measured now** 5 advisories from the measured snapshot have no recorded disposition: PYSEC-2026-311 (chromadb), PYSEC-2026-3813 (chromadb), PYSEC-2026-3814 (chromadb), PYSEC-2026-3815 (chromadb), PYSEC-2026-1325 (ecdsa)
- **Fix** Measured, not inferred. `ecdsa` (PYSEC-2026-1325, no fix published) is not on the authentication path as this app is configured — `auth/jwt.py:68` and `auth/service.py:312` both set `ALGORITHM = "HS256"`, so no ECDSA signature is verified — and `soupsieve`'s three CVEs disagree with each other on the fix version (two say 3.0.2, one says 4.0.0) while the pin `soupsieve>=2.8.4 # not directly required, pinned by Snyk` permits either. `chromadb` carries four advisories with no published fix, is pinned unbounded as `chromadb>=0.4.0`, and is imported by nothing on the request path — only by `scripts/ci/gate_chroma_embedded_only.py`, whose whole purpose is to keep that store embedded. Frontend production dependencies audit clean (0); the 10 that do not are dev-only. None of that is a disposition: reachability was read from imports and configuration, exploitability needs advisory text from a host this sandbox cannot reach, and an upgrade is a change to a live-money dependency set that the full suite has to answer for. So the document records the numbers, the method, and the fact that PyPI's feed makes them a floor.
- **Write this test first** Write the snapshot and the review table first, every row UNREVIEWED, with the commands and the limits in the same file; then disposition one advisory at a time — each decision naming the version it moves to, the test run that justifies it, or the reason the risk is accepted. The probe counts the rows that still say UNREVIEWED and refuses to read a deleted row as a resolved one because the id must still appear in the document.
- **Verify** `python scripts/correction_register.py --id DEPENDENCY-ADVISORIES-HAVE-NO-RECORDED-DISPOSITION`
- **Skills** `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** This session, 2026-11-19 - `gh api` for the alert list returned 403 for the token in this sandbox, so the measurement was done locally instead: `pip-audit` over `requirements.txt` and `npm audit` over the committed lockfile, both reachable hosts

#### FAILED-BROKER-READ-DISPLAYED-AS-EMPTY-BOOK · The portfolio summary shows an empty book after a failed broker read

- **Priority** P2 · **Area** Execution
- **Measured now** api/portfolio.py::portfolio_summary leaves open_positions (and equity/balance) at 0 when the broker read raises, so 'unknown' is displayed as an empty book
- **Fix** Display only: no order path reads it. `api/portfolio.py::portfolio_summary` catches a raising `get_account()` / `get_positions()`, logs a warning and returns equity, balance and open_positions as 0 — 'flat' for 'unknown', the same silent-empty class the OMS repair removed. The brain half of the 2026-11-20 finding is already fixed on the tip (`brain/brain.py` keeps the last known positions marked stale). Mark the figures unmeasured and make the reader say so.
- **Write this test first** A portfolio test: a raising broker yields open_positions reported unmeasured (not 0).
- **Verify** `python scripts/correction_register.py --id FAILED-BROKER-READ-DISPLAYED-AS-EMPTY-BOOK`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** Consolidation 2026-11-20 — caller audit for the MT5/IBKR raise-instead-of-empty change; re-measured on the tip 2026-11-26

#### LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE · ruff check and ruff format are not clean on the consolidated tree

- **Priority** P2 · **Area** CI
- **Measured now** 86 ruff error(s) and 92 file(s) ruff format would change
- **Fix** The arena branches were never run through ruff. Owner decision 2026-11-20: format and lint AFTER the merge, in batches by module, riskiest first (money/ledger/payments, risk/execution/brokers, auth/security, then the rest), through the per-module coverage hook with no waiver, writing real tests where a module is under 80%. Measured on the tip a3708c9fe: `ruff check .` 388 errors and `ruff format --check .` 246 files to reformat. The probe re-measures it.
- **Write this test first** None; ruff is the test. Each batch commit passes the ruff, ruff-format and coverage hooks.
- **Verify** `python scripts/correction_register.py --id LINT-AND-FORMAT-DEBT-FROM-THE-ARENA-LINE`
- **Skills** `verification-before-completion`
- **Full evidence** Consolidation 2026-11-19 — measured on the tip a3708c9fe 2026-11-26: 388 errors, 246 files

#### PAPER-CLOSE-TEST-ORDER-MISMATCH · test_the_account_ends_exactly_where_it_did_before_this_change fails on the order of closed trades

- **Priority** P2 · **Area** Execution
- **Measured now** tests/unit/test_paper_close_reports_gross_and_fees.py::test_the_account_ends_exactly_where_it_did_before_this_change passes on the in-memory path (measured with Redis unreachable), but with Redis state configured close_all_positions restores the book through execution/redis_state.py::load_positions, which iterates smembers (an unordered set), and _close_all_positions_sync closes in that dict order, so the closed-trade order the test pins depends on the backend and the test fails whenever a Redis answers
- **Fix** `tests/unit/test_paper_close_reports_gross_and_fees.py:72` compares the paper broker's `_closed_trades` realized P&Ls to a list measured on 07765cce3: the values agree as a set but not in order (index 0 is -4.0, expected -2.0). Balance and equity assertions before it pass. Measured 2026-11-26: the order depends on the backend. With Redis unreachable the test passes; with a Redis answering (a fresh, empty one included) it fails, because close_all_positions restores the book through RedisStateStore.load_positions, which iterates smembers, an unordered set. The probe therefore runs the test hermetically and reads the Redis-backed half from the source, so its answer no longer depends on which machine runs it. Decide whether close_all_positions' close order is a contract (then fix the broker) or not (then compare without order).
- **Write this test first** The failing test itself.
- **Verify** `python scripts/correction_register.py --id PAPER-CLOSE-TEST-ORDER-MISMATCH`
- **Skills** `systematic-debugging`, `hopefx-money-precision`, `verification-before-completion`
- **Full evidence** Measured 2026-11-26 on the tip a3708c9fe and on the landing branch

#### PARAMETRIZED-WEAK-TESTS-BECAME-VISIBLE · the 35 weak findings that the `parametrize` exclusion hid are now reported and still unfixed, and the ratchet ceilings are pinned to the corrected number rather than to the pre-correction one

- **Priority** P2 · **Area** Testing
- **Measured now** 37 finding(s) still sit inside parametrised tests — the debt the ceiling re-pin made visible: VACUOUS 13, RANGE-OK-4XX 9, MOCK-ONLY 7, RANGE-OK-5XX 3
- **Fix** Not a code defect and deliberately not folded into the fix above: an instrument that starts seeing does not fix what it sees. The findings are ordinary weak tests — asserts against a mock's own return value, status ranges where an exact code is knowable, a body that cannot fail — that happen to sit under a parameter table, concentrated in `tests/integration/test_compliance_risk.py` (6) and a long tail of one-to-three across about twenty files. Repair them file by file and the probe here counts them down from the committed artifact, so the debt has a number that only moves in one direction. When it reaches zero, every ceiling in `tests/integration/test_test_quality_ratchet.py` should be tightened below its 2026-11-19 value — that is the first moment the pre-correction figures can be defended as ceilings rather than as records of a blind spot.
- **Write this test first** Pick up each file in the artifact's `by_file` order and rewrite the assertion, as the three rewritten files did; `--write` the artifact and run the ratchet after each file so a repair is never measured against a stale register.
- **Verify** `python scripts/correction_register.py --id PARAMETRIZED-WEAK-TESTS-BECAME-VISIBLE`
- **Skills** `systematic-debugging`, `test-driven-development`
- **Full evidence** This session, 2026-11-19 - measured by re-scanning the tree with and without the exclusion; the diff is the queue this entry tracks

#### UNKNOWN-FILL-OPERATOR-UI · No operator screen lists or reconciles unknown-price fills

- **Priority** P2 · **Area** Execution
- **Measured now** no frontend file calls /api/superadmin/trading/unknown-fills; an operator needs an HTTP client with a 2FA superadmin token to see or reconcile an unknown-price fill
- **Fix** `GET /api/superadmin/trading/unknown-fills` and `POST .../reconcile` exist and are tested, but no frontend file calls them, so an operator needs an HTTP client and a 2FA superadmin token to see or clear a blocked symbol. Add a Super Admin view (list, blocked symbols, the band, a reconcile form with the enumerated sources and a reason) that shows every refusal's message verbatim.
- **Write this test first** A vitest that renders the view against a mocked list and asserts a 503 read shows an error, not an empty table, and that the form sends no actor field.
- **Verify** `python scripts/correction_register.py --id UNKNOWN-FILL-OPERATOR-UI`
- **Skills** `ui-ux-pro-max`, `test-driven-development`
- **Full evidence** Recorded 2026-11-26 with the reconcile route; the route task excluded UI by instruction

### PARTIAL — 5

#### BALANCE-SOURCE-SPLIT · The balance a user is shown and the balance a withdrawal checks are different numbers

- **Priority** P1 · **Area** Money
- **Measured now** the shown balance is the wallet ledger's subscription figure for every account the ledger holds history for, which is the same figure a withdrawal is checked against, and the broker is not consulted on that path. An account with no ledger history is labelled needs_reconciliation and falls back to the legacy figure rather than being shown a 0.00 the ledger cannot vouch for. payments/wallet_reconciliation.py seeds the opening balances — idempotent, attributed, refusing an unestablished figure — and scripts/wallet_reconciliation.py --readiness is the gate. What remains is running it against production figures and then flipping WITHDRAWAL_DEBITS_LEDGER, which needs the broker balances only the operator can read
- **Fix** `api/billing.py::get_balance` says in its own docstring "Return the authenticated user's wallet balance" and then reads the BROKER account, falling back to the subscription manager. It never reads `wallet_transactions`. Meanwhile ADR 0021 makes the fiat wallet the ledger a withdrawal debits, and `_apply_movement` refuses when `before < amount`. So the number the UI shows and the number the refusal is computed from come from two different sources, and the ledger carries no history — nothing wrote it before deposits began crediting it. This is why `WITHDRAWAL_DEBITS_LEDGER` ships default-FALSE: with it on today, a user the UI says has funds is refused 402, which is an outage that looks like a money bug, and the pressure to fix it falls on the balance check, which is a real gate. The fix is reconciliation, not a wider tolerance and not a removed check: decide what is authoritative, and make `get_balance` read that, or seed the ledger from it. Deleting the docstring's promise instead would leave two numbers and no statement that they disagree. A second defect in the same split was found on the dev server (2026-10-28): after a process restart, `WalletManager` held no wallet until the first movement, so a user whose journal showed 40.00 was shown 0.00 with `balance_known: true` and every withdrawal was refused 404 "Wallet not found". The restore ran only inside `create_wallet`, which nothing called for an existing user. Fixed in `payments/wallet.py::_restore_from_ledger` (used by get_wallet, get_balance, freeze and unfreeze), pinned by `tests/unit/test_wallet_restored_after_restart.py`, which fails without the fix. This does not change the status above: the shown balance is still not measured against production.
- **Write this test first** Assert that the value `/billing/balance` returns and the value a withdrawal is checked against come from the same source. It fails today at the point where one reads the broker and the other reads the ledger. Until then, `test_withdrawal_debits_the_wallet_ledger.py::test_the_flag_defaults_to_off_and_nothing_is_debited` pins the safe default.
- **Verify** `python scripts/correction_register.py --id BALANCE-SOURCE-SPLIT`
- **Skills** `hopefx-money-precision`, `verification-before-completion`
- **Full evidence** This session, 2026-09-18 — surfaced while planning the withdrawal debit (ADR 0021)

#### F266 · A gate sweep run on a modified tree was indistinguishable from one on the commit it named

- **Priority** P1 · **Area** Process
- **Measured now** the artifact was produced on a DIRTY tree (6 modified paths), so it does not qualify the commit it names
- **Fix** Done: `_git_state()` records the commit, a `dirty` boolean and the modified paths (capped at 50 so a large change set cannot bloat the artifact), and the sweep writes them into `artifacts/gate_sweep_latest.json`. The F266 probe reads the committed artifact and returns PARTIAL while it was produced on a dirty tree, so the register cannot report a clean qualification it does not have.
- **Write this test first** Measured: `_git_state()` returns the real HEAD plus `dirty: True` with the three modified paths after an edit. The probe reports PARTIAL against the current artifact because the sweep that produced it ran on this working tree. It reaches FIXED only when a sweep has actually run on a clean checkout of the commit it names — which is the point, and is not something a probe can fake.
- **Verify** `python3 scripts/correction_register.py --id F266`
- **Skills** `verification-before-completion`, `doc-freshness-review`, `hopefx-dead-controls`
- **Full evidence** `scripts/ci/gate_sweep.py` recorded `git_head`, so the artifact named a commit — but nothing recorded whether the tree it was MEASURED on matched that commit. The gate digest covered the gate sources, so editing a gate invalidated the artifact, but editing the APPLICATION CODE a gate measures did not. A sweep against a modified tree therefore wrote an artifact identical in shape to a clean one, and '17/18 passed at <sha>' could have been produced by code that was never committed. A clean-clone re-run would then disagree for reasons nobody could reconstruct afterwards. Asked for a current-HEAD release qualification, this was the reason it could not be established: the artifacts in the tree carry no commit and no dirty flag at all.

#### F61/F107 · `BROKER_TYPE=oanda` cannot place an order

- **Priority** P1 · **Area** Brokers
- **Measured now** the adapter is written, maps OrderSide/long/short and refuses anything else rather than defaulting to SELL, and both startup paths refuse a connector that cannot place an order (pinned by tests). NOT venue-verified: every test runs against a stubbed place_order and nothing here has spoken to OANDA. Record a practice order in docs/VENUE_EVIDENCE.toml to close it — the probe reads that file, so this can reach FIXED without anyone editing the probe
- **Fix** **Recorder 2026-11-04:** `scripts/record_venue_evidence.py` places one minimum-size order through whichever adapter you name (oanda, paper, alpaca, binance, bybit, ibkr — the owner asked for every connected venue, not one), confirms the booked side against the requested one, and appends a `[[venue]]` entry to `docs/VENUE_EVIDENCE.toml`. It refuses a live or unidentifiable account, a side it cannot normalise, and a booked side that disagrees; `--from-json` records a hand-placed order but marks it `by-hand`, which does not close this. Half done, deliberately. `AsyncOANDAConnector = OANDABroker` is still a bare alias with no `place_market_order`, but a test now makes that fail where someone can see it instead of at the first live order. Writing the adapter is a feature and needs a practice venue to test against: `place_order` takes `direction` ('long'/'short') and returns a dict, while the caller passes an `_OrderSide` and expects a `MarketOrderResult`. Guessed wrong, it places the opposite side. Live OANDA is the stated next milestone, so this is the gating item.
- **Write this test first** The existing loud-failure test stays; the adapter needs paper-venue contract tests for side, quantity and result shape before it is wired.
- **Verify** `pytest tests/unit/test_broker_type_oanda_is_not_silently_broken.py -q`
- **Skills** `hopefx-money-precision`, `systematic-debugging`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### ROUTE-EVIDENCE-STOPS-AT-P0 · Every P0 route is cited at its declared path; 475 P1 routes are not

- **Priority** P1 · **Area** Testing
- **Measured now** every P0 route is COVERED (646 covered, 0 P0 weak, 0 P0 absent); the backlog is 213 P1 WEAK + 261 P1 ABSENT of 1530 indexed requirements
- **Fix** 203 WEAK + 272 ABSENT, all of them P1 — admin conveniences, static pages, read-only feeds. WEAK means a test names the handler but never the URL, so the HTTP surface is unproven; the remedy is a declared-path assertion in the file that already tests the handler, which is 3 lines per route and is how `tests/integration/test_declared_route_paths_for_money_and_halt.py` gained its last five cases. Do not re-grade ABSENT as unimportant to move the number: that count is what the release decision reads.
- **Write this test first** each route's own file grows one parametrised case asserting `(method, prefix + declared) in _routes_for(router)`, which fails on a rename and passes only when the path is the one clients use
- **Verify** `python scripts/requirements_traceability.py --check`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** Measured by `scripts/requirements_traceability.py` at each step of this programme, including the five routes that moved ABSENT → COVERED when their refusals got declared-path tests

#### FRESH-PUBLIC-BARS-REFUSED-AT-THE-SEAM-BY-MEASUREMENT · a reachable public source could backfill the price history to 2026-11-17, and it was fetched, verified — and deliberately not merged, because the two feeds disagree about the same daily close by more than the edge being hunted

- **Priority** P2 · **Area** Data
- **Measured now** 5685 bars through 2026-11-18 sit in data/research/ with sha256 and commit binding; mean |Δ| vs the cached file is 0.163% so the merge was refused — the trainers' file still ends 2026-10-30
- **Fix** `data/research/XAUUSD_D1_oanda_84701973ca.csv` holds 5,685 bars (2006-04-25 → 2026-11-18) from `user1-2-3-4/oanda-data-collector@84701973ca`, with the raw file's sha256 and the commit recorded in a `.provenance.json` beside it — the origin verified, which is precisely what `DATA-STALE-HISTORY` said the 2026-11-04 import lacked (that one names `/tmp/export.csv` and no vendor). Merging was refused for two measured reasons. First the convention: the source stamps a daily bar at its open (21:00/22:00Z) and the cached file labels by close session, so appending as-is splices a one-day shift — quantified by aligning both series at every offset (mean |Δ| 1.0984% at D, 0.1630% at D−1, 1.2223% at D−2 over the last 60 overlapping days). Second, and decisive: even at the correct offset the closes differ by 0.16% on average and 0.62% at worst, which is the same order as the net expectancy the platform is trying to measure, and it would enter every return that crosses the seam. The importer would have accepted the 13 relabelled bars (run in dry-run to establish that, rather than asserted); acceptance is not the same as correctness, and `DATA-STALE-HISTORY` therefore stays open on purpose. Closing it means re-deriving the whole history from one source — one venue, one convention, no seam — or restricting this file to prospective evaluation where every return is computed inside it.
- **Write this test first** Measure the join before accepting a backfill: compare the sources at every candidate offset over a window, and refuse the splice when the disagreement is the size of the signal. The numbers must live in the provenance file, not only in a commit message.
- **Verify** `python scripts/correction_register.py --id FRESH-PUBLIC-BARS-REFUSED-AT-THE-SEAM-BY-MEASUREMENT`
- **Skills** `verification-before-completion`, `hopefx-invariants`
- **Full evidence** This session, 2026-11-19 - owner chose "import as research-grade"; `scripts/import_price_history.py --apply` was offered and declined on the evidence below

### OWNER — 6

#### DATA-STALE-HISTORY · The newest price history in the repository ends months ago, so no model can be promoted

- **Priority** OWNER · **Area** Data
- **Measured now** the newest cached price history (data/XAUUSD_40Y.csv) ends 2026-10-30, 38 days old against the 30-day limit promote() applies to data_end; the last import added 187 bars covering 2026-03-26..2026-10-30 from /tmp/export.csv (a temporary path: no vendor named); no model trained on it can be promoted, so the freshness finding cannot close by retraining alone
- **Fix** Retraining was attempted on the owner's instruction (2026-11-04) and produced a candidate: horizon 5, 224 features, OOS accuracy 0.5488 over a two-year holdout ending 2026-03-18. Promoting it is refused by `ml/model_registry.py::promote` at Gate 0, and the refusal is about the data rather than the fit — the cached history ends 2026-03-18 and the gate requires a `data_end` within MODEL_MAX_AGE_DAYS (30). The monthly series runs to 2026-09-01 but a five-bar horizon on monthly bars is five months, and `train_advanced.py` refuses the 50-year file outright. Nothing in this repository can fetch a newer bar: the documented retrain command falls back to Yahoo Finance, which is unreachable from the offline build, and the runbook has been corrected to say so. This is a separate finding from MODEL-166-DAYS-OLD on purpose — one is the fit's age, this is the market window's, and retraining cannot close the second no matter how many times it runs. What closes it is a backfill from a reachable market-data source — `scripts/import_price_history.py` now merges a newer export with the same refusals the trainers apply, so any CSV from outside this build can be used.

**Closed 2026-11-04 by an import, and by nothing else.** The importer appended 187 bars covering 2026-03-26..2026-10-30 — backup taken, each bar validated against its own OHLC envelope, no interpolation, provenance appended rather than overwritten — so the file the gate reads now ends six days ago instead of 225.

What that establishes is narrow, and the probe says so in its own evidence line: the newest bar's DATE is within the limit. What it does not establish is where the bars came from. The provenance record names `/tmp/export.csv` and no vendor, so the origin is recorded rather than verified, and the register prints that caveat beside the date instead of reporting a clean bill of health. Nor did fresh data make a model servable: the retrain on it was refused on quality, so the window closed and the fit did not — see MODEL-166-DAYS-OLD. Two findings, two measurements, one import.
- **Write this test first** The probe measures the newest bar in the cached histories and compares it to the same MODEL_MAX_AGE_DAYS limit `promote()` applies, so a refreshed file turns both green together. tests/unit/test_market_data_freshness_is_measured.py pins that agreement, the refusal to read mtime instead of the last bar, and the difference between a stale file and an unreadable one.
- **Verify** `python scripts/correction_register.py --id DATA-STALE-HISTORY`
- **Skills** `verification-before-completion`
- **Full evidence** This session, 2026-11-04 — found by attempting the retrain the owner chose

#### EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA · The 600-trade evidence bar is arithmetically unreachable in the model's out-of-sample window

- **Priority** OWNER · **Area** ML
- **Measured now** the 600-trade evidence bar cannot be reached on the committed dataset. The only scorable artifact (`xgb_horizon5_fs2`, feature set 2) has an OOS window of 2016 bars (period unrecorded); a campaign may only trade bars on/after its model's OOS start and holds one position for the model's 5-bar horizon, so realised trades are bounded by oos_n/5 = 403, not by confidence threshold or effort. Measured 2026-11-14 at --min-confidence 0.55 over the whole window: **82 closed trades, win rate 0.5976, total P&L +1835.52** — every trade the window can produce, refused on sample size alone. 600 trades needs ~5100 OOS bars and 2016 exist, so the bar is 7.9x the available history. At the 0.60 default, 18 of 6542 bars across all history clear the confidence bar (0.28%) and almost none is out of sample, which is why a default run reports zero trades and reads as a bug rather than a bound. Resolving it needs more out-of-sample history — a longer frozen series, a shorter horizon, or accepting 82 as the evidence there is — and each changes what the evidence means, so it is an owner decision.
- **Fix** The owner's stated next priority is paper-trade evidence accumulation (n_trades 155 -> 600). Running the campaign to exhaustion showed the target cannot be met on the data this repository has, and that is worth separating from a campaign merely short of bars.

**The bound is structural.** A campaign may only trade bars on/after its model's OOS start (otherwise the evidence is in-sample and meaningless), and it holds one position at a time for the model's 5-bar horizon. Realised trades are therefore bounded by oos_bars/5 however the confidence threshold is set.

**The window belongs to the model being traded, and getting that wrong inflated the first version of this finding by 3.7x.** `xgb_horizon5_v3` is the served model and its OOS window is 2016-08-17 to 2026-03-25 (2413 bars), but it cannot be scored at all: it is feature set 1 and the builder emits feature set 2, so every scorer refuses it (see `MODEL-NOT-SCORABLE-FOR-FEATURE-SET-MISMATCH`). The only scorable artifact is `xgb_horizon5_fs2`, whose own OOS window is 2023-10-24 to 2026-10-23 — 679 bars, not 2413. The first measurement used v3's window, reported a 304-trade ceiling and a 0.6513 win rate, and was scoring fs2 on 1,734 bars that fs2 was never out of sample for. It was a bigger, better-looking number produced by an in-sample run.

**Measured correctly, at 0.55 over fs2's actual OOS window:** 760 bars processed, 352 signals, **82 opened and closed, win rate 0.5976, total P&L +1835.52** — every trade that window can produce — refused by the campaign on `n_trades < 600`. The arithmetic ceiling is 679/5 = 135 trades; the realised 82 is below it because not every bar clears the threshold and a position is held across the horizon. 600 trades needs roughly 5100 OOS bars and 679 exist, so the bar is 7.9x the available history.

**The probabilities are the underlying constraint.** `confidence = max(p, 1-p)` is always >= 0.5, so a 0.60 threshold demands p >= 0.6 or p <= 0.4, and the model rarely leaves 0.42-0.73. This is the same object Gate M measures as DEGENERATE: 97% of its predictions are 'up' across 15 distinct values. A campaign at 0.60 is asking a near-constant predictor for confident disagreement and it declines, which is the honest answer.

**Owner decision 2026-11-14: accept the 82 as the honest evidence, keep the 600 bar standing as unmet.** Recorded, not fabricated. The two other routes the owner named were then MEASURED rather than argued, because the runner now makes retraining cheap enough to test.

**(a) Longer out-of-sample history — NOT AVAILABLE.** The pinned independent spot-gold series fetched for corroboration ends 2025-06-06, and fs2's OOS window ends 2026-10-23, so the external series is EARLIER on the right-hand edge and cannot widen the window at all. It corroborates prices (0.22% mean relative difference over 5,255 bars) and adds no out-of-sample bars. Every other market-data host is unreachable from this environment; six were tested and all timed out.

**(b) A shorter horizon — MEASURED, AND IT FAILS.** horizon=2, --no-macro, 6 years with 3 OOS, run through the job runner (exit 0 in 33.5s). OOS 461 bars, accuracy **0.4881 against a majority baseline of 0.5531**, AUC **0.4452** — worse than chance-adjusted baseline and worse than the horizon-5 model on every measure. The campaign at 0.55 over its own OOS window produced **the same 82 trades** with win rate **0.439** and P&L **-916.77**. So faster turnover did not reach 600 (a position still spans two bars of hold plus the exit check, and most bars do not clear the threshold), and the trades it did produce lost money. The horizon-5 artifact remains the better one, which is itself a measured statement rather than an assumption.

So neither alternative the owner offered is a path to 600 on this data, and both were tested rather than dismissed. **The threshold must not be lowered to close this**, and neither must the OOS start move earlier to borrow bars the model was fitted on: both convert a sample-size finding into a fabricated one.

**The 82 trades are recorded as evidence, and the bar is 600 for an arithmetic reason worth stating.** `ml/saved_models/paper_evidence.json` now holds a real ledger written by `scripts/record_paper_trade_evidence.py::build_ledger` — `evidence_kind: realized_paper_trades`, bound to fs2's sha256, 82 rows with raw/cost/net returns that reconcile, horizon 5. Validated against the promotion gate it is *structurally* accepted: with the count check bypassed in-process, the next refusal is the Sharpe interval, not the schema. So the ONLY thing between this ledger and Gate D is sample size.

And that sample size is not a round number someone chose. The gate requires SE<=0.10 on the Sharpe estimate; SE = sqrt((1 + S^2/2)/n), so at the measured Sharpe of 2.8808 the requirement is n >= (1 + 2.8808^2/2)/0.01 = **515**, and 600 carries a margin (SE = 0.0926 at 600, 0.2506 at 82). Lowering the bar would not widen the interval — it would report an interval that is not the one the data supports. That is the exact substitution this finding exists to refuse, and it is why the number stays 600 and the evidence stays honestly short.
- **Write this test first** No test can close this and none should pretend to: the finding is a measured bound on available out-of-sample history, not a behaviour a code change restores. What IS testable is that the campaign still refuses to write evidence below its bar — tests/unit/test_paper_campaign_refuses_thin_evidence.py already pins that, and it is what makes the 304-trade run a refusal rather than an artifact.
- **Verify** `python3 scripts/run_paper_evidence_campaign.py --start-date 2016-08-17 --model xgb_horizon5_fs2 --max-bars 2600 --min-confidence 0.55 --json /tmp/campaign.json`
- **Full evidence** 2026-11-14 — paper-evidence campaign, owner priority `paper_evidence`

#### F95 · GitHub Actions does not run — every gate below is unverified until it does

- **Priority** OWNER · **Area** CI
- **Measured now** account-level; no repository change can clear it
- **Fix** Not fixable from code. Check GitHub → Billing → Actions. Runs end with no runner assigned, which is the billing signature.

**Confirmed against the API 2026-09-13**, so this is measured rather than inferred. Run 34780841624 on PR #315 (head 3cc8e217): 68 checks, every one `failure`, the whole run created and closed in 39 seconds — individual jobs in ONE TO THREE seconds. `GET /actions/jobs/103787449312` returns `runner_id: 0`, `runner_name: ""`, `runner_group_id: 0`, and the job log 404s because nothing ever ran. Workflow runs ARE still being created — this one is run_number 5740 — so Actions is not disabled; no job reaches a machine.

The practical consequence is worth stating plainly, because 68 red checks read as 68 defects: **none of them is a code failure, and a green PR is currently unreachable by any change to this repository.** A week-old batch of the same failures (SHAs e55fcc37 and 067086ea, 2026-09-06) shows the identical 1-3 second signature, so nothing has executed in at least that long either.

**Owner decision 2026-11-04: a self-hosted runner**, rather than waiting for the billing state to change. `.github/workflows/gates-self-hosted.yml` runs the same checks the local sweep runs, listed so a failure names its gate; `docs/runbooks/ci-self-hosted-runner.md` provisions the machine, registers the `hopefx` label the job asks for, and verifies the first run by the hostname in its summary. Until a runner registers, this job queues — which is a label mismatch to fix, not a defect in this repository.
- **Write this test first** None — this is an account setting, not a behaviour.
- **Verify** `A `gates-self-hosted` run whose summary names the machine that ran it.`
- **Skills** `verification-before-completion`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 0

#### MODEL-166-DAYS-OLD · The model the platform ships is months past its own freshness limit

- **Priority** OWNER · **Area** ML
- **Measured now** the shipped model is 164 days old against a 30-day limit
- **Fix** The active model's age is measured at runtime from sha-bound `trained_at` provenance, not file mtime or non-authoritative historical registry rows. The current artifact exceeds the 30-day policy; the probe prints the current age rather than freezing a number in this explanation. `STALE_MODEL_BLOCK` defaults to true, so inference is refused until the owner resolves the finding. Lowering the check or raising `MODEL_MAX_AGE_DAYS` to make the platform trade again would restore the behaviour the fix removed. The owner may retrain and register a model, deliberately change the limit with its rationale recorded, or use `MODEL_MAX_AGE_DAYS=0` only in a non-trading deployment. This entry remains OWNER while the measured age exceeds the limit and cannot be closed by editing a document. **Owner decision 2026-11-04: retrain and register rather than raise the limit.** `docs/runbooks/model-retrain-and-register.md` is the path, and it ends at the probe above closing this entry by itself.

**Retrained again 2026-11-14 to test whether freshness alone would help: it does not.** `python3 ml/train_advanced.py --years 8 --no-macro` on the committed CSV (which ends 2026-10-30, so freshness was genuinely available) produced OOS accuracy 0.5531 against a same-window majority baseline of 0.5531 — identical to four decimal places — AUC 95% CI [0.5, 0.5158], walk-forward accuracy 0.478 +/- 0.046, final holdout 0.451, and the trainer's own explanation: 'model predicts up on 1.0 of bars'. It has degenerated to a constant predictor, which scores the majority class by construction. So the freshness finding is not 'stale but one retrain away from done': a retrain clears the 30-day limit and fails the base-rate gate for the most decisive reason available, a model that is not a model. Recorded in docs/audit/MODEL_METRICS_RECONCILIATION.md with the exact command.

**Fifty-eight configurations trained on 2026-11-04/05, none promotable — and that is now the finding.** After the history was backfilled to 2026-10-30 (see DATA-STALE-HISTORY), a 6y/2y horizon-5 candidate reached OOS accuracy 0.5549 against a same-window majority baseline of 0.5549, balanced accuracy 0.5000, AUC 0.495 with a lower bound of 0.487, and predicted UP for 100% of samples. A leakage-safe sweep of thirty-plus configurations, ranked on purged chronological CV and frozen once, reached OOS accuracy 0.4534 against the same baseline with AUC 0.4582 and a moving-block lower bound of 0.3782. A 56-scenario ablation across horizons 1/3/5/10, filtered and unfiltered targets and seven feature families recorded 0 passes: two scenarios clear the AUC condition (lower bounds 0.5141 and 0.5160) and both miss the accuracy condition, and two beat their own baseline while missing the AUC condition. The best of them — horizon 10, volatility family, 28 features — ranks at AUC 0.5981 (0.5141..0.6848) and still finishes 2.3 points BELOW always-up (0.5577 against 0.5803), with the prior shift flagged (36% predicted UP against a 58% base rate) and p=0.86 against the majority class. All three archives record `evaluated_not_promoted`.

So this is not a tuning problem and no longer an age problem: on daily price-derived features over this window, the ranking that does exist is not convertible into accuracy above the base rate, and the promotion gate asks for both. Registering any of them would put a coin-flip with a bias in front of real orders so that a date went green. What remains is three named paths, two of them the owner's: a feature set carrying information this one lacks (funding, positioning, venue flow), trade-level or account-operational evidence a directional classifier cannot produce, or a deliberate policy change with the reason recorded. Re-running the same search is not on that list.

**The three multi-symbol variants do not change that, and one of them is a lead.** Purged expanding walk-forward over eight symbols: baseline features 0.5081 against 0.5214 (68,760 OOS rows), and the macro+institutional variant 0.4994 against the same 0.5214 (68,372 rows) — six of eight symbols below their own constant predictor, then seven of eight. The macro figure read 0.5124 until both reports were regenerated from the committed trainer, whose per-symbol calibration tail had landed after the report it produced; the committed number was not wrong when written, it was no longer reproducible. Two things are worth keeping. The drag is concentrated, not uniform: BTCUSD is 5.41 pp under its baseline and GBPUSD 2.08, and they contribute almost equally to a pool where BTCUSD is a sixth of the rows, so dropping the worst symbol would not fix the pool. And the macro set buys ranking rather than accuracy: gold's AUC goes 0.5095 to 0.5365 with a lower bound of 0.5174, and USDJPY's to 0.5179 with a lower bound of 0.5010 — the only two per-symbol AUC lower bounds above a half anywhere in the run — while both remain under their own always-up baseline on accuracy. A ranking signal without a decision rule, which is what the asymmetric work then went and measured.

The asymmetric objective was run rather than assumed, and the run is the most useful negative result in this pass. `ml/asymmetric_objective.py` measures the two directional costs per symbol off each fold's fit window — a false long is the mean down-move foregone, a missed entry the mean up-move — and turns the ratio into the probability at which the two mistakes cost the same. Measured on the last fold, a false long costs 1.00 of a missed entry in XAUUSD, 0.96 in BTCUSD, 0.77 in ETHUSD and 0.95 pooled, so the cost threshold lands at 0.499, 0.491, 0.436 and 0.486. That is the premise tested and mostly refuted: gold and bitcoin differ by four percent, less than the fold-to-fold variation, and only ethereum is genuinely one-sided. Across three arms on the same folds (13,871 pooled OOS rows, always-up baseline 0.5480) no arm beats the baseline at either threshold: the adaptive ensemble goes 0.4964 at 0.5 to 0.5173 at its cost threshold, the symmetric booster sits at 0.5480 by predicting UP for every row, and the asymmetric objective breaks that habit (72.4% UP) at a cost of 2.5 points against the symmetric arm, 0.5225. Decision rule: worth keeping, worth 2.1 points to the ensemble. Objective: not a substitute for ranking, and the measured costs say there was little asymmetry to exploit. The rule was then applied to the eight-symbol candidates themselves rather than to a proxy: `cost_threshold_view` scores each fold at its own measured costs and the scores are persisted beside the report. Pooled accuracy 0.5081 to 0.5034 at a mean threshold of 0.5003 (measured false-long ratio 1.00), and 0.4994 to 0.4976 on the macro variant. Bitcoin gains most and is still six points short. `docs/ml/presentation-multisymbol-adaptive.md` carries the same numbers with their sources, ADR 0038 records the decision to measure rather than type the costs, and the two figures beside the talk are drawn from the archived reports by `scripts/plot_multisymbol_findings.py`, so a picture cannot disagree with the report it illustrates.


- **Write this test first** No test — a test asserting the model is fresh would fail for a true reason and be deleted. The probe measures the shipped artifact directly, so it closes itself when a current model is registered.
- **Verify** `python scripts/correction_register.py --id MODEL-166-DAYS-OLD`
- **Skills** `verification-before-completion`
- **Full evidence** This session, 2026-09-14 — surfaced by fixing MODEL-AGE-IS-MTIME

#### TWOFA-SECRET-IS-PLAINTEXT-IN-THE-STORE · The enrolment writes the TOTP secret unencrypted and the read path decrypts it

- **Priority** OWNER · **Area** Security
- **Measured now** `db_set_or_refuse(..., secret, ...)` persists the plaintext parameter while only `_secrets_mem` receives `encrypt_totp_secret(secret)`, and `_get_secret` prefers the store row — the read path decrypts something that was never encrypted, so an operator must decide the migration (dual-read with rewrite, or a window) before this can move
- **Fix** `_set_secret` persists the plaintext secret via `db_set_or_refuse` while only `_secrets_mem` is encrypted, and `_get_secret` prefers the store row — so the encryption only ever applies to the fallback. The code change is small; the migration is not, because a store half-encrypted locks every enrolled account out at once. Options for the owner: dual-read (try decrypt, fall back to plaintext, rewrite on next successful read) or a maintenance window. Nothing here is a reason to leave the read path as it is either — a `UnicodeDecodeError` on the read today surfaces as a 500, not as a documented migration need.
- **Write this test first** a test that an enrolment written now is still readable after the dual-read change, and that a deliberately encrypted row and a legacy plaintext row both authenticate
- **Verify** `python scripts/correction_register.py --id TWOFA-SECRET-IS-PLAINTEXT-IN-THE-STORE`
- **Skills** `hopefx-invariants`
- **Full evidence** Recorded while hardening `api/two_factor.py`'s setters to be durable-first; the durability was fixed under the owner's ruling ("2FA must be durable or enrolment fails") and the encoding was explicitly left for an owner decision

#### SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED · The risk override is a stored string that the trading path never consults

- **Priority** P0 · **Area** Risk
- **Measured now** tests/unit/test_superadmin_risk_override_is_enforced.py → ============================== 35 passed ==============================; the grant is read by ['risk/manager.py'] (4 expiry guard line(s)) and reported by the status page, and a stored live grant changes no per-position cap — the widening the arena lineage added (e283a479d) was held back by owner decision 2026-11-29
- **Fix** **Held back by owner decision, 2026-11-29.** The arena lineage made a live grant widen the per-position cap (`baa1da8d0`, wired to production by `e283a479d`); the owner declined that behaviour for the merged branch, so `RiskManager.effective_position_cap_pct()` returns the configured ceiling whatever is stored, the status page reports `risk_override_active: false` and `risk_override_widens_position_cap: false` beside the grant's state, and the route warns on every stored grant that it changes no cap. What remains of the lineage's work, and still runs: the resolver below (state, expiry window, units, refusals), the provider seam and its registrations, and the route's expiry and TTL. What the lineage did, for the record: `superadmin:nuclear:risk_override` was written durably and read by the status page only; the interim honest answer (`enforced_live: false` beside the grant) was replaced by enforcement. `risk/manager.py` read the grant and applied it to the *effective* ceiling — the grant could only ever widen, so a typo cannot silently lower a configured limit — with a 3600-second expiry (`SUPERADMIN_RISK_OVERRIDE_TTL_SECONDS`) so a permanent override is not the default shape, and the refusal cases come back as states (`unusable`, `unreachable`) rather than collapsing into "no grant". `size_order` and `check_modify_order` consume one shared `effective_position_cap_pct()`, on both bodies of the modify path (see RISK-MODIFY-CHECK-MEASURED-AGAINST-AN-ENV-CEILING-THE-MANAGER-NEVER-SET, which this sentence used to over-claim): a grant that widened sizing while a modification was still measured against the base limit would let an operator raise a position above the ceiling the control was supposed to lift, which is the mirror of HARDENING S1-13. The store is reached through a registered provider (`risk.set_risk_override_provider`) and not by `import cache.redis_client`, because `package_register.toml` does not allow `risk -> cache` and adding an edge is a reviewed decision, not a side effect of a fix; `core/startup_factories.py` and `execution/execution.py` register it, backtesting and the paper runner deliberately do not, and a process left unwired answers `unwired` and logs instead of reading as "no grant exists".
- **Write this test first** a test that a trade above the normal ceiling is refused with no grant, allowed with a live grant, and refused again after it expires
- **Verify** `python scripts/correction_register.py --id SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED`
- **Skills** `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** Found with the same sweep that found `max_risk_override`'s dead singleton; repairing the singleton exposed that the key it wrote was read by nobody at trade time

### UNVERIFIED — 2

#### ML-NOT-A-CANDIDATE-ON-THREE-INDEPENDENT-MEASUREMENTS · The three ML findings are one verdict, and reading any one of them alone understates it

- **Priority** FIXED · **Area** ML
- **Measured now** the scorable model's sidecar is absent
- **Fix** Three defects were recorded in three places in three vocabularies, and each read as separately solvable. They are not. Documented together in `docs/ML_SERVING_VERDICT.md`.

**(1) The active model cannot produce a prediction at all.** `xgb_horizon5_v3` is feature set 1 (193 features, including `inst_poc`/`inst_vah`/`inst_val`); the builder emits feature set 2, which removed those three by D4. Every scorer refuses it, correctly — zero-filling would let it emit a confident number from inputs it never saw. Serving therefore answers `direction: neutral, probability: None, model_version: ineligible, fallback: True`. No probability is invented, which is right, and is also the whole of the current ML capability in production: nothing.

**(2) The only scorable model is a near-constant predictor.** `xgb_horizon5_fs2` OOS 679 bars: accuracy 0.5876 against a majority baseline of 0.5862 (+0.07σ), AUC 0.525 with 95% CI [0.4681, 0.5886] that includes chance, p vs baseline 0.4854, and it predicts 'up' for 92.5% of bars. Gate M measures the same object and calls it DEGENERATE (97.0% up, 15 distinct values). Two different windows and two different harnesses agree.

**(3) The pipeline loses to a rule baseline.** 756 OOS bars, 2.5 bps: rule 0.595, ML 0.583, lift −1.2pp. Note the trap and do not walk into it — the ML's Sharpe is HIGHER (2.89 vs 2.72) while its accuracy is lower, so a single-metric reading promotes the model. With a degenerate vector and `ml_beats_baseline: False`, citing that Sharpe as edge is the 'promote on one metric' failure this project forbids.

**The joined verdict: no version of this ML path should make a trading decision, and retraining on this feature set cannot change that** — the blocker is the information content of daily price-only features, not tuning, not freshness, not hyperparameters. `MODEL-166-DAYS-OLD` is real and is the least of the three: a retrain clears the age limit and fails the base-rate gate, which is why the owner kept the 30-day block rather than raising it.

**What this does NOT claim.** Not that the code is wrong — the refusal in (1) is correct behaviour. Not that the platform has no edge — the rule baseline measured 0.595 and 2.72 Sharpe, which is a separate question this does not answer. It claims one thing: the ML path as shipped and as retrained here is not a candidate for a trading decision.
- **Write this test first** Four injections: let `assert_feature_set_compatible` pass a mismatched model (claim 1 must surface as a served probability, not a refusal); report the ML's Sharpe without its accuracy lift (claim 3 must fail promotion on one metric); delete `docs/ML_SERVING_VERDICT.md`; and remove any one of Gate D, Gate M, the Sharpe gate or the staleness block — the verdict must be unchanged, which is the property a gate set should have.
- **Verify** `python3 scripts/correction_register.py --id ML-NOT-A-CANDIDATE-ON-THREE-INDEPENDENT-MEASUREMENTS`
- **Full evidence** 2026-11-14 — owner decision: publish all three together as one measured verdict

#### MULTIPLE-TESTING-TEST-KEYERROR-MODELS · test_correction_demotes_rf_macro_which_was_reported_significant raises KeyError 'models'

- **Priority** P2 · **Area** ML
- **Measured now** tests/unit/test_multiple_testing_controls.py::test_correction_demotes_rf_macro_which_was_reported_significant neither passed nor failed (skipped, deselected or not collected)
- **Fix** `tests/unit/test_multiple_testing_controls.py:441` reads `family['models']` from `ml.multiple_testing.assess_model_family(...)`, which no longer returns that key. Either the function's output contract moved (and the test is stale) or the key was dropped by mistake; find which side moved before changing either.
- **Write this test first** The failing test itself.
- **Verify** `python scripts/correction_register.py --id MULTIPLE-TESTING-TEST-KEYERROR-MODELS`
- **Skills** `systematic-debugging`, `verification-before-completion`
- **Full evidence** Measured 2026-11-26 on the tip a3708c9fe and on the landing branch

### FIXED — 218

#### ANNUALISATION-DECIDES-PROMOTION · The Sharpe annualisation factor alone flips this model between failing and promotable

- **Priority** FIXED · **Area** ML
- **Measured now** 6 test function(s) present across 1 cited file(s)
- **Fix** Two annualisation conventions coexist in the gates: the promotion gate multiplies by a hardcoded 10, Gate M by sqrt(252) — a ratio of 1.587x on identical input. On the shipped ledger (mean/std 0.0682) the choice decides the verdict: factor 10 gives Sharpe **0.6822** and FAILS the 1.0 threshold, sqrt(252) gives **1.0830** and PASSES. The convention alone is sufficient to promote a model that was evaluated unchanged.

OD-06: keep factor 10 and keep the threshold. Standardising on sqrt(252) would have promoted this model by changing the units — the model did not change, the measurement did. The factor is arbitrary in that it is not derived from the data; it is not arbitrary in that the 1.0 threshold was calibrated against it, and moving one without the other is how a gate is quietly loosened. Now documented at the constant itself, and locked by a test that fails if the factor, the threshold, or the relationship between them moves.
- **Write this test first** A future decision to re-standardise would need a recalibrated threshold in the same change, and every historical gate result re-stated.
- **Verify** `python -m pytest tests/unit/test_the_annualisation_convention_cannot_change_silently.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — owner decision OD-06

#### COMMITTED-TRADE-EVIDENCE-COULD-NOT-HAVE-BEEN-PRODUCED-BY-THE-RECORDER · ml/saved_models/paper_evidence.json was a committed artifact the current recorder rejects, and its model is untracked

- **Priority** FIXED · **Area** ML
- **Measured now** the committed evidence satisfies the recorder's contract
- **Fix** Two artifacts in that commit do not support the claim their presence implies.

**The evidence file was stale and invalid.** `ml/saved_models/paper_evidence.json` predates the very changes that were supposed to have produced it, all 83 of its trade rows carry `quantity: 0.0`, and it has none of the contract fields (`model_sha256`, `model_file`, the `symbols` array, per-row `raw_return`/`cost_return`/`net_return`). Running the current recorder on its own first row returns `None`: the file is REJECTED by the code that supposedly wrote it, because `_row_from_closed_trade` refuses a zero quantity and a zero entry notional. A JSON file in a financial repository whose trade rows are all zero-quantity is exactly the artifact that gets cited later as though it were evidence, so it is deleted rather than annotated. The campaign that produces a real one refuses to write below its minimum trade count, which is the behaviour the committed file bypassed.

**The registry points at an untracked artifact.** `ml/saved_models/registry.json` is tracked and registers `xgb_horizon5_fs2` at `ml/saved_models/xgb_horizon5_fs2.pkl`, but that file matches `.gitignore:140  ml/saved_models/*.pkl` and is NOT in the branch. It exists only in the working tree that trained it. A registry entry alone does not make a model loadable: a fresh clone gets a digest for bytes it does not have. The registry's verifier compares the recorded digest against the file's, so this fails loudly rather than silently serving the wrong weights — but the entry still cannot be honoured and must not be presented as a loadable candidate.
- **Write this test first** The artifact needs an approved delivery mechanism (external artifact store, or an explicit non-ignored path with a reviewed size budget) before any clone can serve it. The evidence file must be regenerated from a real campaign and never hand-edited.
- **Verify** `python3 -c "import json;d=json.load(open('ml/saved_models/paper_evidence.json'))"  # FileNotFoundError is now correct`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — found by external review of commit a64f6afa; verified by running the recorder on the committed rows

#### DATASET-FAILS-ITS-OWN-AUDIT · The raw training CSV carries impossible OHLC bars and weekend bars by design; the frozen artifact it freezes to is clean, and the second CSV is permanently out of scope

- **Priority** FIXED · **Area** DATA
- **Measured now** the file training and the campaign read passes every blocking check: data/frozen/XAUUSD_40Y_frozen.csv, 6571 rows, 12 checks, 0 blocking. The RAW source (data/XAUUSD_40Y.csv) still carries 2 blocking finding(s) — ohlc_is_internally_consistent (236 bar(s) with high < max(open, close)); no_weekend_bars (31 bar(s) on Saturday/Sunday (0.47%)) — and that is the intended end state, not outstanding work: the source is never repaired in place, so the freeze reproduces the same cleaned bytes from the same input, and `python3 scripts/freeze_market_dataset.py --csv data/XAUUSD_40Y.csv --check` proves it still does. Nothing trains on the raw bars. `data/XAUUSD_50Y.csv` is permanently out of scope rather than pending: 51.5% of its bars are entirely flat, so it cannot be cleaned into a market record, and the freezer now refuses it (F257). The source is independently CORROBORATED: against a pinned external spot-gold series, 5,255 overlapping bars agree to a 0.22% mean relative difference, 97.8% within 1% and 99.98% within 5% (scripts/cross_validate_dataset_against_external.py) — so these are geometry and calendar defects in real observed prices, not fabricated ones.
- **Fix** `data/XAUUSD_40Y.csv` (sha256 `e9ebf9f1...`, 6,602 rows, 2000-08-30 → 2026-10-30) fails two blocking checks: **463 bars (7.01%) have impossible OHLC geometry** (236 with `high < max(open, close)`, 227 with `low > min(open, close)`) and **31 bars (0.47%) fall on a weekend**. `data/XAUUSD_50Y.csv` fails the OHLC check too (308 bars, 2.03%).

This mattered because an impossible bar silently corrupts every ATR, range and breakout feature built from it, and 7% of the training history was affected. It was a better candidate for "why nothing beat the baseline" than the synthetic-flat-bar story was, because the flat bars are concentrated in the 50Y file the gate already rejects while the impossible bars are in the 40Y file the gate prefers.

Not fixed here: repairing OHLC geometry changes the training set, and the experiments that follow must be re-run against one frozen cleaned file rather than a file that changes under them. The audit script and its 9 tests are in place so the defect is measured, reproducible and cannot quietly disappear.

**Measured 2026-11-18 — how far this can actually be taken.** The 40Y repair is DONE and committed: `data/frozen/XAUUSD_40Y_frozen.csv` is 6,571 rows with 0 impossible bars and 0 weekend bars, and `scripts/freeze_market_dataset.py --check` reproduces it byte-identically at digest `c102c2e1`. `ml/cached_series.py` reads that file first.

The 50Y file is NOT repairable and this entry should not be read as awaiting its repair. `data/XAUUSD_50Y.csv` is 7,821 of 15,197 bars (51.5%) ENTIRELY FLAT (open == high == low == close), and 48 of its 700 months carry a single distinct close across every bar in the month. Its 308 geometry violations are the smaller problem: cleaning those would still leave a file that is half synthetic, and freezing it would produce an artifact carrying a digest, a manifest and zero impossible bars — indistinguishable from a genuinely clean one. The repository already excluded this file from automatic selection in three docstrings; as of F257 the freezer ENFORCES it, refusing any source above 25% flat bars (the accepted file measures 12.4%).

So the honest status is: the defect is FIXED for the file the platform trains on, and the second file is permanently out of scope rather than pending. What remains open is narrower and is stated in the fix below.
- **Write this test first** The 40Y path is complete. For the 50Y file there is nothing to do that would make it usable, and the freezer now refuses rather than producing a misleading artifact. This entry stays OPEN only for the residual: `data/XAUUSD_40Y.csv` itself must remain unrepaired in place — re-running the freeze has to reproduce the same cleaned bytes from the same source — so the raw file's 463 geometry and 31 weekend bars remain present by design, and the audit on the RAW file will keep reporting them. That is the intended end state, not an outstanding task.
- **Verify** `python3 scripts/audit_market_dataset.py --csv data/XAUUSD_40Y.csv`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — `scripts/audit_market_dataset.py` on both committed files

#### DRIFT-UNMEASURED-TRADED-LIVE · An unmeasured drift state was treated identically to a healthy one, including for live orders

- **Priority** FIXED · **Area** RISK
- **Measured now** 20 test function(s) present across 2 cited file(s)
- **Fix** `_drift_refusal` refused only `drift_detected` and allowed every other state by falling off the end of the function, so `warming_up`, `reference_insufficient`, `not_monitored`, `unmeasured`, a missing source, a raising source, an unreadable report and any status string added later were all indistinguishable from verified health at the point of order. That was defensible while there was no live path: the only cost of trading an unmeasured model was paper P&L. It stopped being defensible the moment an order could reach a real-money venue. OD-04: detected drift blocks paper and live; an unmeasured state refuses LIVE and allows PAPER with an explicit warning. Enumerating the SAFE cases and defaulting to refuse-on-live inverts the old logic, so a fifth state cannot silently become healthy. Whether a process routes live is decided by the destination (`FEATURE_LIVE_TRADING`, `BROKER_TYPE`, `OANDA_ENVIRONMENT`, `OANDA_PRACTICE`, `TRADING_MODE`) and fails closed: if it cannot be determined, it is treated as live. Proven through `PreTradeGate.check`, the gate `TradeExecutor` and `brain` actually construct, not only through `validate_trade` — a policy that is correct but never reached is inert, which this audit has now found four times.
- **Write this test first** A live process refusing an order on a real unmeasured model in production, which needs a live account to observe honestly.
- **Verify** `python -m pytest tests/unit/test_unmeasured_drift_refuses_the_real_order_route.py tests/unit/test_unmeasured_drift_is_blocked_for_live_and_allowed_for_paper.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — owner decision OD-04

#### FILL-RECORD-AND-LEDGER-POST-WERE-SEPARATE-WRITES · A fill could leave a local record claiming it was booked next to a ledger that did not contain it

- **Priority** FIXED · **Area** FINANCE
- **Measured now** fill record and ledger postings share one transaction, called by api/trading.py, execution/trade_executor.py
- **Fix** The best-effort version reported the accounting state honestly, which was necessary but not sufficient: honesty about a split write is not the same as not having one. A local fill row saying 'booked' beside a ledger missing the postings is worse than no row at all, because every consumer treats the row as truth.

`finance/fill_posting.py::record_fill_in_one_transaction` now writes the local fill row and the ledger postings in ONE transaction: `LedgerService.create_transaction` grew a `session` parameter that joins an outer transaction (add + flush, no commit) instead of opening and committing its own. A failed post rolls the fill row back; a failed fill insert rolls the postings back.

**What this guarantee cannot mean, stated because it bounds the claim.** The broker has already filled by the time any of this runs. No local transaction can un-execute a fill at a venue. What rolls back is the local RECORD, leaving a state that says 'this happened at the broker and we have not accounted for it' — which is exactly what reconciliation exists to chase and what the caller now reports. Claiming more would be the overstatement this whole body of work is meant to remove.

BUILDING IT EXPOSED TWO BUGS THAT THE TESTS THEN CAUGHT. First, `create_transaction` rebound its `session` local inside the idempotency probe and closed it, so `_owns_session = session is None` was False on the ORDINARY path — nothing was ever committed and every post silently vanished (6 existing ledger tests failed immediately, which is the only reason it was found). Second, the atomic path originally handed the ledger service a session FACTORY, so it opened a second connection and committed there: the rollback then undid the fill row and left the postings committed, reproducing the exact split state the function exists to prevent.

The first attempt to mutation-test this was itself wrong: reverting `rollback()` to `commit()` SURVIVED, because a failed post aborts the whole SQLite write anyway and the commit writes nothing. Nor could a separate-connection mutant be killed by the ledger-fails scenario — with a separate connection the ledger has NOT committed when the fill rolls back, so both designs look identical. The discriminating case is the other direction: ledger succeeds, fill insert fails. That test now exists, and the separate-connection mutant dies on it.
- **Write this test first** REST still posts every fill as a trade_open with no matching REST-side close posting, so a position closed through REST leaves its margin reserved until the executor or reconciliation deals with it. The executor path is complete; the REST close route is not.
- **Verify** `python -m pytest tests/unit/test_a_fill_and_its_ledger_post_are_one_transaction.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — owner decision #2 (`transactional`), implemented in `finance/posting_spec.py` (an earlier attempt placed it in execution/accounting_bridge.py; the layering gate refused that edge)

#### GATE-M-OVERSTATED-ITS-OWN-VERDICT · Gate M passed while printing that the ML underperforms, and claimed a superiority its own numbers contradict

- **Priority** FIXED · **Area** ML
- **Measured now** 13 test function(s) present across 1 cited file(s)
- **Fix** Gate M's pass branch printed 'the ML beats the rule baseline' on a run whose log said 'ML UNDERPERFORMS the rule baseline (-1.2pp)'. The pass was carried by ADR 0058's economics clause, which is a legitimate documented standard, but the message asserted directional superiority that was false on the very run printing it. Two further facts had to be established before the number could be described honestly, and both were: `ml/ab_baseline.py` trains its own `XGBClassifier` and loads NO served artifact, and it charges NO transaction costs. So its Sharpe 3.03 and the cost-adjusted ledger Sharpe 0.6841 are not two estimates of one quantity — they are a costless measurement of a different model. Message and header now say REGRESSION GUARD and name the incomparability; `docs/audit/MODEL_METRICS_RECONCILIATION.md` states what each of the four numbers measures. Known limitation recorded rather than papered over: `AB_MIN_LIFT` defaults to 0.0 and the economics clause covers the losing case, which makes the accuracy clause vacuous — no threshold separates a real accuracy edge from noise. Making Gate M cost-aware is owner decision OD-05, because it could flip a green gate red.
- **Write this test first** An owner decision on OD-05 (charge a cost inside `ab_baseline`), and a non-zero `AB_MIN_LIFT` that is not covered by the economics fallback.
- **Verify** `python -m pytest tests/unit/test_the_models_four_numbers_stay_reconcilable.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — read the pass message against the log line directly above it

#### GATE-M-PASSED-ON-A-MODEL-THAT-COULD-NOT-CLASSIFY · Gate M's ML arm emitted one class for 97% of bars and the gate passed it on economics

- **Priority** FIXED · **Area** ML
- **Measured now** 42 test function(s) present across 2 cited file(s)
- **Fix** Gate M compared a trained XGBoost against a trend rule and passed on ADR 0058's economics clause (costed Sharpe 2.889 vs 2.720). It was passing on the economics of a model whose prediction was 'up' for **97% of out-of-sample bars**: `prediction health: DEGENERATE — up_share=0.970 p05/50/95=0.551/0.551/0.553 distinct=15`. Its -1.2pp accuracy 'loss' was arithmetic, not a finding, and its Sharpe edge was the base rate held long. Every number the gate read was correctly computed from an object that cannot classify, which is why accuracy and AUC could not detect it — they measure agreement with labels, and a constant agrees with the prior.

Root cause, isolated by elimination rather than by re-tuning: the target is correct (corr 0.929 with the forward-5 direction), class balance is 44.7/55.3, the features carry signal (a plain logistic regression on the same 100 columns spreads 0.09-0.84 and scores 0.5608), and raw XGBoost spreads normally (54.7% up, range 0.061-0.929). The collapse appears only with `CalibratedClassifierCV(method='isotonic', cv=3)`, which averages three isotonic maps of which **one fitted a floor of 0.500** — it cannot emit a value below 0.5, and with three equal-weight folds it floors the ensemble above the boundary for nearly every input. `ml/prediction_health.py` now measures this before any verdict is reached, and Gate M fails closed when the measurement is absent or unhealthy. docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md records the full elimination.

Deliberately NOT done: swapping isotonic for sigmoid, dropping cv=3, or re-running the sweep until a number improves. That would replace a diagnosed fault with an undiagnosed one that looks better.
- **Write this test first** Re-run the configuration sweep against a pipeline that can emit both classes, with prediction health asserted per candidate. That is compute the owner should choose to spend.
- **Verify** `python -m pytest tests/unit/test_prediction_health_catches_a_collapsed_classifier.py tests/unit/test_gate_m_ml_edge_injections.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — found by adding an output-distribution check, which fired on the first run

#### LEDGER-HAS-NO-ACCOUNT-DIMENSION · Ledger balance nets balanced double-entry to zero, and a DB error returns 0 rather than an error

- **Priority** FIXED · **Area** FINANCE
- **Measured now** get_account_balance distinguishes ledger accounts
- **Fix** Two structural defects in `LedgerService.get_account_balance`, both confirmed by reading the code.

**1. Balanced entries sum to zero.** Every entry is written as a debit/credit pair of equal amount against a single `account_id` — `_post_trade_to_ledger` writes `debit trading_capital / credit position_margin` for the same notional, both stamped with the same `account_id`. `get_account_balance` then sums credits minus debits across that one dimension. A balanced set of pairs therefore nets to **exactly zero**, always, by construction. There is no ledger-account dimension to separate trading capital from position margin, so no per-account balance can be computed from this schema.

**2. A database error returns `Decimal(0)`.** The `except` branch logs a warning and returns zero — indistinguishable from a genuinely empty ledger. Rule 2 of this register is that an unmeasured value is absent, never zero; this returns zero for a failure.

FIXED under owner approval (full chart of accounts). `ledger_account` added to `LedgerEntry`, constrained in the database to a fixed set, and migration `lz7a1b2c3d4e` backfills pre-existing rows to **`unclassified`** rather than guessing which side of each pair was capital and which was margin — that information is genuinely absent, and reconstructing it from memo text would manufacture an audit trail that LOOKS reconciled and is not. `unclassified_total()` measures the gap instead of hiding it.

Two further defects surfaced while making the balance work at all, both hostile:

**The query had never executed.** It called `func.case(..., else_=...)`. `case` is a top-level SQLAlchemy constructor; `func.case` builds an arbitrary SQL function and takes no keyword arguments, so every call raised TypeError — and the blanket `except Exception: return Decimal(0)` converted that crash into a plausible zero. The balance was wrong by construction AND never ran.

**The sign convention was inverted.** Credits were summed positive — the convention for a liability — so an open trade reported margin = -1500 and capital = +1500, each the negation of the account it was named after. Now debits are positive and the convention is asserted by a test, because two conventions differ only by a sign and look identical.

A failed balance read now RAISES. Returning zero made a broken query indistinguishable from an empty ledger.
- **Write this test first** Reconciliation should consume `unclassified_total()` and report it as a chased gap. No historical balance can be reconstructed for pre-migration rows.
- **Verify** `python -m pytest tests/unit/test_ledger_balance_is_meaningful.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — whole-platform review, verified in this pass at `finance/ledger.py:450`

#### LEDGER-HORIZON-MISLABELLED · The trade ledger measured 1-bar returns for a model the registry says predicts 5 bars ahead

- **Priority** FIXED · **Area** ML
- **Measured now** 7 test function(s) present across 1 cited file(s)
- **Fix** `scripts/reconstruct_trade_evidence.py` builds every row from `shift(-1)` — a one-bar forward return — while `registry.json` records `horizon: 5` for `xgb_horizon5_v3`, the model whose probabilities fill the ledger. Measured rather than inferred: the ledger's `raw_return` correlates 0.9999 with a recomputed 1-bar return and 0.39 with a 5-bar one. The ledger carried no `horizon` field, so nothing could catch it.

**Repaired 2026-11-14.** `MEASURED_HORIZON = 5` is now the shift the script uses, the ledger declares `horizon`, `validate_trade_evidence` refuses a ledger whose horizon disagrees with the registry's model, and the ledger was rebuilt at horizon 5 (Sharpe 0.6822 over 752 rows, registry corrected through `record_verified_trade_evidence`).

**The materiality hypothesis was wrong, and rebuilding the ledger is what disproved it.** A 1-bar Sharpe should understate a 5-bar Sharpe by about sqrt(5), and 0.6841*sqrt(5) = 1.5297 against the superseded registry figure of 1.52 — a coincidence that suggested the removed claim might have been right. Reconstructed at each horizon: 1 bar 0.6841, 3 bars 0.4360, 5 bars **0.6822**, 10 bars 0.2426. Going from 1 bar to 5 scales the mean and the standard deviation by the same ~2.07, so mean/std is invariant; sqrt(H) applies to the dispersion of independent increments, not to their mean. The 1.52 is NOT rehabilitated.

So the finding is PARTIAL: the labelling is genuinely wrong and worth fixing, and the verdict it was suspected of distorting is unaffected — Gate D's 0.684 survives an input that was mislabelled at every horizon from 1 to 10. That robustness was not knowable until the rebuild, which is the reason to record it rather than quietly relabel.
- **Write this test first** Rebuild `trade_evidence.json` with an explicit `horizon` field validated against the registry, so a reader can tell what a row means without reading the script.
- **Verify** `python -m pytest tests/unit/test_the_ledger_horizon_matches_the_model_it_binds.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — found chasing the Gate M vs Gate D Sharpe gap, verified against the CSV

#### LEDGER-POSTING-IS-BEST-EFFORT · A confirmed fill is reported successful even when the authoritative ledger write fails

- **Priority** FIXED · **Area** FINANCE
- **Measured now** ledger post failures propagate or are recorded durably
- **Fix** `_post_trade_to_ledger` catches every exception, logs "trade is executed but not recorded in the authoritative ledger", and returns normally. The caller then returns `ExecutionResult(success=...)`. So a fill whose accounting write failed is indistinguishable from one that succeeded.

The docstring defends this — the broker has already filled, so the trade is real and a ledger gap is a reconciliation issue rather than a reason to disown the fill. That reasoning is sound and is why this is an OWNER finding rather than a bug: the trade genuinely cannot be un-filled. But "the trade happened" and "the books record it" are different claims, and the result object currently conflates them. A reconciliation service cannot fix a gap it was never told about.

FIXED under owner decision. `ExecutionResult` now carries `accounting_state` (POSTED / UNCONFIRMED / NOT_REQUIRED / UNKNOWN) and `accounting_error`, plus a `fully_recorded` property so a caller does not have to combine two fields in the right order. `_post_trade_to_ledger` returns `(state, error)` instead of swallowing. A fill the ledger rejected reports `success=True` (the broker DID fill it) but `fully_recorded=False`, and its message says NOT recorded in the authoritative ledger — so a caller reading only the text cannot conclude the books are right.

The default is UNKNOWN, never POSTED: a result built without an attempt cannot be mistaken for one that was posted. That distinction caught a real bug during the change — binding the state only inside the filled/partial branch made every routine rejection raise UnboundLocalError, converting a rejection into a crash. Found by the existing executor suite, fixed, and pinned by a test that asserts the binding precedes the branch.

NOT the same-transaction design. The owner's chosen direction is that the fill record and the ledger write share one boundary, so a ledger failure rolls the fill back and the order reports `unconfirmed`. That requires the fill record to be written by this process, which it currently is not — the broker holds it. Making the state visible is the prerequisite: without it, no transaction design can be verified. Tracked as its own remaining item.
- **Write this test first** Same-transaction fill+ledger boundary still outstanding: it requires an owned local fill record before the broker call, which is an OMS change rather than a ledger change.
- **Verify** `python -m pytest tests/unit/test_a_fill_that_the_ledger_rejected_is_not_reported_as_booked.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — verified at `execution/trade_executor.py:775`

#### MIGRATIONS-DO-NOT-PRODUCE-THE-MODEL-SCHEMA · A migration-built database could not post a ledger transaction at all

- **Priority** FIXED · **Area** FINANCE
- **Measured now** migration chain creates ledger_transactions.reversed_by
- **Fix** Found while making the ledger balance work. `ledger_transactions.reversed_by` is declared in `database/models.py` and was created by **no migration**. Both the idempotency lookup and the insert name the column, so on any database built from the migration chain every ledger post failed with `table ledger_transactions has no column named reversed_by`.

**Why this survived.** Tests build schema with `Base.metadata.create_all`, which reads the MODEL. Production builds schema with `alembic upgrade head`, which reads the MIGRATIONS. The two had drifted and nothing compared them, so the entire test suite was green while a migration-built deployment could not write a financial record. That is the same class of error as a test that cannot fail: the check existed and measured the wrong artefact.

Fixed in migration `lz7a1b2c3d4e`, which already alters this table. The new test fixture builds its database by running the real migration chain, so this drift cannot return unnoticed.

A comparable sweep of other model/migration pairs is warranted and NOT done here; this finding records the one verified instance and the method that found it.
- **Write this test first** Audit the remaining model tables against the migration chain. Prefer migration-built fixtures in any test that touches persistence.
- **Verify** `python -m pytest tests/unit/test_ledger_balance_is_meaningful.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-18 — rebuilding the schema from `alembic upgrade head` and posting through `LedgerService`

#### MODEL-ARTIFACT-AMBIGUITY · Two tracked .pkl artifacts with different digests, and the unsold one scores worse than a coin

- **Priority** FIXED · **Area** ML
- **Measured now** 65 test function(s) present across 2 cited file(s)
- **Fix** `ml/saved_models/` carried BOTH `advanced_oos.pkl` (sha 900b33a9) and `advanced_oos.dc7454d8b0ca.pkl` (sha dc7454d8) as tracked files, each with its own sidecar, and one of the sidecars describes bytes the other artifact does not have. That is what made the registry look like it disagreed with the tree. Measured: the registry names dc7454d8, that file is tracked, its sidecar binds its bytes, and `verify_active()` reports 'Integrity OK' — so the registry was never wrong. The retired file scores **0.4927** (worse than a coin) against the served 0.5734, and was reachable ONLY through `ml/__init__.py`'s Priority-2 fallback, which runs exclusively when `registry.json` is absent. A present registry that fails to load returns early and refuses substitution, so inference could never reach it — the file was unreachable and therefore invisible, which is worse than either being wrong or being absent.

Removed both the artifact and its sidecar, with a tombstone (`ml/saved_models/README_RETIRED_ARTIFACTS.md`) recording both digests, why the served one is authoritative, and how to recover the retired bytes from history. String references to `advanced_oos.pkl` were deliberately NOT rewritten: each is a default path, a health-probe filename or a trainer-output path under `${{ runner.temp }}`, none of them a claim about which artifact serves.

One detail left uncorrected on purpose: BOTH sidecars record `"model_file": "advanced_oos.pkl"`, so the surviving artifact's sidecar names a filename that no longer exists. That field was written by the trainer and is bound into the provenance story; rewriting a sidecar to match a later reorganisation is how provenance becomes fiction. The registry's `file` field is authoritative.
- **Write this test first** If the trainer is ever re-run and produces `advanced_oos.pkl` again, register it with a digest rather than letting it sit beside the served artifact.
- **Verify** `python -m pytest tests/unit/test_ml_verify_model.py tests/unit/test_model_gate_quality_and_identity_are_different_modes.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — owner decision OD-07

#### MONTH-MEAN-CLAIM-MEASURED-AT-THE-WRONG-TOLERANCE · A true leakage finding was nearly 'disproved' by testing exact equality against a tolerance claim

- **Priority** FIXED · **Area** DATA
- **Measured now** 9 test function(s) present across 1 cited file(s)
- **Fix** The registry's `metrics_caveat` says the leakage came from flat bars "priced at the month's mean close". An audit in this pass reported that claim FALSE, citing 0 of 812 flat bars in `data/XAUUSD_40Y.csv` matching their month mean exactly. Both parts were wrong. First, the caveat is about `XAUUSD_50Y.csv` — the file the trainer prefers — and measuring 40Y tests a different file. Second, the repository's own detector, `detect_synthetic_bars`, compares at `SYNTHETIC_MEAN_TOLERANCE = 0.002`; demanding exact equality tests a strictly harder hypothesis than the one the caveat makes, so a near-miss bar 0.1% off the mean reads as a disproof.

Measured at the correct file and the correct tolerance, the caveat is substantially supported and the file is WORSE than documented: `XAUUSD_50Y.csv` is **51.5% flat bars** overall (7,821 of 15,197) and **36.9%** in the 2016+ window, with **17.4%** of all bars (33.8% of flat bars) within 0.2% of their month mean overall and **22.9%** (62.0% of flat bars) in 2016+. The 40Y fallback carries the same signature at only 1.2%, so the training gate's preference for it was correct.

The `metrics_caveat` text stands unchanged; it was right. What changed is the audit: `scripts/audit_market_dataset.py` now IMPORTS `SYNTHETIC_MEAN_TOLERANCE` from `data_layer.orchestrator` instead of re-typing a threshold, so the audit and the gate cannot drift apart, and a test pins that a bar offset by half the tolerance is counted as sitting on the month mean.

The lesson is the general one: a stricter test than the claim is not a fair test of the claim. 'Disproving' a finding with an unstated extra assumption is how a real defect gets retired early.
- **Write this test first** `scripts/audit_market_dataset.py --csv data/XAUUSD_50Y.csv` must report the month-mean match count at 0.2% tolerance, and the constant must be imported, not re-typed.
- **Verify** `python -m pytest tests/unit/test_market_dataset_audit_catches_real_defects.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — this pass, measured from `data/XAUUSD_50Y.csv` and `data/XAUUSD_40Y.csv`

#### NO-WRITER-FOR-REALISED-EVIDENCE · After the kind check, no code path produced realised-trade evidence at all

- **Priority** FIXED · **Area** ML
- **Measured now** 15 test function(s) present across 1 cited file(s)
- **Fix** Closing the hole above made the promotion gate UNSATISFIABLE BY CONSTRUCTION: the only ledger in the tree is a reconstruction, and nothing anywhere wrote a realised one. That is honest and still useless — a gate no evidence can satisfy is indistinguishable from one that is broken, and the next person to hit it would weaken it. `scripts/record_paper_trade_evidence.py` turns `PaperTradingBroker._closed_trades` into a ledger: it COPIES the broker's `realized_pnl` and fills and divides, and never derives a return from a probability, which is the whole difference between it and the reconstruction. It refuses to write an empty or thin ledger rather than shipping a file that could later be mistaken for evidence, and it reports a losing paper run as losing rather than tuning until it passes. It binds the artifact paper inference actually uses (`serving_state()['paper']`, not `active_version()`, which is None because nothing promotes) and carries the registry's own paper-only label into the file. Measured on real invocation, as every other script in this audit had to be: it initially crashed on a missing snapshot and silently exited 0 through a shell pipe, both now covered.
- **Write this test first** One real paper run long enough to clear `--min-trades`, with the resulting ledger kept.
- **Verify** `python -m pytest tests/unit/test_paper_evidence_recorder_writes_real_evidence.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — consequence of RECONSTRUCTION-PASSED-THE-GATE, noticed immediately after

#### RECONCILIATION-COMPARES-AGAINST-PROCESS-MEMORY · Reconciliation compared the broker against an in-memory risk-manager figure, so it could not detect the failures it exists to find

- **Priority** FIXED · **Area** FINANCE
- **Measured now** run_forever derives its figures from posted ledger entries, labels the fallback
- **Fix** `run_forever` read `internal_balance = getattr(risk_manager, "current_balance", 0.0)` and compared the broker's reported balance against it.

Process memory is not a record of anything. It is re-derived at startup, resets on restart, and — decisively — is untouched by every failure reconciliation is supposed to catch: a fill whose ledger post silently failed, a movement posted twice, a movement posted to the wrong account. In each case the in-memory figure reflects the position, not the book, so the comparison either blames the broker for a bookkeeping error or passes clean while the books are wrong. A reconciliation that cannot fail on the cases it exists to detect is decoration.

Reconciliation now derives its figures from posted ledger entries. Equity is deposits minus withdrawals, minus realized P&L (credit-normal, so negative is profit), minus commission and fees; free balance is equity less margin committed to open positions.

DERIVING THAT IDENTITY CAUGHT A MISTAKE OF MINE. The first version summed the account balances and returned `-trading_capital`. Checked against a real migrated ledger — deposit 100,000, open 1,500 — it reported equity 101,500 where the truth was 100,000. `trading_capital` is the WASH account every other posting balances against, so its balance is the negative of the net effect of all of them and says nothing on its own. Had this shipped, every reconciliation would have been a false discrepancy, and the obvious remedy for that is to widen the tolerance — which would have silently disabled the check this entry is about. The identity is now verified against the migrated schema: funded + open margin gives equity 100,000 / balance 98,500; after close with +200 and 15 commission, equity and balance are both 100,185.

A ledger read failure still falls back to the in-memory figure, because the loop must keep running — but the fallback logs at error level, records `internal_figures_source` on the result, and explicitly warns when a 'matched' verdict came from memory rather than the book. A weaker verdict must never be readable as a stronger one.
- **Write this test first** The fallback path is still a fallback. If the ledger is persistently unreadable, reconciliation should eventually refuse to report rather than keep comparing against memory; that escalation is not implemented.
- **Verify** `python -m pytest tests/unit/test_reconciliation_compares_the_book_not_memory.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — whole-platform review; verified at finance/reconciliation.py run_forever

#### RECONSTRUCTION-PASSED-THE-GATE · A ledger reconstructed from the model's own probabilities passed the realised-trade gate at Sharpe 1.046

- **Priority** FIXED · **Area** ML
- **Measured now** 7 test function(s) present across 1 cited file(s)
- **Fix** `ml/saved_models/trade_evidence.json` declares `evidence_kind: reconstructed_from_oos_probabilities` and its own note says no order was placed. Adding 0.0005 to every return took its Sharpe from 0.684 to 1.046 and `validate_trade_evidence` returned **PASSED**. Every predicate that should have caught it passed for a real reason: `net = raw - cost` still reconciled exactly, because shifting a constant preserves it. So the gate was asking whether a ledger is SELF-CONSISTENT, which a fabrication is, rather than whether anything was EXECUTED, which only the ledger's declaration of its own kind can say — and `evidence_kind` was read by nothing in `ml/verify_model.py`. The consequence is the exact one the gate exists to prevent: a model could have been promoted to live on evidence that proves nothing about execution. Fixed by an allowlist (`REALIZED_EVIDENCE_KINDS`) that defaults to refusing an UNLABELLED ledger, since absence of a label is what a hand-written ledger looks like. `require_realized=False` is the integrity-only path, used by the quarantine check and by `record_verified_trade_evidence`, so a derivation can still LOWER a claim. Proven both ways: the shifting construction that passed now fails, and a genuinely realised ledger still passes — a blanket refusal would have looked just as fixed and been useless.
- **Write this test first** Hold the allowlist: any new evidence kind must be added deliberately, and a ledger with no kind must keep being refused.
- **Verify** `python -m pytest tests/unit/test_reconstructed_evidence_cannot_satisfy_the_realized_gate.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — found by mutating the committed ledger, not by reading the gate

#### REGIME-THRESHOLD-LEAKAGE-AND-A-TEST-THAT-COULD-NOT-FAIL · Tercile cutoffs were fitted on the full history; the regression test for it passed on the bug

- **Priority** FIXED · **Area** ML
- **Measured now** 5 test function(s) present across 1 cited file(s)
- **Fix** The rolling regime features were correctly shifted to be prior-only, but the high/mid/low tercile cutoffs were fitted on the COMPLETE history, so an early fold's regime label depended on observations that came after it. I tested the features for leakage and never tested the thresholds that classified them. Fixed by fitting each fold's cutoffs only on its own training prefix.

The re-run changes the published conclusion, in the opposite direction from what the leak would normally do. Under leaked thresholds volatility showed a 0.012 gap at p = 0.91; under causal thresholds it shows **0.150 at p = 0.0573** — the leak UNDERSTATED the effect twelvefold. The "there is nothing there to tell" conclusion I published was an artefact of the leak. It is still not significant (0.0573 fails even nominal 0.05; the Bonferroni bar is 0.0167), so the honest state is a live candidate the data cannot establish — materially different from a powered negative.

**The regression test for the fix could not fail.** Mutation-checked by reverting `_attach_regimes` to global thresholds: 2 passed, 2 passed. With `np.arange(100)` and the last 30 values set to 1e6, the sorted series is 0..69 then 1e6 x30, so the 33rd and 66th percentiles still land at 33 and 66 — inside the untouched range. The quantiles never moved, so the leak was unobservable through them. Perturbing DOWNWARD moves them decisively. Three tests were added: a downward perturbation, a direct check that the perturbation actually moves the global quantile before asserting invariance (a vacuous test proves nothing), and a structural check that the reference series stops before `train_end`. Both mutants now fail two tests each.
- **Write this test first** Re-run the 20-fold study on any change to the labelling path, and mutation-check every prior-only claim. A regression test that passes on the defect it describes is worse than none: it converts an open defect into a closed one.
- **Verify** `python -m pytest tests/unit/test_regime_thresholds_are_prior_only.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14/17 — `docs/audit/REGIME-THRESHOLD-FUTURE-LEAKAGE.md`, then this pass

#### REGISTER-PROBES-MEASURED-EXISTENCE-NOT-INTEGRATION · Four register probes reported FIXED for capabilities no production path used

- **Priority** FIXED · **Area** PROCESS
- **Measured now** the wiring probes require call expressions and strip non-code text
- **Fix** The control document said the atomic fill boundary was FIXED. It was not: `finance/fill_posting.py::record_fill_in_one_transaction` had zero production callers, and both order routes still used the separate `post_fill` sequence. The code was correct and the claim was false — the worst combination, because a reader who trusts the register stops looking.

The cause was the probes, and it was mine. `_p_fill_and_ledger_are_atomic` verified the helper's INTERNALS — shared session, outer-session capture, explicit rollback — and never asked whether anything called it. `_p_rest_fills_post` searched the whole of `api/trading.py` for `post_fill(` and returned FIXED on that basis; the OPEN path posts, the three CLOSE paths did not, and a file-wide search cannot tell the difference. Both are the same error: measuring whether a capability EXISTS rather than whether it is USED.

Fixing them exposed the error twice more. The atomic probe's first wiring check matched the function name inside a docstring and passed with no callers at all; it now strips docstrings and line comments and requires a call expression in parsed code. The close-route probe's first rewrite sliced the route body from the first textual mention of its name, cutting it short before the helper call and reporting a false OPEN; it now anchors on the definition and the next decorated route.

Each is now mutation-verified in the direction that matters: removing the callers flips the atomic probe to OPEN, and removing one close route's accounting flips the other. A probe that cannot fail on the defect it describes is the same category of problem as the defect.
- **Write this test first** This is a recurring failure mode in this repository, not a one-off. Every probe should be mutation-checked against the defect it claims to detect before its entry is marked FIXED, and the check belongs in the register's own test suite rather than in a reviewer's memory.
- **Verify** `python3 -m pytest tests/unit/test_production_routes_use_the_atomic_writer.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — found by external review of commit a64f6afa; the register itself was the defect

#### REST-FILLS-NEVER-REACHED-THE-LEDGER · The REST order route reported success for fills it never wrote to the ledger, and closed positions never released their margin

- **Priority** FIXED · **Area** FINANCE
- **Measured now** REST open and all three close routes post through the atomic writer; executor close posts at entry notional
- **Fix** Two execution routes kept two different sets of books, and one of them kept none.

**The REST route never posted at all.** `api/trading.py:_record_fill` called the broker, recorded a position, broadcast a WebSocket fill, sent a push and an email, incremented Prometheus counters and returned `status: success`. It did not write a ledger entry — not 'wrote and swallowed the error', never wrote. Every order placed through REST produced a position the dashboard could see and a double-entry book that did not contain it. `TradeExecutor` did post, so the same trade placed two different ways produced two different books, and only one existed.

**The executor's own close path never posted either.** `_execute_close` released the broker position, updated the risk manager's equity, notified the streak tracker and the signal filter — and never called `_post_trade_to_ledger`, the method sitting in the same class that its own open path calls. Every closed trade therefore left its margin reserved in the book for ever: `position_margin` grew with the number of trades ever placed rather than the number currently open, and free balance (equity minus margin) decayed toward nothing over a long run. Nothing caught it because the in-memory risk manager was updated correctly and the two figures were never compared — which is precisely the reconciliation defect fixed in the same pass.

Both routes now post through `finance/posting_spec.py::post_fill`, one spec of the postings used by both, so they cannot drift into describing different books. The REST response carries `accounting_state` and `accounting_error`; `status` still reports the BROKER's outcome because that is what it has always meant and callers size their next order from it, and a fill the books did not record is still a fill. What must never happen again is a response that gives the caller no way to tell the two apart.

**A third defect surfaced while verifying the fix.** Margin was released at the EXIT notional rather than the ENTRY notional it was reserved at. That is not a rounding difference: the gap lands in the wash account and never reaches `realized_pnl`, so the same profit is counted twice — once as released margin, once as booked P&L. On a real ledger, open 1 @ 1500 then close 1 @ 1550 with +50 P&L left `position_margin` at -50 instead of 0 and free balance wrong by the size of the move. Found only because the round trip was run against a migrated database and the resulting balances were checked against the accounting identity, not against the numbers the code had just written.
- **Write this test first** The REST path posts as a `trade_open` on every fill; a REST-side close still has no posting route of its own, so closing through REST leaves the margin reserved until the executor or reconciliation deals with it. Same-transaction fill+ledger boundary also still absent.
- **Verify** `python -m pytest tests/unit/test_rest_fills_reach_the_ledger.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — whole-platform review; the REST route and the executor close path were read line by line

#### RETRAIN-ROUTE-COULD-NOT-RUN-A-JOB · The retrain route refused honestly, and nothing behind the refusal could train a model

- **Priority** FIXED · **Area** ML
- **Measured now** the route creates a real job and reports its recorded state; the runner checks exit code AND artifact presence before `succeeded`, records queued/running/failed/timed_out/abandoned, enforces idempotency per (model, spec) so two trainings cannot share an output directory, and never promotes. Measured end-to-end 2026-11-14: a smoke retrain ran to exit 0 in 23.2s, produced 10 artifacts, and was recorded `succeeded` with 'NOT promoted' in its detail. Mutation-verified: trusting the exit code fails 2 tests, removing idempotency fails 1.
- **Fix** `POST /api/superadmin/ml/retrain/{model}` originally called the FastAPI route function `api.ml.trigger_retrain` directly, which raised a `TypeError` that was swallowed, and then answered `retrain_queued`. Nothing was queued. It was changed to return 501 — 'Retrain is not available: no per-model training job is wired. No job was queued.' — which was honest and was still not a runner. An operator asking the platform to retrain a model got a correct refusal with nothing behind it.

`ops/training_job_runner.py` is the runner. The design constraint that produced it is the old defect read backwards: **it must not be able to report a job that did not run.** A row is written in `queued` before the process starts; the state moves only from an observed outcome (exit code, signal, timeout); and `succeeded` additionally requires the expected artifacts to EXIST, so a training script that exits 0 having written nothing is recorded as `failed` with the reason. A caller supplies a model name and typed numbers, never an argv, so an authenticated request cannot become arbitrary execution as the service user. Idempotency is keyed on (model_name, spec_digest): two concurrent 6-hour trainings into one output directory would corrupt each other. Nothing is promoted — a job that could make itself live would be the most dangerous thing in the application.

`reconcile_orphans()` marks a job left `running` by a restart as `abandoned`, because otherwise the idempotency check returns a job that will never finish and that model can never be retrained again without a database edit.

Measured end-to-end on 2026-11-14, not asserted: a smoke retrain through the runner reached exit 0 in 23.2s and earned `succeeded` after producing 10 artifacts, with 'NOT promoted' written into its detail. The five failure shapes were driven against real child processes — exit-0-no-artifacts, partial artifacts, non-zero exit, hang-then-timeout, and unstartable interpreter — and each reached the right terminal state. Mutation-verified: trusting the exit code fails 2 tests and removing idempotency fails 1.

**What this does not fix.** `ML-RETRAIN-DEAD` and the model findings remain: a runner makes retraining POSSIBLE, and the measured outcome of retraining on this feature set is still at-or-below baseline (58 configurations, a 56-scenario ablation, an 8-symbol walk-forward). The runner removes the excuse, not the conclusion.
- **Write this test first** Five injections, each asserted to flip the probe to OPEN: drop `create_job` from the route; return a literal 'queued'; skip the artifact-existence check; remove the unique active-spec index; delete the runner. Plus the behavioural suite over real processes — exit-0-no-artifacts must be `failed` and artifacts-present must be `succeeded`, or the gate is dead in one direction.
- **Verify** `python3 scripts/correction_register.py --id RETRAIN-ROUTE-COULD-NOT-RUN-A-JOB`
- **Full evidence** 2026-11-14 — owner decision: build the job runner

#### STUDY-HAD-17PCT-POWER · The regime study could detect its own hypothesised effect 17% of the time, and said nothing

- **Priority** FIXED · **Area** ML
- **Measured now** 7 test function(s) present across 1 cited file(s)
- **Fix** The 8-fold walk-forward produced a null for volatility, trend and compression, and that null was reported as a finding. It was close to uninformative: simulated power to detect an 0.08 gap with 469 bars per fold is **0.17**, and no effect up to 0.10 reaches 80% power. Roughly five in six real regime effects would have been missed.

The mechanism is not obvious and is worth recording. The evaluation span is FIXED at 3,753 bars, so bars per fold FALL as folds rise (469 at 8 folds, 187 at 20) and every per-fold estimate gets noisier. What rising fold count actually buys is a finer permutation grid, and that dominates — 0.17 power at 8 folds, 0.88 at 10, 0.99 at 20 — but not because the individual numbers improved. They got worse.

Re-run at 20 folds (99% power, minimum detectable gap 0.08), every regime gap collapsed: volatility 0.058 -> **0.012** (p = 0.91), trend 0.084 -> **0.008** (p = 0.90), compression 0.092 (p = 0.20). The apparent effects at 8 folds were the noise floor being read as signal. The answer moves from "we could not tell" to "there is nothing there to tell", which is the stronger and more useful negative.

The script now computes and prints its own power: `power_by_true_gap`, `minimum_detectable_gap_at_80pct`, and whether the design is `underpowered`. It also labels the figure an upper bound, because the simulation assumes independent folds while real folds share training data and drift. Seven tests pin the behaviour, including one that forces the sampled permutation path and checks it agrees with exact enumeration — the only thing verifying the approximation used above 20,000 splits.
- **Write this test first** Any future regime claim must come from a design with stated power at least 0.80 for the effect size claimed. A null from an underpowered design is not a finding.
- **Verify** `python3 scripts/regime_analysis.py --folds 20`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — measured by `scripts/regime_analysis.py --folds 8` and `--folds 20`

#### TRAINING-DATA-WAS-NEVER-FROZEN · Experiments were measured against a training set that could change under them

- **Priority** FIXED · **Area** DATA
- **Measured now** frozen artifact reproduces: c102c2e1852b (6571 rows)
- **Fix** Every accuracy figure in this repository was measured against `data/XAUUSD_40Y.csv` read directly, which carries 463 impossible OHLC bars and 31 weekend bars. Repairing that in place would change the training set between runs and make every result unfalsifiable — you could no longer tell whether a number moved because of the model or because the bars moved.

`scripts/freeze_market_dataset.py` now produces `data/frozen/XAUUSD_40Y_frozen.csv` (sha256 `c102c2e1852b...`, 6,571 rows) with a manifest recording every step and its row count: 31 weekend bars removed; 441 bars with impossible OHLC repaired by widening the high/low envelope; 813 flat bars retained. The freeze is byte-reproducible (two runs produce the same digest) and `--check` re-derives the frame and compares digests, so the committed artifact can be proven to still match its stated provenance.

Two deliberate choices. **Widening, not dropping**: removing 441 bars would delete them non-randomly and bias the window toward whichever bars happened to look plausible. **open and close are never altered**, because they build the direction target — a test asserts they are untouched, and a mutation that changed close failed it. One honest side effect is documented rather than hidden: the 2009-11-23 source bar has open == close == low with an impossible high below them, so widening collapses it to flat and the frozen file has 813 flat bars against the source's 812.
- **Write this test first** All future training and evaluation must read the frozen artifact, never the raw CSV. Re-freezing requires a new manifest and a re-run of every reported figure.
- **Verify** `python3 scripts/freeze_market_dataset.py --csv data/XAUUSD_40Y.csv --check`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — `scripts/freeze_market_dataset.py`, owner decision on this pass

#### TRAINING-IGNORED-THE-FROZEN-DATASET · The trainer defaulted to the raw CSV and merely warned about a model that cannot classify

- **Priority** FIXED · **Area** ML
- **Measured now** 10 test function(s) present across 1 cited file(s)
- **Fix** Two defects in `ml/train_advanced.py`.

**1. The frozen dataset was never used.** The loader defaulted to `data/XAUUSD_40Y.csv`, which carries 463 impossible OHLC bars and 31 weekend bars, even after `data/frozen/XAUUSD_40Y_frozen.csv` existed with a recorded digest. Results measured on the raw file are not comparable with frozen-dataset results, and because the raw file can be repaired between runs, a number that moved may have moved because the BARS moved. The frozen file is now preferred, with an explicit log line naming it; an explicit `--cached-csv` still wins; and if the frozen file is missing the fallback to raw WARNS rather than happening silently.

**2. Prediction health only warned.** A run whose model emitted a single class logged "DEGENERATE" and then printed accuracy, AUC and a binomial p-value for it — so the one object that could not classify produced the most confident-looking output in the sweep. That is the mechanism behind sixty configurations being rejected as "no edge in the data". A degenerate result now sets `promotion_eligible = False` with a stated blocker and the metric block is skipped. The run is still recorded rather than raised: "this configuration cannot classify" is a finding worth keeping, and aborting `main()` over it would lose the rest of the CLI run.

Both fixes are mutation-checked: reverting the frozen preference or re-enabling promotion eligibility each fails a test.
- **Write this test first** Every training consumer must read the frozen artifact. `ml/prediction_health.py::assert_usable` exists for call sites that must hard-fail rather than record-and-continue.
- **Verify** `python -m pytest tests/unit/test_training_reads_frozen_and_refuses_degenerate.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — whole-platform review, verified in this pass

#### REGIME-DOES-NOT-EXPLAIN-THE-WALK-FORWARD-SPREAD · Volatility, trend and compression each fail to separate the folds that had edge

- **Priority** OPEN · **Area** ML
- **Measured now** 12 test function(s) present across 1 cited file(s)
- **Fix** Eight walk-forward folds gave selective accuracy 0.398 / 0.473 / 0.473 / 0.505 / 0.548 / 0.613 / 0.613 / 0.723 — mean 0.543 ± 0.103. The mean is not the finding; the SPREAD is. The hypothesis tested here was that the good folds share a market character the others lack, which would convert "no edge" into "edge in an identifiable state". All three candidate regimes were labelled from information strictly prior to the bar labelled (rolling statistics shifted so the label at t never sees bar t; proven by a test that perturbs bar t and asserts the label does not move).

**None separates.** Volatility: high 0.578 (n=3) vs mid 0.520 (n=3), gap +0.058, p = 0.70. Trend efficiency: high 0.590 (n=4) vs mid 0.505 (n=3), gap +0.084, p = 0.40. Range compression: only one group reaches n>=2, so no comparison is possible at all. Every dimension also fails a power check: with 8 folds the smallest p-value the design can produce is 0.0286 against a Bonferroni bar of 0.0167, so this study CANNOT reach significance whatever the data say.

One intermediate result is worth recording because it nearly became a false positive. An earlier revision of the regime features carried a redundant one-bar offset on trend efficiency and produced a trend gap of 0.131 that cleared the effect-size bar. Removing the offset — which changed no leakage property at all, both versions were prior-only — moved fold 7 into the high group and the gap fell to 0.084. **The "effect" was an artefact of a one-bar window shift.** A permutation test would have reported p = 0.14 and refused it even before that, which is why the test is part of the script and not an afterthought.

Conclusion: the fold spread is NOT explained by volatility, trend or compression. It is either luck, or a regime these three labels do not capture. Both readings forbid sizing the selective engine, and neither justifies more model capacity.

FOLLOW-UP, same day: the 8-fold null was then shown to be underpowered and the study was re-run at 20 folds. See STUDY-HAD-17PCT-POWER; the regime gaps collapsed further and the finding is now a powered negative rather than an inconclusive one.
- **Write this test first** None outstanding for this finding; the power follow-up is tracked separately.
- **Verify** `python3 scripts/regime_analysis.py`
- **Skills** `verification-before-completion`
- **Full evidence** 2026-11-14 — `scripts/regime_analysis.py` on the frozen dataset, 8 purged folds

#### A9 · `UNIQUE(client_order_id)` is documented as the duplicate-fill guard and never fires

- **Priority** OWNER · **Area** Money
- **Measured now** 16 writer(s)
- **Fix** Make it live (writers persist the id, `IntegrityError` becomes the duplicate signal), drop the constraint, or leave it latent as it now stands. If it is made live, feed it from `trade_executor`'s 64-bit id — never from `execution/oms.py`, whose `str(uuid.uuid4())[:8]` is 32 bits against a globally unique index.
- **Write this test first** Under option 1: a test inserting the same client_order_id twice and asserting the second is refused, not silently accepted.
- **Verify** `python scripts/correction_register.py --id A9`
- **Skills** `hopefx-money-precision`, `hopefx-dead-controls`
- **Full evidence** docs/ai/MASTER_OUTSTANDING.md §A9

#### F146 · Drift is measured and does not block by default

- **Priority** OWNER · **Area** ML
- **Measured now** ADR 0019 accepted and honoured: DRIFT_BLOCK and MODEL_QUALITY_BLOCK default on, threshold 3.0 agrees across code and the deployed chart
- **Fix** The block path exists and works — proven in both directions by injection — but the code default ships false while all four deployment surfaces set it true. Recorded for decision in ADR 0019, which also carries the two riders this finding omitted: `MODEL_QUALITY_BLOCK` is advisory for the same reason and its own comment ties it to this default, and `DRIFT_Z_THRESHOLD` is 4.0 in code against 3.0 in the deployed chart. The decision is not the one-line flip it looks like: measured 2026-09-13, 12 of the 14 features over the threshold had a live value of exactly 0.0, because a feature the pipeline cannot supply is zero-filled before the guard sees it. The guard is largely measuring imputation, so blocking on it today converts a feed outage into a total trading halt reported as `feature_drift`. Separate the two before flipping the default — `python scripts/drift_guard_report.py` shows the split.
- **Write this test first** Whichever default is chosen: a test that shifts a feature past the z-threshold and asserts the configured behaviour — and one that asserts a zero-filled feature is not counted as drift, which is the half that decides whether blocking is safe.
- **Verify** `python scripts/correction_register.py --id F146`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 1

#### MODEL-PROVENANCE-DISAGREES · A validation timestamp could be mistaken for the model's training timestamp

- **Priority** OWNER · **Area** ML
- **Measured now** the meta file's trained_at and the sha-bound registry agree to within 0.0 day(s)
- **Fix** The probe previously selected `validated_at` before `trained_at`, so validation time could be mistaken for when the artifact was trained. It now compares only the sidecar's `trained_at` with sha-bound active-registry provenance; absent or malformed training timestamps return UNVERIFIED, never FIXED. Regression tests prove a validation-only sidecar cannot close the finding and a disagreeing `validated_at` cannot override a matching `trained_at`. The current trained-at evidence agrees; the model's separate freshness decision remains measured by MODEL-166-DAYS-OLD. Historical non-authoritative registry rows do not determine the active model's age.
- **Write this test first** tests/unit/test_correction_register_gate.py — validation-only metadata is UNVERIFIED, matching trained_at is FIXED regardless of validated_at, and malformed trained_at is UNVERIFIED.
- **Verify** `python scripts/correction_register.py --id MODEL-PROVENANCE-DISAGREES`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** This session, 2026-10-11 — independent review found the probe preferred validated_at

#### SEC-ROTATE · Rotate the credentials exposed outside the repository

- **Priority** OWNER · **Area** Security
- **Measured now** both credentials are recorded as rotated with the location, the refusal evidence and the repository check, in docs/security/CREDENTIAL_ROTATIONS.toml; no vck_-shaped value is in the tracked tree, and scripts/scan_git_history_for_secrets.py finds none in any reachable object
- **Fix** Two credentials. (a) The superadmin credential named in the AI Core spec as item 6 — 'above everything in this plan'. Its location is still unconfirmed: the tracked working tree reads as placeholders, so the file or commit holding it has to be named before it can be rotated. (b) A Vercel token (`vck_…`) was pasted into a chat session. It was never written to disk or into any commit — verified — but it left the machine, so it must be rotated. The tracked working tree reads as placeholders; `prop_firm_mode.json` and `.env.example` are committed deliberately and must stay placeholder-only. **Owner decision 2026-11-04: rotate both now, superadmin first.** `docs/runbooks/credential-rotation.md` carries the order (the higher authority first, and revoke before issuing a replacement), the verification that the old value is refused, and the record that closes this entry — rotation without that record is a memory, not a control.
- **Write this test first** None — this is a credential action, not a behaviour.
- **Verify** `detect-secrets scan (already in pre-commit)`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — spec item 6; this session

#### A8 · Two committed model artifacts fail the integrity baseline that gates their load

- **Priority** P0 · **Area** ML
- **Measured now** all 11 listed artifacts match their recorded sha256
- **Fix** `feature_scaler.pkl` and `stacking_ensemble.pkl` do not match the sha256 recorded in `ml/saved_models/model_checksums.json`. That file is not decorative: `ml/__init__.py::_verify_checksum` reads it on every load and, in production, returns False rather than bootstrapping — so `_try_load` returns None and the artifact is simply absent to the caller. Two consequences to fix together. (a) **Settled 2026-09-13 by git history, not by asking.** The manifest has ONE commit (`334e50f3`) and the artifacts hash to `d20ee7a6…`/`4714e96b…` AT THAT COMMIT while it records `b236e4aa…`/`dc33b5a1…` — so it never described any committed version of these files; it was wrong the moment it was written. The bytes on disk are neither the manifest's nor the leak's (`05efdbab`): they are `776b59cf`, *fix(ml): a missing feature reaches the model as neutral, not as -15 sigma (F145)* — a named, deliberate regeneration. So there was nothing to restore, and re-recording blesses a deliberate fix rather than an accident. Both entries re-recorded; `_verify_checksum` under APP_ENV=production went False -> True for both, verified by execution before and after. The evidence the two ever disagreed now lives here and in the commit, which is what the earlier caution was protecting. **Closed 2026-09-14.** `lstm_signal.pt` was listed and never committed. Inert to _verify_checksum, which only reads files that exist — but strictly MORE permissive than not listing it: in production an unlisted file is refused outright (MODEL NOT IN INTEGRITY BASELINE) while a listed one loads if its bytes match the recorded hash, so a record for a file nobody has ever shipped is a pre-approved load. It is a training target of `scripts/train_lstm_signal.py` and the only other use of the name is a training-job label in `api/ml.py`, so the entry went rather than the file arriving. All 11 remaining entries were then run through `_verify_checksum` under APP_ENV=production and all 11 returned True. (b) **Done 2026-09-13 — this half was never an owner decision.** `ml/advanced_predictor.py` guarded `if self._meta_scaler is not None`, so a refused or absent scaler removed the transform and fed RAW probabilities into a Ridge fitted on standardised ones. Its coefficients are in units of standard deviations from the training mean, so the output is not a probability of anything — and it was clipped into [0,1] and returned as the ensemble's answer. Success reported for work that did not happen, on the money path, behind a guard that reads like an ordinary None check. The blend is now extracted into `_blend_probabilities`; an unusable meta-blender falls through to the weighted average — the path this ensemble used before the blender existed, so it is a fallback rather than a halt — and logs at ERROR once per process instead of passing silently. `_try_load` still returns None identically for absent and refused, which matters less now its most consequential caller refuses rather than degrading. What REMAINS for the owner is (a): which side of each mismatch is wrong. Meanwhile `scripts/model_provenance_report.py --check` ratchets the surrounding debt — 12 ungated loaders, 7 unlisted artifacts — so it cannot grow while (a) is open, and deliberately does not block on the mismatches.
- **Write this test first** `tests/unit/test_model_artifact_manifest_gate.py::test_the_manifest_describes_exactly_what_ships` — fails on the pre-fix tree with `['lstm_signal.pt'] are recorded ... but do not ship`. It asserts both directions, because an artefact that ships WITHOUT an entry is the 7-unlisted debt and this must not quietly permit a new one. Still uncovered, and still worth writing: an injection test that corrupts a committed artefact and asserts the caller can tell refusal from absence.
- **Verify** `python scripts/correction_register.py --id A8`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/ai/MASTER_OUTSTANDING.md §A8

#### AML-UNREACHED · Every AML withdrawal rule is unreachable in production

- **Priority** P0 · **Area** Compliance
- **Measured now** the withdrawal path consults the AML gate (api/payments.py, monetization/affiliate.py, payments/wallet.py) and the ledger it counts against is written
- **Fix** `compliance/aml.py::check_withdrawal` enforces a single-transaction cap, a daily withdrawal count, a daily volume limit and sanctions/PEP screening. It is built correctly and wired correctly — `core/startup_factories.py::init_aml` hands it a session factory through the registered `aml` component — and it is never consulted. The gate itself was proved to work, called directly against a populated ledger: a 40,000 withdrawal was refused by the 10,000 single cap, and a 100 withdrawal was refused after six same-day rows by the 5-per-day rule. The defect is reachability, and it is doubled. `check_withdrawal` has exactly one production call site — `payments/wallet.py::debit_wallet` — inside the class WALLET-DEAD shows nothing calls. And the live endpoint that withdraws money, `POST /payments/withdraw`, never mentions it: it checks KYC through a dependency, a minimum amount and a rate limit, and returns. What is NOT true today is that money leaves unscreened — that endpoint is documented NOT YET PERSISTED, queues nothing and disburses nothing. That is exactly why this is worth fixing now rather than later: the day `FIAT_PROVIDER` is configured and the endpoint is made real, it would have disbursed without ever touching the gate, and the gate would still have looked wired at startup to anyone who read it. **Half-closed 2026-09-13**: `api/payments.py::_screen_withdrawal_for_aml` now consults the gate before the endpoint returns, refusing with a 403 carrying the gate's own reason. Strictness mirrors `require_kyc`, which guards the same endpoint — reject in production when the gate cannot be reached, pass through in development where nothing wires one, `HOPEFX_REQUIRE_AML_STRICT` overriding either way. The amount crosses as `Decimal(str(x))`, because the gate compares against Decimal thresholds. The single cap and sanctions/PEP screening therefore fire today. The daily count and volume rules still cannot, and no amount of work on this endpoint will change that: they read `wallet_transactions`, which nothing writes while WALLET-DEAD stands. That is why this reads PARTIAL rather than FIXED.
- **Write this test first** `tests/unit/test_withdrawal_is_screened_by_aml.py` — six of its ten tests fail on the pre-fix tree. A spy proves the call happens; a real `AMLGate` over a real session factory, driven through the endpoint, proves the refusal is real. The pair that pass both ways are controls: a sub-minimum request is still rejected on its own terms without consulting the gate, and a withdrawal under every limit is still allowed, so a gate that refused everything could not pass as a fix.
- **Verify** `python scripts/correction_register.py --id AML-UNREACHED`
- **Skills** `hopefx-dead-controls`, `test-driven-development`
- **Full evidence** Found while measuring WALLET-DEAD

#### CHART-GATE-VACUOUS · The deployed-chart safety gate emptied itself on the repoint it exists to catch

- **Priority** P0 · **Area** Config
- **Measured now** every synced path is resolved to (env, manifests) whether or not it is a chart, and a second positive control fails when a synced path yields neither
- **Fix** DEPLOY-CHART's suite proves the chart ArgoCD syncs states all three safety keys and ships the kill switch. Its header claimed it 'follows `spec.source.path` rather than naming a directory, so repointing ArgoCD moves the assertions with it instead of silently emptying them'. It did not: `_charts()` filtered synced paths to those containing a `Chart.yaml`, and every assertion iterated that list, so a path without one produced an EMPTY list and each `assert not missing` passed over nothing. Measured by repointing `spec.source.path` — `docs` (no manifest, no posture) and `invariants` (no yaml at all) BOTH left all seven tests green, and those are the original P0 exactly: ArgoCD syncing a path that carries none of the safety posture. `deployments/k8s` also passed, having checked nothing. Fixed by resolving every synced path to (env, manifests) — from values.yaml for a chart, from ConfigMap data and container env for a plain directory — and adding a second positive control, because the first asserts only that some Application names a directory and `docs` satisfies that.
- **Write this test first** tests/unit/test_the_deployed_chart_carries_the_safety_posture.py — `test_every_synced_path_is_checkable` is the new control. Red-green by repointing at the fixed revision: docs 7 pass -> 5 fail, invariants 7 pass -> 6 fail, deployments/k8s 7 pass -> 8 pass and now actually read. Every repoint was injected, measured and reverted; the two deployment files are byte-identical to before.
- **Verify** `python scripts/correction_register.py --id CHART-GATE-VACUOUS`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** This session, 2026-09-14 — found while confirming DEPLOY-CHART by injection

#### CHAT-SHARED-HISTORY · One conversation per worker, shared by every user on it

- **Priority** P0 · **Area** Security
- **Measured now** keyed on (authenticated sub, session label), serialised, bounded and expiring
- **Fix** POST /api/brain/chat held a module-level `_chat_agent`, built on first use and reused for every request in the worker. LLMAgent keeps the conversation on the instance, and nothing about the authenticated caller chose which instance answered, so one worker had one history shared by everyone on it. Reproduced by calling the endpoint function with two identities and a recording backend: user A's "my account number is 9137-SECRET-ALPHA" appeared verbatim in the outgoing prompt sent on behalf of user B. On this platform that box holds balances, positions, strategy and intent, so it is a confidentiality defect rather than untidiness. Conversations are now keyed on (authenticated `sub`, client session label) — the subject first, because a session id is a label the client picks and keying on it alone would let anyone read another user's history by guessing one, or by two clients both defaulting to the same string. `ChatRequest` still carries no user field, for the same reason. Each conversation has its own lock (LLMAgent.chat appends the user turn, awaits, then appends the reply, so concurrent requests interleave into a history whose turns do not alternate), the registry is LRU-bounded, idle conversations expire, and a token with no subject is refused rather than falling back to a shared agent.
- **Write this test first** tests/unit/test_chat_history_is_per_user.py — ten tests, each injection-proven. Two of them were rewritten for proving nothing: the concurrency test took the lock inside the TEST body, so it still passed with the lock deleted from the endpoint (it was proving that asyncio.Lock works), and the clearing test popped a key from the registry dict and asserted the other was still there, which tests dict.pop. Both now drive the endpoint. A tenth walks the route's dependency chain to `get_current_user`, because every other test supplies a TokenPayload directly and would keep passing if the route were ever handed a shared or body-supplied identity.
- **Verify** `pytest tests/unit/test_chat_history_is_per_user.py -q`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** External audit of 40cb9419, 2026-09-14 — reproduced here before the fix

#### CONFIG-STORE-WRITE-RESULT-DISCARDED · Routes that report success for a configuration-store write they never checked

- **Priority** P0 · **Area** Money
- **Measured now** all 18 discarded-result `db_set` site(s) in api/ and core/ write best-effort data (snapshots, caches, feed state); no money or security key is written without its result being checked
- **Fix** `api/db_store.py::db_set` catches everything and returns False — it does not raise. A call written as its own statement therefore cannot fail loudly, and the route goes on to answer 200. Three sites are already hardened and each has its own comment saying why: `create_crypto_order` (refuses to issue an address it could not record), `api/payments.py::generate_deposit_address` (§A11 item 1), and `cancel_crypto_order` (503 naming that the order is still PENDING and the address still live, plus `_sync_crypto_order_index`, which keeps the per-user index in step and logs ERROR when it cannot). Work the list the probe prints, worst first, one commit each, with the route test as the net. Two of today's nine are not cosmetic: `api/billing.py:2002` writes the subscription plan and then returns `{success: True, old_plan, new_plan}` off the same discarded False, so a failed write bills or entitles someone for a plan nobody recorded; `api/two_factor.py:72` persists the TOTP secret during enrolment, so a False there leaves the secret in `_secrets_mem` only — enrolment reports success, and the second factor disappears at the next restart, which is the failure the whole enrolment screen exists to prevent. The shape to copy is `tests/integration/test_crypto_order_cancel.py`, which pins both the refusal and the success so a permanently-503 route cannot pass it. Do not blanket-convert the best-effort writes: a leaderboard snapshot that fails to persist is one stale read, and making it a 503 would take a working page down to protect a number nobody acts on. Where a call site is genuinely **Closed 2026-11-18, all nine, in two commits.** `api/db_store.py::db_set_or_refuse` raises the 503 a returned `False` could not; the subscription cancel / resume / change-plan routes, both KYC writers and `api/social_feed.py::copy_trader` were wired first, and the three `api/two_factor.py` setters followed on the owner's ruling — *2FA must be durable or enrolment fails* — with the durable write placed before the in-memory map so a refusal has nothing to roll back. `tests/unit/test_auth_security_repairs.py::test_api_two_factor_memory_fallback_keeps_secret_encrypted` was narrowed to the property still worth pinning (the fallback is never plaintext on the read path) rather than deleted, and the docstring says which half of it the ruling rejected and why. The other 20 sites stay bare by decision. **What the fix taught about the probe:** `api/accounts.py::_store_set` was still swallowing the verdict, and the transfer route that uses it was answered 200 for money that never moved — so the probe's count of nine understated the family, and `POST /api/accounts/sub-accounts/{id}/transfer` (a P0 money route with no test at all) was the case in point. The wrapper returns the bool now, the route debits first and rolls the debit back if the credit refuses, and `api/journal.py`'s screenshot-pointer write was left best-effort with the reason stated at the call site, which is the other half of the rule. No test in this family passes on a route that always refuses: every refusal assertion is paired with the store being asked and with the success path. fire-and-forget, say so at the call site instead of leaving the reader to infer it from the absence of an `if`. **What this probe cannot see, by construction:** sites that reach the store through a wrapper which itself discards the result — `api/accounts.py::_store_set` is `db_set(key, value)` with a `-> None` signature, so every sub-account balance write in that module is unchecked and the probe reads the wrapper's own line as a non-money site because the key is a variable. The wrapper is the place to fix that family: return the bool, then let the money callers refuse. That is why the rule here is stated as a property of the call site and not of the line.
- **Write this test first** `tests/integration/test_crypto_order_cancel.py::TestTheCancelRefusal::test_a_refused_write_is_refused_loudly_rather_than_reported_as_cancelled` — measured red against the pre-fix handler, which answered 200 with `ok: true` and `status: cancelled` for a write that returned False, and green after it. The per-test rule for the remaining sites is the same two halves: assert the refusal, and assert that the store was asked to write at all, so the check cannot be satisfied by never calling `db_set`. `tests/integration/test_money_records_refuse_unstored_writes.py` (16 tests) holds that pair for the five HTTP-reachable routes and pins `copy_trader`'s wiring from the syntax tree, because its `require_plan("professional")` dependency would otherwise be the thing under test. Measured control, one mutant: making the helper swallow the `False` turns exactly the 7 refusal tests red and leaves the 8 success/read-back tests green, so the suite is not passing because the route always refuses. The KYC and copy fixtures were also corrected to answer `db_set` like the real function (`-> bool`): both stubs returned `None`, which a fail-closed caller must read as a refusal, and 5 + 6 unrelated tests went red for the fake's reason rather than the code's. Fixing the stub was right; relaxing the caller to `is not False` would have hidden a real wrapper bug class.
- **Verify** `python scripts/correction_register.py --id CONFIG-STORE-WRITE-RESULT-DISCARDED`
- **Skills** `hopefx-dead-controls`, `hopefx-money-precision`
- **Full evidence** Found the third time in this repository while adding tests to `POST /api/billing/crypto/order/{order_id}/cancel`; the register had no entry mentioning `db_set`, which is how three separate teams re-derived the same rule. Full narrative in the commit, `a39947b`

#### DEPLOY-CHART · The chart ArgoCD deploys carried none of the safety posture the tests verify

- **Priority** P0 · **Area** Config
- **Measured now** the chart ArgoCD syncs states all three safety keys at safe values and ships the kill switch's layer-5 ConfigMap with least-privilege RBAC
- **Fix** Twenty-three tests over `k8s/` and `deployments/k8s/` proved HOPEFX_INVARIANT_MODE, DRIFT_BLOCK, STALE_MODEL_BLOCK, the kill-switch ConfigMap and its RBAC were all correct. `k8s/argocd-app.yaml` syncs `spec.source.path: helm/hopefx`, which is neither tree and carried none of them — so the cluster ArgoCD builds ran with invariants in `monitor` (they observe and never refuse), DRIFT_BLOCK false (inference continues on a drifted feature distribution), no object for the kill switch's Redis-outage fallback to patch, and no RBAC to reach one. Worse, `prune: true` DELETES a kill-switch ConfigMap applied by hand from `k8s/`, because it is not in the chart. Defaults proven by execution, not read: `invariants.enforcement._DEFAULT_MODE == 'monitor'`, `ml.inference_engine._DRIFT_BLOCK is False`. Fixed: values.yaml states all three keys, and helm/hopefx/templates/kill-switch.yaml ships the ConfigMap, ServiceAccount, Role and RoleBinding with the same least privilege as `k8s/`.
- **Write this test first** Carried by tests/unit/test_the_deployed_chart_carries_the_safety_posture.py, which reads `spec.source.path` rather than naming a directory — so repointing ArgoCD moves the assertions with it instead of silently emptying them. Five of its seven assertions fail on the pre-fix tree; its positive control fails if the scan matches no Application, which is how the first draft's harness bug was caught.
- **Verify** `python scripts/correction_register.py --id DEPLOY-CHART`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`, `test-driven-development`
- **Full evidence** This session, 2026-09-13 — found by following spec.source.path instead of a directory

#### DOCKER-NPM-PEER-CRASH · npm ci crashed loading optional peer sets, so no image could be built

- **Priority** P0 · **Area** Deployment
- **Measured now** Dockerfile runs `npm ci --legacy-peer-deps` and the lockfile test derives its flags from that line, so the two cannot diverge
- **Fix** `Dockerfile:4` builds the frontend on `node:20-alpine` and stage 1 is `COPY frontend/package.json frontend/package-lock.json ./` then `RUN npm ci`. npm's arborist loads the OPTIONAL peer sets of packages named in the lockfile even for `ci`, which resolves nothing and should not need the registry at all. That walk reached `@vitest/browser-playwright@5.0.1` — an optional peer of the locked `vitest@4.1.11` — which peers on `vitest@*`, resolving to the newly published vitest 5, whose `@vitejs/devtools-*@^0.7.5` peers sent it into a recursion that dereferences null: `Cannot read properties of null (reading 'edgesOut')` at `#loadPeerSet (build-ideal-tree.js:1289)`. Nothing in this repository changed — the trigger was a registry publish — and the lockfile is sound: `npm ci --legacy-peer-deps` installs 738 packages at 0 version mismatches and 0 packages absent from the lock, which is exactly the locked tree. The flag is therefore a WORKAROUND and is commented as one; remove it when npm ships the fix and let the slow test prove it is safe to. Found by the repo's own gate while verifying an unrelated frontend change, on a tree whose full suite had been green hours earlier — which is the whole argument for a gate that starts from two files and an empty directory rather than from a populated `node_modules`.
- **Write this test first** tests/unit/test_frontend_lockfile_installs_cleanly.py::test_npm_ci_succeeds_from_a_clean_directory fails with the arborist crash on the pre-fix tree — verified against a detached worktree at the previous commit, not just against the edited one — and passes in 12s after it. Its sibling test_the_install_command_is_read_from_the_dockerfile holds the binding: the slow test now READS the Dockerfile's `npm ci` flags rather than repeating them, so a test that claims to run what the image runs cannot quietly stop doing so.
- **Verify** `python scripts/correction_register.py --id DOCKER-NPM-PEER-CRASH`
- **Skills** `verification-before-completion`, `test-driven-development`
- **Full evidence** Reproduced 2026-09-18 from a clean directory on npm 10.9.7 and npm 10.8.2

#### F130 · The self-healer patch queue accepted every unsigned entry

- **Priority** P0 · **Area** Security
- **Measured now** the no-key branch returns False, running unsigned needs an explicit HEAL_ALLOW_UNSIGNED_PATCHES opt-in that warns on every use, and test_self_healer_fails_closed.py injects the cases. Exercised directly as well as read: no key rejects, key with no _sig rejects, a tampered signature rejects, only a correct signature is accepted
- **Fix** Done, and this register said otherwise until 2026-09-13 — the entry was carried over from REMEDIATION_PLAN and its probe read `ai/improve/proposal.py`, which deliberately never names the key (it cannot sign and cannot apply, asserted by parsing the file). The control is in `security/self_healer.py`. `_patch_entry_is_trusted` used to return True for every entry when no key was set, and no shipped configuration set one, so there was no deployment in which it was on. It now fails closed; running unsigned needs an explicit `HEAL_ALLOW_UNSIGNED_PATCHES` opt-in that warns on every use and cannot override a configured key.
- **Write this test first** Already carried by tests/unit/test_self_healer_fails_closed.py — seven tests injecting no key, a key with no `_sig`, a correct signature, a tampered signature, the opt-in, and the opt-in against a configured key.
- **Verify** `pytest tests/unit/test_self_healer_fails_closed.py -q`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### F135 · Wallet ledger `transaction_id` collided at one-second resolution

- **Priority** P0 · **Area** Money
- **Measured now** payments/wallet.py:123: return f"TXN-{datetime.now(UTC).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
- **Fix** Done: the id carries a `uuid4` suffix, so two movements in the same second no longer collide and drop a row.
- **Write this test first** Carried by the wallet ledger tests.
- **Verify** `python scripts/correction_register.py --id F135`
- **Skills** `hopefx-money-precision`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F136 · The wallet balance was an unlocked read-modify-write

- **Priority** P0 · **Area** Money
- **Measured now** wallet balance mutation is serialised by a lock
- **Fix** Done: mutation is serialised by an `RLock`.
- **Write this test first** A concurrency test: two simultaneous movements, assert the total is conserved.
- **Verify** `python scripts/correction_register.py --id F136`
- **Skills** `hopefx-money-precision`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F138 · `verify_balance_after` was never called — the check that catches F135/F136

- **Priority** P0 · **Area** Invariants
- **Measured now** 4 production caller(s): invariants/enforcement.py:79: verify_balance_after,
- **Fix** Done: the predicate has production callers. An invariant with no call site is not a control, however correct the predicate.
- **Write this test first** An injection test: break the balance arithmetic and watch the invariant refuse.
- **Verify** `python scripts/correction_register.py --id F138`
- **Skills** `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F139 · `deployments/k8s/` disabled cross-pod kill-switch propagation

- **Priority** P0 · **Area** Risk
- **Measured now** kill-switch RBAC manifests: deployments/k8s/kill-switch-rbac.yaml, k8s/kill-switch-rbac.yaml
- **Fix** Done: `kill-switch-rbac.yaml` exists in both k8s trees.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F139`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### F142 · The active paper path had no risk layer

- **Priority** P0 · **Area** Risk
- **Measured now** FIXRouter takes an injected OrderGate
- **Fix** Done: `FIXRouter` takes an injected `OrderGate`; production injects the real `RiskManager`, tests inject a stub.
- **Write this test first** Carried by tests/unit/test_order_gate.py.
- **Verify** `python scripts/correction_register.py --id F142`
- **Skills** `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** docs/audit/plans/2026-09-04-phase-e-risk-gates.md

#### F145 · Missing features were zero-filled before scaling

- **Priority** P0 · **Area** ML
- **Measured now** the imputation happens in scaled space, so a missing feature arrives neutral
- **Fix** Done: imputation happens in scaled space, so a missing feature reaches the model as neutral rather than -15 sigma. It was measured at -15σ for price and -3.3σ for RSI with 48.2% of the vector missing — a confident prediction from a vector the model had never seen the like of.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F145`
- **Skills** `ml-pipeline-workflow`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F159 · Critical alerts never left the log

- **Priority** P0 · **Area** Dead controls
- **Measured now** no self-comparison guard stands between an alert and its delivery
- **Fix** Done: the `singleton is not self` guard is gone. It could never open, because the guard and the delivery were the same branch — emergency stops, drawdown breaches and circuit-breaker trips were log lines for the life of the module.
- **Write this test first** An injection test: trip a breaker with a stub transport and assert the transport was called.
- **Verify** `python scripts/correction_register.py --id F159`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 1

#### F176 · `invariant_coverage.py` printed `FULL COVERAGE ✅` from hardcoded booleans

- **Priority** P0 · **Area** Dead controls
- **Measured now** prints DECLARED — the matrix no longer presents itself as a measurement
- **Fix** Done: the report now prints `DECLARED — critical-component matrix (not a measurement)`. The remaining work is the real fix — each dimension resolving to a probe that can fail — which is tracked as its own item, not this one.
- **Write this test first** Already carried by the report's own tests.
- **Verify** `python scripts/invariant_coverage.py`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 1

#### F178/F98 · Two ConfigMaps named `hopefx-config` with contradictory safety values

- **Priority** P0 · **Area** Config
- **Measured now** 5 ConfigMap(s), 4 distinct names, no divergent duplicate. The staged set runs monitor + enforce-kinds by design and names its broker, and the chart ArgoCD syncs states all three safety keys
- **Fix** `k8s/` says `HOPEFX_INVARIANT_MODE=enforce`; `deployments/k8s/` says `monitor`. Both objects carry the same name, so which one is live depends on apply order. Decide which tree deploys, delete or rename the other, and add a test that fails on two ConfigMaps sharing a name.
- **Write this test first** A manifest test asserting no two ConfigMaps share `metadata.name`, and that `HOPEFX_INVARIANT_MODE` is `enforce` wherever `BROKER_TYPE != paper`.
- **Verify** `python scripts/correction_register.py --id F178/F98`
- **Skills** `hopefx-invariants`, `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### F184 · The self-healer counted 'could not run tests' as 'tests passed'

- **Priority** P0 · **Area** Dead controls
- **Measured now** test_self_healer_fails_closed.py pins the distinction
- **Fix** Done: `test_self_healer_fails_closed.py` pins the distinction.
- **Write this test first** n/a
- **Verify** `pytest tests/unit/test_self_healer_fails_closed.py -q`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### F203 · A sale recorded during a payout was destroyed

- **Priority** P0 · **Area** Money
- **Measured now** balance is decremented under a lock
- **Fix** Done: the balance is decremented rather than zeroed, under an `RLock`.
- **Write this test first** Carried by tests/unit/test_revenue_splits_conserve.py.
- **Verify** `python scripts/correction_register.py --id F203`
- **Skills** `hopefx-money-precision`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F204 · Payouts marked `PAID` with no transfer

- **Priority** P0 · **Area** Money
- **Measured now** PayoutStatus.SIMULATED exists — a payout with no transfer backend is no longer PAID
- **Fix** Done: `PayoutStatus.SIMULATED` exists, so a cycle with no transfer backend no longer claims money moved.
- **Write this test first** Carried by tests/unit/test_revenue_split_money.py.
- **Verify** `python scripts/correction_register.py --id F204`
- **Skills** `hopefx-money-precision`, `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F207 · Every payout claimed every historical transaction

- **Priority** P0 · **Area** Money
- **Measured now** payouts are scoped by last_payout_at
- **Fix** Done: payouts are scoped by `last_payout_at`, so reconciliation no longer double-counts.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F207`
- **Skills** `hopefx-money-precision`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F208 · Creator balances, sales and payouts existed only in RAM

- **Priority** P0 · **Area** Money
- **Measured now** creator ledger writes through a session factory, and startup wires the singleton to it through the registered revenue_ledger component
- **Fix** Done, in two halves. The write-through, the three ledger tables and the reload landed first. They then ran nowhere: `revenue_engine = RevenueSplitEngine()` was built with no session factory and nothing assigned one, so `if not self._session_factory: return` was taken on every write and a restart still erased every creator balance — the persistence was complete, correct and unreachable, and this probe read FIXED throughout because it only asked whether the code existed. `monetization.revenue_split.init_revenue_engine` now wires the singleton and reloads its working set, `core.startup_factories.init_revenue_ledger` calls it, and the `revenue_ledger` component registers it after `database`. The probe measures both halves, and `tests/unit/test_creator_ledger_is_actually_persisted.py` executes them rather than grepping for them.
- **Write this test first** `tests/unit/test_creator_ledger_is_actually_persisted.py` — four of its six tests fail on the pre-fix tree; the two that pass are controls proving the persistence layer itself worked and only the wiring was missing.
- **Verify** `python scripts/correction_register.py --id F208`
- **Skills** `hopefx-money-precision`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F221/F105 · The coverage gate omitted the money path

- **Priority** P0 · **Area** Tests
- **Measured now** no safety module appears in the omit list
- **Fix** Done for the omit list: no safety module is hidden. The wider half of F221 — `[run] source` naming a subset of the application — is tracked by the coverage-floor programme, not closed here.
- **Write this test first** tests/unit/test_coverage_gate_states_its_scope.py::test_the_safety_modules_are_not_omitted
- **Verify** `pytest tests/unit/test_coverage_gate_states_its_scope.py -q`
- **Skills** `hopefx-dead-controls`, `test-driven-development`
- **Full evidence** docs/audit/plans/2026-09-11-coverage-floor-programme.md

#### F230 · Every REST close was posted unattributable: the position was read after the close

- **Priority** P0 · **Area** OMS / accounting
- **Measured now** position captured before the close; no post-close re-read
- **Fix** Done: the position is captured once, before the broker close, and that record is what the ledger call uses. No post-close re-read remains.
- **Write this test first** A test that closes a position through REST and asserts the ledger posting carries the entry price and quantity — the fix is observable only in what the posting contains, not in whether the endpoint returns 200.
- **Verify** `python3 scripts/correction_register.py --id F230`
- **Skills** `test-driven-development`
- **Full evidence** External review 2026-11-18 (P0 OMS), confirmed in source before fixing. `close_position` called `_find_open_position()` next to the ledger call, which is AFTER `_user_broker_call(..., "close_position", ...)`. The broker no longer holds the position at that point, so the lookup returned None and the close was offered to `_post_rest_close_to_ledger` with symbol, entry price and side all missing — and it refuses a close it cannot attribute. The effect was that EVERY REST close left its margin reserved and its realised P&L unbooked, while the executor's identical operation released both. The pre-close record is the only place those figures exist.

#### F231 · The live close-all branch closed positions and posted nothing

- **Priority** P0 · **Area** OMS / accounting
- **Measured now** live close-all snapshots then posts, and reports accounting_state
- **Fix** Done: the live branch snapshots each position before closing and posts every confirmed close, returning `accounting_state` and the unrecorded ids, exactly as the paper branch does.
- **Write this test first** A branch-specific runtime test: the live branch needs a shared venue, so patching `_owned_position_ids` and the broker call is the only way to exercise it. A source probe alone would pass with the call present in the wrong branch.
- **Verify** `python3 scripts/correction_register.py --id F231`
- **Skills** `test-driven-development`
- **Full evidence** External review 2026-11-18 (P0 OMS), confirmed in source. `close_all_positions` has two branches: an isolated (paper) one that snapshots positions and posts each close individually, and a shared/live one that closed only the caller's positions and returned `closed_positions` with no accounting at all. The same button produced two different books depending on which broker was behind it.

#### F232 · A partial close posted the REQUESTED quantity and the mark as its exit price

- **Priority** P0 · **Area** OMS / accounting
- **Measured now** route posts measured quantity/price/P&L; broker reports all three plus fill_ref
- **Fix** Done: the broker reports the fill it actually produced (exit price, realised P&L, confirmed quantity, per-fill id) from the closed-trade record the fill created; the route posts only those and reports `unconfirmed` rather than guessing when they are absent.
- **Write this test first** A test that partially closes at a price different from the position mark and asserts the posting's exit price is the fill, not the mark — the two are only distinguishable when they differ.
- **Verify** `python3 scripts/correction_register.py --id F232`
- **Skills** `test-driven-development`
- **Full evidence** External review 2026-11-18 (P0 OMS), confirmed in source. The paper broker's `partial_close_position` returned only `{status, position_id, closed_quantity: <the request>}` — no exit price, no realised P&L — so the REST route posted `req.quantity` as the closed size and fell back to the position's `current_price` as the exit price. Two invented figures in the authoritative books: a size nobody confirmed as filled and a price nobody traded at.

#### F233 · Two equal-sized partial closes on one position collapsed into one ledger posting

- **Priority** P0 · **Area** OMS / accounting
- **Measured now** the key carries the per-fill discriminator; equal closes are distinct
- **Fix** Done: `post_fill` and the atomic writer take an optional `fill_ref` — the broker's own per-fill identity — and append it to the key. The paper broker returns the closed row's `trade_id`. Omitting it reproduces the previous key exactly, so a genuine retry of one fill still deduplicates.
- **Write this test first** A property test on key composition: two distinct fills on one position must compose different keys, and a replay of the same fill must compose the same one. Both halves matter — fixing only the first would weaken retry safety.
- **Verify** `python3 scripts/correction_register.py --id F233`
- **Skills** `test-driven-development`
- **Full evidence** External review 2026-11-18 (P0 OMS). The posting idempotency key was `{entry_type}:{order_ref}:{quantity}`. Close 0.5 of a 1.0 position twice and both calls compose the SAME key, so the ledger deduplicated the second against the first: half the margin release and half the realised P&L vanished silently. `Trade.client_order_id` is UNIQUE, so multi-fill orders also need distinct fill identities rather than one order reference.

#### F234 · The hedge route bypassed the entire order lifecycle, including the safety kernel

- **Priority** P0 · **Area** Trading / safety
- **Measured now** the hedge runs the same lifecycle, safety kernel included
- **Fix** Done: the gates and the lifecycle body live in `place_order_for_user` / `_run_order_lifecycle`, and the order route, the hedge route and GraphQL `placeOrder` all call that one function (commit cc2d2e1a1). The hedge runs the same pre-trade gate stack and accepts an Idempotency-Key header, which the safety kernel requires for live orders and which the route previously had no way to supply.
- **Write this test first** Three tests: the safety kernel is actually awaited for a hedge; a live hedge without an idempotency key is refused 503 with the broker never called; and an `ast` guard asserts `hedge_position` contains no direct `_route_to_broker` call, so a future edit cannot quietly restore the bypass.
- **Verify** `python3 scripts/correction_register.py --id F234`
- **Skills** `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** External review 2026-11-18 (P0 OMS). `POST /positions/{id}/hedge` called `_route_to_broker()` and `_record_fill()` directly. Skipped: the subscription, kill-switch, pause, synthetic-source, live-deployment and authority gates; the idempotency claim; the safety kernel; order validation; the risk manager and CVaR gate; the compliance log; the durable order-intent journal; and the decision ledger. A hedge is a NEW exposure — doubling a book on the opposite side is a trade — and it could reach a live venue with none of the controls an ordinary order must clear.

#### F235 · Three vocabularies for one account meant one trader could have three books

- **Priority** P0 · **Area** OMS / accounting
- **Measured now** one resolver; the writer canonicalises once and posts the canonical string
- **Fix** Done: `finance/account_identity.py` is the one resolver. `Account.account_id` is canonical; a numeric PK, a user id and any broker identifier are aliases. `same_book()` answers whether two identities name one account. An AMBIGUOUS identity (one user, several accounts) is refused rather than resolved to whichever row the planner returns, and an unknown identity never defaults to the legacy "default" bucket.
- **Write this test first** Tests that every alias resolves to the same ledger string, that an ambiguous identity is refused, that an unknown identity is unresolved rather than bucketed, and an end-to-end post under an alias whose trade row points at the canonical account.
- **Verify** `python3 scripts/correction_register.py --id F235`
- **Skills** `test-driven-development`
- **Full evidence** External review 2026-11-18 (P0 OMS). The REST route passed the user id, the executor passed `broker.account_id` or the literal "default", reconciliation passed whatever the broker reported. The ledger keys `account_id` as a STRING so all three "worked", each opening its own book; `trades.account_id` is an INTEGER FK so the same three strings resolved to a row, a different row and nothing. A balance for one spelling omitted everything written under another — the way a book looks balanced while half its activity is elsewhere.

#### F236 · An unconfirmed fill had no recovery path, and a replay silently double-counted it

- **Priority** P0 · **Area** Financial integrity
- **Measured now** fills are detectable, recovery needs an operator and a source, a replay is a reported no-op, and an unmeasured signal is never called clean
- **Fix** Done: `find_unresolved_fills` scans for the two observable shapes (a local open trade with no recorded close; a write-ahead intent with no terminal state) and returns a REPORT whose `complete` flag separates "nothing found" from "nothing looked for". `recover_fill` replays a broker-reported fill through the same idempotent writer, requires a named operator and a stated source, and reports `already_posted` on a replay instead of claiming work it did not do.
- **Write this test first** A test that runs the same recovery twice and asserts the row's `exit_quantity` and `realized_pnl` are unchanged by the second run. This found a real defect: the posting deduplicated but the ROW accumulated, so the position looked twice as closed as it was. The row change is now staged and applied only after a confirmed new post.
- **Verify** `python3 scripts/correction_register.py --id F236`
- **Skills** `hopefx-invariants`, `hopefx-money-precision`
- **Full evidence** External review 2026-11-18 (P0 financial-integrity verification). Every write path can end in one honest state: the broker filled and the books could not record it. The executor reports `unconfirmed`, the REST routes report `accounting_state: unconfirmed`, and `record_fill_in_one_transaction` rolls both row and posting back. None of that RECOVERS anything — it only refuses to lie. An unconfirmed fill stayed unconfirmed for ever, with a log line and an equity difference that looks like a dozen other causes. `finance.reconciliation` only compared equity and balance.

#### F247 · The gate before real capital accepted an empty sample and a zero-day paper run

- **Priority** P0 · **Area** Financial integrity
- **Measured now** oos_n is compared to a floor and must be present, accuracy and p-value must lie in [0, 1], and the 30-day clock is enforced against elapsed_days rather than its own complete flag
- **Fix** Done: the OOS check requires `oos_n` to be PRESENT (a missing key is an unmeasured sample, not zero), enforces a minimum of 30 observations, and refuses an accuracy or p-value outside [0, 1]. The paper clock enforces the 30-day requirement against the elapsed time it actually reports, and refuses a non-finite elapsed. Both keep the module's contract — measure and return a refusal, never raise. Verified end to end: the real gate now blocks on 7 of its 10 checks, with the paper clock reading 0.0/30 days.
- **Write this test first** Every previously-passing impossible input now blocks and every genuine measurement still passes, in both directions: a control asserts `oos_n=679, acc=0.65, p=0.01` still PASSES and that elapsed 30.0 still PASSES, so the new checks cannot be satisfied by blocking everything. Mutation-verified six ways: removing the sample floor, the missing-n check, the accuracy range, the p-value range, the elapsed check, and the non-finite check each fail their test. The four aggregate tests this file had broken were also fixed rather than left red: `_all_pass_gate` named seven of ten checks, so 'all pass' had stopped meaning all pass, and one test asserted `len == 9` with a comment saying the count was the point. Both are now derived from the class, so adding a check cannot rot them; deliberately dropping `venue_evidence` from `check()` now fails with "these checks did not run: ['venue_evidence']" instead of a bare count mismatch.
- **Verify** `python3 scripts/correction_register.py --id F247`
- **Skills** `hopefx-money-precision`, `hopefx-invariants`, `verification-before-completion`
- **Full evidence** Found by sweeping the least-exercised safety-critical module: `core/live_trading_gate.py` had 20.6% statement coverage, and it is the single authoritative check before any live order. Its docstring promises it 'defaults to BLOCKED (fail-safe)'. It does fail closed when a component is MISSING. It did not fail closed when a component answered with numbers that cannot be true, which is the harder case: the file exists, the read succeeds, and the values are not measurements. `_check_oos_accuracy` given `{oos_accuracy: 0.65, oos_p_value: 0.01, oos_n: 0}` returned **'gate passed'**. So did `oos_n: -100`, a file with `oos_n` omitted entirely, `oos_accuracy: 1.5`, and `oos_p_value: -3.0`. The sample size was read and never compared to anything, so zero observations satisfied a statistical claim and an accuracy above 1.0 was accepted as a reading. `_check_paper_clock` had the same shape: it read `complete` and reported the 30-day requirement met without comparing `elapsed_days` to 30. A clock claiming `complete: true` passed with elapsed 0.0, with 3.0, and with **-5.0** — the one requirement the external review says no amount of replay can satisfy was decorative, and a negative elapsed time counted as a completed run.

#### F249 · A typo in OANDA_PRACTICE selected the real-money venue

- **Priority** P0 · **Area** Financial integrity
- **Measured now** an OANDA_PRACTICE value outside true/false/1/0/yes/no/on/off, and an OANDA_ENVIRONMENT outside practice/live, are reported as conflicts so the run refuses to start, instead of the first silently meaning 'live' and the second being described as unconfigured
- **Fix** Done: an `OANDA_PRACTICE` outside the recognised boolean spellings and an `OANDA_ENVIRONMENT` outside practice/live each produce a conflict, which the module's own contract defines as refuse-to-start. The venue is left at practice so a refusal names a defined venue, and the reason now says the variable is set but unreadable rather than absent. `live_trading_gate` validates these names too, but it runs after this resolver has decided and published; this is the earlier refusal.
- **Write this test first** Mutation-verified three ways: disabling the boolean validation fails 8 tests, disabling the environment-name validation fails 5, and restoring the 'not configured' message fails 5. Controls assert `true/1/yes/on` still resolve to practice, `false/0/no/off` and `live` still resolve to live, an unset environment still defaults to practice with its original reason, the two-name contradiction rule still fires, and a non-OANDA broker ignores the variables entirely.
- **Verify** `python3 scripts/correction_register.py --id F249`
- **Skills** `hopefx-money-precision`, `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** Found by sweeping `core/run_mode.py`, which had 0% statement coverage and decides which venue a run trades on. Its docstring states the rule: 'A contradiction is not a preference to resolve silently in one direction — whichever side a resolver picks, somebody's stated intent is being ignored.' `OANDA_PRACTICE` was read through `_is_true`, which returns False for any value it does not recognise, and False means live. Measured 2026-11-14: `OANDA_PRACTICE=treu`, `=flase`, `=maybe`, `=yess` and `=''` each produced **venue=live with ok=True and no conflict**, and published `OANDA_ENVIRONMENT=live` to every downstream module — so the whole process agreed on the wrong venue. An operator typoing their way toward practice was routed to real money, silently. `''` also did this, so unset and explicitly-empty were indistinguishable. `OANDA_ENVIRONMENT` had the mirror defect: `'prod'`, `'PRODUCTION'` and `'real'` — plausible attempts to name the live venue — each fell through to the default and were reported as 'no OANDA venue configured', describing a configured setting as absent, on a run that then traded practice. `'Live'` worked only by case-folding.

#### F252 · A string verdict of "false" opened the live-trading gate

- **Priority** P0 · **Area** Financial integrity
- **Measured now** the venue check refuses any verdict that is not a bool, the model evidence check refuses any verifier return that is not a list, and check() records a non-bool as a failure rather than reading its truthiness
- **Fix** Done: the venue check validates that the helper answered a 2-tuple with a bool verdict and refuses otherwise; the model evidence check requires a list and names the type it got; and `check()` converts any non-bool verdict into a failure, because that is the one place the decision is actually made. Genuine `(True, ...)`, `(False, ...)` and `[]` are unaffected.
- **Write this test first** Mutation-verified three ways: removing the venue validation now fails 6 tests, removing the verify() list check fails 5, removing check()'s non-bool guard fails 1. The first version of the venue test was VACUOUS and mutation caught it: asserting only `check().allowed is False` passed against the unfixed code, because check()'s new non-bool net blocked it anyway. The test now asserts the check's own return value and that its message names the offending value, which pins the layer that fixed the finding.
- **Verify** `python3 scripts/correction_register.py --id F252`
- **Skills** `hopefx-money-precision`, `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** Second pass over `core/live_trading_gate.py`, exercising the checks the first pass did not reach. `_check_venue_evidence` returned whatever `core.venue_evidence.check_oanda_practice_evidence()` returned, unvalidated, and `check()` decides with `if not passed:`. Measured 2026-11-14: a helper answering `('false', 'no evidence')` — a truthy non-empty STRING — **opened the gate**, recording `passed: 'false'` and the message 'no evidence'. The verdict and its own message disagreed and the gate believed the string; `(1, 'ok')` and `([''], 'weird')` did the same. `_check_model_evidence` had the adjacent form: `failures = verify(); if failures:` against a function annotated `-> list[str]`, so `None`, `''` and `0` each certified the model. A verifier that returns nothing at all is not a verifier that found nothing.

#### F253 · Every Sharpe gate path read gate_passed="false" as an approval

- **Priority** P0 · **Area** Financial integrity
- **Measured now** all four Sharpe gate resolution paths read their pass/fail flag through _as_gate_flag, which accepts only booleans and the explicit spellings true/false/yes/no/1/0 and refuses anything else, so gate_passed='false' no longer certifies the gate
- **Fix** Done: a single `_as_gate_flag` reader accepts a bool, or the explicit spellings true/false/yes/no/1/0 in either type, and REFUSES anything else — including None, 'nonsense', 2, 1.5 and []. All four paths route through it, so a flag that cannot be read as pass or fail blocks the gate instead of being coerced into one.
- **Write this test first** Mutation-verified three ways: reverting path 4 to `bool()` fails 12 tests, reverting path 2 fails 2, and replacing the whole reader with `bool(value)` — i.e. restoring the original defect — fails 16. Controls assert `true`/`'true'`/`'yes'`/`1` still pass, `false`/`'false'`/`'no'`/`0` still block, and a true flag still cannot substitute for N<600 or SE>0.10.
- **Verify** `python3 scripts/correction_register.py --id F253`
- **Skills** `hopefx-money-precision`, `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** Third pass over `core/live_trading_gate.py`, on the fallback paths the earlier passes did not reach. All four Sharpe gate resolution paths read their pass/fail flag with `bool(...)`, and `bool('false')` is **True**. Measured 2026-11-14: a report recording `gate_passed: 'false'` — and `'no'` — CERTIFIED the Sharpe gate on every path: `multi_symbol_report.json`'s pooled block, `sharpe_gate_authoritative`, `multi_symbol_backtest_extended`, and the primary `sharpe_gate` block. A report that spells out a failure in a string was read as an approval, which is the same defect class as F252 reached a third time in the same file. The numeric requirements (N, SE) were correctly enforced throughout; only the flag was coerced.

#### F255 · Reconciliation accepted a NaN amount and then silently wrote no record

- **Priority** P0 · **Area** Financial integrity
- **Measured now** _to_decimal refuses NaN/Infinity Decimals as it already refused their float and str forms, the broker's reported figures are converted through it instead of trusted, and a negative tolerance is refused rather than flagging every account
- **Fix** Done: `_to_decimal` requires `is_finite()` on the Decimal branch, matching what it already did for float and str. The broker's `reported_equity` and `reported_balance` are converted through it rather than trusted, so an unreadable venue figure is named as such. An adjacent defect found in the same read is fixed too: a NEGATIVE tolerance is refused, because `abs(x) <= -1` is False for every x, so a negative tolerance flags every account as discrepant — a report that looks like the books are broken when the parameter is.
- **Write this test first** Mutation-verified four ways: removing the Decimal finiteness check fails 7 tests, removing the broker-figure conversion fails 1, removing the negative-tolerance guard fails 1, and dropping the parameter name from the refusal fails 1. Controls assert `0`, `0.0`, `Decimal('0')`, `'0'`, `Decimal('12.50')` and `-1` all still convert, so a flat account is not refused. All 341 tests matching 'reconcil' pass.
- **Verify** `python3 scripts/correction_register.py --id F255`
- **Skills** `hopefx-money-precision`, `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** Sweeping `finance/reconciliation.py` (27% coverage). `_to_decimal` carries a careful docstring about 'the venue reported zero' versus 'the venue did not report', and refuses `None`, `bool`, unparseable strings and non-finite FLOATS — but returned any `Decimal` untouched, because the finiteness check existed only on the float and str branches. `Decimal` is exactly what a SQLAlchemy `Numeric` column hands back, so it is the shape a broker figure actually arrives in. Measured 2026-11-14: `_to_decimal(Decimal('NaN'))` returned `Decimal('NaN')` as an amount, and so did `Decimal('Infinity')`. `reconcile` then computes `eq_diff = internal_eq - broker_eq` and `abs(eq_diff) <= tolerance`; `abs(Decimal('NaN'))` raises `InvalidOperation`, so a NaN broker equity made the method throw, roll back, and write NO ROW — the reconciliation silently did not happen, which from outside is indistinguishable from it never having been attempted. `Infinity` took the other path and was recorded as an enormous 'discrepancy', a confident wrong diagnosis of a broken reading.

#### F261 · The forward campaign recorded bars and never placed a trade

- **Priority** P0 · **Area** Data
- **Measured now** scripts/run_forward_paper_campaign.py scores the newest bar through the feature-set-2 artifact, opens one position at a time, holds it exactly HORIZON bars counted rather than inferred, applies the side sign and a 2.5 bps cost, and appends a closed trade with the fields the gate reads
- **Fix** Done: a `decide()` step scores the newest bar with `build_inference_features` and the feature-set-2 artifact (`xgb_horizon5_fs2`), refuses rather than zero-fills when the model's feature contract does not match, and returns nothing when the input is non-finite or the confidence floor is unmet. `_tick()` exits before it enters, holds exactly HORIZON bars counted in `bars_held`, applies the side sign and 2.5 bps round-trip cost, and appends closed trades carrying side, confidence, entry/exit price, timestamps and net return. A missing scorer now raises with the deficit named instead of silently recording zero trades.
- **Write this test first** Twelve tests, mutation-verified five ways: reverting to never appending a trade fails 2, restoring the off-by-one horizon fails 1, dropping the cost fails 1, ignoring the side sign fails 1, and allowing overlapping positions fails 1. The sign mutation initially SURVIVED because every signal in the fixture is long; a forced-short test was added to make the short branch observable. Measured end to end on a 22-bar fixture: 22 bars observed, 3 trades opened and closed, each held exactly 5 bars.
- **Verify** `python3 scripts/correction_register.py --id F261`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** `scripts/run_forward_paper_campaign.py` read `state['trades']` in the report, in `trades_short_by` and in the verdict, and never wrote to it. There was no scoring step, no decision, no entry and no exit: an accepted bar was appended to `observations` and the function returned. `trades_recorded` was therefore structurally pinned at 0 for ever, regardless of runtime, feed quality or key. Together with F260 this meant the 600-trade bar F240 waits on was unreachable through the very mechanism built to reach it — the campaign could not have collected release evidence in any amount of time. The second half is subtler: the SERVED model `xgb_horizon5_v3` is feature set 1 while the current builder emits feature set 2, in which `inst_poc`/`inst_vah`/`inst_val` were REMOVED as raw price levels, so 'score the served model' is refused by `ml/feature_set.py` on purpose and no small patch makes it work.

#### F263 · The campaign could declare itself qualified without the gate ever seeing its evidence

- **Priority** P0 · **Area** Data
- **Measured now** scripts/run_forward_paper_campaign.py exports closed trades in Gate D's schema (id/raw_return/cost_return/net_return reconciling to 1e-9, bound to the digest of the artifact that scored them), refuses seven malformed shapes, and computes qualifies_release only from campaign counts AND Gate D's independent verdict — reported as gate_consulted/gate_passed/gate_reason so 'not consulted' is distinct from 'refused'
- **Fix** Done: a `build_evidence`/`export_evidence` pair emits Gate D's schema, binding every row to the digest recorded at OPEN time (not at export, which would bind whatever artifact happened to be loaded later), and refuses seven malformed shapes — no digest, two models, unreconciled rows, duplicate ids, negative cost, no closed trades. `qualifies_release` now requires the campaign's own counts AND Gate D's independent verdict on the exported ledger, and the report separates `gate_consulted`/`gate_passed`/`gate_reason` so 'the gate has not spoken' is not presented as 'the gate said no'.
- **Write this test first** Sixteen tests, mutation-verified four ways: restoring count-only certification fails 2, dropping the per-row digest fails 2, emitting only net_return fails 4, and treating an unconsulted gate as passable fails 1. Measured end to end: the gate consumes a real export and returns `trade evidence n_trades=3 < required 600` — a refusal on sample size, not on schema, which is the integration working. With 620 synthetic STATE rows the gate reaches its Sharpe test and refuses at 0.6335, while `campaign_counts_met` is True and `qualifies_release` is False: the campaign can no longer certify itself.
- **Verify** `python3 scripts/correction_register.py --id F263`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** Two defects in one direction: the campaign was the sole judge of its own evidence. First, its trades were never in Gate D's schema — `state['trades']` held side/entry_price/net_return and nothing else, while `ml.verify_model` requires an `id`, `raw_return`/`cost_return`/`net_return` reconciling to 1e-9, and a `model_sha256` binding the ledger to an artifact. The campaign could have run to completion and handed the gate a document it had to reject on shape, months later. Second and worse, `qualifies_release` was computed as `len(trades) >= 600 and days >= 30` — a self-assessment by COUNT that consults no gate, checks no binding and cross-checks no digest. It would have reported True for 600 rows of anything at all.

#### F264 · Four ways the campaign could accumulate evidence no market produced

- **Priority** P0 · **Area** Data
- **Measured now** scripts/run_forward_paper_campaign.py holds an exclusive flock for its lifetime so a second instance refuses with a non-zero exit naming the holder, refuses bars older than MAX_BAR_AGE=3 days so a frozen feed cannot manufacture observations, fills market orders by crossing the broker's per-symbol half-spread on both legs, and keeps gross (mid-to-mid) separate from cost (the crossing) so the spread is not charged twice
- **Fix** Done: an exclusive non-blocking `flock` held for the process lifetime, refusing the second instance with a non-zero exit that names the holding pid. Bars older than `MAX_BAR_AGE` (3 days, so a weekend is tolerated) are refused. Market orders cross the per-symbol half-spread from the broker's own `_DEFAULT_SPREADS` on entry and exit, with the direction chosen by side. `gross` is the mid-to-mid move and `cost` is the crossing, so each term means one thing. Recorded honestly: the spread is the FLOOR of the cost, and at $4,000 gold it is ~1.5 bps round trip — lower than the flat 2.5 bps the campaign used to subtract, so the old figure was conservative on cost and wrong on fill price.
- **Write this test first** Sixteen tests, mutation-verified five ways: removing the lock fails 1, removing the staleness check fails 1, filling at the mid fails 3, double-counting the spread fails 1, and replacing the broker table with a fixed fraction fails 3. Measured: a real second process exits 1 with 'REFUSING to start ... locked by pid=', the lock is released on normal exit and on an exception, and a one-day-old bar is accepted while a 30-day-old one is refused.
- **Verify** `python3 scripts/correction_register.py --id F264`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** No single-instance lock: two services on one state file interleave read-modify-write, each overwrites the other's ticks, and the observations vanish while both processes see a valid file and neither errors. No staleness test: `last_bar_at` rejects the SAME bar twice but not a bar that never advances, so a frozen feed — expired key, dead poll loop, cached response — is counted as a forward observation the first time it is seen. Fills were assumed at the mid on both legs, which is not a fill any market order gets; the broker's own XAUUSD table puts the half-spread at $0.30, so a round trip costs the trade something whatever the direction. And gross return was measured fill-to-fill while the cost term was subtracted on top, charging the spread twice — the dangerous direction, because it looks conservative and reconciles cleanly.

#### F265 · Nothing drove the execution path end to end, so the seams between the unit tests were untested

- **Priority** P0 · **Area** Execution
- **Measured now** tests/integration/test_the_execution_path_end_to_end.py drives a CONNECTED paper broker from entry through partial closes, a full close, close-all, a hedge, a broker timeout and a restart, and asserts the seams: partials sum to flat, each close books its own incremental P&L, equal closes keep distinct fill refs, the strict `0 < qty < position.quantity` partial contract is documented, a timeout books nothing, and entry prices survive a restart
- **Fix** Done: `tests/integration/test_the_execution_path_end_to_end.py` drives a genuinely CONNECTED `PaperTradingBroker` through entry, multiple partial closes, full close, close-all across three symbols, a hedge, a broker timeout, an accounting-step inspection, and a restart. It also pins a contract trap that no existing test recorded: `partial_close_position` requires `0 < qty < position.quantity` STRICTLY, so a 1.0 position cannot be closed by passing 1.0 — a caller that assumes it can leaves a position open while the call appears to succeed.
- **Write this test first** Seventeen tests. Mutation-verified at the correct lines: dropping `fill_ref` fails 1, letting close-all skip a symbol fails 1, reporting CUMULATIVE position P&L fails 1, and relaxing the partial guard to `quantity > 0` fails 1. Two mutations initially PASSED and both were instructive: one was a no-op because the value is reassigned from the real fill immediately below, and one hit `place_order` instead of `partial_close_position` because the same guard text appears in both — a reminder that a mutation is only evidence once you have checked which line it changed. The P&L assertion was rebuilt as an increment against the book after an absolute-total version read 15,197 against an expected 22 because of Redis state from a prior run.
- **Verify** `python3 scripts/correction_register.py --id F265`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** The OMS had 105 unit tests and every one of them exercised a single arrow. No test opened a position and carried it through multiple partial closes to flat and then reconciled the result, so the seams between the arrows — where money is recorded wrongly without anything raising — were uncovered: whether partial closes SUM to the opened quantity, whether each close books its own INCREMENTAL P&L rather than the cumulative position P&L (which double-counts every earlier close), whether two identically-sized closes both survive deduplication, whether close-all is idempotent, and whether a broker timeout or an accounting failure leaves the book untouched and visible.

#### F267 · Rounding raw and cost independently broke the gate's reconciliation on correct ledgers

- **Priority** P0 · **Area** Data
- **Measured now** the campaign derives net_return from the ROUNDED raw/cost pair in both the trade record and the export, and the export's own reconciliation compares rounded values, so the gate's 1e-10 check passes on evidence that is otherwise correct
- **Fix** Done: raw and cost are rounded first and net is derived from the rounded pair, in the trade record and again in the export; the export's own reconciliation check was also changed to compare rounded values, because comparing unrounded ones there let the bug through the one place built to catch it.
- **Write this test first** Found by an end-to-end test, not by inspection: the fixture trades exported and the gate returned 'net return does not reconcile' where the test expected a refusal on sample size. Mutation-verified by restoring the unrounded subtraction, which reopens the finding. The end-to-end test now drives real trades through the export into `ml.verify_model.validate_trade_evidence` and asserts the refusal is on n_trades.
- **Verify** `python3 scripts/correction_register.py --id F267`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** The campaign wrote `net_return = round(gross - cost, 10)` while rounding `raw_return` and `cost_return` separately. Rounding is not additive: `round(a-b, 10)` differs from `round(a,10) - round(b,10)` by up to 1e-10, and `ml.verify_model` reconciles to exactly 1e-10. The result is a ledger whose arithmetic was CORRECT before rounding and which the gate refuses with 'net return does not reconcile with raw return minus cost'. On a campaign measured in years that refusal arrives after the wait, and it accuses the evidence rather than the rounding.

#### F269 · The campaign stamped a tick with a timestamp for a bar that never existed

- **Priority** P0 · **Area** Data
- **Measured now** scripts/run_forward_paper_campaign.py no longer contains fetch_last_closed_bar (which labelled a tick `now - 1 day` at midnight, inventing a bar timestamp and pairing it with a price that was not that bar's close), and the live path refuses a bar that is naive, in the future, duplicated, intraday, or today's still-open bar
- **Fix** Done: the function is deleted (119 lines), and the guard is on the path that actually runs — `fetch_recent_bars` refuses a bar whose timestamp is naive, in the future, duplicated, not aligned to a UTC day boundary, or today's still-open bar, and uses the bar's own `close_time` rather than any clock. A `_run_coroutine` helper was added because `asyncio.run` inside a running loop raised RuntimeError that the campaign reported as 'a gold feed key is set but reading bars failed' — a programming error presented as a feed problem.
- **Write this test first** Eleven tests, mutation-verified five ways: dropping the intraday check fails 1, the future check 1, the duplicate check 1, the today-not-closed check 1, and reverting to plain `asyncio.run` fails 9. Measured on a fake feed: a genuine closed daily bar is accepted and every malformed shape is refused with its own message.
- **Verify** `python3 scripts/correction_register.py --id F269`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** `fetch_last_closed_bar` took the newest TICK and returned `(now - 1 day).replace(hour=0,minute=0,second=0)` with that tick's price. A tick at 14:00 Tuesday became 'Monday 00:00' — a timestamp for a bar that never existed, at a price Monday never traded, since the price was Tuesday afternoon's mid. Any observation recorded from that pair is a fabrication that looks like a bar. It was also DEAD CODE, which is why fixing the feed read (F260) did not surface it: nothing called it, but the next person wiring a feed would have found a function that already returned a 'closed bar' and used it.

#### F270 · A fill whose ledger posting failed was invisible to the scan built to find it

- **Priority** P0 · **Area** Finance
- **Measured now** finance/fill_posting.py writes a durable trace (outside the transaction that rolled back) when the ledger cannot post a fill, and finance/reconciliation.py reports it as a fourth `unconfirmed_fill_posting` signal filtered by account, so a fill the venue executed and the books never recorded appears in find_unresolved_fills instead of existing only as a log line
- **Fix** Done: the failure writes a durable trace OUTSIDE the transaction that rolled back — the only way the event can survive the rollback it must perform — and `find_unresolved_fills` gained a fourth signal, `unconfirmed_fill_posting`, filtered by account. The trace records order_ref, account, symbol, side, quantity, price and reason, so the fill can be re-posted. If the trace itself cannot be written the log says so at CRITICAL rather than leaving an operator to assume one exists.
- **Write this test first** Nine tests, mutation-verified three ways: removing the trace write fails 3, removing the scan signal fails 1, ignoring the account filter fails 1. Measured before and after: `ord-FAILED found: False` with zero unresolved entries, then `found: True` with the signal named. The rolled-back row is still absent, so the trace is an addition rather than a reason to keep a half-written record.
- **Verify** `python3 scripts/correction_register.py --id F270`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** `record_fill_in_one_transaction` rolls the local row back when the ledger cannot post, which is right: a row saying 'booked' beside a ledger that does not contain it is worse than no row, because consensus downstream treats the row as truth. The caller is told `unconfirmed` and the REST layer reports it. But the rollback leaves NOTHING, and `find_unresolved_fills` inspects exactly three places — open local trades, the order-intent journal, and broker-reported fills against ledger postings. A fill whose posting failed had no row (rolled back), no intent row (it was past intent) and no ledger postings to be missing against, so it appeared in none of them. Measured: `post status: unconfirmed`, `unresolved entries: 0`, the order found nowhere. The system was honest in its return value and silent in every durable record; recovery depended on somebody noticing a log line.

#### F277 · Risk authorization was bypassable, and the gate waved through a 101x notional order

- **Priority** P0 · **Area** Risk
- **Measured now** risk authorization cannot be bypassed by an alternate route: the department order handler consults the SAME PreTradeGate the execution engine uses and fails closed if the risk module cannot load; the gate prices a market order from the risk manager's mark and REFUSES an unpriceable order instead of skipping the two size checks; and the handler reports what the broker's book shows rather than what the call's return type happened to be
- **Fix** Done: the handler runs the same `PreTradeGate(get_risk_manager())` the execution engine runs and fails CLOSED on any error. The gate prices a market order through `_reference_price` (risk manager mark) and REFUSES when no price is known, in BOTH size checks. The async bridge awaits only awaitable results, and the handler reports what the broker's order book contains. Measured after: the 101x order is `risk_blocked` with no position; a 0.001-unit order fills and reports True. 13 tests, 4 mutations caught.
- **Write this test first** The unpriceable case refuses rather than guessing a price, because a fabricated mark produces a fabricated size limit — and a limit computed from an invented number is worse than none, since it looks measured. Remaining gap, recorded rather than fixed: `core/arbitrage/cross_exchange.py` has its own `place_order` path with no gate reference; it is not wired into any live entry point today, but it is the same shape as defect (1).
- **Verify** `python3 scripts/correction_register.py --id F277`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** Three defects, measured. (1) `ai.departments.markets_execution.place_order` called the broker directly. Its docstring said the ToolBus enforces the LIVE_TRADING gate upstream, which is true of the ToolBus and false of the handler: it is a plain function, callable by anything in the process. Measured on a 10,000-equity paper account: `place_order(quantity=500.0)` -> position 500.0, notional 1,012,362.24, 101x equity, no risk check. (2) Adding the gate was not enough, because `_check_position_size` and `_check_risk_per_trade` were both guarded by `if price > 0` — and a MARKET order has no price. Measured: `PreTradeGate.check(GateOrder('XAUUSD','BUY',500.0))` PASSED all twelve checks. (3) `_run_async` called `asyncio.run` unconditionally, so the synchronous paper broker's fill raised after execution and the handler reported `order_placed: False` about a completed trade — which makes a caller retry.

#### F279 · The master control loop and the arbitrage executor could place orders with no risk check

- **Priority** P0 · **Area** Risk
- **Measured now** `core/mcc/master_control.py::_execute_signal` — which sized orders from a CONFIDENCE number (`max(1.0, round(confidence * 10, 2))`) and sent them — now consults the pre-trade gate and returns on block or gate failure; `ArbitrageExecutor.execute` authorizes each of its two legs separately and refuses if the gate cannot load; a structural guard requires every order-placing module to reference the gate or be declared non-live with a reason, with behavioural tests underneath it
- **Fix** Done: `_execute_signal` runs `PreTradeGate(get_risk_manager()).check(...)` before the broker call and returns on a block or on any gate exception; each arbitrage leg is authorized separately because the gate's limits are per-order and a hedged pair is not one order; `tests/unit/test_no_order_route_skips_the_gate.py` enforces that every order-placing module either references the gate or appears in `NON_LIVE_ROUTES` with a written reason, with four behavioural tests for the master loop and four for arbitrage.
- **Write this test first** The arbitrage executor is UNREACHABLE today — nothing imports `core.arbitrage.cross_exchange` — so it is refused rather than rewired: a gate on a path I cannot exercise end to end is a fix nobody can verify, and there is no exchange credential to exercise it with. The structural guard is a source-level rule, which only catches deletions of the string; the behavioural tests underneath it are what catch a gate that is referenced but never called, and the first version of this file failed exactly that way — deleting the master-loop gate call left it green until four behavioural tests were added. Broker adapters are deliberately exempt: putting limits in every adapter means N copies that drift.
- **Verify** `python3 scripts/correction_register.py --id F279`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** F277 fixed the department route; the same defect existed elsewhere. `core/mcc/master_control.py::_execute_signal` is reachable from the master control loop — the thing that runs the platform — and turned a signal composite directly into a broker market order. Its quantity was `max(1.0, round(confidence * 10, 2))`: a number derived from CONFIDENCE, never from equity, and it cannot have been checked against an account because it does not know one. 6-10 units of gold is a six-figure notional on a small account. `core/arbitrage/cross_exchange.py::ArbitrageExecutor.execute` placed two live limit orders with zero gate references in the module. A scan of the order-placing modules found these two; the other 20 are broker adapters (transports, where the gate belongs above them) or forwarders of already-authorized orders.

#### F31/F32 · Affiliate money state is in memory, and the payout is a TOCTOU

- **Priority** P0 · **Area** Money
- **Measured now** affiliate commissions are conserved, serialised and persisted — the ledger writes through to affiliates/affiliate_referrals/affiliate_payouts, and startup wires the singleton through the registered affiliate_ledger component
- **Fix** **Money conservation is fixed** (2026-09-13). Three ways commission left the ledger without being paid, all reproduced before the fix and all now covered by `tests/unit/test_affiliate_commissions_conserve.py`: (1) `request_withdrawal` tested its running total *before* adding each referral, so the one that crossed the requested amount was marked PAID in full — two 60.00 commissions against a 100.00 withdrawal **destroyed 20.00**, deterministically, behind a live endpoint at `api/monetization.py:1542`; (2) a conversion landing between a payout's total and its settlement pass was settled without being in the total — **70.00 destroyed**, F203's shape one module over; (3) two concurrent payout requests each saw the full balance — **300.00 paid against 150.00 earned**. Referrals now carry `commission_paid` so a withdrawal can settle part of one, and both payout paths plus `convert_referral` hold an `RLock` across the whole read-modify-write. **Persistence landed 2026-09-13.** Three tables (`affiliates`, `affiliate_referrals`, `affiliate_payouts`) with `Numeric(18, 2)` money and a migration, a write-through on every mutation — the payout and the referrals it settled in one transaction, so a payout cannot land without them — a reload that rebuilds the code and user-id indexes as well as the records, and `init_affiliate_manager` wired by the registered `affiliate_ledger` component. That last part is the half F208 proves is not optional: the creator ledger's identical write-through ran nowhere for months because nothing handed the singleton a factory. Adding the `Numeric(18, 2)` columns also exposed AFF-CENTS — the commission carried a fraction of a cent that could never be paid.
- **Write this test first** For the remaining half: credit a commission, rebuild the manager from its store, and assert the balance survived. It will fail today.
- **Verify** `python scripts/correction_register.py --id F31/F32`
- **Skills** `hopefx-money-precision`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F81 · The hedge was marked active before the broker call

- **Priority** P0 · **Area** Risk
- **Measured now** the failure path returns before _hedge_active is set, so a failed hedge is a real retry rather than a latched success
- **Fix** Done: `_hedge_active` is set after a successful placement, and the failure path returns without recording anything, so the next call is a real retry. The account used to be unhedged while every dashboard said hedged, with the duplicate-activation guard latched so no retry was possible.
- **Write this test first** Already carried by the orchestrator's hedge tests.
- **Verify** `python scripts/correction_register.py --id F81`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F84 · The data-layer safety gate was skipped in the condition it exists for

- **Priority** P0 · **Area** Risk
- **Measured now** is_safe_to_trade() is consulted without an _started conjunct
- **Fix** Done: the `_started` conjunct is gone. `_started = True` is the last line of `start()`, so a failure anywhere in startup left it False and the gate was skipped in exactly the state it was written to catch.
- **Write this test first** Already carried; `execution/engine.py` documents the removal at the call site.
- **Verify** `python scripts/correction_register.py --id F84`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### KS-SELFHEAL · ArgoCD self-heal reverts a pod-engaged kill switch

- **Priority** P0 · **Area** Config
- **Measured now** 1 ArgoCD Application(s): a sync cannot revert an engaged kill switch
- **Fix** Layer 5 of the kill switch engages by a pod PATCHING the `hopefx-kill-switch` ConfigMap to `kill_switch_active: "true"` through the Kubernetes API. `k8s/argocd-app.yaml` sets `syncPolicy.automated.selfHeal: true`, whose purpose in that file's own words is to *revert any manual changes made directly to live resources* — and a pod's API patch is exactly that, while Git says `false`. The control of last resort was switched back off by the deployment controller, on the next reconciliation and again every time it was re-engaged, while every manifest, RBAC rule and test read correct. Fixed with an `ignoreDifferences` entry on that ConfigMap's `/data`, which fails safe in both directions: an engaged switch survives a sync, and the documented reset is a `kubectl patch`, not a Git commit.
- **Write this test first** Carried by test_kill_switch_layers_survive_deployment.py::test_self_heal_cannot_revert_an_engaged_kill_switch, plus a companion asserting RespectIgnoreDifferences stays set — without it the exemption applies only to the diff view and the defect returns while the Git entry still reads correct.
- **Verify** `python scripts/correction_register.py --id KS-SELFHEAL`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`
- **Full evidence** This session, 2026-09-13 — found while closing F178/F98

#### MARKETPLACE-PURCHASES-ARE-NEVER-RECORDED · The marketplace page reads a purchase history that nothing writes

- **Priority** P0 · **Area** Money
- **Measured now** tests/integration/test_marketplace_purchase_is_recorded.py → ============================== 10 passed ==============================; durable writes of the purchases key at api/monetization.py:1152
- **Fix** `monetization/marketplace.py` keeps purchases in an in-process `_purchases` dict keyed by purchase id, and its SQL table is reachable only through `check_access(user_id, strategy_id)` — which answers "can this user trade this strategy" and cannot enumerate a user's purchases. Either write `marketplace:purchases:{user_id}` (or a real table query) on purchase and cancel, or delete the page's claim to show history. The routes now refuse rather than reporting an empty state, which is correct and is not the feature.
- **Write this test first** a purchase followed by a `GET /marketplace/subscriptions` that shows the item, plus a cancel that removes it — the pair the refusal tests deliberately cannot satisfy by returning 503
- **Verify** `python scripts/correction_register.py --id MARKETPLACE-PURCHASES-ARE-NEVER-RECORDED`
- **Skills** `hopefx-money-precision`, `hopefx-dead-controls`
- **Full evidence** Found while repairing `GET /marketplace/subscriptions`: the route was falling back to a dead `database.simple_store` import, and moving it onto `api.db_store` revealed that no code path ever writes the key the reader expects

#### MODEL-AGE-IS-MTIME · Deploying a stale model was how the staleness gate got cleared

- **Priority** P0 · **Area** ML
- **Measured now** age comes from a sha256-bound timestamp in registry.json
- **Fix** `_check_model_staleness()` measured the artifact's filesystem mtime. Reproduced against a disposable file: a 90-day-old artifact reported stale=True age=90.0; the SAME BYTES with the timestamp touched reported stale=False age=0.0, with no retraining. Every ordinary operational act writes that timestamp — git checkout, docker build, cp -r, rsync without -t, restoring a backup — so the gate that exists to stop the platform trading on an out-of-date model was cleared by the act of deploying the out-of-date model. It failed in the unsafe direction and silently. Age now comes from a timestamp bound to the artifact's sha256 in registry.json, which makes it a property of the BYTES: `trained_at` preferred, `registered_at` as the fallback (today's registry records only the latter, and it is still sha-bound and still immune to a touch). Where several versions carry the same digest the EARLIEST wins — re-registering unchanged bytes under a new version is the same defect wearing a different hat, and the earliest date can only make a model look older. Every way provenance can be unusable — absent, malformed, not matching the bytes, or future-dated beyond clock skew — reports STALE, so STALE_MODEL_BLOCK blocks, which is the right answer to "I cannot tell you how old this model is". SEE MODEL-166-DAYS-OLD: turning this on revealed that the committed model is well past the limit, which the mtime had been hiding.
- **Write this test first** tests/unit/test_model_age_is_training_age.py — fifteen tests, twelve of which fail when the mtime read is put back. Two existing tests asserted the defect (test_fresh_file_returns_false, test_fresh_model_not_stale: a just-written file with no provenance was "fresh") and were rewritten with what they used to claim recorded in the docstring, not deleted.
- **Verify** `pytest tests/unit/test_model_age_is_training_age.py tests/unit/test_inference_engine.py tests/unit/test_ml_inference_engine.py -q`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`, `systematic-debugging`
- **Full evidence** External audit of 40cb9419, 2026-09-14 — reproduced here before the fix

#### NOTEBOOK-EXEC-IN-PROCESS · Any trader could run arbitrary Python inside the API process

- **Priority** P0 · **Area** Security
- **Measured now** 3 cell-executing routes require superadmin + 2FA; cells run in ai.sandbox.runner's child process; no exec/eval/compile in the module
- **Fix** `ResearchNotebookEngine._simulate_execution` ran `exec(compile(code, "<cell>", "exec"))` with the full `__builtins__` inside the API worker — the process holding the broker keys, the Stripe secret and the database URL — and its docstring said it used RestrictedPython, which it never did. Three routes reached it (`/notebooks/{id}/cells/{cell_id}/execute`, `/notebooks/{id}/execute` and the `/run` alias) behind only `require_role('trader')`, so any trader could print every secret in the environment or rewrite a live module. A test file also asserted that cell execution was 'sandboxed in a subprocess'. Narrowed on both sides: the three routes now depend on `require_superadmin_2fa` (ownership check unchanged), and a cell runs through `ai.sandbox.runner.run` — separate process, allowlisted environment, rlimits, wall-clock kill, socket block, static pre-filter — with its default limits unchanged. If the runner cannot be imported (no `resource` module) or does not complete, the cell is ERROR; there is no in-process fallback. The runner is not a kernel jail and can still READ what the service user can read, which is why the superadmin gate stays even with the sandbox. Also fixed on the way: `GET /notebooks/{id}` and `/run` read a non-existent `NotebookCell.created_at` and answered 500 for any notebook with a cell.
- **Write this test first** tests/unit/test_research_notebook_executor_is_sandboxed.py — 15 of its 21 tests fail on the pre-fix tree (research/__init__.py stashed). The containment tests reach `__import__` through `__builtins__`, a spelling the static pre-filter does not catch, so they prove the process boundary and not just the denylist. The runner-unavailable test records every `builtins.exec` call and asserts there were none.
- **Verify** `python scripts/correction_register.py --id NOTEBOOK-EXEC-IN-PROCESS`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** Found by reading research/__init__.py, 2026-10-02 — reproduced by the tests before the fix

#### PGSCHEMA-BOOLEAN-INTEGER-DEFAULT · Two Boolean columns defaulted to `text("0")`, which PostgreSQL refuses outright

- **Priority** P0 · **Area** Database
- **Measured now** no Boolean default in the models or the 56 migrations carries an integer literal (24 Boolean column statements examined); `alembic upgrade head` runs on PostgreSQL 16, `pg_attrdef` is swept for the shape, and the pre-fix DDL is executed to prove the server does reject it
- **Fix** `database/user_models.py` declared `two_factor_verified` with `server_default=text("0")` and migration `b0c9d8e7f6a5_record_session_second_factor_evidence` carried `sa.text("0")` inside `op.add_column`. On PostgreSQL an unquoted integer is not a Boolean expression, so the model schema could not be created on a real server *at all* — every Postgres-backed test died in `create_all`, and sqlite, which coerces, hid it. The migration half is narrower and worse: its `_existing_columns()` early-return means the branch only runs on a database that reached it without the column, which is exactly the half-applied deployment it was written to repair. Measured both ways: `DEFAULT 0` is rejected with that error, `DEFAULT '0'` is accepted through the implicit cast, `DEFAULT false` is accepted. Both sites now say `false()` / `sa.false()`, which renders `false` on PostgreSQL and `0` on sqlite, so one declaration covers both. `e2f3a4b5c6d7`, the sibling migration that added the same column on the other branch, already used `sa.false()` — the pair had drifted, which is why one path worked. The other two quoted-string defaults the same search found (`c1d2e3f4a5b6` `is_active` = `"1"`, `f6e5d4c3b2a1` `verified` = `"0"`) are *not* broken and were deliberately left alone: tidying accepted SQL into prettier accepted SQL is churn, and the quoted/unquoted line is the actual rule.
- **Write this test first** `tests/integration/test_migrations_upgrade_head_on_real_postgres.py` — must run `alembic upgrade head` against a real server, sweep `pg_attrdef` for any boolean column defaulted to a bare integer, and execute the pre-fix `DEFAULT 0` and require the refusal, so the fix is pinned as a shape and not as one column.
- **Verify** `.venv/bin/python -m pytest -q tests/integration/test_migrations_upgrade_head_on_real_postgres.py`
- **Skills** `verification-before-completion`, `systematic-debugging`
- **Full evidence** Real-server pass, 2026-11-18 — `Base.metadata.create_all()` against PostgreSQL 16.2 raised `column "two_factor_verified" is of type boolean but default expression is of type integer`, and the same literal was live in a migration's `op.add_column`

#### POSITION-MUTATE-ROUTE-KILL-SWITCH-ORDER-UNPINNED · Nothing proved that a halt, or an unreadable kill switch, blocks PATCH /positions/{id} before the broker is consulted

- **Priority** P0 · **Area** Risk
- **Measured now** _check_kill_switch() runs at offset 239 of modify_position, before the broker resolution at 470, and the route test asserts both the halted and the unreadable-switch refusals through the running app
- **Fix** `modify_position` calls `_check_kill_switch()` as its first statement, then resolves the broker, then checks ownership. That order is the control: a position mutation is an order, and reading the halt second means a deployment without a broker answers 503 for the wrong reason while a deployment with one reaches the venue before the halt is consulted. `tests/integration/test_p0_routes_that_had_no_citing_test.py` pins it through the running app — 503 "Trading halted" when the switch reads active, 503 "kill switch check unavailable" when the singleton cannot be imported (fail closed, not open), 422 on a negative `stop_loss` before any venue call, and 401/403 for the anonymous and sub-trader caller. The same file covers `DELETE /positions/{id}`, `GET /trade-breakdown` and `POST /push-token`: 18 tests, all passing.
- **Write this test first** Injection control run against a scratch edit of `api/trading.py` and reverted: moving `_check_kill_switch()` after the broker check turned 2 of the 4 modify-route tests red (`assert 'kill switch check unavailable' in 'broker not initialised.'`) and the file was byte-identical to its backup afterwards (`diff -q` silent). The stub replaces the kill-switch *singleton*, not the guard: `_check_kill_switch`, the ordering inside the handler and the HTTP mapping are production code. Activating the real switch was rejected: `activate()` writes a state file and asks the broker to cancel open orders, which is a side effect larger than an assertion about a response code.
- **Verify** `python -m pytest tests/integration/test_p0_routes_that_had_no_citing_test.py -q`
- **Skills** `hopefx-invariants`, `verification-before-completion`
- **Full evidence** Blueprint 2026-11-18, Phase 4 — every risk limit must hold on every order path

#### READ-ROUTES-REPORT-OUTCOMES-THEY-DID-NOT-VERIFY · Twenty-eight read routes answered with `null`, zeros or an empty list when a dependency failed

- **Priority** P0 · **Area** Money
- **Measured now** 0 findings with 33 handlers exempted by name; the ratchet test re-runs the sweep in-process against these 140 api files and refuses a stale artifact, a new finding or an exemption that no longer describes a handler that exists
- **Fix** Refuse in the shape `api/error_details.py::unavailable_read` produces — 503 with `control`, `measurement_status`, `unavailable_reason` and the sentence "this is not a claim that it is empty" — and never answer a failure with the value that looks like an unremarkable state. Three of the repairs were not reads at all: `activate_hedge` called a method the broker object does not have behind a `hasattr` guard and returned `ok: true`; `max_risk_override` reached for a `RiskManager._instance` singleton that does not exist; and a `BTC 65000.0` literal was the fallback rate for a dead price feed.
- **Write this test first** `tests/integration/test_read_routes_refuse_instead_of_reporting_none.py` — 28 tests, one per route, each pairing the refusal with a positive control so a permanently-503 route cannot pass. Two pre-existing tests had to be rewritten first, because their contract was the bug: `test_api.py::test_get_risk_metrics` accepted `[200, 500]` and `test_api_db_flow.py` asserted 200 for a route that answered five zeros.
- **Verify** `python scripts/audit_route_truthfulness.py && APP_ENV=test .venv/bin/python -m pytest tests/integration/test_route_truthfulness_ratchet.py tests/integration/test_read_routes_refuse_instead_of_reporting_none.py`
- **Skills** `hopefx-dead-controls`, `hopefx-money-precision`, `test-driven-development`
- **Full evidence** Found by writing `scripts/audit_route_truthfulness.py` and letting it read all 134 modules under `api/`; the trajectory was 61 → 52 → 46 → 7 → 8 → 0 findings, and the full narrative per repair is in the commit history (`bec0ee7`)

#### ROUTER-OVERRULE · A router policy denial was overruled by the engine that asked for it

- **Priority** P0 · **Area** Brokers
- **Measured now** a router policy denial is terminal on the fallback path; only an allow-listed transport gap may still place directly
- **Fix** `hopefx_engine._execute_decision` falls back to a direct `broker.place_order` when ExecutionEngine is unavailable. On that path it called SmartRouter and then did this: if the status was `rejected` or `error`, log a warning and place the order anyway. `rejected` is not only 'no venue was reachable' — `execution/smart_router.py` returns it for five POLICY denials: `unauthorized:…` (enforce_order_authorization refused, logged CRITICAL as 'Router BLOCKED order', under a comment reading *no order may reach a broker without a risk-approval token + decision id*), `spread_too_wide:…`, `sentiment_blackout:…`, `macro_impact_blackout:…` and `fia_throttle:…` (FIA 3.4). All five were followed by the order reaching the broker. The purest `hopefx-dead-controls` shape: the control fires correctly and the caller ignores it. The path runs only when ExecutionEngine is unavailable, which makes it rare rather than safe — the 12-check pre-trade gate is absent there too, so the router's verdict was the last policy control standing. Fixed by classifying the refusal: `_router_refusal_is_terminal` allow-lists the transport GAPS (`no_brokers_available` — nothing transmitted, and the pre-route gates already passed to reach it) and treats everything else as terminal. An allow-list, not a deny-list, so a policy reason added to the router later is terminal by default rather than silently overruled. `all_brokers_failed:…`, `timeout:…` and an exception out of the router are terminal too: a broker was reached, so an order may be in flight and sending another is the duplicate fill ROUTER-TO exists to prevent — recovering those needs order-identity reconciliation, not a retry.
- **Write this test first** `tests/unit/test_router_policy_denial_is_terminal.py` — 17 of its 20 tests fail on the pre-fix tree. They drive the real `_execute_decision` with a spy broker rather than re-implementing its branch. The 3 that pass both ways are controls: a policy-clean transport gap must STILL be able to place (otherwise 'never trade' passes every other test), a routed fill must not be sent twice, and the reason strings asserted here are checked to be strings the router really produces rather than fiction.
- **Verify** `python scripts/correction_register.py --id ROUTER-OVERRULE`
- **Skills** `hopefx-dead-controls`, `test-driven-development`
- **Full evidence** Found 2026-09-14 from an external source-inspection review (M03), then reproduced here

#### ROUTER-TO · A fallback broker timeout re-routed and risked a duplicate fill

- **Priority** P0 · **Area** Brokers
- **Measured now** 2 TimeoutError clause(s) — the fallback loop must stop the chain, not re-route
- **Fix** Done: a timeout in the fallback loop stops the chain. A timeout is not a confirmed failure, so the order outcome is unknown and re-routing can place a second live order.
- **Write this test first** tests/unit/test_brokers_smart_router_coverage.py::TestExecuteWithFallback::test_a_fallback_timeout_does_not_place_a_second_order
- **Verify** `pytest tests/unit/test_brokers_smart_router_coverage.py -q`
- **Skills** `hopefx-money-precision`, `hopefx-dead-controls`
- **Full evidence** This session, 2026-09-13 — commit 12bef2bb

#### SCHEMAGUARD-37-NAMED-CONSTRAINTS-UNREFUSED · 40 named P0 constraints were declared, cited by no test that ever made the server refuse a row

- **Priority** P0 · **Area** Database
- **Measured now** every discovered guard is looked up in `pg_constraint`, required to be validated, and refused by name from a violation derived from its own text — with a falsification test that drops a guard and asserts the verdict flips
- **Fix** The matrix counted 37 constraints no test named: the payout and commission non-negativity checks, the ledger and approval state machines, the sha256 length guards, and a dozen uniqueness guards including `uq_ledger_txn_idempotency`, which is what stops a retried ledger write from becoming two entries. `tests/unit/test_schema_guards_and_approval_invariants.py` pins each name into the DDL a migration would emit; that is a claim about text. `tests/integration/test_schema_constraints_enforced_on_real_postgres.py` asks the harder question in four tiers — present in `pg_constraint`, `convalidated` (a `NOT VALID` constraint is a note, not a guard), refusal *and* acceptance for every CHECK, and duplicate-plus-distinct-key for every UNIQUE, which is the half that catches an over-tight guard. Violations come from each constraint's own SQL via `check_recipe`, which raises `NoRecipe` rather than skipping a shape it cannot express; exactly one CHECK, the creator sales split, is answered by a hand-written registration because its truth is about three columns at once. Rows are built by asking the server (`satisfying_row`): a hand-listed fixture for a 74-table schema drifts, and drift shows up as a schema finding when it is a fixture bug. Refusals must *name* the guard under test, and the column under test is `pinned` so the repair loop cannot edit the violation away into a vacuous pass.
- **Write this test first** `tests/integration/test_schema_constraints_enforced_on_real_postgres.py` — presence, `convalidated`, accepted+refused per CHECK, duplicate+distinct per UNIQUE, and a falsification test that drops `ck_ledger_txn_status` from the live database, requires the row to be accepted, then restores it and requires the named refusal again.
- **Verify** `.venv/bin/python -m pytest -q tests/integration/test_schema_constraints_enforced_on_real_postgres.py`
- **Skills** `verification-before-completion`, `hopefx-money-precision`, `hopefx-invariants`
- **Full evidence** Traceability matrix at `7d45264`: 37 constraint rows ABSENT (now 40 discovered, 12 UNIQUE among them) — see `docs/TESTING_TRACEABILITY.md`

#### WALLET-DEAD · The wallet ledger has no production consumer, so `wallet_transactions` is never written

- **Priority** P0 · **Area** Money
- **Measured now** the wallet ledger has 4 production consumer(s): api/billing.py, api/payments.py, payments/wallet_reconciliation.py
- **Fix** `payments/wallet.py::WalletManager` is 700 lines of correct, tested, exact-Decimal ledger — balance validation, a rollback when the ledger write is refused, freeze and transfer paths — and no production module uses it. Measured by an exhaustive sweep of every tracked `.py`: the only references are its own module, the `payments/__init__.py` export, `core/app_state.py` declaring the slot as `None`, and `core/startup_factories.py::init_wallet`, which builds one into `app_state.wallet_manager` that nothing ever reads. Dynamic access was checked too — no string form of the name appears anywhere. This is `portfolio/pms.py`'s shape (F158), not F208's: the module is not merely unwired, it is unreferenced. The user-facing surface reads elsewhere — `/billing/balance` reads the broker account and the subscription manager, `/billing/transactions` reads Stripe and subscription events. So `WalletManager` is the only production writer of `wallet_transactions`, and it never runs: the table is permanently empty, which is what makes AML-UNREACHED's daily rules unfireable and what `health_check_service.py` aggregates to zero. The fix is a decision, not a refactor: either the wallet becomes the ledger the withdrawal path writes through, or it is retired and AML and the health check are pointed at whatever is authoritative instead. Deleting it silently is the one wrong answer — the AML rules would then read an empty table with nothing left to explain why.
- **Write this test first** Assert a production caller exists: drive a withdrawal through the API and assert a row lands in `wallet_transactions`. It will fail today, at the point where there is no path from any endpoint to the ledger.
- **Verify** `python scripts/correction_register.py --id WALLET-DEAD`
- **Skills** `hopefx-money-precision`, `hopefx-dead-controls`
- **Full evidence** Found while wiring the creator and affiliate ledgers (F208, F31/F32)

#### AFF-CENTS · An affiliate commission carried a fraction of a cent that could never be paid

- **Priority** P1 · **Area** Money
- **Measured now** commissions are quantized to cents with ROUND_HALF_UP where they become authoritative
- **Fix** `Referral.convert` stored `subscription_amount * commission_rate` raw. Decimal multiplication keeps every digit, so 10% of 3,333.33 was 333.3330. Reproduced with no concurrency and no database: withdrawing the 333.33 that *can* be paid left 0.0030 outstanding, which is below MIN_PAYOUT (100.00) so no withdrawal could ever take it, and which kept `outstanding_commission` above zero so the referral never reached PAID — it sat in the CONVERTED working set permanently, showing the affiliate a pending balance they could not withdraw. The new `Numeric(18, 2)` ledger columns exposed the same defect from the other side: storage truncated 333.3330 to 333.33, so the database and memory disagreed about what was owed. Fixed by quantizing to cents with ROUND_HALF_UP where the commission becomes authoritative, matching `monetization/revenue_split.py`. `round()` would round half to even, which is not how money rounds.
- **Write this test first** `tests/unit/test_affiliate_commission_is_payable_in_cents.py` — eight of its ten tests fail on the pre-fix tree, including the stranding reproduction above.
- **Verify** `python scripts/correction_register.py --id AFF-CENTS`
- **Skills** `hopefx-money-precision`, `test-driven-development`
- **Full evidence** Found while adding the affiliate ledger tables (F31/F32, second half)

#### AGENT-DEADLINE-UNENFORCED · An agent run that blew its deadline reported success

- **Priority** P1 · **Area** AI
- **Measured now** one absolute deadline, rechecked after planning and after each tool call
- **Fix** `run_loop` checked the clock at the TOP of each step and nowhere else, so the budget bounded when work was allowed to START rather than when it had to be finished. Reproduced with a planner that consumed 2s against a 1s budget: completed=True, stopped_reason="planner_finished". That is worse than a late answer — `completed` is what a caller reads to decide whether to act on the run, and `_remember()` writes it to memory, so a run that blew its deadline became a successful precedent for the next one. There is now one absolute deadline computed once (not re-derived per step, which would let N steps of just-under-the-limit each pass while the run ran N times over), rechecked after the planner returns and after every tool call, and `LoopContext.remaining_seconds` tells the planner how long it has so an overrun can be avoided rather than only detected. What it deliberately does NOT claim is cancellation: Python cannot interrupt arbitrary synchronous code, and a thread timeout only abandons the waiter while the work continues — and a tool handler here may be mid-way through a broker or database call, so abandoning one is worse than waiting. The loop bounds what it STARTS and what it ACCEPTS, and says so. The remaining time is NOT given to tool handlers, which is a deliberate gap: `ToolBus.invoke` forwards `**context` straight to `registered.handler(**context)`, so an extra keyword raises TypeError in every handler that does not declare it — every tool on the platform. Doing it properly needs an opt-in on the registration the way `wants_operator` already works, which is a change to the tool contract rather than to this loop. An earlier draft of the fix CLAIMED in a comment that handlers were told; that comment was false and is corrected, because a note describing a mechanism that does not exist is the same defect class as a gate that does not run.
- **Write this test first** tests/unit/test_agent_deadline_is_enforced.py — nine tests. Four injections were run; one of them (removing the post-tool recheck) initially passed all of them, which made that branch a control no test held, so a ninth test was added for what it actually changes: the audit record. It now fails under that injection.
- **Verify** `pytest tests/unit/test_agent_deadline_is_enforced.py tests/unit/test_agentic_loop.py -q`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** External audit of 40cb9419, 2026-09-14 — reproduced here before the fix

#### AI-GATE · Two acceptance tests the AI layer must not ship without

- **Priority** P1 · **Area** AI authority
- **Measured now** scope: tests/unit/test_agent_actions_are_enforced_not_prompted.py · approval: tests/unit/test_agent_actions_are_enforced_not_prompted.py · enforced through the bus: tests/unit/test_agent_tool_genai_spans.py
- **Fix** Adopt both before writing more agent code: an agent calling an action outside its scope must FAIL THE BUILD, and a proposal executing without an approval record must fail the build. `enforce_agent_action` and `ToolBus.invoke` already run outside tests, so this is about keeping them enforced as the layer grows — without these, the spec's approval queue is the same shape as F176: a control described accurately and enforced by convention. Note the inherited prerequisites, each tracked here: the AI kill switch depends on F139 (now fixed), and the agent sandbox on F130 (open — unsigned patches) and F184 (fixed).
- **Write this test first** The two tests are the deliverable. Write them red: grant an agent a narrow scope, call outside it, assert refusal; submit a proposal with no approval record, assert it does not execute.
- **Verify** `python scripts/correction_register.py --id AI-GATE`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`, `threat-modelling`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — AI Core section

#### AI-SURFACE · Superadmin surface must differ by capability, not by a UI branch

- **Priority** P1 · **Area** AI authority
- **Measured now** server-side capability enforcement is pinned with a 403 assertion
- **Fix** Done for the enforcement half: server-side capability is pinned with a 403 assertion. The remaining work is structural — separate components rather than `if (isSuperAdmin)` branches, plus the direct-GET probe from F198 applied to the operator routes, so an unprivileged user cannot reach an admin view by typing its URL.
- **Write this test first** A 403 test per privileged endpoint, and a direct-GET probe per operator route.
- **Verify** `pytest tests/unit/test_superadmin_capabilities_are_server_enforced.py -q`
- **Skills** `threat-modelling`, `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — AI Core section

#### AUDITOR-TREATED-EVERY-PARAMETRIZED-TEST-AS-A-NON-TEST · `scripts/audit_test_quality.py` listed `parametrize` in `NON_TEST_DECORATORS`, so 1,047 real test functions (3.2% of the suite) were skipped by every weak-test rule and by the `test_functions` denominator the register publishes as "bodies read"

- **Priority** P1 · **Area** Testing
- **Measured now** all 6 detectors catch their fixture snippet; 8 exemption controls hold
- **Fix** The tuple exists to stop `tests/conftest.py`'s `@pytest.fixture def test_config()` from being reported as a vacuous test, which is a real false positive worth killing. `parametrize` does not belong in it for the same reason the others do: `@pytest.fixture`, `@property` and the pydantic validators decorate things that are not tests, while `@pytest.mark.parametrize` decorates tests. So the rule named in the artifact's own prose — how many bodies the auditor read — was a count of bodies it chose not to read. The fix is the one-word removal plus the obligation it creates: 35 previously invisible findings appeared (VACUOUS +12, RANGE-OK-4XX +8, MOCK-ONLY +4, TAUTOLOGY +4, RANGE-OK-5XX +4, NO-PRODUCTION +3), the ratchet ceilings were moved to that corrected measurement with the arithmetic written next to each number, and the auditor ships the two-sided control so the exclusion cannot return by accident or on purpose — a parametrised vacuous test is flagged, a fixture named `test_config` is not.
- **Write this test first** Write the control before the fix: `run_negative_controls()` gains a parametrised vacuous test that must be flagged and a `@pytest.fixture def test_config()` that must not be, and `--self-test` fails if either direction is wrong. A one-sided control would have permitted the original bug.
- **Verify** `.venv/bin/python scripts/audit_test_quality.py --self-test`
- **Skills** `systematic-debugging`, `verification-before-completion`
- **Full evidence** This session, 2026-11-19 - found while reconciling a test-function count: I added four test functions and the artifact moved by two, and the two that vanished were the parametrised pair

#### BACKUP-URI-DROPS-THE-SOCKET-THE-DEPLOYMENT-NAMED · database/backup.py builds its pg_dump command from hostname/port only, so a Unix-socket DATABASE_URL dumps whatever the libpq default socket holds — a successful backup of the wrong database

- **Priority** P1 · **Area** Database
- **Measured now** `_backup_postgres` now reads the connection's socket from the URL (found parse_qs, parsed.query), so a Unix-socket DATABASE_URL backs up the database it names
- **Fix** `_backup_postgres` parses the URL, then appends `-h` only `if parsed.hostname`. `postgresql://user@/db?host=/cloudsql/<instance>` has an empty authority and carries the location in the query, which is the usual spelling for Cloud Run/Cloud SQL and for any local setup that talks to a socket. So `pg_dump` runs with no `-h`, libpq falls back to `/var/run/postgresql` and port 5432, and the outcome depends on what is listening there: nothing, and the backup fails with a connection error that names a host nobody configured; or something, and the backup succeeds, `verify_backup` finds statements and tables, and the artefact is a dump of the wrong cluster. The second is the dangerous one because every check in the pipeline passes. This repository's own `tests/integration/_postgres_server.py` hands out exactly such a URL when it starts `pgserver`, which is how it was noticed: the first version of the restore test failed here not because the code was wrong but because the test built `psql` arguments the same incomplete way. Fix by passing the query's `host`/`port` through (or by handing `pg_dump` the whole connection string, which libpq parses natively and which removes the argument-by-argument reimplementation that lost the field in the first place), and mirror it in `_psql`. No product code was touched here: the owner's instruction was to close skips, not to change what a production backup connects to, and the second shape deserves its own decision about which of the two fixes to adopt.
- **Write this test first** Write the test before either fix: `run_backup` against a URL whose `?host=` names a socket directory holding a server with a marker row must produce a dump containing that marker, and must not silently succeed against a second server on the default socket. Assert both the content and the refusal, because the defect is a backup that looks valid.
- **Verify** `python -m pytest tests/integration/test_database_restore_postgres.py tests/unit/test_database_backup.py -q`
- **Skills** `hopefx-money-precision`, `verification-before-completion`
- **Full evidence** This session, 2026-11-18 — surfaced while making the restore test's own psql invocation handle a socket URI

#### CI-LINT-SCOPE-DECLARES-CLEANLINESS-IT-DOES-NOT-HAVE · the lint job in `.github/workflows/ci.yml` asserts that every directory it feeds to `ruff check` and `ruff format --check` is clean at this commit; the workflow's own two commands, run verbatim over the workflow's own path list with the version it pins (`ruff==0.17.0`), report 210 errors and 122 unformatted files (214 / 122 under ruff 0.17.5 — the probe names the version it measured, because that 4-error spread is a version artifact and not progress)

- **Priority** P1 · **Area** CI
- **Measured now** 0 errors and 0 unformatted files across 22 declared paths
- **Fix** The comment beside the step is dated and was true of the list as it stood then: F-74 widened the scope to `ai/`, `devices/`, `database/`, `scripts/` and others, and the sentence about cleanliness was carried forward over the wider list. Because Actions cannot run on this account, the step has never contradicted it out loud. The debt is not uniform: `ai/` holds 161 of the 210 errors, and the rule families are `PLR2004` (77, magic-value comparisons), `F401` (28), `S110` (16, try/except/pass), `F841` (8) and `B905` (6, `zip` without `strict=`). The last family is the one to read as a candidate defect rather than lint noise: in a repository that reconciles two lists into a ledger, a silently truncated `zip` is a missing row. Deliberately NOT repaired by a `--fix` sweep in the commit that found it — 51 fixable and 40 unsafe fixes across 1,160 files is the churn that lets a real change hide — so the sweep belongs in its own reviewed pass, directory by directory, with those six `B905` sites inspected by hand first. After this round formatted the three `scripts/` files it touched, 8 files in `scripts/` remain (`audit_test_quality.py`, `capability_callers.py`, `ci/assurance_report.py`, `ci/gate_background_task_handles.py`, `ci/gate_frontend_initial_payload.py`, `ci/gate_requirements_traceability.py`, `requirements_traceability.py`, `statistical_evidence_report.py`), plus `risk/enforcement.py`, 12 in `api/` and 64 in `ai/`. Reproduce with the two commands in the workflow step, run with the pinned version: `.venv/bin/python -m ruff check --config ruff.toml <paths>` and the same with `format --check`.
- **Write this test first** Pin the measurement, not the claim: read the path list out of `ci.yml`, run the same two commands with the pinned version, and require zero of each — so the finding closes when the sweep is done, and the scope cannot grow again without the number moving. The repository already holds the witness — `tests/unit/test_the_lint_scope_covers_the_operative_packages.py`::test_the_lint_gate_passes_as_ci_runs_it — which reads the path list out of `ci.yml` and runs it; it was red on `ruff check` before this finding was written, and it has been extended today to run `ruff format --check` too, because the step is two commands and the second was unobserved. It quotes the ruff version it measured, since 0.17.0 and 0.17.5 disagree by four errors and a test that cannot say which compiler judged it is not a measurement.
- **Verify** `.venv/bin/python scripts/correction_register.py --id CI-LINT-SCOPE-DECLARES-CLEANLINESS-IT-DOES-NOT-HAVE`
- **Skills** `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** This session, 2026-11-19 - found while checking whether this round's own edits would pass the format step: installing the version CI pins (`ruff==0.17.0`) and running the workflow's two commands verbatim over the workflow's own directory list

#### DRIFT-ABSENCE · A feed outage was scored as feature drift

- **Priority** P1 · **Area** ML
- **Measured now** absence and drift are counted apart, z_max is over measured features only, absence is logged at ERROR and both counts are on the status payload. Whether absence should itself halt inference is a separate gate and is the owner's call (DRIFT-ABSENCE)
- **Fix** `_check_feature_drift` scored every feature as `|live - train_mean| / std`. A feature the pipeline could not supply arrives ZERO-FILLED, so its z is large whenever the training mean is far from zero — and absent data read as drift. Measured on the shipped stats: 103 of 176 features zero-filled, and 12 of the 14 exceeding z=4.0 absent rather than drifted; at the deployed chart's z=3.0 it is 15 of 15. So with DRIFT_BLOCK armed a FEED OUTAGE halts the desk and the log blames the model — an operator chases a retrain while the real fault is a dead feed. This became live when DEPLOY-CHART set DRIFT_BLOCK=true on the chart ArgoCD deploys, which previously set nothing and inherited the false default. Fixed with the same rule scripts/drift_guard_report.py already used — live exactly zero while the training mean is not — so the block fires on distribution change, `z_max` is computed over measured features only (it feeds model-quality scoring, which would otherwise draw a second wrong conclusion from the same missing data), absence is logged at ERROR, and both counts reach the status payload. **Whether absence should itself halt inference is NOT decided here**: it arguably should — a model predicting from 103 zero-filled features is not predicting from much — but that is a new gate with its own blast radius, and inventing it would be the same mistake in the other direction. That is the owner's call.
- **Write this test first** tests/unit/test_drift_guard_separates_absence_from_drift.py — seven, six red on the pre-fix tree. Two are controls that matter: a genuine 30-sigma move must STILL be caught (a guard that stopped reporting drift would pass the main test), and a feature whose TRAINING mean is legitimately zero must not be exempted — otherwise the rule becomes a hole in the guard rather than a fix to it.
- **Verify** `python scripts/correction_register.py --id DRIFT-ABSENCE`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** This session, 2026-09-13 — measured by scripts/drift_guard_report.py

#### ENV-EXAMPLE-DEAD-KNOBS · Three risk limits an operator could set, and nothing read any of them

- **Priority** P1 · **Area** Configuration
- **Measured now** all 990 documented keys appear in the source
- **Fix** `.env.example` is the only description of this platform's configuration an operator has, and 26 of its 969 keys appeared in NO source file. They were not random rot — almost every one was a near-miss of a live name: `SELF_HEAL_ENABLED` for `SELF_HEALER_ENABLED`, `SPREAD_SPIKE_THRESHOLD` for `SPREAD_SPIKE_MULTIPLIER`, `TWAP_DURATION_S` for `TWAP_DEFAULT_SECS`, `PAPER_SPREAD_BPS` for `PAPER_FALLBACK_SPREAD_PCT`. Three sat under a heading reading `# Risk limits` on a money-moving system: `RISK_DAILY_LOSS_LIMIT=500` (the live knob is `RISK_MAX_DAILY_LOSS_PCT`, a fraction rather than dollars), `RISK_MAX_LEVERAGE=10` (`MAX_LEVERAGE_RATIO`) and `RISK_PER_TRADE_PCT=0.01` (`MAX_RISK_PCT_PER_TRADE`). The last is the worst of them: 0.01 is also the DEFAULT of the live name, so an operator halving it to 0.005 saw a file that agreed with the risk actually in force and had no way to tell it had changed nothing. Each dead line is now a comment naming the live key, so the old spelling stays searchable. Two keys going the other way — `JWT_SECRET` and `REQUIRE_EMAIL_VERIFICATION`, written into every generated `.env` by `scripts/bootstrap_dev.py` — were documented for the first time; `JWT_SECRET` signs white-label tenant tokens and is now placeholder-guarded at startup.
- **Write this test first** tests/unit/test_env_example_documents_real_variables.py fails with all 26 named and line-numbered on the pre-fix tree. Its rule is deliberately weak in the safe direction — a key must appear as a literal SOMEWHERE in the source — because the first version scanned for `os.getenv("X")` and would have reported eleven live trading-strategy knobs as dead: this codebase reads env through helpers (`_env_float("EDGE_SELECTOR_MAX_LOT", 0.01)`) and declarative tables (`_FeatureDef("FEATURE_COPY_TRADING", ...)`). The checker also excludes ITSELF: its docstring names seven dead keys to explain them, and on the first run that table was the only place they appeared, so it passed them — F257 committed by the checker written to prevent it.
- **Verify** `python scripts/correction_register.py --id ENV-EXAMPLE-DEAD-KNOBS`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** Measured 2026-09-18 by comparing every key against the whole source tree

#### F106 · Nothing tests the TradeExecutor ↔ real-connector join

- **Priority** P1 · **Area** Tests
- **Measured now** exercised against autospec'd connectors by tests/unit/test_trade_executor_against_real_connectors.py. Note the finding's premise was wrong: BrokerConnector.place_market_order is a concrete base method every connector inherits, so the signature mismatch F61 describes does not exist
- **Fix** `TradeExecutor` was tested against `MagicMock` brokers only. A mock with no spec agrees with every call, so nothing in the suite could tell a real connector surface from an invented one. Closed with `create_autospec(..., spec_set=True)` against all 15 concrete connectors. **The finding's stated cause was wrong, and this is the correction.** It said F61's mismatch — the executor calling `place_market_order` while connectors implement `place_order` — would surface at the first live order, and `grep -c 'def place_market_order' brokers/*.py` returns 1, which appears to confirm it. It does not. `BrokerConnector.place_market_order` is a CONCRETE base method (brokers/base.py:558) adapting the router's (symbol, side, quantity) contract onto each connector's `place_order`, handling sync and async bodies and normalising the result. Every connector inherits it; a per-file grep cannot see an inherited method, so it counted the one class that overrides it and called the other fourteen broken. An adapter was written against that phantom before these tests caught it — carrying a fallback branch getattr could never reach, a guard that can never open, added while closing a finding about guards that can never open. It was reverted.
- **Write this test first** Carried by tests/unit/test_trade_executor_against_real_connectors.py — 37 assertions across 15 connectors. Three are shaped to fail if a belief drifts: one fails the moment BrokerConnector.place_market_order is removed (when the register's original claim would become true), one fails if any override narrows the signature the executor calls, and a positive control shows in four lines why a spec-less mock could not have caught either outcome.
- **Verify** `python scripts/correction_register.py --id F106`
- **Skills** `hopefx-dead-controls`, `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F119 · Annualised return divided 252 by the sample length

- **Priority** P1 · **Area** Quant
- **Measured now** no annualisation divides 252 by the sample length; backtesting/metrics.py scales by sqrt(252)
- **Fix** Done: `backtesting/metrics.py` scales by `sqrt(252)`. The old form understated by 34x on hourly bars, and Calmar inherited it.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F119`
- **Skills** `risk-metrics-calculation`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F120 · Sortino's denominator was the std of losing observations

- **Priority** P1 · **Area** Quant
- **Measured now** calculate_sortino_ratio uses downside_deviation about the target
- **Fix** Done: `calculate_sortino_ratio` uses downside deviation about the target. The old form measured dispersion *among* losses rather than shortfall below target, so its bias flipped sign with the return distribution.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F120`
- **Skills** `risk-metrics-calculation`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F123 · `/walk-forward/run` tested on its own training data

- **Priority** P1 · **Area** Quant
- **Measured now** each fold is measured over its own window, the folds advance through time, and purge_days embargoes training from testing. Before: all five folds measured the same recent period with the test window inside the training window, and the fold dates were labels for a computation that never happened
- **Fix** Done 2026-09-13, and it was worse than this entry said. The endpoint computed five fold windows spanning three years and then discarded them: `_run_real_backtest(strategy, symbol, days, capital)` takes a *count of days* and always ends at `datetime.now(UTC)`. So all five folds measured the same recent period — train the last 153 days, test the last 66 — **with the test window contained entirely inside the training window**, which is total leakage rather than a missing purge gap, while the 2023-2026 fold dates reached the response as labels for a computation that never happened. `avg_test_sharpe` was the last 66 days' Sharpe averaged with itself. Each fold now runs over its own window through `_run_backtest_window`, the folds advance, and a `purge_days` embargo (default 5) separates training from testing. `WalkForwardEngine` is deliberately still not called: it is a parameter-grid optimiser and this endpoint validates one parameterisation, so using it would mean inventing a grid the caller did not ask for. Its purge semantics were the part worth borrowing.
- **Write this test first** Carried by tests/unit/test_walk_forward_actually_walks_forward.py — distinct periods per fold, no train/test overlap, an embargo of the requested width, reported dates equal to measured dates, and folds that advance. Two of them initially passed against the defect because they compared datetimes and the broken code called now() once per backtest; they compare dates now.
- **Verify** `python scripts/correction_register.py --id F123`
- **Skills** `backtesting-frameworks`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F125 · The regime EMA weighted the oldest bar most

- **Priority** P1 · **Area** Quant
- **Measured now** _ema recurses forward over the series, so the newest bar carries alpha
- **Fix** Done: `_ema` recurses forward, so alpha lands on the newest bar. The `reversed()` that remains in `ml/regime.py` is `_calculate_duration` counting backwards through state history, which is correct.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F125`
- **Skills** `risk-metrics-calculation`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F137 · `amount_crypto` was a `Float` and could not hold 18-decimal tokens

- **Priority** P1 · **Area** Money
- **Measured now** database/models.py:1807: amount_crypto = Column(Numeric(28, 8), nullable=False)
- **Fix** Done: the column is `Numeric(28, 8)`.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F137`
- **Skills** `hopefx-money-precision`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F143 · "Close all" on the filtered positions table hit the account-wide endpoint

- **Priority** P1 · **Area** Frontend
- **Measured now** the filtered table closes each reviewed position by id with the feed-live check re-run before every request; the account-wide endpoint is not reachable from it, and nothing clears the list on the UI's own say-so
- **Fix** Done: the filtered table closes each reviewed position BY ID (`tradingApi.closePosition(pos.id)` inside the reviewed loop) — filters and a review are a finite ID set, not permission to liquidate unseen or newly arranged positions. Two guards bookend every request: the reviewed list is compared to the current book before the first close (`positionBatchUnchanged(reviewed, current.positions)`) and re-compared before each subsequent one (`positionBatchUnchanged([pos], beforeSend.positions)`), so a book that changed mid-review stops the loop instead of racing it. The table is never emptied optimistically — `setClosingAll(false)` in the `finally`, and only measured closes remove a row. The comparison helper lives in `frontend/src/lib/positions.ts` where both callers import it.
- **Write this test first** Four injections, each asserted to flip the probe to OPEN: swap the per-ID close for the account-wide endpoint; delete either guard; empty the table after a close. Absent sources are UNVERIFIED, not FIXED.
- **Verify** `python scripts/correction_register.py --id F143`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** tests/unit/test_filtered_position_close_probe.py — the merge-#392 lane pinned this probe with four scope regressions and never wrote the probe itself; this is that probe, so the pin measures something

#### F144 · Login is user-enumerable by timing

- **Priority** P1 · **Area** Security
- **Measured now** the unknown-user branch verifies the supplied password against a fixed dummy hash before refusing. Measured: 309 ms vs 1.2 ms (257x) before, 313 ms vs 309 ms (1.01x) after
- **Fix** Done 2026-09-13. `login` returned as soon as the SELECT missed, so a registered address paid bcrypt at cost 12 and an unregistered one paid a failed lookup. Both branches already returned the same message, so the response gave nothing away and the clock gave away the customer list — no credentials needed, and no lockout counter to trip, because an address that does not exist has nothing to increment. Re-measured rather than trusting the audit's 268.74 ms: **309.04 ms against 1.20 ms, a 257x gap**; after the fix 312.98 ms against 309.12 ms, **1.01x**. The unknown-user branch now verifies the supplied password against a fixed dummy hash, computed on first use so no process pays ~300 ms merely to import the module.
- **Write this test first** Carried by tests/unit/test_login_does_not_enumerate_users.py: a deterministic one asserting verification actually runs for an unknown email (the mechanism, so it says the same thing on a loaded runner), a loose statistical one on the outcome, identical refusal messages, and a positive control that a correct password still authenticates — without which every other assertion is satisfied by a login that refuses everyone.
- **Verify** `python scripts/correction_register.py --id F144`
- **Skills** `threat-modelling`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### F147 · Order flow answered as though it had measured, and had two analyzers

- **Priority** P1 · **Area** Dead controls
- **Measured now** the endpoints refuse a symbol with no ingested ticks, /stats reports `ingesting`, the dashboard derives no bias from nothing, and init_order_flow returns the analyzer the router serves. No tick source is subscribed, and that is the recorded decision in ADR 0023 (accepted 2026-10-28): the capability is absent by decision, not by defect
- **Fix** Done 2026-09-13, on the honesty half — and a second defect underneath it. **(a) Zeros presented as measurements.** `/analysis` and `/profile` already 404ed with no data; `/delta` returned `cumulative_delta: 0`, `/levels` an empty level set and `/footprint` an empty list — each identical to a real, balanced, quiet tape. The dashboard was worse: `get_market_bias` returned `{bias: neutral, strength: weak}`, a defensible trading read synthesised from zero ticks. All now refuse, matching the convention the router had already set for itself, and `/stats` states `ingesting` so an operator can tell a quiet tape from a dead subscription. **(b) Two analyzers, and the feedable one was unreachable.** `init_order_flow` built its own `OrderFlowAnalyzer()` and mounted a duplicate of the same paths with a plain `include_router`, while the registry mounted the module global; FastAPI resolves to the first, so the startup service was shadowed. Measured: two trades into it and `/delta` still answered 0. Anyone wiring a tick feed to the obvious object would have seen nothing change, with no error. It now returns the analyzer that serves. **Subscribing a tick source remains open** — which symbols, what rate, what retention is a product decision, and the endpoints now say `not measured` rather than guessing in the meantime.
- **Write this test first** Carried by tests/unit/test_order_flow_says_when_it_has_no_data.py — refusals per endpoint, positive controls that a fed symbol is served (one of which caught the dashboard tests passing against a wrong route prefix), the delta's real value, the `ingesting` flag, and that the startup service is the served analyzer.
- **Verify** `python scripts/correction_register.py --id F147`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F149 · The GodMode watchlist sparkline was `Math.random()`

- **Priority** P1 · **Area** Frontend
- **Measured now** Math.random() survives only for element ids, never for a plotted value
- **Fix** Done: `Math.random()` survives only for element ids and reconnect jitter, never for a plotted value.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F149`
- **Skills** `ui-ux-pro-max`, `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F150 · 'Copy API key' built the key client-side

- **Priority** P1 · **Area** Frontend
- **Measured now** no client-side API-key construction remains
- **Fix** Done: the client asks the server to mint a key rather than assembling one that could never authenticate.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F150`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F160 · The broker probe reported `ok` from configuration

- **Priority** P1 · **Area** Dead controls
- **Measured now** broker_status calls the connector for account info and positions
- **Fix** Done: `broker_status` calls the connector for account info and positions, so an unreachable venue can no longer read as healthy.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F160`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 1

#### F180/F181/F182/F183 · Two classes named `SecureVault`

- **Priority** P1 · **Area** Security
- **Measured now** one SecureVault, in config/vault.py
- **Fix** Done: `security/encryption.py`'s copy is renamed `CredentialCipher`, so exactly one importable class is called `SecureVault` and it is the live one in `config/vault.py` (Argon2id, crash-safe rotation). Renamed rather than deleted: the module is load-bearing — `hash_password` has 31 production references and `verify_password` 18 — so only the misleading name went. The new name is what it is: it holds no credentials, only a key, a cipher and a salt, which is why `rotate_key` refuses. This entry previously said that `rotate_key()` 'returns True and destroys every credential'. Measured by execution 2026-09-13 it RAISES RuntimeError, pinned by test_rotation_never_returns_true — fixed earlier and never re-measured here, so the register was describing a danger that had already been closed. What remained, and is now closed, was the name collision itself. Still true and unaddressed: a random salt when `HOPEFX_SALT` is unset loses anything this cipher encrypted across a restart — harmless while nothing in production constructs it, and a trap if anything starts.
- **Write this test first** A test asserting exactly one importable `SecureVault`, and that it is the config/vault.py one.
- **Verify** `python scripts/correction_register.py --id F180/F181/F182/F183`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### F198 · `/kyc` returns raw JSON 404 on direct navigation

- **Priority** P1 · **Area** Frontend
- **Measured now** the catch-all reads the route table instead of a hand-maintained prefix list, so a path is the server's when something is registered at it, at it + '/', or strictly below it, and the React router's otherwise, under a floor of /api/ and /ws/. /kyc serves the SPA; /kyc/webhooks/sumsub still reaches its handler. The /mobile collision is resolved by moving the PAGE to /mobile-app: a bare /mobile is a 308 registered ahead of the mobile API mount, which keeps /mobile/api/v2 unchanged for shipped clients; pinned by test_the_mobile_page_moved_and_bare_mobile_redirects
- **Fix** The symptom was fixed first and the SHAPE second. `/kyc` was refused by one string in a hand-maintained tuple of prefixes the catch-all consulted to decide whether a path was the API's or the React router's — a user following a verification email got `{"detail":"No route for GET /kyc"}` on a regulatory gate. Editing that string fixed `/kyc` and left the mechanism, and the mechanism was wrong in BOTH directions, measured: `/replay/<session>` and `/decision/<id>` — declared pages with nothing mounted under them — were 404'd as raw JSON on the listed string alone, while a router at a namespace nobody had added to the list answered `200 text/html` for every path inside it that had no route. The second is the dangerous one here: a JSON client gets HTML and a 200, so a missing endpoint reads as a parse error three layers from the cause. **The list is now gone.** Ownership is derived from `app.routes` at request time: the server's if something is registered at the path, at the path + `/`, or strictly BELOW it; the React router's if nothing is. That last asymmetry is the whole finding — `/kyc/applicants` makes `/kyc/*` the server's without taking `/kyc` from the page. Under it sits ONE stated floor, `/api/` and `/ws/`, because derivation cannot describe a namespace that failed to register and 'the routers did not load' must not present as an HTML 200 on every API path. The walk it reads is not optional: this FastAPI records each `include_router` as an opaque `_IncludedRouter`, and the previous `_claimed_by_a_real_route` check read `.path` straight off `app.routes` — so it answered 'nothing claims /kyc' while six `/kyc/*` routes were registered, and the half-fix was correct by accident. **`/mobile` is a real collision and stays open**: App.tsx declares the page and `core/router_registry.py` mounts the mobile API sub-application at the same path, so serving the SPA there would shadow a live API. Renaming the page or moving the mount to `/api/mobile` is a product choice.
- **Write this test first** tests/unit/test_the_catchall_derives_api_ownership.py — twelve, five red on the pre-fix tree, and it covers both directions because a catch-all that swallows an API path is worse than the bug it fixes: a page sub-path nothing is mounted under serves the app, and a namespace invented inside the test file (so it cannot be in any list) still answers its own route, still 404s JSON for a path it does not have, and is never answered with the SPA shell. Two guard the measurement rather than the result, per hopefx-dead-controls: one asserts the route walk can see inside an included router at all (it would otherwise report 'nothing is registered' and the catch-all would serve HTML everywhere, which is exactly how the previous check was dead), and one holds it against `core.router_registry.iter_api_routes` so the two walks cannot diverge. tests/unit/test_every_spa_route_serves_the_app.py still fetches every path App.tsx declares.
- **Verify** `pytest tests/unit/test_the_catchall_derives_api_ownership.py tests/unit/test_every_spa_route_serves_the_app.py -q`
- **Skills** `ui-ux-pro-max`, `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F206 · `int(amount * 100)` truncates cents against the payee

- **Priority** P1 · **Area** Money
- **Measured now** every amount-to-cents conversion rounds rather than truncates
- **Fix** Truncation toward zero always takes the same side of the rounding, so the loss accumulates in one direction. Closed across four sites, in three passes, which is the point worth keeping: `revenue_split.py` quantizes ROUND_HALF_UP; `monetization/stripe_integration.py`'s charge and refund now use `to_cents`; `payments/payment_gateway.py` quantizes inline rather than importing across the package boundary; and `api/payments.py`'s Stripe deposit was found on 2026-09-13, months after the others, because the probe scanned `monetization/` and `payments/` and never looked in `api/`. A 10.999 deposit was collected as 10.99, and 1.005 lost its cent twice — once to the float's binary error, once to the truncation. The probe now scans `api/*.py` too, and was injection-tested against exactly that site.
- **Write this test first** A test asserting 0.999 becomes 100 cents, not 99 — and watch it fail on the truncating call site.
- **Verify** `python scripts/correction_register.py --id F206`
- **Skills** `hopefx-money-precision`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F214 · The Phase-3 paper-trading gate gated nothing

- **Priority** P1 · **Area** Dead controls
- **Measured now** test_phase_gates_actually_gate.py pins that the store is withheld until the gate is met, and that a gate which raises fails closed
- **Fix** Done: `test_phase_gates_actually_gate.py` pins that the online-learner store is withheld until the gate is met, and that a gate which raises fails closed.
- **Write this test first** n/a
- **Verify** `pytest tests/unit/test_phase_gates_actually_gate.py -q`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 1

#### F215 · `.env.example` enabled the one flag whose code default is False

- **Priority** P1 · **Area** Config
- **Measured now** FEATURE_ONLINE_LEARNING=false, matching the code default
- **Fix** Done: `FEATURE_ONLINE_LEARNING=false`, matching the code default. It had been blending an unvalidated model at 30% weight into live signals on a fresh install.
- **Write this test first** The `.env.example`-matches-code-default test in the Phase C plan.
- **Verify** `python scripts/correction_register.py --id F215`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 1

#### F218 · Model tables that exist only via `create_all()` and have no migration

- **Priority** P1 · **Area** Persistence
- **Measured now** all 79 ORM tables across 3 models module(s) are created by a migration; pinned by tests/unit/test_schema_migration_check.py
- **Fix** `create_all()` never ALTERs, so a table with no migration drifts silently between a fresh install and an upgraded one. **The count was wrong, and that is the finding.** It read '36 of 44 tables have no migration'; measured with names resolved rather than matched as text it is 0 of 47. The probe searched the migration corpus for a string literal beside `create_table(`, and this repository does not write that: 35 tables are created through a local `_tbl()` idempotency wrapper, four via `op.create_table(_TABLE, ...)` against a module-level constant, and three live in `database/user_models.py`, which the probe never read — so a genuine gap THERE would have been missed entirely. 32 false positives is worse than no probe: a real missing migration is invisible in that noise, and the figure was quoted as a P1 in three documents. The CI check F218 asked for now exists as `scripts/schema_migration_check.py --check`, wired into pre-commit and registered in GATE_EVIDENCE.toml.
- **Write this test first** tests/unit/test_schema_migration_check.py, deliberately in two halves. It can fail: a table added to EITHER models module with no migration is refused, removing a migration is refused, and a scan finding no tables or no migrations fails closed rather than certifying a tree it never read. It does not cry wolf: all three real declaration styles — plain literal, `_tbl()` wrapper, module-level constant — are exercised against a throwaway tree and must be recognised, because two of the three are exactly what produced the 32 false positives.
- **Verify** `python scripts/correction_register.py --id F218`
- **Skills** `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 4

#### F219 · Push notifications returned True while sending nothing

- **Priority** P1 · **Area** Dead controls
- **Measured now** the disabled/no-token branch returns False
- **Fix** Done: the disabled/no-token branch returns False. With all three Firebase variables blank by default, every push on a fresh deployment used to report success and reach no device.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F219`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 1

#### F220 · Device tokens were lost on every deploy

- **Priority** P1 · **Area** Money
- **Measured now** tokens are held in a shared store keyed per user, the broadcast enumerates it rather than this process's dict, and POST /register-push reports `durable` so a registration that will not survive a restart is not answered with an unqualified `registered: true`. Falls back to process memory when no store is reachable — degraded, and loud about it
- **Fix** Done 2026-09-13. `_device_tokens` was a module-level dict and nothing else, so **every deploy silently unregistered every device** — a correctly configured FCM with real credentials and real tokens simply stopped delivering, with no error, because the server believed the user had no devices. Each worker also held its own set, so registering through one and sending from another found nothing and looked like a flaky client. This is what made the F219 fix incomplete: the send became honest and still had nobody to reach. Tokens now live in a shared store (Redis, the same resolved-once pattern as `core/idempotency.py`; a table would need a migration and F218 says 36 of 44 have none), with process memory as a loud fallback. `register_device` returns whether the registration is DURABLE rather than an unconditional True, and `POST /register-push` passes that through as `durable` — it answered `registered: true` for registrations it knew would not outlive the process. **`broadcast_signal` mattered as much as the lookup**: it enumerated `_device_tokens.keys()` under the docstring "all registered users", so after a deploy it reached nobody and returned `notified: 0` as a success. Persisting per-user lookup alone would have made the endpoints look right and left the broadcast silently empty. `registered_users()` scans the token keys rather than maintaining a parallel index — a second copy that must be kept in step is this repository's most repeated defect, and a scan cannot disagree with the keys it scans.
- **Write this test first** Carried by tests/unit/test_device_tokens_survive_a_restart.py — survival across a simulated restart, cross-worker visibility of both registration and revocation, no duplicate on a retried register, the durability signal, a failing store degrading rather than dropping the device, and the broadcast reaching users this process never registered. The two cross-worker tests initially passed against the defect because both `workers` shared the module dict; they clear it now.
- **Verify** `python scripts/correction_register.py --id F220`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F222 · `revenue_split.py` had zero tests

- **Priority** P1 · **Area** Tests
- **Measured now** 2 test file(s): tests/unit/test_revenue_split_money.py, tests/unit/test_revenue_splits_conserve.py
- **Fix** Done: two test modules now cover it.
- **Write this test first** n/a
- **Verify** `pytest tests/unit/test_revenue_split_money.py -q`
- **Skills** `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F237 · The feed quorum defaulted to one source even for live capital

- **Priority** P1 · **Area** Market data
- **Measured now** paper keeps 1, live intent gets 2 with no configuration, an explicit value is honoured and live-with-one warns
- **Fix** Done: the default is derived from live intent — paper keeps 1 so a lone feed is a usable simulator, `FEATURE_LIVE_TRADING=true` gets 2 with no configuration at all. An explicit `MIN_FEED_QUORUM` is always honoured, including 1, because an operator may choose deliberately; the property is only that nobody reaches real capital by omission. An unreadable value falls back to the intent default rather than to 1, and a live configuration with one source logs CRITICAL.
- **Write this test first** Tests for the three defaults (paper, live, explicit), for the unreadable value, and a source guard so the default cannot silently revert to a literal 1.
- **Verify** `python3 scripts/correction_register.py --id F237`
- **Skills** `test-driven-development`
- **Full evidence** Master register §11 (still open) and the external review's P1 execution/market-data item. `data_layer/feeds/gold/manager.py` required `MIN_FEED_QUORUM` independent live sources before publishing a consensus price, documented that "operators handling live capital should raise this to >= 2", and defaulted it to 1. The safe configuration was a manual step nobody was required to take; the dangerous one was what you got by doing nothing, so a single compromised or malfunctioning feed could drive live execution unchecked. A malformed value (`MIN_FEED_QUORUM=two`) also raised out of the integer conversion, which fail-closed the whole update path rather than the quorum alone.

#### F238 · A registry digest matched no artifact, making that version permanently unpromotable

- **Priority** P1 · **Area** ML pipeline
- **Measured now** 9 version(s) checked; digests and artifacts agree
- **Fix** Done: the digest is re-recorded from the committed bytes, with a note saying the declared value could not be reproduced from any artifact and that recording what IS committed is the only defensible choice — inventing a provenance for bytes we do not have would be worse. The version stays `staging` with `evidence: none` and no OOS metrics: a correct checksum is a tamper check, not a measurement, and every promotion gate still refuses it. A test now asserts that every declared digest matches the committed bytes and that every named artifact exists in a fresh clone.
- **Write this test first** Two separate assertions, because the failure modes differ: an ABSENT artifact is a packaging defect (a fresh clone cannot serve it), a MISMATCHED digest is an identity defect (the checksum gate refuses it). Plus a third test that re-recording a checksum has not been mistaken for evidence.
- **Verify** `python3 scripts/correction_register.py --id F238`
- **Skills** `test-driven-development`, `hopefx-invariants`
- **Full evidence** Found while checking whether a FRESH CLONE can serve what the registry names (release qualification). `stacking_ensemble_v1` declared sha256 dc33b5a14a32… while the committed `ml/saved_models/stacking_ensemble.pkl` hashes 4e57e5b9e416… . The digest is not decoration: `ModelRegistry.promote()` refuses with "model artifact checksum has changed" when the file does not match, so the version could never be promoted again — and nothing noticed, because the refusal reads as a tamper warning rather than as a bookkeeping error. Every other version in the registry matched.

#### F239 · The inference engine's abstention path is the only path a real caller reaches

- **Priority** P1 · **Area** ML pipeline
- **Measured now** no probability is invented, a failed serving check returns None with a reason, and a swapped argument order is reported as one
- **Fix** Done: the argument order is validated and reported as the mistake it is, and four tests pin the abstention contract — no fabricated probability, a stated reason, no claim of active serving, and the argument-order error naming the argument order.
- **Write this test first** Assert that a probability is `None` rather than any float. A test asserting only `<= 1.0` would pass for 0.5, which is the failure the whole register exists to prevent.
- **Verify** `python3 scripts/correction_register.py --id F239`
- **Skills** `test-driven-development`
- **Full evidence** `ml/inference_engine.py` had never been exercised in this work. Measured directly: with the committed registry, `predict()` returns `probability: None`, `direction: neutral`, `model_version: ineligible`, `fallback: True` — which is exactly the verdict's claim 1 (no model can serve the frozen dataset). The abstention path is therefore the ONLY path production reaches, and no test pinned it. Separately, `predict(ohlcv, symbol)` called in the other order raised `ValueError: The truth value of a DataFrame is ambiguous` from pandas, which names the wrong problem: a plausible caller mistake read as a library fault.

#### F241 · Reconciliation defaulted a missing equity figure to 0.0 and compared against it

- **Priority** P1 · **Area** Financial integrity
- **Measured now** the fallback terminates at None, an unmeasurable risk manager is reported, and the cycle is skipped rather than compared against zero
- **Fix** Done: the chain terminates at `None`, an unmeasurable risk manager raises ReconciliationError and the cycle is skipped with the reason recorded. mypy is now clean on this file (it also surfaced the untyped-None assignment the fix removes).
- **Write this test first** Reconciliation tests that assert a risk manager with no figures produces no verdict rather than a `matched` one.
- **Verify** `python3 scripts/correction_register.py --id F241`
- **Skills** `hopefx-invariants`, `hopefx-money-precision`
- **Full evidence** Found by running mypy over `finance/reconciliation.py` for the first time — the typing tool had never been installed here, so this had only ever been read. The fallback chain for `internal_equity` walked `account_equity` -> `current_equity` -> `current_balance` and terminated at a literal `0.0`. A risk manager exposing NONE of the three therefore produced an equity of zero, which reconciles against a near-zero broker balance as a clean MATCH — a green result computed from a figure nobody measured — and against a funded account as a large, spurious discrepancy.

#### F242 · The lock file promised `pip install -r requirements.lock` on a Python it cannot install on

- **Priority** P1 · **Area** Build and supply chain
- **Measured now** the usage line names 3.12, the seven 3.12-only pins are enumerated, and the regeneration workflow emits the caveat instead of the bare claim
- **Fix** Done: the usage line names Python 3.12 and the seven pins are enumerated with the observed failure text, so nobody follows the documented command into a dead end. The regeneration workflow emits that caveat, so a fresh `pip-compile` cannot silently restore the bare claim. Seven tests cover the premise, the claim, the recorded pin set, the container image, and the 3.11 CI control.
- **Write this test first** Tests pinning that the usage line carries the interpreter, that the enumerated pins still match the file, that the CI lock does NOT pin them, and that the Dockerfile is >=3.12. Mutation-verified six ways: reverting the header, changing a pinned version, dropping a name from the caveat, downgrading the image, moving the pyproject floor, and aligning the CI lock each fail the corresponding test.
- **Verify** `python3 scripts/correction_register.py --id F242`
- **Skills** `verification-before-completion`, `hopefx-fix-bridge`
- **Full evidence** Found by trying to audit the pins. `pip-audit -r requirements.lock` failed with `Failed to install packages`, so the lock-file vulnerability audit produced no JSON at all — the first attempt was read as a tool problem and the real cause is this. The first line of the file's usage block says `pip install -r requirements.lock   # exact reproducible install`, and on Python 3.11.2 that command fails: `ERROR: Could not find a version that satisfies the requirement contourpy==1.4.0`, because contourpy 1.4.0 declares Requires-Python >=3.12. Six more pins agree — deprecated 3.0.1, networkx 3.7, numpy 2.5.4, scipy 1.18.1, shap 0.54.1, xgboost 3.4.1 — so seven of 300 pins cannot install on the interpreter `pyproject.toml` declares: `requires-python = '>=3.11,<3.13'`. The cause is upstream of the pins: `.github/workflows/lockfile.yml` regenerates the lock on 3.12, and pip-compile resolves to what THAT interpreter can install, so the file silently tracks the generator rather than the declared floor. Production is unaffected — the Dockerfile is python:3.12-slim and CI at 3.11 installs requirements-ci.lock.txt, whose pins (contourpy 1.3.3, numpy 2.4.6, scipy 1.17.1, xgboost 3.2.0) do resolve. The defect is that the file stated a guarantee it does not meet, and no check compared the claim to the pins.

#### F243 · A security floor permitted the vulnerable version it was added to exclude

- **Priority** P1 · **Area** Build and supply chain
- **Measured now** Python >=3.11.5 floors soupsieve at 4.0.1, the lock pins 4.0.1, and the sub-3.11.5 branch that cannot install a fix is marked as the compromise it is
- **Fix** Done, with the constraint recorded rather than smoothed over: soupsieve 3.0.2 and later require Python >=3.11.5, and pyproject.toml declares >=3.11. Raising the floor to a bare `>=4.0.1` makes the install FAIL on CPython 3.11.2 — measured, `No matching distribution found for soupsieve>=4.0.1` — which is a broken install rather than a fixed one. The floor is split by interpreter version instead: `>=4.0.1` on Python >=3.11.5, where every current build runs, and the old floor below it with a comment naming the release requirement. The compromise is localised and labelled instead of silent.
- **Write this test first** Tests that the >=3.11.5 floor demands a fixed release, that every floor permitting a vulnerable release is the labelled sub-3.11.5 branch, that the lock pins 4.0.1, and that the sub-3.11.5 branch carries its justification. Mutation-verified four ways: restoring the old single floor, dropping the compromise comment, reverting the lock to 2.10, and re-permitting 2.8.4 on the modern branch each fail.
- **Verify** `python3 scripts/correction_register.py --id F243`
- **Skills** `verification-before-completion`, `hopefx-fix-bridge`
- **Full evidence** Same audit that produced F242. `requirements.txt` floored soupsieve at `>=2.8.4` with the comment "pinned by Snyk to avoid a vulnerability", and `requirements.lock` pins `soupsieve==4.0.1`, which audits clean. The manifest beneath the lock did not agree: a floor is a MINIMUM, and a fresh resolve of `>=2.8.4` takes the newest version it allows, which is 2.10. Measured: `pip install 'soupsieve>=2.8.4'` yields 2.10, and pip-audit reports three advisories on it — CVE-2026-126190 (fixed 4.0.0), CVE-2026-126191 and CVE-2026-126193 (fixed 3.0.2). So the documented development install — `pip install -r requirements.txt`, the "flexible" path the lock header recommends — shipped the vulnerable build while the pinned path shipped a fixed one.

#### F244 · The npm audit gate blocked builds for fixes that were actually downgrades

- **Priority** P1 · **Area** Build and supply chain
- **Measured now** the gate blocks only forward remediations, reads the lock file for installed versions, and keeps an upgrade-still-blocks control so the rules cannot be satisfied by never blocking
- **Fix** Done: a remediation counts only when it is FORWARD. Three provable rules — an unbounded vulnerable range has no fix by construction; a target below a `>=` range's floor only leaves the range by going under it; a target below the version the lock file reports installed is a downgrade. Plus dependency inheritance: a package high only through an unpatchable parent is unpatchable too. CI now passes `--lock package-lock.json`, because the audit report carries no installed versions. Measured effect: blocking entries fell 19 -> 1 (frontend), 11 -> 0 (dashboard), 61 -> 8 (mobile-app). The remaining blocks are genuine upgrades — `@typescript-eslint/typescript-estree` depends on `minimatch` 10.2.5 where 11.0.1 carries the fix.
- **Write this test first** Tests for each rule and, critically, two controls: a genuine upgrade must still block, and a child of a FIXABLE parent must still block. Without the controls the new rules could be satisfied by never blocking anything. Mutation-verified: disabling each rule individually fails its test.
- **Verify** `python3 scripts/correction_register.py --id F244`
- **Skills** `verification-before-completion`, `hopefx-fix-bridge`
- **Full evidence** Triage of the 144 Dependabot alerts GitHub reports on the default branch. The local audit measured 26 advisories in frontend, 13 in dashboard and 73 in mobile-app (112, none critical), and `gate_dependency_audit_report.py` reported 19, 11 and 61 of them as BLOCKED — "published fix available". They were not. `npm audit` sets `fixAvailable` for any resolve that clears the advisory, including one that clears it by moving a package BACKWARDS: for `vite` 8.3.5 its answer is `vite` 6.2.7, and for `vitest` 4.1.12 it is 3.1.4. Worse, the root advisory `picomatch` (GHSA-fc5q-39xc-vjpf) has an EMPTY first_patched_version — nothing clears it — and every glob tool above it inherits it with `fixAvailable: true`. So the gate demanded that somebody apply a downgrade to a version that is still vulnerable. That is not a check; it is an unsatisfiable red.

#### F245 · Every Gate M verdict was computed on a file that fails its own dataset audit

- **Priority** P1 · **Area** ML validity
- **Measured now** ab_baseline refuses an invalid dataset before reading it, Gate M defaults to the frozen artifact, and re-running on it gives lift -0.0079 with the ML arm STILL degenerate
- **Fix** Done: `ab_baseline` audits the dataset before it reads a single bar and REFUSES an invalid one, naming the cleaned artifact; there is no bypass flag, because a switch is how the contaminated number stayed quotable. Gate M now defaults to the frozen file. Re-measured on the clean input: baseline 0.586, ML 0.578, lift -0.0079 (was -0.012), and the ML arm is STILL degenerate at 97.4% up-share with 18 distinct probabilities. Cleaning the data did not rescue the model — the collapse is the calibration defect in RETRAIN-COLLAPSE-ROOT-CAUSE.md, which I deliberately have not fixed, because fixing it would change the fitted object and needs an owner decision.
- **Write this test first** Tests that the audit runs before the load, that no bypass flag exists, that the refusal names the cleaned artifact, that Gate M defaults to it, that the frozen file still passes while the raw one still fails, and that freezing changed no label — open and close are byte-comparable across both files. Mutation-verified four ways.
- **Verify** `python3 scripts/correction_register.py --id F245`
- **Skills** `verification-before-completion`, `test-driven-development`
- **Full evidence** `gate_m_ml_edge.py` defaulted to `data/XAUUSD_40Y.csv` and `ml/ab_baseline.py` validated nothing about its input. That file fails two blocking checks of `scripts/audit_market_dataset.py`: 463 bars (7.01%) with impossible OHLC geometry — 236 with high < max(open, close) and 227 with low > min(open, close) — and 31 weekend bars. An impossible bar does not give a slightly wrong ATR; it makes every range, breakout and volatility feature built on it meaningless, and those features feed the model. So the accuracy, Sharpe and lift on Gate M were measurements of a contaminated input, reported as measurements of a model. `data/frozen/XAUUSD_40Y_frozen.csv` — the same source with weekend bars dropped and the high/low envelope widened to contain open and close, open and close never altered so no label moved — passes every blocking check and was sitting in the repository unread.

#### F248 · Shutting down the secrets vault left every cached credential in memory

- **Priority** P1 · **Area** Security
- **Measured now** SecretsManager.close() overwrites each cached value, clears the cache and drops the provider, so a shutdown manager holds no credentials; a test holds the CachedSecret object across close() because clearing the dict alone leaves the plaintext reachable
- **Fix** Done: `close()` overwrites each cached value with an empty string before dropping the entry (so the string is not merely unreferenced), clears the cache, and drops the provider reference. Verified: after close the cache is empty, `provider_name` is 'none', `get()` returns None, and `health()` reports zero cached.
- **Write this test first** Mutation-verified three ways. Reverting close() to the original fails the test. Replacing the purge with `self._leaked = list(self._cache.values()); self._cache.clear()` — clearing the dict while keeping the objects reachable, which is the realistic form of this bug — SURVIVED the first version of the test, which only inspected `manager._cache`. The test now holds the `CachedSecret` object across `close()` and asserts its value was overwritten. Clearing the cache on every `get()` is caught by a control asserting a repeated read is served from cache.
- **Verify** `python3 scripts/correction_register.py --id F248`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`, `verification-before-completion`
- **Full evidence** Found by sweeping `core/secrets_vault.py`, which had 0% statement coverage and is where the platform's credentials come from. Its `close()` docstring says 'Shut down the secrets manager'; measured 2026-11-14, it did not. After `close()` returned, a manager that had read one secret still held its **plaintext in `_cache`**: 'cached AFTER close: 1 -> ['super-secret-value']'. `get()` returned None afterwards, which is what made the residue invisible rather than absent — the manager behaved as though shut down while the credential stayed resident for the lifetime of the object, and in a service that rebuilds the manager on config reload that is the lifetime of the process. Shutdown that leaves plaintext in memory is the appearance of shutdown.

#### F250 · A failed integrity scan reported a clean system and skipped the window it missed

- **Priority** P1 · **Area** Observability
- **Measured now** a crashing scan returns scan_failed=True with the error, and the proxy advances its watermark only on success, so a broken healer is distinguishable from a quiet one and drift that occurred during an outage is still reported after recovery
- **Fix** Done: a crash returns `scan_failed: True` with the error message and is logged, and the proxy advances the watermark only when the scan actually completed. Verified: after a failed scan the watermark is unset, and a drift event that occurred during the outage is reported by the first successful scan afterwards. The pre-existing test that documented the swallow was rewritten to assert the fix, as its own docstring asked.
- **Write this test first** Mutation-verified twice: advancing the watermark unconditionally fails 3 tests, and reporting the crash as a clean scan fails 4. Controls assert a successful scan still advances the watermark and still does not re-report old drift, and that unknown attributes still pass through the proxy.
- **Verify** `python3 scripts/correction_register.py --id F250`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`, `verification-before-completion`
- **Full evidence** Found by sweeping `core/self_healer.py`, which had 0% statement coverage and is the shim Celery's periodic integrity scan runs through. `_scan_wrapper` caught every exception and returned `{'actions_taken': []}` — the same value a genuinely clean scan returns — while `_SelfHealerProxy.scan` advanced its watermark unconditionally. Measured 2026-11-14: a scan that raised still moved `_last_celery_scan_ts` to now, and an existing test, `test_a_crashing_scan_is_swallowed_and_looks_clean`, asserted exactly that with a docstring calling it 'a real weakness' pinned 'so a future fix has a test to change rather than a silence to discover'. Two consequences, both silent: a broken healer was indistinguishable from a quiet one at every layer above the shim, and drift that occurred while the integrity store was unreachable was filtered out of every later scan as older than the watermark — confirmed by replaying the timeline, where an event present after recovery was still not reported.

#### F256 · 2FA raised a 500 on a broken secret, and the token fallback accepted any string

- **Priority** P1 · **Area** Security
- **Measured now** verify_totp answers False for a secret it cannot decode instead of raising out of login(), and the itsdangerous-absent fallback refuses anything that is not shaped like a token_urlsafe(32) value instead of accepting every string
- **Fix** Done: `verify_totp` catches, logs at warning, and returns False — the same answer a wrong code gets, because a secret that cannot be decoded cannot verify anything — and `login()` now wraps the decrypt step so an unreadable secret is recorded as `totp_secret_unreadable` and refused with a message that does not leak the codec's error. The fallback validates the token against the shape `secrets.token_urlsafe(32)` actually produces (43 URL-safe base64 characters).
- **Write this test first** Mutation-verified three ways: reverting `verify_totp` to the bare call fails 8 tests, removing the fallback shape check fails 9, and loosening the shape to 'any non-empty string' fails 6. Controls assert a correct TOTP code still verifies, a wrong code still fails, and 20 round-trips of mint-then-verify through the fallback all succeed. Verified no regressions: the TOTP, auth-coverage, refresh-claim and blacklist test files give identical results with and without this change, and the broad auth run went from 45 failing to 28 — the change repaired 17 pre-existing TOTP failures caused by these raises.
- **Verify** `python3 scripts/correction_register.py --id F256`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`, `verification-before-completion`
- **Full evidence** Sweeping `auth/service.py` and `auth/router.py` (19–21% coverage), both in code whose job is to refuse. (1) `verify_totp` called `pyotp.TOTP(secret).verify(...)` with no guard, and pyotp RAISES for a secret it cannot decode — measured 2026-11-14: `'   '` and `'!!!!'` raise `Error: Non-base32 digit found`, `''` raises `ValueError: Secrets must be at least 80 bits`. `login()` calls it with no try/except, so a corrupt or truncated `totp_secret` column escaped as a 500 carrying a library message, instead of a refusal; the failure was neither counted against the lockout nor recorded as `invalid_2fa`, so a broken 2FA secret produced an unlogged error rather than a recorded refusal. (2) When `itsdangerous` is not installed, `_verify_signed_token` returned `{'tok': token}` for ANY input — `''`, `'x'`, `'../../etc/passwd'` — and ignored `max_age_seconds` entirely, so an 'expired' token verified. The DB one-time-use hash check downstream still refuses a token that was never issued, so this was a weakened outer layer rather than a bypass; but the module calls the raw token 'cryptographically random' and the fallback provided none of that.

#### F257 · The dataset freezer would launder a mostly-synthetic file into a clean-looking artifact

- **Priority** P1 · **Area** Data integrity
- **Measured now** clean() refuses a source whose flat-bar share exceeds MAX_FLAT_FRACTION (25%, between the accepted file's measured 12.4% and the excluded one's 51.5%), so a mostly-synthetic file cannot be laundered into a frozen artifact that looks clean
- **Fix** Done: `clean()` refuses a source whose fraction of entirely-flat bars exceeds `MAX_FLAT_FRACTION` (25%). The threshold is set from measurement rather than taste — the accepted source measures 12.4% flat and the excluded one 51.5%, so the line sits well clear of both — and the refusal names the file, the measured share, the limit and why cleaning cannot help. It exits 1 and writes no CSV and no manifest. The raw 50Y file is left untouched: DATASET-FAILS-ITS-OWN-AUDIT requires the raw sources not be repaired in place, and this change does not modify them.
- **Write this test first** Mutation-verified four ways: removing the refusal fails 7 tests, raising the limit to 0.99 fails 7, lowering it to 0.10 — which would reject the accepted file — fails 6, and dropping the measured share from the message fails 1. Controls assert a source at 12.4% flat still freezes, that `--check` on the committed 40Y artifact still reproduces `c102c2e1` byte-identically, and that a refused source writes nothing to disk and leaves `data/frozen/` unchanged.
- **Verify** `python3 scripts/correction_register.py --id F257`
- **Skills** `hopefx-money-precision`, `hopefx-invariants`, `hopefx-dead-controls`
- **Full evidence** Working the dataset item. `scripts/freeze_market_dataset.py` repairs geometry and calendar defects on ANY input with no word about that input's quality. Measured 2026-11-18 on `data/XAUUSD_50Y.csv`: 7,821 of its 15,197 bars (51.5%) are entirely flat (open == high == low == close), and 48 of its 700 months have a single distinct close across every bar. Freezing that produces a file with a digest, a manifest and ZERO impossible bars — exactly what a genuinely clean dataset looks like. The laundering is the problem rather than the cleaning: the artifact would be indistinguishable from a real one, so later work could not tell them apart. Three separate docstrings state that this file is excluded from automatic selection; the tooling enforced none of them.

#### F260 · The forward campaign could never read a bar, and blamed the operator's subscription

- **Priority** P1 · **Area** Data
- **Measured now** scripts/run_forward_paper_campaign.py reads ticks through the real API (await start(), then get_latest_tick) instead of a price accessor that has never existed on GoldFeedManager, raises FeedUnavailable when a configured source fails instead of returning None, and names the feed key to set when none is configured
- **Fix** Done: the campaign awaits `manager.start()`, polls `get_latest_tick()` for a bounded window, and stops the manager afterwards. It now distinguishes the two states that were conflated: with no feed key configured it returns None and prints the variable names to set (`GOLDAPI_IO_KEY`, `METALS_DEV_KEY`, `METALPRICEAPI_KEY`, `METALS_API_KEY`, `COMMODITY_PRICE_API_KEY`); with a key configured but a failing source it raises `FeedUnavailable` and the log says 'FEED ERROR' and states that this is not the same as having no subscription. Ticks marked synthetic, and non-positive prices, are refused rather than recorded as observations.
- **Write this test first** Ten tests, mutation-verified in four directions: reinstating the missing-method call fails 4, removing the configured/unconfigured distinction fails 2, dropping the synthetic guard fails 1, and not awaiting start() fails 1. Measured live in this sandbox: no key -> None plus the variable names; a dummy key -> 'FEED ERROR ... a gold feed key is set (GOLDAPI_IO_KEY) but no tick arrived'. Egress here blocks the feed hosts at TLS (TCP connects, handshake fails), so a real bar still cannot be collected here — but the failure now names its true cause.
- **Verify** `python3 scripts/correction_register.py --id F260`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** `scripts/run_forward_paper_campaign.py` called `manager.get_current_price()` on `GoldFeedManager`. That method has never existed: the class exposes `start()`, `get_latest_tick()`, `get_source_tick()`, `health()`, `active_sources` and `stop()`. The call raised AttributeError, a bare `except Exception: return None` swallowed it, and the campaign printed 'no live feed answered' — the exact sentence it prints when no source is configured at all. Compounding it, `start()` is a coroutine that was never awaited, so even the correct accessor would have returned nothing: the poll loops that produce ticks had never been launched. The campaign was therefore incapable of recording a forward bar with a valid key, and reported a reason pointing at a data subscription the operator may already own. Found while starting the campaign at the owner's instruction.

#### F262 · The campaign saved state once, at the end — which for a 600-trade target is years

- **Priority** P1 · **Area** Data
- **Measured now** scripts/run_forward_paper_campaign.py writes state atomically and durably (fsync + os.replace) after every tick, runs continuously under --forever, honours SIGTERM within 2s, and resumes without restarting its clock; deployment/hopefx-forward-paper.service supervises it with Restart=always
- **Fix** Done: `save_state` writes to a temp file in the same directory, fsyncs, `os.replace`s into place and fsyncs the directory, so the file is never observed truncated and a failed serialisation leaves the previous state byte-identical. `--forever` runs until stopped and state is saved after EVERY tick. SIGTERM/SIGINT set a flag that the loop checks, and sleeps are sliced to 2s so a stop is honoured promptly. `deployment/hopefx-forward-paper.service` supervises it with Restart=always, KillSignal=SIGTERM and TimeoutStopSec=30.
- **Write this test first** Eleven tests, mutation-verified four ways: reverting to `write_text` fails 1, moving the save outside the loop fails 2, restarting the clock on load fails 1, and passing a flag the script does not define fails 1. Measured end to end: `--forever --interval-seconds 2` ran, wrote state during the run, produced 3 ticks, exited within 30s of SIGTERM, and a reload preserved bars_observed, the trade list and started_at while still refusing a previously-seen bar.
- **Verify** `python3 scripts/correction_register.py --id F262`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** Once F260 and F261 made it possible for the forward campaign to collect a trade, the collection target became the problem: 600 trades at one position per 5-bar horizon is roughly 6 a month, so the process must stay up for years. Three defects only a long-running process meets were present. State was written once, after the whole loop finished — and with 600 trades as the exit condition that moment is years away, so any crash, reboot or deploy discarded every observation since the process started. The write was `path.write_text(...)`, which truncates before writing, so a crash or full disk in that window left a ZERO-LENGTH state file: the entire campaign lost, not the last tick. And SIGTERM was unhandled while the interval slept in one call, so a stop request waited up to 15 minutes and then killed the process mid-tick.

#### F268 · The ledger did not name its evidence plane, so paper and venue fills would have been one schema with two meanings

- **Priority** P1 · **Area** Data
- **Measured now** scripts/run_forward_paper_campaign.py records `evidence_plane` (paper_broker or venue_practice) and the reason in every exported ledger, keeps the schema identical across planes, refuses a claimed venue plane that carries no practice-account proof, and refuses a live account presented as practice evidence
- **Fix** Done: every exported ledger carries `evidence_plane` and `evidence_plane_reason`. The schema is unchanged across planes, which a test asserts by comparing key sets. A declared `venue_practice` is REFUSED unless practice-account proof is attached (`account_type='practice'` plus a non-empty `order_ids`), and a LIVE account is refused as practice evidence. An unrecognised plane is refused outright.
- **Write this test first** Twenty-one tests in the file, mutation-verified three ways: trusting a declared venue plane without proof fails 3, dropping the plane from the document fails 2, and accepting a live account as practice proof fails 1. Measured: the default resolves to `paper_broker` with the reason stated, a bogus plane is refused, and a proof-carrying venue ledger exports with an identical key set to the paper one.
- **Verify** `python3 scripts/correction_register.py --id F268`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** Owner decision 2026-11-18 was 'paper now, venue later, same schema'. The schema was in fact identical for both, but it did not RECORD which plane produced the fills. Swapping the campaign from the internal paper broker to a venue practice account would therefore have changed what every previously-exported document meant, with no field to tell them apart: a reader — or `ml.verify_model` — would see the same `realized_paper_trades` kind and the same rows for evidence of quite different strength. The obvious fix, letting the campaign declare its plane, is worse than the gap: a label the exporter can set at will is worth nothing, and the party being judged would be the one setting it.

#### F272 · An unconfirmed fill could never be closed: the discrepancy list could only grow

- **Priority** P1 · **Area** Finance
- **Measured now** an unconfirmed fill can be retired: `recover_fill` appends an attributed `unconfirmed_fill_resolved` line when the replay posts, `read_unconfirmed_fills` drops resolved entries scoped to (account_id, order_ref), and the original failure line stays on the record — resolution adds history rather than deleting it
- **Fix** Done: `resolve_unconfirmed_fill` appends an `unconfirmed_fill_resolved` line — same file, same fsync, attribution required — and the reader drops pending entries whose `(account_id, order_ref)` has a later resolution. `recover_fill` calls it on the `posted` path and returns `trace_resolved`. The original failure line is untouched, so the record shows the failure AND its resolution in order. Order refs are not globally unique, so the key includes the account.
- **Write this test first** Resolution is an appended marker rather than a rewrite of the trace: the file is appended-to under fsync precisely because a torn write must not lose earlier lines, and a read-modify-write would open a window where a concurrent failure's line is dropped. The cost is that the file grows without bound; it is bounded in practice by failed postings, which should be rare, and compaction is not worth the risk to the record.
- **Verify** `python3 scripts/correction_register.py --id F272`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** F270 gave a failed ledger posting a durable trace, so the failure became visible. But the trace was APPEND-ONLY and `find_unresolved_fills` reported every line in it: once a fill failed to post it stayed 'unresolved' forever, including after `recover_fill` posted it successfully. An operator would close the item, re-run the scan, and see it again. A list that cannot shrink is not a reconciliation — it is a log. The practical outcome is the same as not recording it at all: people stop reading it, and the one genuinely stuck fill is invisible among the ones already handled.

#### F274 · One trader was split across three books, and every one of them balanced

- **Priority** P1 · **Area** Finance
- **Measured now** `LedgerService.create_transaction` — the chokepoint every posting passes through — resolves the account identity to the canonical `Account.account_id` before writing, so the same trader's fills under a pk, a user_id or a broker string land in ONE book; an ambiguous user_id is not guessed at, and an unresolvable one still posts under a clearly-named warning book rather than being stranded
- **Fix** Done: `create_transaction` resolves the identity against the session it is about to write with, posts under the canonical `Account.account_id`, and logs a NON-CANONICAL warning naming the account and the reason when it cannot resolve. Measured after: distinct ledger books ['ACCT-A'], per-book net {'ACCT-A': '12000'}. An ambiguous user_id (two accounts) still resolves to nothing rather than guessing. 8 tests, 4 mutations caught.
- **Write this test first** An unresolvable account POSTS rather than raising. That is a deliberate choice: an unposted fill is recoverable through reconciliation, whereas refusing here would leave a venue having executed something the books never heard about — and the fail-closed version of this guard would convert a naming problem into lost money. The warning makes the bad book findable, which is the honest failure. Resolution also never blocks the posting: an exception in the resolver is caught and logged.
- **Verify** `python3 scripts/correction_register.py --id F274`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** `finance/account_identity.py` exists because three call sites named one account three ways, and `fill_posting` calls its resolver. Nothing else had to — and `LedgerService.create_transaction`, the chokepoint every posting passes through, wrote whatever string it was handed straight into the ledger. Measured on a migrated database with one seeded account (account_id='ACCT-A', pk=1, user_id='user-77'), posting the same fill under each spelling: distinct ledger books ['1', 'ACCT-A', 'user-77'], per-book net {'1': 4000, 'ACCT-A': 4000, 'user-77': 4000}. One 10,000 balance, three books of 4,000. EVERY ONE BALANCES, so no reconciliation over any single book can see the split: `find_unresolved_fills('ACCT-A')` reports clean while two thirds of the activity sits in books it never reads. An error gets fixed; a balanced wrong answer does not.

#### F275 · A retried order executed twice, and nothing anywhere said so

- **Priority** P1 · **Area** Execution
- **Measured now** `PaperTradingBroker.place_order` honours `client_order_id`: a repeat returns the existing order instead of executing a second fill, the id lives in the order's `metadata`, and BOTH persistence paths (per-order save and the account snapshot that `invoke_consistent` actually uses) carry it so a retry after a restart still deduplicates; orders with no id are not treated as duplicates of each other
- **Fix** Done: the id is stored in the order's `metadata` and looked up before any fill is attempted, so a repeat returns the existing order and logs a warning rather than executing. The id round-trips through BOTH persistence paths — `save_order` and `_snapshot_payload` — because `invoke_consistent` suspends `save_order` and publishes the snapshot instead, and the restore rebuilds every order from it. Orders with no client id still fill every time: absence is not a duplicate. 7 tests, 4 mutations caught.
- **Write this test first** The id lives on the order rather than in a side index keyed by client id. A side index was tried first and failed for the reason this finding exists: `_restore_state_from_redis` clears and rebuilds `self.orders`, so an index built at submission time is empty exactly when a retry arrives after a crash. Persisting a parallel map is a second thing to keep in sync; the order's own metadata is one.
- **Verify** `python3 scripts/correction_register.py --id F275`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** `client_order_id` reached `PaperTradingBroker.place_order` through `**kwargs`, was never read, and was discarded. A caller retrying after a timeout — the ordinary behaviour of a network layer, and the reason every real venue accepts a client order id — got a second fill for one intent. Measured across four submissions in one process: first FILLED, second (same client id) FILLED, third (new id) FILLED, fourth (no id) FILLED, and the position simply grew. Nothing raised. For a simulator that exists to decide whether a strategy's results are real, this is not a nuisance: a strategy retried by a flaky network reports double the position, double the P&L, and a Sharpe computed over a trade count that never happened.

#### F278 · There were no minute candles, and the candles on screen could not move

- **Priority** P1 · **Area** Market data
- **Measured now** live ticks are aggregated into 1m/3m/5m/15m/30m/1h/4h/1d bars by the existing `OHLCVBuilder` — which was complete and imported by nothing — attached at startup and read by `/api/trading/ohlcv` ahead of the frozen export for intraday timeframes only; `/api/data-layer/tick-bars` reports how long accumulation has been running so an empty pane can say 'not yet' rather than looking broken
- **Fix** Done: `data_layer/tick_bars.py` subscribes to the orchestrator's tick fanout, feeds the existing builder, canonicalises symbol spellings, and serves closed bars. Attached at startup so bars accumulate from boot. `/api/trading/ohlcv` reads tick bars for 1m/3m/5m/15m/30m only, ahead of the frozen export. `/api/data-layer/tick-bars` reports `accumulating_for_seconds` so the UI can say 'not yet'. 16 tests, 6 mutations caught.
- **Write this test first** It does NOT create minute history. Bars accumulate from process start; there is nothing to backfill from, and the module says so rather than synthesising candles to fill the pane. A fabricated candle is a fabricated price observation. Coarse timeframes keep using the bundled export: a two-minute-old '1d' bar must not displace twenty years of dailies, and the endpoint is gated to intraday only for that reason. Getting real intraday HISTORY still requires an intraday provider (Dukascopy or OANDA) — that is a subscription decision, not a code change.
- **Verify** `python3 scripts/correction_register.py --id F278`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** Three distinct causes. (1) NO INTRADAY SOURCE: the 48 approved exports are H1 and coarser; GoldAPI serves 1d/1w/1M only and its own module says 'There is no intraday history endpoint on any GoldAPI tier'; `data/XAU_USD_M.csv` looks like minutes and is MONTHLY (212 rows from 2006). (2) THE CHART COULD NOT MOVE: `/api/trading/ohlcv` resolves price engine -> bundled CSVs -> yfinance, gold is absent from `_yf_ticker_map` by design (no spot gold on Yahoo; GC=F is futures with a real basis), and the CSVs are frozen files — so a 60-second refetch returned the same last bar. (3) THE BUILDER WAS ORPHANED: `data_layer.aggregator.OHLCVBuilder` aggregates ticks into 1s..1d with VWAP and was imported by no module outside its own `__init__`; verified working directly (five ticks plus one past the boundary -> `1m O=2000 H=2004 L=2000 C=2004 V=5`).

#### F80 · The nuclear wordmap matched by bare substring

- **Priority** P1 · **Area** Quant
- **Measured now** news/nuclear_wordmap_scorer.py matches on word boundaries
- **Fix** Done: the scorer compiles `\b...\b` patterns from escaped terms, so a headline containing 'coupon' no longer scores 'coup' and trips hedge mode.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F80`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F96 · `deploy.yml` fires on every push to `main` with no CI gate

- **Priority** P1 · **Area** CI
- **Measured now** deploy triggers on the CI workflow completing and runs only when its conclusion is success; workflow_dispatch is allowed through explicitly
- **Fix** Done 2026-09-13. `deploy.yml` had no `needs:` and no `workflow_run:`, so the only thing between a push to main and `docker compose up` on the production VPS was the push. It now triggers on the CI workflow completing on main and runs only when the conclusion is `success` — the conclusion check matters as much as the trigger, because `workflow_run` fires on failure and cancellation too, and a trigger without it reads as a gate while shipping red builds. `workflow_dispatch` is allowed through explicitly so a manual deploy still works. Two consequences, both stated in the workflow: `workflow_run` does not support `paths-ignore`, so the docs-only skip is gone and a documentation push that passes CI now redeploys (idempotent, costs runner time); and deployment is now coupled to CI actually running, which while F95 holds means no deploy — but deploy.yml is not running today either, so nothing regresses and both return together when billing is restored.
- **Write this test first** tests/unit/test_deploy_workflow_is_gated_and_pinned.py asserts the gate exists and that it requires success rather than mere completion.
- **Verify** `pytest tests/unit/test_deploy_workflow_is_gated_and_pinned.py -q`
- **Skills** `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 0

#### F97 · The only action holding `VPS_SSH_KEY` is float-pinned

- **Priority** P1 · **Area** CI
- **Measured now** every secret-holding action is pinned to a commit SHA
- **Fix** `appleboy/ssh-action@v1.2.5` was a tag, and a tag is mutable: whoever controls it controls a step that receives the private deploy key for the production VPS. It was the only `uses:` in the repository that both takes a secret and floats. **Closed 2026-09-14.** An earlier session recorded it as a ratchet rather than guessing, because the GitHub API is scoped to this repository and a guessed SHA breaks every deploy — the right call. The lookup that does work is `git ls-remote`, which the API being blocked had masked. Resolved to `0ff4204d59e8e51228ff73bce53f80d53301dee2`, and verified twice before pinning: `git ls-remote --tags` returns ONE ref for v1.2.5 with no `^{}` peel, so the tag is lightweight and that IS the commit rather than a tag object; the object was then fetched and confirmed to be a commit carrying `action.yml`. `_UNPINNED_SECRET_ACTIONS` is now empty, which cost the ratchet its teeth — with nothing exempted, "no offenders" is the whole verdict — so the scan now refuses to report clean when it matched nothing, and a positive control asserts the detector still calls a tagged secret-holding step an offender. Injection-tested end to end.
- **Write this test first** tests/unit/test_deploy_workflow_is_gated_and_pinned.py — the ratchet, proven by injecting a second secret-holding action on a tag and watching it refuse.
- **Verify** `pytest tests/unit/test_deploy_workflow_is_gated_and_pinned.py -q`
- **Skills** `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 0

#### F99 · The placeholder-secret test skipped the case it exists for

- **Priority** P1 · **Area** Security
- **Measured now** covers ['DB_ENCRYPTION_KEY', 'POSTGRES_PASSWORD']
- **Fix** Done: `DB_ENCRYPTION_KEY` and `POSTGRES_PASSWORD` are both covered.
- **Write this test first** n/a
- **Verify** `pytest tests/unit/test_placeholder_secrets_are_rejected.py -q`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### FIELD-NO-LABEL · Every settings field showed a label and had no accessible name

- **Priority** P1 · **Area** Frontend
- **Measured now** the settings Field label encloses its control, so every call site is named without an id; RiskCalculator's Label is a real <label> carrying htmlFor
- **Fix** `frontend/src/pages/settings/ui.tsx`'s `Field` rendered `<label>Protected Paths</label>` and then the control as a SIBLING, with no `for` and no id. It is used in ~60 places, so across every settings page a label was on screen and the control had no name; clicking the label did nothing. `RiskCalculator`'s `Label` was worse — a styled `<div>`, no association possible at all — on the page where a mistyped number becomes a position size. Fixed by making the settings label WRAP its control, which needs no ids and corrects all ~60 call sites without touching one of them, and by making RiskCalculator's Label a real `<label>` with `htmlFor` (plus `display:block`, since `<label>` is inline and the `<div>` it replaces was not). Part of 82 -> 18 on the jsx-a11y rule, with 29 files leaving a11y-debt.json.
- **Write this test first** frontend/a11y-debt.json is the ratchet and `src/test/a11y_debt_is_accurate.test.ts` fails on an entry that no longer describes anything — it caught 29 stale entries the moment these were fixed. Verified at runtime too: Chromium's accessibility tree reports 0 controls without an accessible name across all 93 routes, and that probe was itself injection-tested before being believed.
- **Verify** `python scripts/correction_register.py --id FIELD-NO-LABEL`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** This session, 2026-09-14 — measured with eslint-plugin-jsx-a11y and Chromium's AX tree

#### FIX-STORE · FIX session continuity on an ephemeral sequence store

- **Priority** P1 · **Area** Brokers
- **Measured now** start() refuses reset_on_logon=False on a $TMPDIR store
- **Fix** Done: `IBKRFIXBridge.start()` refuses `reset_on_logon=False` when `store_path` resolves under `tempfile.gettempdir()`.
- **Write this test first** tests/unit/test_ibkr_fix_bridge.py::TestStart::test_start_refuses_session_continuity_on_an_ephemeral_store
- **Verify** `pytest tests/unit/test_ibkr_fix_bridge.py -q`
- **Skills** `hopefx-fix-bridge`, `hopefx-dead-controls`
- **Full evidence** This session, 2026-09-13 — commit 08df737a

#### FRONTEND-DRAWS-AN-UNAVAILABLE-VALUE-AS-ZERO · A page renders `?? 0` where the API now returns 503 with a reason

- **Priority** P1 · **Area** UI
- **Measured now** frontend/src/pages/Affiliate.tsx no longer coerces a missing value to 0; frontend/src/test/affiliate_balance_is_never_a_fabricated_zero.test.tsx pins the four shapes (unavailable renders as not available, a real 0 still renders as $0.00, and the withdraw guard tells the two apart) — run it with `cd frontend && npx vitest run`, which needs `npm ci`: this verdict is a source check precisely because the node tier cannot be assumed to have its dependencies installed
- **Fix** `frontend/src/pages/Affiliate.tsx` falls back to `0` for `pending_commissions`, so an outage reads as "you have earned nothing". The refusal carries `unavailable_reason` and `measurement_status` precisely so a client can render "not measured"; the same treatment is due to every `?? 0` beside a route in `docs/assurance/ROUTE_TRUTHFULNESS.md`. This is a presentation defect with a financial consequence, not a styling preference: the number is what a user reconciles against.
- **Write this test first** a component test that renders the page against a 503 and asserts the words "not available", not a zero — and the sibling test that renders a real `0` and asserts the number
- **Verify** `python scripts/correction_register.py --id FRONTEND-DRAWS-AN-UNAVAILABLE-VALUE-AS-ZERO`
- **Skills** `ui-ux-pro-max`, `doc-freshness-review`
- **Full evidence** Found while writing the refusal tests: the server half was fixed, and the client half would have quietly thrown the refusal away

#### FRONTEND-EAGER-PAYLOAD-INFLATED · Route-named chunk groups made the whole superadmin bundle load before first paint, on every page

- **Priority** P1 · **Area** Frontend
- **Measured now** no route-named chunk groups: splitting is left to the lazy() route boundaries, and the eager pre-paint set is the gate's to measure (1,060 kB raw / 314 kB gzipped when this was written, down from 3,187 kB / 808 kB)
- **Fix** `frontend/vite.config.ts` named a chunk per route area (`app-superadmin`, `app-account`, `app-settings`, `app-analytics`, `app-social`, `app-admin`, `app-nuclear`, `app-platform-config`). Rolldown puts shared modules into the chunk that first imports them, so a module the entry needs landed inside a route chunk, and one static import of it made the ENTIRE chunk eager: `index.html` modulepreloaded 11 files — 3,187 kB raw, 808 kB gzipped — before any code ran, including 1,490 kB of superadmin dashboard for someone opening the login page. The routing was already lazy (89 `lazy()` boundaries in `src/App.tsx`), the build succeeded, and total build size barely moved (4.90 → 4.95 MB), which is why nothing else caught it: every existing measure was of the wrong quantity. Removing the eight groups leaves splitting to the dynamic-import boundaries and the eager set drops to 8 files / 1,060 kB raw / 314 kB gzipped; per-route code downloads when the route is opened. The file count rises 102 → 248, absorbed by HTTP/2 and by the content-hash `immutable` policy in `core/page_routes.py` (checked, already correct — as were GZip compression and the asset cache, so those were left alone). The comment here used to read 'Raw size is ~963 kB but gzipped is ~289 kB — well within acceptable range for a trading platform' and raised `chunkSizeWarningLimit` to 1000 to quiet the warning; the size was acceptable, the reach was not.
- **Write this test first** `tests/unit/test_gate_frontend_initial_payload.py` — clean tree passes, one re-added route group fails, a shared-module group is NOT refused (the repair is 'group shared modules'), and a commented-out group is NOT refused. That last case found a bug in the gate before it shipped: the first parser stripped comments with a whole-file `/\*.*?\*/` regex, matched the `/*` inside the config's own note ('Only /api/status/* goes to the backend'), ran to the next `*/` 5.6 kB later, and read an empty config — passing a tree with the defect injected. The parser is line-based now, and the fixture test asserts the injection landed before it believes a failure.
- **Verify** `python scripts/ci/gate_frontend_initial_payload.py`
- **Skills** `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** Deep pass, 2026-11-17 — A/B of `npm run build` with and without the manualChunks route groups

#### GATE-OF-RECORD-TRIGGERED-A-BRANCH-THAT-HAD-NO-COMMITS · `gates-self-hosted.yml` — the workflow its own header calls the gate of record — listed `arena/d4139f7a-hopefx-ai-trading` in `on.push.branches`, so every session branch after it was never gated, while `ci.yml` and `tests.yml` used `arena/**` and did run

- **Priority** P1 · **Area** CI
- **Measured now** 24 workflows scanned, no per-session branch literal; tests/unit/test_ci_workflow_parity.py → ============================== 12 passed ==============================
- **Fix** An allowlist entry naming one session's branch is a trigger with an expiry date, and the expiry is silent: the job does not fail, it is never created. Fixed by using the pattern the sibling workflows already use (`arena/**`, `agent/**`) and by deleting the dead literal in `scale-concurrency.yml` rather than substituting a pattern — that proof is path-scoped on `pull_request`, and widening its push trigger would charge every unrelated session for a concurrency experiment. The rule that keeps it closed is `tests/unit/test_ci_workflow_parity.py::test_no_workflow_hard_codes_a_session_branch`, which parses every tracked workflow's triggers and refuses the shape; it is falsified by putting a literal back (2 of 8 tests fail), which is how both new tests were shown to bite rather than merely pass. What this does NOT fix is the runner itself: jobs still never start (`runner_name` empty, one to three seconds, the billing signature the runbook records), so the gate now fires at GitHub and still finds no machine.
- **Write this test first** Prove the silence before fixing it: list the runs for the pushed SHA and show the gate workflow absent while CI is present — a missing check and a passing check look identical in a dashboard. Then assert over the parsed YAML that no workflow names a session branch and that the gate of record fires wherever CI does.
- **Verify** `.venv/bin/python -m pytest tests/unit/test_ci_workflow_parity.py -q`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** This session, 2026-11-19 - Phase 2: `gh api` shows runs created for `CI` and `Tests` at `9d02cf5` and none at all for `Gates (self-hosted)`, while the runners API answers 403 `Resource not accessible by integration` to this token

#### LEAKAGE-GUARD-CHECKED-NOTHING · The calibration-leakage guard asserted a mechanism the code no longer has

- **Priority** P1 · **Area** ML
- **Measured now** the guard asserts the base model is fitted exactly once and that it observed a fit at all, against _calibrate_prefit as it is actually written
- **Fix** `tests/unit/test_mtf_ensemble_leakage.py` exists because `CalibratedClassifierCV(cv=3)` re-trained the stacking ensemble's base learners on sub-splits of the test fold and produced ~99% walk-forward accuracy that was not there. The guard patched `sklearn.calibration.CalibratedClassifierCV`, collected the `cv=` argument of every construction, and asserted each was `'prefit'`. **`cv='prefit'` was removed in scikit-learn 1.4**, and the code was rewritten to fit an `IsotonicRegression` on the base model's output (`_calibrate_prefit`). Nothing has constructed a `CalibratedClassifierCV` since, so the tracking list was always empty and `for cv_arg in captured_cv_args` ran zero times — the F176 shape, a measurement that cannot fail, on the control protecting the number this model is judged by. The `except Exception: pass` around the call hid the other half: on a machine without xgboost the guard was green having called nothing. Both were found because the test took 131s against a 120s `pytest-timeout` — it was flaky whenever the machine was busy, which is when CI runs, and CI has never run (F95). Rewritten to assert the PROPERTY against the mechanism that is there: the estimator the returned wrapper carries is the same object that was fitted, it was fitted exactly once, and the isotonic layer is handed a 1-D probability vector rather than the feature matrix — which is what makes a re-fit impossible by construction. Clamping `n_estimators` to 5 (it has nothing to do with the assertion) took the file from 131s to 2.4s.
- **Write this test first** Proven by injection, not by reading: `_calibrate_prefit` was deleted from `train_xgboost` so it returned an uncalibrated model, and the OLD file stayed green — twice, at full runtime. The same injection turns the new `test_train_xgboost_does_not_refit_the_base_model` red, and every assertion is preceded by one that the test observed anything at all (`so nothing was checked`), because an empty list satisfies a `for` loop.
- **Verify** `python scripts/correction_register.py --id LEAKAGE-GUARD-CHECKED-NOTHING`
- **Skills** `hopefx-dead-controls`, `test-driven-development`, `verification-before-completion`
- **Full evidence** Proven by injection 2026-09-18, after a 120s timeout drew attention to the test

#### LEDGER-GUARDS-PROVEN-ON-REAL-POSTGRES-NOT-IN-CI · The ledger's idempotency and status guards were provable only against DDL text; the real-server proof now exists and can run on CI's own Postgres service, but it is unverified until a job executes it

- **Priority** P1 · **Area** QA
- **Measured now** both guards are asserted by refusal on a real server, and the file prefers the server CI already runs (a postgres:16 service, reachable through DATABASE_URL) over starting its own, keeping pgserver as the local fallback and an explicit UNPROVEN skip when neither exists
- **Fix** The owner asked that PostgreSQL be tried rather than assumed absent. Tried: `apt-get` exists, `which postgres pg_ctl initdb psql` finds nothing, `/usr/lib/postgresql` does not exist — no server in this sandbox, and none installable without root. `pgserver` from PyPI supplies a portable PostgreSQL 16.2 that starts in about a second (16.2 measured here), which is how the proof was obtained; the file was then rewritten to prefer a better source of a server than itself, after finding that `.github/workflows/ci.yml`'s `test` job already runs `image: postgres:16` and exports `DATABASE_URL` for `tests/integration/test_database_restore_postgres.py`. So `tests/integration/test_ledger_guards_on_real_postgres.py` (4 tests) connects in three tiers — `HOPEFX_TEST_PG_URL`/`DATABASE_URL` if set, a `pgserver` instance if installed, otherwise a skip naming both — and creates a throwaway database rather than writing into the one the URL names, because these tests delete rows and `hopefx` is the database other steps in the same job migrate and query. Then it inserts: a repeated `(account_id, idempotency_key)` is refused with `duplicate key value violates unique constraint "uq_ledger_txn_idempotency"`, a status outside the documented set with `violates check constraint "ck_ledger_txn_status"`, while `pending`/`posted`/`reversed` are accepted so the CHECK cannot pass by rejecting everything. One fixture bug surfaced on the way and is worth keeping: the cross-account case first failed on `ix_ledger_transactions_transaction_id`, the guard it was not probing, which is why every refusal here asserts *which* constraint fired.
- **Write this test first** Measured three ways, not asserted. Against a live server through the configured-URL path: 4 passed in 0.43 s with `HOPEFX_TEST_PG_URL` exported, and `pg_database` afterwards held no `hopefx_lg_%` row, so the scratch database is really dropped. Given a URL that names a server which is not running: 4 skipped, each reading `PostgreSQL not reachable — the ledger guards are UNPROVEN here: connection is bad…`, the wording this repository's restore test uses so a dead service cannot read as a green run. Given neither a URL nor `pgserver`: skipped with the install line. Neither `pgserver` nor `psycopg[binary]` is in `requirements.txt`, and that is now deliberate — CI's proof needs the service it already has, and the bundled server is for a laptop or a sandbox. Adding `pgserver` to the CI install list is an owner call worth about 10 MB per run, and it would make the proof independent of the service container.
- **Verify** `python -m pytest tests/integration/test_ledger_guards_on_real_postgres.py -q -rs`
- **Skills** `hopefx-money-precision`, `verification-before-completion`
- **Full evidence** Blueprint 2026-11-18, Phase 5 — mock tests cannot prove a real PostgreSQL integration

#### LINK-DUP-KEY · A link list rendered what its source did not say

- **Priority** P1 · **Area** Frontend
- **Measured now** all 4 link renderers key on destination AND label, and the call site that failed points at a tab that pill could not previously reach
- **Fix** `/2fa-setup` listed `/settings` twice in one CrossLinkBar, once as "Settings" and once as "API Keys", and the four link renderers keyed on destination alone. What a repeated key does here was MEASURED rather than inferred from React's warning, and the warning misleads: on first mount both links render and nothing is wrong; on the next re-render that reorders the list React DUPLICATES the shared key, so a three-link bar becomes four anchors with a stale pill and the wrong order. It does not drop anything. Nothing throws, and a test that only mounts sees nothing — which is why this survived a suite of 2,809. Two separate defects: the DATA ("API Keys" pointed at /settings, not at its tab, so that pill could never reach the page it names) and the CLASS (CrossLinkBar, RelatedPages, EmptyState and SubPageGrid all keyed on destination, so any caller passing two routes to one page hits it). Both fixed; an AST scan of all 482 source files found only two other arrays with a repeated destination, both already keyed correctly.
- **Write this test first** frontend/src/test/no_link_is_silently_dropped.test.tsx — five, all red on the pre-fix tree. They RE-RENDER with a reorder, because a mount-only assertion passes on the broken tree: the first draft of this test passed against the defect.
- **Verify** `npx vitest run src/test/no_link_is_silently_dropped.test.tsx`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** This session, 2026-09-14 — found by driving all 93 routes in a browser

#### LOAD-AMBIGUITY · A refused model artifact was indistinguishable from one never installed

- **Priority** P1 · **Area** ML
- **Measured now** load_artifact reports absent / refused / unreadable separately, and the registry path reports a refused ACTIVE model at CRITICAL instead of returning the same value as an unconfigured registry
- **Fix** `ml.__init__._try_load` returned `None` for three different things: the file is absent, `_verify_checksum` REFUSED it (a mismatch, or in production a file that arrived unlisted — an integrity event), or it passed integrity and failed to unpickle. One caller could not afford the ambiguity. `_load_from_registry` checks `pkl_file.exists()` ITSELF before loading, so a `None` there can only mean refused or unreadable — never absent — and it returned `(None, "")`, which is exactly what it returns when there is no registry configured at all. `_load_models` is a priority chain (registry-active, then advanced_oos.pkl, then the macro and baseline pairs), so an integrity refusal on the ACTIVE model fell through and loaded a DIFFERENT model, with a warning as the only trace at the decision point. The control fired correctly and the caller carried on — hopefx-dead-controls, second shape. `load_artifact` now returns absent / refused / unreadable with a reason; `_try_load` is a thin wrapper over it so its five call sites are untouched; and the registry path logs a refused active model at CRITICAL, naming that inference is about to continue on a model that was not the one selected. The fall-through POLICY is deliberately unchanged — whether an integrity refusal should halt inference or substitute is the owner's call, and §A8 scopes engineering to making the distinction available. Also corrected while here: the remediation message told operators to re-save models on Python 3.10, which is an interpreter neither CI nor production runs.
- **Write this test first** `tests/unit/test_artifact_load_distinguishes_refusal_from_absence.py` — six of its eight fail on the pre-fix tree. It builds a real manifest, tampers one artifact after recording it, and asserts each outcome separately; the control that passes both ways is `_try_load` still returning None for every failure, because changing that contract would be a refactor rather than this fix.
- **Verify** `python scripts/correction_register.py --id LOAD-AMBIGUITY`
- **Skills** `hopefx-dead-controls`, `test-driven-development`
- **Full evidence** MASTER_OUTSTANDING §A8 — named there as the half engineering may do without a decision

#### ML-LEAK · The smoke retrain leaks committed model artifacts into the working tree

- **Priority** P1 · **Area** ML
- **Measured now** the fixture snapshots every file in ml/saved_models/ instead of a named subset, so a writer added tomorrow is covered the day it lands; and scripts/model_artifact_manifest_gate.py refuses a staged artefact whose recorded checksum did not change with it
- **Fix** Done 2026-09-13, both halves. `ml/train_advanced.py` writes eight artifacts into `ml/saved_models/` and the `_SMOKE_OVERWRITES` restore list named six, so two leaked into the working tree after every suite run and were committed alongside whatever else was in flight. The fixture now snapshots the whole directory — a restore list that must be kept in step with a writer is a list that falls out of step — and `scripts/model_artifact_manifest_gate.py` refuses a staged artefact whose recorded checksum did not change with it, so the class of accident cannot be committed however it leaks in. **This was the root cause of A8** — proven, not surmised: `model_checksums.json` has one commit (`334e50f3`), while `feature_scaler.pkl` and `stacking_ensemble.pkl` have three each, and one of the later two is `05efdbab`, a *mobile authentication* fix that carried `feature_scaler.pkl`, `stacking_ensemble.pkl`, `feature_stats.json` and a new `feature_importances.json` for no reason connected to its subject. Fix the list, then add the gate: a commit that changes an artifact under `ml/saved_models/` without regenerating the manifest should not pass.
- **Write this test first** Carried by test_ml_training_pipeline.py (mutate every artefact train_advanced writes, discovered from its source, and assert all are handed back) and test_model_artifact_manifest_gate.py (seven injections against a real throwaway repository).
- **Verify** `python scripts/correction_register.py --id ML-LEAK`
- **Skills** `hopefx-dead-controls`, `test-driven-development`
- **Full evidence** This session, 2026-09-13 — reproduced by execution

#### MODE-SPLIT · The startup plan that is printed is not the system that is started

- **Priority** P1 · **Area** Runtime
- **Measured now** run.py resolves the mode once (core/run_mode.py) and both the printed plan and the dispatch read it; BROKER_TYPE and OANDA_ENVIRONMENT are published from that one decision
- **Fix** `run.py` derived the engine twice, on different conditions: `_get_pipeline` asked `mode == 'paper' or PAPER_TRADING`, while `_run_trading` asked `PAPER_TRADING or args.broker == 'paper'`. `--mode paper` sets OANDA_PRACTICE, BROKER, DEFAULT_BROKER and INGEST_EXCHANGE — never PAPER_TRADING — and the defaults are `--mode paper --broker oanda`. So plain `python run.py` printed the paper pipeline and started HopeFXEngine, a different subsystem set. Reproduced by execution: displayed-is-paper=True, dispatch-takes-paper=False. It did NOT place real orders — `--mode paper` also sets TRADING_MODE=paper and `_execute_decision` returns before any broker call — and that second, independent control is what bounded it, which is luck rather than design. Two name collisions travelled with it: run.py wrote BROKER while `brokers/factory.py` reads `BROKER_TYPE or BROKER`, so an ambient .env value silently beat the explicit flag; and `--mode paper` forced OANDA_PRACTICE while `brokers/oanda.py` reads OANDA_ENVIRONMENT, which nothing set. `core/run_mode.py` now resolves once — a frozen `ResolvedRunMode` carrying requested mode, effective mode, engine, broker, venue, trading mode, the environment it implies, its reasons and its conflicts — and `run.py` reads it for both the printed plan and the dispatch, publishes every name from that one decision, and exits 2 on a contradiction rather than picking a side. **One regression shipped with the first version and was caught the next day**: it published TRADING_MODE unconditionally, so `--mode api` rewrote a deliberate `TRADING_MODE=live` to paper — exactly what the pre-resolver run.py preserved on purpose, with a comment saying why. Safer-sounding and still wrong: it is the operator's setting and the API is the production serving process. Only the two trading run modes pin it now; api and backtest report it and publish no override, and the probe checks that. M05 travelled with it: CLAUDE.md and AGENTS.md both documented `--mode api | engine | backtest`, and `engine` has never been a mode — `python run.py --mode engine` is an argparse error, so an agent following the two files it is told to read first issued a command that cannot run.
- **Write this test first** `tests/unit/test_run_mode_resolves_once.py` — all 29 fail on the pre-fix tree. They assert the printed plan and the resolved engine agree for every combination that used to diverge, that `_setup_env` publishes BROKER_TYPE and both venue names, that a contradiction exits 2, and that neither T0 document names a mode the parser rejects. The mode list is asserted identical in `core/run_mode.py` and `run.py`, because two copies of one list is how the documented set drifted in the first place.
- **Verify** `python scripts/correction_register.py --id MODE-SPLIT`
- **Skills** `hopefx-dead-controls`, `test-driven-development`, `doc-freshness-review`
- **Full evidence** Found 2026-09-14 from an external source-inspection review (M01/M02/M05), reproduced here

#### MODIFY-GATE-CONSULTED-A-LATCH-THE-RECONCILER-NEVER-TOUCHES · the first version of the modify risk gate read position-state certainty from the account's `_personal_risk_manager`, an instance `core/position_reconciler.py` never latches, so the refusal that was supposed to fire during a broker reconnect could not fire at all

- **Priority** P1 · **Area** Risk
- **Measured now** tests/integration/test_modify_order_risk_gate.py → ============================== 30 passed ==============================
- **Fix** Right rule, wrong instance — the third time this repository has shipped a guard bound to an object nobody writes. The gate now consults both the account's manager and the platform's (`app_state.risk_manager`), and either one answering "unknown" stops the modify, because the two are written by different code for different reasons: the reconciler latches what it was constructed with, and the personal manager is created on first order by the API. Reading only the one the ceiling comes from would have made the guard unfireable in production and green in every test. Both directions are asserted: platform-latched refuses with the personal manager clean, and personal-latched refuses with the platform clean.

The gate itself replaced `RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER`'s proposed fix (wire `register_position()` into the fill path). That would have made the situation worse in a way worth recording: an in-memory append-fed registry is per-process, evaporates on restart and diverges between workers, so a check built on it refuses real exposures and permits invented ones. The route measures the post-modify shape against the broker's own `get_positions()` — the same authority the reconciler installs — plus `can_open_position` for a resize and `check_modify_order` for a moved stop, and refuses with 503/409 where the exposure cannot be identified or priced.
- **Write this test first** Write the two latch directions and the four refusals first, through the route function with a real RiskManager and real `brokers.base.Position` rows, and assert the venue was never spoken to on every refusal — a guard that runs after the broker call is a rollback request, not a guard.
- **Verify** `python scripts/correction_register.py --id MODIFY-GATE-CONSULTED-A-LATCH-THE-RECONCILER-NEVER-TOUCHES`
- **Skills** `systematic-debugging`, `hopefx-invariants`
- **Full evidence** This session, 2026-11-19 - found while writing the gate's own tests: `_risk_authority_for` swaps in a lazily built per-broker manager for isolated accounts, and the swap is invisible to a probe that only asks whether the latch is read

#### PAPER-RUN-HAD-NO-EVIDENCE-WRITER-AND-NO-SEAM-RECORD · the promotion gate's evidence reader existed (`ml/verify_model.py::validate_trade_evidence`, 600 trades, per-trade cost reconciliation, fixed annualisation) with nothing in the repository to produce that document, so a 30-day paper run would have recorded nothing provable and `gate_d_model_accuracy` could only ever be red

- **Priority** P1 · **Area** Data
- **Measured now** tests/unit/test_paper_evidence_ledger.py → ============================== 21 passed ==============================
- **Fix** `scripts/paper_evidence_ledger.py` appends one JSONL row per trade, bound to a `git_sha` and a `model_sha256`, and refuses to invent what it was not told: a row whose venue never answered is recorded with `reconciled: false` and *excluded* from the evidence with the exclusion counted; `net != raw - cost` fails at append time rather than at promotion time six weeks later; rows from another artifact or another commit are refused because that is how a study flatters itself without anybody meaning it to; and under the gate's 600 trades the builder cannot be asked to write `trade_evidence.json` at all — with `--allow-insufficient` it writes `trade_evidence.insufficient.json`, a name the gate cannot read, and says so on stderr. A zero-dispersion ledger is refused rather than reported as a perfect Sharpe. The daily rollup carries expectancy with a deterministic bootstrap CI, profit factor, Sortino, drawdown-to-date and the day's hole count, so `qualification()` can compute the directive's 30-day/200-trade wording instead of asserting it. No file is written into `ml/saved_models` and the gate stays red: 20 tests cover this, including the round-trip through the repository's own reader, which is the only part that proves the writer is wired to the thing that consumes it.
- **Write this test first** Write the reader-accepts test first — a ledger whose output only its own module trusts is a second opinion, not evidence — and the refusal tests before any aggregation code.
- **Verify** `python scripts/correction_register.py --id PAPER-RUN-HAD-NO-EVIDENCE-WRITER-AND-NO-SEAM-RECORD`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** This session, 2026-11-19 - owner's instruction to build the qualification instrumentation without starting the clock

#### POSITION-ROUTE-COULD-WIDEN-A-STOP-PAST-THE-ORDER-ROUTES-CEILING · `PATCH /api/trading/positions/{id}` moved `stop_loss`/`take_profit`/`trailing_stop` on an open position after checking only the kill switch, so the per-position ceiling wired into `PATCH /orders/{id}` could be bypassed one route away from where it was installed

- **Priority** P1 · **Area** Risk
- **Measured now** `modify_position` reaches `_run_modify_risk_check` with both risk-bearing fields mapped, and tests/integration/test_modify_order_risk_gate.py → ============================== 30 passed ==============================
- **Fix** A stop moved on an open position changes realised risk immediately, which is the same decision — and the same ceiling — as moving one on a pending order. Wiring the existing `_run_modify_risk_check` rather than writing a second check is the point: the account authority, the disjunctive latch probe, the exposure lookup and the `pip_value` convention now have one implementation, so the two routes cannot drift into disagreeing about what 3 % of an account means. Two refusals to be exact about scope: `take_profit` is not forwarded and the partial-close route is not gated at all, because capping profit earlier or reducing a position cannot raise exposure, and a guard that refuses a risk *reduction* is over-refusal wearing a safety badge. `trailing_stop` is mapped to the gate's `trailing_distance` key rather than renamed, because a key the gate does not read is a check that silently does nothing.
- **Write this test first** Drive the route function itself with the same fixture numbers as the order cases — 150 points on 2 units against 10_000 is 3 % against a 2 % ceiling — and assert the venue's `modify_position` was never called on the refusal, that a 1 % move still goes through with the venue's answer as the response, and that a venue with no `modify_position` still answers 501 *before* the risk question is asked.
- **Verify** `python scripts/correction_register.py --id POSITION-ROUTE-COULD-WIDEN-A-STOP-PAST-THE-ORDER-ROUTES-CEILING`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** This session, 2026-11-19 - found by asking the question the register should have asked earlier: an AST scan of which routes call anything risk-shaped printed `_check_kill_switch` for the position route and `_check_kill_switch` + `_run_modify_risk_check` for the order route, and the difference was the whole finding

#### PRICELESS-CONFIRMED-FILL-POLICY-INCOMPLETE · A broker-confirmed fill with no price is tracked, but at an invented provisional price

- **Priority** P1 · **Area** Execution
- **Measured now** a priceless fill is tracked with an unknown price, alerted, blocks new orders on its symbol, is never closed into the ledger against an invented entry, and is cleared by reconcile_unknown_fill
- **Fix** Owner policy: a broker-confirmed fill is NEVER abandoned, and when no price is available the position is recorded with an explicit unknown-price flag (never an invented price and never the order's reference price), a reconciliation alert is raised through the existing alert path, and NEW orders on that symbol are refused (fail-closed, with a clear reason) until a reconcile operation confirms the price. Done: `Position.with_unknown_price` (entry_price None, price_unknown True); no P&L is computed from it; `_provisional_fill_price` is deleted; `notifications.send_alert` raises a critical UNRECONCILED FILL alert; new buy/sell orders on the symbol return `[UNRECONCILED_FILL]`; `TradeExecutor.reconcile_unknown_fill` attaches the broker price with an actor and source, posts it, resolves the unconfirmed-fill trace and clears the block. Found while landing: the tip's close path added a None P&L to equity (TypeError after the broker had closed) and posted a margin release at entry 0.0; a close of an unknown-price position is now traced for reconciliation and books nothing. The HTTP route is RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE.
- **Write this test first** tests/unit/test_priceless_fill_policy.py (14): all 14 fail on the pre-port tip and pass after.
- **Verify** `python scripts/correction_register.py --id PRICELESS-CONFIRMED-FILL-POLICY-INCOMPLETE`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-money-precision`
- **Full evidence** Consolidation 2026-11-20 — owner policy on priceless confirmed fills; landed onto the tip 2026-11-26

#### PROP-FIRM-HTTP-NO-CEILING · Both prop-firm clients could hang forever on a venue that stops answering, and masked the venue's refusal

- **Priority** P1 · **Area** Brokers
- **Measured now** 2 session construction(s), every one with a timeout; no JSON-only error raise left; side validated by require_side before the payload is built
- **Fix** `aiohttp.ClientSession()` built with no `timeout` gets `ClientTimeout(total=None)`: no ceiling at all, so a venue that accepts the TCP connection and then stops responding holds the request open indefinitely. Measured in the two connector files: 24 HTTP call sites on a session, 7 passing their own `timeout=`, **17 passing none** — and neither session built with one. The ordering matters for why this is not `just a slow page`: in `all_brokers.py` the order intent is journalled *before* the POST, so a request that never returns never reaches the `logger.error(...); raise` that wraps it, and the venue's answer stays unknown while the reconciliation path waits on a `client_order_id` it will not resolve. Repaired once, at the session: `_client_session()` in each file applies `PROP_FIRM_HTTP_TIMEOUT_S` (30 s total) and `PROP_FIRM_HTTP_CONNECT_TIMEOUT_S` (10 s) — the same ceiling the 7 careful sites already chose, so nothing that works today can start failing — and a caller may still pass its own `timeout=` and win. Two adjacent defects measured in the same sweep: every non-2xx branch read `raise RuntimeError(await resp.json())`, so a 502 whose body is nginx HTML raised `ContentTypeError` and the operator saw a decoding complaint instead of the venue's status and text (now `venue_error()`, which reads text and never raises); and the four `place_order` paths forwarded the caller's `side` straight into `direction`/`side`/`action` with no validation, so `"LONG"` or `""` reached the venue and a firm that defaults an unknown direction to BUY turns a SELL into a BUY with a 200 OK (now `require_side()`, which refuses). Failure semantics were checked and are otherwise **good**: every place/close path logs and re-raises; there is no default-to-SELL bug here. Two things the first pass claimed and did not do, caught on re-measurement: four non-2xx branches still read the body as JSON only, because they split the defect over two statements (`error = await resp.json()` then `raise RuntimeError(f'...{error}')`) while the checker was written against one spelling of it; and seven call sites carried `timeout=aiohttp.ClientTimeout(total=30)` — a bound in itself, but one that silently ignored the new knob. Both are closed, on the unit that matters: every `if resp.status ...` branch must report through `venue_error`, and no call site may write a literal total. Each rule carries a control that runs it against `git show HEAD:` and asserts it FINDS the old defect — a check that passes because the source got easier to read is not a fixed thing, it is a narrower one.
- **Write this test first** `tests/unit/test_prop_firm_http_timeout.py` and `tests/unit/test_prop_firm_error_reporting.py`. Both prove themselves against the old code: with the pre-fix connectors checked out of git, 16 of the 34 timeout-side tests fail (including the black-hole-socket test that a hung venue now ends in `ServerTimeoutError` in ~1 s instead of never). The error tests assert on an HTML 502 surfacing `HTTP 502` + the body, an empty 401 surfacing `<empty response body>`, and `require_side` refusing `LONG`, `SHORT`, ``, whitespace and non-strings — while accepting `buy`/`  Sell  `.
- **Verify** `python -m pytest tests/unit/test_prop_firm_http_timeout.py tests/unit/test_prop_firm_error_reporting.py`
- **Skills** `hopefx-money-precision`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** Deep pass, 2026-11-17 — AST count of HTTP call sites in `brokers/prop_firms/{all_brokers,ftmo}.py`

#### RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE · The reconcile for an unknown-price fill exists as a service call, not as a gated route

- **Priority** P1 · **Area** Execution
- **Measured now** api/superadmin/fill_reconciliation.py mounts GET /api/superadmin/trading/unknown-fills and POST /api/superadmin/trading/unknown-fills/reconcile behind require_superadmin_2fa, calling TradeExecutor.reconcile_unknown_fill; tests/unit/test_unknown_fill_reconcile_route.py
- **Fix** `execution/trade_executor.py::TradeExecutor.reconcile_unknown_fill(position_id, confirmed_price=, actor=, source=)` attaches the broker-confirmed price, posts the fill through the single-transaction writer, resolves its unconfirmed-fill trace, clears the symbol block and writes an AUDIT RECONCILED log line. There is no superadmin/2FA-gated HTTP route for it. MANUAL PROCEDURE until there is: an operator with shell access to the running engine takes the fill price from the broker statement and calls `await executor.reconcile_unknown_fill(order_ref, confirmed_price=<price>, actor=<name>, source=<statement or fill id>)`, then checks `position_tracker.unreconciled_fills()` is empty for the symbol. Add a route under `require_superadmin_2fa` that calls the same method.

**Done 2026-11-26.** `api/superadmin/fill_reconciliation.py`, mounted in `api/superadmin/__init__.py`: `GET /api/superadmin/trading/unknown-fills` (unknown-price positions and blocked symbols; a failed read is 503, never an empty list) and `POST /api/superadmin/trading/unknown-fills/reconcile` (body: position_id, confirmed_price as a positive finite Decimal, source in broker_statement | venue_fill_report | manual_owner_attestation, reason 10-500 chars; no actor field — the actor is the authenticated principal). Both behind `require_superadmin_2fa`. Refuses an unknown id (404), a fill already priced (409; decided in the service with no await between read and write, raising `UnknownFillAlreadyReconciled`), a missing mark (409, plausibility unmeasured), a price outside `UNKNOWN_FILL_RECONCILE_MAX_DEVIATION_PCT` (default 5%, 422), a misconfigured band (503) and an audit chain that will not take the request row (503, nothing changed). Audited through `require_superadmin_audit` / `_log_superadmin_action` (requested, completed, refused). The symbol block lifts only when the symbol's last unknown-price fill is priced. Still open beside it: UNRECONCILED-FILL-BLOCK-BYPASSABLE (P1) and UNKNOWN-FILL-OPERATOR-UI (P2).
- **Write this test first** tests/unit/test_unknown_fill_reconcile_route.py (44): anonymous 401; trader, admin and superadmin without 2FA 403 on both routes; body, band, conflict, race, audit and per-symbol block cases. All fail on the pre-route tree.
- **Verify** `python scripts/correction_register.py --id RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** Consolidation 2026-11-20 — priceless-fill policy; owner allowed recording the route as OPEN

#### REFUSAL-AS-FAILURE · Every non-admin was told the platform had failed, on every page

- **Priority** P1 · **Area** Frontend
- **Measured now** a 403 renders an empty surface (viewer role is 'superadmin'); a timeout or 500 is still reported
- **Fix** `PresenceAnywhereMount` is rendered for EVERY authenticated user (`{isAuth && <PresenceAnywhereMount />}` in App.tsx) and fetches `/api/ai-core/capabilities/app`, which is `Depends(_viewer)` with `_VIEWER_ROLE = "admin"`. So for every non-admin the request is refused by design — and the component treated the refusal as a load failure, rendering a permanent amber "I could not load what I am allowed to do here (Error: HTTP 403)." to a user for whom nothing was broken. Ruled out a credential fault by execution first: signed in as a trader in Chromium, /api/auth/me returned 200 over the same cookie, so the platform answered and the answer was "not you". A 403 now renders an empty surface and the honest "Nothing on this page is exposed to me"; 401, timeouts and 5xx are still reported, because those really are unloaded.
- **Write this test first** frontend/src/test/a_refusal_is_not_a_failure.test.tsx — two tests, held apart so that "swallow the error" cannot pass. The first draft asserted on the COLLAPSED overlay and found the message in neither case, so the 403 test passed while measuring nothing.
- **Verify** `npx vitest run src/test/a_refusal_is_not_a_failure.test.tsx`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** This session, 2026-09-14 — found by capturing HTTP status while driving migrated routes

#### REQUIREMENTS-TRACEABILITY-EVIDENCE-RULE · A requirement counted as covered when any test file contained a word from its name, which credited prose as evidence and inflated route coverage by ~400 rows

- **Priority** P1 · **Area** QA
- **Measured now** 1530 rows graded against code rather than prose: 1056 COVERED, 0 cited only by a mention, 213 naming the handler and not the route — no COVERED row rests on either
- **Fix** Two defects in `scripts/requirements_traceability.py`'s matching. (1) A route was credited by its last path segment as an alias, so `GET /transactions` read COVERED because a file contained the phrase "ledger transactions" — 400 routes were covered by English sentences. The alias is gone: a route row needs its declared path. (2) Grading was per file — "the file contains an assert", "the file has no skip marker" — which cut both ways: the new 18-test route file read SKIPPED because one environment guard inside it calls `pytest.skip`, and its 49 assertions were lent to every path the file mentioned. The tool now parses each test file and grades against three haystacks — runnable code, code inside unconditionally-skipped tests, prose — plus a tier for a route named only by its handler function (`cited_via: handler`): real code, wrong boundary, still WEAK. A conditional `if …: pytest.skip(...)` no longer counts as a refusal to test, because that is how this repository states a precondition.
- **Write this test first** Measured after the change: 1,486 requirements · routes 541 covered / 308 absent / 228 weak · P0 absent 62 · P0 weak 20 · mock-only 422. The 42 rows that moved COVERED->WEAK were reported as a REGRESSION by `--check` on the way in, which is the ratchet behaving: redefining what counts as evidence had to regenerate the artifact deliberately rather than quietly improve the numbers.
- **Verify** `python scripts/ci/gate_requirements_traceability.py`
- **Skills** `verification-before-completion`, `test-driven-development`
- **Full evidence** Blueprint 2026-11-18, Phase 3 — found by reading my own new tests through the tool

#### REQUIREMENTS-TRACEABILITY-MATRIX-ADDED · No artefact mapped a requirement to the test that would notice it breaking, so 1,765 test files answered no question about coverage

- **Priority** P1 · **Area** QA
- **Measured now** 1530 requirements · P0 absent 0 · P0 weak 0 · mock-only 423 and no P0 requirement is uncovered
- **Fix** `scripts/requirements_traceability.py` enumerates requirements from four sources the repository already maintains — every FastAPI route in `api/**` and `app.py`, every `check_*`/`verify_*` guard in `invariants/`, every named CHECK/UNIQUE/FK constraint in `database/models.py` (by AST, not regex: the first version read 24 of 40 because multi-line declarations defeated a one-line pattern), and every `scripts/ci/gate_*.py` control — then looks for citing test evidence in `tests/{unit,integration,system,e2e}`, grading each row COVERED / WEAK / SKIPPED / ABSENT and reporting `real_boundary` separately, because a test that stubs every boundary cannot prove a PostgreSQL, Redis or broker integration. Measured on this tree after the evidence rule was corrected (REQUIREMENTS-TRACEABILITY-EVIDENCE-RULE): 1,486 requirements · 1,077 routes (541 covered, 308 absent, 228 weak) · 345 invariants · 40 constraints (37 with no test naming them) · 24 gates. Five P0 routes were uncovered, including `DELETE /api/v1/positions/{id}`, `PATCH /positions/{id}` and `GET /trade-breakdown`, and the two approval invariants the AI Core depends on (`verify_human_approval`, `verify_agent_action_approved`) had nothing citing them at all. First repair landed with the tool: `tests/unit/test_schema_guards_and_approval_invariants.py` (50 tests, all pass) pins the ledger's `uq_ledger_txn_idempotency` and `ck_ledger_txn_status` by name, asserts every one of the 40 named guards appears in the PostgreSQL DDL a migration would emit — the drift a model file cannot see — and refuses blank, non-string and out-of-list approvers on both gates. That moved invariants to 0 absent and constraints to 3 covered, and nothing else: the matrix is designed so a number only moves when a test that names the requirement exists.
- **Write this test first** `tests/unit/test_schema_guards_and_approval_invariants.py::TestTheModelFileIsNotTheDatabase` asserts a floor on the guard count before using it, so an empty metadata import cannot pass the whole class vacuously. The tool's ability to fail is no longer asserted in prose either: owner decision A28 was 'gate with proof first', the proof came first, and `scripts/ci/gate_requirements_traceability.py` is now gate 47 in `docs/GATE_EVIDENCE.toml` with three red paths demonstrated in `tests/unit/test_gate_requirements_traceability.py`.
- **Verify** `python scripts/requirements_traceability.py --generate && python scripts/requirements_traceability.py --check`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** Blueprint 2026-11-18, Phase 0-2 — generated by the new `scripts/requirements_traceability.py` on this branch

#### RESAVE-SCRIPT-REBUILT-THE-MANIFEST-IT-GUARDS · The remediation the loader prints overwrote the provenance manifest with only the files it had just re-saved

- **Priority** P1 · **Area** ML
- **Measured now** tests/unit/test_resave_models_preserves_manifest.py → ============================== 6 passed ===============================
- **Fix** `scripts/resave_models.py` built `checksums = {}`, filled it with the `.pkl` files it re-saved in that run, and then `write_text(json.dumps(checksums))` — **replacing** `ml/saved_models/model_checksums.json` instead of updating it. Everything the glob did not walk lost its record: `.pt` and `.onnx` artifacts (never iterated), and any `.pkl` that failed to load, which is `continue`d *and* therefore deleted. The consequence is not tidiness — `ml/model_artifact_integrity.verify_artifact()` refuses a name the manifest no longer mentions, so models that were fine started failing to load as `no matching SHA-256`, which reads as corruption. And `ml/__init__.py` prints `docker compose run --rm app python scripts/resave_models.py` as the **remediation** for a model that passed integrity and failed to unpickle: an operator following the instruction on the box would have destroyed the provenance of every other model, at the worst possible moment. `docs/ai/MASTER_OUTSTANDING.md` already names this script as the thing that would recompute a digest `if pointed at this`, for the re-record-a-mismatch reason; what was not recorded is that it also un-records everything else. Repaired to merge: read the existing manifest first, refuse outright if it is unreadable (a manifest that cannot be parsed is preserved for a human, not overwritten), update only the rows genuinely re-saved, keep rows whose file is missing with a warning — so a missing artifact stays a *recorded* one and fails closed on the file — and log `digest CHANGED for X: recorded …, recomputed …` instead of swapping the value silently.
- **Write this test first** `tests/unit/test_resave_models_preserves_manifest.py` — unrelated rows survive a run that touched only one file; a `.pkl` that will not load keeps its digest; a listed-but-absent file is kept; nothing-re-saved leaves the bytes identical; a corrupt manifest refuses the whole operation. Measured against the pre-fix script from git: 4 of the 6 fail, so the tests are not vacuous.
- **Verify** `python -m pytest tests/unit/test_resave_models_preserves_manifest.py`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`, `hopefx-money-precision`
- **Full evidence** Deep pass, 2026-11-17 — read of `scripts/resave_models.py` after this working tree's `model_checksums.json` was found missing its `lstm_signal.pt` row

#### RISK-MODIFY-CHECK-MEASURED-AGAINST-AN-ENV-CEILING-THE-MANAGER-NEVER-SET · `check_modify_order` delegated to `DrawdownTracker.check_modify`, which re-derived its ceiling from `RISK_MAX_POSITION_SIZE_PCT` — so on the production path a `RiskConfig` limit was not enforced on modifications and a live superadmin grant did not widen them

- **Priority** P1 · **Area** Risk
- **Measured now** tests/unit/test_superadmin_risk_override_is_enforced.py → ============================== 35 passed ==============================
- **Fix** `RiskManager.check_modify_order` resolves `effective_position_cap_pct()` once and hands that number to whichever body answers — `DrawdownTracker.check_modify(..., max_risk_pct=cap_pct)` when a tracker exists, its own notional check otherwise — and logs the widening on both, so the operator reading a refusal can tell a granted 12 % from an ungranted 2 %. The tracker keeps a default for standalone callers, which is what its module docstring shows; what it may no longer do is be the policy for anything routed through the manager. The two environment names (`RISK_MAX_POSITION_PCT` for the manager, `RISK_MAX_POSITION_SIZE_PCT` for that default) are left alone on purpose — unifying them changes what a deployment's variables mean, which is the owner's call, and the trap is written into `risk/drawdown_tracker.py` where the second is read.
- **Write this test first** Write the test on both paths before fixing either: parametrise `check_modify_order` over `_dd_tracker` present and absent and assert the same refusal, the same lift under a grant, and the same ceiling cited in both messages. A file that nulls the tracker in its own helper tests the degenerate branch and reports green — which is exactly what this finding's first repair did.
- **Verify** `.venv/bin/python -m pytest tests/unit/test_superadmin_risk_override_is_enforced.py -q`
- **Skills** `hopefx-invariants`, `verification-before-completion`
- **Full evidence** This session, 2026-11-19 - Phase 1 re-verification of `baa1da8`/`e283a47` at their actual callers: the commit that claimed `size_order` and `check_modify_order` share one ceiling was true of the fallback branch only, because `RiskManager.__init__` builds a tracker unless the import raises

#### RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER · nothing outside `risk/` calls `check_modify_order`, so a stop-loss widening sent through `PATCH /api/trading/orders/{id}` or the GraphQL `modifyOrder` mutation reaches the broker with no risk consultation at all

- **Priority** P1 · **Area** Risk
- **Measured now** called from api/trading.py:5383 and tests/integration/test_modify_order_risk_gate.py → ============================== 30 passed ==============================
- **Fix** `api/trading.py::modify_order_for_user` is careful about everything except risk: it checks the kill switch, requires an isolated account, refuses a broker without `modify_order`, times the call out at 10 s, and maps an unrecognised answer to 502 rather than `{"status": "ok"}` — its docstring says "Moving a stop is a risk decision" and then never asks the risk manager. The paper path is covered by accident of design: `execution/async_engine.py::modify_order` is a cancel-and-replace, and `submit_order` runs a pre-trade check, so the widened stop goes back through a gate. The live path does not. Closing this needs a decision this session cannot prove: the check wants an entry price, lots and a pip value, and `RiskManager`'s position registry is only populated by `clear_position_state_unknown()` (an authoritative broker reconcile) — nothing in the API process calls `register_position()`. So either the route refuses what the gate cannot see, which would block stop management for any position the platform did not size, or the registry has to be kept in step with the broker first. The second is the defensible order of work, and it is the one to take to the owner.
- **Write this test first** Write the refusal test first, at the route: a signed-in trader widening a stop past the ceiling on a position the risk manager knows about gets 409 with the ceiling in the reason, an unmeasurable position gets its own answer rather than silence, and a risk manager that cannot be reached does not turn a modification into an unchecked broker call.
- **Verify** `python scripts/correction_register.py --id RISK-MODIFY-ORDER-CHECK-HAS-NO-PRODUCTION-CALLER`
- **Skills** `hopefx-dead-controls`, `hopefx-invariants`
- **Full evidence** This session, 2026-11-19 - found by asking the register's own question of the fix above: an AST scan for callers of `check_modify_order` across api/, execution/, brokers/, core/ and invariants/ returned nothing but the definition, its tests and this file's prose

#### ROUTE-TESTS-ASSERTED-THE-REFUSAL-THAT-NEVER-HAPPENED · Two P0 route tests passed by asserting on the wrong thing: a metric child that cannot move, and a 503 from auth

- **Priority** P1 · **Area** Testing
- **Measured now** the fill-metric test reads the labelled child its own outcome produces (and asserts the other child stays put), and the gateway risk tests answer the revocation store instead of tripping over it; measured: 224 TestClient requests across nine risk and money route files produced zero 503s naming revocation, so this was a pair of defects and not a class
- **Fix** `test_market_acknowledgement_truth.py` pinned `ORDERS_TOTAL.labels(status="filled")` in a shared fixture and asserted `before + 1` for a **partial** fill, but `_record_fill` labels with the outcome it recorded (`status="partial" if is_partial else "filled"`, `api/trading.py:1918`, beside a comment saying metrics must distinguish them) — the assertion was unsatisfiable, and the file's pending-case assertions were reading the one child no pending path can touch. It also reached into `metric._value.get()`, a `prometheus_client` private attribute, which errors rather than skips when the dependency is absent; that is loud, which is the correct failure mode for a test of a metric. `test_risk_enforcement_routes.py`'s two gateway tests asserted a 503 kill-switch refusal and got a 503 from `auth.service` instead, because the token-revocation store is unreachable in a unit run and the dependency fails closed on purpose (F-33) — the expected status matched and the route never ran. Both now name their own refusal: a `_child(status=...)` helper with a paired assertion that the *other* child stayed put, and a test-supplied store that leaves `is_revoked`'s production path intact. Measured across nine risk and money route files: 224 TestClient requests, zero refused by revocation, so this was two defects and not a class — recorded because the tempting conclusion from the first one was that 75 status-only 503 assertions were all like it.
- **Write this test first** `tests/unit/test_market_acknowledgement_truth.py` and `tests/unit/test_risk_enforcement_routes.py` — both fail before the repair, and the metric test fails in *both* directions if either half of the label pair is dropped.
- **Verify** `.venv/bin/python -m pytest -q tests/unit/test_market_acknowledgement_truth.py tests/unit/test_risk_enforcement_routes.py tests/unit/test_trading_route_safety_parity.py`
- **Skills** `verification-before-completion`, `hopefx-money-precision`
- **Full evidence** Unblocked by the real-PostgreSQL pass — these were the `2 failed, 21 errors` attributed to `api/server.py` and diagnosed before touching it; 21 of them were this sandbox missing `prometheus-client`, which `requirements.txt:135` declares

#### SERVED-ARTIFACT-UNSHIPPED · The model the server serves was excluded by .gitignore, so no clone could serve it

- **Priority** P1 · **Area** ML
- **Measured now** ml/saved_models/advanced_oos.dc7454d8b0ca.pkl and its sidecar are tracked and present
- **Fix** The registry's active artifact is `advanced_oos.dc7454d8b0ca.pkl`, and `paper_serving()` names it too, but `.gitignore` ignores `ml/saved_models/*.pkl` behind a per-file allowlist that never included it. The live server loads it and logs `InferenceEngine serving predictor is now xgb_horizon5_v3 (<that path>)`; a fresh clone has no such file. This is worse than a missing model, because the startup line says serving succeeded — the failure is deferred to the first prediction that needs the bytes, where it looks like an inference fault rather than a missing artifact. The immediate cause is commit ac2af8d, titled for an `/api/ml/accuracy` fix, which also rewrote four registry `file` fields from relative paths to `/home/user/HOPEFX-AI-TRADING/ml/saved_models/...` — a build machine's home directory committed into a manifest. That absolute path made the missing allowlist invisible locally, because it resolved on the worker. Owner decision 2026-11-14: commit the artifact rather than repoint the registry, because `advanced_oos.pkl` is a DIFFERENT model (195 features, acc 0.4927/n=751) from the served bytes (193 features, 0.5734/n=2016) and repointing would attach one model's measurements to another's identity. Now: `_sidecar_for` derives the sidecar from whichever artifact is active instead of reading the fixed `advanced_oos_meta.json`, which had been comparing the served bytes to the OTHER model's measurements and blaming the sidecar for describing a different model.
- **Write this test first** tests/unit/test_ml_verify_model.py::TestTheSidecarFollowsTheServedArtifact and tests/unit/test_incumbent_accuracy_is_not_a_bar.py::test_the_named_file_is_actually_the_incumbent — the latter hashes the file each protected entry names, so a future 'fix' by pointing the registry somewhere convenient cannot pass.
- **Verify** `python scripts/correction_register.py --id SERVED-ARTIFACT-UNSHIPPED`
- **Skills** `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** P2-9, 2026-11-14 — `git ls-files` against the registry's active entry

#### SUITE-REWRITES-MODEL · Running the test suite overwrote a model artifact production verifies fail-closed

- **Priority** P1 · **Area** ML
- **Measured now** the conftest guard is present and the oos_eval writer redirects MODEL_DIR
- **Fix** `tests/unit/test_coverage_boost_ml_misc.py::test_oos_eval_returns_dict` called `ml.train_with_macro.oos_eval` without redirecting that module's `MODEL_DIR`, and `oos_eval` dumps the model it trains (train_with_macro.py:536). Every run of this suite therefore rewrote the committed `ml/saved_models/xgb_macro_oos.pkl`, whose sha256 is in `model_checksums.json` and is enforced fail-closed by `ml/__init__.py::_verify_checksum` in production. Nothing caught it because on the 3.11 interpreter the retrained bytes are IDENTICAL to the committed ones — the tree stayed clean and the provenance ratchet passed, having never been exercised. On the 3.12 interpreter that ships the image, the bytes differ and the artifact stops verifying: a green suite produced a model production refuses to load. Neither a grep nor an AST sweep found the writer; a probe that wrapped `joblib.dump` and recorded the stack did. Fix: redirect MODEL_DIR in that test, and guard the whole suite in conftest so the next one fails loudly instead of silently. The guard refuses writes to the 11 manifest artifacts only — writing a NEW file into the model directory stays allowed, because `test_ml_online_learner.py` must do that to exercise the permitted-directory check in `SklearnOnlineLearner.load`.
- **Write this test first** The guard IS the regression test, and it is the only formulation that fails deterministically on both interpreters: an assertion on the artifact's bytes passes on the older interpreter even while the write happens. Proven red by stashing only the test fix and running the unfixed test against the guard on 3.11 — it raised the guard's AssertionError.
- **Verify** `python scripts/correction_register.py --id SUITE-REWRITES-MODEL`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** This session, 2026-09-18 — surfaced by running the suite on Python 3.12 for the first time

#### TASK-HANDLES-DISCARDED-AT-19-MONEY-SITES · Stop-loss closes, order-intent journals and incident alerts were scheduled as unreferenced asyncio tasks

- **Priority** P1 · **Area** Execution
- **Measured now** 0 blocking of 283 task-scheduling calls discard their handle, across 4057 files; core/task_handles.spawn() holds the reference and logs a failure at ERROR
- **Fix** `asyncio.create_task(coro())` returns a Task, and the loop keeps only a weak reference to it: CPython's own docs say an unreferenced task `may be garbage collected mid-execution, even if awaiting`, and that the caller must keep a strong reference. Measured on this tree, 19 of the calls in `api/`, `core/`, `execution/`, `risk/` and `finance/` were bare statements — including `execution/sl_tp_monitor.py` (the coroutine that closes a position on a breach, six lines of comment above it explaining why a *duplicate* close must not happen and never mentioning that the close itself can vanish), `api/trading.py` (the write-ahead journal of an order intent: the only evidence a live order existed), `core/mcc/master_control.py` (close-all), `risk/circuit_breakers.py` and `risk/manager.py` (the alert a tripped breaker sends, whose failure path was `logger.debug`). Three private precedents for the fix already existed in the repo (`api/server.py:191`, `api/signals.py:423`, `api/superadmin/nuclear_controls.py:48`), none of them logging the exception — the reference was known to be needed, the outcome was not. Repaired with `core/task_handles.spawn()`: holds the task until it finishes, logs a failure at ERROR, runs the coroutine inline when there is no loop, and refuses (rather than hanging) for never-ending coroutines via `require_loop=True`. Repo-wide after the repair: 0 discarded of 278 scheduling calls. One collateral defect fell out of it: `execution/oms.py::_transition` was a **sync** method calling `asyncio.create_task`, which raises `RuntimeError: no running event loop` — measured before the change, a state transition with an event bus configured died halfway, so an order's status was never committed because of a notification. `RUF006`, which is this exact rule, was listed in `ruff.toml`'s ignore list; it is removed, and the whole tree is clean with it on. Two details of the repair belong in the record. (1) One site could not be fixed on this branch and was escalated instead of quietly waived: `notifications/email_triggers.py` may not import `core` — `package_register.toml` limits that package to `api`, `database` and `monitoring`, enforced by `gate_package_ownership.py` — so its discarded handle went into the gate's `ALLOWED_DISCARDED` ledger, printed on every run, with §A27 asking the owner to grant the edge or move the scheduling into `api/`. **Decided 2026-11-17: grant the edge.** `_send` — the single dispatcher behind all seven transactional emails (trade fill, daily P&L, risk halt, payment confirmation, subscription cancelled and renewed, trial expiry), which is more consequential than the `welcome/verification email` this record first described — now calls `spawn`, `notifications` may import `core`, and the ledger is empty while its staleness rule stays tested. (2) The helper was first written into `core/background_tasks.py` — a module that already exists and holds the trading server's price loops (`nuclear_price_bridge`, `price_stream_loop`), imported by `app.py:537` and scheduled by `ai/schedules.py:239`. The write replaced it, and `gate_broken_imports.py` reported the two dangling symbols before a single test ran. It lives in `core/task_handles.py` now, with the collision recorded in its own docstring: a new file here should be checked against the tree first, because one gate happened to catch this and no rule says the next one will.
- **Write this test first** `tests/unit/test_background_tasks.py` (held-then-released, failure logged not swallowed, handler cannot silence the log, `require_loop` fails fast instead of hanging, `drain()` for the in-flight work) plus the gate's own injection tests. The ratchet test measures through the gate's scanner on purpose: the first version grep-matched a line and reported a violation on a docstring that mentions `asyncio.create_task()` — a prose-blind scan, the same class of bug recorded under FRONTEND-EAGER-PAYLOAD-INFLATED.
- **Verify** `python scripts/ci/gate_background_task_handles.py`
- **Skills** `hopefx-money-precision`, `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** Deep pass, 2026-11-17 — AST sweep of the whole repository (3,472 files), counting `create_task`/`ensure_future` in statement position

#### TEST-FIXTURE-REPOINTS-THE-DB-SINGLETON-AND-NEVER-RESTORES-IT · tests/unit/test_superadmin.py replaces database.connection._db_manager with a stub built by `__new__` and leaves it installed, so every file the scheduler runs after it inherits a manager with no `_circuit_open`

- **Priority** P1 · **Area** Testing
- **Measured now** both files in one process pass (tests/unit/test_superadmin.py → ============================= 182 passed =============================) with the DB singleton restored
- **Fix** The isolation was correct, the restoration missing. The module needed a clean schema and a `_db_manager` bound to its own in-memory engine, because a previous file can point the singleton at `test_leak_fixes.db`; it built the stand-in with `DatabaseManager.__new__(DatabaseManager)`, which skips `__init__`, so the object lacked the attributes the real constructor sets — and `DatabaseManager.session()` reads `_circuit_open` on every call, so the failure surfaced in whichever file happened to be scheduled next, as a database error in tests that never touch this module. Both halves are fixed: the fixture is now a context manager that saves and restores every global it re-points (`_db_manager`, `engine`, `api.superadmin.users.SessionLocal`) on teardown, and the stand-in declares the circuit attributes explicitly, because an object passed off as a `DatabaseManager` has to answer the messages `DatabaseManager` sends itself.
- **Write this test first** Write the ordering test before the fix: run `tests/unit/test_superadmin.py` and `tests/integration/test_money_and_access_boundaries.py` in one pytest process, in that order, and require zero errors — the assertion a per-file run cannot make.
- **Verify** `.venv/bin/python -m pytest tests/unit/test_superadmin.py tests/integration/test_money_and_access_boundaries.py tests/integration/test_account_deletion_witness_holds_without_the_spa_shell.py -q`
- **Skills** `systematic-debugging`, `verification-before-completion`
- **Full evidence** This session, 2026-11-19 - `tests/unit` + `tests/integration` in one process reported 8 errors in `test_money_and_access_boundaries.py` (`AttributeError: 'DatabaseManager' object has no attribute '_circuit_open'`); each of the two files passes alone, and reverting this session's product changes did not make the errors go away

#### VENUE-ABSENCE-WAS-INVISIBLE-AND-REPORTED-AS-PRESENCE · Fourteen venue import failures logged at debug, and the engine logged the venue it did not get

- **Priority** P1 · **Area** Brokers
- **Measured now** 14/14 registration handlers record why the venue is absent; availability_report answers for the whole registry; create_broker names the reason instead of returning None; and the engine's paper fallback is logged at ERROR
- **Fix** `BrokerFactory._ensure_registered` wrapped every optional connector import in `try/except Exception` and logged the failure at `logger.debug` — fourteen handlers, one per venue. That is defensible on its own, and its comment said so (a missing SDK is expected in CI). Two things made it a defect. (1) `create_broker` answered an unloadable name with a bare `None`, indistinguishable from a typo. (2) The one product caller of that `None`, `hopefx_engine._init_generic_broker`, substituted the `paper` broker and then logged `Broker ready: <the venue the operator configured>`, because the log line used the requested name and not the object actually held. So a process that had silently stopped pointing at a live venue produced a log that read as a live venue. Measured here: `alpaca`, `binance` and `oanda` are unavailable in a minimal environment (no `requests`), and the only trace was three debug lines. Repaired by changing volume, not behaviour: each handler now calls `_registration_failed(name, exc)`, which records the reason under every alias the venue answers to, logs at DEBUG as before for a venue nobody asked for, and logs at ERROR naming the reason and the available list when the name is the one `BROKER`/`BROKER_TYPE` selects. `create_broker` distinguishes the two cases it used to conflate (ERROR with the recorded reason vs WARNING for a typo), `availability_report()` makes the whole registry answerable for `/health` and superadmin diagnostics, and the engine's fallback logs at ERROR and reports `Broker ready: paper`.
- **Write this test first** `tests/unit/test_broker_factory_availability.py` (9 tests): the reason is recorded and reachable under every alias; an unrequested venue stays DEBUG while the configured one is ERROR; `create_broker` says why instead of returning None; `register_broker` clears a stale reason; no name is ever both registered and unavailable on the real tree; and the engine's fallback is logged as an ERROR that names `paper` while the ready line describes the object actually held. Controls: against the pre-fix `hopefx_engine.py` from git the honesty assertion fails alone (`ERROR` records empty), and against the pre-fix `brokers/factory.py` all nine error out for want of `_registration_failed`.
- **Verify** `python -m pytest tests/unit/test_broker_factory_availability.py && python -m pytest tests/unit/test_broker_factory_selection.py tests/unit/test_broker_factory_yaml.py tests/unit/test_gate_a_factory_branches.py`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`, `hopefx-money-precision`
- **Full evidence** Deep pass, 2026-11-17 — AST sweep of `brokers/factory.py` plus the 57 call sites of `create_broker`/`get_broker_from_yaml`, taken after the owner chose to fix the fail-open venue removal first

#### VENUE-UNKNOWN-OUTCOME-REPORTED-TO-CALLER-BUT-NOT-LATCHED · all four routes that hand a ticket to the venue (`modify_order_for_user`, `modify_position`, `partial_close_position`, `cancel_order_for_user`) answered 504/502 "the outcome is unknown, do not assume it took effect" when the venue timed out, faulted, or handed back something unreadable — and told the platform nothing, so the *next* order on that account was sized against an exposure nobody had measured

- **Priority** P1 · **Area** Risk
- **Measured now** every unknown-outcome handler in `modify_order_for_user` latches, `_latch_exposure_unknown` reaches `mark_position_state_unknown`, and tests/integration/test_modify_order_fault_injection.py → ============================== 9 passed ===============================
- **Fix** A broker silence is not a refusal. `execution/async_engine.py::modify_order` is cancel-and-replace under a fresh uuid, so a timeout can leave the old ticket live or a new one live, and a 502 can follow a change the venue applied before faulting on the way back. The repository already has the right primitive for "I cannot confirm the position state": `mark_position_state_unknown`, latched by `core/position_reconciler.py` when it cannot read the broker's positions and by `execution/trade_executor.py` when post-fill bookkeeping fails, and read back by both risk gates before they permit anything. The modify path reported the unknown and skipped the latch — a 504 that leaves the books looking reconciled.

Both managers are marked, because `_run_modify_risk_check` consults the platform's manager and the account's own disjunctively; marking one of two would leave half the deployments reading a clean latch. The four routes share two helpers (`_latch_on_venue_fault`, `_latch_on_unreadable_ack`) rather than each restating the rule, because a rule written four times is four chances to drift. And it does *not* latch on an answered no: an explicit `rejected` ack (409) and a venue 4xx say nothing moved, and treating them as unknown exposure would turn one venue's validation error into a platform-wide refusal — over-refusal is still a bug, and the test file asserts both directions so the distinction cannot rot in either way. A risk manager that exposes no latch is logged at ERROR naming the order rather than skipped: the response the caller gets must not change, but an unprotected deployment should be audible.
- **Write this test first** Inject the faults and ask the platform, not the response: a venue that hangs past the ceiling, a raised TimeoutError, a ConnectionResetError, and an ack that is neither confirmed nor refused must each leave the latch set on both managers, and the *following* modify must be refused 503 before the venue is spoken to again, quoting the reason the fault wrote. An explicit refusal and a venue 4xx must leave the latch clean and the next in-limits modify reaching the venue. The three sibling routes are pinned by the same probe rule (every unknown-outcome handler reaches a latch) and by their own refusal/ack tests, which is the cheaper half of the claim: the shared helper is what makes one test file cover four call sites.
- **Verify** `python scripts/correction_register.py --id VENUE-UNKNOWN-OUTCOME-REPORTED-TO-CALLER-BUT-NOT-LATCHED`
- **Skills** `test-driven-development`, `hopefx-invariants`
- **Full evidence** This session, 2026-11-19 - found while writing the Phase-3 fault-injection tests against the gate, not before: reading the real handler bodies showed the caller-facing half already existed, which is exactly how a missing platform-facing half stays invisible

#### ADMIN-AUDIT-LOG-TEST-CONFLATED-THE-PAGE-WITH-THE-LOG · the route-truthfulness test written for GET /api/admin/audit-log asserted `total == len(events)`, an invariant true only while the process holds no other audit rows, and it failed as soon as the suite ran in file order

- **Priority** P2 · **Area** Testing
- **Measured now** the route's own contract is asserted, not a one-page accident: a page-size probe, the count must not shrink with the page, the page must fit its limit, a filter must reach the query, the conflation must be gone, the route counts before it slices
- **Fix** A one-page test cannot distinguish a correct pagination contract from a bug. The assertion that reads as rigorous — the count must equal the number of rows you were given — is true of a single-page log and false of every real one, so it both failed against a working route and would have passed a route that reported the page length as the total. Replaced with the pair of claims that actually pin the behaviour: `len(events) <= limit` and `total >= len(events)`; a `limit=1` request must leave `total` alone; and `?event_type=<impossible>` must return zero rows *and* zero total, since a parameter accepted and dropped answers 200 with the unfiltered page. Falsified by two controls written into `api/admin.py`: a page-shaped `total` failed the count test, a dropped filter failed the filter test, and the other two assertions held in both runs.
- **Write this test first** Re-read the assertion against a populated database, not a fresh one — run the routing file after a file that writes audit rows and require it to pass; then assert the same invariant the route promises.
- **Verify** `.venv/bin/python -m pytest tests/unit/test_superadmin.py tests/integration/test_api_routing.py -q`
- **Skills** `systematic-debugging`, `verification-before-completion`
- **Full evidence** This session, 2026-11-19 - the assertion failed with `total=83 events=50` after 69 rows from other modules had been recorded; the endpoint was right (it counts the whole log and pages 50 at a time) and the test was wrong

#### ADR-LEDGER · Decisions record what was chosen and never what happened

- **Priority** P2 · **Area** Docs
- **Measured now** all 70 accepted decision(s) carry an outcome record — 47 observed, 23 pending with a review date — and adr.py requires both ledger fields, refusing an overdue review
- **Fix** Done 2026-09-13. The constitution requires a Decision Registry AND a Decision Ledger across seven fields; `scripts/adr.py` enforced the first five, nothing asked for **actual outcome** or **lessons**, and 0 of 19 records carried either — so every decision was a minute and none was memory. The governance choice was between a second artefact and a permitted amendment section, and it went to the second artefact (**ADR 0020**): `docs/decisions/outcomes/NNNN.md`, keyed by decision number and deliberately mutable, so ADR immutability keeps no exception to argue about later. `records()` globs non-recursively, so an outcome is never parsed as a decision record and `immutability_problems` never sees one — asserted, not left to the glob's shape. Three rules stop it being a box to tick: `pending` is counted separately from `observed`, a pending entry needs `Review by:` and an overdue one fails `--check`, and a `proposed` record is owed nothing. **The back-fill is what earned it**: writing nineteen entries surfaced two decisions recorded and never applied — 0014's nightly slow/e2e tier does not exist (210 tests selected by no workflow) and 0016's registry re-subjecting was never made (`subject = "architecture"` still, contested count 3 not 0 — applied the same day, baseline cleared with it, and now asserted against the live registry rather than the baseline). Neither was visible from the registry, because a registry records intent.
- **Write this test first** Carried by tests/unit/test_adr_outcome_ledger.py — 16 of its 18 cases are red on the pre-fix tree; the 2 that are green both times are the immutability guards, which must not change. Positive controls run against this probe: removing one outcome takes it to OPEN, and flipping nine entries to `pending` takes it to PARTIAL.
- **Verify** `python scripts/correction_register.py --id ADR-LEDGER`
- **Skills** `doc-freshness-review`, `test-driven-development`
- **Full evidence** docs/ai/specs/GROUP4_CONSTITUTION.md Chapter 9 · Group 3 Ch 6 · Group 2 Ch 6

#### AI-OS-DEGRADATION-HELPER-DOES-NOT-COVER-THE-SURFACE-IT-GUARDS · `api/ai_os.py` wraps each dashboard panel in `_safe` so one missing feature cannot 500 the rest, and then calls the shared `_get_engine()` outside it — the most likely failure is the one the mitigation cannot see

- **Priority** P2 · **Area** Runtime
- **Measured now** a missing dependency now raises EngineUnavailable from inside the shared accessor, so all 10 route(s) that need the engine answer 503 naming it instead of 500-ing, the status surface reports available:false panel by panel, the failure is not memoised, and a live route-table walk pins that no GET on the router returns 5xx other than the refusal
- **Fix** `_safe(section, fn)`'s docstring states the design: “A dashboard that 500s because one panel's module is missing hides the nine panels that work. Each section degrades on its own.” `ai_os_status` then begins with `engine = _get_engine()`, unguarded, and so does every other route on the router — 10 of 10 by AST, and the shape was reproduced rather than reasoned about: with `networkx` blocked, `GET /api/ai-os/status` returns a bare `500 Internal Server Error`, not a panel-by-panel report. The engine is the single dependency all ten panels share, and constructing it is exactly where a missing import surfaces. So the careful per-section degradation is bypassed by the line above it, and the endpoint answers a deployment-time dependency question with a 500 that names no panel. This is the repository's recurring shape from the other side: not a control that was never wired, but a control wired to everything except the failure it was written for. Not fixed here: the correct shape is a decision (return `{“available”: false, “error”: …}` from every route when construction fails, or refuse at boot and let the readiness gate report it — the second is stronger and changes what a misconfigured deployment can start), and the owner's instruction for this branch was to close skips, not to redesign an operational surface.
- **Write this test first** Write the failing case first, against the real import: with `networkx` blocked, `GET /api/ai-os/status` must answer 200 with `available: false` and a panel-by-panel error, or 503 naming the missing dependency — not a 500 whose body is a traceback-shaped internal error. Then apply whichever shape the owner picks, and keep `_safe` in place so the two mechanisms cover different failure classes and both are exercised.
- **Verify** `python -m pytest tests/unit/test_ai_os_api.py -q`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** This session, 2026-11-18 — surfaced while measuring what a missing `networkx` actually does to a mounted route

#### AI-SCOPE · AI Core scope questions the owner has not settled

- **Priority** P2 · **Area** AI authority
- **Measured now** four answers recorded in docs/decisions/0037-the-ai-surface-is-scoped-to-what-runs.md and re-derived here: 19 departments, 304 declared actions, 279 implemented, 13 running — a department's state comes from its handlers, so no typed label can make one drawable
- **Fix** Four questions the spec asked and engineering could not answer on the owner's behalf. (a) Which Business Operations department names to lock before rebuilding Figma; (b) how large a local model may be, which needs the VPS RAM/VRAM; (c) whether the customisable settings return to scope; (d) what order the Gateway, guardrails, evals, cache and MCP tool bus are built in.

**All four answered 2026-11-04 (ADR 0037), and one of them changed code the same day.** (a) Only the departments that actually run are drawn: no six names are locked, the Figma rebuild waits, and `Department.state` is derived from whether each declared action has a handler rather than typed. (b) Provider inference until the app box is measured — `LOCAL_MODEL_TIER` stays unset. (c) Customisable settings stay out of v1; only the per-action autonomy dial survives, because it is the one of the five that the tool bus enforces. (d) Gateway → guardrails → evals → cache → MCP tool bus.

What is still blocked is not a decision: (b) needs `scripts/vps_capability_report.py` run on the machine that holds the venv and the broker connections (F95's machine), and image generation (§12 item 5) follows it rather than being a separate choice. The fourth answer needs no measurement — the next increment taken under it is the test of whether it holds.
- **Write this test first** Tests that pin each derived state and the running set, and a record naming all four answers so the probe can tell an answered question from a forgotten one.
- **Verify** `python scripts/correction_register.py --id AI-SCOPE`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — AI Core section

#### API-TRADING-ROLE · `/health` could not say whether the API process was running a trading engine

- **Priority** P2 · **Area** Runtime
- **Measured now** /health reports the engine as unavailable/stopped/healthy without folding it into the overall verdict, and ENGINE_AUTOSTART — the API-only switch — is documented
- **Fix** Production runs `python app.py` — the Dockerfile's CMD — not `run.py`, so the run-mode resolver is not in that path at all. `app.py` builds the component registry, the registry registers `engine`, and `init_trading_engine` auto-starts it whenever `TRADING_MODE` was not live: the old default was true. As of 2026-10-05 ENGINE_AUTOSTART defaults to false; opening the API is not consent to trade. Live is properly gated (it needs ENGINE_AUTOSTART and LIVE_TRADING_ENABLED both), so the exposure is paper rather than real money. Two things were missing rather than wrong. `core/health.py::_probe_components` reported api, config, database, cache, auth, risk_manager, compliance, prop_enforcer, strategy_brain, websocket, email, broker and kill_switch — and not the engine, so `/health` answered identically whether or not this process was trading. And `ComponentRegistry.status_summary()` / `all_required_ok()` carry the docstring 'for health endpoints' with ZERO consumers, written for a caller that never arrived. `/health` now reports the engine as unavailable / stopped / healthy. It is deliberately NOT in the `critical` list that decides the overall verdict: an API-only deployment has no engine by design, and a permanently degraded field is one operators learn to ignore. `ENGINE_AUTOSTART=false` IS the API-only profile and already worked — it is reused rather than replaced with a new name, because a fourth spelling of one run-configuration concept is the defect MODE-SPLIT was about. What it lacked was documentation (audit F58 said 'documented nowhere'; F118 downgraded the gating half and left that one standing) and any way to see its effect from outside the process. Both are now closed.
- **Write this test first** `tests/unit/test_api_process_declares_its_trading_role.py` — seven of its nine fail on the pre-fix tree. The two that pass both ways are the API-only profile itself, which already worked: ENGINE_AUTOSTART=false schedules no engine, and the default paper deployment now requires explicit opt-in — that is the positive control, because 'never trade' would otherwise pass the first while removing the product.
- **Verify** `python scripts/correction_register.py --id API-TRADING-ROLE`
- **Skills** `hopefx-dead-controls`, `test-driven-development`, `doc-freshness-review`
- **Full evidence** Found 2026-09-14 from an external source-inspection review (M04), grounded here

#### BALANCE-ZERO-RAISES · A broker balance of exactly zero crashed the balance lookup, silently

- **Priority** P2 · **Area** Money
- **Measured now** _account_field reads the attribute, then the mapping, without conflating zero
- **Fix** `api/billing.py::get_balance` read the broker account as `float(getattr(account, "balance", 0) or account.get("balance", 0))`. The `or` conflates "the attribute is missing" with "the attribute is ZERO", because 0.0 is falsy. A broker reporting a genuine zero therefore fell through to the mapping branch, and an object-style account has no `.get`, so it raised AttributeError — into an `except Exception` that logged at DEBUG, which is off in production. The user was shown whatever the next source produced, and nothing recorded why. Fixed by `_account_field`, which tries the attribute, then the mapping, and treats None rather than falsiness as absence. The same `except` now logs at WARNING: the difference between an operator seeing why a balance was wrong and seeing nothing.
- **Write this test first** `tests/unit/test_the_balance_says_where_it_came_from.py::test_a_zero_balance_does_not_crash_the_broker_read`, parametrised over an object-style and a mapping-style account because the fix has two branches and one that works only for the shape the test uses is not a fix. Red on the pre-fix tree for the object-style case.
- **Verify** `python scripts/correction_register.py --id BALANCE-ZERO-RAISES`
- **Skills** `hopefx-money-precision`, `test-driven-development`
- **Full evidence** This session, 2026-09-18 — surfaced by a test asserting a real zero is not a failed lookup

#### BROKER-RATE-LIMIT-WAS-CONFIGURED-AND-INERT · Every connector constructed a rate limiter that no request path awaited, and `rate_limit_rps` changed nothing

- **Priority** P2 · **Area** Brokers
- **Measured now** the limiter is opt-in (`enable_rate_limiting`), `throttle()` awaits `acquire()`, no connector is handed an unused bucket at construction, nothing outside `brokers/base.py` builds a `RateLimiter` at all, and setting `rate_limit_rps` without opting in logs a warning that names the fix
- **Fix** `BrokerConnector.__init__` did `self.rate_limiter = RateLimiter(calls_per_second=config.get("rate_limit_rps", 10.0))`, so all ~20 connectors owned a token bucket, and `acquire()` was never awaited anywhere outside its own unit tests. The class is correct and was already tested; what was wrong is the shape of the control: a reviewer grepping for rate limiting found an armed one, `brokers/ibkr_connector.py` passed `rate_limit_rps: 10.0` into that constructor as a documented default, and `brokers/cme_comex.py` commented that the base class initialises it — three pieces of evidence that the limiter was in force, and no path that consulted it. Note what was *not* broken: `execution/async_engine.py` bounds each venue with an `asyncio.Semaphore`, `brokers/__init__.py` uses its own semaphore around requests, and `brokers/oanda_broker.py` handles 429 with Retry-After backoff. The real traffic was guarded by mechanisms that are actually called; only this one was decorative. Repaired by making it opt-in rather than by deleting it — `enable_rate_limiting()` builds the bucket from the same key, `throttle()` awaits it and is a no-op when not enabled (so no existing connector gains latency or an AttributeError), constructing a connector no longer implies a limit, and a config that sets `rate_limit_rps` on a connector that never awaits one now warns at construction with the fix in the message. The inert `rate_limit_rps` default was removed from the IBKR connector, whose requests go through ib_insync over the TWS socket. No venue calls `enable_rate_limiting()` today, and that is the intended resting state: a limiter now exists only where a path awaits it, so the absence is a choice instead of a decoy.
- **Write this test first** `tests/unit/test_brokers_base.py` and `tests/unit/test_brokers_base_retry.py`, updated to the new contract rather than deleted: a connector holds no limiter until it opts in; `throttle()` is a no-op, not an error; the configured rate still sizes the bucket (`_rate == 25.0`, `5.0`, default `10.0`); and setting the key without opting in logs exactly one warning naming `enable_rate_limiting()`. 37 and 36 tests pass in the two files. Attribution kept honest: 52 failures in the wider broker suites (`test_broker_connectors.py`, `test_ibkr_connector.py`) reproduce identically with these four files reverted to HEAD, and 34 of them were a missing `requests` in this sandbox, which installing cleared for the register's purposes.
- **Verify** `python -m pytest tests/unit/test_brokers_base.py tests/unit/test_brokers_base_retry.py tests/unit/test_broker_factory_availability.py`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** Deep pass, 2026-11-17 — repo-wide grep for `.acquire()` (zero hits in `brokers/`) against `brokers/base.py:471`, taken after the owner chose to fix the dead limiter after the factory's fail-open

#### CONNECTOR-REFUSAL-REWRITE-LEFT-ITS-OWN-TESTS-MATCHING-A-DELETED-SENTENCE · The prop-firm connectors stopped raising `FTMO API Error` / `Order placement failed`, and two tests kept asserting those phrases — passing only because the mock response never modelled the fields the new message reads

- **Priority** P2 · **Area** Testing
- **Measured now** both prop-firm refusal tests assert the surviving contract instead of the deleted sentence — status, method, URL and the venue's reason, plus an assertion that no `MagicMock` repr leaked into the message (21 connector call site(s) raise through `venue_error`) measured: 225 passed, and the 5 remaining failures in this file are the pre-existing `MT5-OANDA-POSITIONS-TESTS-STILL-EXPECT-AN-EMPTY-ANSWER-WHERE-THE-CONNECTOR-REFUSES` set, byte-identical at the branch base `7d45264`
- **Fix** `30a118e` moved every prop-firm non-2xx branch onto `venue_error()`, which builds the refusal from `request_info.method.value`, `resp.url`, `resp.status` and the body parsed for a human reason — the fix being that a 502 from an nginx front used to arrive as `Can not decode response body as JSON`. It did not move the two assertions in `tests/unit/test_mt5_connect_failure_paths.py`, which still matched the deleted sentences. The deeper half is why nobody noticed: `_ftmo_resp()` returned a bare `AsyncMock`, so `resp.text()` answered a MagicMock, `[:4000]` and `.strip()` answered MagicMocks, and the string under test was a sentence about mock object ids. Both tests were therefore green while asserting content that did not exist, and the message a real operator would see was untested. Fixed on both sides: the fixture now models `text`/`url`/`request_info.method.value` (documented as the reason they are not decoration), and each test asserts the surviving contract — the venue's reason, `HTTP 4xx`/`HTTP 401`, the method and path — plus an explicit assertion that no `MagicMock`/`AsyncMock` repr leaked into the message, which is what pins the fixture to the code. Measured: 225 passed in the file; the 5 remaining failures are the separate pre-existing set below, byte-identical at `7d45264`.
- **Write this test first** A phrase assertion survives a rewrite only if the fixture can produce the phrase. So the test to write first is the fixture: model the fields the message builder reads, run the test, and let it fail — that failure is the whole finding, and a suite that stays green through it is measuring a mock.
- **Verify** `python -m pytest tests/unit/test_mt5_connect_failure_paths.py -q --tb=short`
- **Skills** `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** This session, 2026-11-18 — found by comparing this branch against `7d45264` one test at a time, after a filtered full-unit run turned up an FTMO failure that did not exist at the base

#### DENSITY-CANNOT-REACH · The density control is stamped on every route and can reach almost nothing

- **Priority** P2 · **Area** Frontend
- **Measured now** every size reaches the token layer — 0 inline fontSize and 0 numeric spacing utilities against 106 token-reading utilities (ADR 0029/0030, 2026-11-04)
- **Fix** `PageSurface` stamps `data-density` on every route, `index.css` fully specifies three tiers across eleven tokens each, and CLAUDE.md documents it as "one table, stamped on every route". Every part of that is true and none of it reaches a pixel on most pages: the tokens the tiers redefine are consumed by 29 class usages in the whole application, against 2,871 inline `fontSize: <number>` and 1,089 numeric Tailwind spacing utilities. A literal pixel is not in the cascade, so no tier can change it. That is why the interface does not feel dense at any setting, and it is the dead-control shape: a control that exists, is documented accurately, and never runs. It is the same defect as the 3,555 colour literals, in the size dimension — and the colour side already has a codemod and a ratchet, which is the precedent for closing this one. NOT fixed by making density a user preference: that made the control settable, which is a different thing from making it effective, and shipping the control without recording this would have been shipping a second dead control on top of the first. The band ABOVE the scale is now closed. 44 sizes sat at or above 28px, beyond `--fs-hero` (26px at `ultra`), and the obvious move — a `--fs-display` tier the codemod could bulk-convert — was wrong for most of them: 31 were sizing an EMOJI, where `fontSize` is the only lever a glyph has, and each disappears when `frontend_emoji_ratchet.py` turns it into an SVG sized by `width`/`height`. 13 sized type; two of those were dead style entries left behind by the `PageShell` migration and were deleted, and the remaining 11 were converted BY HAND to `--fs-display-sm` / `--fs-display` / `--fs-display-lg`, each assigned by role. The ultra values are byte-identical to the literals they replaced, so nothing moved at the tier `densityPref` gives a person by default. Those three sizes are deliberately ABSENT from the codemod's substitution tables — a bulk rewrite sees `fontSize: 32` and cannot tell a price from an emoji — and `tests/unit/test_size_codemod_only_touches_css.py` fails if one is ever added. `python scripts/frontend_size_ratchet.py --check` prints the split on every run, so it is measured rather than remembered from this sentence; it now reads 31 glyph, 0 type.
- **Write this test first** frontend/src/test/density_is_not_a_dead_control.test.ts proves the three tiers are specified, monotonic and separated by a real margin rather than a rounding one — parsed from index.css, because the tiers live inside `@layer base`, which jsdom's CSSOM drops entirely, so a `getComputedStyle` assertion here would have been a test of jsdom's coverage rather than of the cascade. The live cascade is proved in a browser. This entry stays OPEN until the literal sizes reach the token layer; the probe counts both sides from the tree, so it closes itself and cannot be closed by assertion.
- **Verify** `python scripts/correction_register.py --id DENSITY-CANNOT-REACH`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** Measured 2026-09-15 while making density a user choice

#### E2E-TESTS-ASSERT-CONTRACTS-THAT-REFUSAL-CHANGES-REPLACED · `bec0ee7` changed 28 routes to refuse instead of reporting an unverified answer, and `tests/e2e/test_auth_billing_trading.py` still asserted the pre-change 200 — a red test that stayed unseen for a month because no runner executes the suite

- **Priority** P2 · **Area** Testing
- **Measured now** tests/e2e/test_auth_billing_trading.py → ======================== 42 passed, 1 skipped ========================
- **Fix** Two ways to make that green, and only one is honest. Relaxing the assertion to accept 503 would certify a contract nobody wrote down and would let the endpoint rot into always-refusing; deleting the test would delete the only end-to-end view of the route. The file now asserts the refusal *as the contract* — 503 with `availability: unavailable`, `measurement_status: unmeasured`, the control name, and explicitly no `methods` key leaked — and adds the positive case through the same real HTTP stack by stubbing `monetization.stripe_live.get_stripe_client`, asserting the methods arrive when Stripe answers and that `{"methods": []}` remains reachable when the answer really is empty. The route's docstring, which still promised "returns an empty list when Stripe is not configured" — the exact sentence the change invalidated — was corrected too, because that is the sentence that would tempt someone to undo the refusal.
- **Write this test first** For every route a refusal change touches, list the tests that assert its old status and make each one name the new contract in both directions before the change is considered complete.
- **Verify** `python scripts/correction_register.py --id E2E-TESTS-ASSERT-CONTRACTS-THAT-REFUSAL-CHANGES-REPLACED`
- **Skills** `verification-before-completion`, `test-driven-development`
- **Full evidence** This session, 2026-11-19 - the run that started this one: the e2e file failed with 503 where it expected 200, and a worktree at `7d45264` showed it passing, so the change was ours and the breakage was ours

#### F103/F104 · `brain/` and `news/` coverage gates could not pass

- **Priority** P2 · **Area** Tests
- **Measured now** in [run] source: ['brain', 'news'] — a package outside the source set cannot fail a coverage gate, whatever percentage the job prints
- **Fix** Done: both packages are inside `[run] source`. A package outside the source set cannot fail a coverage gate whatever percentage the job prints.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F103/F104`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 0

#### F108 · Test files that define tests and assert nothing

- **Priority** P2 · **Area** Tests
- **Measured now** all 2100 unit-test files that define a test also assert
- **Fix** Two files remain. A test that cannot fail is a measurement that cannot fail — the defining defect of this codebase, in the suite that is supposed to catch it. Give each an assertion or delete it.
- **Write this test first** The probe is the test: assert no unit-test file defines a test without asserting.
- **Verify** `python scripts/correction_register.py --id F108`
- **Skills** `hopefx-dead-controls`, `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

#### F172 · Controls without an accessible name

- **Priority** P2 · **Area** Frontend
- **Measured now** no control lacks an accessible name
- **Fix** Was deliberately UNVERIFIED: two regex attempts each produced a confident wrong answer (one said FIXED across 552 buttons, the other found 9 offending files) because a JSX opening tag cannot be bracketed by a regex — an attribute may contain `>`, and `onClick={() => nav('/x')}` ends the match at the arrow. **Measured 2026-09-13 with a parser: 138 violations across 67 files.** `eslint-plugin-jsx-a11y` is now a devDependency and `jsx-a11y/control-has-associated-label` is an ERROR in eslint.config.js, downgraded to `warn` only for the files listed in `frontend/a11y-debt.json` — so a violation in any other file fails `npm run lint` and new debt cannot arrive quietly, while the existing 67 do not wall off a codebase nobody could then adopt the rule in. **Classified 2026-09-14, and the original framing was wrong:** exactly ONE of the 138 is a button (input 108, textarea 17, div 5, td 4, th 2, button 1, option 1), and 16 are controls already labelled by a sibling `<label htmlFor>` that a static rule cannot resolve. The title said icon-only buttons, so a successor would have gone looking for buttons and found one. **Auth flow cleared 2026-09-14** — Login (3), Register (4) and Profile (4) are off the list, 138 -> 127 across 64 files. Profile's three edit-form labels were bound to nothing and its avatar upload had no name at all; Login and Register were the false-positive shape and were made resolvable with `aria-labelledby`, not with a duplicated `aria-label`. The rest is follow-up work and is not this entry.
- **Write this test first** src/test/a11y_debt_is_accurate.test.ts runs eslint and compares it to the list entry by entry. Three refusals proven by injection: a listed file with no violations left must be DELETED from the list (otherwise the entry is a standing permission), a count that ROSE inside an already-listed file (invisible to eslint, since the whole file is downgraded), and a new violating file (which eslint also errors on independently). It uses spawnSync rather than execFileSync because eslint exits non-zero on this tree's 14 pre-existing errors from other rules, and a throwing call discarded the JSON and failed with 'Command failed' — a red for the wrong reason. src/test/auth_flow_controls_have_names.test.tsx asserts the other half, which the ratchet cannot: that the names RESOLVE in a DOM. A cleared debt entry only says the rule went quiet. Red-green — the Profile assertions fail on the pre-fix tree (git stash of the three pages), while Login and Register pass on it, which is the honest split: those two were already labelled and the change made the association machine-checkable.
- **Verify** `npm run lint · npx vitest run src/test/a11y_debt_is_accurate.test.ts src/test/auth_flow_controls_have_names.test.tsx`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F173 · `/dashboard` renders no headings

- **Priority** P2 · **Area** Frontend
- **Measured now** the page renders one h1 (from PageHeader) and an h2 per section, asserted against the rendered DOM including that no level is skipped
- **Fix** Done 2026-09-13, and the finding was overstated. It said the page renders zero h1-h3. It renders one h1 — from the shared `<PageHeader>` component, which a grep of Dashboard.tsx cannot see. The real gap was the level below: all seven section titles (Live Equity Curve, Open Positions, Active Signals, Market Regime, Risk Snapshot, ML Model Accuracy, Quick Navigation) were `<span>`s carrying a `cardTitle` style, so the page offered one landmark and no way for a screen reader to move between its regions. They are `<h2>` now; `margin: 0` and the explicit size neutralise the browser defaults, so the change is semantic with no visual difference.
- **Write this test first** frontend/src/test/dashboard_heading_outline.test.tsx asserts the outline against the RENDERED DOM — one h1, an h2 per named section, and no skipped level — which is the only way to see a heading a child component contributes.
- **Verify** `cd frontend && npx vitest run src/test/dashboard_heading_outline.test.tsx`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F187 · Dashboard metrics do not drill through

- **Priority** P2 · **Area** Frontend
- **Measured now** 11 headline figures are links to the page that explains them — 5 stat tiles by `to` and 6 command-strip figures by destination table — each with a 44px minimum target and an accessible name naming the figure, its value and its destination
- **Fix** Not a defect, and this register said it was until 2026-09-13. The probe counted `onClick` in Dashboard.tsx, found one, and concluded the metrics do not drill through. They do, and did before this audit began: `StatCard` renders a react-router `<Link>` when given `to`, and all eight headline figures passed one — Balance to /wallet, Win Rate to /journal, Sharpe and Account DD to /performance, and so on. Each carries a 44px minimum target, a chevron affordance, and an `aria-label` naming the figure, its value and what the destination answers. The component's own docstring cites F187. Counting the wrong mechanism produced a confident wrong answer on a page this register called the product's front door. The six standing figures the account lives by have since moved into the command strip, which drills through by destination table (`STRIP_DESTINATIONS`) — the probe counts both sources, and its own threshold had to learn the second one.
- **Write this test first** Now covered by frontend/src/test/dashboard_heading_outline.test.tsx, which resolves the tiles by accessible name and asserts both the href and the target size.
- **Verify** `cd frontend && npx vitest run src/test/dashboard_heading_outline.test.tsx`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F199 · `_SPA_ROUTES` is hand-maintained and disagrees with `App.tsx`

- **Priority** P2 · **Area** Frontend
- **Measured now** the catch-all passes a bare page path through only when a route or mount really claims it, instead of guessing from a prefix string; and every path App.tsx declares is fetched directly in a test built on the real router registry, so a future router mounted at a bare prefix fails immediately
- **Fix** Done 2026-09-13, by testing the property instead of syncing the list. The gap between `_SPA_ROUTES` (60) and App.tsx (88) was never the defect: an unlisted path reaches the `/{full_path:path}` catch-all and still gets index.html, so the list is an optimisation. The defect was that the catch-all decided what is a server path from a hand-maintained prefix STRING — and `kyc`, `mobile` and `godmode` are both API namespaces and page names, so `/kyc` 404ed with nothing behind it. It now asks the route table: a bare page path passes through only when a route or mount really claims it. Every path App.tsx declares is fetched directly in a test built on the real router registry, so the next router mounted at a bare prefix fails immediately rather than shadowing a page silently.
- **Write this test first** tests/unit/test_every_spa_route_serves_the_app.py — extracts the routes from App.tsx rather than restating them, guards that the extraction still works before trusting what it reports, and checks the converse (that /api/ is not swallowed by the SPA).
- **Verify** `pytest tests/unit/test_every_spa_route_serves_the_app.py -q`
- **Skills** `ui-ux-pro-max`, `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F200 · `/docs` is blank in every deployment

- **Priority** P2 · **Area** Frontend
- **Measured now** the CSP admits the Swagger CDN exactly where /docs is mounted — everywhere except production, whose script-src stays 'self' and is guarded by its own test. The coupling is the invariant: a CDN allowed in production, or a docs page that still cannot load, both fail
- **Fix** Done 2026-09-13. Swagger UI fetches its JS and CSS from jsDelivr and the CSP admitted neither, so the page rendered empty with the reason visible only in the browser console. The finding said "blank in every deployment" and the difference decided the fix: `app.py` and `api/server.py` both set `docs_url=None if APP_ENV == "production"`, so in production /docs does not exist at all — it was blank in development, staging and local runs, which is where people open it. The CDN is now allowed **exactly where the page is mounted**, and production's `script-src 'self'` is untouched. Vendoring swagger-ui-dist — the usual answer — was rejected deliberately: `static/` is gitignored, so it would mean committing ~1.5 MB of vendor JavaScript to serve a page that does not exist in the environment the CSP protects.
- **Write this test first** tests/unit/test_docs_page_can_load_its_own_assets.py pins the coupling in both directions — the CDN is admitted iff the docs are mounted — plus a regression guard that production script-src stays 'self' with no unsafe-inline, so a later relaxation cannot pass as part of this fix.
- **Verify** `pytest tests/unit/test_docs_page_can_load_its_own_assets.py -q`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F201 · `/academy` advertised 15 unavailable courses as available

- **Priority** P2 · **Area** Frontend
- **Measured now** no page advertises unavailable content as available
- **Fix** Done: no page advertises unavailable content as included in a plan. That was a false statement to a paying subscriber.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F201`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F205 · A log call with more placeholders than arguments cannot emit

- **Priority** P2 · **Area** Money
- **Measured now** no money-module log call has more placeholders than arguments
- **Fix** Done across `monetization/` and `payments/`. The failing record was the one a `failure_reason` told the operator to go and read.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F205`
- **Skills** `hopefx-dead-controls`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 2

#### F209 · Two dashboards, with the nav pointing at the weaker one

- **Priority** P2 · **Area** Frontend
- **Measured now** /home redirects to /dashboard — one canonical dashboard
- **Fix** Done: `/home` redirects to `/dashboard`, so there is one canonical dashboard.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F209`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F216 · `CLAUDE.md` called `data/` legacy

- **Priority** P2 · **Area** Docs
- **Measured now** CLAUDE.md describes data/ as live runtime infrastructure, with the measured LOC and importer counts
- **Fix** Done: it now describes `data/` as live runtime infrastructure with measured LOC and importer counts. The old text sat at the top of every assistant's context and routed new tick-feed work into the wrong package.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F216`
- **Skills** `doc-freshness-review`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### F217 · Four packages owned 'market data' and no document drew the boundary

- **Priority** P2 · **Area** Docs
- **Measured now** decided in docs/decisions/0013-data-owns-streaming-data-layer-owns-access.md
- **Fix** Done: ADR 0013 decides it. It is a rule describing what the code already does, not a licence to move the 106 production importers.
- **Write this test first** n/a
- **Verify** `python scripts/adr.py --list`
- **Skills** `doc-freshness-review`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### F251 · Two gate tests passed only while a file was missing from the repo

- **Priority** P2 · **Area** Testing
- **Measured now** both unmeasured-calibration tests point _saved at a file they know is absent, and the measured-drift case points it at a report they write, so the tests no longer flip when a real calibration_report.json is committed
- **Fix** Done: each test now constructs the state it is named for. The unmeasured test patches `ml.inference_engine._saved` to a path under `tmp_path` that does not exist; the reported-not-blocking test points the absence case at a missing file and the measured-drift case at a report it writes, so both behaviours are exercised in one run regardless of what the tree contains.
- **Write this test first** Mutation-verified twice: restoring the ambient read in either test fails exactly that test while the tree still contains a real report — which is the only condition under which the original defect was observable. The 17 tests in the file pass.
- **Verify** `python3 scripts/correction_register.py --id F251`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** Found while verifying the defect sweep did not regress the ML gates. `tests/unit/test_model_quality_gate_is_wired.py` had two tests asserting that an ABSENT calibration report yields `calibration_score is None` and `unmeasured == ('calibration',)`. Neither test patched `_saved`; both called the engine directly and read whatever `ml/saved_models/calibration_report.json` happened to contain at the moment they ran. They therefore passed only while that file did not exist, and turned into false failures the moment a real report was committed with calibration_score 0.949 — no code changed, the tests inverted. Nothing caught it because CI has never run a single job (CI-GATES-NEVER-RAN, owner-blocked), so ambient-state coupling had no detector.

#### F254 · A gate test mirror copied a hand-listed set of files and went stale

- **Priority** P2 · **Area** Testing
- **Measured now** the mirror repo is seeded from every dependency-light module in ml/, so a new top-level import in verify_model.py cannot leave four gate tests failing with ModuleNotFoundError against code that works
- **Fix** Done: the fixture now copies every module in `ml/` that does not import from the package itself, so the mirror stays a few hundred bytes while tracking what the scripts under test actually import. `ml/__init__.py` is still written empty, because the real one pulls in the whole ML stack the gate does not need.
- **Write this test first** Mutation-verified: removing the derived copy block fails 18 of the file's 22 tests. The full file passes.
- **Verify** `python3 scripts/correction_register.py --id F254`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** Found verifying the sweep. `tests/unit/test_gate_d_model_accuracy_injections.py` builds a disposable repository in `tmp_path` by copying exactly three files. `ml/verify_model.py` later gained a top-level `from ml.sharpe_uncertainty import sharpe_standard_error`; nobody added that module to the copy list, so four gate tests began failing with `ModuleNotFoundError: No module named 'ml.sharpe_uncertainty'` against code that works in the real repository. Nothing caught it because CI has never run (CI-GATES-NEVER-RAN, owner-blocked) — the same blind spot that let F251 hide.

#### F258 · Three findings were open on prose; nothing could tell when they had cleared

- **Priority** P2 · **Area** Process
- **Measured now** each remaining blocker is asserted against live state rather than prose — CI executes zero steps, the campaign has zero trades, gate D fails on the annualisation convention plus reconstructed evidence — so a cleared blocker fails a test instead of ageing quietly in a list, and the stale provenance explanation is corrected in place
- **Fix** Done: the stale paragraph is replaced by a dated correction quoting gate D verbatim. A new test file makes every remaining blocker measurable against live state — zero CI steps executed, zero forward-paper trades, gate D the only red gate and red for the stated reason, and the served artifact still hashing dc7454d8b0ca. A cleared blocker now FAILS a test with a message saying so, instead of leaving an aged entry that reads as neglect.
- **Write this test first** Mutation-verified in the direction that matters, since these tests are tripwires: adding a second failing gate to the sweep fails the single-red-gate test; restoring the stale provenance sentence fails the correction test; and pointing the campaign's day count at the bar count rather than the clock fails the anti-acceleration test. The inverse direction is the point of the file — if GitHub assigns a runner, `test_ci_still_executes_zero_steps` fails and says the finding should be closed.
- **Verify** `python3 scripts/correction_register.py --id F258`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** Working the OPEN list. Three entries — CI-GATES-NEVER-RAN, F240 (forward paper) and GATES-UNOBSERVED — are blocked outside the repository, so their status could only be re-read by hand. That is how one of them went stale: GATES-UNOBSERVED explained gate D as a provenance dispute in which `advanced_oos.dc7454d8b0ca.pkl` was NOT tracked by git and the tracked `advanced_oos.pkl` hashed 900b33a9. Measured 2026-11-18 that is no longer true — the dc7454d8 file IS tracked, its bytes hash to dc7454d8b0ca…, `advanced_oos.pkl` is gone from the tree, `current.pkl` symlinks to the served artifact, and MODEL-PROVENANCE-DISAGREES is FIXED. Gate D's real causes, from its own output, are the promotion gate's hardcoded annualisation factor of 10 (0.6822 failing a 1.0 bar that sqrt(252) would put at 1.0830) and evidence that is a reconstruction rather than 600 executed trades.

#### F259 · The three remaining findings were a list, not an account of what blocks them

- **Priority** P2 · **Area** Process
- **Measured now** docs/audit/THE-THREE-REMAINING-FINDINGS.md states what each of the three blockers needs and who can supply it, and every figure it quotes — gate D's verbatim output, the OD-06 arithmetic, the ledger's evidence kind, the sweep's 17/18 — is asserted against the artifact it came from, so a stale claim fails a test instead of ageing
- **Fix** Done: `docs/audit/THE-THREE-REMAINING-FINDINGS.md` states, for each finding, exactly what it is blocked on, whether a commit can close it, and who can. It records gate D's output verbatim, the OD-06 table recomputed from the live ledger, the ledger's `reconstructed_from_oos_probabilities` kind with its `XAUUSD_40Y.csv` return source, and the one command that starts the campaign where a feed exists. A closing section states what was deliberately NOT done — no threshold lowered, OD-06 not reversed, no synthetic trade rows — because that is the distinction the document exists to protect.
- **Write this test first** The document is tested against the artifacts it quotes, so it cannot go stale the way the register's gate-D paragraph did (F258): mutation-verified five ways — misquoting gate D fails 1 test, claiming the gate is green fails 1, breaking a path the document points at fails 1 and names the path, deleting the 'not done' safety section fails 1, and flipping the ledger to `realized_paper_trades` fails with a message telling the reader to re-measure F240. The path check extracts every backticked repo file from the document rather than checking a hand-listed set, after mutation showed a hand-listed set let a broken reference through.
- **Verify** `python3 scripts/correction_register.py --id F259`
- **Skills** `verification-before-completion`, `doc-freshness-review`, `hopefx-dead-controls`
- **Full evidence** Asked to fix the remaining OPEN items for the third time, the honest answer had to be measured rather than repeated. Each of the three is blocked outside the repository, and two of them are not defects at all: `GATES-UNOBSERVED` reports gate D red because owner decision **OD-06 (2026-11-14)** chose to keep the annualisation factor at 10 and the 1.0 threshold, which makes this model fail at 0.6822 where sqrt(252) would pass it at 1.0830 — the gate is working exactly as specified, and is locked by a test that fails if the factor, the threshold or their relationship moves. `F240` is STARTED AND DELIBERATELY UNMET: 0 trades over 0 days, because its day count comes from the wall clock and it refuses to borrow the frozen CSV. `CI-GATES-NEVER-RAN` is an account state: re-measured this turn, run 44361290444 has 25 jobs, 0 steps executed and 0 with a runner_name. None of the three was written down with its blocker, its evidence and the decision that would change it, which is why 'OPEN 3' read as neglect.

#### F271 · Three probes asserted refusal messages that the source splits across literals

- **Priority** P2 · **Area** Process
- **Measured now** no probe in scripts/correction_register.py asserts a refusal message that the target source splits across string literals; the probes assert the CONDITIONS that decide behaviour (the `if` expressions) rather than the wording of the messages they raise
- **Fix** Done: the three probes now assert the CONDITIONS that decide behaviour — `if stamp > now:`, `if stamp.tzinfo is None:`, `venue_proof = state.get(...)` — rather than the wording of the messages. F271 is the register checking itself: it scans this file for the known split sentences and reports which probe still asserts one.
- **Write this test first** The probe deliberately scans for specific sentences known to be split, rather than parsing every probe's string literals: a general AST analysis of 'does this literal appear in that file' would need the target file for each probe and would re-implement each probe's logic. This is narrower and cannot fail for the wrong reason, which is the lesson the three original probes taught.
- **Verify** `python3 scripts/correction_register.py --id F271`
- **Skills** `verification-before-completion`, `doc-freshness-review`, `hopefx-dead-controls`
- **Full evidence** This register's probes check that a guard exists by searching the target source for a sentence from the message it raises. Python wraps long messages across adjacent string literals, so the sentence never appears as one substring even when the guard is present. Three probes were wrong this way in one session — F268 ('no venue proof is attached'), F269 ('not aligned to a UTC day boundary') and an earlier one — and each reported OPEN against a module that already refused the thing. That is the worst direction for this failure to take: a probe that under-reports a fix sends the next reader to build something that exists, which is the same defect as the F61 probe that could only be satisfied by deleting an alias. The hazard was already in the working notes and was recorded as a lesson rather than prevented.

#### F273 · A probe scoped to a deleted function passed by absence

- **Priority** P2 · **Area** Process
- **Measured now** every probe that scopes its search to a named function checks that the function was found; `_function_source` returns "" for a missing name, and an empty source contains no banned token, so an unchecked caller passed the guard BY ABSENCE — which is how F260 reported FIXED-ready while reading a function F269 had deleted
- **Fix** Done: `_p_f260` reads `fetch_recent_bars`, and returns OPEN when the source is empty rather than treating it as clean. F273 is the general check: it scans every probe that scopes to a named function and reports those that never test the result for emptiness.
- **Write this test first** The scan is textual over probe bodies rather than an AST analysis of control flow: a real analysis would have to prove that every path checking usage reaches an emptiness test, which is a dataflow problem. The heuristic catches the shape that occurred and cannot silently pass a probe that checks — it can only over-report, and an over-report is visible.
- **Verify** `python3 scripts/correction_register.py --id F273`
- **Skills** `verification-before-completion`, `doc-freshness-review`, `hopefx-dead-controls`
- **Full evidence** `_function_source` returns an empty string when a name is not in the file — the right contract, because the probe should report what it could not read rather than guess. But `_p_f260` called it with `fetch_last_closed_bar` and then asserted that two banned tokens were not in the result. After F269 deleted that dead function, the result was empty, an empty string contains neither token, and the guard reported clean. The probe would have gone on reporting clean forever, and the prohibition it guards — the forward campaign must never read the frozen CSV — would have had no check at all.

#### F276 · The execution paths an operator uses to close exposure were unmeasured

- **Priority** P2 · **Area** Execution
- **Measured now** the five execution paths are measured where they run: a partial close moves the position by what FILLED and reports the real exit price and P&L, a partial close of the whole position is refused so `close_position` stays the only way to close the last unit, close-all flattens and is idempotent, an unfillable limit stays OPEN rather than filling, and cancellation distinguishes pending from filled
- **Fix** Done: 13 tests measure the five paths on a connected broker with a flattened book. Measured: open 2.0 -> partial 0.5 -> closed_quantity 0.5, real exit price, real P&L; partial of the full quantity refused; close_all -> ['XAUUSD'] and flat, a second call -> []; limit @ 1.0 -> status open with no position; cancel -> True then False; cancel a FILLED order -> False with the position intact; close_position closes the last unit. 2 mutations caught.
- **Write this test first** These are pins, not fixes: the behaviour was already correct. The finding is the ABSENCE of measurement, which is why it is recorded rather than folded into F275 — the register has to distinguish 'we fixed this' from 'we can now tell if it breaks'.
- **Verify** `python3 scripts/correction_register.py --id F276`
- **Skills** `verification-before-completion`, `test-driven-development`, `hopefx-dead-controls`
- **Full evidence** The scope asks for partial close, close-all, timeout and duplicate execution to be verified. Duplicate execution had a real defect (F275) and accounting failure had one (F270). The other three had no test at the level an operator touches them: nothing asserted that a partial close moves the position by what FILLED rather than what was REQUESTED, that a partial close of the whole position is refused (so `close_position` remains the only way to close the last unit), that close-all is idempotent, or that an unfillable limit order waits instead of filling. Any change to the fill path could break one of them silently.

#### F94 · Regime detection and position sizing

- **Priority** P2 · **Area** Quant
- **Measured now** the 0.5x unknown-regime multiplier is gone from risk/, regime detection has consumers, and sizing does not depend on the regime by the recorded decision in ADR 0025 (accepted 2026-10-28)
- **Fix** The specific harm F94 named — an unrouted regime leaving every position at the 0.5x 'unknown' multiplier — is gone: no such multiplier exists in `risk/`. Regimes are consumed elsewhere (signal composition, analytics). Whether *sizing* should be regime-aware at all is a strategy question, not a defect, so this is reported as measured rather than closed. Decide it deliberately or close it.
- **Write this test first** If sizing becomes regime-aware: a test asserting the size differs between a known and an unknown regime, and that unknown is the conservative one.
- **Verify** `python scripts/correction_register.py --id F94`
- **Skills** `risk-metrics-calculation`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 3

#### GATE-UNMEASURED · The coverage gate reported a module it never measured as below the floor

- **Priority** P2 · **Area** Tests
- **Measured now** a module the gate could not measure is counted and reported apart from one below the floor, and a timeout says so rather than blaming a missing import
- **Fix** `_run_coverage` returns `(None, reason)` and the reason distinguishes a TIMEOUT from a run that produced no row. `main` printed the reason as raw output but never passed it to `_judge`, so the verdict always read *the test may not import the module, or may fail to collect*. For `run.py` that is simply wrong: it is imported by 74 resolved test files, nothing is missing, and the gate ran out of its 600s budget — a reader following the message goes looking for an import that is already there. The summary line then said `N module(s) below 80% coverage threshold` about a module whose coverage nobody knows, which is rule 2 — an unmeasured value is absent, never zero — failing inside the gate that enforces it. `Verdict` now carries `unmeasured`, a timeout says so and names the resolved test-set size as the likely cost, and the summary counts the two apart. The conflation was visible only because run.py's debt entry had to explain in prose what the gate should have said itself.
- **Write this test first** `tests/unit/test_coverage_gate_says_why_it_could_not_measure.py` — eight of its nine fail on the pre-fix tree, including one that drives `main` with a stubbed measurement and asserts the summary does not claim a figure it never took. The control that passes both ways is the genuine collection failure keeping its original advice, which is right for the case it was written for.
- **Verify** `python scripts/correction_register.py --id GATE-UNMEASURED`
- **Skills** `hopefx-dead-controls`, `test-driven-development`
- **Full evidence** Found 2026-09-14 while recording run.py as debt under ADR 0017

#### MIGRATE-OVER-CREATEALL · `alembic upgrade head` cannot run over a database built by `create_all()`

- **Priority** P2 · **Area** Persistence
- **Measured now** every migration that creates one of the 77 ORM tables checks first, so a create_all() database can be brought under migration control
- **Fix** `create_all()` is called from five places — `database/connection.py`, `database/models.py`, `cli.py` (twice), `scripts/bootstrap_dev.py` and `scripts/create_superadmin.py` — so a developer who bootstraps and then runs `alembic upgrade head` hits this, and a deployment first stood up that way can **never** be brought under migration control. Reproduced: build the schema with `Base.metadata.create_all()` (47 tables), then `alembic upgrade head` fails at `m1n2o3p4q5r6 -> n1o2p3q4r5s6` with `sqlite3.OperationalError: table trade_journal already exists`. Most migrations define a local `_tbl()` wrapper that skips an existing table for exactly this reason; three do not, and `n1o2p3q4r5s6` is simply the first one reached. The fix is to give those three the same guard their siblings already use — not to change what `create_all()` does. Recorded in docs/audit/TODO.md as 'still open, deliberately not fixed here', where nothing measured it; tracked now so it cannot be lost.
- **Write this test first** **Fixed 2026-09-13.** Both migrations now define the `_tbl()` / `_idx()` guards their siblings already use. tests/unit/test_migrations_run_over_a_create_all_database.py carries four, two of them red on the pre-fix tree: upgrade-to-head over a create_all() database, and the same run twice (an operator re-running a failed deploy). Two are controls and both earned their place — one asserts create_all() really produced the colliding table, without which the regression could pass for want of a collision; the other asserts a FRESH migration run still creates all 47 tables, because a guard computing `_existing_tables` wrongly would make every create_table a no-op and leave an empty schema behind a green run. Verified up -> down -> up as well, and the pre-existing column-level suite (test_migrated_schema_matches_models.py, 9 tests) still passes.
- **Verify** `python scripts/correction_register.py --id MIGRATE-OVER-CREATEALL`
- **Skills** `test-driven-development`, `systematic-debugging`
- **Full evidence** This session, 2026-09-13 — reproduced by execution; noted but untracked in docs/audit/TODO.md #3

#### MT5-OANDA-POSITIONS-TESTS-STILL-EXPECT-AN-EMPTY-ANSWER-WHERE-THE-CONNECTOR-REFUSES · Five tests assert `get_positions() == []` on a disconnected MT5/Oanda broker while the connectors raise `BrokerUnavailableError`; they fail at the branch base as well as at HEAD, and no gate runs them

- **Priority** P2 · **Area** Brokers
- **Measured now** no MT5/Oanda test asserts an empty answer from a connector that cannot answer, while 4 refusal site(s) raise `BrokerUnavailableError` — 'could not ask' and 'nothing open' are no longer the same result
- **Fix** The fail-closed family is consistent across thirteen connectors: `alpaca.py:307`, `ibkr_broker.py:198`, `interactive_brokers.py:265` and the rest raise `BrokerUnavailableError(“<X> get_positions: broker is not connected”)`, because an empty list from a broker that never answered is indistinguishable from a flat account — and a caller that reads `[]` believes positions were closed. `test_get_positions_not_connected` (MT5 broker, MT5 connector, Oanda) and `test_get_positions_exception` / `test_get_positions_non_200` still expect the empty answer, so five tests are red, and have been at the base commit. They are red *quietly*: no gate in `scripts/ci/` selects them, the sweep is 20/21 with a different failure, and the integration suite passes, so the only way they surface is running `tests/unit/` — which CI does, meaning this is probably red on CI too and the `CI-GATES-NEVER-RAN` finding is what hides it. Not repaired in this branch because the decision is a product one: MT5 drives a *local terminal*, so `not connected` is a normal state for a laptop and `[]` is arguable; the other thirteen connectors decided the opposite. Whichever way it goes, the pair has to agree — retarget the five to `pytest.raises(BrokerUnavailableError)` or document the exception in the connector and keep the empty answer deliberately.
- **Write this test first** Write it as a three-way assertion, not a phrase: the disconnected path either raises or returns empty, and it must never return empty *after an exception* (that is the `returns_empty_rather_than_partial` shape the other test file already pins). Then make the connector and its tests say the same thing, and confirm the pair agrees by running the file at the base commit and at HEAD — a pre-existing red and a regression need different fixes and must not be conflated.
- **Verify** `python -m pytest tests/unit/test_mt5_connect_failure_paths.py tests/unit/test_broker_connectors.py -q`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** This session, 2026-11-18 — surfaced by running `tests/unit/test_mt5_connect_failure_paths.py` at both `7d45264` and HEAD to separate this branch's fallout from the repository's

#### NETWORKX-IMPORTED-BY-THE-PRODUCT-AND-DECLARED-ONLY-VIA-TORCH · `ai/memory/knowledge_graph.py` imports `networkx` at module level, no requirements profile declared it, and the mounted `/api/ai-os/*` routes build their engine through that module

- **Priority** P2 · **Area** Config
- **Measured now** `networkx` is imported by the knowledge graph and declared in requirements-ci.lock.txt, requirements-ci.txt, requirements.txt (+1 more); Gate K still reports the three manifests consistent, so the declaration did not open a requirements/lock disagreement
- **Fix** The real shape is an accidental coupling rather than a wholly absent package: `requirements.lock:430` pins `networkx==3.7` with the comment `# via torch`, and the Dockerfile installs `requirements-cpu.txt` (CPU torch) before `requirements.txt`, so the container has it — as a transitive of an *optional* dependency. The product's own startup banner prints "PyTorch is not installed. The following ML components will be disabled", and in exactly that configuration `ai/memory/knowledge_graph.py:28`'s unconditional `import networkx` raises `ImportError`. Measured by blocking the import and walking the modules that mention it: `ai.memory.knowledge_graph` and `ai.core.unified_intelligence` fail, while `ai.hub.capabilities`, `ai.governance.gates`, `ai.core.demo_operating_system` and `ai.learning.finetune_pipeline` import fine — so the damage is one edge of the graph, but that edge is mounted: `core/router_registry.py:368` includes `api/ai_os.py`'s router at `/api/ai-os`, whose `_get_engine()` (api/ai_os.py:55) is where the exception lands, per request — measured, not inferred: with the import blocked and the router mounted on a bare FastAPI app, `GET /api/ai-os/status` and `GET /api/ai-os/agents` both answer `500 Internal Server Error`. Fixed as a declaration, not a code change: `networkx>=3.0` in `requirements.txt`'s Visualisation section, with a comment naming the importing line, so the app stops borrowing a dependency from a package it treats as optional. The floor is maintenance-driven, not security: the only API the module uses is `nx.DiGraph`, stable across 2.x and 3.x. `requirements.lock` was not hand-edited — its header forbids it (`Generated by pip-compile … Do NOT edit manually`) — and it needed no edit, since `networkx` was already pinned there. Gate K still passes (116 production packages, 299 locked, 107 CI) because rule 1 permits `# via` transitives; it never complained, which is why this sat unnoticed: the gate checks that the lock follows the manifest, not that the manifest covers what the code imports.
- **Write this test first** The test that should exist is a declaration check, not a networkx check: for every top-level third-party import in a package the app imports transitively, assert the name appears in at least one requirements profile. That is a new gate (`gate_requirements_imports_declared` or a rule added to Gate K), it needs its own can-fail evidence entry, and it will find more than one case — so it is written here as the remedy rather than attempted half-way as a one-package assertion that reads as complete.
- **Verify** `python scripts/ci/gate_k_requirements_consistency.py && python -m pytest tests/unit/test_ai_supply_chain.py tests/unit/test_ai_frameworks.py -q`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** This session, 2026-11-18 — found by finishing the sandbox install rather than assuming it: the full unit suite could not even collect `tests/unit/test_unified_intelligence.py`

#### OF-VOTER · One of three order-flow bias voters can never vote

- **Priority** P2 · **Area** Quant
- **Measured now** the advanced voter votes only when pressure (60/40 over 15 minutes) and the oscillator (+/-20) agree, abstains otherwise, and the dashboard feeds the analyzer it reads; the thresholds are recorded in ADR 0026 (accepted 2026-10-28), unbacktested
- **Fix** `OrderFlowDashboard._bias_vote_advanced` calls `self._adv.analyze(symbol)`. `AdvancedOrderFlowAnalyzer` has no `analyze` — its surface is `get_aggression_metrics`, `get_pressure_gauges`, `get_order_flow_oscillator`, `detect_delta_divergence`, `get_stacked_imbalances`, `get_volume_clusters` and `get_volume_imbalance_by_level`. Every call raises `AttributeError` into a handler that logs at WARNING and returns None, so `get_bias`'s majority is decided by two voters while reading as three. Wiring it stays a quantitative decision — choosing which of those seven methods is a directional read is a modelling choice, and picking one to make the count come out right would be inventing a signal, which is worse than declining to emit one. Two halves of it were NOT that decision and are fixed: the voter now checks for the capability and declines, warning once per process rather than raising `AttributeError` on every call; and `bias_with_quorum` plus `get_summary`'s `bias_voters` / `bias_voters_total` report how many of the three declared voters answered, so a consumer weighting this signal can see the quorum instead of reading a majority of two as a majority of three. `get_bias` is unrouted today — reachable only from `get_summary`, which nothing serves — so nothing acts on it yet.
- **Write this test first** tests/unit/test_order_flow_says_when_it_has_no_data.py carries three, all red against the pre-fix module: the voter declines without raising and warns exactly once across two calls, `bias_with_quorum` reports fewer voters than it declares, and `get_summary` carries the quorum beside the bias. The first was written as a grep for `self._adv.analyze(` and failed against the FIXED code, because the new docstring quotes the call it replaced — a text match tests how code is written, so it asserts behaviour instead.
- **Verify** `python scripts/correction_register.py --id OF-VOTER`
- **Skills** `hopefx-dead-controls`
- **Full evidence** This session, 2026-09-13 — found while covering order_flow_dashboard.py

#### REGISTER-CHECK-BUDGET-MUST-TRACK-ITS-MEASURED-RUNTIME · `tests/unit/test_correction_register_gate.py` ran `--check` with `timeout=120` and `pytest.ini` gave each test 120 s, while `--check` measures 157 s — so the gate of record reported two red tests on a tree whose register regenerated clean three times in a row, the failure being `subprocess.TimeoutExpired` rather than any disagreement

- **Priority** P2 · **Area** CI
- **Measured now** tests/unit/test_correction_register_gate.py budgets 696 s against a measured 174 s for `--check`, and states the measurement's date, sandbox and finding count beside the number so the next person re-measures rather than guesses
- **Fix** Two things were wrong and only one is fixed. The immediate one: the budget was smaller than the work, so a slow gate lied about the register. The file now derives both its subprocess timeout and each test's own marker from one measured constant written with its date, sandbox and finding count. The unfixed one: `--check` costs what its probes cost, and fifteen of them shell out to pytest. Memoizing duplicate witnesses in `scripts/correction_register.py` cut the run from 173 s to 157 s — the witnesses are 12 distinct files' worth of interpreter start-up, not test bodies — and nothing bounds the next probe that does the same. A gate whose cost grows with every finding eventually spends more time being timed than being read, and the honest shape of that fix is a fast structural pass plus a separate, explicitly-scheduled behavioural pass, not a bigger number. Recorded rather than quietly absorbed.
- **Write this test first** Parse the gate file for the `CHECK_SECONDS_MEASURED` / `CHECK_SUBPROCESS_TIMEOUT` pair and refuse if the budget is under 3x the measurement or the measurement is gone: the regression to guard against is a bare literal returning while nobody re-measures.
- **Verify** `python scripts/correction_register.py --id REGISTER-CHECK-BUDGET-MUST-TRACK-ITS-MEASURED-RUNTIME`
- **Skills** `systematic-debugging`, `hopefx-invariants`
- **Full evidence** This session, 2026-11-19 - chased from five `FF` lines I had first blamed on CPU contention and on a stale document; both were wrong for two of them, and the third reading was the right one

#### REGISTER-WITNESS-COUNTED-BLINDNESS · The register's own PYTHONPATH test failed on any tree carrying an honestly-unmeasurable owner finding

- **Priority** P2 · **Area** CI
- **Measured now** both runs are witnessed on the reason the probe prints when the import fails
- **Fix** `tests/unit/test_correction_register_gate.py::test_the_verdict_does_not_depend_on_pythonpath` compares `python scripts/correction_register.py --check` with and without `PYTHONPATH`, then refuses to accept the agreement unless a witness proves the model probes measured instead of going blind. That witness asserted `UNVERIFIED 0` in the bare run — which is not a claim about blindness, it is a claim that no finding on this tree is UNVERIFIED. Two legitimately are: `MODEL-PROVENANCE-DISAGREES` and `MODEL-166-DAYS-OLD` measure UNVERIFIED because the registry's selected entry does not describe the shipped artifact, and that is the owner decision this register exists to surface (see `docs/HOPEFX_MASTER_PROJECT_REGISTER.md` §11.1). The test was therefore red on a self-consistent tree, and the only edits that could have turned it green were edits that hid owner work — the inversion this repository calls a dead control. The witness now reads the failure mode itself: `_ml_runtime()` prints `the ML runtime could not be imported` when the import fails, and the test asserts that string appears in NEITHER run. Both runs, because the defect being watched is two environments agreeing while both are blind.
- **Write this test first** Written as the shape the repair uses, and checked before the repair: forcing `import ml.inference_engine` to raise makes `_p_meta_registry_agree()` return `UNVERIFIED · the ML runtime could not be imported (ImportError: …)`, so the asserted string is one the code really prints on failure rather than one nobody emits; and the count proxy failed identically at `7d45264`, where the register otherwise agreed with itself. A shadow `ml` package on `PYTHONPATH` is NOT a valid injection — `scripts/correction_register.py` puts `ROOT` at `sys.path[0]`, the real package wins, and the run looks clean. Proved that way and rejected.
- **Verify** `python -m pytest tests/unit/test_correction_register_gate.py::test_the_verdict_does_not_depend_on_pythonpath`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** This session, 2026-11-17 — surfaced while correcting the prose of GATES-UNOBSERVED; reproduced at `7d45264` and at `50a1c3c`

#### RESTORE-PROOF-REPORTED-A-MISSING-CLIENT-AS-AN-ABSENT-SERVER · tests/integration/test_database_restore_postgres.py skipped with “PostgreSQL not reachable” when the server was reachable and `psql` was missing, and its docstring claimed CI ran the proof that CI was skipping

- **Priority** P2 · **Area** QA
- **Measured now** the restore proof separates an absent server (skip, UNPROVEN) from an absent client (its own message, a failure under HOPEFX_REQUIRE_POSTGRES), handles the socket-only URI a hand-built psql argument list drops, and the CI job runs psql/pg_dump from the service's own postgres:16 image, prints both versions and refuses a client/server major mismatch; measured here: 3 passed with no DATABASE_URL at all, and the client-missing branch errors rather than skips when HOPEFX_REQUIRE_POSTGRES=1
- **Fix** The file's own docstring said `CI runs postgres:16 with DATABASE_URL set, so this executes there rather than being skipped`. Checked instead of believed: the `server` fixture caught `FileNotFoundError` from `psql` in the same `except` as a connection error, so a runner whose image has no `postgresql-client` skipped with a message accusing the server. The fixture now (a) takes its server from `_postgres_server.configured_server`, which finds `HOPEFX_TEST_PG_URL`/`DATABASE_URL` or starts the `pgserver` wheel, so a laptop and a sandbox run the proof too; (b) puts the client directory on `PATH` for the module, which is also what `database.backup.run_backup` needs since it copies `os.environ`; (c) sets `PGHOST` when the URI names a unix socket directory, and passes `-h <socket dir>` in `_psql` — the hand-built argument list previously read only `parsed.hostname`, so a socket URL sent the client to `/var/run/postgresql`, which is a different server or none; and (d) splits the two absences: no server anywhere is a skip that says UNPROVEN, a reachable server with no client is a failure under `HOPEFX_REQUIRE_POSTGRES=1`, the switch this job already sets to keep the Alembic chain from skipping quietly. Measured here: 3 passed with no `DATABASE_URL` in the environment at all; with the client hidden, the same 3 skip naming `psql/pg_dump`, and error with that same message once `HOPEFX_REQUIRE_POSTGRES=1`; with a URL naming a dead port they fail instead of skipping. The CI job now installs `postgresql-client-16` — pinned to the service's major because `pg_dump` refuses a newer server — and prints `psql --version` and `pg_dump --version` so a mismatch is a log line rather than a traceback. Superseded 2026-12-06: the runner image became Ubuntu 26.04, which has no `postgresql-client-16`, and the apt fallback installed client 18, whose `pg_dump` writes `SET transaction_timeout` that the postgres:16 server rejects on restore. The job now runs `psql`/`pg_dump` from the service's own `postgres:16` image and fails unless the client and server majors are equal.
- **Write this test first** The two branches are the test: a suite that skips for a missing client and a suite that skips for a missing server must not print the same sentence, because only one of them is fixed by `apt-get install`. Both were run before and after the edit rather than reasoned about, including the falsification (hide the client, set the require flag, point the URL at a dead port).
- **Verify** `python -m pytest tests/integration/test_database_restore_postgres.py tests/integration/_postgres_server.py -q -rs`
- **Skills** `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** This session, 2026-11-18 — owner decision “close psql + Redis; leave the broker ones skipped”

#### SERVER-PY-DUPLICATE-CLOSE-ROUTE-NOT-MOUNTED · api/server.py declares a second DELETE /api/v1/positions/{position_id}, and a second implementation of an order-mutating guard is how a bypass appears

- **Priority** P2 · **Area** Security
- **Measured now** api/server.py declares no second close-position, order, or account route and keeps no unused role dependency; `core/router_registry.py` still mounts nothing from `create_api_app`, and the live route table is unchanged by the deletion
- **Fix** `create_api_app` in `api/server.py` registers `DELETE /api/v1/positions/{position_id}` as a compatibility route that forwards through `Depends(trading.close_position)` and re-shapes the body to `{success, position_id}`. Production runs `python app.py`, which mounts routers via `core/router_registry.py` and never calls `create_api_app`, so the route is unreachable today — the same shape `tests/unit/test_authorized_scan_is_mounted_in_production.py` recorded for another endpoint. The matrix still enumerates it and it stays non-COVERED on purpose: the new test asserts its absence from the live route table with a regex, because a path literal in that assertion would have made the matrix read a dead route as tested. Forwarding through the canonical handler is what keeps this benign; a future edit giving the compat route its own broker call would be caught by nothing until both apps are mounted alongside each other.
- **Write this test first** Owner decision requested, with the recommendation to delete: `create_api_app`'s trading route registrars (`_register_account_routes`, `_register_order_routes`) exist to serve an entry point production does not use, so removing them removes a second guard implementation and 4 matrix rows. Keeping it costs a permanently-WEAK row and a probe (`_p_compat_close_route_surface`) that goes OPEN if `create_api_app` is ever wired into the registry. Nothing in this branch changes behaviour either way, which is why it is a question and not a fix. **Decided and executed 2026-11-18:** both registrars and their `_register_trading_routes` wrapper are deleted from `api/server.py` (46 lines), with the `_ALLOWED_SYMBOLS`/`_MAX_QTY` parsing that fed them and `_build_auth_deps`'s `require_trader`, which had no other consumer. Measured before believing it: the live route table is 1392 entries on both sides of the change, `/api/v1/status` is still served (by `api.status`), `POST /api/v1/orders` was never mounted by `app.py` at all, and the matrix dropped the three permanently-WEAK rows it existed to carry (1486 to 1483, P0 weak 20 to 19). The two bodies were worse than redundant — `place_order` took `allowed_symbols` and `max_qty` and never read them, forwarding instead to `Depends(trading.place_order)`, so the signature advertised a gate the code did not own.
- **Verify** `python -m pytest tests/unit/test_trading_route_safety_parity.py tests/integration/test_p0_routes_that_had_no_citing_test.py::TestMountedShape -q && python scripts/ci/gate_broken_imports.py`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** Blueprint 2026-11-18, Phase 5 — the same behaviour must not live in two places

#### SESSION-REVOKE-ROUTE-DECLARED-TWICE-WITH-DIFFERENT-CONTRACTS · api/platform.py declares DELETE /api/auth/sessions/{session_id} with a body and a not-found rule that the live handler in auth/router.py does not have, and is never reached

- **Priority** P2 · **Area** Testing
- **Measured now** the route is declared once, and the file that documents it is the file that serves it
- **Fix** `api/platform.py` returns a `revoked` boolean plus the session id and raises 404 for a session that belongs to someone else. `auth/router.py` answers the same path: it scopes the lookup to the token subject, returns the idempotent 200 carrying only a `message`, and raises 503 when the write fails. The auth one wins the path, and its behaviour is the defensible one - a foreign id must not be distinguishable, and a revocation that failed to persist must not read as success (which `tests/unit/test_auth_session_endpoints_fail_closed.py` already pins). What is left is the audit hazard: the dead declaration documents the opposite contract in a file whose header advertises the route, so anyone reading `api/platform.py` believes revocation 404s. Same class as the shadowed kill-switch registrar the owner closed in `0387481`; the fix is the same shape - delete the duplicate or make it delegate, and let one file own the route table.
- **Write this test first** Decide by the route table, not by reading either file: assert over the live app that the handler answering DELETE /api/auth/sessions/{anything} is auth/router's (a 200 with `message`, not a 404 and not a `revoked` key), then remove the duplicate and re-run both the fail-closed unit file and the new integration file - if a test depended on the shadowed function it will say so.
- **Verify** `python -m pytest tests/integration/test_money_and_access_boundaries.py tests/unit/test_auth_session_endpoints_fail_closed.py -q`
- **Skills** `hopefx-dead-controls`, `verification-before-completion`
- **Full evidence** This session, 2026-11-18 - discovered by writing the route-level revocation test against the app rather than against a module, and having the response body disagree with the source that looked like the handler

#### SHARED-WORKER-REAL-REDIS-PARAMETER-SKIPPED-EVERYWHERE · tests/unit/test_jobs_shared_worker_ownership.py parameterises over fakeredis and a live server, and no environment in the repository named the isolated service the live half requires, so two-worker state sharing was proven only by a mock

- **Priority** P2 · **Area** QA
- **Measured now** CI names redis://localhost:6379/9 for the shared-worker proof, a database the job's other REDIS_URL does not use; measured here against a live server: 28 passed, 0 skipped, including both parameters
- **Fix** The skip is correct and should stay: the test refuses to fall back to `REDIS_URL` because that points at wherever real positions and the order journal live, and the file deletes keys when it finishes. But the CI job that has a fresh `redis:7` service container per run never set `HOPEFX_TEST_REDIS_URL`, so the parameterisation only ever ran its mock half — and two processes sharing state is exactly what `fakeredis` cannot demonstrate. The full-suite step now exports `HOPEFX_TEST_REDIS_URL: redis://localhost:6379/9`: a dedicated database inside an ephemeral container, which is the isolation the test asks for rather than a permission to touch someone's data. Verified locally against a real `redis-server` 6.2.14: 28 passed, 0 skipped, both parameters, with the test's own pre-flight (`hopefx:ai:jobs:alice` must not already exist) and its own key-scoped cleanup. `tests/integration/test_redis.py`, which prefers a live server and falls back to fakeredis, was re-run against that server in the same session and the full integration suite was re-run with it up: 562 passed, 12 skipped, unchanged — so the live path is exercised without the suite depending on it.
- **Write this test first** A parameterisation that skips in every environment is a mock with a second name. Before changing anything, run the file with `-rs` and read which parameter is missing; after, run it again and require both.
- **Verify** `HOPEFX_TEST_REDIS_URL=redis://127.0.0.1:6379/9 python -m pytest tests/unit/test_jobs_shared_worker_ownership.py -q -rs`
- **Skills** `verification-before-completion`
- **Full evidence** This session, 2026-11-18 — the second half of the owner decision to close closable skips

#### SHELL-NO-GROW · The standard page stopped where its content stopped

- **Priority** P2 · **Area** Frontend
- **Measured now** PageShell's className carries flex-[1_0_auto], matching the .page-content it replaced
- **Fix** `PageShell` replaced `.page-content` without the one layout rule that class carried: `flex: 1 0 auto` inside `.app-shell-scroller`, which is a flex column. With no flex rule the shell took the initial `flex: 0 1 auto`, so a page shorter than the viewport ended at its content and left bare scroller beneath it. Measured at 1440x900 in a 900px scroller: /observability 540, /support 560, /transparency 701 against /portfolio 2074, /dashboard 2066 and every other unmigrated page filling. Nothing was clipped — a flex item's `min-height: auto` floors it at its content height, and /academy (1459) and /chat (2927) were measured rendering at natural height and scrolling — so this was invisible to every test and to a screenshot of a long page. The fix is `flex-[1_0_auto]` and deliberately NOT `flex-1`: that is `1 1 0%`, which index.css records as having clamped every page to the viewport and trapped taller content.
- **Write this test first** frontend/src/test/page_shell_fills_the_scroller.test.tsx — red on the pre-fix tree. jsdom computes no flex layout, so the test holds the class contract and the browser measurement is the execution proof; both are recorded.
- **Verify** `npx vitest run src/test/page_shell_fills_the_scroller.test.tsx`
- **Skills** `test-driven-development`, `verification-before-completion`
- **Full evidence** This session, 2026-09-14 — found by measuring migrated pages against legacy ones in Chromium

#### TEST-GRANT-EXPIRIES-STAMPED-FROM-A-FROZEN-CALENDAR-DATE · `tests/unit/test_device_capability_states.py` minted authorisation grants from `NOW = 2026-10-13` while `scope_verdict` compares expiry against the real clock, so two discovery tests have been red since 2026-11-12 on a file nobody edited

- **Priority** P2 · **Area** Testing
- **Measured now** tests/unit/test_device_capability_states.py → ============================== 22 passed ==============================
- **Fix** The product was right and the fixture was wrong, which is the outcome to check for before "fix the test": an authority still honoured after its expiry is the bug, and a grant built 37 days ago legitimately lapsed. `_enrol` now stamps `granted_at`/`expires_at` from the clock the decision actually consults, while the module's frozen `NOW` stays for connector-retirement windows that take an injected `now=` — the two clocks are not interchangeable and the function says so. A companion guard asserts the fixture's grant is still live *for the judging clock*, because without it a contributor who tidies the line back to `enrolled_at=NOW` sees 21 passes today and two unexplained failures next month. Falsified by re-freezing it: 3 failed, 19 passed; restored: 22 passed.
- **Write this test first** A test that mints an expiry must be checked against the clock that will judge it. Write the guard first (`test_a_fixture_grant_is_live_for_the_clock_that_judges_it`), then move the enrolment instant, and confirm the guard is what fails when the change is reverted.
- **Verify** `python scripts/correction_register.py --id TEST-GRANT-EXPIRIES-STAMPED-FROM-A-FROZEN-CALENDAR-DATE`
- **Skills** `test-driven-development`, `systematic-debugging`
- **Full evidence** This session, 2026-11-19 - surfaced by running the real-datastore tier for the first time; reproduced identically at the audit baseline `7d45264`, so it predates every recent change

#### TESTS-DEPENDING-ON-AMBIENT-APP-STATE-PASS-ONLY-IN-ORDER · `tests/unit/test_advanced_orders_report_custody.py` asserted a 409 custody refusal and got 503 when run alone, because the route's `enforce_pre_trade_gates()` reads `app_state.risk_manager` and no test in that file installed one — it had been passing on another file's leftover global state

- **Priority** P2 · **Area** Testing
- **Measured now** tests/unit/test_advanced_orders_report_custody.py → ============================== 10 passed ==============================
- **Fix** The ordering the test happened to exercise is the ordering the product wants — a route must refuse to place an order it cannot measure risk on, and it must say that *before* answering anything about custody — so the fix is not to reorder the route. `_install` now declares the precondition (a `RiskManager` on `app_state`), saves it, and restores it, so the file neither leans on a neighbour nor leaves the stand-in behind for one. The property that was being assumed silently is now a test: with the risk manager deleted, the response is 503 naming the missing manager and contains no custody answer. That case used to be the accidental one; it is now asserted, and the accidental dependency is gone in both directions.
- **Write this test first** Run any file that touches `app_state` alone before trusting its green, and assert the gate-before-handler ordering explicitly rather than inheriting it from whatever ran first.
- **Verify** `python scripts/correction_register.py --id TESTS-DEPENDING-ON-AMBIENT-APP-STATE-PASS-ONLY-IN-ORDER`
- **Skills** `systematic-debugging`, `test-driven-development`
- **Full evidence** This session, 2026-11-19 - the first failure the full unit tier produced once `-x` stopped it early; identical at `e22b3c0`, so it predates this session's changes

#### TRAINING-JOB-ORPHANS-NEVER-RECONCILED · reconcile_orphans() has no caller, so a dead-process 'running' row blocks identical retrains forever

- **Priority** P2 · **Area** ML
- **Measured now** create_job closes an identical 'running' row whose recorded pid is gone as 'abandoned' before its idempotency check (tests/unit/test_training_job_orphans_are_reconciled_on_create.py)
- **Fix** `ops/training_job_runner.py::reconcile_orphans()` marks a job left `running` by a restart as `abandoned`. RETRAIN-ROUTE-COULD-NOT-RUN-A-JOB (FIXED) says it does, but nothing calls it: the only hits are its definition and the `ops/__init__.py` re-export. `api/admin_jobs.py` has its own `_reconcile_orphans` for the admin-job store, which is a different table. So after a crash, the idempotency check on (model_name, spec_digest) keeps returning the dead job and that model cannot be retrained with the same spec without a database edit. Call it once at startup (or before `create_job`), and make the route report what it marked.
- **Write this test first** A test: a row in `running` whose pid is dead is marked `abandoned` by the startup/route path, and a second identical create_job then queues a new job instead of returning the dead one.
- **Verify** `python scripts/correction_register.py --id TRAINING-JOB-ORPHANS-NEVER-RECONCILED`
- **Skills** `test-driven-development`, `verification-before-completion`, `hopefx-dead-controls`
- **Full evidence** Consolidation 2026-11-19/20 — measured; re-confirmed on the tip 2026-11-26 with git grep

#### AFF-TIER · A level upgrade advances one tier per conversion

- **Priority** P3 · **Area** Money
- **Measured now** the affiliate is granted one tier per conversion, the highest earned tier and the gap are reported by highest_qualifying_level() and tiers_behind(), and the one-step policy is the recorded decision in ADR 0024 (accepted 2026-10-28)
- **Fix** `check_level_upgrade` walks the levels above the current one and returns the FIRST that qualifies, so an affiliate whose referral count and revenue already clear a higher tier is granted only the next one up. They earn the lower commission rate until the following conversion triggers another check — bronze to platinum is three conversions at 10%, 15% and 20% before the 25% their numbers already earned. Whether tiers should be skippable is a COMMERCIAL decision rather than a bug, and is not made here; today's behaviour is pinned by a test that must be rewritten if the policy changes. What was not a commercial decision, and is fixed: the shortfall was invisible. The method's name and signature gave a caller no way to tell 'the next step' from 'the level they qualify for', so an affiliate was under-paid by omission rather than by policy. `highest_qualifying_level()` now reports the tier the numbers earn and `tiers_behind()` the gap, so paying below it is a visible choice someone can price.
- **Write this test first** tests/unit/test_affiliate_commissions_conserve.py carries five: today's one-step policy is pinned by name, the earned tier and the gap are asserted against it, a control proves an up-to-date affiliate reports no gap, and two guard the arithmetic — that BOTH thresholds are required (`and` becoming `or` is a one-character change that raises every commission rate and would pass everything else) and that a tier is earned exactly AT its threshold. Four fail against the pre-fix module.
- **Verify** `python scripts/correction_register.py --id AFF-TIER`
- **Skills** `hopefx-money-precision`
- **Full evidence** This session, 2026-09-13 — found while covering affiliate.py

#### F175 · Emoji used as UI icons

- **Priority** P3 · **Area** Frontend
- **Measured now** no emoji remain in frontend/src
- **Fix** The plan recorded this as done for `frontend/src` — 'no source file carries emoji'. It was not: 1,389 across 145 files on 2026-09-13, concentrated exactly where icons live (PlatformConfiguration.tsx 136, SystemReliabilitySection.tsx 62, Settings.tsx 52). `ui-ux-pro-max` forbids emoji as icons and navConfig.ts already records the cost (F170): no `currentColor`, so they ignore theme, hover and disabled state; per-platform rendering; announced literally by a screen reader. Capped by a ratchet rather than closed by a 154-file codemod, which is the owner's call.
- **Write this test first** Carried by test_frontend_emoji_ratchet.py (five injections plus the exclusion test that keeps 79,148 box-drawing characters out of scope) and command_palette_follows_nav.test.tsx (the palette follows NAV_ITEMS and renders no emoji; four of its five assertions fail against the pre-fix component).
- **Verify** `python scripts/correction_register.py --id F175`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F210 · Duplicate route aliases rendering identical pages

- **Priority** P3 · **Area** Frontend
- **Measured now** 109 distinct paths, none declared twice
- **Fix** Done: 88 distinct paths, none declared twice, so breadcrumbs and active-nav agree.
- **Write this test first** n/a
- **Verify** `python scripts/correction_register.py --id F210`
- **Skills** `ui-ux-pro-max`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 6

#### F223 · Test files named after the coverage metric

- **Priority** P3 · **Area** Tests
- **Measured now** no test file is named after the coverage metric
- **Fix** **Done 2026-09-13.** A file called `*_coverage_boost.py` says what it was written for rather than what it protects. The last 39 are renamed after the behaviour they assert, derived from their own test names — `test_execution_coverage6.py` asserts stop-loss and take-profit breaches, `test_kill_switch_coverage2.py` asserts the Redis latch, `test_risk_modules_coverage.py` asserts self-trade prevention. The original finding also said these held the highest concentration of assertion-free tests; that was true when written and is not now — F108 measures it, and every unit-test file that defines a test asserts. `docs/audit/CODE_READING_FINDINGS.md` keeps the original list as the evidence, with a note that the names in it no longer exist and that `git log --follow` resolves any of them.
- **Write this test first** None — this is a rename, so the tests are their own regression: all 2,611 in the renamed files pass and the suite still collects 24,169. The coverage gate pairs a module to its tests by IMPORT as well as by filename (`_find_test_files`), which is why renaming does not orphan a module's coverage — verified rather than assumed.
- **Verify** `python scripts/correction_register.py --id F223`
- **Skills** `test-driven-development`
- **Full evidence** docs/audit/REMEDIATION_PLAN.md — Phase 5

## 4. Owner decisions — engineering must not default these

Each of these changes what something *means*, not just what it does. Picking one
silently would be engineering deciding policy. They are listed above with their
measured state; this section says what the choice is.

| | Decision | Why it is yours |
|---|---|---|
| **F95** | GitHub Actions billing | No repository change clears it. Until it is green, every gate in this file is unverified — that is the honest status, not a pessimistic one. |
| **A9** | `UNIQUE(client_order_id)`: make it live, drop it, or leave it latent | Making it live changes the money path's failure mode. Dropping it removes a stated intent. Leaving it latent is defensible and is what the code now says. |
| **F178/F98** | Which k8s tree deploys | Two ConfigMaps share the name `hopefx-config` with contradictory `HOPEFX_INVARIANT_MODE` values, so which is live depends on apply order. Engineering can add the duplicate-name test; only you can say which tree is real. |
| **F61/F107** | Whether to build the OANDA adapter now | Live OANDA is the stated next milestone. The adapter needs a practice venue to test against — guessed at, it can place the opposite side of an intended trade. |
| **MODEL-166-DAYS-OLD** | Retrain, change the limit deliberately, or run without the gate | The shipped artifact's sha-bound `trained_at` is 131 days old against the 30-day limit. **Taken 2026-11-04: retrain and register.** Fifty-eight configurations were trained after the history was backfilled to 2026-10-30 and none is promotable: the 6y/2y candidate tied its own majority baseline (0.5549 vs 0.5549) and predicted UP for every sample; the CV-selected sweep scored 0.4534 against 0.5549 with an AUC lower bound of 0.3782; a 56-scenario ablation across four horizons, both target modes and seven feature families recorded zero passes, and its best configuration (horizon 10, volatility, AUC 0.5981 with a 0.5141 lower bound) still finished 2.3 points below always-up. The block is no longer age and not a missing retrain — daily price-only features on this window do not convert ranking into accuracy above the base rate. Three paths remain, two of them yours: a feature set carrying funding/positioning/venue flow, trade-level evidence a directional classifier cannot produce, or a deliberate policy change with the reason recorded. See MASTER_OUTSTANDING §A0. |
| **DATA-STALE-HISTORY** | Where fresh daily history comes from, now that Dukascopy is local-only | Reopened on the calendar, 2026-11-30: the newest XAUUSD history ends 2026-10-30, 31 days against the 30-day limit `promote()` applies. On the same day the owner took Dukascopy out of git (personal, non-commercial licence) and named the OANDA practice feed as the commercial source, so the refresh has to come from OANDA practice candles with recorded provenance; until then the finding stays open and no model is promoted. |
| **EVIDENCE-BAR-UNREACHABLE-ON-COMMITTED-DATA** | How to produce 600 out-of-sample paper trades | Gate D wants 600 realised trades; the only scorable model's OOS window is 679 bars and a campaign holds one position for the model's 5-bar horizon, so the window cannot yield more than ~135 at any threshold. Measured at 0.55 over fs2's real OOS window: **82 trades, win rate 0.5976, P&L +1835.52**, refused on sample size alone — 7.9x short. Longer frozen history, a shorter horizon, or accepting 82 as the evidence there is are each a different claim about what the evidence means, so none is an engineering default. Lowering the threshold or moving the OOS start earlier are not options: both manufacture the number. |
| **SUPERADMIN-RISK-OVERRIDE-IS-NOT-ENFORCED** | May a live, expiring superadmin grant widen the per-position cap above config and env, and may it tighten it? | The arena lineage (`e283a479d`) made a grant widen the cap. **Taken 2026-11-29: not on the merged branch.** A stored grant is read and reported, and it changes no ceiling (`RiskManager.effective_position_cap_pct`). Re-enabling it changes the money path's limits, and ADR 0060 keeps risk sites out of self-approval, so it needs you. A tightening-only grant would be a separate decision. The diff and analysis for you to read are in the session's `E283A479D_DIFF.md`. |
| **WALLET-DEAD** | Is the fiat wallet the withdrawal ledger, or is it retired? | `WalletManager` is ~700 lines of correct, tested, exact-`Decimal` ledger with **no production consumer**, and it is the only writer of `wallet_transactions` — which AML's daily withdrawal rules and the health check both read, and therefore both read empty. Either it becomes the ledger the withdrawal path writes through, or it is retired and those two readers are repointed in the same change. Deleting it silently is the one certainly-wrong answer. See MASTER_OUTSTANDING §A20. |
| **TWOFA-SECRET-IS-PLAINTEXT-IN-THE-STORE** | Encrypt the stored TOTP secret now, dual-read with a rewrite, or accept the plaintext row with the reason recorded | `api/two_factor.py::_set_secret` computes `encrypt_totp_secret(secret)` and then persists the **plaintext** through `db_set_or_refuse`, giving the ciphertext only to `_secrets_mem`; `_get_secret` prefers the store row and decrypts it. The one-line fix is trivial and wrong to apply alone: a store half-encrypted by release order locks every enrolled account out of its second factor at once, which is a worse security outcome than the defect. Either the migration is scheduled with a dual-read window, or the plaintext row is accepted as a recorded decision. Engineering should not pick by editing code in a commit that claims to have fixed it. |


Every finding the register measures as OWNER must appear here; the test suite
checks that synchronization. `MODEL-PROVENANCE-DISAGREES` was removed from this
table on 2026-11-04, when the corrected probe (comparing `trained_at` only, against
sha-bound provenance) genuinely measured agreement — there was nothing left to
decide. It returns on 2026-11-18, not because the model changed but because the
probe stopped mislabelling: an artifact the registry cannot bind was reported
`UNVERIFIED`, which in this register means "nothing was measured", and two
readable records disagreeing is a measurement. The stale-model decision
(`MODEL-166-DAYS-OLD`) remains open beside it. `SEC-ROTATE`'s row became a measurement rather than a
decision on 2026-11-04: both credentials are recorded as rotated in
`docs/security/CREDENTIAL_ROTATIONS.toml`, and the probe reads that record, so
there is nothing left for a person to decide. `AI-SCOPE`'s row left the same way
and for the same reason: all four answers are recorded in ADR 0037 and the probe
checks them against the code answer (a) changed.

`DATA-STALE-HISTORY`'s row left on 2026-11-04 for a third reason: the data
arrived. `scripts/import_price_history.py` appended 187 bars to 2026-10-30, the
probe measures the newest bar rather than a person's promise, and the finding
closed itself — with the caveat printed in its own evidence line, that the import
names a temporary path and no vendor. Refreshing the window did not make a model
servable; `MODEL-166-DAYS-OLD` below records the two retrains that were refused on
quality after the backfill.

The reverse does not hold, deliberately: a decision can outlive the status of
the finding that surfaced it. F61/F107 measures PARTIAL and F178/F98 measures
FIXED, while "build the OANDA adapter now?" and "which k8s tree is real?" are
both still yours to answer. What is asserted is that every row names a finding
the register actually tracks, so a renamed id cannot sit here pointing at
nothing.

---

## 5. What is not in this file, and where it lives

| Not here | Where | Why |
|---|---|---|
| Why each defect was found, and what was ruled out | `docs/audit/CODE_READING_FINDINGS.md` | 9,203 lines of evidence. Summarising it would lose the reasoning that makes a fix correct. |
| Hardening items S7-xx, S13-xx | `docs/HARDENING_BACKLOG.md` | A separate programme with its own numbering, referenced from the code. |
| Specification capabilities and platform gaps | `python scripts/backlog_report.py` | Already measured, and re-measured on every run. Duplicating its output here would create a second number to keep true. |
| The four backlog groups and the constitution | `docs/ai/BACKLOG_GROUPS.md`, `docs/ai/specs/GROUP4_CONSTITUTION.md` | Constitutional scope, not defect scope. |
| Step-by-step task plans | `docs/audit/plans/` | This file says *what*; those say *how*, in bite-sized steps with their own checkboxes. |
| How the audit is conducted | The owner's Audit & Correction Plan (PDF, 2026-09-12) | Methodology: evidence levels, phases, the standard finding record. This file is its Unified Finding Register deliverable. |

### Coverage of the source documents

Every open checkbox in `docs/audit/REMEDIATION_PLAN.md` now has a probe here.
That was the last gap: an earlier version of this file tracked 27 findings and
said roughly fifty more still needed probes written.

Eight of those fifty were the AI Core section's planning items rather than
defects. They are folded into **AI-GATE**, **AI-SURFACE** and **AI-SCOPE** above
rather than listed one by one, because four of them are one scope decision wearing
four hats.

The step-by-step task checkboxes inside `docs/audit/plans/*.md` are deliberately
**not** mirrored here. Those are execution steps for work already tracked above —
"write the failing test", "run it", "commit" — and copying them would turn this
register into a task list with 200 rows and no signal. Work them in their own
plan; this file tracks the finding, not the keystrokes.

To add a finding: write a probe in `scripts/correction_register.py` and append a
`Finding(...)`. The `--check` gate then keeps the count true. A probe that cannot
honestly decide should return `UNVERIFIED` with the reason — see F172, where a
regex cannot parse JSX and two attempts produced two different confident wrong
answers.

---

## 6. Keeping this file honest

`pre-commit` runs `python scripts/correction_register.py --check`. It fails if
the headline counts in §3 disagree with what the probes measure, or if a tracked
finding is missing from the document.

To prove that gate can actually fail — the standard this repository holds every
control to:

```bash
python scripts/correction_register.py --selftest
```

It writes a deliberately wrong count into this file, confirms `--check` refuses
it, and restores the original. A gate nobody has watched fail is not a gate.
