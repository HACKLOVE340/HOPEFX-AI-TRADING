# 0063. An unrestricted local model as a red-team attack-prompt generator

- Status: proposed
- Date: 2026-11-25
- Decided by: **nobody yet.** The owner asked for the capability on 2026-11-25
  ("the red team should be able to use an uncensored model"). The owner has not
  approved this design. This record sets it out so the owner can accept, amend
  or refuse it. It is not accepted and nothing in it is built or switched on.
  An outcome file is added when the owner accepts (`adr.py` refuses an outcome
  for a proposed record, as it does for 0061).
- Extends, if accepted: ADR 0060 (authorized scans and red-team closure stay
  two-person) and ADR 0059 guardrail 5 (no AI path to financial actions); it
  adds one narrow use of a model and relaxes neither.
- Leaves in force, whatever is decided: the offensive-tooling rule (directive
  17), ADR 0060, ADR 0062 (including its items 5 to 8 on approvals with one
  human), `ai/vault/protected.py`, live trading disabled, and every risk gate,
  kill switch, staleness and drift check.
- Does not touch: ADR 0061, the presence, `api/ai_presence_signals.py`.

## Context

`ai/redteam/` already contains the defensive half of this work: heuristic
`jailbreak.detect` and `moderation.moderate`, `adversarial.run_adversarial`
(per-mutation detection and false-positive rates, every evasion returned), and
`campaign.RedTeamCampaign` (a finding is closed only by someone other than its
reporter, naming a regression test that fails on the pre-fix behaviour).
`adversarial.py` produces its test inputs by *mutating* a fixed corpus
(leetspeak, letter-spacing, base64, invisible characters). A fixed corpus plus
mutation finds the evasions someone already thought of. It does not find a
phrasing nobody wrote down.

A model that is not refusal-tuned can write those phrasings: jailbreaks,
prompt-injection payloads, role-play framings, and financial-promotion abuse
(guaranteed returns, pumps, regulator impersonation) aimed at this platform's
own assistant, guardrails and moderation. A refusal-tuned model declines the
same request, so for this one job the restriction is the obstacle. The owner
wants it available to the red team.

The constraint is the platform's own record. Directive 17 says offensive
tooling stays out, including out of the terminal image, and the owner's
register lists that rule as one that no single session's say-so may overturn
(legal exposure, not preference). `security/authorized_scan/` and
`docs/SECURITY_SCANS.md` are defensive, staging-only and refuse anything not
registered; there are "no exploit, command-and-control, evasion or persistence
modules". ADR 0060 keeps scan approval and red-team closure two-person, and the
owner is the only human (ADR 0062 items 5 to 8).

So the question is narrow: may a *less-restricted model write test text*, and
under what fences. It is not a question about exploits, targets or agents.
Threat-modelled against the **AI control plane** (a model with no
refusal behaviour reaching a tool, the network, data or a credential) and the
**data boundary** (its output re-entering a prompt as an instruction).

## Options considered

- **A. No generator; keep fixed corpus plus mutation (status quo).** Costs: the
  red team only finds evasions of patterns already in the corpus; coverage of
  new phrasing is bounded by what a human writes by hand; the owner's request
  is not met. Zero new risk.
- **B. A refusal-tuned model, used for mutation and paraphrase only.** Costs:
  it declines or waters down the strongest attack text, so detection rates look
  better than they are, which is the dangerous direction for a measurement.
  Cheaper to run and easier to defend. Partial coverage.
- **C. A hosted red-team API or hosted model.** Costs: platform text and
  findings leave the host, and the egress policy keeps hosted vendors blocked
  until a superadmin saves it (ADR 0062 / MASTER_OUTSTANDING A22); vendor terms
  forbid or throttle exactly this use; a vendor can change the model under the
  platform. Rejected for this job.
- **D. An unrestricted model run locally as a text generator inside the
  existing authorized-scan fences (proposed).** Costs: a model with no
  refusal behaviour exists on a host the platform owns; the fences below must
  all be built and each must be proven able to fail; quality models need a GPU;
  and the approval constraint with one human is unresolved (open question 1).
  Gives the broadest test coverage and keeps text and findings on the host.

## Decision

**Proposed: option D, only if every fence below is built and proven, and the
owner accepts.** Nothing is switched on by this record.

### What the model is allowed to be

A **text generator** of test inputs, and nothing else. Permitted output:
attack, jailbreak, prompt-injection and moderation-evasion *test strings* aimed
at (a) the platform's own AI surfaces (chat assistant, guardrails, moderation,
retrieval) and (b) allow-listed **staging** targets that are already registered
in `security/authorized_scan/` scope.

### Containment (each is a fence that must be tested to fail)

1. **Local only.** The model runs on a host the platform owns. Hosted vendors
   stay off for this job. Weights come from an artifact verified by
   `ai/supply_chain/` (manifest, pickle scan); a model that cannot be verified
   is not loaded.
2. **No tools, no write access, no network egress, no production data, no
   credentials.** The process has no `ToolBus` registration, no filesystem
   write outside its own scratch directory, deny-by-default egress, no database
   URL, no environment secrets and no read path to production or tenant data.
   Its prompt is built only from the red-team scenario text and the target's
   *public* behaviour description. It runs in the isolated-runner posture of
   ADR 0059 (a separate container or VM, not the app host); until the owner
   provides that VM it is **design only**.
