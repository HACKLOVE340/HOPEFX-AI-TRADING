> **Handover snapshot, written during the 2026-11 consolidation.** Figures and claims are as of that
> date and may be stale; the scripts and registers (`python scripts/backlog_report.py`,
> `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the source of truth, not this file.
> The same owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were added
> 2026-11-26). Content below is unchanged from the original.

# HOPEFX to-do plan (built from the 12 uploaded files) - 2026-11-11

Baseline: local checkout = branch claude/brave-hamilton-f9ih9s @ 6446a6e (= PR #414 head). The audits inspected main@e71fa09 and the Arena branch,
so every finding must be re-proven HERE before it is fixed. Live trading stays NO-GO. No merge of Arena (221 ahead / 1,072 behind).

## Verified present in this checkout (grep/read, not run)
- HFX-OMS-016 api/trading.py:2859  `return result or {"status": "cancelled", ...}`  (a False broker result becomes "cancelled")
- HFX-OMS-017 api/graphql_schema.py:1128  sync resolver, broker.cancel_order() not awaited, returns cancelled=True
- HFX-POS-012 execution/position_manager.py:869-870 stores "long"/"short"; :433 and :610 test side == "BUY"
- HFX-EXEC-005 api/trading.py:1896-1899  exception after _route_to_broker releases the idempotency key
- HFX-ML-010  celery_app.py:431,464 call run_online_update()/run_full_retrain(); ml/hourly_trainer.py has only _online_update/_full_retrain
- AccountRegistry core/account_registry.py:64  _SINGLE_ACCOUNT_BROKERS has 5 names; other names fall through to a paper account
- core/main_loop.py:79-80  Gatekeeper() and FIXRouter() built with no orchestrator / default gate
- HFX-UNIT-002 partly: smart_router sends "quantity" (:396,:421); mt5_broker.py:497 reads "volume" default 0.01
NOT yet checked here: everything else.

## Owner decisions that block Phase 2 (ask once, in one list)
1. Canonical production engine: core.main_loop vs PaperRunner vs HopeFXEngine vs API decision engine (retire the others).
2. Source of truth for paper/live state: durable SQL ledger vs Redis.
3. Netting vs hedging per venue (position key model).
4. 2% REST margin: intentional paper simulation or unfinished?
5. Branch authority: this session works on claude/brave-hamilton-f9ih9s; Arena is not merged wholesale. Confirm.
6. GitHub billing (CI) - until then local CI is the only evidence.
7. AccountSnapshot: active or deprecated. Toxicity dataset licence. Canonical ID for the EXEC-004/005 and MARGIN-008 collisions.

## Phase 0 - evidence baseline (in progress)
- python scripts/local_ci.py --setup (running), then --profile full on a clean tree; read failures; fix the earlier-known ones
  (scanner walkers skip .local_ci/.claude/worktrees; REDIS_URL-sensitive token-blacklist tests; shared_candidate_serving_api test-order pollution;
  mobile_transcript_passes_taps pointerEvents).
- Run the suite on 3.12 as well as 3.11 (CLAUDE.md).

## Phase 1 - targeted, test-first money-path fixes (no owner decision needed; each = failing test first, then fix, then ratchet/doc update)
1. Cancel never claims success without confirmation: OMS-016, OMS-017 (+ the same shape in mobile cancel/modify/partial-close/close-all, REST close-all success-shaped fallbacks).
   Typed outcome CONFIRMED / FAILED / UNKNOWN; await async brokers; ownership check; keep kill-switch/timeout/adapter guards.
2. Position truth: POS-012 (normalize to BUY/SELL at the boundary), POS-013 (reconcile side+entry), EXEC-009/RECON-003 (no default-long, no zero basis), RECON-002 (outage != flat).
3. Ambiguous outcomes: EXEC-005 (keep idempotency key on unknown), OMS-002/011/ASYNC-001 (exception -> UNKNOWN not REJECTED, no stuck PENDING_NEW),
   OANDA-001, IBKR-001/002/EXEC-001, BINANCE-001/002, MT5-001/004, EXEC-008 (unknown status != SUBMITTED), UNIT-002 (MT5 volume vs quantity).
4. OMS-015 safe event dispatch without partial mutation.
5. Risk gate: RISK-GATE-001/002 (UNMEASURED != PASS), RISKSTATE-001/002/003 (invalid equity latches a halt), reconciler clears latch only after compare, RiskManagerGate checks the latch.
6. Closing: CLOSE-001 (close by position reference), SL/TP monitor partial-close handling, PositionTracker vs PositionManager contract in HopeFXEngine.
7. Isolation: GraphQL shared broker/closed-trades, mobile v2, /api/performance/equity-curve, AccountRegistry broker list (authoritative capability registry; unknown names refuse).
8. ML: ML-007 cooperative cancel + CAS terminal state, ML-008/009/010/011, paper-serving mismatch, EMA fallback confidence 0.60 > 0.58 threshold.
9. UI honesty: F-D01/04/08/17/19 (candidate P0): no false all-clear, no zero-for-missing, no cross-population fallback.

## Phase 2 - architecture (needs the owner decisions above; design + approval before code)
- One OrderIntent/Lifecycle service used by REST, TradeExecutor, ExecutionEngine, SmartRouter, signal engine, mobile, copy trading, MCC (EXEC-004, ROUTE-001/002).
- Durable SQL order/fill/position ledger + atomic settlement with outbox (LEDGER-014/015/017, DB-001, FILL-008..010, SETTLE-*).
- Venue reconciler by client order ID and fills (EXEC-006/007, REC-004, OMS-006); partial-fill remainder lifecycle (EXEC-011).
- Redis durability (REDIS-004 allkeys-lru, REDIS-006 Helm sidecar, BACKUP-001..003).
- Instrument/quantity/currency contract (QTY, UNIT, PNL-001, MARGIN-001..017, INST-*); position key model (EXEC-010, SETTLE-004).
- Event bus: separate outcome channel (EVENT-001), single execution-owner lease (EVENT-002), engine topology cleanup.

## Phase 3 - AI Core / Presence / spatial, governance
- 60-domain and 16-capability registers, Presence improvements beyond preserved artwork (owner rule: build from the app's own tokens/components; prototype + approval before UI).
- Refresh stale G0-G14 gate evidence; reconcile branches/PRs (#414, #409, #411, #396); resolve register ID collisions.

## Rules to carry
Read-only AI by default; no live trading; never weaken a gate; documentation ships with every push; never delete a finding (link corrected_by/superseded_by).
