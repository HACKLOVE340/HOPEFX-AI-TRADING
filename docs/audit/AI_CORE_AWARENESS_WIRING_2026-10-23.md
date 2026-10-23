# AI Core awareness wiring — inventory, 2026-10-23

Source of the trigger names: `docs/audit/AI_CORE_SPEC.md` §4 and the `awareness`
tuples in `ai/departments/__init__.py`. Source of watchers: `install_default_watchers()`
in `ai/awareness/watchers.py`, checked by running it on this commit.

A trigger is listed as **wired** only when a registered watcher observes that
condition through a read-only handler. The name mapping below is my judgement, not
something the code declares. Anything not listed as wired is **not wired**, and the
UI does not say so yet.

## Cluster A — Trading Core (spec §4)

| Department | Trigger (spec) | Registered watcher | Status |
|---|---|---|---|
| markets_execution | broker disconnect detection | `broker_connection` | wired (name mapping) |
| markets_execution | orphaned-order flagging | `orphaned-order flagging` (reads `PositionReconciler.broker_orphan_symbols()`, set on `app_state.position_reconciler`) | **wired** (2026-10-23). Reports *unavailable* when the reconciler is not running. |
| risk_compliance | live exposure vs rules | `drawdown`, `currency_exposure` | partial (no rule-set comparison) |
| risk_compliance | volatility-regime shift | `regime_shift` (research dept) | partial (watcher sits under another department) |
| research_intelligence | strategy drift vs trained regime | `regime_shift` | partial (same watcher as above; not a drift check) |
| research_intelligence | confidence calibration | `confidence calibration` (reads `calibration.gaps()`; owner thresholds 0.10 gap, 50+ resolved) | **wired** (2026-10-23). Reads in-memory history only, so an agent not yet assessed since start-up is not reported. |
| platform_engineering | commits touching security-sensitive files | — | **not wired** |
| platform_engineering | CI failure patterns | `broken_imports` is a different trigger | **not wired** |

## Cluster B — Business Operations (spec §4)

| Department | Trigger (spec) | Status |
|---|---|---|
| design | flags templated output before it ships | **not wired** |
| marketing_content | ranking drift | **not wired** |
| marketing_content | competitor moves | **not wired** |
| social_comms | engagement shifts | **not wired** |
| social_comms | sentiment spikes | **not wired** |
| corporate_finance | runway thresholds | **not wired** |
| corporate_finance | pricing impact | **not wired** |
| legal | regulatory changes | **not wired** |
| legal | renewals | **not wired** |
| client_operations | churn signals | **not wired** |
| client_operations | reconciliation gaps | **not wired** |

## Why Cluster B is not wired (owner asked to wire these; sources are still needed)

The watchers only observe through read-only handlers that already exist. No read
handler in the codebase reports ranking, engagement, sentiment, competitor moves,
regulatory changes, renewals, churn, or templated-output quality. Wiring them would
mean inventing data sources, which the owner's rule forbids ("unknown stays unknown").
Each one needs an owner decision on its source before it can be built.

## Memory

The spec's memory items for the business departments are not checked against any
read handler in this document. Memory wiring was not part of this inventory.

## Risk tiers (nine Cluster B skills)

`ToolRisk.IRREVERSIBLE` with `approval=True` on: ad_creative, email_sequences,
social_posts, investor_updates, press_response, docx_redline, support_triage,
tenant_provisioning, internal_comms. The spec gives no risk tier for any skill, so
these tiers are inferred and the spec does not verify them. **Owner decision,
2026-10-23: keep all nine as `irreversible`, approval-gated, unchanged.** The
approval gate is the conservative side of the inference, since it blocks execution
without a human.

## Changes since the first inventory (2026-10-23)

- `confidence calibration` wired to `calibration.gaps()` (read-only). Owner thresholds: 0.10 gap, 50+ resolved predictions in a 0.1-wide band.
- `orphaned-order flagging` wired to `PositionReconciler.broker_orphan_symbols()` (read-only accessor on the existing mismatch state). `init_reconciler` now sets `app_state.position_reconciler`, which the watcher reads.
- A watcher with no finding returns nothing. That is not the same as "calibrated" or "clear". The orphan watcher reports *unavailable* when the reconciler is absent.
