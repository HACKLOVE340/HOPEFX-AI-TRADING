# Camera evidence retention: design only (2026-11-27)

Status: a dated design record (tier T3). **Nothing here is built, and nothing may be built before the gate in the
last section is passed.** Not legal advice. Live trading stays disabled (DIR 17).

Owner decision T0-06 option B (directive 32): short retention of camera evidence clips, **7 days** as a planning
default until counsel and the privacy impact assessment (DPIA) confirm it; owner-only; audited; consent until
revoked, with a revoke button. Directive 20 (stored consent, revoke button, design before build) and directive 23
(an incident view binding map and camera views, superadmin only) stand.

## Today (measured on the tree this was written on)

* **Consent store.** `ai/privacy/consent.py` keeps grants in `_MemoryStore` (`_STORE = _MemoryStore()`), keyed by
  operator then sensor, behind a lock. `set_store()` can replace it, but no durable store exists in the repository,
  so every grant and revocation is lost on restart.
* **The `consented: true` literal.** `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx:161`
  passes `{ consented: true }` to a client triage call; the comment at lines 156-160 says it is not a consent grant
  and not a check. DEC 8 flagged it as a defect; whether it counts as one is open (decision list T0-06).
* **Mock camera tiles.** Removed from the presence-world prototype's incident view by the presence queue
  (`d947b35eb`, "rebuild and store the page with the camera tiles removed"). No production camera tile was found by
  this design's search of `frontend/src` (camera references are in the presence hub, two-factor and profile pages,
  and the visual-intelligence workspace).
* **Storage.** No camera frame or clip is stored anywhere in the code found.

## What must be removed or replaced first

1. The `consented: true` literal at `VisualIntelligenceWorkspaces.tsx:161`: replace with a read of the stored
   consent state, so the client never asserts consent on the user's behalf.
2. Any mock camera tile in a production view (none found today; the prototype's were removed). A view shows only
   real feeds the stored consent covers, or an honest empty state.
3. The process-memory consent default for any deployment that stores clips: storage must refuse to start without a
   durable consent store installed through `set_store()`.

## Design

### Consent (stored, revocable)

* A durable store behind the existing `ai/privacy/consent.py` interface (`read`, `write`, `sensors`): one row per
  (operator, sensor) with granted-at, revoked-at, the consent text version shown, and who recorded it. Written
  through an Alembic migration; rows are never deleted (a revocation is a new state, kept for the audit).
* Consent lasts until revoked. A **revoke button** in the camera surface calls a route that records the revocation
  and stops capture within the same request.
* Revocation also deletes the clips captured under that grant, unless an open incident hold applies (a hold is a
  counsel question, not a default).
* No consent, unreadable consent or a store that cannot be reached: capture is refused (fail closed).

### Retention (7 days, automatic deletion, audited)

* Each clip records captured-at, sensor, operator, size, a content hash and an expiry of captured-at + 7 days. The
  7 days is one constant with the DPIA as its source; it is not configurable by an environment variable a
  deployment default could raise.
* A scheduled job deletes expired clips (bytes and row), and writes one audit entry per deletion run (count, oldest
  remaining, failures). A failed deletion is retried and alerted; it never extends the expiry.
* Clips are encrypted at rest; the key is not stored beside the clips.

### Access (owner only, audited)

* Only the pinned owner account (`security/owner_account.py`, directive 35) may list, view or export clips, with a
  fresh TOTP step-up per viewing session. Any other role, including other superadmins, is refused.
* Every list, view, export and deletion is an audit-log entry (`audit_log`, hash chained).
* Clips are never sent to a hosted AI vendor or any third party; on-host processing only.

## Threat model (STRIDE, short)

| Threat | Example | Control in this design |
|---|---|---|
| Spoofing | another superadmin views clips | pinned owner only, fresh TOTP |
| Tampering | a clip or its expiry is altered | content hash, append-only audit, expiry not editable |
| Repudiation | a viewing is denied | audit entry per view and export |
| Information disclosure | clips leak through backups, logs or a vendor | encryption at rest, no vendor egress, backups follow the same 7-day rule (counsel question) |
| Denial of service | disk fills with clips | size cap per day, capture refused when full |
| Elevation of privilege | consent asserted by the client | server-side consent read only; the literal removed |

## Tests required before any build is merged (each failing first)

1. Capture refused with no consent, revoked consent, or an unreachable consent store.
2. Consent survives a restart (durable store) and a revocation stops capture in the same request.
3. A clip older than 7 days is deleted by the job, and the deletion is audited.
4. Only the pinned owner with a fresh TOTP can view; every other role and an unpinned deployment are refused.
5. No code path sends clip bytes off the host (static test on imports and an egress check).
6. The client no longer sends `consented: true`.

## The gate before any storage is built

1. The DPIA is done (decision list T0-03; facts in `legal-fact-drafts/personal_data_map.md`).
2. Counsel confirms or replaces the 7-day period, the lawful basis and the owner-only access, for the market the
   owner names first (directive 28: "all, unscoped"; counsel question 11).
3. The owner approves this design and a flow prototype of the consent and revoke screens (directive 5).

Until all three are recorded, camera features stay live-view only with no storage.
