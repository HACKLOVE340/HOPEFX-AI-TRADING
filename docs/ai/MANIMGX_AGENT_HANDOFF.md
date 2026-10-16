# Commit scope

This handoff was prepared before this foundation commit. The files listed below now ship in this commit; references to 'no commit' in the checkpoint describe the earlier session state. This is still staged, unconnected code, not a working video feature. No real ManimGX render or full-repository checks have passed here.

# HOPEFX ManimGX — agent continuation instructions

Date: 16 October 2026. Status: partial local implementation, not committed or integrated.

Continue this work in HACKLOVE340/HOPEFX-AI-TRADING. The owner's agents are to finish the implementation and execute genuine rendering tests in their environment. Do not restart the platform audit or rebuild existing systems.

## Start from repository truth

Re-fetch and inspect the current working branch and uncommitted changes before editing. The last inspected branch was `arena/340fc2bc-hopefx-ai-trading` at `504f5674cc56043ed2189b619cdba7ff58e4a795`; it may have advanced. Do not reset to that SHA, overwrite newer work, switch to main, create a replacement branch, or push the entire supplied folder as a repository snapshot. Follow the owner's current branch instruction if it differs.

Read the current AGENTS.md, CLAUDE.md, constitution, applicable nested guidance and flow-by-flow skill. Run the repository's backlog/evidence commands and use its TDD workflow. Preserve trading/risk gates and the approved AI Core head artwork and workspace.

## What the accompanying archive actually contains

- `ai/media/scene.py`: immutable bounded illustrative scene requests; line and two-value risk templates; printable text and numeric validation; canonical scene digest.
- `ai/media/supervisor.py`: async supervision of a server-configured interpreter and fixed worker entrypoint; private temporary directory; environment allowlist; timeout/cancellation cleanup; bounded artifact bytes and digest.
- `ai/media/__init__.py`: package marker.
- Two unittest files covering 15 tests. They ran successfully on Python 3.12 in this session, with real child processes but synthetic output fixtures.

These are review inputs, not an approved production patch. Compare paths against current HEAD before copying; do not overwrite any existing implementation. The archive deliberately excludes the source checkout, credentials, environment, dependencies and compiled artifacts.

No ManimGX worker entrypoint exists in this handoff. No production caller invokes the new supervisor. No API route, ToolBus registration, durable media job, artifact store, browser integration, narration or 3D implementation has been added. No genuine video has been rendered. No integration commit or push was made.

## Architectural direction

Keep HOPEFX's supported Python 3.12 trading/API runtime. Use a separate Python 3.13-or-newer worker environment for ManimGX. The inspected upstream package declares version 0.1.1 and requires Python >=3.13; verify the current upstream release and pin reviewed dependencies in the worker's own reproducible environment. Do not upgrade the trading backend solely for this renderer.

Python 3.13.16 installed locally, but downloading ManimGX from PyPI was blocked by this session's network policy. Your environment must independently attempt installation. If that also fails, report the exact failure and preserve completed work; never fabricate a render or mark fixture tests as video proof.

## Finish the first complete flow

1. Review the supplied contracts and supervisor. Improve them where the current architecture and adversarial tests require it. Preserve strict type checks, byte/point/text/time bounds, non-finite rejection and illustrative labels. The current contract does not support recorded-market-data provenance; do not imply it does.
2. Implement the actual fixed worker entrypoint in its isolated environment. Independently validate JSON in the worker before rendering. Accept reviewed templates and bounded declarative input, never arbitrary Python, shell, URLs, output paths or renderer flags from users or models. Render one real labelled 2D scene first.
3. Use existing authenticated task policy, ToolBus, applicable adapter broker and job infrastructure. Inspect real callers and decide where rendering belongs. Do not widen the read-only chat tool scope or bypass durable approvals merely to make dispatch work. Use the existing quota/spend policy; unknown cost is unmeasured, never zero.
4. Implement scoped durable jobs and artifacts with idempotency, ownership, admission/concurrency limits, worker leases/fencing and restart behavior. Reuse existing components. Both job lookup/cancellation and artifact retrieval must deny cross-user access through normal application entrypoints.
5. Connect cancellation to the actual render coroutine/worker. The existing internal JobRunner's cancellation can discard a result without terminating a running thread; it does not automatically cancel this coroutine. Explicitly propagate cancellation and timeout across the chosen worker boundary and reject late results.
6. Persist validated artifacts through the existing protected artifact path, then present the result through the existing AI Hub video panel/panel contract. Verify authenticated media delivery works with the browser player; do not assume a video element can supply a bearer header. Do not expose filesystem paths or long-lived bearer tokens in media URLs.
7. Show queued/running/succeeded/failed/cancelled/timed_out/unavailable distinctly. Support playback error and retry, accessible controls, captions/transcript and a static/reduced-motion alternative. Preserve the approved head/workspace. Follow the repository prototype approval rule if a major new UI interaction is needed.
8. Demonstrate a real video from authorised request through rendering, protected retrieval and browser playback. Then complete narrated explanations and useful 3D scenes with accurate inputs and the existing approved voice/provider/egress controls. Keep these later requirements visible in the backlog.

