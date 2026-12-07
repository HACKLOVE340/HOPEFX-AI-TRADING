# 0064. Hosted-model egress authorized, an assistant code sandbox, CPU torch in the default image, and an eval call-budget lane

- Status: accepted
- Date: 2026-11-25
- Accepted by: the platform owner (hacklove340), who chose each of the four
  items below in a pop-up on 2026-11-25. Recorded by an agent; the owner made
  the decision. The reasoning is in
  `COMPOUND_INTELLIGENCE_BLUEPRINT.md` (open questions O1, O2, O4, O5); that
  file is a working paper, not a repository document.
- Supersedes in part: ADR 0015 (one constraint and one consequence sentence
  only; item 3 lists exactly which statements change and which stay). Not a
  whole-record supersession: 0015 stays accepted and unedited, because an
  accepted record is immutable.
- Extends: ADR 0062 item 9 (the `-ml` image) by stating what it is relative to
  the default image (item 3), and ADR 0059 guardrail 4 by adding an assistant
  tool that is not the terminal (item 2).
- Leaves in force: ADR 0059 and 0060 (the human terminal, separate VM, design
  only), ADR 0031 (reads run free; every write, send or payment asks), ADR 0062
  (governed writes, one named approver), the A22 fail-closed default, and every
  risk gate, kill switch, staleness and drift check.
- Does not touch: ADR 0061, the 3D presence, or `api/ai_presence_signals.py`.

## Context

Four questions were open after ADR 0062, each one a rule or a missing piece the
compound-intelligence blueprint depends on.

1. **Hosted models.** Since 2026-09-28 the gateway fails closed: with no saved
   platform configuration every role resolves to the local Ollama leg only,
   whatever API keys are set (`docs/ai/MASTER_OUTSTANDING.md` §A22; development
   databases are seeded by `scripts/bootstrap_dev.py`, production never is). The
   largest single quality gain available to the assistant is a stronger model,
   and that is off in production until a superadmin saves the policy. The owner
   has to say whether hosted models are acceptable at all before anyone asks a
   superadmin to save anything.
2. **Code execution for the assistant.** Program-aided reasoning and code
   verifiers need the assistant to run code it wrote. `ai/sandbox` exists (a
   subprocess runner with a scrubbed environment and resource limits; its own
   docstring says it is not a kernel jail). ADR 0059 guardrail 4 says the
   terminal is for a human and the chat orchestrator may not drive it. No
   assistant code-run tool exists, and the gap audit left it as item 17 pending
   an owner confirmation.
3. **Torch.** ADR 0015 (embedding-based news sentiment) said the embedding model
   "must not drag in `torch` unless measured to be necessary". In the tree the
   question has been overtaken: `requirements-cpu.txt` pins `torch>=2.1.0` from
   the CPU wheel index and the `Dockerfile` installs it before
   `requirements.txt`, so CPU torch is in the default image already (the
   Dockerfile comment explains it is installed first so the CUDA wheels are
   never resolved). ADR 0062 item 9 then said the default image does not gain
   torch, transformers or peft, which reads as if torch were absent. The two
   records and the tree disagree on what the default image carries.
4. **Eval throughput.** `ai/gateway/budget.py` has a velocity brake of
   `DEFAULT_MAX_CALLS_PER_WINDOW = 120` calls per hour per operator that counts
   local calls too, by design: a local call costs $0, so only a call count can
   see a local runaway. A benchmark run is thousands of calls. By the
   blueprint's estimate one pass of the proposed benchmark at three repeats is
   5,250 calls, about 44 hours at the cap. A benchmark cannot be run under the
   limit meant for a runaway, and raising the shared limit would weaken it for
   real users.

Threat-modelled against the **AI control plane** (items 1 and 2: model output
and fetched text steering an action) and the **data boundary** (item 1: what
leaves the platform to a vendor). Item 3 is a build-surface question; item 4
widens one rate limit for one named caller.

Nothing in this record is built. Every item names what must exist before it can
be switched on.

## Options considered

### Item 1 — hosted-model egress

- **Stay local-only.** Costs: no frontier model for any role in production;
  mixture-of-models across vendors is impossible; the gap between a small local
  model and a hosted one stays open on the tasks users see.
