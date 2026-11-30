# 0067. Layered containment and escape response for the one-VM superadmin terminal

- Status: accepted
- Date: 2026-11-30
- Accepted by: the platform owner (hacklove340), who chose each item below in
  the session question dialog on 2026-11-30. Recorded by an agent; the owner
  made the decision. **Design only. Nothing in this record is built, switched on
  or measured.**
- Extends: ADR 0065 (one VM, gVisor, flag off, runner unit masked). It does not
  supersede it: every statement in ADR 0065 stays in force, including its
  residual-risk paragraph, which this record narrows in practice but does not
  withdraw.
- Leaves in force: ADR 0059 and its guardrails, ADR 0060's other answers, ADR
  0062, ADR 0064, ADR 0022 (AI drafts, humans apply), the A22 fail-closed
  default, owner directive 39 (the read-only host check), and every risk gate,
  kill switch, staleness and drift check. Live trading stays disabled.

## Context

ADR 0065 put the terminal on the app's single VPS behind gVisor and accepted
that, on one VM, an escape needs a flaw in gVisor's user-space kernel plus a flaw
in the host kernel, and that if both exist the attacker holds host root: the
broker keys, `DATABASE_URL` and the order path. ADR 0065 named that residual and
accepted it, but it specified one boundary (the sandbox) and a persisted kill
switch that only stops the terminal. It said nothing about what happens when the
boundary is believed to have failed, who notices, or what the rest of the
platform does meanwhile.

The owner has now chosen a layered design and an automatic response. The
research behind ADR 0065 found that one VM cannot be made escape-proof; the
available lever is to make an escape hard, loud and short-lived. Three facts bound
this record. The `/dev/kvm` and gVisor check on the production VPS (directive 39)
has not been run, so nothing about the host kernel is known. gVisor has not been
run anywhere in this project. And the off-host sink for session hashes (ADR 0065,
directive 39) is still unnamed. Tetragon, Falco, AppArmor, Landlock and seccomp
are named here as the owner's chosen tools; none was installed, run or tested
for this record, and the statements about what they can see are design
expectations, not measurements.

## Options considered

- **ADR 0065 as it stands: gVisor plus the terminal kill switch, no detector and
  no platform response.** Costs: an escape is silent until someone notices, and
  the only automatic reaction is whatever the operator does by hand. Rejected by
  the owner as too thin for a terminal beside the order path.
- **Layered containment with detection, but the automatic response stops at the
  terminal** (kill the runner, revoke terminal sessions, trip the terminal kill
  switch). Costs: if the escape reached host root, the broker keys and order path
  stay live while the owner is still reading the alarm. Rejected by the owner.
- **Layered containment with the full kill switch plus flattening every open
  position.** Costs: a false positive or a deliberately induced alarm closes real
  positions at market, which realises losses and removes stop-loss and take-profit
  protection in one step; the response itself becomes the damaging event.
  Rejected by the owner.
- **Layered containment, with the response that ends the terminal, revokes the
  agent credentials and refuses NEW orders platform-wide until the owner clears
  the alarm; open positions are left to their stop-loss and take-profit and are
  not force-closed** (chosen). Costs: a false alarm, or one provoked on purpose,
  halts new trading until the owner clears it with fresh 2FA, and a position
  whose exit logic ran through a compromised host is not protected by this
  response at all. The owner accepts both.
- **Falco as the primary response** (user-space alerting, kill by a separate
  agent). Not chosen as primary: the response path crosses a user-space process
  after the event. Tetragon's enforcement can act in the kernel at the call. Falco
  stays an acceptable detector alongside or instead of Tetragon, the owner having
  named either.

## Decision

Design only. The terminal stays OFF (ADR 0065: flag false, runner unit masked)
until every layer below is built and proven on the production VPS. The layers are
additive. Weakening or skipping one does not return the terminal to ADR 0065's
shape; it keeps it off.

### 1. The box

The runner is the gVisor sandbox of ADR 0065 and is hardened as follows:

