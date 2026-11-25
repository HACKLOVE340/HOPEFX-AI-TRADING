# 0065. Superadmin terminal on one VM with gVisor, and the owner-stated pinned account

- Status: accepted
- Date: 2026-11-25
- Accepted by: the platform owner (hacklove340), who chose both items below in
  a pop-up on 2026-11-25. Recorded by an agent; the owner made the decision. The
  reasoning is in a research working paper (`TERMINAL_ONE_VM_RESEARCH.md`, kept
  outside the repository, 2026-11-25), whose evidence is mostly second-hand
  search summaries and says so; nothing in it was run on a production host.
- Supersedes in part: ADR 0059 (guardrail 1, one sentence), ADR 0060 (answer 3
  only) and ADR 0062 (item 10 only). Not a whole-record supersession: all three
  stay accepted and unedited, because an accepted record is immutable. Item 1
  below lists exactly which statements change and which stay.
- Refines: ADR 0062 item 6 (item 2 below records the identifier the owner has
  stated and why it is not yet usable).
- Extends: ADR 0064's eval call-budget lane (item 3, an operational note only).
- Leaves in force: ADR 0059's other guardrails and decisions, ADR 0060's other
  answers, ADR 0062 items 1 to 9 and 11 to 12, ADR 0064, ADR 0022, the A22
  fail-closed default, and every risk gate, kill switch, staleness and drift
  check. Live trading stays disabled.
- Does not touch: ADR 0061, the 3D presence, or `api/ai_presence_signals.py`.

## Context

ADR 0059 guardrail 1 says "The terminal is not on the app host". ADR 0060
answer 3 made that a separate VM, and rejected rootless Podman on the app's
VPS because it shares a kernel with the API, the broker keys and the database.
ADR 0062 item 10 deferred the terminal until the owner provides a VM. No such
VM exists, so the terminal has been design only since 2026-11-12.

The owner has now chosen the middle ground from the research: run the terminal
on the one production VPS, behind gVisor (`runsc`), with the feature flag off
and the runner unit masked until it is wanted. The research found that one VM
can be engineered to a strong standard but cannot satisfy "not on the app host"
as written, so a new record is needed rather than a reading of the old ones.

Separately, ADR 0062 item 6 pinned self-approval and the terminal kill-switch
clear to ONE named owner account and left the account open. The owner has
stated a name for it, and that name has not been checked against anything real.

Two facts bound this record. First, whether the production VPS exposes
`/dev/kvm` is unknown: Hostinger support pages reportedly say nested
virtualization is not supported (a search summary, not read here), and the
deployment guide targets a Hostinger KVM VPS of about 2 vCPU and 8 GB. The
`/dev/kvm` result decides gVisor or Firecracker, and nobody has run the check on
the real VPS. Second, gVisor was not exercised in the research environment: the
session's permission classifier denied running `runsc`, so every claim about its
behaviour is unmeasured here. Nothing in this record is built.

## Options considered

- **Keep the separate VM of ADR 0060** (the standing decision). Costs: another
  VPS to buy and administer; none exists, so the terminal never leaves design.
  Gains: a full runner escape lands on a box with no broker keys, no
  `DATABASE_URL` and no order path.
- **One VM, rootless Podman or Docker with hardening.** Rejected, as ADR 0060
  rejected it: the runner shares the host kernel's whole syscall surface, and
  the launcher needs a general container API, which on one VM is root on the
  app's filesystem.
- **One VM with gVisor (`runsc`, systrap platform), flag off, runner unit
  masked** (chosen). Costs: the isolation boundary is a user-space kernel, not
  a hardware one, so the residual risk in item 1 is real and accepted by the
  owner. Needs no KVM and no container daemon in the runner path.
- **One VM with a Firecracker microVM under its jailer.** Not chosen now:
  needs `/dev/kvm`, which the production VPS may not have. It stays the
  alternative if the `/dev/kvm` check passes.

## Decision

### 1. The terminal runs on ONE VM behind gVisor; off by default; the runner unit is masked

Design only. The terminal stays OFF until each guardrail below is built and
proven on the production VPS.

**Shape (from the research, not yet built):**

- `SUPERADMIN_TERMINAL_ENABLED` stays false by default, as ADR 0059 guardrail
  2 says, and in addition the runner unit
  `hopefx-term-runner@.service` is `systemctl mask`ed until the owner enables
  the terminal. The flag is checked by the API and by the gateway.