The current external jobs API at the inspected checkpoint already uses `_runner_resolver` returning `runner_client`. Do not repeat the older disconnected default-constructor finding as current. Its job-type allowlist and reviewed kit contracts are closed: any rendering extension must coordinate the control-plane contract, kit pins and actual released worker handler. An allowed manifest is not proof of runnable execution.

## Security and review notes

The supervisor provides process separation, not a security sandbox. Production execution needs an unprivileged container/service with no unnecessary network access, restricted mounts/read-only root and enforced CPU, memory, disk and PID limits. The present supervisor does not itself enforce all those resource limits or global concurrency.

Its interpreter and worker arguments must come only from trusted server configuration. It discards subprocess stdout/stderr instead of collecting unbounded logs; add safe diagnostics without leaking secrets or raw private inputs. The artifact `ftyp` check is only an MP4 container signature smoke check. Genuine decoding and playback still need proof.

The supervisor kills a process group and reaps the direct child. Its cancellation test currently asserts cancellation propagation; strengthen proof by checking child/descendant termination and absence of late writes. Test repeated cancellation, cancellation during subprocess launch, timeout, orphan descendants, oversized/non-regular/symlink artifacts and dependency absence. Review cleanup under every interruption before enabling it.

One independent reviewer assessed the planned boundaries before implementation. No completed independent review of the final source occurred in this session. Obtain the repository-required fresh code/security review; do not report this package as independently approved.

## Verification and handover requirements

The local focused check was:

```bash
python -m unittest discover -s tests/unit -p 'test_animation_*.py' -v
```

Result: 15 passed, 0 failures, 0 skips, on the partial local source set. The full repository suite, lint/type checks, pre-commit, dependency audit, actual ManimGX rendering and browser tests were not run here. Run all applicable checks in the full checkout; preserve exact execution evidence.

Write failing-first regression and injected-defect tests. Register new safety controls in `docs/GATE_EVIDENCE.toml`, update affected architecture/routing/backlog/configuration documents, and run the applicable doc and safety gates. Keep source presence, caller reachability, real execution and production readiness separate.

Use section 14 of `HOPEFX_AI_Hub_135_Product_Benchmark_2026-10-16.md` for the complete MG-01 through MG-17 acceptance checklist. This handoff adds the concrete partial code state; it does not replace or remove those requirements.

Commit the reviewed code, tests and accurate documentation together to the owner's existing working branch, preserving newer changes. Do not enable live trading, deploy production, activate paid services or perform real-money operations under this instruction. Final report: exact branch/commit, changed files, executed tests and results, genuine video/demo evidence, security review, configuration, remaining gaps and next unresolved step. Do not call the integration complete until the authorised request-to-video-to-playback flow and applicable safety gates actually pass.

## Reference sources

- https://github.com/academa-labs/manimgx
- https://github.com/academa-labs/manimgx/blob/main/pyproject.toml
- https://manimgx.academa.ai/user-guide/rendering/

ManimGX renders explanations. It does not itself establish stronger perception, reasoning, trading edge or platform capacity. Upstream speed claims require local measurement before being repeated as HOPEFX performance.
