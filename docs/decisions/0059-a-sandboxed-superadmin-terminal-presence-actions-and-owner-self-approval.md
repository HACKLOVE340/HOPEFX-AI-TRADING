# 0059. A sandboxed superadmin terminal, presence actions, and owner self-approval

- Status: accepted
- Date: 2026-11-12
- Accepted by: the platform owner (hacklove340), in their own words in the
  session of 2026-11-12. Recorded by an agent; the owner made the decision.
- Supersedes in part: MASTER_OUTSTANDING §A26's "a free-form terminal is not
  built" (2026-10-02), and the same clause in the T3 plan
  docs/audit/plans/2026-10-10-ai-risk-and-runner-remediation.md. Neither was a
  numbered record, so this ADR supersedes no record number; §A26 now carries a
  dated pointer here, and the plan is left untouched because a T3 record is
  correct at its date.
- Amends: OWNER_DIRECTIVES.md directive 2 ("Read-only and no external
  execution"), by directives 14 to 17 recorded the same day.
- Leaves in force: ADR 0022 (AI drafts code changes, humans apply them) and
  ADR 0031 (reads run free; every write, send or payment asks).

## Context

Three standing rules were set when the platform had no isolation boundary to
put a privileged capability behind:

1. **No terminal.** §A26 (2026-10-02) gave a 2FA superadmin a fixed set of
   heavy jobs in `api/admin_jobs.py` (constant argv, enumerated options,
   scrubbed environment, own process group) and recorded that a free-form
   terminal was considered and not built. The reason was the host: any shell
   would have run beside broker keys, the database and the API process.
2. **The presence is read-only.** Directive 2 and `ai/agent/specs/chat.py`
   register the chat orchestrator with READ-ONLY tools only. ADR 0031 makes
   every tier above `read_only` ask, but the presence itself is offered no
   write tool at all.
3. **The approver differs from the proposer.** Enforced at thirteen sites listed
   in docs/security/OWNER_SELF_APPROVAL.md, for example
   `ai/automation/plan.py:155`, `ai/agent/registry.py:241`,
   `ai/improvement/proposal.py:312` and
   `security/authorized_scan/approvals.py:132`. On a deployment with one
   operator — this platform today — every such approval is unreachable, so
   the owner's own non-financial proposals wait for a second person who does
   not exist.

The owner decided to change all three on 2026-11-12. This record states what
was decided, the guardrails that are part of the decision rather than
follow-ups, and what was rejected.

Threat-modelled against two of the platform's four trust boundaries: the
**operator surfaces** (a privileged action taken, or taken unattributably)
and the **AI control plane** (an agent acting outside its authorized scope).
The full STRIDE model is docs/security/TERMINAL_DESIGN.md; the self-approval
design is docs/security/OWNER_SELF_APPROVAL.md.

## Options considered

- **Keep all three rules (status quo).** Costs: heavy and diagnostic work that
  the fixed job list does not cover needs host access outside the platform,
  which is unrecorded; the presence cannot complete a settings change the
  owner asked for; and on a one-operator deployment every two-person approval
  is a dead end the owner works around rather than through.
- **A terminal on the app host** (a PTY spawned by the API process, or a
  shell in the API container). Costs: the shell runs with the API's
  environment, filesystem and network — broker keys, `DATABASE_URL`, the
  model artefacts and the order path are one command away. Every guardrail
  would be a filter on a process that already holds everything. **Rejected.**
- **A sandboxed terminal in an isolated runner container** (chosen). Costs: a
  second container image, a gateway service, a PTY bridge, a session recorder
  and a policy engine to build and test; egress allow-lists to maintain; and a
  real shell exists on the deployment whenever the flag is on.
- **Unrestricted presence actions** (the presence calls any registered tool,
  approval optional). Costs: the presence's input includes retrieved and
  tool-returned text, so an injected instruction becomes an action; a
  financial tool becomes one model output away from an order. **Rejected.**
- **Governed presence actions** (chosen): non-financial mutating actions only,
  through `ai/tools/bus.py` (ToolBus), as an approved AgentSpec, with an
  approval bound to the plan digest and an outcome-carrying audit record.
  Costs: a new non-financial write tier, a "what I am about to do" card, and
  a per-action audit record to build; read-only stays the default level.
- **Self-approval without 2FA** (the owner's session is enough). Costs: the
  session's `two_factor_verified` claim is carried across token refresh
  (`auth/service.py:987-996`), so a stolen refresh token or an unattended
  browser approves as the owner. **Rejected.**
- **Owner self-approval with a fresh 2FA step-up** (chosen), recorded with an
  explicit `self_approved` marker, in the audit log and in a weekly review
  list, at named non-financial sites only. Costs: every honouring site needs a
  change and a test; the owner gives up the second pair of eyes on those
  sites and replaces it with a weekly after-the-fact review.

## Decision

The owner's words, as given in the session of 2026-11-12, are the decision:

> **(1) Allow a terminal.** A sandboxed superadmin terminal exists: a real
> terminal in an isolated container that is not the app host, superadmin with
> 2FA only, every session fully recorded (keystrokes in and output out,
> hash-chained like the scan audit log), a session time limit and idle
> timeout, a persisted kill switch, no production secrets and no production
> database credentials inside, egress deny-by-default with an allow-list,
> resource limits (cpu, memory, pids, disk), read-only root filesystem with a
> scratch volume, no docker socket, no host mounts, off by default until the
> owner switches it on, enabled per deployment by an explicit flag, and an
> owner-visible banner when on.
>
> **(2) Presence can submit actions.** The AI presence may operate pages and
> submit non-financial mutating actions, but only through ToolBus, as an
> approved AgentSpec, with an approval bound to the plan digest, an audit
> record with outcome (success, refused, outcome unknown), and a clearly shown
> "what I am about to do" card. Read-only remains the default level.
>
> **(3) Looser approvals.** The "approver must differ from the proposer" rule
> is relaxed for the owner role: the owner may approve what the owner (or the
> presence acting for the owner) proposed. The self-approval must still
> require the owner's 2FA, is recorded with an explicit `self_approved`
> marker, and appears in the audit log and in a weekly review list. The
> relaxation does not apply to anyone other than the owner role.

**Unchanged by the owner, and restated so no reader infers otherwise:**

- Live trading remains disabled until the production release gates pass and
  the owner separately and explicitly activates it.
- The isolated-security-tools rule is unchanged: offensive tooling stays out
  (`assert_defensive` in `security/authorized_scan/`, docs/SECURITY_SCANS.md).
  It is not installed in the terminal runner image either.
- No change to risk gates, the kill switch, or staleness and drift checks.

**Guardrails that are part of this decision, not follow-ups:**

1. **The terminal is not on the app host.** It runs in its own container,
   built from its own image, on its own network, with no docker socket, no
   host mounts, a read-only root filesystem, a tmpfs scratch volume, a
   non-root user, `cap_drop: ALL`, `no-new-privileges`, the default seccomp
   and AppArmor profiles, and cpu, memory, pids and disk limits.
2. **Off by default.** Nothing starts unless the deployment sets the enabling
   flag (proposed name `SUPERADMIN_TERMINAL_ENABLED`, default false), and the
   persisted kill switch is not engaged. Enabling it shows an owner-visible
   banner on every superadmin page.
3. **A session that cannot be recorded does not run.** Recording failure
   terminates the session; it never continues unrecorded.
4. **The terminal is for a human.** The presence, the chat orchestrator and
   every AgentSpec are refused at the terminal routes. ADR 0022 stands: no AI
   output is applied, run or committed by the platform.
5. **Presence actions are non-financial.** Anything at `paper_trading`,
   `live_trading` or `irreversible` risk, any order, position, balance,
   payment, withdrawal, risk-limit, kill-switch or model-promotion change is
   outside the presence's spec and is refused by ToolBus as an out-of-spec
   tool, not merely hidden from the card.
6. **Self-approval is owner-only, site-listed and never financial.** The
   sites that may honour it and the sites that must not are listed in
   docs/security/OWNER_SELF_APPROVAL.md. Financial, order-path, model
   promotion, live-trading, trading-intervention, physical-safety (HRI) and
   AI-authored-code quorum approvals must not honour it.
7. **Nothing in this record switches anything on.** This ADR, the directives
   and the two design documents are the whole change on 2026-11-12. Runtime
   code follows in the phased plans, each phase with fail-first tests, and any
   UI behind an approved flow prototype (directive 5).

## Consequences

Easy: the owner can do host-level diagnostic and heavy work inside the
platform, recorded and attributable, instead of outside it, unrecorded. The
presence can finish a non-financial task the owner asked for. A one-operator
deployment can approve its own non-financial proposals.

Hard, deliberately: a real shell exists on the deployment while the flag is
on, so the runner's isolation is now a load-bearing control and must be tested
as one (TERMINAL_DESIGN.md §8). The presence gains a write path, so injection
in anything it reads is now an action-level threat, contained by the spec's
tool list, the digest-bound approval and the card. Self-approval removes the
second pair of eyes at the honouring sites; the weekly review list replaces
it after the fact, which detects rather than prevents.

Debt this creates, recorded rather than hidden: the scan audit store's append
is read-then-write with no lock on this branch
(`security/authorized_scan/store.py`, `audit`), so the terminal recorder must
not copy it as is; ToolBus approvals record a requester but no approver
(`core/ai_tool_permissions.py`, `issue_approval`), so the `self_approved`
marker has nowhere to live there until a field is added; and there is no
platform "owner" role today — the owner is a superadmin — so the owner's
identity needs a source of truth before any site can honour the relaxation.

## Evidence

Owner decision given in conversation on 2026-11-12; recorded the same day in
docs/ai/OWNER_DIRECTIVES.md (directives 14 to 17) and in MASTER_OUTSTANDING
§A26's dated pointer. Designs: docs/security/TERMINAL_DESIGN.md and
docs/security/OWNER_SELF_APPROVAL.md.

No runtime code ships with this record, so there is no behavioural evidence
yet, and none is claimed. Each phase in the two designs names the tests that
must fail on the tree before it and pass after it; the outcome file
(outcomes/0059.md) is where their results are recorded. `python
scripts/adr.py --check` validates this record's form only.