- Runtime: gVisor `runsc` with the systrap platform (no KVM needed), started
  from a root-owned systemd unit template over a pinned OCI bundle, with
  `--network=none`. A dated `runsc` release is pinned and its published
  checksum verified.
- A separate gateway service on the host starts and stops runners. A polkit
  rule lets its user start, stop and kill only units named
  `hopefx-term-runner@<uuid>`, and nothing else. It holds no Docker or Podman
  API credential and no `sudo` with arguments.
- cgroup limits, in a dedicated slice, sit below the trading engine's share of
  CPU and memory. The sizes are not chosen; the memory overhead of gVisor's
  user-space kernel is unmeasured and must be measured on the VPS.

**What this record supersedes, exactly:**

- ADR 0059 guardrail 1, the sentence "The terminal is not on the app host."
  and the clauses that follow it which presuppose a separate host: "its own
  network" and "no docker socket" read as a separate-host property. They are
  replaced by: on the app's single VM, in a gVisor sandbox, with no container
  API in the runner path at all.
- ADR 0060 answer 3, "Terminal isolation: a separate VM", and its consequence
  that the terminal is design only "until the owner provides a host". Replaced
  by the one-VM design above. The terminal is still design only, now until the
  guardrails are built and proven on the VPS, not until a VM is provided.
- ADR 0062 item 10, "Terminal VM: later; build the VM-independent parts".
  Replaced: the VM-independent parts may still be built first, but the
  isolation layer targets the one VPS, and its status stays design only.

**What stays, unchanged and binding:**

- The API process never spawns a shell and never imports a PTY or Docker
  library (guardrail G1, test T-01).
- A separate gateway service is the only thing that can start a runner, through
  the polkit rule above and nothing broader (guardrail G2).
- Pinned identity: only a 2FA superadmin with a fresh TOTP step-up opens a
  session; agents and the presence are refused at the routes (ADR 0059
  guardrail 4); clearing the kill switch belongs to the pinned owner account
  (item 2).
- The recording is hash-chained, a frame is delivered only after its record is
  durable, and a session that cannot be recorded does not run (ADR 0059
  guardrail 3). **New and required on one VM:** each session's final hash and
  periodic index heads are anchored somewhere host root cannot rewrite
  (off-host sink; the sink is an owner decision, still open).
- The kill switch is persisted; an unreadable state counts as engaged; any
  superadmin may trip it; only the pinned owner may clear it. **New:** a
  root break-glass that does not depend on the gateway (kill the runner units
  and mask the template), documented in a runbook.
- No secrets in the runner (environment allow-list, no env file, no secrets
  mount, self-check at start). Egress is deny-by-default through
  `--network=none`; any later allow-list needs its own record and an egress
  proxy.
- Recordings are kept one year (ADR 0060 answer 7, unchanged).
- Offensive tooling stays out of the runner image; ADR 0022 stands; live
  trading stays disabled; no risk gate, kill switch or staleness check changes.

**Residual risk, stated plainly.** On one VM the runner shares a kernel and a
root with the broker keys, `DATABASE_URL` and the order path. An escape needs a
flaw in gVisor's user-space kernel and a flaw in the host kernel reachable
through its reduced syscall set. If both exist the attacker has host root, which
holds the broker keys, the database and the order path. gVisor does not defend
against hardware side channels either. Host root can also rewrite local
recordings and kill-switch state, which is why the off-host anchor is required.
The owner accepts this residual, for a terminal that is off by default and used
rarely.

**What a second VM would add that one VM cannot:** no shared kernel with the
secrets (a full escape lands on a box holding none of them), no shared root (so
recordings and the kill switch cannot be rewritten by whoever compromised the
app, nor the reverse), a separate failure domain for CPU, memory, disk and
network on a small host running a trading loop, and, only if the provider places
the VMs on different hardware, no shared side channels. It costs another VPS,
its administration and a network hop that then needs mutual TLS or WireGuard.

**Revisit trigger.** Reopen the second-VM question when either happens: the
terminal becomes routine rather than occasional, or live trading is switched on.
Once real money moves, the blast radius of the residual grows. The review date
below is a calendar backstop, not the trigger.

**Outstanding, not done:**

