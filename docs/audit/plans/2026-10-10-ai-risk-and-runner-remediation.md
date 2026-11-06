# AI Risk and Runner Remediation Plan — 2026-10-10

**Status:** Plan committed before implementation; no application code, deployment, model training, broker call, or live service was changed or run in preparing this plan.

**Baseline:** `main` / `origin/main` at `17facf603a3558019390e3bb2f7390cd3827ddad`.

**Source audit:** [`AI_CONCERNS_AUDIT.md`](../../../AI_CONCERNS_AUDIT.md).

## Integration-only clarification — 2026-10-15

The owner approved the four fixed execution kits and an **owner-approved
detached-signature waiver** only. Trust is pinned to the exact lowercase
40-hex runner build commit **and** the canonical allowlist SHA-256; source,
handler, contract, normalized fixture provenance, HMAC/scope, typed inputs,
revocation, limits, and artifact confinement remain mandatory. All kit inputs
are the bundled `synthetic-demo-v1` fixture only, never real market data.

The deployment/network discussion below is historical planning, **not current
authorization**. This integration adds no runner service or network changes.
`AI_JOB_RUNNER_URL`, `AI_JOB_RUNNER_SECRET`, and `AI_JOB_RUNNER_EXPECTED_COMMIT`
remain blank by default, with only `${VAR:-}` app-service passthrough. Runtime
remains **UNVERIFIED / unconfigured** and no deployment is authorized. See the
[integration audit](../AI_CORE_JOB_RUNNER_INTEGRATION_2026-10-10.md) for the exact
trust-root/digest pins and live-catalog fail-closed contract.

## Objective

Remediate the AI, model-governance, execution-safety, and runner-isolation findings from the 2026-10-10 repository audit. Preserve the platform's existing fail-closed rules and the owner's fixed-job boundary. Do not enable live AI trading, train/promote a model, or deploy to a production VPS as part of this plan.

The audit established unsafe code paths and control defects; it did **not** establish that an intentional malicious backdoor, exploit, secret disclosure, duplicate live order, or financial loss occurred. The response is to remove unsafe execution paths, make trust boundaries explicit, and prove refusals with failure-injection tests—not to add a hidden administrator path or an unrestricted terminal.

## Locked safety rules

1. **No backdoor or covert access path.** Do not add hidden users, undocumented credentials, remote shells, arbitrary command/argument execution, model-controlled URLs, silent auto-update/auto-merge, undocumented outbound callbacks, or a Docker-socket mount. Do not pass application, database, broker, provider, proxy, or deployment secrets to model-authored code or a worker job.
2. **No model-authored code in the API/trading process.** A subprocess smoke test, AST filter, restricted Python builtins, or Python-level network blocker is not a security boundary. Until a genuinely isolated and reviewed execution environment exists, generated code is data for human review and is not compiled, imported, or run by the serving process.
3. **Keep fixed jobs fixed.** The only machine-executable jobs remain the constant-argv, enumerated-option, superadmin-2FA jobs in `api/admin_jobs.py` (MASTER_OUTSTANDING §A26). Never add a free-form AI terminal. Model content cannot choose executables, shell text, filesystem paths, network destinations, or privilege.
4. **Fail closed.** Unknown broker outcomes, unavailable audit or risk state, invalid model provenance, uncalibrated scores, missing required features, a corrupt findings store, or a failed authorization decision block the dependent action.
5. **No live external effects during development.** Use deterministic fakes and isolated disposable infrastructure. No live broker, production database, real provider key, production model activation, or VPS deployment is part of local implementation.
6. **No wholesale branch merge.** Mainline remains authoritative. Review individual fixes from PR #370 and the newer `arena/79d3ab22-hopefx-ai-trading` branch; do not treat either tip as merged or deployed. Do not wire the runner until its source and container contract are reviewable.
7. **Preserve files and capabilities.** Do not delete application files, features, history, or user data. Correct unsafe behavior in place; where safety is unproven, keep the feature present but explicitly disabled/refusing with an actionable reason. No capability retirement without separate owner governance.

