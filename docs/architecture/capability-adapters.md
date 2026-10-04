# Capability Adapter Architecture and Runtime Inventory

**Backlog items:** CA-01 through CA-04  
**Status:** CA-01 recorded from repository revision `88c000f`; CA-02 through CA-04 implemented on 2026-10-04  
**Owner:** engineering  
**Scope:** the architecture, lifecycle, state, and broker boundary that CA-05 through CA-18 must build against

## Purpose

This document records the existing execution, authorization, storage, secret,
deployment, and audit surfaces that the capability-adapter programme must reuse.
It is the evidence for CA-01. It does not claim that an external capability is
installed, healthy, authorized, or runnable.

The affected actor flow is:

1. An authenticated operator or bounded agent requests a named capability.
2. The existing tool layer decides whether that agent may ask.
3. A capability broker resolves a reviewed adapter and decides whether it is
   installed, healthy, and authorized for this context.
4. The adapter receives validated structured input and calls one fixed provider
   interface.
5. The broker returns a provenance-bearing result and writes a redacted,
   append-only invocation record.
6. The caller receives either the result or an operator-readable refusal.

## Existing runtime inventory

| Concern | Existing source | What it already proves | Gap the adapter programme owns |
|---|---|---|---|
| Agent tool dispatch | `ai/tools/bus.py::ToolBus` | Registered handlers pass `ToolPermissionRegistry.review` and `enforce_agent_action`; unknown handlers and reserved gate fields refuse | No adapter lifecycle, provider health, installation state, structured provider result, or durable adapter audit; a handler exception currently leaves no `ToolBus` audit row |
| Tool declaration | `ai/departments/` and `core/startup_factories.py::init_ai_departments` | Department actions are registered once at startup and the bus is attached to app state | External capability metadata and adapters have no equivalent reviewed registry |
| Agent loop | `ai/agent/loop.py` | Steps, tool calls, and wall-clock are bounded; the loop stops on refusal | Handler execution has no adapter-specific timeout contract or cancellation guarantee |
| Chat tools | `ai/assistant/agentic.py` | Chat uses a narrow read-only allowlist, drops undeclared parameters, and limits lookups to three per turn | Capability adapters must not become a second textual command channel |
| Real caller identity | `ai/assistant/caller.py` | The authenticated user's token is bound by the route and is never supplied by the model; in-process HTTP traverses normal auth and plan gates | Non-HTTP providers need the same trusted requester context without passing tokens through model-visible inputs |
| Control-plane roles | `ai/policy/roles.py` | View/propose/approve/execute tiers are centralized; consequential execution requires superadmin and 2FA; repair/upgrade quorum includes a superadmin | CA-14 must classify adapter operations and bind each class to an existing or stronger authority rule |
| Tool permission policy | `core/ai_tool_permissions.py` | Risk tier, enabled state, approval, and live-mode policy are checked before handler execution | Enabled/disabled is too coarse for adapter readiness; CA-03 owns explicit lifecycle state |
| Untrusted output boundary | `ai/tools/bus.py::ToolResult.as_prompt_data` and `ai/guardrails/input.py::fence` | Tool output is labelled untrusted data and closing-tag escape is neutralized | CA-05 and CA-15 must keep raw observation, source fact, summary, and policy instruction separate |
| Model-call audit | `ai/gateway/audit.py` and `core/startup_factories.py::init_ai_audit_sink` | Model calls can be written into the existing tamper-evident compliance chain; prompts are fingerprinted rather than stored | `ToolBus` retains only 500 process-local rows and does not redact or durably store structured adapter inputs |
| Decision and refusal records | `ai/ledger/decisions.py` | Refusals can be first-class operational decisions | Adapter invocation needs its own schema and must link to the authorization decision without copying sensitive input |
| Secrets and protected code | `ai/vault/protected.py`, application configuration, and server environment | AI-originated changes cannot modify the tool bus, policy, vault, guardrails, invariants, tests, or deployment controls | There is no adapter secret accessor contract; secrets must remain server-side and be passed directly to provider code |
| Code sandbox | `ai/sandbox/runner.py` | Fixed Python argv, scrubbed environment, rlimits, disposable workdir, wall timeout, and optional socket block | It is not a kernel jail, is not read-confined, and is unsuitable as the only boundary for hostile native tools |
| Heavy admin jobs | `api/admin_jobs.py` | Fixed enumerated argv, scrubbed environment, timeout/cancel, superadmin+2FA | This is not a general capability executor and must not be widened into one |
| Persistence | PostgreSQL models/migrations, Redis, compliance audit chain, and in-memory registries | Durable relational state, cache/coordination, and an append-only audit path already exist | Adapter catalogue, health observations, lifecycle state, and invocation records have no committed schema |
| Package boundary | `package_register.toml` | `ai` is the canonical intelligence package and may use platform services already listed | A new top-level package would add an unnecessary boundary; adapter code belongs below `ai/` |
| Deployment | `Dockerfile` and `docker-compose.yml` | Python 3.12, non-root UID 1001, app port 8000, PostgreSQL and Redis; Redis is not exposed to the host | No Docker socket, privileged worker, per-tool network policy, worker image, or persistent isolated worker host is provided |

