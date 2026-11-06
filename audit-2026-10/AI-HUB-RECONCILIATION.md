# AI Hub expansion — reconciliation into the existing registry

**Update 2026-10-13 (later the same day):** a media-depth slice has **landed** on top of the
head/voice/media checkpoint — measured media facts, `MediaError`-by-code diagnosis, real transport,
credential-aware provenance, and named kind inference. Evidence: `frontend/src/test/hub_media_depth.test.tsx`
(25 tests) plus a five-defect injection control; the `hub_media_panel_depth` row in
`docs/GATE_EVIDENCE.toml`; and the "Expansion" section appended to
`AI_HUB_HEAD_VOICE_MEDIA_IMPLEMENTATION_2026-10-13.md`. That checkpoint's own "remaining limits" list is
where the depth came from — RTSP/NVR/PTZ/detection/archives are still **not built**, and a supplied URL
still proves nothing about liveness.

**Status: registered, not implemented. None of it is my work; the baseline claims are now measured.**
Measured 2026-10-13, commit `3be67d7`, environment rebuilt via `audit-2026-10/bootstrap.sh`.

## 1. Provenance, stated plainly

The specification at `audit-2026-10/HOPEFX_INSTITUTIONAL_AI_HUB_EXPANSION_2026-10-13.md` (3 316 lines)
arrived on this branch in three commits that are **not mine**: `4564391` (first 785 lines), `aa82fc3`
(+164), `a22119a` (+3 315). Its own §3 records that it was produced from source at the pinned commit
`390e802` — my last *design* commit, before the WP-12 production work — and that it "did not launch the
full application … or execute the full test suite". Its §15 instructs the continuing agent to reconcile
into the existing backlog and **not** create a competing programme. This file is that reconciliation's
first half: what is measured, what is registered, and what is not started.

## 2. What I measured independently (the spec's own headline claims)

| Claim in the spec | My method | Result |
|---|---|---|
| 233 capability declarations | AST walk of literal `_c(...)` calls in `ai/hub/capabilities.py` | **233 — confirmed** (233 distinct declared ids, no duplicates) |
| Seven explicit consumer locators | same AST walk, keyword `consumer_evidence` | **7 — confirmed** |
| Layer split A=42 / B=38 / C=83 / D=70 | not a call-site literal: no `layer=` keyword exists in the calls | **not reproducible at the call site** — consistent with the spec's own caveat that the split is *derived* state in the module |
| 18 display kinds | not yet re-derived | **unverified by me** (the spec cites `frontend/src/hub/contracts.shared.ts`, `ai/hub/contracts.py`) |
| 120 numbered extension requirements | not yet counted | **unverified by me** (Appendices B and D) |

The file itself: 2 925 lines of source for the declaration inventory, 3 316 lines for the specification.
Not verified: any runtime behaviour, because the spec did not run the app and neither has this pass.

## 3. Registered against the existing work packages

The spec's phases (its §12) map onto work that already exists in this audit rather than sitting beside it.
"Landed" means committed **and executed** — the distinction this audit has had to make twice (X22, and the
WP-12 production commit that was type-checked only after `bootstrap.sh` existed).

| Spec phase | What it needs | Registry state |
|---|---|---|
| **E0 — Reconciliation** | Baseline IDs + extension requirements mapped to owners | **This file.** Half done: baseline claims measured (§2); the 120 extension requirements are *not* mapped yet — that needs the appendices parsed, which is the next step and is a document task, not a code task |
| **E1 — Contracts and data path** | Unified result/panel schemas; media/values/grid forwarding; malformed-payload fail-first tests | Not started. Depends on E0's mapping |
| **E2 — Golden workflows (F1/F2/F3)** | Reviewable prototype then verified implementation | **Partially pre-built:** the spec names WP-08 (panel provenance, landed `4125179`), WP-10 (tables), WP-11 (workspace), **WP-12 incident flow** — landed `03407e5`, made real `3be67d7`, verified 2026-10-13 (14 backend + 13 frontend tests). F3 = "alert to incident to recovery" is exactly WP-12 + WP-09's recovery surface |
| **E3 — Rich analytics** | Market charts, grids, distributions, scenarios, document/evidence views | Not started |
| **E4 — External and creative** | F5/F6 via declared connectors and tools | Not started. Blocked on owner decisions (§14: provider selection, entitlements) |
| **E5 — Persistence and scale** | F7 plus workspace/subscription/job load | Not started |
| **E6 — Operational acceptance** | Coverage ledger, failure injections, published limitations | Not started |

**F3 is the cheapest complete slice and it is already most of the way there:** the incident flow exists and
is verified; what F3 adds over WP-12 is the *recovery* leg (WP-09's surface) and the evidence that the two
join. That is the slice to authorize first if you want visible progress rather than a plan.

## 4. Owner decisions the spec says it is not taking (its §14)

These are yours, not an agent's: the visual-interaction prototype for any major workspace redesign; paid
connector/provider selection; retention and delivery policy; numerical service objectives; and anything
touching live trading or production release. Also flagged there and worth confirming: the Library gold head
decision is **head-only** — a static PNG is not lip-synced merely because the previous representation was
procedural — and the earlier head/voice push is described as unconfirmed, so check the branch before
building on it.

## 5. Claim boundary

Registered ≠ started. Nothing in this file asserts any Hub capability works, and no extension requirement
has been implemented or tested. What is verified in this area is exactly one thing: the WP-12 incident flow
(§3, E2), by 27 executed tests plus a typecheck. The next reconciliation step — parsing the 120 extension
requirements out of Appendices B and D into rows with owners and dependencies — is deliberately left as a
discrete task so it is done properly rather than approximated.