- **Seed the policy at install time in production.** Rejected, as it was in
  A22: the decision to let data leave would be made by an installer instead of a
  person.
- **Authorize hosted models in principle; take effect only when a superadmin
  saves the policy** (chosen). Costs: one saved step per deployment; the owner's
  authorization does nothing on its own.

### Item 2 — code execution for the assistant

- **No code execution for the assistant.** Costs: no program-aided reasoning,
  no code-checking verifier; arithmetic stays with `ai/reasoning/arithmetic.py`
  only.
- **Let the assistant use the human terminal.** Rejected outright: ADR 0059
  guardrail 4 says the terminal is for a human, and the terminal runs a real
  shell on a separate VM that does not exist yet.
- **A separate, narrow sandbox tool** (chosen). Costs: a new tool, its
  `AgentSpec` entry, the fencing and the audit record must be built, and the
  sandbox must be tested as a control; `ai/sandbox` is a subprocess jail, not a
  kernel jail, and the record does not pretend otherwise.

### Item 3 — torch

- **Remove CPU torch from the default image.** Costs: every consumer of the
  current image that imports it breaks; nothing in this decision wants that.
- **Put the GPU stack in the default image.** Rejected: ADR 0015 constraint 1
  and the Dockerfile comments exist to stop an accidental CUDA build.
- **Record the present state and keep the line where it is** (chosen): CPU torch
  in the default image, the GPU stack in the optional `-ml` image from ADR 0062.

### Item 4 — eval call budget

- **Raise the shared operator cap.** Rejected: it weakens the runaway brake for
  every real user to suit one batch job.
- **Run evals at 120 calls per hour.** Costs: a benchmark takes days; in
  practice it is never run, and a gate saturated at n=6 never separates
  techniques.
- **A separate call-budget lane for the eval runner** (chosen). Costs: one more
  lane to configure and audit; a mislabelled caller could try to use it, so the
  lane is bound to the eval runner's own operator identity and nothing else.

## Decision

### 1. Hosted frontier models are allowed to serve through the gateway, but only once a superadmin saves the egress policy

This is the owner's authorization. It is **not** a configuration change, and
the platform does not turn it on by itself:

- The gateway stays fail-closed (A22). On a deployment with no saved policy the
  chain stays local-only (`egress.state = local_only_unsaved`). No code,
  installer, bootstrap script, migration or job in this record or following it
  saves the policy. The only thing that changes the state is a superadmin saving
  Platform Configuration with "local only" off, as A22 already describes.
