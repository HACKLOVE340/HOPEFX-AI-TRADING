# AI Core Job Runner Integration — 2026-10-10

## Repositories

- Control plane: `HACKLOVE340/HOPEFX-AI-TRADING`, branch `arena/79d3ab22-hopefx-ai-trading`.
- Execution plane: private `HACKLOVE340/hopefx-ai-job-runner`, branch `main`.
- Historical runner inspection: `a53943f` (not an authorized deployment pin).
- Current integration work: Hub feature branch `feature/kit-manifest-api`; no merge or deployment authorized.

## Control-plane wiring

The control plane exposes `/api/ai-core/jobs` endpoints through `ai/job_runner_client.py` and `api/ai_core_jobs.py`. For kits, the browser supplies only a fixed job type, approval reference, and operator identity; typed legacy options remain available only to test-suite/docs-check jobs. Unknown fields and caller-selected kit identities, parameters, snapshots, trust roots, or digests return `422`. The backend binds `requested_by` to the authenticated administrator, constructs the signed manifest, and keeps `AI_JOB_RUNNER_SECRET` server-side.

The AI Core panel contains a fixed-job console for report, paper backtest, walk-forward, Monte Carlo, test, and documentation jobs. It displays queue/running/completed/refused state, bounded output, artifact checksums, and cancellation. It does not accept a command string, arbitrary path, environment variable, credential, or raw runner URL from the UI.

## Runner controls

The private runner verifies HMAC signatures, expiry, nonce replay, `environment=paper`, and `network=disabled`. Its catalog creates fixed argv only. Its executor uses a scrubbed environment, no shell, closed stdin, a new process group, concurrency and resource limits, output/artifact caps, cancellation, and explicit durability state. The production container baseline runs non-root.

## Deliberate non-capabilities

No unrestricted terminal, arbitrary tool arguments, UI tool registration, model-written code execution, external target actions, credential access, live order placement/cancellation, autonomous self-escalation, or irreversible writes are connected.

## Deployment status

`AI_JOB_RUNNER_URL`, `AI_JOB_RUNNER_SECRET`, and `AI_JOB_RUNNER_EXPECTED_COMMIT` are declared in `.env.example`, the primary Compose app service, and the Hostinger Compose app service. All intentionally default to empty, with only `${VAR:-}` passthrough in Compose. No runner service, image, or network attachment is added. Kit readiness requires all three settings and an authenticated matching live catalog; otherwise kit submission returns a safe `503`. No temporary sandbox URL, secret, or deployment commit has been placed in source control. Runtime remains **UNVERIFIED / unconfigured**; no deployment is authorized.

## Historical verification — 2026-10-10

- Runner tests: 4 passed.
- AI Core bridge + governed action + defensive surface suite: 57 passed after the status-code correction.
- Frontend governed action + evidence ledger + AI Core regression suite: 16 passed.
- Frontend typecheck: passed.
- Runner secret is never sent to the browser or model.

## Approved execution-kit integration status — 2026-10-15

The repository owner approved integration of exactly `report:v1.0.0`,
`backtest:v1.0.0`, `walk_forward:v1.0.0`, and `monte_carlo:v1.0.0` on
2026-10-15. The **owner-approved detached-signature waiver** covers only the
detached release-signature requirement. The trust root is the exact pair of
the immutable runner build commit (`AI_JOB_RUNNER_EXPECTED_COMMIT`, lowercase
40-hex) and allowlist SHA-256
`bf0a45c36617448341065c4361bfc39ff46ec393f6579ae7da22786fb4afb827`.
Both fields are included in the signed v2 `trust_root`; neither a moving ref
nor another runner commit with the same allowlist is accepted. Hub constructs
the pinned kit/source identity, fixed family preset, and `synthetic-demo-v1`
snapshot metadata server-side. Manifest snapshot SHA-256 is the digest of the
validated, normalized snapshot:
`ebfc23939cfc3396dc3c02f95541bbe540b778d50afc05a558543bd9420a8578`.
Cross-repository tests compare this digest directly with handler result and
HTTP job-artifact provenance, not a different hash of raw fixture JSON. Source revision
and tree, handler/contract/fixture digests, HMAC and approval-scope binding,
typed input validation, revocation, resource limits, and artifact confinement
remain required controls.

The operator supplies only a job type and an opaque `approval_ref`; the Hub
still requires the administrator role and binds `requested_by` to the
authenticated operator. `approval_ref` is not queried against an independent
approval-record service and is not independently validated by the runner. The
canonical approval-scope hash binds the opaque reference to the selected job,
operator, pinned identity, snapshot, fixed parameters, resources, and expiry;
the HMAC covers the complete manifest.

All four kits remain synthetic-demo-only, paper environment, and network
disabled. No real market data, live actions, deployment, runner URL, or secret
was provided or authorized. Hub keeps endpoint, secret, and expected-commit defaults empty and
returns a safe `503` for submit until configured; its local non-secret kit
catalog remains visible while unconfigured. Test-suite and docs-check remain
on their legacy v1 manifest path.

Catalog availability is fail-closed: the authenticated live catalog must match
the exact runner commit, allowlist digest, all four approved/non-revoked kit
entries, source identity, normalized snapshot digest, and fixed presets. It
must report each entry available and the runtime available, with `terminal=false`
and `arbitrary_arguments=false`. Missing, malformed, mismatched, unapproved,
revoked, unauthenticated, or unavailable catalogs never authorize kit submission.
The local catalog exposes the pinned trust root with `runner_commit=null` when
the expected commit is missing or invalid; it exposes no endpoint or credential.

**Code integration is not runtime deployment.** A successful local contract
test proves only compatibility of the checked-out Hub and runner code. It does
not establish that a runner is deployed, reachable, configured with a secret,
or executing jobs; production runtime and deployment remain **UNVERIFIED**.
The runner's checked-in allowlist is the trust root, so emergency revocation
still requires stopping old runner builds and deploying an updated
allowlist-bearing build.