- The `/dev/kvm` check on the production VPS has not been run. Have the owner
  run `ls -l /dev/kvm; grep -cE 'vmx|svm' /proc/cpuinfo; dmesg | grep -i kvm`
  on the real VPS. If `/dev/kvm` is present, Firecracker under its jailer
  replaces gVisor with the same launch shape; if absent (expected), gVisor
  stands.
- gVisor was not exercised in the research environment. Its isolation, the
  polkit rule, cgroup v2 limits as deployed, egress from inside the sandbox, the
  Ubuntu user-namespace interaction and contention with the trading engine are
  all unproven and need the target VPS.
- The off-host anchor sink, the repository snapshot contents, the limits and
  the egress allow-list (empty means `--network=none`) are still owner
  decisions.

### 2. The pinned owner account: the owner stated `Hopefx`; it is UNVERIFIED and unusable until confirmed

The owner named **`Hopefx`** as the single account for self-approval and for
clearing the terminal kill switch (ADR 0062 item 6). It is recorded here as the
**owner-stated identifier, UNVERIFIED**.

- Nothing has confirmed that `Hopefx` is the real superadmin subject id. It
  may be a display name, a username or an email, and the authenticated
  subject the platform compares may be a different string.
- It must be confirmed against the actual superadmin subject id before it is
  written into protected configuration. The record gives no configuration
  key, file or value, because none was decided and none is invented.
- Until it is confirmed and written to protected configuration (placement per
  ADR 0062 item 6: not a request field, an admin-editable row or an
  overridable environment variable), **self-approval and the kill-switch clear
  continue to fail closed**: refused for everyone, including every superadmin.
  The build must not default to this string, to the first superadmin it
  finds, or to the only superadmin.
- A fresh TOTP at the moment of approval is still required, and any
  superadmin may still trip the kill switch.

### 3. Operational note: the eval budget numbers the owner chose

For ADR 0064's eval call-budget lane, the owner chose these values:

- `AI_EVAL_LANE_MAX_CALLS_PER_WINDOW=5000`
- `AI_EVAL_LANE_MAX_CALLS_PER_MONTH=100000`
- `AI_EVAL_LANE_MONTHLY_USD`: must be a positive number, for example `1`,
  because the lane requires all three values to be positive. The owner has not
  chosen a dollar figure beyond that.

The owner sets these on the deployment. The platform does not set them, no
repository file, installer or script sets them, and nothing here changes the
default velocity brake of 120 calls per window for real-user operators. Paid
lane calls are refused in production and staging regardless of these numbers,
so a positive dollar value does not authorize spend.

## Consequences

Easy: the terminal no longer waits for a second host that does not exist; the
isolation layer is a bundle, two unit files and a polkit rule on a host the
owner already has, and most of the phased plan (policy engine, kill switch,
recorder, chain verifier, gateway contract against a fake launcher, static
readers of the unit, slice and `config.json`) can be built and tested in the
build environment.

Hard, deliberately: the strongest property of ADR 0059, that a runner escape
reaches nothing valuable, is gone. It is replaced by a user-space kernel plus a
patch-cadence and keep-it-off discipline, and an escape that works is total. The
terminal's isolation cannot be proven in the build environment and must be
proven on the VPS before it is switched on. Recordings and the kill-switch state
are tamper-evident only once the off-host anchor exists. Self-approval and the
kill-switch clear stay refused for everyone until the pinned account is
confirmed, which is the intended failure mode but means no owner can self-approve
today.

Debt recorded rather than hidden: the memory overhead of the sandbox, the
`/dev/kvm` result and the sink for the anchor are all unknown. TERMINAL_DESIGN.md
section 6 says the scan store's append "takes no lock"; the store now serialises
appends under `interprocess_lock`, and that section is stale on this point.

## Evidence

Owner decisions given in a pop-up on 2026-11-25. The research paper is a
working paper outside the repository; where it quotes a vendor or search result
it is second-hand, and its own tags mark which claims were read, which were
summaries and which are background knowledge. It observed in the build
environment: no `/dev/kvm`, a hybrid cgroup v1 hierarchy, `trap` among the
available seccomp actions, a dated `runsc` release downloadable, and `runsc`
execution denied by the session's permission classifier, so gVisor has not been
run. Nothing was run on the production VPS. No runtime code ships with this
record; each phase in TERMINAL_DESIGN.md still names tests that must fail
before it and pass after it, and the outcome file (outcomes/0065.md) is where
their results are recorded. The identifier in item 2 is quoted as the owner
stated it and is not checked against any account table.
