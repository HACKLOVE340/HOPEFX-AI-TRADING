# 0060. Owner answers to 0059's open questions

- Status: accepted
- Date: 2026-11-12
- Accepted by: the platform owner (hacklove340), in the session of 2026-11-12,
  answering the open questions ADR 0059 and its two designs left. Recorded by
  an agent.
- Refines: ADR 0059, which stays accepted and unedited (an accepted record is
  immutable; `adr.py --check` refuses an edit), so the answers are recorded
  here rather than inside it.

## Context

ADR 0059 (same day) allowed a sandboxed superadmin terminal, governed
non-financial presence actions and owner self-approval, and left owner
decisions open in docs/security/TERMINAL_DESIGN.md §13 and
docs/security/OWNER_SELF_APPROVAL.md §10. The owner answered them, and added
three decisions about the AI Core presence work (3D placement, model
licensing, camera consent) in the same answer. Nothing here is built or
switched on.

## Options considered

- **Owner identity for self-approval: a subject pinned in deployment config**
  (the designs' recommendation). Costs: one more setting to manage; the owner
  has not yet named the account.
- **Owner identity: the superadmin role plus a fresh 2FA at the moment of
  approval** (chosen). Costs: every superadmin can self-approve, not only the
  owner — the relaxation is wider than "owner role only" wherever there is
  more than one superadmin.
- **Terminal runner on rootless Podman on the app's VPS.** Costs: shares a
  kernel with the API, broker keys and the database.
- **Terminal runner on a separate VM** (chosen). Costs: a host to provide and
  pay for; none exists in the build environment, so the terminal stays design
  only until the owner provides one.
- **Authorized scans and red-team closure honour self-approval.** Costs:
  removes the second person from two security controls. Rejected — both stay
  two-person.

## Decision

The owner's answers, 2026-11-12:

1. **Owner identity for self-approval.** Reuse the `superadmin` role plus a
   **fresh 2FA** verified at the moment of approval — not the stored session
   flag. *Caveat, recorded:* with this rule every superadmin, not only the
   owner, can self-approve. *Assistant's recommendation, not decided:*
   restrict self-approval to one named account in deployment config; the owner
   has not confirmed it.
2. **Authorized scans** (`security/authorized_scan/approvals.py`) and
   **red-team closure** (`ai/redteam/campaign.py`) **stay two-person.** They no
   longer appear as owner decisions.
3. **Terminal isolation: a separate VM.** No VM host exists in the build
   environment, so the terminal's status is **design only until the owner
   provides a host.**
4. **The 3D department world lives inside AI Core** (directive 1), not as a
   separate page or hub.
5. **Mixamo-derived models (Michelle, Xbot)** are for **private review only**.
   The owner sets the first artifact link that shows them to private. They are
   to be **replaced with clearly licensed models before anything ships.**
6. **Weekly review of `self_approved` actions:** an in-app list plus a weekly
   digest; the owner acknowledges each week; an **unacknowledged week shows a
   visible warning**.
7. **Terminal recordings are kept 1 year.** **Only the owner account, with a
   fresh 2FA, may clear the kill switch; any superadmin may trip it.**
8. **Camera consent:** stored consent with a revoke button. A **privacy and
   retention design is required before it is built.** The hard-coded
   `{ consented: true }` at
   `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx:156`
   remains a **flagged defect, not yet changed.**

Unchanged, as in 0059: live trading stays disabled until the release gates and
the owner's separate activation; offensive tooling stays out; no risk gate,
kill switch or staleness check changes.

## Consequences

Self-approval needs no new identity setting, at the price of covering every
superadmin; the weekly list and its warning are the only control on how it is
used, so they must run (a review nobody acknowledges must be visible, not
quiet). The terminal cannot be built past its design until a VM exists.
Item 7's "owner account" still needs an identity: until a named account is
configured, clearing the kill switch has no holder that differs from "any
superadmin with 2FA", which is a contradiction the build must resolve by
configuration, not by loosening. The presence's 3D world and camera features
cannot ship on the Mixamo models or on the hard-coded consent.

## Evidence

Owner answers given in conversation on 2026-11-12. Recorded in
docs/ai/OWNER_DIRECTIVES.md (directives 14, 16 and 18 to 21),
docs/security/TERMINAL_DESIGN.md, docs/security/OWNER_SELF_APPROVAL.md and
MASTER_OUTSTANDING §A26. The consent defect is quoted from the file as it is
on this branch (line 156). No runtime code ships with this record.
