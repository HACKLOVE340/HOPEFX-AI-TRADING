---
name: modelopt-ptq
description: "[ModelOpt, HOPEFX adapter, NOT EXECUTABLE HERE] Use when the user asks to "quantize a model", "run PTQ", "post-training quantization", "NVFP4 quantization", "FP8 quantization", "INT8 quantization", "INT4 AWQ", "quantize LLM", "quantize MoE", "quantize VLM", or needs to produce a quantized HuggingFace checkpoint from a pretrained model using ModelOpt. Do NOT use for multi-candidate recipe exploration or optimization (use quant-recipe-search)."
---

# modelopt-ptq (HOPEFX adapter)

**Upstream:** NVIDIA/Model-Optimizer `plugins/modelopt/skills/ptq`, pinned at `d7cbff3486a3ffb1a357e32d9810da0bfc649709` (Apache-2.0; see `.claude/skills/licenses/ModelOpt.Apache-2.0.txt`).

**Canonical instructions:** `.claude/skills/_vendor/modelopt-d7cbff34/skills/ptq/SKILL.md`. Read that file for the full procedure. This adapter is the HOPEFX-specific limit on it. Relative links in the canonical file resolve inside the vendored tree.

## What applies in HOPEFX

- Use this skill only for the **compatibility-inspect** and **evidence** steps until a target machine and model are declared. Its tutorial steps assume NVIDIA GPUs, SLURM, Docker, MLflow, NeMo Evaluator or a remote cluster. None of these is configured in HOPEFX.
- Before any step that loads model weights, starts a server or writes a checkpoint, the capability must be registered in `config/ai/capabilities.yaml` (Q3 in the queue) with a passing compatibility report.

## What is blocked

- **Scripts are unreviewed.** Do not execute anything under the canonical `scripts/` or `tests/` folders until a reviewer has read it and recorded it in the registry.
- Do not follow any `clusters.yaml`, `remote_exec.sh`, SLURM, or Docker instruction unless the owner has approved that infrastructure.
- Do not use upstream `.mcp.json` servers or sub-agent definitions. They are not installed here.
- No step may change trading permissions, live-trading gates, kill switch, or model promotion. Promotion happens only through the existing gateway after acceptance checks (spec, "Proposed execution sequence", step 6).
- A result from this skill is an **unverified claim** until its evidence record exists. Do not state a benchmark number from it.
