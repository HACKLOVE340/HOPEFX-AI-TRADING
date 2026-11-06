---
name: modelopt-compare-results
description: "[ModelOpt, HOPEFX adapter, NOT EXECUTABLE HERE] Establish baseline-vs-candidate evaluation plans, delegate missing evaluations, compare validated results, and decide quantization feasibility. Use when the user asks to compare baseline vs quantized runs, explain an accuracy drop/regression, verify whether a quantized checkpoint is acceptable, or compare NEL/MLflow evaluation outputs. Do NOT use for generic single-model evaluation without comparison intent (use evaluation), live NEL status/debugging (use launching-evals), or generic MLflow browsing without a comparison goal (use accessing-mlflow)."
---

# modelopt-compare-results (HOPEFX adapter)

**Upstream:** NVIDIA/Model-Optimizer `plugins/modelopt/skills/compare-results`, pinned at `d7cbff3486a3ffb1a357e32d9810da0bfc649709` (Apache-2.0; see `.claude/skills/licenses/ModelOpt.Apache-2.0.txt`).

**Canonical instructions:** `.claude/skills/_vendor/modelopt-d7cbff34/skills/compare-results/SKILL.md`. Read that file for the full procedure. This adapter is the HOPEFX-specific limit on it. Relative links in the canonical file resolve inside the vendored tree.

## What applies in HOPEFX

- Use this skill only for the **compatibility-inspect** and **evidence** steps until a target machine and model are declared. Its tutorial steps assume NVIDIA GPUs, SLURM, Docker, MLflow, NeMo Evaluator or a remote cluster. None of these is configured in HOPEFX.
- Before any step that loads model weights, starts a server or writes a checkpoint, the capability must be registered in `config/ai/capabilities.yaml` (Q3 in the queue) with a passing compatibility report.

## What is blocked

- **Scripts are unreviewed.** Do not execute anything under the canonical `scripts/` or `tests/` folders until a reviewer has read it and recorded it in the registry.
- Do not follow any `clusters.yaml`, `remote_exec.sh`, SLURM, or Docker instruction unless the owner has approved that infrastructure.
- Do not use upstream `.mcp.json` servers or sub-agent definitions. They are not installed here.
- No step may change trading permissions, live-trading gates, kill switch, or model promotion. Promotion happens only through the existing gateway after acceptance checks (spec, "Proposed execution sequence", step 6).
- A result from this skill is an **unverified claim** until its evidence record exists. Do not state a benchmark number from it.
