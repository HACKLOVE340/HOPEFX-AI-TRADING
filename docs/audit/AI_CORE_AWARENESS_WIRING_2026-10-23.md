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
| legal | regulatory changes | `regulatory changes` (SEC Nigeria circulars RSS, 14-day window default; titles only) | **wired** (2026-10-24). Unavailable when the feed cannot be read; never reported clear. |
| legal | renewals | **not wired** |
| client_operations | churn signals | `churn signals` (paid, active accounts with no new session in 30 days; counts only) | **wired** (2026-10-24). A proxy, not a measured churn rate. The 30-day window is my default, pending your confirmation. |
| client_operations | reconciliation gaps | `reconciliation gaps` (crypto payments pending or confirming after 24 hours; counts only) | **wired** (2026-10-24). The 24-hour window is my default, pending your confirmation. |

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

## Cluster B triggers with no internal source (owner decision, 2026-10-24)

Left unwired and marked. Each needs an external provider, and the sandbox cannot
reach one. Options are a provider and an API key, to be chosen by the owner.

- design: flags templated output before it ships
- marketing_content: ranking drift, competitor moves
- social_comms: engagement shifts, sentiment spikes
- corporate_finance: runway thresholds (needs a bank or accounting feed; the handler takes cash and burn as inputs only), pricing impact
- legal: renewals (no contract store in the codebase)

The business-ops handlers in `ai/departments/business_ops.py` are pure calculations
on caller-supplied inputs. None reads a store, so none can feed a trigger.

## Candidate sources for the remaining external triggers (researched 2026-10-24)

Researched, not wired. Each needs a credential or account from the owner, and the
sandbox cannot reach the provider. Citations are from public documentation.

- **Ranking drift (own site):** Google Search Console API `searchanalytics.query`. Free, OAuth, only for properties you verify, and position is an impression-weighted average, not a rank. [1][2]
- **Competitor moves and ranks:** Google has no public rank API. A third-party SERP API is the route, and it is paid. [3][4]
- **Engagement shifts:** Meta Graph API Page and Instagram insights. Some Page insights metrics were deprecated on 15 June 2026. Instagram insights need an access token and are empty for accounts under 100 followers. [5][6]
- **Regulatory changes:** SEC Nigeria circulars RSS feed. Public, no credentials. Wired in this round. Its item links point at localhost, so they are not followed. [7][8]

Still need an owner decision before wiring: which Search Console property and which Meta page or account, and who holds the credentials.

## Sources

1. Search Console API reference, Google for Developers. https://developers.google.com/webmaster-tools/v1/searchanalytics/query
2. Keyword ranking limits and the Search Console API, Outrank. https://www.outrank.so/blog/check-your-keyword-position-using-google-api
3. Google does not publish a live keyword ranking API, SorAnk. https://www.sorank.com/blog-geo-seo/check-keyword-position-using-google-api
4. SEO ranking API options, analytics-api.com. https://analytics-api.com/seo-ranking-api/
5. Page Insights, Meta for Developers. https://developers.facebook.com/docs/graph-api/reference/insights/
6. Instagram Platform insights, Meta for Developers. https://developers.facebook.com/docs/instagram-platform/insights/
7. SEC Nigeria, Keep Track of Circulars. https://sec.gov.ng/for-investors/keep-track-of-circulars/
8. SEC Nigeria circulars RSS feed. https://sec.gov.ng/feeds/circulars.rss
