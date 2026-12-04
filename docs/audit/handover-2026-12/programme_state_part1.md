# Programme state (A, B+D, C, E)
## Owner decisions 2026-12-04 (to add to MASTER_OUTSTANDING §A at END of phase C, merge not overwrite, then doc_metrics --check)
1. Gate M stays RED/untouched until phase E reports; any change via ADR.
2. Lower timeframes: owner wants licensed multi-asset (FX+gold+crypto) minute/tick source; separate research agent shortlisting; keep M5/M15 out of my layer.
3. Weights: plan approved for full Qwen3 set (4B, 8B, 32B, 30B-A3B, ~151 GB bf16), owner volume primary, private HF repo backup; each download still needs per-run approval (directive 63) -> download nothing.
4. CI-GATES-NEVER-RAN: close only when every non-Gate-M CI job green; flag for owner confirmation.
5. Hosted planner: strictly local-only for now.
6. Dependency-security pass (167 GH vulns, 11 critical) is NEXT programme; don't start; no lock pins beyond networkx.
## Phase A
- commit 6b307fefc PUSHED; Tests run 47250410883 pending (do not push again until done; wt /tmp/wt-A): networkx in requirements-ci + lock (only networkx entries added). 3.12+3.11 collect 41261, 0 errors; 2 files 86 passed.
- gate_requirements_traceability FAIL STALE pre-existing (1490 vs 1499).
- next: doc checks, push, watch CI.
## Orchestrator correction (B2/E): B2 = AUDIT ml/mtf_features.py + docs/ai/MULTI_TIMEFRAME_DATA_CONTRACT.md with leakage tests, extend only proven gaps, no new layer. Read docs/ai/DATA_PLAN_MULTI_SYMBOL.md. Phase E: dev rows only (<2024-07-10), no direction training (NOT_RUN scope), experiments needing it -> "needs owner approval (Gate C)"; note 2026-11-29 disclosure RL 2026-11-08 scored inside frozen split. No feed wiring.
## Owner correction 2 (do at phase C, docs only): brokers (OANDA incl.) EXECUTION ONLY; data source undecided.
 (a) DATA_PLAN_MULTI_SYMBOL.md: dated 'Owner correction 2026-12-04' note at top of sections 0 and 2; mark OANDA-first wording superseded (strike/annotate, don't delete).
 (b) check MASTER_OUTSTANDING.md, DATA_AND_MODELS.md, docs/architecture/DATA_PATH.md for OANDA-as-data claim; annotate same way.
 (c) 7th decision in MASTER_OUTSTANDING §A: 'Data source undecided; brokers are execution-only; a licensed multi-asset minute/tick source is wanted; shortlist at scratchpad minute_data_shortlist.md; Tiingo is the only candidate whose text affirmatively allows ML training but its storage right ends on cancellation, so a lawyer must decide whether trained models count as stored data'.
## Phase B notes: direction training IS in harness APPROVED_TRAINING_SCOPE since 4460634a3 (owner 2026-11-29); committed ml-benchmark-direction-2026-11-29.json has 126 trials all run. ML_BENCHMARK.md lines 113/159 still say NOT_RUN (stale?). Prefix rerun (BTC/ETH only): prior BTC/ETH trials reproduce exactly (14/14); default family 126, 84 UNMEASURED.
## Phase B (wt /tmp/wt-B, LOCAL commits, not pushed until A's run 47250410883 finishes)
- b639c5c55 ndow fix + tests (v2 feature set); e96c6a766 docs+evidence v2 (no verdict change); 0cf733163 B2 mtf closed-bar audit + H1->HTF funcs.

## 2026-12-04 D progress (wt-B, NOT pushed yet; waiting on run 47250410883)
- f678c5814 D1+D2: hf_bucket_hub.HubBucketApi (fake-tested, unverified live), backup_schedule (PeriodicRunner, third-location export), Placement.locations(); hf_bucket.py analyzer finding gone.
- Next: D3 eval suite v-new (power math first), D4 BM25 baseline, D5 Qwen3-8B GGUF steps.
- run 47250410883: all gates success except Gate M failure (expected); test(3.11)/(3.12) still in progress at this note.

## Run 47250410883 (6b307fefc) FINAL — 2026-12-04
- conclusion failure. test(3.12)/(3.11): CANCELLED by 60-min job timeout ("job has exceeded the maximum execution time of 1h0m0s"); collection succeeded (networkx fix works). Reached 27% (3.12) / 21% (3.11) in ~40 min of test time. Coverage gate SKIPPED. Gate M failure (expected). All other gates success.
- Failing files seen before cancel (3.12: 9 files, 17 F; 3.11: first 4 of same). Locally on 6b307fefc (wt-A): test_code_analyzer_suppression_is_uniform::test_the_repo_is_still_clean (analyzer debt = C2), test_corpus_pins_are_current (platform_facts/document_registry pins stale -> needs re-approval by owner), test_backtest_surface_is_honest real-run (DB/sql load). Locally on wt-B also corpus_durable_registration + corpus_pins_and_licence_approver x2. calibration_*, broker_factory_availability, component_experience pass locally -> CI-env/order dependent, unverified.
- After 03:01 the log was silent 16 min (likely test_correction_register_gate subprocess tests hitting 120s timeouts) -> unverified.
- CI-GATES-NEVER-RAN stays OPEN: suite cannot finish inside 60 min; owner decision needed (shard/raise timeout). Not changed by me.
- PUSHED 7991119fd (B: b639c5c55 e96c6a766 0cf733163; D: f678c5814 7991119fd). ls-remote confirms.
- D3 committed (local) 67b20c1ce: eval v2 + power
- PUSHED 8ece7fc33 (D3 67b20c1ce, D4+D5 8ece7fc33). Phase D done. Next: phase C.
- NOTE: push of 8ece7fc33 superseded run 47276147862 (7991119fd), which was in progress -> cancelled by concurrency.

## Owner decisions batch 3 (2026-12-04, via coordinator) — record at phase C in MASTER_OUTSTANDING §A + OWNER_DIRECTIVES (next numbers after current last)
1. DUKASCOPY: owner ACCEPTS RISK of local copy for training+eval locally (named risk-acceptance under 63.3, NOT licence waiver). Still: out of git, no HF/external storage (63.7), no hosted/CI, no redistribution, provenance+validation recorded, lawyer Q open (is training a trading model non-commercial). 2026-11-30 git decision stays. No code/test change.
2. GATE C: CLOSED until one pre-registered named candidate with success criteria written first; then given once. Frozen split 2024-07-10 does not move.
3. ML TARGET: volatility first (HAR beats persistence on all 8). Direction only as pre-registered experiment under existing approved scope (APPROVED_TRAINING_SCOPE, 4460634a3). Reconcile directive 41 vs 2026-11-29 approval; fix stale NOT_RUN in ML_BENCHMARK.md ~113/159 and DATA_PLAN_MULTI_SYMBOL.md §6 only if evidence verifies direction trials ran (ml-benchmark-direction-2026-11-29.json 126 trials).
Phase E binding.
C1 in progress: format-only applied in wt-B (uncommitted), final state tar at /tmp/claude-0/c1final/final.tar; test bg bdjogm2dx comparing.
- C1 BLOCKED, nothing landed: hooks on touched files fail for reasons outside the patch: (a) pre-commit ruff (hook config, --fix) reports 117 non-safe errors (PLR2004 41, S110 13, F841 9, B017 7, ...) in the 30 patch files' FINAL state; (b) per-module coverage gate fails on touched modules (ai/authority/ladder.py 72, ai/instances/scaler.py 78, ai/observability/frontend_verify.py 51, ml/models/lstm.py 58, ml/advanced_predictor.py 80<80 rounding, news/geopolitical_risk.py TIMED OUT); (c) healer ai/redteam/capabilities.py:191; (d) detect-secrets tests/unit/test_model_gate_quality_and_identity_are_different_modes.py:106. Format-only on all 68 files: test results identical to baseline (8F/588P/5S/7E same ids). Hook ruff autofix differs from the patch for 9 files.
- C3 committed fd1003aa0 (local). C2 not attempted yet.
- C pushed f633ba264: C3 fd1003aa0, docs commit. C1 blocked, C2 not done. Next: phase E.
- E pushed f89bf9afb. Remaining: advisor, cleanup worktrees, final report.
- FINAL: head ccd88531d pushed; run 47282938993 gates all green except Gate M (expected) + Cloudflare Workers Builds failure; tests in progress (will time out). Worktrees removed.