## Smallest safe integration point

Create `ai/capabilities/` as a provider-neutral layer inside the existing
`ai` package. Its broker sits **behind** `ToolBus` and **in front of** every
external adapter:

```text
authenticated caller or bounded agent
        -> ToolBus (permission registry + constitutional invariants)
        -> CapabilityBroker (schema + lifecycle + health + context policy)
        -> reviewed adapter (fixed provider operation)
        -> result envelope + durable redacted audit
```

This preserves one agent-action gate. A capability adapter is never invoked
directly by a model, route, department, scheduled job, or UI. Those callers ask
the broker through an exact, separately permissioned `ToolBus` action for each
invokable adapter operation. A generic `capability.invoke` action is forbidden:
it would collapse narrower tool scopes into one permission. Direct broker use is limited
to health/status inspection and tests until CA-04 defines its policy contract.

The layer must remain provider-neutral. Osiris, Ahmia, EmailOSINT, and catalogued
HackingTool entries are adapter metadata or implementations under the same
contract; none defines the broker interface.

## Data and storage decisions for the next batch

| Data | System of record | Reason |
|---|---|---|
| Reviewed catalogue metadata | Version-controlled manifest under `ai/capabilities/` | Reviewable provenance; importing metadata cannot install software |
| Adapter implementation and schemas | Version-controlled Python modules | Code review, typing, tests, and package-boundary checks |
| Runtime configuration and secret references | Existing server-side configuration/secret facilities | No credentials in manifests, prompts, client bundles, summaries, or audit rows |
| Latest health observation | Process cache initially, with timestamp and explicit `unmeasured` after restart | Health is an observation rather than durable truth; a missing probe cannot read as healthy |
| Installed/runtime state | Durable relational state once installation exists | Restarts must not turn an installed adapter into an inferred state |
| Invocation audit | Existing tamper-evident compliance sink through a dedicated adapter audit writer | One append-only chain; refusals and failures survive restart |
| High-volume artifacts | A configured artifact store, referenced by digest | Audit rows hold identity and provenance instead of copying raw sensitive output |
| Ephemeral coordination | Redis | Cache/coordination only; it is not the record of account |

No migration is required for CA-01. CA-02 through CA-07 must define schemas and
persistence before any state is described as durable.

## Secret flow

1. A manifest declares a prerequisite by symbolic name, never a value.
2. The health check reports only configured/missing and a safe reason.
3. The broker resolves the secret after authorization and immediately before the
   provider call.