- Everything the gateway already does stays: every call through `GatewayClient`,
  the gateway audit record, the per-operator and global spend ceilings and the
  velocity brake (except item 4's separate lane), the circuit breakers, and the
  per-vendor and zero-retention flags. A saved policy chooses which vendors may
  serve; it does not exempt a vendor from audit or ceilings.
- **No training on personal data.** Hosted legs receive no personal data for
  training, and nothing in this record permits sending sealed evaluation items
  to a leg that is not marked zero-retention. The existing rule that user
  personal data is not used to train models is unchanged.
- **Open question O4 stays OPEN and undecided: whether hosted-model output may
  be used to train another model.** That depends on each vendor's terms, which
  change and have not been checked here. It is an owner and legal decision per
  vendor, recorded as a `Source` flag in `ai/knowledge` (`can_train` defaults to
  False), never as code. Until it is decided, distillation and fine-tuning use
  only local-model output and exact-verified generated data. This record says
  nothing in either direction on O4.

### 2. A sandboxed code-execution tool for the assistant, separate from the human terminal

The assistant may be given a code-run tool, subject to all of:

- **It is not the terminal and does not change the terminal decision.** ADR 0059
  directive 14, guardrail 4, ADR 0060 (separate VM, design only until the owner
  provides one, human only) stand exactly as written. The two share no route,
  runner, credential or flag; the presence and agents still may not drive the
  terminal.
- **No network** (`net=False`, as `ai/sandbox/runner.py` provides), a scrubbed
  environment with no secrets, no database URL and no proxy, **resource limits**
  (CPU time, memory, process count, output size, wall-clock), a read-only or
  empty working directory, and only the packages already locked.
- **Every run recorded**: who asked, which agent id and spec version, the code
  digest, the limits applied, the outcome (completed, refused, timed out,
  resource-killed) and an output digest, in the audit trail. Failures are
  recorded, not hidden.
- **Results fenced as untrusted data.** Output goes through
  `ai.guardrails.untrusted.guard` before it reaches a prompt, like every tool
  result, so printed text cannot give instructions.
- **Called only through `ToolBus` under an approved `AgentSpec`**, with the spec
  approved by someone other than its owner. It is not a financial tool: the spec
  cannot also grant orders, positions, balances, payments, risk limits, the kill
  switch, model promotion or live trading, and `ToolBus` refuses those as
  out-of-spec. It sees no live platform data; inputs are what the task supplies
  or fixtures.
- The sandbox is a subprocess boundary with resource limits, not a kernel jail
  (its own docstring). The record claims no more than that. If the owner wants
  kernel-level isolation the runner moves into a container or the separate VM
  later, as a new decision.

Not built. Needs: the tool, its `AgentSpec` entry and approval, the fencing
call, the audit record, and tests that it fails closed (network attempt,
runaway loop, oversized output, secret read, tool outside the spec).

### 3. ADR 0015 is superseded in part: CPU torch is accepted in the default image; the GPU stack stays in the `-ml` image

Exactly which statements of ADR 0015 change:

- **Changes:** Decision constraint 2 — "The embedding model must not drag in
  `torch` unless measured to be necessary … if `torch` is adopted anyway that is
  a second decision with its own record." This record is that decision for CPU
  torch: it is accepted in the default image, as it already is
  (`requirements-cpu.txt`, installed first by the `Dockerfile` from the CPU
  wheel index), without a per-use measurement. And the Consequences sentence
  "dropping either one reverses this decision in substance" no longer applies to
  constraint 2.
- **Does not change:** the decision to adopt embeddings; constraint 1 (`faiss-cpu`,
  never `faiss-gpu`; the image must not acquire a CUDA dependency by accident);
  the obligation to compare against the keyword scorer and keep the dependency
  out if the embedding scorer does not beat it on a measured set; the
  recorded fact that the recommendation was to decline and the owner overruled it.
- **The line this item draws:** the **default image** carries **CPU torch**
  only. The **GPU stack** (CUDA wheels, GPU `transformers` and `peft`
  training, the `requirements-frameworks.txt` extras) stays in the optional
  `-ml` image on a separate worker from ADR 0062 item 9, pinned and hashed. ADR
  0062 item 9's sentence that the default image gains no torch should be read as
  "no *additional* ML packages and no GPU build"; the Dockerfile and
  `requirements-cpu.txt` are the source of truth for what is installed, and this
  record is not a change to either.
- No `Dockerfile`, requirements or lock file changes with this record.

### 4. The evaluation runner gets its own call-budget lane

- A **separate call-budget lane** in `ai/gateway/budget.py` for the eval runner's
  own operator identity (`eval-runner`, `ai/evals/runner.py`), with its own call
  cap, its own spend ceiling and **its own audit** so eval spend and call counts
  can be read apart from real-user traffic. The numbers are set by the owner in
  configuration, with a monthly cap, not chosen by code.
- **Eval runs only.** The lane is selected by the eval runner's operator
  identity, never by a request field or a caller-supplied label; no chat,
  admin-job, strategy or user-facing path can use it. A call not made as the
  eval runner is metered by the ordinary lane.
- **The operator cap for real users is unchanged:** 120 calls per hour per
  operator, the 25%-of-ceiling-per-hour brake, the per-operator and global
  ceilings and the fail-closed behaviour when the shared store is unavailable.
  The eval lane does not draw down, raise or share any real-user allowance.
- Eval calls still obey the egress policy (item 1) and the zero-retention rule
  for sealed items. A lane is a budget, not an exemption from policy or audit.

Not built.

## Consequences

Easy: the owner has said hosted models are acceptable, so a superadmin can be
asked to save the policy knowing the owner agrees; the assistant gets a safe way
to calculate and check code; the three records and the Dockerfile stop
disagreeing about torch; a benchmark can finish in hours, not days.

Hard, deliberately: a saved egress policy sends prompts to vendors, which is a
privacy exposure the platform did not have in production, bounded by the
audit, ceilings, zero-retention flags and the no-training rule and not
removed by them. A code-run tool is a new thing injection can aim at, bounded by
the spec tool list, no network, no secrets, limits and fencing, each of which
must be tested as a control; `ai/sandbox` is not a kernel jail. A second budget
lane is a second thing to configure; if its operator identity could be spoofed
it would be a bypass, so the lane is selected by identity inside the gateway,
and a test must show a non-eval caller cannot reach it.

Debt this leaves visible: (a) the owner's authorization does not by itself
change production; until a superadmin saves the policy the chain is
local-only, and a deployment can sit in that state indefinitely; (b) O4 is
undecided per vendor, so the distillation paths in the blueprint that depend on
it stay closed; (c) the sandbox is a process jail; (d) ADR 0062 item 9 wording
about the default image is now qualified here, not edited there.

**One-human approval constraint.** The platform has one human approver (ADR 0062
items 5 to 8). The `AgentSpec` that holds the sandbox tool must be approved by
someone other than its owner; until a second approver exists, that approval is
the platform's named owner account under ADR 0062's rules, and the spec's owner
must be a service identity, not that account, or the approval is refused. The
eval-lane numbers and the egress policy are configuration saved by a superadmin;
neither is a model promotion. Anything that would promote a learned router or
verifier still needs the ADR 0062 item 8 solo substitute. Whether a single
human is enough oversight for a tool that runs model-written code is an open
question the owner may want to revisit.

**Nothing is built or switched on by this record.** Live trading stays
disabled until the production release gates pass and the owner separately and
explicitly activates it. No risk gate, kill switch, staleness check, drift
check, approval token, idempotency rule or authorization dependency is weakened
or changed. Offensive tooling stays out.

## What stays unchanged

- A22: production is local-only until a superadmin saves the egress policy.
- ADR 0059 and 0060: the human terminal, its separate VM and its off-by-default
  state; the presence and agents may not drive it.
- ADR 0062: governed writes, the single named approver, the protected-path floor
  (`ai/vault/protected.py`), AI-authored PRs with human merge.
- ADR 0015: adoption of embeddings, `faiss-cpu`, the comparison obligation.
- The operator velocity brake of 120 calls per hour and every spend ceiling for
  real users.
- All risk gates, kill switches, staleness and drift checks; live trading stays
  disabled.

## Open items

- **O4 (OPEN, undecided):** may hosted-model output be used to train another
  model, per vendor. Owner and legal decision; recorded as `Source` flags.
- **One human approver:** see the constraint above; revisit when a second
  approver exists.
- The eval lane's numbers (calls per hour, spend ceiling, monthly cap) are for
  the owner to set.
- Whether the sandbox should move into a container or the separate VM for
  kernel-level isolation.

## Review

Review by 2027-02-25, with ADR 0062. By then check whether anything in items 2
and 4 was built, whether a superadmin has saved an egress policy anywhere, and
whether O4 has been answered for any vendor.

## Rejected, in short

Seeding the egress policy in production; the assistant driving the human
terminal; removing CPU torch or putting the GPU stack in the default image;
raising the shared operator cap for evals.

## Evidence

Owner decisions given in the pop-up of 2026-11-25. Facts relied on, read from
this branch on 2026-11-25: `docs/ai/MASTER_OUTSTANDING.md` §A22 (fail-closed
default, dev-only seed, production never seeded); ADR 0015 (constraints 1 and 2
and the consequences sentence); `requirements-cpu.txt` (`torch>=2.1.0`, CPU
wheel index) and the `Dockerfile` install of it ahead of `requirements.txt`;
ADR 0062 item 9; ADR 0059 guardrail 4; `ai/gateway/budget.py`
(`DEFAULT_MAX_CALLS_PER_WINDOW = 120`, counts local calls); the blueprint's
open questions O1, O2, O4 and O5.

No runtime code ships with this record, so there is no behavioural evidence yet
and none is claimed. The outcome file (outcomes/0064.md) records the checkable
expectations and stays pending until something is built.
`python scripts/adr.py --check` validates this record's form only.
