# 0069. Terminal red-blue hardening for the one-VM design

- Status: proposed
- Date: 2026-11-30
- Decided by: **nobody yet.** An agent drafted this record from the red/blue
  tabletop the owner asked for on 2026-11-30
  ([TERMINAL_RED_BLUE_2026-11-30.md](../security/TERMINAL_RED_BLUE_2026-11-30.md)).
  The owner has not chosen any option. It extends ADRs 0065, 0067 and 0068 and
  edits none of them. Nothing in it is built. An outcome file is added only when
  the owner accepts an option.

## Context

The tabletop found five top gaps in the accepted one-VM design:

- **(1) After host root, the on-host order halt is not a control.** The
  attacker holds the broker keys and does not need the platform's order path.
- **(2) The alarm is a cheap trading off switch.** "Canary use" is undefined,
  and an unreadable latch halts trading.
- **(3) The detector may see nothing, and the runner can read the design.** The
  runner's repository snapshot can expose canary placement and detector
  policies, and host eBPF probably sees only the gVisor sentry.
- **(4) Binary-hash identity cannot tell Python programs apart.**
- **(5) The heartbeat and the witness have no stated authentication, and their
  keys sit on the host.**

Gaps (2), (3) and (4) can be closed by clarifying the design. Gaps (1) and (5)
need owner choices. Nothing was measured, and claims about tool behaviour are
unverified.

## Options considered

- **A. Leave ADRs 0065/0067/0068 as they are; track the findings as open
  campaign entries only.** Costs: the design keeps a halt that a backup job can
  trip and an identity guard that cannot tell programs apart. Implementers would
  build to those.
- **B. Adopt the cheap clarifications only** (recommended as the minimum).
  These are:
  - a canary halts only on decoy-credential *use*;
  - the latch sits on its own volume with a distinct "unavailable" alert;
  - canary paths and detector policies are kept out of the runner snapshot,
    which is built from the commit;
  - identity is uid plus cgroup plus a peer-credential socket, not interpreter
    hash;
  - single-use TOTP steps;
  - the new-order latch is read at every submit chokepoint;
  - the owner pin is an immutable user id, re-checked at every clear and read by
    descriptor.

  Costs: about 2–4 engineer-days of tests and code when the terminal is built.
  No owner trade-off.
- **C. B plus host-independent controls** (recommended). These add:
  - broker-side containment: IP allow-list, withdrawal lock and per-key limits
    set at the broker;
  - an off-host reconcile of broker positions against the ledger;
  - an authenticated, challenge-response heartbeat whose key host root cannot
    read;
  - a phishing-resistant factor (WebAuthn) for terminal create/attach and for
    clearing the halt.

  Costs: depends on what the broker offers (unverified), needs an off-host
  service, and needs WebAuthn enrolment for the owner.
- **D. Return to the second VM of ADR 0060.** Costs: another VPS and its
  administration. This removes gap (1) at the root, because an escape then lands
  on a box with no broker keys. ADR 0065's revisit trigger already names this
  for when live trading is switched on.

## Decision

None yet. The recommendation is C, with D at the ADR 0065 revisit trigger, but
it is for the owner to choose. Until the owner decides, the terminal stays off,
as ADR 0065 already requires.

## Consequences

If C is chosen, TERMINAL_DESIGN §10 gains tests T-15 to T-28 as release gates
for the terminal. Each must fail before its fix. If A is chosen, the 16 TRB
findings stay open and their regression tests stay unwritten. In every option,
no risk gate, kill switch, staleness or drift check moves, and live trading stays
disabled.

## Evidence

Tabletop only: [TERMINAL_RED_BLUE_2026-11-30.md](../security/TERMINAL_RED_BLUE_2026-11-30.md).

- Code facts were read, not executed:
  - `auth/service.py:466` (TOTP `valid_window=1`, no used-code store found);
  - `auth/service.py:1301` (`sub` is `user.id`);
  - `security/owner_account.py:51-74` (stat, then read by path).
- gvisor.dev and tetragon.io were unreachable from the session, so tool
  behaviour is UNVERIFIED.
- Re-runnable: `python scripts/adr.py --check`.
