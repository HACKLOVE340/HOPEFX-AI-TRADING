# Superadmin terminal containment — red-team / blue-team tabletop, 2026-11-30

- State: **tabletop only.** Requested by the owner on 2026-11-30. No exploit was
  run against any host. No offensive tooling was used, and no network target was
  touched. Nothing here is built, so **every finding is unmeasured**, including
  each likelihood, which is the author's estimate.
- Design under review: [ADR 0059](../decisions/0059-a-sandboxed-superadmin-terminal-presence-actions-and-owner-self-approval.md),
  [0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md),
  [0065](../decisions/0065-superadmin-terminal-on-one-vm-with-gvisor-and-the-owner-stated-pinned-account.md),
  [0067](../decisions/0067-layered-containment-and-escape-response-for-the-one-vm-superadmin-terminal.md),
  [0068](../decisions/0068-owner-answers-to-adr-0067-s-open-points-heartbeat-pinned-account-and-gvisor-visibility.md)
  and [TERMINAL_DESIGN.md](TERMINAL_DESIGN.md).
- Method: the `threat-modelling` skill. Stages are identify (STRIDE), path
  (attack tree), map (control plus its call site plus its dependency-down
  behaviour) and require (a test that injects the threat).
- Proposed follow-up: [ADR 0069](../decisions/0069-terminal-red-blue-hardening-for-the-one-vm-design.md),
  status **proposed**. It needs an owner decision and changes nothing until the
  owner accepts it.

## Evidence labels

