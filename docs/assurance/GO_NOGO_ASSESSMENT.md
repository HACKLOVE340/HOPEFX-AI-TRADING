# GO / NO-GO assessment

## Verdict: **NO-GO**

The default, and the assessment this branch earns. Three reasons, in order of weight.

1. **The disciplines that decide whether a trading platform may hold money are unrun.** No
   live broker reconciliation, no real PostgreSQL or Redis tier, no load, soak or chaos
   testing, no restore rehearsal, no browser acceptance, no SLO or alert-delivery test. See
   `PRODUCTION_READINESS_EVIDENCE_MATRIX.md`: G2, G6, G10, G11 and G13 are not passable today,
   and G14 is blocked on dependency remediation that needs an owner decision.
2. **Model-accuracy evidence does not exist in a form the gate accepts.** `ml/verify_model.py`
   is red on a missing trade-evidence file, and nothing in this branch can manufacture one.
   `--ci-quarantine` was deliberately **not** wired into the sweep to make the gate read green.
3. **A large part of the test base cannot fail.**
   890 vacuous assertions and 81 status-range-accepting ones across
   1807 audited modules. Route-truthfulness findings still open: 0 —
   every one on the money or safety path was repaired in this programme, and a ratchet now
   keeps that at zero. A green dashboard over the rest of that base is not proof.

## What *is* demonstrated on this branch

- **Money-path durability.** Wherever a record crosses a boundary (transfers, withdrawals,
  payment methods, 2FA enrolment, marketplace cancellation), a write that does not land is a
  refusal, and each repair ships a positive control showing the working path is unchanged.
- **Truthful degradation.** Thirty-odd route handlers that reported an outcome they had not
  verified now refuse; the sweep plus ratchet make the pattern unmergeable going forward.
- **Authorization.** The 2FA claim no longer doubles as an owner policy decision, the
  superadmin development hatch is loud, and the nuclear controls report the venue rather than
  their own flag.
- **Traceability.** 1482 requirements indexed; routes COVERED 598, P0 WEAK 0, P0 ABSENT 0, regenerated on the branch.

## What must happen before a GO is discussable

| # | action | owner |
|---|---|---|
| 1 | A CI runner that executes the workflows, so gate results are reproducible by a third party (`CI-GATES-NEVER-RAN`) | repo owner |
| 2 | Trade-evidence dataset for the promoted model, licensed for the repository (`MODEL-PROVENANCE-DISAGREES`, `F95`) | repo owner |
| 3 | Sandbox credentials for one venue, and a decision on which venue is contractually live | repo owner |
| 4 | A remediation plan for the 144 dependency advisories, or a written acceptance | repo owner |
| 5 | A real PostgreSQL/Redis tier in the gate sweep: migration upgrade + rollback, isolation, failover | engineering |
| 6 | Work the weak-test register down: extend assertions in the top files rather than deleting them | engineering |
| 7 | Wire or remove the marketplace purchase record — the page is now honest about an empty store, and the store is empty because nothing writes it | engineering + owner |
| 8 | Frontend fallbacks that render an unavailable value as zero (e.g. `?? 0` in `Affiliate.tsx`) | engineering |

Live trading remains disabled until separate explicit authorization. Nothing in this directory
grants it, and no test result in this branch is a reason to.