- No secrets inside it: no env file, no secrets mount, no broker or database
  credential, no signing key; a start-time self-check refuses to run if any
  appears (ADR 0065 already requires this; it is restated because the detection
  layer in section 3 depends on it).
- Network off by default (`--network=none`). Any allow-list needs its own record
  and an egress proxy, as ADR 0065 says.
- A read-only root filesystem with a single scratch directory.

### 2. The vault

A host-side confinement layer for the terminal's own host processes, separate
from the sandbox, so that the runner's launcher or gateway being subverted does
not by itself yield platform secrets:

- A dedicated unprivileged user.
- Its own cgroup (inside the dedicated slice of ADR 0065).
- seccomp, and AppArmor or Landlock, whichever the VPS kernel supports; the choice
  is open until the host check reports what exists.
- Its own network namespace, with no route to the database or to any broker.
- Broker and database credentials are never plaintext on disk. They are unlocked
  only inside the API process. The mechanism (what encrypts them at rest, and what
  releases the key to the API process only) is not chosen here.

### 3. In-kernel detection and enforcement

Tetragon or Falco (eBPF) watches the runner for: an unexpected exec, access to
secret paths, network attempts, and privilege escalation.

- **Tetragon's in-kernel SIGKILL enforcement is the primary response.** A matching
  event kills the offending process at the call, not after a user-space hop.
