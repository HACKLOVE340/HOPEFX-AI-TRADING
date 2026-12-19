# Experimental paper execution capability

This is an opt-in experiment, **not live-trading authorization**. The direct
`ExecutionEngine` paper submission path can issue a single-use capability after
an injected synchronous or asynchronous full-intent gate returns the literal
`True`. There is no default trusted policy or authenticated caller wiring. A
gate supplied by an untrusted in-process caller is not an authority. The
asynchronous signal `risk.gatekeeper.Gatekeeper` expects different inputs and
returns a result object, not literal `True`; it is not an issuing policy here.
Other broker and algorithm routes are not covered; enforced algorithm children
remain blocked. Enabling the flag does not secure every route in the repository.

The durable record binds the paper user and namespace, request ID, symbol,
side, quantity, order type, prices, protections, strategy and permitted metadata.
A database update consumes the token once. The paper scope is checked against
the actual broker and Redis store namespace, including immediately before the
selected broker call inside the paper consistency operation. When no Redis store
exists the scope includes an instance nonce and process ID: another in-memory
broker, a fork, or a restart cannot spend the token even with the same labels.
Switching between local and Redis storage also changes the scope. The changed
scope format invalidates previously issued paper capabilities; stop workers and
reconcile outstanding submissions before upgrading. The Redis scope still does
not authenticate or distinguish backend servers with the same namespace, and
mixed-version workers remain unsafe. This is not an identity credential:
arbitrary in-process mutations, store internals and callable changes are not a
defensible authentication boundary. Concurrent
mutation is not completely eliminated. Live brokers fail closed in this path
when enforcement is enabled; flag-off behavior is unchanged.

Migration `e31f92a7c5b4` reserves an account/order key for every new full-intent
capability. Reservations survive consumption, revocation and expiry: retrying
an order with the same ID is deliberately refused and needs reconciliation,
not a new token. A cancelled issuance can commit in its worker after the caller
has stopped waiting, leaving a reservation without a delivered token. Capability
migrations permit a downgrade only if every relevant capability-history field
is empty, checked under a database write lock; populated history still refuses
downgrade. PostgreSQL behavior of this guard is not yet verified locally.
Existing legacy decisions have no reservation and cannot be upgraded into a
full-intent capability through the legacy issuance primitive. Back up and plan
an operator-controlled recovery before migrating; there is no automated cleanup
or reissuance protocol.

Issuance currently occurs before the engine's separate pre-trade, margin,
leverage, Sharpe and algorithm checks. A later refusal can therefore leave an
unused reservation. The capability is consumed in the paper consistency worker after the broker
circuit breaker admits the call, immediately before the broker call. This
narrows, but does not eliminate, the gap between consumption and execution.
The shared broker circuit currently counts a rejected capability as a failure;
repeated invalid attempts can open it. They must not count as broker successes,
which would incorrectly reset the breaker. A neutral refusal outcome is not
implemented.
A cancellation or timeout cannot stop a running worker: the order may still
execute after its caller returns. The engine conservatively latches an unknown
outcome on cancellation during write-ahead, submission or post-fill processing,
preserving multiple in-flight unknown request IDs. Where cancellation or a
broker-call exception could leave a worker running, the latch cannot be cleared
in that engine instance, even if an early broker lookup finds nothing. Stop and
verify quiescence of all relevant workers before reconciling and recovering;
restarting without doing so is unsafe. Other unknowns can be individually cleared
after reconciliation. The latch is in-process, not durable or shared across processes. The SQL write-ahead journal refuses a second
submission with an already-recorded client/request ID, including after a
pre-send refusal; those IDs require operator reconciliation rather than an
automatic retry. This assumes the deployed orders table retains its unique
`order_id`/`client_order_id` constraints and is shared by the callers. The
concurrent reservation was tested on migrated SQLite, not a live PostgreSQL
server. This is not automatic restoration of the account-wide latch. Reconcile the durable journal and actual account
before any subsequent order, including after restart. These cases are not
automatically resolved. Consumption and the broker effect are not one
transaction, and an approval can expire or be revoked after consumption. Do
not treat the capability as proof of a fill or of current risk state.