4. The adapter receives the value outside model-visible structured input.
5. Redaction runs before audit serialization and before logging.
6. A result may say which credential class was used; it never includes the
   credential, token suffix, header, cookie, connection string, or raw exception
   text that could contain one.

The authenticated user's bearer token follows the existing
`ai/assistant/caller.py` route-bound mechanism. External provider credentials
must not reuse that token channel.

## Deployment limits

The current application container runs as non-root but has broad access to its
own filesystem and application network. The compose stack does not mount the
Docker socket and does not provide privileged or per-adapter worker containers.
The Python sandbox explicitly states that it is not a kernel jail and cannot
confine hostile native code.

Therefore:

- CA-02 through CA-12 may support fixed in-process read-only HTTP/reference
  adapters whose endpoints and operations are reviewed.
- Catalog import is metadata-only and may not execute an installer.
- Active binaries, scanners, crawlers, unrestricted subprocesses, Docker
  control, host filesystem access, and raw-network tools remain unavailable.
- CA-13 and CA-17 must select and prove a separate persistent worker boundary
  before any active HackingTool entry can execute.
- The first vertical slice should use a deterministic, network-free,
  reference-only adapter (the Ahmia official-reference metadata is the preferred
  candidate) so broker, schema, policy, provenance, redaction, audit, and status
  behavior can be proven without external credentials or egress.

## Trust boundaries and principal risks

| Boundary | Risk | Required control |
|---|---|---|
| Model output -> requested tool | Invented tool names, parameters, scope, or authorization | Fixed allowlist, typed schema, trusted caller context, fail-closed broker |
| Tool output -> model context | Prompt injection or provider text treated as policy | Provenance envelope, raw-data fencing, no recursive invocation from output |
| App -> external provider | SSRF, data disclosure, quota/cost, terms breach | Reviewed fixed operation, URL policy, timeout/size limit, purpose and quota configuration |
| App -> secret store | Credential leakage through input, logs, errors, or artifacts | Late secret resolution and mandatory structured redaction |
| App -> worker | Host escape, credential/filesystem access, unrestricted network | No active worker until CA-13/17 isolation is selected and verified |
| Process -> audit sink | Restart loss, silent sink failure, sensitive payload retention | Append-only durable sink, explicit health, fingerprint/digest rather than raw secret data |
| Catalogue -> installer | Metadata import causing code execution or supply-chain compromise | Pure data parser; deny installer, subprocess, import hooks, and network side effects |

The highest immediate risk is creating a second execution path that bypasses
`ToolBus`. The second is describing catalogued metadata as installed or
runnable. Both must be prevented structurally and tested by injected bypasses.

## Assumptions to verify while implementing

- `ToolBus` remains the only agent-action entry point.
- Existing authorization decisions can be represented without placing raw user
  tokens in adapter input.
- The compliance manager can accept a dedicated capability-invocation record
  while preserving one hash chain.
- A deterministic, network-free, reference-only adapter is sufficient for CA-18's first vertical slice.
- PostgreSQL is available when durable installed state is introduced; until
  then, status must report persistence as unavailable rather than infer it.
- Provider terms, redistribution rights, and deployment approval are reviewed
  per adapter; a catalogue repository's license does not approve every listed
  project.

If any assumption is false, the implementation pauses at that boundary and this
document is updated before widening authority.

## Versioned lifecycle contract (CA-02)

`ai/capabilities/contracts.py` defines contract version `1.0` and the five
adapter operations: `describe`, `install`, `health`, `invoke`, and
`remove`. The `CapabilityAdapter` protocol and its frozen request/result
dataclasses form the provider-neutral boundary. No broker or adapter is enabled
by this contract.

`InvokeRequest` accepts a named operation plus a mapping of JSON-safe values.
It deep-copies and freezes nested input, refuses non-string keys, non-finite
numbers, unsupported objects, and excessive nesting, and rejects the shell
carrier keys `shell`, `command`, `cmd`, `argv`, and `executable`
recursively. Install and health request payloads apply the same execution-key
refusal. The contract therefore cannot receive an opaque command line; later
adapters must expose declarative operation fields.