- **Decoy credentials (canary tokens)** are planted where an intruder would look
  (secret paths and a fake credential file outside the runner's legitimate view).
  Any use of one is a high-confidence alarm and takes the full response in
  section 4 directly.
- Falco, if chosen instead of or beside Tetragon, is alerting only here; it does
  not replace the in-kernel kill.

### 4. Automatic response (owner choice)

On a confirmed trigger (a Tetragon enforcement event, a canary use, or a missed
heartbeat under section 5 where the owner's rule applies), without waiting for a
person:

1. Kill the runner and cut its network.
2. Revoke all terminal sessions and all agent credentials
   (`ai/agent/credentials.py` revocation applies; revoking a parent revokes its
   delegations).
3. Trip the terminal kill switch (ADR 0059 and 0060: persisted, an unreadable
   state counts as engaged).
4. Refuse **new orders platform-wide**, through a persisted latch consulted by
   the pre-trade path, until the owner clears the alarm with a **fresh 2FA** at the
   moment of clearing. An unreadable latch counts as engaged.
5. **Open positions keep their stop-loss and take-profit and are NOT
   force-closed.** Closes and protective exits stay allowed, as in owner
   directive 61.

Clearing belongs to the pinned owner account of ADR 0062 item 6 and ADR 0065
item 2. That account is still UNVERIFIED and unusable, so until it is confirmed
the alarm clear fails closed for everyone: the order halt, once tripped, cannot be
lifted by anyone. This is the intended failure mode and it is also the cost; see
Consequences.

The owner considered and rejected two alternatives: a response limited to the
terminal, and the full kill switch with flattening of open positions.

This item tightens trading controls only. It adds a new way to refuse an order
and no way to allow one that is refused today. No existing risk gate, kill switch,
staleness check or drift check is relaxed.

### 5. Off-host witness

- Events stream to an append-only, hash-chained log held off the VPS, so that
  host root cannot rewrite the record of what happened. This is the off-host
  anchor ADR 0065 required, extended from per-session final hashes to the
  detector's own event stream. The sink is still an owner decision (directive 39:
  "the owner names the off-host session-hash anchor sink later").
- The detector sends a heartbeat to the witness. **A missed heartbeat is treated as
  a compromise (dead-man switch):** it alerts and locks the terminal. A missed
  heartbeat does not by itself take the platform-wide order halt; that is for
  the triggers named in section 4. The heartbeat interval and the tolerance are
  not chosen.

### 6. Authorization: identity the kernel verified

The guards trust identity that the kernel has verified: a signed binary hash,
cgroup membership, and a fresh 2FA approval bound to the specific action. A bearer
token alone is never enough. A token stolen from inside the box still originates
from the box, and is therefore still refused. How the caller's identity is read
(for example through peer credentials on a local socket) is not chosen here.

### 7. Honest limits

- On one VM, containment cannot be escape-proof. These layers make an escape
  hard, loud and short-lived. They do not make it impossible, and a root-level
  attacker can attack the detector itself; the off-host witness and the dead-man
  switch exist for that case and are the only layers that do not rely on the host
  being honest.
- **gVisor and host-side eBPF may not see the same things.** gVisor runs the
  guest's syscalls in a user-space kernel, so a host-side eBPF tool may see the
  sandbox's host-facing activity (its supervisor and file-proxy processes) rather
  than the guest's own execs and file opens. Whether "unexpected exec inside the
  runner" is observable at all is unknown until tried on the VPS; if it is not,
  detection inside the guest needs a different source and this record's section 3
  has to be revisited. This is the largest open technical risk in the design.
- Nothing has been measured: not detector overhead, not false-positive rate, not
  the time from trigger to order halt, not memory beside the trading engine.
- **Feasibility depends on the read-only VPS check.** The check approved in
  directive 39 (`/dev/kvm` and gVisor) is extended to also report eBPF/BTF kernel
  support. It stays a check only: it builds nothing and changes nothing on the
  host. What it needs to report is a design list, not a tested command: kernel
  version, whether the BPF syscall is available, whether BTF is exposed, the
  cgroup version, and which of AppArmor and Landlock the kernel offers. If the
  VPS kernel cannot run the chosen detector, this design does not apply as written
  and the terminal stays off.
- The order halt is a new availability risk: a false alarm, or an alarm an
  attacker provokes deliberately, stops new trading until the owner clears it.
  The owner accepted this over the two rejected alternatives.

### Unchanged

Every risk gate, kill switch, staleness and drift check; live trading stays
disabled until the release gates pass and the owner separately activates it;
ADR 0022 (AI drafts, humans apply); the A22 egress default; offensive tooling out
of the runner image; recordings kept one year (ADR 0060 answer 7); the API never
spawns a shell or imports a PTY or Docker library (ADR 0065).

## Consequences

Easy: the terminal's escape story is no longer "a person might notice". There is a
named detector, a named in-kernel response, a response that reaches the order path,
and a record that a compromised host cannot rewrite. A stolen token cannot be
replayed from inside the box. Most of the response logic (the order-halt latch,
credential revocation on a trigger, the heartbeat watcher, the "unreadable counts
as engaged" behaviour) can be built and tested in the build environment against a
fake detector.

Hard, deliberately: the platform now has an automatic action that stops new orders
on a signal from a component that has never run here. Until the pinned owner account
is confirmed, an alarm cannot be cleared by anyone, so a single false positive
would halt new orders until that account exists and works. The trigger set must
therefore be kept narrow and tested for false positives before the terminal is
switched on, and the terminal stays off until then. The response does nothing for
an open position whose protective exits depend on a compromised host.

Debt recorded rather than hidden: detector overhead and false-positive rate,
whether host eBPF sees guest activity under gVisor, the heartbeat parameters, the
vault's key mechanism, which Linux security module is available, and the off-host
sink are all unknown or undecided.

## Evidence

Owner decisions in the session question dialog, 2026-11-30. No command was run on
the production VPS and none of Tetragon, Falco, gVisor, AppArmor or Landlock was
installed or exercised for this record. The tool behaviour described (Tetragon
in-kernel SIGKILL enforcement, the visibility of eBPF under gVisor) is the
owner's stated intent and the author's expectation, not something read at source
or measured here, and is labelled that way above. Re-runnable today: `python
scripts/adr.py --check` for the record's form, and the unchanged claims in
"Unchanged" by reading ADR 0059, 0060, 0062, 0065 and `docs/ai/OWNER_DIRECTIVES.md`
directives 14, 39 and 61. The outcome file (`outcomes/0067.md`) is where the
build-time results are to be recorded.
