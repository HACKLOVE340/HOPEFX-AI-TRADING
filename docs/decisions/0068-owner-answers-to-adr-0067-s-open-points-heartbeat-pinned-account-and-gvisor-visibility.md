# 0068. Owner answers to ADR 0067's open points: heartbeat, pinned account and gVisor visibility

- Status: accepted
- Date: 2026-11-30
- Accepted by: the platform owner (hacklove340), who answered the points below in
  the session question dialog on 2026-11-30, the same day as ADR 0067. Recorded
  by an agent; the owner made the decisions. **Design only. Nothing is built or
  measured.**
- Extends: ADR 0067, which stays accepted and unedited (an accepted record is
  immutable). Where this record and ADR 0067 differ, this record governs.
- Refines: ADR 0065 item 2 (the pinned owner account) and ADR 0067 sections 4, 5
  and 7.
- Leaves in force: everything else in ADRs 0059, 0060, 0062, 0065 and 0067,
  ADR 0022, and every risk gate, kill switch, staleness and drift check. Live
  trading stays disabled.

## Context

ADR 0067 left three points that its own text flagged. First, section 5 says a
missed detector heartbeat is a compromise signal, and section 4 reads as if it
might also take the platform-wide new-order halt; the ADR said it did not, and
asked to be checked. Second, section 4 makes the order halt clearable only by the
pinned owner account, which ADR 0065 item 2 records as the owner-stated, UNVERIFIED
identifier, so the ADR's own Consequences admit that a halt could be tripped in a
state nobody can clear. Third, section 7 said host-side eBPF may not see inside a
gVisor sandbox and left the in-guest detector open. The owner answered all three.
Nothing here is built, and nothing about Tetragon, Falco or gVisor was read at
source or run.

## Options considered

- **Missed heartbeat also halts new orders.** Costs: a detector that is only slow,
  restarted or starved of CPU stops trading, so an outage is treated as a breach.
  Rejected by the owner.
- **Missed heartbeat locks the terminal and alerts the owner; orders stop only on
  hard evidence** (chosen). Costs: a detector silenced on purpose by an attacker
  does not halt trading by itself. The terminal is locked and the owner alerted,
  and the owner accepts the gap.
- **Leave the pinned account unverified, so the order-halt clear fails closed for
  everyone until someone confirms it.** Costs: a halt could be tripped with nobody
  able to clear it. Rejected by the owner.
- **Verify the pinned account at first deploy, and keep the terminal disabled if
  it fails** (chosen). Costs: the terminal cannot be enabled until an account that
  exists, is superadmin and has 2FA is named; the startup check is new code.
- **Treat host-side eBPF as covering the guest.** Costs: probably false under
  gVisor, so detection would look complete and not be. Not chosen.
- **Name gVisor's own runtime monitoring as the candidate in-sandbox detector,
  unverified** (chosen). Costs: it is recalled, not read, and may not give the
  visibility needed.

## Decision

Design only.

### 1. A missed heartbeat only locks the terminal and alerts the owner

Owner decision, 2026-11-30. The dead-man switch of ADR 0067 section 5 locks the
terminal and alerts the owner, and does nothing else. **New orders stop only on
hard evidence of compromise: a canary key used, or a Tetragon enforcement event.**
Those two are the only triggers for the full response of ADR 0067 section 4 (kill
the runner, cut its network, revoke sessions and agent credentials, trip the
terminal kill switch, refuse new orders platform-wide until the owner clears with
fresh 2FA; open positions keep their stop-loss and take-profit and are not
force-closed). A silent detector can be an outage as well as an attacker, and the
owner chose not to halt trading on that ambiguity. Heartbeat interval and
tolerance stay unchosen.

### 2. The pinned owner account is verified on first deploy

Owner decision, 2026-11-30, resolving the cost recorded in ADR 0067. At startup
the platform checks that the named account exists, holds the superadmin role and
has 2FA enrolled. If any check fails, the terminal stays disabled. The terminal
therefore cannot be running, and so the order halt cannot be triggered, in a state
where nobody can clear it. The named account is still the identifier recorded in
ADR 0065 item 2; this record does not choose or confirm it, writes it nowhere, and
the existing fail-closed behaviour of `security/owner_account.py` is unchanged.
The startup check is not built.

### 3. gVisor visibility: the limit is larger, and the candidate detector is named

Host-side eBPF probably sees only the gVisor sentry process and its file proxy,
not the guest's syscalls, so an unexpected exec inside the runner is probably not
observable from the host. What host-side eBPF can still see is the sentry itself
doing something it should not (an unexpected exec, a secret-path open or a network
attempt from its own process), which is the signature of an escape. The candidate
in-sandbox detector is **gVisor's own runtime monitoring (its seccheck/trace
points), which can feed Falco**. **UNVERIFIED:** this is recalled, not read at
source. It must be checked in gVisor's documentation and source, and tried on the
VPS, before anything relies on it. If it does not give in-guest exec and file
visibility, ADR 0067 section 3's detection of the guest has to be revisited.

### Unchanged

Everything not named above, including every risk gate, kill switch, staleness and
drift check, the live-trading-disabled rule, ADR 0022, and the read-only VPS check
of directive 39 as extended by ADR 0067.

## Consequences

Easy: the halt is tied to evidence rather than to silence, and the terminal can
never be enabled into a state where a tripped halt has no one able to clear it.

Hard, deliberately: an attacker who silences the detector without tripping a
canary or an enforcement event locks the terminal but does not stop trading. The
terminal cannot be enabled until a verifiable pinned account exists. The in-guest
detector is unproven, and without it the "unexpected exec" trigger may not exist
for the guest at all.

## Evidence

Owner decisions in the session question dialog, 2026-11-30. Nothing was run on
the production VPS and no tool named here was installed or read at source. The
gVisor monitoring claim is explicitly unverified. Re-runnable today: `python
scripts/adr.py --check` for the record's form.