`tests/unit/test_capability_adapter_contract.py` proves the five-method
protocol, version refusal, runtime protocol conformance, structured input,
recursive execution-key refusal, JSON safety, deep immutability, and typed
lifecycle results. The focused test was captured red before implementation
(14 failures because the module did not exist), then green on Python 3.12
(14 passed). Ruff lint and format checks pass for the new package and test.
Repository-wide CI is tracked on draft PR #355.

## Explicit capability state (CA-03)

`ai/capabilities/state.py` defines the exact seven-state vocabulary:
`catalogued`, `review_required`, `installable`, `installed`, `healthy`,
`authorized_for_context`, and `blocked_or_unavailable`.
`CapabilityStatus` is immutable and always carries a machine-readable reason
code plus non-empty operator-readable text. Installed and later states require
an installed version; contextual authorization requires a context identifier.

Transitions refuse skipped review, installation, or health steps. Blocking is
reachable from every stage and preserves a known installed version, while
recovery must return through an explicit reviewed state. Leaving a contextual
authorization clears its context identifier. This state remains descriptive:
only the future CA-04 broker, reached through `ToolBus`, may decide whether an
invocation proceeds.

`tests/unit/test_capability_adapter_state.py` was captured red before the state
module existed (8 failures), then the combined CA-02/CA-03 suite passed 22/22 on
Python 3.12. Ruff lint and format checks pass for the package and both tests.
Repository-wide CI remains tracked on draft PR #355.

## Fail-closed capability broker (CA-04)

`ai/capabilities/broker.py` resolves only registered adapters and requires one
closed `OperationSchema` for every operation declared by `describe`. Before
provider code runs, it validates structured input, requires a healthy registered
state, checks the exact `capability.<adapter>.<operation>` action against a
trusted `BrokerContext`, and obtains an explicit `PolicyDecision`. Its
default policy denies every request.

After authorization, the broker performs a fresh bounded health probe, invokes
the adapter within the same configured time ceiling, requires typed health and
invoke results, and enforces a serialized output-size limit. Unknown adapters
and operations, schema mismatches, non-healthy state, scope or policy denial,
health failure, timeout, adapter error, invalid result types, and oversized
output all raise a reason-coded `BrokerRefused`. Scope or policy denial executes
no adapter code.

The broker grants no standalone agent authority and no adapter is registered in
production by this change. A production caller must still bind each operation as
its own exact `ToolBus` action; a generic capability-invoke action remains
forbidden.

`tests/unit/test_capability_adapter_broker.py` was captured red before the
broker existed (11 failures). The combined CA-02 through CA-04 suite passes
33/33 on Python 3.12; Ruff lint/format and MyPy pass for the capability package.
Repository-wide CI remains tracked on draft PR #355.

## Ordered implementation contract

1. CA-02 defines the versioned adapter interface.
2. CA-03 defines explicit lifecycle state and reason.
3. CA-04 adds the broker behind `ToolBus`.
4. CA-05 and CA-06 add the result envelope and durable redacted audit.
5. CA-07 exposes read-only status.
6. CA-08 proves there is no general shell, Docker, host-filesystem, or
   model-command path.
7. CA-14 and CA-15 bind execution classes and untrusted output rules.
8. CA-18 proves one local read-only vertical slice.
9. External metadata and providers follow only after the foundation passes.

## Evidence limits

This inventory is static repository evidence. Runtime startup, database
migrations, provider health, network policy, and end-to-end invocation were not
executed for CA-01. Those are acceptance gates for later backlog items and must
remain reported as unverified until fresh commands prove them.

## Result envelope (CA-05 implementation; full CI pending)

### Heavy code runner checkpoint

