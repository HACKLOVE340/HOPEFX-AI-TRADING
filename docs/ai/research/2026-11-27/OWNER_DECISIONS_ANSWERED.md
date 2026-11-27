# Owner answers to the decision list (2026-11-27)

Status: a dated record (tier T3). It records the owner's answers to the first ten decisions in
[`OWNER_DECISION_LIST.md`](OWNER_DECISION_LIST.md). The answers were relayed to the platform agent by the owner's
orchestrating session on 2026-11-27; the original messages are not in the repository. Recording an answer builds
nothing and switches nothing on. Live trading stays disabled (DIR 17). Nothing here is legal advice, and where an
answer is a planning assumption it says so.

Each answer is also a numbered directive in [`docs/ai/OWNER_DIRECTIVES.md`](../../OWNER_DIRECTIVES.md)
(directives 28 to 37). Work that follows from the answers is tracked item by item in
[`docs/ai/handover/2026-11/WORK_QUEUE_PLATFORM.md`](../../handover/2026-11/WORK_QUEUE_PLATFORM.md).

## The ten answers

| Decision | Option chosen | Directive | What it unblocks now | What stays open |
|---|---|---|---|---|
| T0-01 What HOPEFX is | **A**, software and analytics vendor. First launch market: owner said "All", recorded as **all, unscoped** | 28 | Planning assumption for T0-03 drafts, T0-05 labels, T1-04 terms reading | A first market for counsel (pushed back, below). Legal confirmation of A in any market |
| T0-03 Counsel review | **C**, the repo drafts the factual tables first; one scoped counsel review judges them afterwards | 29 | Queue item 5: data map, AI Act table, retention matrix, AML facts, counsel questions, all labelled DRAFT | Engaging counsel; whether the owner already has counsel (UNVERIFIED) |
| T0-02 Anonymous routes | **B**, decide by category | 30 | Queue item 3: close or restrict the diagnostic routes; require a token on market-data and analysis routes | The 13 routes the list left to the owner by name (listed in the queue, still UNDECIDED) |
| T0-07 Durable subscription state | **A**, persist the processed Stripe webhook event ids and a trial end date | 31 | Queue item 2: a migration, a DB unique constraint on the event id, trial expiry read on the access path | `User.plan` stays the plan authority (MO:A25 item 1, unchanged). Affiliate persistence (GAP:B-04) is separate |
| T0-06 Camera data | **B**, short evidence retention of camera clips, **7 days** (planning default until counsel and the privacy impact assessment confirm), owner-only, audited, consent until revoked with a revoke button | 32 | Queue item 8: a DESIGN document only | The BUILD is gated on the privacy impact assessment (DPIA) and counsel. The 7-day figure is not final |
| T0-05 Performance claims | **B**, label every figure backtest / paper / live-verified, show counsel-approved capital-at-risk wording on the copy-trading page, hide any figure that cannot be labelled | 33 | Queue item 4: labels from data the API already has; unlabelled figures not rendered; an interim notice | Counsel-approved wording. Until then the copy-trading page shows the existing general risk warning, marked "pending counsel-approved wording" |
| T0-09 Mixamo-derived models | **A**, the owner confirms in writing that the first artifact link with the Mixamo-derived models is private | 34 | Closes the present exposure on the owner's word | The repository cannot verify the link's visibility (UNVERIFIED here). Replacing the models before anything ships stays required (DIR 19) |
| T1-02 Pinned owner account | **A**, the account `Hopefx` | 35 | Queue item 6: the protected configuration key, fail-closed when unset | That `Hopefx` exists as a superadmin with a TOTP step-up enrolled is UNVERIFIED. The value is set in the deployment environment, never in the repository |
| T1-01 Hosted CI | **A**, fix GitHub billing | 36 | Nothing for an agent: it is an owner account action | Hosted CI has never run (REG:CI-GATES-NEVER-RAN). Every "gate passes" stays local evidence until it does |
| T1-04 Intraday XAUUSD data | Owner said "any data provided": **provider-agnostic**, consistent with MO:A0 ("any key with proper route and guidance") | 37 | Queue item 7: read Twelve Data's terms; write the admission rule for any provider | This is **not a licence waiver**: each provider's display and redistribution terms must be read before its data is shown |

## The two answers the agent pushed back on

These are recorded as the owner gave them. The push-back is a question back to the owner, not a change to the
answer.

1. **T0-01 launch market "All".** Recorded as "all, unscoped". The agent did not pick a market. Counsel cannot
   judge licensing, financial-promotion rules or retail warnings without a jurisdiction, so the T0-03 drafts are
   written market-agnostic and the counsel review needs a **first market** named before it starts.
   *Open question for the owner:* which one or two markets should counsel review first?
2. **T1-04 "any data provided".** Recorded as provider-agnostic. It does not waive any provider's terms: a provider
   whose display or redistribution terms forbid showing its data to users (or to anonymous visitors, see T0-02) is
   not admitted for display, whatever its coverage. The admission rule is queue item 7.

## Tensions the answers create (open, not resolved here)

* **T0-01 A against T0-05 B.** The decision list says that for A to be true the copy-trading code "would have to
  stay off" (T0-01 option A). T0-05 B keeps copy-trading figures and the copy-trading page visible with labels and a
  notice. Both answers are recorded as given. *Open question for the owner:* is copy trading in scope for a
  software-vendor launch, or only visible as a labelled, paper-only feature?
* **T0-06 B against the list's recommendation A.** The list recommended A (no frames stored). B stores clips, which
  is biometric-adjacent data, so the DPIA comes first (T0-03) and no storage is built until it is done. The 7-day
  retention is a planning default; the list said T0-04 (account erasure per record class, unanswered) sets retention
  numbers for B.
* **T0-02 B and T1-04.** Market-data routes move behind a token in queue item 3; that also fits a data licence that
  forbids anonymous redistribution, which is still unread (queue item 7).

## Dependencies

* Queue item 5 (legal fact drafts) feeds the counsel review, which feeds T0-04, the final wording for T0-05, the
  retention figure for T0-06 and the DPIA that gates any camera storage build.
* Queue item 6 (pinned owner account) is needed before owner self-approval, kill-switch clearing and the terminal
  build (T0-08) can work at all.
* Queue item 3 lowers the anonymous-route ceiling only by real closures and recorded decisions, never by relabelling.

## Facts checked while recording (not owner answers)

* The correction register on this tip prints `200 findings · OPEN 16 · PARTIAL 2 · OWNER 3 · UNVERIFIED 2 ·
  FIXED 177` (`python scripts/correction_register.py`, run with `PATH=/tmp/ci-venv/bin:$PATH`; under a different
  interpreter the pytest-backed probes print UNVERIFIED instead). The gap analysis and the decision list stated
  198 / OPEN 15; both were corrected in the same commit as this file.
* `RECONCILE-UNKNOWN-FILL-HAS-NO-ROUTE` is FIXED (the 2FA route landed 2026-11-26 in
  `api/superadmin/fill_reconciliation.py`); `UNRECONCILED-FILL-BLOCK-BYPASSABLE` and `UNKNOWN-FILL-OPERATOR-UI` are
  OPEN beside it.
* `F198` and `F199` are not in the register's OPEN list on this tip; the gap analysis still names F198 as OPEN. That
  line was left as it is, because this record changes only the facts it was asked to change.