## Deployment target and runner network

### Selected target profile

Use a **provider-neutral Linux KVM VPS** that satisfies the repository's documented operating profile: Ubuntu 22.04 or 24.04 (prefer 24.04), Docker Engine with Compose v2, about 2 vCPU and 40 GB disk, with **8 GB RAM recommended** for the application stack and an independently measured resource budget for any worker. A compliant host from any provider is acceptable; Hostinger is not the sole supported provider and no provider-specific control-plane feature is assumed.

For an SSH/deploy-user Compose deployment, use the canonical `docker-compose.yml` path described by `DEPLOYMENT.md` / `deployments/DEPLOY_VPS.md`. Do not make `deployments/docker-compose.hostinger.yml` the only target: its comments identify it as a panel-oriented variant, and its “generated” claim has no checked-in generator (MASTER_OUTSTANDING §A21). The exact VPS instance, region, address, and credentials are not known, so this selects a portable target **profile**, not a production host or permission to deploy.

### Planned network shape

- Create a dedicated Docker bridge named `hopefx-ai-runner-internal` with Docker's `--internal` setting. The deploy/bootstrap code must inspect an existing network and refuse to reuse it if it is not internal; it must not silently weaken isolation.
- Attach the application to both its existing Compose network(s) and this dedicated internal network. The application keeps its existing required connectivity; the runner does not inherit that egress path.
- Attach only the runner API and the application to the internal network. Give the runner a verified in-network DNS alias; do not guess its port or API contract before source review. Publish no runner host port and do not attach the runner to the default app/database/Redis network.
- Keep `AI_JOB_RUNNER_URL` empty by default so an unavailable or unapproved runner remains disabled. When enabled after review, it may resolve only to the audited in-network service name—not an arbitrary public URL. Keep authentication material server-side and out of frontend bundles, logs, job payloads, and model context.
- The runner must be non-root, read-only where practical, capability-dropped, `no-new-privileges`, resource- and time-bounded, and have no host filesystem mounts, host networking, Docker socket, database access, or external egress. Untrusted job code, if ever approved at all, needs an additional per-job VM/kernel-isolated boundary; the network alone does not make code safe.
- Verify app-to-runner succeeds only on the internal network; runner-to-internet, runner-to-database, and host-published access fail. Preserve the existing provider egress policy for normal application calls; this network change must not silently broaden it.

**Runner-source blocker:** The referenced private runner repository (`HACKLOVE340/hopefx-ai-job-runner`) returned GitHub `404` to the authenticated repository query in this session. Its source, image, port, API/auth contract, and deployment configuration could not be audited. Therefore no runner URL, secret, image, service, port, or production network attachment may be invented or enabled. The user must provide access to the intended source (or an equivalent reviewable source artifact) before cross-repository runner implementation or deployment.

## Affected flows and regression boundary

| Flow | Actor and goal | Critical behavior to preserve/prove |
|---|---|---|
| AI strategy proposal and registration | A signed-in user or authorized operator requests a strategy proposal | Proposal remains draft-only; registration never executes model-authored source in the API process; refusals are explicit and audited. |
| Signal inference to order intent | The trading engine scores a market observation and may request an order | Only a measured, provenance-bound, calibrated result can reach an execution gate; paper mode can never call a live-capable broker. |
| Order submission and recovery | Execution submits an order and later reconciles fills | Durable idempotent intent precedes submission; ambiguous venue results block replacement until reconciled; risk state and position state cannot fail silently. |
| Admin fixed job lifecycle | A superadmin with 2FA starts, observes, or cancels an enumerated job | Fixed argv/options, scrubbed environment, bounded resources/time, audit start/finish, no free-form shell or model-selected executable. |
| Model/evaluation lifecycle | An operator evaluates and may promote a candidate | Candidate, provider/model, artifact digest, feature schema, calibration, dataset, and report identities agree; missing or contaminated evidence refuses promotion/serving. |
| AI/tool authorization and audit | A user or agent invokes an allowed tool and the platform records the result | Canonical token checks and approval semantics apply; durable audit/health failures cannot be represented as successful or silently empty. |