The development workspace measured on 2026-10-04 has an 8-CPU cgroup budget,
an 8 GiB cgroup memory ceiling, and approximately 28 GiB available disk. These
are development-host measurements, not evidence of deployed VPS capacity.

`ai/sandbox/runner.py` now has immutable reviewed resource profiles. `standard`
retains 10 wall seconds, 5 CPU seconds, and 512 MiB address space. `heavy`
selects 180 wall seconds, 120 CPU seconds, and 2 GiB address space within the
existing CPU/address-space ceilings. Explicit individual limits take precedence.
Invalid time budgets and unknown profiles refuse before spawning a process.
Heavy jobs constrain BLAS/OpenMP libraries to one thread to avoid uncontrolled
CPU fan-out. Trusted callers select the profile after authorization; there is
no new API or generic command entry point.

The real-process memory regression allocates 600 MiB: standard refuses with
MemoryError, heavy succeeds. The new resource tests and original sandbox tests
pass 26/26. Ruff and MyPy pass. No production deployment or additional hardware has been provisioned. It is not
a persistent background worker or a GPU-training service. The sandbox's
documented filesystem/native-code isolation limitations still apply.

### CA-06 redaction checkpoint

The `ai/capabilities/audit.py` implementation retains only field names supplied
by reviewed schemas and container structure. Every non-null scalar value is
redacted, including numbers and booleans; unapproved keys are discarded to
prevent credentials embedded in keys from reaching records. Validation errors
emit a fixed safe message. Four tests were captured failing first and then
passed; the combined focused capability suite passes 56 tests. Ruff and MyPy
pass for the redaction helper.

The `InvocationAuditWriter` requires an injected sink to return literal `True`
after persistence. Missing sinks, `None`, false acknowledgements, and sink
exceptions fail with safe fixed messages; records are copied before handoff.
Startup now binds it to `ComplianceManager.log_capability_invocation`, which
acknowledges only after the existing database writer commits successfully.
In-memory fallback cannot acknowledge durability. Database errors log only the
exception class. Legacy gateway callers retain their best-effort interface.

Twenty bridge/recovery tests pass using a real SQLite audit table. Five
recovery cases were captured failing first: restart reused sequence 1, a lost
commit response also reused it, memory-only records polluted an empty database
sequence, and two malformed persisted heads were accepted. Each database append
now reads its latest durable head in the same session before allocating the
next sequence/hash. A failed head read or malformed positive-sequence/hex-hash
metadata refuses before insert. Empty databases start at genesis, regardless
of memory-only records. The guard's isolated-database injection evidence is
recorded in `docs/GATE_EVIDENCE.toml`.

One manager still serializes allocation, persistence, and publication. Known
pre-commit failures leave its head and memory unchanged; cleanup failure after
a successful commit refuses acknowledgement but preserves the persisted head.
After a lost commit response, a subsequent append consults durable state rather
than assuming rollback. Restart linkage is tested against the previous row's
hash. Memory-only legacy logging cannot acknowledge persistence.
Two additional cache regressions were captured failing first: displayed fallback
history mixed volatile and durable entries in both mode transitions. Cache modes
are isolated. Pre-storage history is preserved separately as `memory_only`, with
no durable sequence/hash, including before the first database commit. Failed
legacy writes remain visible as `unconfirmed` attempts; known successful commits
do not create duplicate attempts. These volatile records are not migrated to
storage and do not survive process restart. Read failures now log only the
exception class; a failing-first test proves credential text is suppressed.

The combined capability/sandbox/compliance run passes 147 tests; changed Ruff
checks and secret scanning pass. Broker audit calls, simultaneous writes by
separate managers/processes, historical chain verification, and duplicate
invocation retry identity remain pending. Recovery reads metadata from the
latest row; it does not certify historical chain integrity, repair existing
rows, or establish exactly-once invocation recording. The acknowledged writer accepts only an exact `InvocationAuditRecord`;
raw mappings and serialization-overriding subclasses refuse before sink receipt.
Full repository gates
remain unverified in the partially reconstructed workspace.