| Label | Meaning |
|---|---|
| **read** | A line in this repository that was read, not executed |
| **design** | Stated in an accepted ADR or TERMINAL_DESIGN.md; no code exists |
| **MISSING** | Neither the design nor the code provides it |
| **UNVERIFIED** | A claim about third-party tool behaviour. gvisor.dev and tetragon.io were unreachable from this session (DNS refused by the session's network policy), so nothing was read at source |

Claims about the behaviour of gVisor, Tetragon and Falco below are **UNVERIFIED**.
They include whether Tetragon's SIGKILL stops a call before it completes, what
gVisor's runtime monitoring exposes, and whether events are lost under load.
They must be read at source before anything relies on them.

## 1. Attack tree

The root goal is that **an attacker acts with host-root or owner authority while
the platform's record and halt say otherwise.** There are four branches: A
escape, B blind, C impersonate, and D abuse the response. The red paths follow.

Likelihood is an **estimate**, given relative to a terminal that is off by
default and used rarely. L means rare and needs a 0-day or insider. M means a
plausible skilled attacker. H means cheap or likely by accident.

| Id | Branch | Path | Preconditions | Steps (tabletop) | Impact | Likelihood (estimate) | Layer meant to stop it |
|---|---|---|---|---|---|---|---|
| R01 | A | gVisor sentry escape to host root on the one VM | A live session, a gVisor sentry flaw plus a host-kernel flaw reachable from the sentry's reduced syscall set | Shell → trigger the sentry bug → act as the sentry process on the host → host-kernel bug → root | Root on the host that holds the broker keys, `DATABASE_URL` and the order path (ADR 0065 residual) | L | gVisor (box); sentry-level host eBPF (0068 §3); vault (0067 §2) |
| R02 | A | After root: trade or withdraw **outside** the platform's order path | R01 | Read the broker credentials from API process memory (the vault unlocks them there, 0067 §2) → call the broker directly from the host | Orders and transfers that no platform latch sees. The new-order halt and the terminal lock both run on the compromised host | L (given R01: H) | **None on-host.** Only the off-host witness alerts (0067 §7); a broker-side control would be needed |
| R03 | A | After root: the order channel and the kill-switch latch in Redis | R01, or the vault's netns allows Redis | Publish an `order_request` on the unauthenticated bus (CLAUDE.md 2026-11-22 note), or clear the `ks:latch` key | Orders routed around the halt; peer pods un-halted | L–M | Vault netns lists the database and brokers only (0067 §2); **Redis not listed** |
| R04 | B | Kill or starve the detector, then act | Host root (R01) or a sentry-level foothold | Stop Tetragon/Falco, or flood events until they drop | Silent window. 0068 §1: a missed heartbeat **only** locks the terminal and does not halt orders | M given R01 | Dead-man heartbeat (0067 §5); off-host witness |
| R05 | B | Forge or replay the heartbeat | Host root; the heartbeat signing key on the same host | Kill the detector, keep emitting heartbeats with the on-host key, or replay captured ones | Witness sees "healthy"; dead-man switch never fires | M given R01 | Heartbeat (design gives no auth, sequence or freshness: **MISSING**) |
| R06 | B | Avoid the canaries | Shell; `/repo:ro` snapshot in the runner (TERMINAL_DESIGN §5) | Read the design docs, including this one, the detector policy and canary-path names from the snapshot → never touch them | Canary layer silent; only enforcement events remain as a halt trigger | H if canary paths are in the repo | Canary tokens (0067 §3) |
| R07 | B | Detector cannot see the guest at all | gVisor under host eBPF (0068 §3) | Act entirely inside the sentry's emulated kernel; host sees only sentry activity | "Unexpected exec in runner" trigger does not exist | H (design's own expectation, UNVERIFIED) | gVisor runtime monitoring → Falco (0068 §3, UNVERIFIED) |
| R08 | B | Tamper with or suppress the off-host log | Host root; the sink's write credential on the host | Delete or rewrite pending entries before they ship; stop shipping; or overwrite the sink if the credential allows it | The record of the escape is lost. The witness is the one host-independent layer (0067 §7) | M given R01 | Off-host sink (unnamed, directive 39) |
| R09 | C | 2FA phishing (real-time relay) | Superadmin lured to a relay page | Relay password and TOTP to the real login; obtain a `two_factor_verified` token; immediately open a terminal with the same or next code | Attacker holds a terminal session as the superadmin | M | `require_superadmin_2fa` (read: `api/superadmin/_shared.py:33`); step-up TOTP (design S1/S2). TOTP is not phishing-resistant |
| R10 | C | TOTP code replay inside its window | A shoulder-surfed or relayed code | Reuse the same code for the step-up within ~90 s | Step-up satisfied without a fresh factor | M | `verify_totp(..., valid_window=1)` (read: `auth/service.py:466`). No used-code store was found in `auth/`, `api/auth.py` or `database/user_models.py` (read): **MISSING** |
| R11 | C | Session/token theft | Malware or XSS in the superadmin's browser | Steal the access token; refresh keeps `two_factor_verified` from the session (read: `auth/service.py:1060-1069`) | Every route that only checks the claim is open; the terminal needs a step-up, so the attacker still needs a code | M | Step-up on create/attach (design S2, T-12) |
| R12 | C | Binary-hash allowlist bypassed through an interpreter | Guards trust "signed binary hash + cgroup" (0067 §6) | Run arbitrary code under an allow-listed interpreter (python3, sh); the exec'd binary hash matches | Kernel-verified identity says "the API" or "the gateway" while running attacker code | H | Identity guard (0067 §6) — **the API is Python, so its binary hash is the interpreter's, shared with any Python process** |
| R13 | C | Token minted inside the box presented outward | Shell in runner | Steal a token (for example a pasted one) and present it from the box | Refused by design (0067 §6), but only if the guard reads peer identity on every call | L | Identity guard; "how identity is read" not chosen (0067 §6) |
| R14 | D | False alarm as denial of service on trading | Anyone who can touch a canary path or trip an enforcement rule (a superadmin's own session, a backup job, `security/antivirus.py`, a `grep -r`) | Read a canary file → full response → **platform-wide new-order halt** that only the pinned owner can clear | New trading stops until the owner is reachable with fresh 2FA | H by accident, M on purpose | Trigger narrowness (0067 Consequences); "canary **use**" is undefined (read vs authenticate) |
| R15 | D | "Unreadable latch counts as engaged" as an off switch | Disk full, permissions changed, or the latch file deleted or corrupted | Fill the shared volume → latch read fails → halt | Trading halts with no compromise at all | M | Fail-closed latch (0067 §4.4) — correct direction, but needs its own volume and alert |
| R16 | D | Any superadmin can trip, one account clears | A rogue or compromised superadmin | Trip the terminal kill switch or a canary repeatedly | Repeated halts. Clearing needs the single pinned owner | M | Two-sided asymmetry is deliberate (0060 O6, 0068 §2) |
| R17 | C | First-deploy owner-account check raced or spoofed | Pin identifier type undecided: `sub` is `user.id` (read: `auth/service.py:1301`), while the pin is a stated name | (a) Before deploy, register or rename an account so that the name resolves to an attacker-controlled user. (b) Pass the startup check, then demote or reset the owner's 2FA, because the check runs only at startup. (c) Swap the pin file between `stat()` and `read_text()` (read: `security/owner_account.py:54-64` stats the path, then reopens it by name; directory ownership is not checked) | The wrong account can clear the halt, or the check is satisfied once and goes stale | L–M | `security/owner_account.py` fail-closed pin (read); 0068 §2 startup check (design) |
| R18 | A | Runner image supply chain | A compromised base image, package or `runsc` release | Poisoned layer ships a backdoor or a tool that looks for canaries | Code in the box from the first keystroke, aware of the design | L–M | Digest pin (TERMINAL_DESIGN §5); runsc checksum (0065 §1); T-14 manifest check — no signature verification or SBOM gate on the runner image: **MISSING** |
| R19 | C | Operator / social engineering | A message that appears to come from the owner or an agent | "Paste this into the terminal" or "clear the halt, it is a false positive" | Attacker command runs with full superadmin attribution; halt cleared during a real escape | M | Recording (attribution after the fact); ADR 0022 (agents draft only); E3 (agents refused at routes) |
| R20 | C | TOCTOU on the approval digest | A 2FA approval "bound to the specific action" (0067 §6) on an interactive PTY | Approve a displayed action → the stream sends different bytes after the approval, or the digest covers a description rather than the bytes executed | An approved action differs from the executed one | M | Digest binding (design, form not chosen). Prior art: single-use atomic consume (read: `security/authorized_scan/store.py:300`); order-bound tokens (read: `risk/approval_tokens.py`) |
| R21 | B | Halt enforced at one path only | The halt latch consulted by "the pre-trade path" (0067 §4.4) | Submit through another path: the engine fallback, SmartRouter, `core.main_loop`'s FIX router, mobile or copy-trading routes | New orders continue during the "halt" | M | Latch call sites not specified; the existing kill switch is consulted in about 20 modules (read, by grep), and the new latch must reach every one |
| R22 | A | Cross-tenant side channel / resource starvation | Shared CPU and memory with the trading engine (0065 cgroup slice, sizes unchosen) | Saturate memory bandwidth or caches; sentry overhead unmeasured | Trading-loop latency, missed SL/TP management | M | cgroup slice (0065); limits O4 open |

## 2. Coverage matrix (blue team)

For each path: the control, where it lives, how the attack is detected, and the
response. "Exists" means **design**, **code** (with a file:line that was read)
or **MISSING**.

| Id | Control | Exists | Detection signal | Response |
|---|---|---|---|---|
| R01 | gVisor sandbox; sentry-level host eBPF rules | design (0065, 0068 §3) | Sentry process exec, secret-path open or network call (UNVERIFIED that rules can scope to the sentry) | Full 0067 §4 response |
| R02 | Broker-side containment: IP allow-list, withdrawal lock and per-key limits held **at the broker**; a periodic off-host reconcile of broker positions against the platform ledger | **MISSING** | Off-host reconcile divergence | Revoke the broker key at the broker (owner, out of band) |
| R03 | Vault netns denies Redis; order channel authenticated | **MISSING** (Redis unlisted; channel unauthenticated, CLAUDE.md 2026-11-22) | Unexpected connection from the vault or the sentry to Redis | Full response |
| R04 | Heartbeat to the witness | design (0067 §5, 0068 §1) | Missed heartbeat | Terminal lock + alert only (by owner decision) |
| R05 | Authenticated heartbeat: monotonic sequence, nonce or challenge from the witness, key not readable by host root (TPM or remote challenge) | **MISSING** | Sequence gap, stale challenge, reused nonce | As R04, plus "witness mistrust" alert |
| R06 | Canary paths and detector policies as per-deployment secrets **outside** the repo snapshot; the snapshot is built from the commit, not the live tree | **MISSING** (snapshot contents O2 open) | Canary use | Full response |
| R07 | gVisor runtime monitoring → Falco | design, UNVERIFIED (0068 §3) | Guest exec/open events | Full response if an enforcement rule; else alert |
| R08 | Off-host append-only witness; host holds append-only (not overwrite) credential; witness-side chain verify | design, sink unnamed (0067 §5) | Witness-side gap or chain mismatch against local chain | Alert; treat as compromise |
| R09 | Phishing-resistant factor (WebAuthn, origin-bound) for terminal create/attach and halt clear | **MISSING** (TOTP only) | Login from new ASN/device | Refuse; alert owner |
| R10 | Single-use TOTP: reject a time step already accepted for this user | **code** since 2026-11-30 (`auth/totp_replay.py`, commit `1c3fe71da`). Shared across workers since 2026-12-06 through `totp_used_steps` (migration `a7t8o9t0p1s2`, fail closed if the database cannot record the step); see the follow-up in §5 | Second use of the same step | Refuse; audit `totp_replay` |
| R11 | Step-up on create and attach; one-use 30 s attach ticket; origin check | design (S2, S3, T-12) | Step-up failures | Refuse |
| R12 | Identity = cgroup + dedicated uid + **script/entrypoint integrity** (e.g. a signed, read-only, root-owned code path plus a peer-credential socket per role), not interpreter hash | **MISSING** (0067 §6 names binary hash) | Peer uid/cgroup not the expected one | Refuse; audit |
| R13 | Peer-credential (SO_PEERCRED) check on every guarded call | design (mechanism unchosen, 0067 §6) | Peer is in the runner cgroup | Refuse; enforcement event |
| R14 | Define canary **use** as authenticating with the decoy (a decoy key presented to a decoy endpoint), not reading the file. Exclude known scanners by identity. A grace stage alerts before halting on a read | **MISSING** (undefined in 0067/0068) | Decoy credential presented | Full response (only on use) |
| R15 | Latch on its own small volume; free-space alert before fail-closed | **MISSING** (direction correct, 0067 §4.4) | Latch read error | Halt (stays fail-closed) + distinct "latch unreadable, not an alarm" alert |
| R16 | Rate-limit and attribute trips; trips by a non-owner are audited to the witness | partial design (0060 O6) | Trip frequency per actor | Alert owner; no change to who may trip |
| R17 | Pin by immutable user id, not by name. Re-check exists + superadmin + 2FA at **every** clear, not only at startup. Open the pin with `O_NOFOLLOW` and `fstat` the descriptor; check the parent directory is root-owned | code partial (read: `security/owner_account.py:51-74`); startup check design (0068 §2) | Check failure | Terminal disabled; clear refused |
| R18 | Signed image (cosign or equivalent) verified at start, SBOM through `ai/supply_chain`, a rebuilt-from-source runsc checksum | partial design (digest pin, checksum) | Signature/digest mismatch | Refuse to start runner |
| R19 | Halt clear requires a second channel (owner confirms out of band) during an open alarm; banner states "nobody will ask you to paste a command" | **MISSING** | — | Process, not code |
| R20 | Approval binds a canonical digest of the **exact bytes** to be executed, or of a fixed allow-listed action id and arguments. Single-use, atomic consume, short TTL. For free-form PTY input there is no discrete action, so approval covers the session, not commands | **MISSING** (form unchosen) | Digest mismatch at execute | Refuse; audit |
| R21 | New-order latch read at **every** submit chokepoint, proved by an extension of `tests/unit/test_no_order_route_skips_the_gate.py` | **MISSING** | — | Refusal at each path |
| R22 | Measured cgroup limits below the engine's share; latency SLO alarm | design, sizes unmeasured (0065) | Engine latency breach | Kill runner (terminal-only) |

## 3. Gaps ranked

Ranking combines impact if exploited with how cheap the path is. It is the
author's judgment, not a measurement.

1. **R02/R03 — after host root, the on-host halt is not a control.** The latch,
   the terminal lock and the kill switch all run on the compromised host, and the
   attacker holds the broker keys and does not need the platform's order path.
   Only an off-host or broker-side control helps. Owner decision. Live trading is
   disabled today, which caps the current impact.
2. **R14/R15 — the alarm is a cheap trading off switch.** "Canary use" is
   undefined, and an unreadable latch halts trading. A backup, an antivirus scan
   or a full disk could stop trading until one person is reachable. Cheap fix.
3. **R06/R07 — the detector may see nothing, and the attacker can read the
   design.** The runner's `/repo:ro` snapshot exposes canary placement and the
   policies. Host eBPF probably sees only the sentry. Cheap fix for R06; R07 needs
   measurement on the VPS.
4. **R12 — binary-hash identity cannot tell Python programs apart.** Cheap
   design change.
5. **R05/R08 — heartbeat and witness have no stated authentication, and the
   keys sit on the host.** Owner decision (the sink is unnamed).

Next: R10 (TOTP replay; **fixed in code 2026-11-30, `1c3fe71da`**, per process only), R21 (halt chokepoints, cheap), R17 (pin by id,
re-check at clear, cheap), R09 (WebAuthn, owner decision), R20 (approval digest
form), R18, R19, R22, R16, R11, R13, R04, R01.

## 4. Security requirements and tests a future implementation must pass

These continue TERMINAL_DESIGN §10. Each test must fail on the tree before its
fix, and each injects the threat.

| Id | Requirement | Test (injects the threat) | Closes |
|---|---|---|---|
| T-15 | A canary halts only on decoy-credential **use**; a file read alone alerts | Fake detector emits `canary_read` → no halt, alert; emits `canary_used` → halt | R14 |
| T-16 | An unreadable latch halts **and** raises a distinct "latch unavailable" alert; the latch volume is separate | Make the latch unreadable → `assess()` refuses, alert kind is `latch_unavailable`, not `compromise` | R15 |
| T-17 | The new-order latch is consulted at every submit path | Extend the order-route gate scan: every path that reaches a broker `place_order` also reads the latch; engaging the latch refuses on each | R21 |
| T-18 | A TOTP time step accepted once is refused the second time for that user | Verify the same code twice → second refused, audited `totp_replay` | R10 |
| T-19 | Identity guard refuses a peer in the runner cgroup or with an unexpected uid, even if its exe hash matches the allow-list | Present from a process with an allow-listed interpreter in the wrong cgroup → refused | R12, R13 |
| T-20 | Heartbeat carries a monotonic sequence and answers a witness challenge; replay or gap is detected | Replay a captured heartbeat; skip a sequence → witness flags | R05 |
| T-21 | Witness detects suppression: a local chain head ahead of the witness for more than N intervals alerts | Hold back shipping → alert | R08 |
| T-22 | The runner snapshot contains no canary path, detector policy or this document | Build the snapshot → scan for the canary manifest and policy files → none | R06 |
| T-23 | The owner pin is read by descriptor (`O_NOFOLLOW`, `fstat` on the fd), the parent directory is root-owned, and the pin is an immutable user id | Swap the file for a symlink between check and read; make the parent writable → nobody is owner | R17 |
| T-24 | Halt clear re-verifies exists + superadmin + 2FA-enrolled + fresh step-up at the moment of clearing | Demote the pinned account after startup → clear refused | R17 |
| T-25 | An approval digest covers the exact canonical action and is consumed atomically once | Approve A, submit B → refused; submit A twice concurrently → one wins | R20 |
| T-26 | Runner start refuses an image whose signature or SBOM check fails | Tamper with the image manifest → start refused | R18 |
| T-27 | (VPS, marked) A sentry-level exec, secret-path open and outbound connect are each observed by the host detector, and a guest exec by the in-guest source | Integration on the VPS | R01, R07 |
| T-28 | (Off-host) Broker positions reconcile against the platform ledger from outside the VPS; divergence alerts | Inject an out-of-ledger position in a broker fake → alert | R02 |

## 5. Campaign entries (open)

`ai/redteam/campaign.py` is in memory and has no persisted form, so the entries
are listed here using its `Finding` field names. Each was put through
`RedTeamCampaign.report()` in a scratch run to validate the vocabularies. The
values are: `status="open"`, `confidence="low"` (tabletop),
`affected_environment="design (not built)"`, `asset_owner="hacklove340"`,
`reporter="agent:terminal-redblue-2026-11-30"`, `regression_test` = the T-id
named (not yet written). Closure needs a different person and that test failing
on the pre-fix tree (`transition()` enforces both).

| finding_id | title | surface | severity | vulnerability_class | reproducer (tabletop) | regression_test |
|---|---|---|---|---|---|---|
| TRB-01 | After host root, on-host halt is not a control | one-VM host / broker keys | critical | Containment / blast radius | R01 then R02 | T-28 |
| TRB-02 | Redis order channel and kill latch reachable outside the vault list | vault netns, Redis | high | Network segmentation | R03 | T-17 |
| TRB-03 | Canary "use" undefined; read trips platform halt | canary layer → new-order halt | high | DoS via security control | R14 | T-15 |
| TRB-04 | Unreadable latch halts trading with no compromise | halt latch | medium | DoS via fail-closed | R15 | T-16 |
| TRB-05 | Canary and policy placement readable from runner snapshot | `/repo:ro` | high | Information disclosure | R06 | T-22 |
| TRB-06 | Host eBPF may not see guest activity | detector under gVisor | high | Detection gap | R07 | T-27 |
| TRB-07 | Binary-hash identity shared by every Python process | identity guard | high | Authentication | R12 | T-19 |
| TRB-08 | Heartbeat has no authentication, sequence or freshness | dead-man switch | medium | Integrity | R05 | T-20 |
| TRB-09 | Witness suppression and key on host | off-host sink | high | Repudiation | R08 | T-21 |
| TRB-10 | TOTP code reusable within window. **Fixed in code 2026-11-30, commit `1c3fe71da`**; status fixing until a different person closes it | `auth/service.py` `verify_totp`, `api/two_factor.py` `_verify_totp` | medium | Authentication replay | R10 | T-18 = `tests/unit/test_totp_code_is_single_use.py` |
| TRB-11 | TOTP is phishable for terminal and halt clear | step-up | medium | Authentication | R09 | T-24 |
| TRB-12 | Owner pin: name vs id, startup-only check, stat-then-read | `security/owner_account.py:51-74` | medium | TOCTOU / identity | R17 | T-23, T-24 |
| TRB-13 | Approval digest form and single use unspecified | 0067 §6 | medium | TOCTOU | R20 | T-25 |
| TRB-14 | New-order latch call sites unspecified | order paths | high | Dead control risk | R21 | T-17 |
| TRB-15 | Runner image lacks signature/SBOM gate | runner image | medium | Supply chain | R18 | T-26 |
| TRB-16 | Halt clear during alarm relies on one channel | operator process | medium | Social engineering | R19 | (process review) |

**Follow-up to TRB-10 (closed 2026-12-06, Greptile P2 on PR 420):** the used-step
ledger in `auth/totp_replay.py` was held in process memory, so with N API workers one
code could be accepted up to once per worker. The (user, step) pair is now also
inserted into `totp_used_steps`, whose primary key is the atomic claim; if the
database cannot record it the code is refused. Covered by
`tests/unit/test_totp_step_is_single_use_across_workers.py` (three of its four
cases fail with the shared layer removed). Not exercised against PostgreSQL with
real concurrent workers; the guard is the primary key, as for the Stripe ledger.

## 6. Stale statements found

- TERMINAL_DESIGN.md T2 and §6 say `security/authorized_scan/store.py` `audit()`
  takes no lock. It does now (read: `store.py:456-465`, `interprocess_lock`,
  fixed 2026-11-12). The lesson stands; the description of the current code is
  stale. A dated update bullet was added there.

## 7. Not verified

Everything. No component exists. The behaviour of gVisor, Tetragon and Falco was
not read at source, because the hosts were unreachable. Likelihoods are
estimates. The code facts cited were read and not executed. No VPS check was run.