Regression surface includes `execution/`, `risk/`, `core/signal_engine.py`, `ml/`, `ai/gateway/`, `ai/evals/`, `ai/sandbox/`, `ai/core/calibration.py`, `api/admin_jobs.py`, `api/ai_core.py`, `api/trading.py`, `api/gateway.py`, `api/dynamic_strategies.py`, `security/authorized_scan/` on PR #370, the production router registry, tests, Compose/deployment scripts, and the relevant project decision/evidence documents.

## Ordered implementation plan

The user authorized local remediation and explicitly authorized pushing completed fixes and findings to the private Arena branch on 2026-10-10. The private branch is not `main`; no PR or deployment is authorized. The repository-advisory route is unavailable for this private repository, as recorded in the follow-up audit, so the earlier missing-scope diagnosis is not a prerequisite that can be cleared by reauthorization. Continue on local security branches and the authorized private Arena branch; do not open a public issue, push `main`, open a PR, publish exploit detail, or deploy. Preserve files and capabilities as locked above. Use short-lived branches, one concern per branch, and separate commits for coherent fixes. For each behavior, write the regression test first, prove it fails against the vulnerable behavior, implement the smallest in-place fix, then rerun focused and cross-flow checks.

### Phase 0 — Disclosure, source, and baseline gate

- Follow `CONTRIBUTING.md`: do not disclose security details publicly. GitHub's repository-advisory endpoint returned `404`, and the authenticated Security page exposed no advisory-creation control for this private repository; the follow-up audit links the relevant GitHub documentation. The earlier assumption that reauthorizing `Repository security advisories: write` would resolve this is superseded. The user has authorized commits and pushes to the private Arena branch only; no public issue, `main` push, PR, production deployment, or broad disclosure is authorized. An existing private advisory or an owner-approved private disclosure route remains necessary if a formal external disclosure is later required.
- Obtain reviewable access to the private runner source. Record its immutable commit/image provenance, dependencies, entrypoints, job allowlist, ports, secret flow, mounts, capabilities, resource limits, and network behavior.
- Preserve main as the base. Recheck PR #370's current head and review comments before selecting any changes. The audit's latest relevant inline comment was `4235869121` on authorized-scan kill-switch clear/audit ordering; the latest general thread comment reported was `issuecomment-6092201264`. These are review context, not accepted fixes.
- Re-run the repository status scripts and capture a clean baseline. Baseline inspection already ran `backlog_report.py` and `gate_evidence.py --check`; the latter reported all discovered gates had evidence. These reports are not substitutes for behavior tests.

### Phase 1 — Order-routing and durable risk state (P1 release blockers)

- Make paper mode terminal: a missing/failed paper broker rejects, alerts, and trips the appropriate stop; prove zero calls to OANDA/FIX/live adapters even when live credentials/configuration are present in a fake test fixture.
- Block automatic FIX-to-REST submission after ambiguous timeouts while preserving explicit/manual REST support. Use a durable client-order ID and one idempotency identity; enter `unknown/reconciliation` and block replacements until venue absence/rejection is proven.
- Require a durable order intent before live submission; make intent/fill/risk publication atomic where possible, and reconcile unresolved intents and broker positions before new entries after restart.
- Treat risk-position notification/bookkeeping failure as a refusal to accept further entries until authoritative position reconciliation succeeds.
- Tests inject paper broker absence and exception, accepted-but-lost FIX acknowledgement, journal outage/crash, restart with unresolved intent, and position-state publication failure. Assertions cover no real call, no duplicate, no untracked fill, and no subsequent entry while state is unknown.

### Phase 2 — One authoritative, typed inference contract

