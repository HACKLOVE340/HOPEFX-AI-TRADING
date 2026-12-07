# Owner self-approval — design

- State: **draft design. One site implements it (row 15, Community grants,
  directive 109, 2026-12-07); every other site below still refuses
  self-approval today.**
- Decision: [ADR 0059](../decisions/0059-a-sandboxed-superadmin-terminal-presence-actions-and-owner-self-approval.md)
  and [owner directive 16](../ai/OWNER_DIRECTIVES.md), 2026-11-12.
- Rule, in the owner's words: the "approver must differ from the proposer"
  rule is relaxed for the **owner role**: the owner may approve what the owner
  (or the presence acting for the owner) proposed. The self-approval still
  requires the owner's 2FA, is recorded with an explicit `self_approved`
  marker, and appears in the audit log and in a weekly review list. It does
  not apply to anyone other than the owner role.
- Not changed: financial and live-trading approvals keep two people; live
  trading stays disabled until the release gates and the owner's activation;
  risk gates, the kill switch and staleness checks are untouched.

Paths in **bold** are proposed; paths in code spans exist today.

## 1. Where "approver ≠ proposer" is enforced today

Found with `grep` over `ai/`, `api/`, `ml/`, `core/`, `security/`,
`invariants/` on 2026-11-12 (branch claude/brave-hamilton-f9ih9s). Thirteen
separation-of-duties sites were found then; row 14 was added on 2026-11-25,
when its creator-only approval was found and fixed. Then the near-misses that
look similar and are not approvals.

### 1a. Separation-of-duties sites (15)

| # | Site | What it guards | Today | Verdict |
|---|---|---|---|---|
| 1 | `ai/automation/plan.py:155` `GovernedActionRunner.approve` | Computer/browser/RPA action plans; approval bound to `plan.digest()` | Refuses approver == proposer | **Honour** — this is the presence's action path (directive 15); plans are non-financial by validation (trading words refused) |
| 2 | `ai/agent/registry.py:241` `AgentRegistry.approve` | Approving an AgentSpec | Refuses approver == spec owner | **Honour, restricted** — only for specs whose tools are all `read_only` or the new non-financial write tier; a spec listing any `paper_trading` / `live_trading` / `irreversible` tool keeps two people |
| 3 | `ai/improvement/proposal.py:312` | DETECTED→APPROVED for AI improvement proposals | Human, not the proposer, with evaluation evidence | **Honour** — the vault floor, keyword and intent checks and the evaluation-evidence requirement all stay |
| 4 | `ai/skills_learning/skills.py:192` | Approving a learned skill | Approver ≠ proposer | **Honour, restricted** — not for a skill whose declared permissions include any trading tier |
| 5 | `ai/discovery/queue.py:180` | Classifying a discovered technology | Reviewer ≠ submitter | **Honour** — installs and fetches nothing |
| 6 | `ai/memory/procedural.py:101` | Verifying a stored procedure before recall | Verifier ≠ author | **Honour** — replay is only as an action plan, which passes site 1 again |
| 7 | `security/authorized_scan/approvals.py:132` | Two-person approval of a scan of our own hosts | Requester cannot approve | **Must not** — stays two-person (owner, 2026-11-12, ADR 0060) |
| 8 | `ai/redteam/campaign.py:67` | Closing a red-team finding | Reporter may not close | **Must not** — stays two-person (owner, 2026-11-12, ADR 0060) |
| 9 | `ai/hri/proposals.py:87` | Confirming a robot/device proposal near a human | Proposer cannot confirm | **Must not** — physical safety |
| 10 | `ml/experiment_tracker.py:296` `approver_problem` (used by `ml/loop/promotion.py:195`) | Model promotion approval | Approver ≠ run author, not automated | **Must not** — a promoted model drives trading decisions |
| 11 | `api/superadmin/trading_interventions.py:392` | Trading interventions (dual control) | Requester cannot approve | **Must not** — financial |
| 12 | `ai/policy/roles.py` quorum, called by `api/security/fixes.py`, `api/safe_agent_platform.py`, `api/superadmin/auto_healing.py` | AI-authored code patches and repairs: ≥2 distinct approvers, one a superadmin | Distinct-approver count | **Must not** — code reaching the order path; also inside the `ai/vault/protected.py` floor; ADR 0022 stands |
| 13 | `invariants/governance.py:146` `verify_segregation_of_duties` | The constitutional predicate | creator == approver is a violation | **Unchanged.** Honouring sites call a new, separate predicate (§5); this one is not loosened |
| 14 | `api/safe_agent_platform.py` `approve_supervisor_task` (`POST /api/safe-platform/supervisor/tasks/{task_id}/approve`) | Approving a supervisor task's plan for restricted execution (execution itself is a separate superadmin-2FA step) | Refuses (403) an approver who is the task's creator or the plan's author, whatever the role, and a task with no recorded creator. Until 2026-11-25 it loaded the task with `created_by=user.sub`, so the creator was the **only** possible approver. The approval records a sha256 digest of the prompt, plan and delegation, and `execute_supervisor_task` refuses (409) when it is missing or no longer matches, so agents attached after approval do not run. The eligible approver reads the prompt, plan, delegation and digest at `GET /api/safe-platform/supervisor/reviews[/{task_id}]` (same eligibility rule; the creator and plan author are refused) and must present that digest to approve (422 without it, 409 if it changed since the review). `tests/unit/test_supervisor_task_approval_needs_a_second_person.py`, `tests/unit/test_supervisor_approval_covers_the_delegation.py`, `tests/unit/test_supervisor_reviewer_sees_what_they_approve.py` | **Undecided (owner, D6)** — self-approval is refused outright because the §3 path is not implemented; whether this site joins the honour list or the "must not" list is open |
| 15 | `api/community_store.py` `CommunityStore.set_grant`, via `api/community_chat.py` `_self_grant_step_up` (`POST /api/chat/moderation/moderators/{id}`, `POST /api/chat/moderation/support-staff/{id}`) | A superadmin granting a Community moderator or support right — to someone else, or to itself | Granting others: superadmin role. Granting **itself**: superadmin role + the session's 2FA claim + a TOTP code (`totp_code`) verified at that moment by `core.step_up._default_second_factor` → `AuthService.verify_totp_for_user` (the account's own secret, ±1 step, each step single-use via `auth.totp_replay`); the session claim alone, a spent code and a code from minutes ago are refused. The grant row and its audit row carry `self_approved` (never NULL). Self-revoke is refused (unchanged). `tests/unit/test_community_self_grant_needs_a_fresh_totp.py` | **Honour — implemented** (owner, directive 109, 2026-12-07). Non-financial. Freshness is the ±1-step TOTP window (about 90 s), tighter than §3's 5 minutes. No weekly list exists yet: self-grants are listed by `GET /api/chat/moderation/grants?self_approved=true` |

