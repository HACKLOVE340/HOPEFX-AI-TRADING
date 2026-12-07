# Sandboxed superadmin terminal — threat model and design

- State: **design only. Nothing here is implemented or switched on.** The
  runner goes on a separate VM (owner, 2026-11-12, [ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md)); no VM host
  exists in the build environment, so the terminal stays design only until the
  owner provides one.
- **Update 2026-11-25 ([ADR 0065](../decisions/0065-superadmin-terminal-on-one-vm-with-gvisor-and-the-owner-stated-pinned-account.md)):**
  the separate-VM host rule below (§5 "Host", O1, P3) is superseded by ONE VM
  behind gVisor, flag off and runner unit masked; the other guardrails stand.
  Still design only; the `/dev/kvm` check on the VPS is outstanding.
- **Update 2026-11-30 ([ADR 0067](../decisions/0067-layered-containment-and-escape-response-for-the-one-vm-superadmin-terminal.md)):**
  extends ADR 0065 (does not supersede it) with layered containment (vault
  confinement, eBPF detection with in-kernel kill, canary tokens), an automatic
  escape response that ends in a platform-wide NEW-order halt cleared only with
  fresh owner 2FA (open positions keep SL/TP, not flattened), an off-host
  hash-chained witness with a dead-man heartbeat, and kernel-verified identity.
  Design only. The sections below are not yet revised for it; where they differ
  (for example §3 trust boundaries, §4 STRIDE, §9 abuse cases, §12 phases) ADR
  0067 adds to them, and does not remove any guardrail.
- **Update 2026-11-30 ([ADR 0068](../decisions/0068-owner-answers-to-adr-0067-s-open-points-heartbeat-pinned-account-and-gvisor-visibility.md)):**
  extends ADR 0067: a missed heartbeat only locks the terminal and alerts; new
  orders stop only on a canary use or a Tetragon enforcement event; the pinned
  owner account is verified at first deploy, else the terminal stays disabled;
  host eBPF probably sees only the gVisor sentry (gVisor runtime monitoring is the
  unverified candidate for in-guest detection). Design only.
- **Update 2026-11-30 (red/blue tabletop):** [TERMINAL_RED_BLUE_2026-11-30.md](TERMINAL_RED_BLUE_2026-11-30.md)
  lists 22 attack paths, a coverage matrix, 16 open campaign entries (TRB-01..16)
  and tests T-15..T-28; follow-up options are in the PROPOSED
  [ADR 0069](../decisions/0069-terminal-red-blue-hardening-for-the-one-vm-design.md).
  It also corrects T2 and §6 below: `security/authorized_scan/store.py` `audit()`
  now takes an inter-process lock (fixed 2026-11-12); the race lesson stands,
  but the description of that store is out of date.
- Decision: [ADR 0059](../decisions/0059-a-sandboxed-superadmin-terminal-presence-actions-and-owner-self-approval.md)
  and [owner directive 14](../ai/OWNER_DIRECTIVES.md), 2026-11-12.
- Supersedes in part: MASTER_OUTSTANDING §A26 ("a free-form terminal is not built").
- Unchanged and binding here: live trading stays disabled until the release
  gates pass and the owner activates it; offensive tooling stays out
  (`assert_defensive`, docs/SECURITY_SCANS.md); no risk gate, kill switch or
  staleness check changes; ADR 0022 (AI drafts, humans apply) stands.

Paths written in **bold** below are proposed and do not exist yet. Paths in
code spans exist today.

## 1. What is being built, in one paragraph

A superadmin with a TOTP-verified token opens a browser terminal. The API
does not spawn a shell. It asks a separate **terminal gateway** service to
start a disposable **runner container** from a dedicated image, on an isolated
network, with no secrets, no database credentials, no docker socket and no
host mount. Keystrokes travel from the browser over a WebSocket to the
gateway, which bridges them to the runner's PTY. A **session recorder** writes
every input and output frame to a hash-chained recording before the frame is
delivered; if the recorder cannot write, the session ends. A **policy engine**
decides, on every create and attach, whether a session may run: flag on, kill
switch off, caller is a 2FA superadmin, concurrency and time budgets unspent.