- Add or complete one typed prediction result carrying measured/refused status and reason, model/provider/chain identity, artifact digest/version, ordered feature schema, required-feature presence, class labels, calibrator identity/quality, drift/data-quality state, event time, and decision ID.
- Clear measurement state before every score attempt; set it only after successful scoring. Never use finite `0.5`, imputed output, an exception fallback, or a stale cached score as measured evidence.
- Route the core signal path through the authoritative quality-gated gateway. For live-use contracts, block by default on missing calibration, insufficient sample evidence, drift/data-quality refusal, feature mismatch, or an unknown/one-class label set. Resolve positive-class probability from `classes_`; require the exact supported binary-label contract.
- Quarantine the known-contaminated active registry entry and make readiness report **no eligible model**. Do not select, retrain, register, or deploy a replacement model until MASTER_OUTSTANDING §A0 owner-only data-source and promotion prerequisites are satisfied. Do not loosen the age or quality gates to make startup green.
- Tests inject prediction exceptions, raw-only probabilities, missing/invalid calibrator, one-class/reversed labels, feature-group failure, wrong schema, drift evidence loss, and contaminated registry state. Verify every such case abstains and cannot be blended into an order score.

### Phase 3 — Disable the unsafe code-execution path in place; isolate the fixed runner

- Disable/restrict any path that imports or executes model-authored strategy source in the privileged API/trading process. Preserve safe proposal/draft behavior and require explicit human review for source changes. A passing dry run is not permission to execute untrusted code in-process.
- Keep only fixed, enumerated admin jobs under the existing superadmin-2FA and audit workflow. Validate job IDs and enumerated values server-side; reject shell carriers, unknown fields, paths, URLs, and arguments. No chat/tool call can start a command unless it maps to a reviewed fixed job with explicit authorization.
- After the runner source is accessible and reviewed, add the dedicated internal Docker network described above to the canonical Compose deployment path and the runner's Compose path. Verify the external network is created as `internal`, never published, and only the intended app/runner services join it. Keep runner disabled until an explicit server-side configuration and health check pass.
- Add static/Compose checks rejecting `privileged`, host networking, Docker socket mounts, unexpected bind mounts, published runner ports, runner membership in app/data networks, and non-internal runner networks. Add integration tests for allowed internal reachability and denied egress/DB/host access.
- Do not add arbitrary runner callbacks, arbitrary command execution, automatic code application/commit, or a model-authored job type. If genuine isolation cannot be proven with the available provider/kernel, leave generated-code execution disabled.

### Phase 4 — Bind evaluations and durable audit/calibration evidence

- Bind evaluation reports to exact provider/model/fallback chain, artifact digest/version, inference configuration, dataset/case-set hash, time window, and minimum sample requirements. Candidate gates refuse missing or mismatched identity.
- Make the AI-call audit sink durable and acknowledge persistence before any risk-sensitive action; expose sink health and sequence/retention. A sink outage blocks the dependent action rather than continuing with a log-only success.
- Persist shared calibration prediction/outcome records keyed by decision/model identity, and expose the actual worker/window/timestamp/retention and unavailable/incomplete states. No process-local ring or empty summary may impersonate durable evidence.
- Failure-injection tests cover sink outage, restart, multi-worker reads, mismatched report identity, stale case sets, partial persistence, and duplicate/retried events.

### Phase 5 — Complete the remaining AI/control P2 findings

