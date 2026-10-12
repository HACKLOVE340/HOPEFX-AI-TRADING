# Cross-repository integration gates — 2026-10-10

## Scope

This note records the hardening evidence shared by `HOPEFX-AI-TRADING` and
`hopefx-ai-job-runner` on branch `manus/hardening-p0`. The tests use only local
fixtures, temporary state directories, FastAPI `TestClient`, and local fakes.
They do **not** access brokers, credentials, external targets, production
systems, or live trading.

## Controls exercised

| Boundary | Negative injection | Evidence |
|---|---|---|
| Control plane → signed runner manifest | Add an arbitrary `command` field; change the signed manifest to `network=enabled` or `environment=live` | `HOPEFX-AI-TRADING/tests/integration/test_runner_control_plane_boundary.py`; `hopefx-ai-job-runner/tests/test_cross_repository_gates.py` |
| Runner admission durability | Corrupt the state document; recover a queued record and verify the interrupted result is persisted before a new reader sees it | `hopefx-ai-job-runner/tests/test_cross_repository_gates.py`; `hopefx-ai-job-runner/tests/test_runner.py` |
| Runner deployment boundary | Check that documentation keeps network/resource isolation as a deployment requirement and does not claim live trading | `hopefx-ai-job-runner/tests/test_cross_repository_gates.py`; `hopefx-ai-job-runner/tests/test_deployment.py` |
| AI authority boundary | Mutate the exact approved action parameters, requester, or scope; forged/bare approval is refused | `HOPEFX-AI-TRADING/tests/unit/test_tool_authorization_binding.py`; `tests/unit/test_ai_tool_permissions.py` |
| Model/telemetry truthfulness | Contradict identical model bytes or remove telemetry, and require refusal/unavailable rather than a successful or zero-valued claim | `tests/unit/test_model_authoritative_provenance.py`; `tests/unit/test_audit_durability_and_truthful_telemetry.py` |

## Commands and results

Run from the repository roots:

```text
cd /home/ubuntu/audit-work/hopefx-ai-job-runner
uv run --extra test pytest -q tests/test_runner.py tests/test_analysis_jobs.py tests/test_deployment.py tests/test_cross_repository_gates.py
uv run ruff check runner jobs tests
python -m compileall -q runner jobs tests

cd /home/ubuntu/audit-work/HOPEFX-AI-TRADING
pytest -q tests/integration/test_runner_control_plane_boundary.py tests/unit/test_tool_authorization_binding.py tests/unit/test_model_authoritative_provenance.py tests/unit/test_audit_durability_and_truthful_telemetry.py
ruff check tests/integration/test_runner_control_plane_boundary.py tests/unit/test_tool_authorization_binding.py tests/unit/test_model_authoritative_provenance.py tests/unit/test_audit_durability_and_truthful_telemetry.py
python -m compileall -q tests/integration/test_runner_control_plane_boundary.py tests/unit/test_tool_authorization_binding.py tests/unit/test_model_authoritative_provenance.py tests/unit/test_audit_durability_and_truthful_telemetry.py
```

The command transcript and pass counts are recorded in
`/home/ubuntu/audit-work/fix-reports/10-integration-gates.md` after execution.

## Release posture and remaining limits

The runner remains **paper/local-only**. Its compose file and Dockerfile express
an intended isolation boundary, but these tests do not prove a deployed
container's network namespace, cgroup/PID limits, seccomp behavior, read-only
mounts, image provenance, or restart behavior in an orchestrated environment.
The control-plane boundary tests do not prove a production caller actually
submits to the runner. Live broker connectivity, credentials, live trading,
profitability, and hosted CI remain unverified and are not marked complete.