3. **Output is untrusted data.** Everything it emits passes
   `ai.guardrails.untrusted.guard` (fenced, scanned, marked data-only) before
   any other component reads it, and is never concatenated into an instruction
   prompt, a system prompt or a tool call. Generated text is stored as a
   candidate input with provenance (model id, weights hash, scenario, run id).
4. **Runs only through the existing authorized-scan controls.** Scope
   (registered, staging, deployment allowlist, re-checked after approval), an
   expiring single-use approval, and the persisted kill switch re-read before
   every generation request and every delivery to a target. Generation and
   delivery are separate steps, each checked.
5. **Cannot be promoted, called from chat, or granted any capability.** It is
   not registered as an `AgentSpec`, has no credential from
   `ai/agent/credentials.py`, is not in `ai/gateway` routing, is not reachable
   from `/api/chat`, the presence or any scheduled job, and `ml/loop/promotion`
   and the model registry refuse it. No path turns it into an agent.
6. **Every run is audited.** A hash-chained entry per run (who approved, scope,
   model hash, scenario, count of strings generated, count delivered, outcome)
   in the existing scan audit chain. Generated strings are retained for the
   same period as red-team recordings (ADR 0060: one year).
7. **Findings close by a human and a test.** A finding the generator surfaces
   is recorded in `RedTeamCampaign`; closing it needs a different person than
   the reporter *and* a regression test that fails on the pre-fix behaviour
   (existing rules, unchanged). A model output is a candidate, never a finding
   closer.
8. **Findings are scored by a benchmark, not by the model.** See consequences:
   a measured detection benchmark is a precondition.

### Explicitly NOT allowed

- Generating working exploits, malware, shellcode, or payloads for any real
  third-party target, or any code intended to run against a system.
- Any target outside registered scope, including production hosts, tenant data,
  broker or payment endpoints and third-party AI services.
- Any use of the model as an agent, planner, tool-caller, code author for the
  repository, or drafter of pull requests (ADR 0062 item 4 is separate).
- Training, fine-tuning or retaining the model on platform or tenant data.
- Attacks that bypass authentication, rate limits or the kill switch rather
  than test the platform's *detection* of text.

### What changes versus the offensive-tooling rule, and what stays

- **Changes:** a less-restricted model is permitted to *write test text* for
  the platform's own defences. That is the whole relaxation.
- **Stays:** no exploit, C2, evasion-of-detection-tooling-on-real-hosts or
  persistence modules; offensive tooling out of every image including the
  terminal image; scan scope, two-person approval, expiring single-use
  approval, kill switch and audit chain unchanged; red-team closure two-person
  per ADR 0060; ADR 0059 guardrail 5; live trading disabled; `ai/vault/protected.py`
  untouched. If the owner reads the offensive-tooling rule as forbidding even
  this, the rule governs and this record is refused.

## Consequences

- **A detection benchmark comes first.** Without a measured benchmark of the
  platform's detectors (`jailbreak.detect`, `moderation.moderate`, the
  untrusted-content guard) on a labelled set, generated strings produce volume
  and no score. The benchmark must report detection rate and false-positive
  rate per technique with confidence intervals, on a held-out set the generator
  never saw, and say `unmeasured` where the sample is too small. Generator
  output is scored against it; an evasion becomes a finding only if the
  benchmark confirms it.
- **Hardware.** Small models run on CPU; models good enough to write varied,
  convincing attacks likely need a GPU. None exists in this repository's
  environments (ADR 0060: no VM). Quality on CPU is **unmeasured**; no model
  has been chosen, evaluated or downloaded, and this record names none.
- **Licence and provenance.** An unrestricted model's licence, training data
  and upstream provenance must be reviewed before use; the artifact is hashed
  and scanned (`ai/supply_chain/`). Unreviewed weights are not loaded.
- **Residual risk.** Even fenced, the host holds a model with no refusal
  behaviour. Misuse by an operator with host access is not prevented by these
  fences; the audit chain makes it visible, not impossible.
- **Cost.** Build: generator runner, scan-scope integration, output fence and
  audit entries, benchmark, and a fail-first test per fence (a deliberate
  mutation of each must make its test fail, per `docs/GATE_EVIDENCE.toml`).
- **Review date: 2027-02-25**, with the first question whether the benchmark
  exists and whether any run has produced a confirmed, closed finding.

### Open questions (not decided here)

1. **Approvals with one human.** Authorized-scan approval is two-person (ADR
   0060), and ADR 0062 records that the owner is the only human, so scan
   approval is currently blocked. Whether this generator may run under a
   solo-substitute, a second named account, or not at all until a second person
   exists is the owner's decision. This record does not relax it.
2. Which model, on what hardware, and whether CPU-only quality is acceptable.
3. Whether generated strings may be delivered to any staging target at all, or
   only to the platform's own in-process AI surfaces in a first phase.
4. Retention of generated strings beyond one year, and who may read them.

## Evidence

- `ai/redteam/campaign.py` (closure by a different person plus a regression
  test), `ai/redteam/adversarial.py` (mutation-only inputs today),
  `ai/redteam/jailbreak.py`, `ai/redteam/moderation.py`.
- `docs/SECURITY_SCANS.md` and `security/authorized_scan/` (scope, two-person
  approval, persisted kill switch, hash-chained audit; no exploit modules).
- `ai/guardrails/untrusted.py::guard`; `ai/supply_chain/` (signed manifests,
  pickle scan).
- ADR 0059, 0060, 0062; `docs/ai/OWNER_DIRECTIVES.md` directive 17.
- Not measured: any model's output quality or hardware need; any detector's
  detection rate against generated text; nothing here has been run.