### 1b. Look alike, but are not approver ≠ proposer (unchanged)

| Site | Why it is out of scope |
|---|---|
| `ai/learning/outcomes.py:170`, `ml/loop/datasets.py:166` and `:295` | Verifier ≠ producer of a training label: data independence, not an approval. Self-verification would poison training data |
| `ai/annotation/project.py:82` | Adjudicator not among the labellers: label quality |
| `ai/evals/human.py:35` | Refuses model raters: evaluation validity |
| `ai/agent/credentials.py:364` | Agent reputation ignores self-verified events |
| `ai/twin/device.py:45` | A twin's proposal needs approval by something other than the twin (the AI), which the owner is |
| `ai/memory/governance.py` long-term memory approve/reject | The user approves the AI's proposals about *their own* memory; the rule there is "only the subject decides", the opposite of separation |
| `core/ai_tool_permissions.py` `issue_approval` | Binds an approval to its requester; **records no approver at all** — see §6 |
| `api/ai_core_jobs.py:31` | `requested_by` must equal the caller: identity binding |

## 2. The owner's identity — decided 2026-11-12

**Decision ([ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md)):** the "owner" for self-approval is the existing
`superadmin` role plus a **fresh 2FA verified at the moment of approval**
(§3 step 4) — not the stored `two_factor_verified` flag.

**Caveat, recorded with the decision:** every superadmin, not only the owner,
can then self-approve. On a deployment with one superadmin that is the owner;
on one with several, the relaxation covers all of them.

**Recommendation, not yet confirmed by the owner:** restrict self-approval to
one named account in deployment config (a pinned subject, read from protected
configuration, never from the token or an editable database row), because any
superadmin can assign roles. The same named account would be the one allowed to
clear the terminal kill switch (TERMINAL_DESIGN.md O6/O7).

Note: the word "owner" in `api/accounts.py` is a shared-account membership
role that any user holds over an account they created. It is never the
platform owner, and no site may read it as such.

## 3. The marker and the 2FA step-up

A self-approval is accepted only when all of these hold, checked in this order,
each refusal named:

1. The site is on the honour list (§1a verdict "Honour").
2. The approver holds `superadmin` (decided 2026-11-12; see §2).
3. The proposer is the owner, or the presence acting for the owner — the
   proposal carries `on_behalf_of == approver` set by the server when it was
   created, never by the client.
4. A **fresh TOTP step-up**: a TOTP code submitted with the approval request
   and verified at that moment, at most 5 minutes old. The session's
   `two_factor_verified` claim is **not** enough: it is carried across token
   refresh (`auth/service.py:987-996`).
5. For digest-bound sites (site 1 and presence actions), the approval names the
   digest it approves, and the digest still matches.
6. The audit record is written before the state change; if the audit write
   fails, the approval fails.

The record carries `self_approved: true`. An approval by a different person
carries `self_approved: false`; the field is never absent, so a missing marker
is itself a defect a check can find.

## 4. Audit fields

Every approval at an honouring site writes one record:

| Field | Meaning |
|---|---|
| `site` | Stable site id (e.g. `automation.plan`, `agent.registry`) |
| `object_id`, `object_digest` | What was approved, and the exact content |
| `proposer`, `on_behalf_of` | Who proposed; the presence's principal for presence proposals |
| `approver` | The subject that approved |
| `self_approved` | `true` / `false`, always present |
| `totp_step_up_at` | When the fresh TOTP was verified (null when not self-approved) |
| `approver_role` | The role at approval time (`superadmin`); plus the named-account hash if D1 is confirmed |
| `outcome` | `approved`, `refused:<reason>`, or `outcome_unknown` if the state change's result could not be confirmed |
| `at`, `prev_hash`, `hash` | Chained, with a locked append (the lesson in TERMINAL_DESIGN.md §6) |

## 5. Enforcement shape

- Keep `verify_segregation_of_duties` unchanged.
- Add **verify_owner_self_approval(record, site)** beside it: a predicate that
  returns violations unless every condition in §3 holds and the site is on the
  honour list. Per the hopefx-invariants skill it is pure, total and fails
  closed on missing fields.
- Each honouring site replaces `approver == proposer → refuse` with: refuse
  unless `approver != proposer` **or** the owner predicate holds. The honour
  list is one constant in **security/owner.py**; a test fails if a "must not"
  site (§1a rows 7–12) appears in it.

## 6. A gap found while designing this

ToolBus approvals (`core/ai_tool_permissions.py` `issue_approval`) bind
`requester`, `scope`, tool and parameters, but record **no approver**. For the
presence's write actions (directive 15) the approval must record who approved
it and whether it was a self-approval, or the weekly list cannot show it.
Proposed: add `approver` and `self_approved` to `ApprovalRef` and its store,
with a migration if the store is a table. This is runtime work for phase S2.

## 7. Weekly review — decided 2026-11-12

- **In-app list** (proposed route **GET /api/superadmin/approvals/self-approved**,
  superadmin-2FA): every `self_approved: true` record, grouped by week and
  site, with the object digest and outcome.
- **Weekly digest** to the owner through the existing notifications path.
- **The owner acknowledges each week**; the acknowledgement is audited.
- **An unacknowledged week shows a visible warning** (in the list and on the
  superadmin pages) until acknowledged. It is never silently cleared.

## 8. Tests required (fail-first)

| Id | Test |
|---|---|
| SA-01 | A non-superadmin (admin, trader) self-approves at each honouring site → refused; with one named account configured (D1, if confirmed), any other superadmin → refused |
| SA-02 | Owner self-approves without a fresh TOTP (session claim only) → refused |
| SA-03 | Owner self-approves at each "must not" site (rows 7–12) → refused |
| SA-04 | Owner self-approves at an honouring site with TOTP → accepted, `self_approved: true`, audit record written before the state change |
| SA-05 | Audit write fails → approval fails, state unchanged |
| SA-06 | Digest changed after approval → execution refused |
| SA-07 | A superadmin token whose 2FA flag is set but with no fresh TOTP at approval → refused |
| SA-08 | Shared-account membership role "owner" (`api/accounts.py`) → not the owner |
| SA-09 | Honour-list constant contains a "must not" site → test fails |
| SA-10 | Weekly list returns every self-approval in the window and marks unreviewed weeks |

## 9. Phases

| Phase | Scope | Effort (engineer-days) |
|---|---|---|
| S0 | This design, ADR 0059, directives | done 2026-11-12 |
| S1 | Superadmin + fresh-2FA check, predicate, honour-list constant; SA-07..SA-09 | 1–2 |
| S2 | TOTP step-up endpoint; `ApprovalRef` approver fields; sites 1–6 wired; SA-01..SA-06 | 3–4 |
| S3 | Weekly list and notice; SA-10. Any UI behind an approved flow prototype (directive 5) | 2–3 |

## 10. Owner decisions

Answered 2026-11-12 ([ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md)): identity is superadmin plus fresh 2FA
(§2, with its caveat); authorized scans and red-team closure stay two-person;
the weekly review is an in-app list plus digest with acknowledgement and a
warning for an unacknowledged week (§7).

Still open:

- **D1. One named account.** *Decided 2026-11-25
  ([ADR 0062](../decisions/0062-governed-writes-for-every-ai-surface-tenant-ai-core-design-a-provider-universe-and-ai-authored-pull-requests.md)
  item 6):* self-approval and clearing the terminal kill switch are restricted
  to ONE named owner account pinned in protected config. **Which account is
  still open**: the owner stated `Hopefx` on 2026-11-25
  ([ADR 0065](../decisions/0065-superadmin-terminal-on-one-vm-with-gvisor-and-the-owner-stated-pinned-account.md)),
  UNVERIFIED against the real superadmin subject id; until it is confirmed and
  written to protected config, self-approval fails closed. Site 10 (model
  promotion) uses the solo substitute of ADR 0062 item 8, not self-approval.
- **D2. Step-up freshness**: 5 minutes proposed.
- **D5. AgentSpec approval** (site 2): confirm the restriction to read-only and
  non-financial write tiers.
- **D6. Supervisor task approval** (site 14): honour or must not. Today it
  refuses self-approval for every role, so a deployment with a single admin
  cannot approve a supervisor task at all — and with the owner as the only
  human (ADR 0062 item 5) and the named owner account not yet chosen (item 6),
  no supervisor task can be approved until this is decided and the §3 path is
  built.
