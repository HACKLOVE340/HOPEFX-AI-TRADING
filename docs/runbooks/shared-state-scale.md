# Shared state before increasing capacity

**Tier:** T2 · **Owner:** hacklove340 · **Status:** implementation and acceptance runbook

This is the first implementation package from the six-area institutional-scale
assessment. It tightens support ownership, AI worker liveness/cancellation, and
Helm configuration. It does not certify the whole application, a supported user
count, a production deployment, or completion of the remaining platform work.
Platform requirements remain owned by Group 2; this runbook records the
implementation and evidence rather than copying the specification.

## Support operator flow

An authenticated operator claims a ticket before replying, releasing or resolving
it. Claim uses a conditional database UPDATE: under contention exactly one
different operator wins, and the loser receives the existing conflict response.
Reclaim by the holder remains idempotent. Other ticket mutations acquire a
database write lock before reading authority, then hold it through the message
insert and commit. SQLite ignores SELECT FOR UPDATE, so the common implementation
uses a no-op UPDATE that also serializes writes on PostgreSQL.

Wrong-holder and missing-identity writes refuse without committing changes.
Release and operator reply cannot reopen a resolved ticket. Customer replies
still reopen their own thread; the human-escalation floor remains sticky and an
AI cannot resolve an escalated thread. Existing API role and customer ownership
checks remain in place. Queue announcements follow successful commits; refused
actions do not announce success. No schema migration is introduced.

## AI operator flow

Each active runner acquires a unique owner identity. Its Redis lease lasts 30
seconds and one maintenance thread renews it every second while work is active.
Stored records carry the owner, state revision, start time and elapsed measurement.
A request reaching another worker sees running/queued state while the owner is
live; absence from that reader's memory no longer implies interruption.

Expired leases cannot be renewed. A late physical thread cannot publish an
accepted result after owner expiry. The runner exposes interrupted state with a
reason. Liveness-query failure raises unavailable; it is not evidence of a dead
owner. Legacy records without owner evidence are shown as interrupted with an
explicit absence-of-verified-liveness reason. There is no automatic takeover or
replay of work that may already have produced an external effect.

Cancellation is keyed by operator and job. Another worker verifies that the
latest record belongs to the caller and has a live owner, then persists a request.
The owner polls it, checks it before starting queued work, and checks it atomically
when accepting a result. WATCH/MULTI protects result publication from a cancellation
arriving after the worker's preliminary check. Revisions prevent stale record
writes. A running Python thread cannot be forcibly killed; cancellation discards
its result, and physical admission stays occupied until the thread returns.

Shared-store writes are mandatory when RedisJobStore is installed. Set
`HOPEFX_AI_REQUIRE_SHARED_JOBS=true` to refuse runner creation when the configured
store cannot be installed. The chart sets it explicitly. AI Core submit, list and
cancel endpoints return a redacted 503 with Retry-After on shared-state failure.
The cancellation response continues to mean a request was accepted, not that a
physical worker was terminated. Other entry points must handle the same typed
exception; this package does not assert a universal application error boundary.

The backend is a direct Redis endpoint supporting WATCH/MULTI. Redis Cluster
cross-slot transactions and Sentinel failover fencing have not been validated.
Lease renewal failure does not resurrect authority. Redis persistence, retention,
eviction policy, backups and failover behavior still require operational evidence.

Visible running/queued counts include the operator's shared records. Capacity and
admission-wait measurements remain process-local and their scope is explicit in
the response. This is not a global admission quota or an exactly-once scheduler.

## Deployment contract

The compatibility profile stays single-replica with local Redis. Its rollout is
Recreate so replacement pods do not overlap local Redis/RWO state. This can cause
downtime and is a development profile, not a high-availability claim. Local Redis
does not gain durable storage from this change. The separate trading pod must
receive a reachable shared Redis endpoint; localhost in that pod cannot reach
the API's sidecar.

Before configuring multiple API replicas or autoscaling:

1. Disable `redis.sidecar.enabled` and provision one shared `env.REDIS_URL`.
   Obvious loopback endpoints are refused. The static guard does not prove DNS,
   TLS, authentication, HA, or that the endpoint is actually shared.
