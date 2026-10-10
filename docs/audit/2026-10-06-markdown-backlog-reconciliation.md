# AI and trading backlog reconciliation

Source: `claude/add-new-skills-lys862` at
`47a3608d502a4afa52e42760f698313502231375`. This continues repair program #12.

## Document coverage and authority

The recursive GitHub tree was complete (not truncated). All **443 Markdown
files** were retrieved at this pinned revision and screened for remaining-work
markers: **89 archived documents**, and **145 skill documents/references**.
The reproducible path/SHA inventory is
`docs/audit/evidence/markdown-inventory-2026-10-06.json`. Keyword hits identify candidates;
they do not prove missing features. Living plans and recent evidence were
inspected to reconcile candidates with completed work.

`AGENTS.md`, `CLAUDE.md`, `.greptile/rules.md`, the Group 4 constitution,
Flow by Flow, TDD, dead-control and verification skills govern the repairs.
The current `AI_HUB_REMAINING_PLAN.md` explicitly supersedes historical staged
counts: the registry has **233 live, zero staged and zero planned** rows. A
registry row or successful import does not attest to production execution.
The older programme plan and remediation checkboxes retain dated test totals
and findings; those are not fresh CI results or instructions to reopen every
completed defect.

## Remaining AI and trading work

| Priority | Work | Classification and next proof |
|---|---|---|
| 1 | Model-attributed realised outcomes | The performance monitor still has no proven production `record_trade()` caller. Trace a reconciled net closed outcome to its entry model and durable identity before wiring it. Avoid fabricated zero outcomes. |
| 2 | Paper close evidence | Current PositionManager and HopeFXEngine close paths still use zero when entry notional is zero. Review validation, normalize by the correct entry basis, costs and contract multiplier, and deduplicate terminal closes. Earlier repairs preserved normal account P&L/history; deployed lifecycle remains unverified. |
| 3 | Distributed learning evidence | Single-writer leases and same-bar suppression exist. Pending shadow/drift windows need durable failover/replay proof; process-local counters are not restart continuity. Real Redis lease proof remains blocked by the local Unix-socket permission refusal. |
| 4 | Continuous-learning runtime | Recheck the scored prediction → observation → realised horizon → paired shadow evidence → registry gate path, shutdown and Redis degradation. Preserve unavailable live-feature distributions as unmeasured. Qualification must never directly activate a model. |
| 5 | AI task and agent runtime | Production graph/ToolBus wiring is repaired. Prove cancellation, deadlines, priority ageing, conflict/debate, concurrent workers, trigger ownership and restart recovery together. A caller screen is only a triage list. |
| 6 | Memory | SQL-backed tiers and governance are repaired. Prove user/session isolation, deletion/correction/provenance and restart behaviour across chat, brain chat, jobs and workers together. |
| 7 | Self-improvement | Preserve vault, sandbox, source-SHA binding, budget/kill checks and two distinct approvers. Prove finding → proposal → pending queue → two approvals → PR without disk auto-apply. |
| 8 | Response speed | Streaming, fallback deadlines and cancellation fixes exist. Measure first-token and completion latency on actual local and hosted models; exercise load, interruption, fallback and long histories. No numeric speed claim without those measurements. |
| 9 | Prediction contracts and artifacts | The prediction audit still names MA strategy-definition decision §A18, required SMC/ICT/ITS8OS OHLCV and adapters, compatible nine-feature fallback artifact and absent regime artifact. Cone input exists but influence stays gated on measured skill. Do not silently activate strategies or relabel missing artifacts as complete. |
| 10 | Genuine ML edge | No wiring repair supplies directional edge. Continue leakage-free targets/features, purged temporal validation, calibration and baseline comparisons. Investigate volatility/regime use for risk/sizing/abstention separately. Promotion/OOS thresholds stay enforced. |
| 11 | Device and UI execution | Real microphone/camera/screen permissions, voice interruption, gestures, multi-display and sustained panel workloads require browser/device execution. Personal paper charts/recent trades/performance require a deployed brokerless lifecycle check. |
| 12 | CI and final reconciliation | Restore actual runner execution, then run full backend/frontend, migrations, security, model and container checks. Reconcile living documentation from executed evidence and keep owner decisions distinct from source defects. |

## Repair completed in this continuation

`ModelPerformanceMonitor.run()` allowed duplicate loops and left `running=True`
after cancellation. A stop request also freed the running flag before the old
loop exited, permitting another evaluator. Four regression cases failed first.
The monitor now retains loop ownership until cleanup and resets state in a
`finally` block. The existing evaluation-cancellation return behaviour and all
gated recovery decisions are preserved. One old test asserted the phantom
running state; it now checks stopped state instead.

Executed command (with the scratch dependency paths documented in prior audits):

```bash
python -m pytest tests/unit/test_performance_monitor_lifecycle.py tests/unit/test_performance_recovery_contract.py tests/unit/test_performance_monitor_ext.py tests/unit/test_continuous_learning_task_lifecycle.py -q -o addopts=''
```

Result: **50 passed in 2.76s**, exit 0. The first lifecycle-only run was
**4 failed in 1.98s**, exit 1. Ruff check of the changed monitor/test files
passed. This verifies process lifecycle, not production trade ingestion or
distributed rollback. Review: self-reviewed, lower assurance.

## Broader programme, retained for later work

The repository backlog report executed against the available source snapshot.
Its report/caller/registry input files matched this branch's blob SHAs. It
reported 233/233 capability references resolving; **153 caller rows screened,
23 flagged**. The complete production tree was not hydrated locally, so caller
counts require a full-checkout rerun; none of those 23 are proven dead controls
merely because they were flagged.

The document registry reports **267 registered documents, 196 without an owner**.
Those registration counts are separate from the complete Markdown-file count.
The ranked prose lists still contain **18 platform gaps**, **6 knowledge gaps**,
and **11 of 21 constitutional invariants** not marked AVAILABLE. They cover
egress/sovereignty, authority tiers, degradation order, rollout/rollback,
maintainer assignment, correlation, incident handling, capacity/latency,
nightly E2E, routing reasons, SBOM/provenance, retention, versioning and knowledge
traceability/search. These are broader governance tasks, retained after the
current AI/trading focus rather than marked repaired by these tests.

## Current CI classification

On source head `47a3608d`, CI run **37484938131**, Tests **37484938798** and
**37484935626**, Security **37484940017**, and CodeQL **37484937995** expose
failed jobs with `runner_id: 0` and empty `steps`. No checkout/test execution
was observed. CodeQL's workflow-level success contradicts its failed,
unexecuted individual jobs and is not analysis proof. Classify this as external
pre-step execution blockage, with source tests/full CI still unverified there.
No risk, promotion, artifact or live gate was weakened; no real-money trading
was enabled. The repair programme is not complete.