Tests exercise SQLite, concurrency, fake Redis, replay, mutations and selected
cancellation outcomes. PostgreSQL runtime behavior, live credentials, actual
Redis failure/lease timing, cross-process revocation races and recovery from
uncertain commits are not established. A production boundary requires trusted
identity/policy, atomicity and reconciliation design across all routes and
per-child authorizations, followed by real integration and adversarial tests.

The REST order lifecycle's Redis-unavailable paper exception is not a durable
idempotency guarantee. For this exception the resolved paper object and its
market entry are checked again immediately before submission; a changed object
or entry is refused. The market entry now forwards the client order ID to the
paper broker's duplicate guard, which binds the replay to the stored order
fields. Older paper orders without that intent metadata refuse replay rather
than being treated as verified; operators must reconcile them. These checks do
not protect against arbitrary in-process class or broker mutation, and other admission steps still resolve
accounts independently. Redis operation failures refuse instead of switching to
local storage. New in-flight and unknown records no longer expire automatically;
completed responses retain their configured TTL. An interrupted claim therefore
needs quiescence, reconciliation and controlled cleanup, and unresolved records
can accumulate indefinitely. This change does not remove TTLs from older records
already in Redis, and old workers can still create expiring claims during a mixed
version rollout. Stop and reconcile those workers and existing records; do not
assume the deployment has been migrated. Redis eviction, data loss, or explicit
deletion can still remove a claim. The REST lifecycle now gives each claim an
invocation-specific identifier and uses atomic compare-and-change for completion,
unknown marking and release, so an old invocation cannot overwrite or delete a
replacement claim through this API. An owned unknown cannot be cleared by that
lifecycle API. This does not stop a worker that has already passed admission from
sending after its claim is removed, and old code or direct Redis writes can bypass
the check. The paper volatility trimmer now passes a per-invocation claim ID to
the same store operations; an injected replacement adapter must implement the
same atomic fencing contract. Other legacy unowned callers remain vulnerable to a
same-value replacement (ABA). Local fallback
claims are synchronized only within one process and vanish on restart. An opt-in
integration test exercised the claim and fencing Lua against standalone Redis
7.2.11, including a lost transition reply and an eight-process claim race. This
is not evidence of persistence, replication, failover, eviction, cluster behavior
or broker-send fencing. Do not rely on this exception for live execution or
cross-worker safety. Recovery requires further concurrency and integration tests.

The separate paper volatility trimmer attempts to suspend its account before
writing an unknown idempotency outcome, including after cancellation or failure
to persist a confirmed result. If the suspension write fails it also latches
the account in that process and reports degraded health. This latch is neither
durable nor cross-process: stop other workers, reconcile the venue and repair
and verify the persisted suspension before restarting. The JSON state file now
uses a stable POSIX lock file and combines suspension, rate checks and attempt
recording under one lock. This works only for cooperating workers sharing a
filesystem with reliable flock and atomic rename; isolated volumes, network
filesystem behavior, mixed-version workers, lock-file deletion, and power-loss
recovery are not established. Lock acquisition is blocking and a stalled lock
holder can stall the async caller; availability under filesystem failure is not
established. A worker admitted before a suspension can still send. The operator
release route now compares the audited suspension snapshot under the same file
lock before removing it; a changed suspension yields a conflict. New suspension
records carry unique IDs, while legacy records are matched by their full contents
and cannot resist byte-for-byte restoration by older writers. The CLI reads its
own snapshot and does not authenticate the actor. New suspensions retain earlier unresolved suspension details for review and in
the release record; this history can grow without bound. Neither interface
verifies worker quiescence or venue reconciliation. An already-running close may
finish after cancellation;
do not release until all workers are stopped, quiescence is verified and every
possibly affected position is reconciled.