CA-05 is implemented and tested in the focused suite. Repository-wide acceptance
remains pending until the complete gate matrix executes successfully.

`ai/capabilities/results.py` defines envelope version `1.0`. A
`ProviderObservation` contains immutable raw data, explicit source attribution,
optional provider time and confidence, limitations, warnings, and artifact
references identified by digest. Unknown provider timestamps and confidence
remain `None`; retrieval time never substitutes for provider time.

Model interpretations use a distinct `ModelSummary` with model identity and
independent confidence. They are not populated by adapter output. An artifact
reference contains an opaque identifier, media type, and SHA-256 digest rather
than a host filesystem path. Source URIs are untrusted attribution strings;
serialization does not fetch, validate trust in, or follow them.

`CapabilityBroker.invoke_enveloped` runs the existing authorization, health,
timeout, and raw-data checks, then constructs the envelope using the registered
adapter identity, requested operation, and a trusted timezone-aware broker
clock. It preserves provider success/refusal status and reason code, rejects
conflicting observation data, and applies the byte limit to the entire
serialized envelope, including provenance metadata. An invalid clock produces
a reason-coded refusal instead of an invented retrieval timestamp.

`invoke` remains the CA-04 lifecycle compatibility path for existing tests.
Future production ToolBus wiring must use `invoke_audited_enveloped`; neither method
currently has a production adapter registration. Input redaction and typed
invocation records exist; durable compliance persistence, broker audit
integration, provider wiring, and end-to-end prompt-injection resistance remain
separate pending backlog items.

The local tests were captured failing first: 13 result-contract failures and
5 broker-integration failures. The focused package passes lint and MyPy. Full
repository CI remains unverified due the previously recorded empty runner jobs.

`InvocationAuditRecord` validates opaque actor/invocation identities, adapter
metadata, authorization and outcome, ordered timezone-aware timestamps, and
safe error-class names. Raw arguments are initialization-only inputs: the
stored immutable record contains reviewed field names and redacted scalar
values. `to_dict` returns a copy for the acknowledged writer. This does not yet
wire the broker into the compliance manager. Record/redaction tests pass 17/17.


### PR #355 review repairs

Conditional factory authentication is proved structurally, in statement order
and at the module binding active when the factory is called. Every returned
nested dependency must authenticate. Unsupported control flow, conditional
selection, decorated replacement and stale/replaced bindings fail closed; the
actual brain plan/quota factory remains accepted. Existing route/body substring
heuristics remain outside this bounded repair, so full Gate A soundness is not
claimed.

Adapter execution uses one process-wide four-worker pool with four admission
permits. A timeout does not release capacity for a still-running callback; new
calls refuse `adapter_capacity_exhausted` until work completes. No unbounded
retry queue or executor-per-attempt remains. Synchronous callbacks cannot be
forcibly cancelled and can consume all four slots; hard process termination is
not implemented. No production adapter is registered.


Review-repair verification passes 176 focused tests: 147 capability, sandbox and
compliance tests plus 29 Gate A factory/alias/baseline tests. Changed-file Ruff
lint/format, broker/audit MyPy and secret scanning pass. Fresh independent
reviews found no scoped blocker. The gate-evidence check resolves its one local
reconstructed CI gate; this is a partial census, not repository-wide acceptance.


### Bounded volatile audit retention — 2026-10-04

A sustained database outage previously retained every failed legacy audit payload
without a limit. The audit cache and unconfirmed-attempt buffer now each retain
at most 500 records and 4 MiB of serialized JSON; a single retained record is
limited to 64 KiB. The two buffers together can retain at most 1,000 records and
8 MiB of serialized JSON. These are retention budgets, not process-memory
ceilings. Oldest records are evicted; oversized or unserializable copies are
omitted. Owned JSON snapshots prevent caller/read-result mutation from changing
retained payloads or bypassing the budget.

