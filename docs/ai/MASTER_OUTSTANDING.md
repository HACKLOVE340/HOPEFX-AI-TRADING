undefined

### 2026-10-07 continuation — paper tracker identity at closure

After a broker bracket closes, the engine captures the matched tracker object's identity and its symbol, side, quantity, and entry price. `PositionTracker.close_position` rechecks those values under its own lock before mutating the tracker. A same-ID replacement or changed exposure refuses, leaving the broker closure pending and withholding the risk-close notice. Other tracker callers retain the existing close API through the optional expected evidence.

Executed evidence: two injected races on the exact parent sources failed first (26 bridge tests, two failures): same-ID replacement and changed quantity. The draft passes 70 available local unit tests. New test Ruff and compilation pass. Production Ruff retains 46 baseline diagnostics with none added. Transcript: `evidence/flows/paper-tracker-identity/command-transcript.json`.

OPEN: the PositionTracker itself remains process-local. Cross-worker closure delivery/acknowledgement and real Redis/deployed runtime still need an ownership contract and verification. Full repository pre-commit and complete pytest are unverified in this partial workspace; the owner's later-verification handoff remains in force. Live strategy signals remain off.
