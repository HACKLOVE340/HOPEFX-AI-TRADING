# 0070. Owner accepts option C of 0069 (terminal red-blue hardening)

- Status: accepted
- Date: 2026-11-30
- Decided by: the platform owner, who chose all four items below in the
  session question dialog on 2026-11-30. Recorded by the coordinating session,
  which put the questions to the owner itself. ADR 0069 (proposed, drafted by an
  agent) holds the options and is not edited; committed records are immutable.
- Extends: ADRs 0065, 0067, 0068. Takes its options from 0069.
- Leaves in force: every risk gate, kill switch, staleness and drift check;
  live trading stays disabled. Nothing here is built.

## Context

The red/blue tabletop ([TERMINAL_RED_BLUE_2026-11-30.md](../security/TERMINAL_RED_BLUE_2026-11-30.md))
found 16 gaps in the one-VM terminal design; ADR 0069 laid out options A to D.

## Options considered

- **A. Track only.** Rejected: leaves all 16 findings open.
- **B. Cheap clarifications only.** Rejected: does nothing about host root.
- **C. Cheap plus host-independent controls** (chosen).
- **D. Second VM now.** Deferred to the live-trading trigger.

## Decision

The owner chose, on 2026-11-30:

1. **Option C.** The cheap clarifications plus host-independent controls: a
   broker-side IP allowlist, a withdrawal lock and key-scope limits, an off-host
   reconcile of broker positions, a challenge-response heartbeat, and WebAuthn
   for the terminal and for the halt clear. Gap 1 (host root defeats every
   on-host halt) is a **release blocker for live trading**: a second VM (D) is
   required before live trading is switched on, at ADR 0065's revisit trigger.
2. **Canary "use" means presenting the decoy credential.** Only an
   authentication or connection attempt with it halts new orders; a read of a
   canary file (backup, antivirus scan, grep) only alerts.
3. **The latch lives on its own small volume**, with its own "latch
   unavailable" alert, and still fails closed.
4. **The owner pin is the immutable user id** (the token `sub`), re-checked
   at every clear and not only at startup.

The terminal stays off until these are built and their tests T-15 to T-28 pass.

## Consequences

TERMINAL_DESIGN §10 gains tests T-15 to T-28 as release gates for the terminal;
each must fail before its fix. Live trading cannot be switched on until a second
VM exists (gap 1). A false canary trip from a backup or scan no longer halts
trading. No risk gate, kill switch, staleness or drift check moves.

## Evidence

- docs/security/TERMINAL_RED_BLUE_2026-11-30.md
- docs/decisions/0069-terminal-red-blue-hardening-for-the-one-vm-design.md
