> **Handover snapshot, written during the 2026-11 consolidation.** Figures and claims are as of that
> date and may be stale; the scripts and registers (`python scripts/backlog_report.py`,
> `docs/audit/CORRECTION_REGISTER.md`, `docs/REGISTRY.toml`) are the source of truth, not this file.
> The same owner decisions are recorded in `docs/ai/OWNER_DIRECTIVES.md` (directives 24-27 were added
> 2026-11-26). Content below is unchanged from the original.

# HOPEFX master to-do plan - one list, original programme + audit findings
Measured 2026-11-11 on claude/brave-hamilton-f9ih9s @ 71b1492. Supersedes HOPEFX_PLAN.md.

## What we are building (unchanged by the audit files)
An institutional-grade AI GOLD (XAUUSD) trading platform: reliable execution, honest risk, one durable ledger, real ML/AI (no invented
performance), AI Core as the single hub with a Presence that improves on the preserved artwork, all 60 AI domains built as software
(hardware plugged in later by the owner), secure/observable/deployable. Live trading stays NO-GO until gates + owner sign-off.

## Measured state of the original programme (repo scripts, this branch)
- Spec capabilities: 233 rows, 233 live, evidence resolves 233/233 (needs deps; scripts/backlog_report.py). 4 live rows have a single production caller to INSPECT.
- 60 AI domains: 57 partial, 3 experimental, 0 verified, 0 not implemented. 320-capability crosswalk: 320 partial, 0 verified. Spatial: 1 built / 9 partial / 6 planned.
  => "built" means code located, NOT proven running. Promotion to VERIFIED needs local-CI runtime evidence.
- Correction register: 106 findings = 103 fixed, 1 partial, 2 owner, 0 open.
- Group 2 platform gaps: 15 open (7 High). Group 3: 6 open. Group 4: 11 of 21 invariants not AVAILABLE. Docs: 797 registered, 40 unowned, 36 stale references.
- Release gates (2 Nov): G2, G9 blocked; G8, G10-G14 open; NO-GO. Model: 167 days old, 62 configs / 0 passed OOS skill; PPO beats nothing. Predictive edge = none yet.
- CI: GitHub Actions blocked by billing. Local CI baseline (full profile) still running; ruff/compile/model-verify pass so far.
- Known pre-existing red (same on untouched HEAD): package-boundary hook (5 edges: ai->scripts, ml->ai), test_leaderboard_contract,
  test_shared_candidate_serving_api (test-order pollution); doc-freshness/correction-register hooks differ because this sandbox has no frontend/node_modules.

## Audit findings (12 uploaded files), de-duplicated: ~170 distinct IDs, ~45 P0/P0-live. They collapse into the workstreams below.

## WORKSTREAMS (status: DONE-this-session / NEXT / OWNER / LATER)
WS0 Evidence and CI
  - finish local-CI baseline, fix what it reports (scanner walkers, REDIS_URL token tests, shared_candidate_serving pollution, mobile_transcript pointerEvents)   NEXT
  - run suite on 3.12 as well as 3.11; record a signed/unsigned local-ci record; use it as runtime_evidence for register rows   NEXT
  - repair or baseline the 5 package-boundary violations; make doc/correction hooks work without node_modules   NEXT
  - GitHub billing   OWNER
WS1 Order-control integrity
  - cancel never fabricates success (OMS-016/017)   DONE
  - idempotency key kept on ambiguous outcome (EXEC-005)   DONE (REST route only)
  - same for modify_order / partial_close / close-all / mobile cancel and close-all success-shaped fallbacks   NEXT
  - typed UNKNOWN outcome in OMS and adapters: OMS-002/011/ASYNC-001, OANDA-001, IBKR-001/002/EXEC-001, BINANCE-001/002, MT5-001/004, EXEC-008, CLOSE-001   NEXT
  - MT5 volume vs quantity key (UNIT-002), unit/lot rounding (UNIT-003/004)   NEXT
  - require idempotency on live routes; block retry under a new key   OWNER
WS2 Position and ledger truth
  - broker-adopted side/basis + reconcile side/entry (POS-012/013, EXEC-009, RECON-003)   DONE
  - gate new risk on unadopted_broker_positions(); outage != flat (RECON-002); SL/TP partial close; PositionTracker vs PositionManager   NEXT
  - partial-fill remainder lifecycle (EXEC-011); close_trade partial = closed (LEDGER-012/SETTLE-002)   NEXT
  - durable SQL order/fill/position ledger, atomic settlement + outbox (LEDGER-014/015/017, DB-001, FILL-008..010)   LATER (needs OWNER: SQL vs Redis truth)
  - position key model, netting vs hedging (EXEC-010, SETTLE-004)   OWNER