2. Supply a PostgreSQL `secrets.DATABASE_URL` through the deployment secret source.
   Never put production credentials in a committed values file.
3. Use ReadWriteMany for shared model storage, or disable chart persistence and
   provision immutable model assets separately. Disabling the PVC alone does not
   supply those assets or recover state.
4. Keep `HOPEFX_AI_REQUIRE_SHARED_JOBS=true`. Verify all pods see the same records,
   cancellation requests, paid-budget counters and operational configuration.
5. Pass the remaining acceptance work below before setting
   `scaling.readinessConfirmed=true`. This is an operator declaration, not a
   measurement or approval generated by the chart.

The trading workload remains exactly one replica with Recreate. The old values
comment promising two deployed standby writers has been corrected. Distributed
trading fencing is not implemented by increasing this setting.

## Verification and scope

Fail-first cases reproduced double claims, unauthorized replies/resolution,
misreported remote jobs, missing remote cancellation, unsafe chart rendering,
unhandled job-store outages, and silent local fallback. The cancellation race
injection asserts that it actually ran. Tests use synthetic accounts and work;
no model provider, real order, customer record or deployment is exercised.

Project tests:

```bash
pytest tests/unit/test_support_concurrent_ownership.py \
  tests/unit/test_jobs_shared_worker_ownership.py \
  tests/unit/test_chart_shared_scaling.py \
  tests/unit/test_ai_job_shared_state_api.py
```

The support fixture runs SQLite plus an isolated PostgreSQL schema when
`HOPEFX_TEST_POSTGRES_URL` is provided. The Redis fixture runs fakeredis plus a
dedicated Redis service when `HOPEFX_TEST_REDIS_URL` or
`HOPEFX_TEST_REDIS_SOCKET` is provided. It refuses pre-existing Alice records and
removes only keys created by its test. Never point these variables at production.
Helm rendering requires Helm on PATH or `HOPEFX_HELM_BIN`.

Local proof: SQLite transactions, two actual runners, fakeredis, a real disposable
Redis 6.2.14 service over loopback, and Helm 3.19.0 rendering. PostgreSQL cannot be
started as a non-root process in this sandbox and remains unverified locally;
those cases skip with a reason. A focused CI workflow supplies PostgreSQL 16 and
Redis 7 and checks their cases without treating a skip as evidence. CI results
must be read before promotion.

The broader local API regression run uses the actual target routers and auth
dependencies with the existing tests' chosen caller identities. Only parent
package aggregation is bypassed because the connected source snapshot is partial.
It is not proof of full application startup or real login. Existing role, privacy,
streaming, timeout, recovery and operator-queue tests remain in the regression set.

Review: self-reviewed, lower assurance. Full repository lint, coverage, registry
ratchets, migration replay, deployed authorization and independent review remain
release checks; a partial checkout cannot attest them.

## Remaining acceptance work across the six areas

| Area | Next implementation and proof |
|---|---|
| Traffic | Canonical shared PostgreSQL/Redis topology; finite pools; rate limits across outages; workload and soak tests with latency/error/memory evidence. |
| AI | Global resource fairness/admission, durable execution where needed, provider retry/cost bounds, operator-scoped observability, lease/failover chaos tests. |
| Isolation | Real caller/tenant/account matrix; prove the current distributed paper-state ownership and writer fencing across independent processes; explicit permissions for each live venue account. |
| Super admin | Durable high-impact audit transactions; serialized hash-chain appends; delegated staff roles; cross-worker state and device-ledger recovery. |
| Support | Cursor pagination and authoritative backlog totals; SLA calendars, specialist routing, staffing/capacity, multilingual/adversarial answer QA. |
| Recovery | Owner-approved RPO/RTO; PostgreSQL PITR/WAL, immutable offsite backups, complete state inventory, restore/failover/reconciliation rehearsals. |

Do not mark these pending stages as defects merely because Arena has not reached
them. Do not infer production readiness from this package's passing tests.
