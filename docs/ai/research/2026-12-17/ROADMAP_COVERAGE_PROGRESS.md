# Claude research roadmap — source coverage and implementation progress

**Status:** Initial source-to-repository mapping, 2026-12-17. This is not a claim of complete coverage. The full user-supplied files remain in `raw/`; their checksums and conservative working copies are listed in `ATTACHMENTS_AND_WORKING_COPIES.md`.

## Source scope

- `raw/anthropic-research-deep-dive.md`: research dossier organized by alignment, economics, engineering, frontier red team, interpretability, societal impacts and science. Its claims are source claims, not independently verified facts.
- `raw/text.txt`: multiple drafts and architectures, including the final consolidated edition, its verification ledger and the production recipe. Earlier drafts contain overlapping material and conflicting or unverified claims. The final edition is a useful starting point, not a substitute for checking the earlier material and the dossier.
- `raw/DOC2_RAW.md`: the separately supplied ecosystem audit request. Its audit results and remediation are in `DOC2_00_MASTER_REPORT_AND_CHECKLIST.md` and `DOC2_07_FINDINGS_AND_FIX_PLAN.md`.

## Initial production-recipe mapping

The rows below map the recipe in `raw/text.txt` lines 13144–13167 and selected earlier failure modes (lines 2012–2064) to existing HOPEFX work. Paths identify starting points for verification, not proof that all behavior is deployed.

| Source theme | Existing repository evidence | Remaining boundary |
| --- | --- | --- |
| Stable prefixes and prompt caching | `ai/gateway/adapters.py`, `ai/gateway/client.py`; gateway capability work and tests are documented in `ANTHROPIC_RESEARCH_GAP_MAP_2026-12-17.md` §7. | Opt-in support is not proof of production use; live enablement, provider pricing and fallback behavior require review and the existing owner decisions. |
| Thinking and tool loops | Optional thinking configuration exists in the gateway. | Multi-turn message and signed thinking-block pass-back are not implemented in the text-only gateway. Do not claim incremental thinking streaming or activate a tool loop on that assumption. |
| Context isolation and external state | `ai/context/assembler.py`, `ai/agent/loop.py`, `ai/agent/orchestrator.py`, `ai/workspace/`. | Verify each actual caller and trust boundary; a module's presence does not prove it is wired. Drop-based pruning is not model-based compaction. |
| Least-privilege tools and untrusted content | `ai/tools/bus.py`, `ai/tools/mcp_readonly.py`, `ai/guardrails/untrusted.py`; output bounds and timeout protections were added in the audit remediation. | External MCP providers, tool schemas and returned data need separate threat review; do not infer complete prompt-injection protection. |
| Independent verification and evaluation | `ai/verification/checker.py`, `ai/redteam/independence.py`, `ai/evals/gate.py`, `ai/inference/verify.py`. | Verify production integration and review capacity independently; the source's proposed read-only microVM and signed-harness protections have not been established by this mapping. |
| Sandbox and artifact isolation | `ai/sandbox/runner.py`, `core/review_surfaces.py`; iframe changes are recorded in `DOC2_00_MASTER_REPORT_AND_CHECKLIST.md` §11. | Process restrictions are not a microVM. Model-authored active content requires a separately reviewed opaque-origin boundary before enabling it. |
| Measured trading and fail-closed authority | `risk/`, `invariants/`, `execution/`, `scripts/ci/gate_d_model_accuracy.py`, `scripts/ci/gate_m_ml_edge.py`. | Gate D and Gate M remain failing in the recorded sweep. The research roadmap does not demonstrate trading edge or authorize changing safety thresholds. |
| Higher-risk classifiers and model internals | `ai/guardrails/` and its recorded verdicts are a starting point. | Adoption files, runtime loading and actual call paths must be checked separately; classifier presence is not a claim of ASL compliance. Proprietary activations, training infrastructure, and unverified mechanisms must not be represented as available. |
| Measurement honesty | `ai/evals/`, gateway audit/usage accounting, and audit evidence records. | Define and verify each metric; generated explanations, token counts and apparent usage must not be treated as proof of causal reasoning, impact or profitability. |

## Next coverage passes

1. Extract source checklists and distinct requirements with file and line references, preserving conflicts rather than silently merging them. Group overlapping items only after review.
2. For each item record **implemented and tested**, **present but not wired**, **missing**, **owner decision**, **not applicable**, or **unverified**, with code and test evidence. Verify the dossier separately from the nine-draft compendium.
3. Select a bounded, authorized implementation slice; add failure-path tests and independent verification before any production enablement. Keep unknowns and safety gates visible.

## CI observation from the same continuation

On the prior PR commit, the local custom-skill claim check reported two analyzer findings in `scripts/research/edge_plan_2026_12_14_vol_sizing/run_trial.py`: forward return construction at line 90 and the drawdown calculation at line 112. The former is described in the trial preregistration as the return *earned after* a decision, rather than a predictor; the latter still needs a careful NaN assessment. The script is unchanged relative to `origin/main`, and its hash is part of the pre-registered experiment's recorded configuration. Do not modify historical trial code, suppress findings, or re-run the trial merely to make CI green; first verify the data-flow and select a provenance-preserving remediation. Hosted shard failures have not all been diagnosed, and GitHub Actions logs were inaccessible from this environment.

The Docker smoke run `50076080604` reached the functional API smoke step, which failed; the specific assertion is unknown without logs. A separate local review found that the step printed part of a login response containing credentials and accepted the paper-gate endpoint's error fallback as success. The workflow now withholds the login body and rejects an error or non-boolean gate status; `tests/unit/test_docker_smoke_functional_contract.py` exercises those assertions. These changes are not evidence that the hosted failure is resolved, and the stack has not been run locally because a Docker daemon is unavailable.