- Online learner: correct the documented next-bar label (or explicitly version the chosen horizon), exclude incomplete bars, sort/deduplicate observations, and prevent repeated overlapping samples from masquerading as new evidence.
- Online feature schema: persist ordered names/version/hash and refuse mismatch; remove silent zero-padding/truncation on the production fit/predict path.
- Model loading: configured model-path absence or reload failure becomes a readiness/eligibility refusal, unless a separately audited and explicitly selected emergency fallback is authorized; verify opened bytes against registry identity, checksum, and age.
- Candidate quality: add time-ordered calibration metrics (including Brier/ECE/reliability with minimum sample rules), persist calibrator identity, and refuse missing/non-finite/invalid fields.
- Feature completeness: track presence and provenance for required groups; abstain on missing groups unless an exact, independently evaluated imputation policy is explicitly in the serving contract.
- Tool permissions: enforce `requires_approval` independently of risk tier; validate duplicate/contradictory registrations and test each tier.
- Gateway auth: remove duplicate legacy JWT verification in favor of canonical auth claims, lifetime, token type, issuer/audience, and revocation checks; test missing/expired/wrong-purpose/revoked tokens.
- Trading pause: a pause-store read failure returns halted/503 and cannot continue toward order submission.
- Kill switch: use one authoritative persisted state/event consumed by API and every execution path. Reset requires operator authorization, durable audit, and reconciliation. Do not change the latent Monte Carlo risk engine's intended algorithm or delete it until the owner resolves MASTER_OUTSTANDING §A8.
- Drift reference: missing percentiles are `unmeasured`, not an unmarked random Gaussian approximation. If an approximation is retained, make it deterministic, versioned, seeded, and explicit in the report.

### Phase 6 — PR #370 authorized-scan fixes and integration

- Make authorized-scan enable/disable plus audit append atomic; if durable audit fails, retain the fail-closed state and return an explicit unavailable result.
- Distinguish missing findings state from corrupt/unreadable state; report corruption, preserve/quarantine bytes, and refuse writes that would overwrite history until recovery is explicit.
- Register the scan router in the actual production `app:app` construction path only if its function remains in scope; test representative protected routes against that exact application, not only an isolated router factory.
- Rebase or cherry-pick only reviewed commits, rerun the full tests for the affected route and shared kill-switch consumers, and check that no feature silently becomes reachable through an unreviewed branch merge.

### Phase 7 — Hardening, operations proof, and release decision

- Run project lint/type checks and the affected unit/integration suites; run the full CI-equivalent suite and `pre-commit run --all-files`. Do not use `--no-verify`.
- Run targeted fault-injection tests, static secret scan, dependency/security checks, Compose rendering, and network policy tests. For integration proof use fake broker/provider services and disposable persistence; never use live broker credentials.
- Obtain a fresh independent adversarial review of the complete diff and cross-flow contracts. Verify app identity, router registration, secret redaction, unknown-state handling, failure recovery, and no new public/hidden endpoint.
- In an isolated staging-like VPS matching the provider-neutral profile, prove network membership, no published runner port, no runner egress/data-network access, resource ceilings, restart/reconciliation, and rollback. Production deployment remains a separate explicitly authorized release action targeting a specific VPS.
- Publish an operator runbook for measured/degraded/refused/unknown states and for recovery after an ambiguous order, audit outage, corrupt evidence, or kill-switch event. Never auto-resume live trading after a refusal or recovery.

## Finding-to-work traceability

