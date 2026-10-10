# AI Core Job Runner Integration — 2026-10-10

## Repositories

- Control plane: `HACKLOVE340/HOPEFX-AI-TRADING`, branch `arena/79d3ab22-hopefx-ai-trading`.
- Execution plane: private `HACKLOVE340/hopefx-ai-job-runner`, branch `main`.
- Runner commit: `a53943f`.

## Control-plane wiring

The control plane now exposes `/api/ai-core/jobs` endpoints through `ai/job_runner_client.py` and `api/ai_core_jobs.py`. The browser supplies only a fixed job type, approval reference, and typed options. The backend binds `requested_by` to the authenticated operator, constructs the signed manifest, and keeps `AI_JOB_RUNNER_SECRET` server-side.

The AI Core panel contains a fixed-job console for report, paper backtest, walk-forward, Monte Carlo, test, and documentation jobs. It displays queue/running/completed/refused state, bounded output, artifact checksums, and cancellation. It does not accept a command string, arbitrary path, environment variable, credential, or raw runner URL from the UI.

## Runner controls

The private runner verifies HMAC signatures, expiry, nonce replay, `environment=paper`, and `network=disabled`. Its catalog creates fixed argv only. Its executor uses a scrubbed environment, no shell, closed stdin, a new process group, concurrency and resource limits, output/artifact caps, cancellation, and explicit durability state. The production container baseline runs non-root.

## Deliberate non-capabilities

No unrestricted terminal, arbitrary tool arguments, UI tool registration, model-written code execution, external target actions, credential access, live order placement/cancellation, autonomous self-escalation, or irreversible writes are connected.

## Deployment status

`AI_JOB_RUNNER_URL` and `AI_JOB_RUNNER_SECRET` are declared in `.env.example`, the primary Compose app service, and the Hostinger Compose app service. They intentionally default to empty. Until a real private runner deployment exists and values are injected into the server-side environment, the bridge returns `503` and the existing app is unaffected. No temporary sandbox URL or secret has been placed in source control.

## Verification

- Runner tests: 4 passed.
- AI Core bridge + governed action + defensive surface suite: 57 passed after the status-code correction.
- Frontend governed action + evidence ledger + AI Core regression suite: 16 passed.
- Frontend typecheck: passed.
- Runner secret is never sent to the browser or model.