## 2. Components

| Component | Proposed location | Responsibility | Holds |
|---|---|---|---|
| Terminal API routes | **api/superadmin/terminal.py** | Superadmin-2FA REST + WebSocket surface; validates, calls the policy engine, forwards to the gateway | No shell; no Docker client |
| Policy engine | **security/terminal/policy.py** | Pure decisions: may this session be created / attached / continued; returns a reason on refusal | Flag, kill-switch state, budgets |
| Kill switch | **security/terminal/kill_switch.py** | Persisted on disk (same pattern as the authorized-scan kill switch); engaging it terminates live sessions and refuses new ones. Any superadmin may trip it; only the owner account with a fresh 2FA may clear it | One JSON file + audit entry |
| Terminal gateway | **deployments/terminal-gateway/** (separate service) | The only component with permission to start/stop runner containers; PTY bridge; idle and wall-clock timers | A narrowly scoped container-runtime credential (never the docker socket of the app host — see §5) |
| PTY bridge | inside the gateway | WebSocket ⇄ PTY, frame-sized, back-pressured; every frame passed to the recorder first | Session id, frame counter |
| Session recorder | **security/terminal/recorder.py** | Append-only, hash-chained recording per session plus a chained session index; flock or DB-transaction append (§6) | Recordings volume |
| Runner image | **deployments/terminal-runner/Dockerfile** | Minimal OS + Python 3.12 + the repo checkout read-only + diagnostic tools; no offensive tooling; non-root user | No secrets, no credentials |
| Banner | frontend superadmin shell | "Terminal ENABLED on this deployment" on every superadmin page while the flag is on | — |

The API process never imports a Docker or PTY library. A test enforces this
(§8, T-01).

## 3. Trust boundaries

```text
 Browser (superadmin, TOTP-verified token)
   │  TB1: operator surface — auth, 2FA, origin, CSRF, rate limit
   ▼
 API (app host: broker keys, DATABASE_URL, order path)  ── never runs a shell
   │  TB2: service-to-service — mTLS / signed request, gateway on its own network
   ▼
 Terminal gateway (container runtime credential, recorder)
   │  TB3: sandbox — container isolation, seccomp/AppArmor, no caps, no socket
   ▼
 Runner container (a real shell; assumed hostile once a session starts)
   │  TB4: egress — deny-by-default, allow-list only
   ▼
 Allowed hosts (package mirrors, the repo remote, as the owner lists)
```

Everything below TB3 is treated as attacker-controlled from the first
keystroke, because it is a shell. The design's job is that nothing above TB3
trusts anything that comes up through it except bytes for the recorder and
the browser.

## 4. STRIDE

Each threat is mapped to a control **and** to the call site that must run it
on the threat's path, per the threat-modelling skill's stage 3. Every control
is proposed; none exists today, so every row is open until its test lands.

| # | STRIDE | Threat | Control | Where it runs | Dependency-down behaviour |
|---|---|---|---|---|---|
| S1 | Spoofing | A stolen access token without TOTP opens a session | `require_superadmin_2fa` on every route **and** a fresh TOTP step-up (≤ 5 min) on create | Terminal API route dependency | Auth store down → refuse (no session) |
| S2 | Spoofing | `two_factor_verified` survives token refresh (`auth/service.py:987-996`), so a long-lived browser opens sessions days later | Step-up TOTP on create and on attach, not the session claim | Policy engine `may_create` / `may_attach` | TOTP verifier down → refuse |
| S3 | Spoofing | Cross-site WebSocket hijack from a page the superadmin has open | Origin check + one-use attach ticket (30 s TTL, bound to session id and subject) | WebSocket upgrade handler | Ticket store down → refuse |
| S4 | Spoofing | Another service impersonates the API to the gateway | mTLS or HMAC-signed requests with a key only the API and gateway hold; gateway on a network the app's other services cannot reach | Gateway request handler | Key missing → gateway refuses all |
| T1 | Tampering | Recording edited after the fact | Hash chain per session + chained index; verify on download and in a periodic check | Recorder; download route | Verify failure → download marked "chain broken", alert |
| T2 | Tampering | Two concurrent appends fork the chain (read-then-append race, as in `security/authorized_scan/store.py` `audit` on this branch, which takes no lock) | `fcntl.flock(LOCK_EX)` around read-tail + append + fsync, or one DB transaction with a unique (session_id, seq) | Recorder `append` | Lock unobtainable within 1 s → session terminates |
| T3 | Tampering | Runner writes into the repo, the image or the host | Read-only root FS; repo mounted read-only; only tmpfs scratch writable; no host mounts | Compose / runtime spec | — (static) |
| R1 | Repudiation | Superadmin denies running a command | Every input frame recorded with subject, session id, seq, monotonic and wall time before it reaches the PTY | PTY bridge → recorder (input path) | Recorder down → frame not delivered, session ends |
| R2 | Repudiation | Recording "verifies" from memory while the disk write failed (the STRIDE-R finding in the threat-modelling skill) | The chain is recomputed from what is on disk; fsync before ack | Recorder; verifier reads the file | Write error → session ends, audit entry "recording_failed" |
| I1 | Information disclosure | Production secrets reachable in the runner | Runner env built from an allow-list (PATH, LANG, TZ, HOME, TERM); no env_file; no secrets mount; image built without them; a startup self-check refuses if any denied variable name is present | Gateway `create_runner`; runner entrypoint | Self-check fails → container exits, session refused |
| I2 | Information disclosure | Runner reaches the database, Redis or broker endpoints | Separate network with no route to the app network; egress allow-list via proxy; database and broker hostnames never on the list | Network policy | Proxy down → no egress (deny-by-default holds) |
| I3 | Information disclosure | Recording captures secrets the operator types | Recordings readable only by superadmin-2FA; download is audited; retention limit; a typed-secret warning in the banner | Download route | — |
| I4 | Information disclosure | Cloud metadata endpoint (169.254.169.254) leaks host credentials | Blocked explicitly in egress policy, tested | Network policy | — |
| D1 | Denial of service | Fork bomb, memory or disk exhaustion | pids, memory, cpu and tmpfs-size limits; one disk quota for scratch | Runtime spec | Limits enforced by the kernel, not the app |
| D2 | Denial of service | Many sessions starve the host | Max concurrent sessions (default 1 per deployment, 1 per subject) | Policy engine | — |
| D3 | Denial of service | Recording volume fills | Per-session byte cap; at cap, session ends with reason; volume free-space check on create | Recorder; policy engine | Volume unwritable → refuse create |
| D4 | Denial of service | A hung session keeps a runner forever | Idle timeout (default 10 min) and wall-clock limit (default 60 min), enforced by the gateway, not the browser | Gateway timers | Gateway restart → orphan reaper stops runners with no live session |
| E1 | Elevation | Container escape to the host | Non-root user, `cap_drop: ALL`, `no-new-privileges`, default seccomp and AppArmor, no docker socket, no privileged mode, no host PID/IPC/network namespaces | Runtime spec | — |
| E2 | Elevation | Gateway's container-runtime credential abused to start a privileged container | Gateway may only start containers from one pinned image digest with one fixed spec; arbitrary specs refused; the credential is scoped (rootless runtime or a runtime API proxy with an allow-list), never the app host's docker socket | Gateway | — |
| E3 | Elevation | The presence or an agent drives the terminal | Routes refuse any token that is an agent credential or carries an AgentSpec id; no ToolBus tool targets the terminal | Terminal API route dependency | — |
| E4 | Elevation | Offensive tooling installed at runtime and pointed outward | Egress allow-list excludes arbitrary hosts; image carries no offensive tools; scratch is noexec where possible | Image build; network policy | — |

## 5. Deployment constraints (exact)

Proposed compose service for the runner (the gateway starts one per session
with this exact spec; it is shown as compose for review):

```yaml
terminal-runner:
  image: hopefx/terminal-runner@sha256:<pinned>     # digest, never a tag
  user: "10001:10001"                               # non-root
  read_only: true
  cap_drop: [ALL]
  security_opt:
    - no-new-privileges:true
    - seccomp=default                                # runtime default profile
    - apparmor=docker-default
  pids_limit: 128
  mem_limit: 1g
  memswap_limit: 1g
  cpus: "1.0"
  tmpfs:
    - /scratch:rw,noexec,nosuid,nodev,size=512m
    - /tmp:rw,noexec,nosuid,nodev,size=64m
  volumes:
    - repo-snapshot:/repo:ro                         # a read-only snapshot, not the live tree
  environment:                                       # allow-list only
    PATH: /usr/local/bin:/usr/bin:/bin
    LANG: C.UTF-8
    TZ: UTC
    HOME: /scratch
    TERM: xterm-256color
    HTTPS_PROXY: http://terminal-egress:3128         # the only way out
  networks: [terminal-sandbox]                       # no route to the app network
  # absent on purpose: env_file, secrets, privileged, /var/run/docker.sock,
  # any host bind mount, network_mode: host, pid: host, ipc: host
```

- **Network.** `terminal-sandbox` is an internal network whose only other
  member is an egress proxy (`terminal-egress`) with a hostname allow-list.
  Default list: empty. The owner adds hosts per deployment (open decision O3).
  The metadata address and every RFC 1918 range are denied at the proxy and at
  the host firewall.
- **Host: a separate VM (decided 2026-11-12).** The gateway and every runner
  run on a VM that is not the app host and shares no kernel with it. The VM
  holds the runtime credential (a runtime-API proxy that permits
  create/start/stop/remove of the one pinned image and spec, nothing else).
  The app host's docker socket is never involved. Rootless Podman on the app
  VPS was the alternative and was not chosen. **No such VM exists in the build
  environment**, so phases P3 onwards wait for the owner to provide one.
- **Flag.** **SUPERADMIN_TERMINAL_ENABLED** (proposed), default `false`, read
  at request time so switching it off takes effect without a restart. When
  false, the routes answer 404-equivalent "terminal disabled" and the gateway
  refuses every create.
- **Disk.** Recordings live on their own volume, not the app's data volume,
  so filling one cannot stop the other.

## 6. Recording and the hash chain

Per session, an append-only JSONL file; one line per frame:

```json
{"session_id":"…","seq":42,"dir":"in","t_mono_ns":…,"t_wall":"…Z",
 "subject":"…","bytes_b64":"…","prev_hash":"…","hash":"sha256(prev|seq|dir|t|subject|bytes)"}
```

plus a deployment-wide chained **index** with one entry per session event
(created, attached, detached, terminated with reason, downloaded, kill switch
engaged/cleared).

**The concurrency lesson from the scan audit store.** `audit()` in
`security/authorized_scan/store.py` on this branch reads every entry, computes
`seq` and `prev` from the tail, and appends — with no lock. Two writers that
interleave read the same tail and write two entries with the same `seq` and
`prev`: the chain forks and verification fails for an honest log. The
recorder must therefore make read-tail-and-append one critical section:

- File backend: open with `O_APPEND`, `fcntl.flock(fd, LOCK_EX)`, read the
  last line under the lock, compute, write, `fsync`, unlock. Keep the tail
  hash in memory only as a cache, verified against the file under the lock.
- Database backend: one transaction, `SELECT … ORDER BY seq DESC LIMIT 1 FOR
  UPDATE` (or SQLite `BEGIN IMMEDIATE`), insert, with a UNIQUE
  (session_id, seq) constraint so a race fails loudly instead of forking.

**A frame is delivered only after its record is durable.** Input frames reach
the PTY after the write; output frames reach the browser after the write. A
recorder error, a lock timeout, a full volume or a verify failure on resume
terminates the session with reason `recording_failed`. The session never
continues unrecorded.

## 7. API surface

All under `/api/superadmin/terminal` (proposed), every route behind
`require_superadmin_2fa`; create and attach additionally require a TOTP
step-up code in the body.

| Method & path | Purpose | Notes |
|---|---|---|
| `GET /status` | Flag, kill switch, live session count, limits, banner text | Read-only |
| `POST /sessions` | Create a session (TOTP step-up) | Refused: flag off, kill switch on, budget spent, recorder unwritable |
| `GET /sessions` | List sessions (live and finished) | Paged |
| `GET /sessions/{id}` | One session's metadata and termination reason | |
| `POST /sessions/{id}/attach` | Issue a one-use WebSocket ticket (TOTP step-up) | Ticket TTL 30 s, bound to subject |
| `WS /sessions/{id}/stream?ticket=…` | The PTY bridge | Origin checked; frames size-capped |
| `POST /sessions/{id}/terminate` | End a session | Any superadmin-2FA may end any session |
| `POST /kill-switch` | Engage: terminate all, refuse new. Any superadmin-2FA may trip it | Persisted; audited |
| `DELETE /kill-switch` | Clear: the owner account only, with a fresh TOTP step-up (decided 2026-11-12) | Audited before the state changes |
| `GET /sessions/{id}/recording` | Download the recording with its chain-verify result | Audited |

## 8. Data model

- **TerminalSession**: id, subject, created_at, attached_at[], ended_at,
  end_reason (`user`, `idle`, `wall_clock`, `kill_switch`,
  `recording_failed`, `runner_exit`, `gateway_restart`, `outcome_unknown`),
  runner_container_id, image_digest, limits snapshot, byte counts in and out,
  recording path, final chain hash.
- **TerminalIndexEntry**: seq, ts, actor, action, session_id, detail,
  prev_hash, hash.
- **KillSwitchState**: engaged, engaged_by, engaged_at, reason (persisted file,
  mirrored in the index).

A migration is required if the database backend is chosen
(`scripts/schema_migration_check.py --check` blocks a table without one).

## 9. Abuse and failure cases

| Case | Expected behaviour |
|---|---|
| Hijacked browser session (stolen cookie/token) | No create or attach without a fresh TOTP; attach tickets are one-use; owner sees the banner and the live-session list; kill switch ends everything |
| Privilege escape attempt (setuid, mount, ptrace, module load) | Fails: no caps, no-new-privileges, seccomp; the attempt is in the recording |
| Resource exhaustion | Kernel limits stop it inside the runner; the host and the API are unaffected; session may end with `runner_exit` |
| Recording failure | Session terminates with `recording_failed`; no frame is delivered after the failing one |
| Gateway restart mid-session | Session ends; reaper stops orphan runners; index records `gateway_restart` |
| API cannot reach the gateway after a terminate request | Session state shown as `outcome_unknown`, not `terminated`, until the gateway confirms; reaper retries |
| Kill switch file unreadable | Treated as engaged (fail closed) |
| Flag switched off during a session | Live sessions terminate at the next policy check (≤ 10 s) |
| Operator pastes a secret | Recorded (by design); access to recordings is superadmin-2FA and audited; kept 1 year (O5, decided 2026-11-12) |
| The presence asks to open a terminal | Refused at the route (E3); no tool exists for it |

## 10. Tests required (each must fail on the tree before its phase)

| Id | Test | Fails before because |
|---|---|---|
| T-01 | AST scan: nothing in `api/`, `core/`, `ai/` imports docker, pty, pexpect or subprocess for the terminal | Guards the "not on the app host" rule |
| T-02 | Every terminal route returns 403 for trader, admin, superadmin-without-2FA, and an agent credential | No routes exist |
| T-03 | Flag unset → every route answers "disabled"; gateway refuses create | No flag exists |
| T-04 | Kill switch engaged → live session terminated, new create refused; unreadable kill-switch file → treated as engaged | No kill switch |
| T-05 | Compose/runtime-spec reader asserts read_only, cap_drop ALL, no-new-privileges, pids/mem/cpu limits, tmpfs, non-root user, no docker.sock, no host bind mount, no env_file | No spec exists |
| T-06 | Runner self-check refuses to start when `DATABASE_URL` or any denied name is set | No runner |
| T-07 | Egress: a request to a host off the list and to 169.254.169.254 fails from inside the runner (integration, marked) | No network policy |
| T-08 | Recorder fault injection: write raises → session ends with `recording_failed`, no later frame delivered | No recorder |
| T-09 | Concurrent appends (threads and processes) → chain verifies, seq unique | Demonstrates the scan-store race is not copied |
| T-10 | Tampered recording → download reports chain broken | No verifier |
| T-11 | Idle and wall-clock timeouts enforced by the gateway with a fake clock | No timers |
| T-12 | Step-up: valid session claim but no fresh TOTP → create/attach refused | No step-up |
| T-13 | Gateway refuses any image digest or spec other than the pinned one | No gateway |
| T-14 | `assert_defensive`-style check: runner image manifest contains no offensive tool | No image |

## 11. UI

Any terminal UI (session list, terminal pane, banner, kill switch control)
needs an **approved flow prototype first** (`flow-prototype`, owner directive
5): prototype, owner approval, then build, then remove the prototype. The
banner must carry text and an icon, not colour alone (directive 7).

## 12. Phased build plan

| Phase | Scope | Effort (engineer-days) | Exit |
|---|---|---|---|
| P0 | This document, ADR 0059, directives | done 2026-11-12 | Docs gates pass |
| P1 | Policy engine, kill switch, flag, route skeleton returning "disabled"; T-01..T-04, T-12 | 2–3 | Routes exist, always refuse while flag off |
| P2 | Recorder with flock/transaction append, verifier, download; T-08..T-10 | 2–3 | Chain proven under concurrency |
| P3 | Runner image and runtime spec, egress proxy, network on the separate VM; T-05..T-07, T-14 | 3–4 | **Blocked until the owner provides the VM.** Isolation tests pass on it |
| P4 | Gateway, PTY bridge, timers, reaper, outcome_unknown handling; T-11, T-13 | 4–6 | Needs the VM (P3). End-to-end session on it, recorded |
| P5 | UI via approved flow prototype; banner | 3–5 after approval | Owner-approved prototype, then build |
| P6 | Owner switches it on per deployment | owner | Owner sets the flag; outcome 0059 updated |

Total before the owner's switch-on: roughly 14–21 engineer-days.

## 13. Owner decisions

Answered 2026-11-12 ([ADR 0060](../decisions/0060-owner-answers-to-0059-s-open-questions.md)):

- **O1. Isolation host: a separate VM.** Not rootless Podman on the app VPS.
  No VM host exists in the build environment, so the terminal is design only
  until the owner provides one.
- **O5. Recording retention: 1 year.** Downloads stay superadmin-2FA and
  audited.
- **O6. Kill switch:** any superadmin may trip it; only the owner account, with
  a fresh 2FA, may clear it.

Still open:

- **O2. Which repository content the runner sees**: a read-only snapshot of
  the deployed commit (default) or nothing.
- **O3. Egress allow-list**: default empty; candidates are the package mirrors
  and the git remote.
- **O4. Limits**: defaults proposed here (1 session, 10 min idle, 60 min wall,
  1 CPU, 1 GiB, 128 pids, 512 MiB scratch). Confirm or change.
- **O7. Which account is "the owner account"** for O6. Self-approval reuses the
  superadmin role plus fresh 2FA (OWNER_SELF_APPROVAL.md §2), which does not
  single out one account; clearing the kill switch needs one named account in
  config (recommended, not yet confirmed).
- **O8. The VM itself**: provider, size and who administers it.