| Audit finding | Planned phase | Required proof |
|---|---:|---|
| Paper-mode live-broker fallback | 1 | Zero live-adapter calls for paper failure/absence. |
| Ambiguous FIX-to-REST duplicate risk | 1 | Accepted-but-lost-ack test reconciles before any replacement. |
| Best-effort order-intent journaling | 1 | Journal outage blocks submission; restart reconciles unresolved intents. |
| Risk-state notification failure is swallowed | 1 | Failed publication blocks the next entry. |
| Unmeasured score can become neutral blended evidence | 2 | Injected score failure remains a refusal, never a blend. |
| Raw uncalibrated probability reaches core threshold | 2 | Raw-only inference cannot reach execution; calibrated identity is required. |
| Quality/drift gates are advisory or bypassed | 2 | Live-use route blocks on missing quality/drift evidence. |
| Contaminated model remains marked active | 2 | Registry invariant refuses contaminated active entry and readiness says no eligible model. |
| Model-generated code executes in API process | 3 | No import/exec path from model proposal to privileged process. |
| Python sandbox is not a security boundary | 3 | Kernel/container isolation tests and no secret/host mounts. |
| Evaluation report lacks candidate provenance | 4 | Model/provider/artifact/case/config mismatch is refused. |
| AI call audit is volatile/best-effort | 4 | Sink failure/restart tests prove durable acknowledgement and refusal. |
| PR #370 kill-switch clear is non-atomic with audit | 6 | Injected audit failure cannot leave scanning enabled. |
| PR #370 router absent from production app | 6 | Route tests use `app:app` and verify auth. |
| PR #370 corrupt findings treated as empty | 6 | Corrupt-state test preserves evidence and refuses overwrite. |
| Online learner target label mismatch | 5 | Hand-computed next-bar fixture and incomplete-bar refusal. |
| Online feature schema silently padded/truncated | 5 | Name/order/version mismatch abstains. |
| Missing configured model path falls back silently | 5 | Missing mount/readiness test refuses serving. |
| Candidate CI gate has no calibration requirement | 5 | Missing/invalid calibration metrics fail the candidate gate. |
| Missing feature groups are imputed and scored | 5 | Required-group failure produces explicit abstention. |
| Live predictor assumes class column semantics | 2 | Reversed, one-class, or unknown labels refuse. |
| `requires_approval` is not enforced | 5 | Approval-required tool invocation is denied until approval across risk tiers. |
| Legacy JWT verifier omits canonical claims | 5 | Missing expiry/type/issuer/audience/revocation tests deny. |
| Trading pause read error fails open | 5 | Config-store error returns halted/503 and prevents order submission. |
| Advanced risk monitor kill switch is local only | 5 | Persisted state reaches every actual execution path; reset is audited. |
| Calibration monitoring is process-local | 4 | Restart/multi-worker tests read shared scoped evidence. |
| Drift monitor invents unmarked Gaussian reference | 5 | Missing reference is unmeasured or deterministic, versioned, and labelled. |

## Stop conditions and owner decisions

- **Private disclosure:** GitHub's repository-advisory API returned `404`, and the authenticated Security page exposed no advisory-creation control for this private repository. As documented in the follow-up audit, the earlier diagnosis that only a missing token scope was at fault is incorrect; reauthorization alone will not make an unavailable private-repository feature appear. Do not substitute a public issue. The user authorized private Arena-branch commits/pushes; this is not a public disclosure, PR, `main` update, or deployment. Any formal external disclosure still requires an existing private advisory or an owner-approved private disclosure route.
- **Runner source:** grant repository access or provide a reviewable source artifact. Until then, leave `AI_JOB_RUNNER_URL` blank and do not add an image, port, secret, or runtime service.
- **Production host:** the profile is provider-neutral by instruction. A specific provider/instance, region, hostname/IP, deploy credentials, and maintenance window are unknown. Do not deploy until the user explicitly authorizes the exact target and release.
- **Model lifecycle:** MASTER_OUTSTANDING §A0 requires current licensed market data, matching macro data, approved registration/deployment, and an owner-approved retraining schedule. No training or promotion occurs before those are satisfied.
- **Latent advanced risk engine:** preserve behavior until MASTER_OUTSTANDING §A8 owner decision selects repair versus removal; do not invent risk numbers or silently delete the capability.
- **Generated strategy behavior:** this plan selects the safe consequence of the user's “no backdoor” instruction—no in-process execution. If the isolated runner cannot meet the stated constraints, generated-code execution remains disabled; a human-reviewed source change is not an automatic execution grant.

## Completion criteria

The remediation is complete only when every in-scope finding has a passing regression/failure-injection test, all code and Compose changes pass repository gates, a fresh independent adversarial review has no blocking findings, and the target network/runner behavior is proven in isolated staging. Any owner-only or deployment-dependent item not proven is reported as `UNVERIFIED` with its exact blocker; it is never described as fixed merely because a plan, code path, or test file exists.