`get_audit_retention_status()` exposes retained counts/bytes, cumulative volatile
`dropped_records`, separate `durable_cache_evictions`, and configured limits.
Volatile loss emits a payload-free warning on the first drop and every 100 drops.
`memory_only` and `unconfirmed` entries remain visibly volatile; overflow loses
those records, and no durable spool or automatic retry is provided. Durable
cache eviction does not remove database rows or change commit acknowledgement,
sequence allocation, or chain continuity.

Four new failure cases were captured red before implementation: 1,200-event
outage retention, byte/oversize budgets, mutation isolation, and pre-storage
retention. Recovery and oversized durable acknowledgement have additional
regression coverage. Fresh independent review found no scoped functional blocker.

Validation: 183 focused tests pass (154 capability/sandbox/compliance and 29
Gate A tests), including 17 fallback-retention tests. Changed-file Ruff
lint/format and secret scanning pass. The local gate-evidence check resolves
one reconstructed CI gate; full repository CI and strict compliance-manager
typing remain unverified/pending.

A failing-first compatibility case keeps durable legacy NaN data readable even
when its stricter retained-cache snapshot is refused. Read copies use deep copying;
retention snapshots use JSON validation. Baseline and the initial patched strict
MyPy checks reported the same 13 existing compliance-manager errors. The final
rerun after the deep-copy change hit a MyPy 2.4.0 internal error, including with
incremental caching disabled; strict typing is not claimed to pass.


### SQLite audit coordination checkpoint — 2026-10-04

Actor flow: concurrent app processes append capability or legacy audit records
through the existing compliance manager. The writer must own allocation from the
head read through insert and commit, including an empty database. A real spawned
process reproduction against the previous implementation committed sequences
`[1, 1]`; the guarded path commits `[1, 2]` without a second genesis read while
the first writer is paused.

`compliance/audit_coordination.py` now coordinates SQLite appends before the
head read. It requires a fresh clean Session with an Engine mapper binding,
requires standard QueuePool/NullPool connection leases before checkout,
sets/verifies SERIALIZABLE on that owned connection, and executes
`BEGIN IMMEDIATE`. Allocation and commit remain in the same transaction.
Connection-bound outer transactions and reused sessions refuse instead of
claiming durability. Configured SQLite lock-timeout failures use the existing
safe refusal/fallback path without advancing the head; there is no automatic
retry. AUTOCOMMIT factories are normalized for this owned audit transaction,
so a flush followed by commit refusal rolls back its inserted row. The existing
manager lock still protects publication within one manager.

Scope is SQLite writes through this manager. PostgreSQL and other dialects
retain their previous behavior; they are not protected by this new guard.
A PostgreSQL table-lock design was investigated against primary documentation,
but its disposable runtime failed before tests: this managed environment cannot
create the required non-root OS user. No PostgreSQL implementation or unexecuted
PostgreSQL regression is shipped. Production role privileges, actual PostgreSQL
concurrency, historical integrity, retry identity and broker audit wiring remain
pending. No migration, live database change, adapter activation or deployment is
performed. A lock does not certify historical integrity or deduplicate an
invocation that may already have committed.