WS3 Risk gates and state
  - UNMEASURED != PASS in the pre-trade gate (RISK-GATE-001/002); invalid equity latches a halt (RISKSTATE-001/002/003); reconciler clears latch only after compare; RiskManagerGate checks the latch   NEXT
  - persist peak/day-open/daily P&L; per-account manager across workers (RISKSTATE-001/002)   LATER
WS4 Execution topology (blocked on one decision)
  - choose ONE canonical engine; retire the others in production   OWNER
  - one OrderIntent/Lifecycle service for REST, TradeExecutor, ExecutionEngine, SmartRouter, signal engine, mobile, copy trading, MCC (EXEC-004, ROUTE-*)   LATER
  - venue reconciler by client order ID + fills (EXEC-006/007, REC-004, OMS-006); event-bus outcome channel + owner lease (EVENT-001/002); startup readiness barrier   LATER
WS5 Account isolation and financial truth in the UI
  - GraphQL shared broker/closed trades, mobile v2, /api/performance/equity-curve, AccountRegistry broker list (authoritative capability registry), weekly report   NEXT
  - UI honesty: F-D01/04/08/17/19 (false all-clear, zero-for-missing, public figures under account labels)   NEXT
  - withdrawable balance source (BALANCE-SOURCE-SPLIT)   OWNER
WS6 Instruments, money and margin
  - one versioned instrument/quantity/currency contract; P&L multiplier/FX (PNL-001); margin (MARGIN-001..017); commission lot; paper margin   LATER (OWNER: 2% policy)
WS7 Infrastructure durability
  - Redis eviction policy + persistence (REDIS-004/005/006), Helm sidecar volume, backups (BACKUP-001..003), replay (REPLAY-*)   LATER
WS8 ML and learning (honest)
  - training cancel + CAS terminal state (ML-007), catalogue/API/Celery contracts (ML-008..011), paper-serving mismatch, calibration in the promotion gate   NEXT
  - current model (WP-1): needs real XAUUSD intraday data feed + purged OOS skill; otherwise stays refused   OWNER (data feed)
  - ONNX serving (WP-11), prune untrained components (WP-12), AI test env (WP-14)   LATER
WS9 AI Core, Presence, 60 domains, spatial
  - wire built modules to real callers (4 flagged rows + the 'no production caller' modules); move rows partial -> verified with runtime evidence   NEXT after WS0
  - PRESENCE (corrected 2026-11-11 after reading the presence audit; there is NO gold head to build):
      the presence is the owner's approved PICTURE (public/hub/ai-core-presence.webp): a luminous full-body figure in a chamber ringed by five glass
      panels (Presence, Model Route, Agents, Risk, Market) + the "AI HUB - Summon any workspace" band (ADR 0045, 2026-11-06). Blue-indigo, superadmin-only.
      The drawn head (hub/head.ts, PresenceCore, library-gold-head.png) was excluded by the owner; it still renders only in the PresenceAnywhere overlay,
      the Command-center layout and the post-summon fallback. Do not extend it.
      open: mimicking needs measured vision frames (no perception provider registered); overlay mic by design; ?presenceDemo=1 works in prod (labelled);
      16 spatial capabilities 1/9/6; WP-10 who may see it; any "improve beyond the artwork" must be ADDITIVE to the picture, prototyped and owner-approved first   OWNER/LATER
      stale guidance to fix once the owner confirms: frontend/src/hub/AGENTS.md calls library-gold-head.png "the canonical artwork"; CLAUDE.md routing rows describe
      the shaded-hologram head, head modes and surface cache as current work
  - spatial: 9 partial, 6 planned (world-model API, simulation solvers, builder)   LATER
WS10 Governance and platform gaps
  - Group 2 (7 High: acceleration invariance, egress boundary, correlation key, authority tiers 0/3, degradation order, progressive delivery, ownership register), Group 3, Group 4 invariants   LATER
  - refresh stale G0-G14 gate evidence; reconcile branches/PRs (#414, #409, #411, #396); resolve register ID collisions (EXEC-004/005, MARGIN-008)   OWNER+NEXT
  - dependency advisories: 6 pip-audit packages (ecdsa, chromadb, nltk), GitHub reports 111 on default branch   NEXT

## Order of work
1 WS0 (evidence) -> 2 WS1/WS2 remainder + WS3 (money-path, no decision needed) -> 3 WS5 + WS8 contracts -> 4 WS9 wiring/verification
-> after owner decisions: WS4, WS6, WS7 and the ledger. Every fix: failing test first, existing helpers reused (see core/side.py lesson), CLAUDE.md note, hooks run.

## Owner decisions needed (one list)
canonical engine | SQL vs Redis truth | netting vs hedging | 2% margin policy | require idempotency on live routes | branch authority (Arena not merged wholesale)
| GitHub billing | XAUUSD intraday feed | AccountSnapshot active/deprecated | toxicity dataset licence | WP-10 Presence for all roles | canonical IDs for collisions