Proof: eight coordination tests exercise spawned-process contention, busy/refusal
and recovery, reused sessions, outer transactions, and AUTOCOMMIT rollback.
The AUTOCOMMIT negative control disables the guard in an isolated test process
and fails on a persisted row after flush/commit refusal. Independent spec/security
review initially reran 42 coordination/fallback/capability-audit tests and the negative
control without a blocker. New helper MyPy and changed-file Ruff lint/format
pass; strict typing of the complete manager remains unresolved. Primary references:
[SQLite transaction locking](https://www.sqlite.org/lang_transaction.html),
[SQLAlchemy transaction isolation](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html),
and [PostgreSQL table locks](https://www.postgresql.org/docs/current/sql-lock.html).

The fresh broad regression run passes 191 tests: 162 capability/sandbox/compliance
and 29 Gate A tests. Secret scanning reports no findings. The local gate-evidence
check passes for one reconstructed CI gate; complete CI acceptance remains
unverified.

The subsequent quality review reproduced another false acknowledgement with
StaticPool and SingletonThreadPool: a second Session's failed BEGIN caused it
to roll back the first Session's flushed row, which then reported success.
Both failures were captured red against real SQLite. The helper now rejects
shared-connection pools before checkout; standard QueuePool and NullPool remain
supported. A positive NullPool test proves a new independent connection can read
the committed row. Custom pool/creator implementations are outside this proof.

Both fresh spec/security and quality reviewers approved the revised pool guard;
each independently ran 45 focused tests. Additional checkout-event probes prove
shared pools are refused without checking out their connection. Default shared
in-memory SQLite pools now intentionally refuse audit writes. The prior MyPy
internal error was traced to its corrupted SQLite cache; isolated fresh-cache
reruns are used for final typing evidence.

Fresh-cache result: the coordination helper passes MyPy. The full compliance
manager reports the same 13 pre-existing strict-typing errors as the baseline;
manager/repository-wide typing acceptance is still pending.


### Audited broker entry point and compliance typing — 2026-10-04

`CapabilityBroker.invoke_audited_enveloped` now brackets provider work and result
exposure with acknowledged compliance audit records. Audit record version 1.1
adds `started`: an attempt event with `not_checked` authorization, not success or
permission. Attempt/outcome events share a broker-generated opaque invocation ID.
The attempt must be acknowledged before policy, health or provider callbacks;
a missing sink or invalid timestamp/identity refuses before callbacks. Approved
input names come from the reviewed operation schema and values remain redacted.
Unknown adapter metadata retains an unknown version and discards input keys.

A trusted internal policy observer records allowed, denied, error or not-checked
outcomes accurately. Policy/schema/health refusals get outcome events; raw
exception text and arguments never enter these records. An envelope is returned
only after its outcome is acknowledged. If outcome storage fails after work,
`audit_unavailable` withholds the result and explicitly reports work may have
completed. Timed-out callbacks can still finish; a refusal does not prove no
provider effect. Missing outcomes require reconciliation, not automatic retry.
No exactly-once guarantee or retry deduplication is introduced.

The old `invoke` and `invoke_enveloped` remain unaudited compatibility paths.
Future exact ToolBus action handlers must use the new audited entry point and
inject trusted caller/agent identity and the startup-owned writer. This change
adds no production adapter registration or ToolBus handler; that vertical slice,
PostgreSQL coordination, status surface and later adapter rollout remain pending.

The 13 existing compliance-manager strict-typing errors are now cleared through
explicit factory/data/return types and publishing the already-validated entry
sequence. Existing KYC, legacy fallback, commit/recovery and coordination behavior
remain covered. Seven new broker behaviors and the started-record contract were
captured red first; three edge cases add compatibility/negative coverage. The
broad regression run passes 206 tests (177 capability/sandbox/compliance, 29 Gate
A). Strict MyPy passes broker, audit, compliance manager and coordination helper
using an isolated cache; changed Ruff lint/format pass. Full repository CI and
actual production authentication/provider/ToolBus integration remain unverified.

Four additional failing-first KYC regressions suppress raw database exception
text in submit, approve, reject and status-read logs; only exception class is
retained. This closes credential/payload exposure adjacent to the audit writer.

Final validation: 206 focused tests pass. Changed-file Ruff lint/format and secret
scanning pass; strict MyPy passes all four affected implementation modules. Fresh
independent spec/security and quality reviewers approved broker and KYC privacy
changes. Local evidence resolves one reconstructed CI gate; complete repository
CI acceptance is still unverified.
