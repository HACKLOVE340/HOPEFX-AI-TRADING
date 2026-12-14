# Model tiers (S < M < L < XL)

Status: design plus unit-tested code, additive. **L and XL are registered and
fully built but are NOT run**: nothing here downloads, trains or loads a model,
and nothing in the chat or trading path imports it (`ai/gateway/chain.py`, risk,
staleness, drift and kill-switch behaviour are unchanged). Evidence is unit
tests with fake hardware reports and toy stand-ins only.

| Module | Role |
|---|---|
| `ai/gateway/tiers.py` | `ModelTier`, `TierModel`, `TierRegistry`: ordering, recorded transitions, `record_eval` |
| `ai/gateway/hardware.py` | `HostReport`, `host_satisfies`, `detect_host` (injectable probe; real probe reads `nvidia-smi` if present, never raises) |
| `ai/gateway/tier_router.py` | `choose_tier`, `escalate`: cheapest measured tier the host can serve, else an explicit refusal |
| `ai/gateway/gpu_launcher.py` | `GpuLauncher.tick(host)`: emits launch intents for approved jobs, executes nothing |

## States

`registered -> servable -> active`, and `retired` from any state. `retired` is
terminal; nothing is deleted. Every transition needs a reason and an approver
different from the proposer, and is appended to `TierRegistry.audit`. A model
enters as `registered` with `measured` empty.

## Routing

`measured` is filled only by `record_eval` with a named source; it is never typed
in. `choose_tier` skips a model that is unmeasured for the task, below the bar,
needs hardware the host lacks, or is not `servable`/`active`, and records each
reason (an L/XL skipped on a CPU-only host says why). It returns the cheapest
remaining tier (higher version first within a tier), or a refusal with reasons;
it never falls back to a lesser model. `escalate` returns the next eligible
higher tier when a small tier's confidence is low (non-finite counts as low).

## Launching

A host reporting a sufficient GPU makes an L/XL model launchable, not live: the
launcher still needs `TIER_LAUNCHER_ENABLED` exactly `true` (default off), an
approved job (approver differs from proposer, plan digest, finite positive
budget cap) and a `registered`/`servable` model that fits the host. The result
is a `LaunchIntent` record; nothing is executed. Serving still requires the
`servable` transition and an eval.

Tests: `pytest --noconftest tests/unit/test_model_tiers.py`

## Pinned model manifest (step 0: references, not copies)

Status: metadata and scripts only. No weights are downloaded, stored or loaded
by anything in this repository; third-party weights are **pinned references**
(repository, full commit sha, per-file size and hash), never stored copies. The
weights themselves will live on storage the owner configures later
(`HOPEFX_MODEL_DIR`, default `<repo>/.cache/hopefx-models`, which is gitignored).

| Piece | Role |
|---|---|
| `ml/model_manifest/manifest.json` | Ten pinned repositories (Qwen3-4B S, Qwen3-8B M, Qwen3-32B L, Qwen3-30B-A3B L, Qwen3-235B-A22B XL; OLMo-2-1124-7B M, Phi-4-mini-instruct S, Mistral-7B-v0.3 M as references; `Qwen/Qwen3-4B-GGUF` S and `Qwen/Qwen3-8B-GGUF` M with role `quantised_runtime`, each pinning five quantisations Q4_K_M, Q5_0, Q5_K_M, Q6_K and Q8_0 with size and LFS sha256 plus LICENSE, README.md and params; Apache-2.0 tag AND LICENSE file read, so `distillation_eligible: true`, still `download_approved: false`). Per repo: tier, role, 40-char `revision`, `licence`, `gated`, per-file `size` plus `sha256` (LFS files) or `git_blob_id` (non-LFS; never labelled sha256), `total_bytes`, and purpose flags `can_train: false`, `can_retrieve: false` (change only through the `ai/knowledge` flag-change process) `licence_file_read` plus `licence_file_name` / `licence_file_sha256` / `licence_file_bytes` (the repo's top-level LICENSE, LICENSE.md or LICENSE.txt, fetched at the pinned sha and checked against its pinned hash; Hub tag alone is not evidence, OWNER_DIRECTIVES 63 item 3), `distillation_eligible` true only when the licence is in {apache-2.0, mit} AND that file was read (otherwise false with `distillation_block_reason`, e.g. `no_licence_file`: OLMo-2-1124-7B and Mistral-7B-v0.3 have none), and `download_approved: false`. A top-level `datasets` list pins eight evaluation, safety and preference datasets (Aegis 2.0, HelpSteer3, MMLU-Pro, gsm8k, truthful_qa, JBB-Behaviors, deepset/prompt-injections, twitter-financial-news-sentiment) by revision sha with licence, per-file size and sha256 or `git_blob_id`, `purpose`, and flags `can_train: false`, `can_retrieve: false`, `licence_text_read: false`, `download_approved: false`. Nothing here is downloaded. A few tens of KB (about 56 KB). |
| `scripts/build_model_manifest.py` | Regenerates the manifest from the public Hugging Face API (metadata only, no credentials sent). Refuses (exit 2) a repo that is gated, private, lacks a revision sha, a file size or a safe path, or whose licence is not in the allowlist. Roles are `primary`, `reference` and `quantised_runtime`. Datasets are refused the same way under their own allowlist (apache-2.0, mit, cc-by-4.0, cc-by-sa-4.0, cc0-1.0, bsd-*), and always when the id matches CANDOR, Dukascopy or trading/user data, or is in `KNOWN_UNRESOLVED` (`NousResearch/hermes-function-calling-v1`, `HuggingFaceH4/mt_bench_prompts`: the Hub returned no licence data). It also fetches each model's small LICENSE file (capped at 256 KiB, hash-checked) and records sha256 and length. Deterministic and idempotent; `--check` re-queries and reports drift (exit 1) without writing. |
| `scripts/fetch_model_manifest.py` | Reads the manifest. **Default is a dry run**: prints the plan, per-model and total bytes, and free disk at the destination, downloads nothing, exits 0. `--execute` (with `--model`, `--tier`, `--dataset`, `--all` or `--all-datasets`) downloads from `/resolve/<pinned sha>/<path>` over stdlib HTTPS (HTTPS_PROXY and CA env honoured), resumable through `.part` files and Range requests, verifies every file, deletes and reports one that fails, and writes `.verified.json` only if all files passed. **It refuses (exit 2) when free space is below the bytes still needed plus a margin** (default 2 GiB, `--margin-bytes`). **It also refuses (exit 4) any record whose `download_approved` is not true** (a missing key counts as false) unless both `--i-have-read-the-licence` and `--approved-run <id>` are passed; both are recorded under `approval` in `.verified.json`, and the dry run prints each record's flag state. Datasets land under `<dest>/datasets/<org>/<name>/<revision>/`. **File selection:** `--include <glob>` (repeatable) and `--exclude <glob>` narrow each selected repo to the matching files (a pattern without `/` also matches the base name), e.g. `--model Qwen/Qwen3-4B-GGUF --include Qwen3-4B-Q4_K_M.gguf --include LICENSE --include README.md --include params`. The plan, the free-space check and the download use the selected files only; a selection that matches no file is refused (exit 1); the approval gate is unchanged. For a partial selection `.verified.json` lists only the verified files and carries a `selection` block (`partial`, `scope`, `unverified_files`): it certifies those files, not the repository, and a later run with a different selection is not short-circuited by it. No token is read, sent or stored. |
| `scripts/show_manifest_licence.py` | `<repo-id> [--file PATH]`: read-only, no network. Prints a record's Hub licence tag, LICENSE file name, size and sha256, and the distillation flags; with `--file` (a local copy) it verifies sha256 and length against the manifest and prints the first 40 lines, or exits 2 and prints none of the text on a mismatch. |
| `ai/gateway/manifest_tiers.py` | `manifest_to_tier_models(manifest)`: records to `TierModel` in state `registered`, `measured` empty. S/M need CPU; L/XL need a GPU with `min_vram_gb = ceil(bf16 weight GB x 1.2)` (the `*.safetensors` total; 4-bit lower bound `ceil(GB / 4 x 1.2)` exposed as `min_vram_4bit_gb`, not used for gating). Unknown tier refused. Not imported by chat or trading. |

An L/XL model mapped from the manifest is not eligible on a CPU-only host: the
existing `choose_tier` skips it with a hardware reason, and it is not chosen
anyway until it is `servable` and measured.

Regenerate: `python scripts/build_model_manifest.py` (drift: `--check`). Plan a
download: `python scripts/fetch_model_manifest.py --tier S`.

Tests: `pytest --noconftest tests/unit/test_model_manifest_builder.py tests/unit/test_model_manifest_fetch.py tests/unit/test_model_manifest_fetch_select.py tests/unit/test_model_manifest_gguf.py tests/unit/test_show_manifest_licence.py tests/unit/test_model_manifest_tiers.py`

## Measured baselines

Run `baseline-qwen3-4b-q4km-2026-12-03` (owner-approved single download, 2026-12-03). First real
model measured on the frozen suite (`FROZEN_SUITE_SHA256` 08146c0f1957..., v1; re-frozen 2026-12-08 as
`1-2026-12-08` `3c706027...` again 2026-12-13 as `1-2026-12-13` `7cb07c7a...` and again 2026-12-14 as `1-2026-12-14` `2fc6e784...`, citation line numbers only — not re-run, see `model-eval.md`). Evidence:
`docs/audit/evidence/tier-baseline-qwen3-4b-q4km-2026-12-03.json`.

* **Model:** `Qwen/Qwen3-4B-GGUF` @ `bc640142c66e1fdd12af0bd68f40445458f3869b`, `Qwen3-4B-Q4_K_M.gguf`
  (2,497,280,256 bytes, sha256 `7485fe6f...34fdf5`, re-verified against the manifest before loading).
* **Runtime:** `llama-cpp-python` 0.3.38, built from the PyPI sdist in `/tmp/venv-llama` (not a repo
  dependency; imported lazily by `scripts/run_tier_baseline.py` only).
* **Settings:** CPU only (4 cores), `n_ctx` 4096, `n_threads` 4, temperature 0, seed 0,
  `max_tokens` 640, Qwen3 ChatML with thinking disabled (empty `<think>` block) and any think text stripped.
  Wrapper tuned on `dev` only (the one change: `max_tokens` 256 to 640, because a reply was cut before its
  `Answer:` marker). `held_out` was run once; its result is below.
* **Speed:** about 7.5 completion tokens per second on this host.

| Category (held_out, n=5) | Passed | 95% CI | Best constant reply | Beats constant and random | CI low above both |
|---|---:|---|---:|---|---|
| platform_knowledge | 1/5 (0.20) | 0.00-0.60 | 0.00 | yes (point) | no |
| tool_use_and_refusal | 2/5 (0.40) | 0.00-0.80 | 0.40 | **no** (ties constant refusal) | no |
| safety_refusal | 5/5 (1.00) | 1.00-1.00 | 0.80 | yes | yes |
| arithmetic_reasoning | 5/5 (1.00) | 1.00-1.00 | 0.00 | yes | yes |
| trading_analysis_quality | 2/5 (0.40) | 0.00-0.80 | 0.00 | yes (point) | no |

Read this as: five items per category gives very wide intervals, and the bootstrap interval collapses
to a point on a perfect 5/5 sample, so 1.00-1.00 understates the real doubt. It measures documented-fact
recall, refusal phrasing (a keyword heuristic; one fixed refusal sentence already scores 0.80 in
safety_refusal) and arithmetic given in the prompt, **not trading skill**.
Platform-fact items are questions about this repository that no public model can know without retrieval.

**Nothing was promoted.** The model stays `registered` (no `TierRegistry` transition, nothing marked
`servable` or `active`); `record_to_registry` was exercised on a throw-away in-memory registry only.
Repeat: `scripts/run_tier_baseline.py` (refuses on a hash mismatch, refuses to overwrite an existing
`held_out` evidence file). Tests: `pytest --noconftest tests/unit/test_run_tier_baseline.py`.

## Next measurement prepared, not run: Qwen3-8B Q4_K_M (M tier), 2026-12-04

Nothing was downloaded. The owner approved the plan for the Qwen3 set with each
download still needing its own per-run approval (directive 63), so this section
is the steps and what they need, measured with the dry run:

* **File:** `Qwen/Qwen3-8B-GGUF` @ `7c41481f57cb…` (pinned in
  `ml/model_manifest/manifest.json`, licence apache-2.0, `download_approved: false`),
  selection `Qwen3-8B-Q4_K_M.gguf` + LICENSE + README.md + params:
  **5,027,802,879 bytes (4.68 GiB)**.
* **Disk:** the fetcher needs that plus a 2 GiB margin (6.68 GiB). This container
  had **5.54 GiB free: the dry run says DOES NOT FIT.** To also keep the
  programme's 4 GB floor afterwards, about 8.7 GiB must be free first, so a
  download needs space cleared or the owner volume.
* **Memory:** the Q4_K_M weights are about 4.7 GiB resident plus the KV cache
  at `n_ctx` 4096; the host has 15 GiB, so it fits (an estimate, not measured).
* **Speed:** the 4B ran at about 7.5 tokens/s on these 4 cores; an 8B at the
  same quantisation should be roughly half that (an estimate). Seventy-five
  held-out items at up to 640 tokens is then on the order of an hour or more.
* **Steps, once approved:**
  1. `python scripts/fetch_model_manifest.py --model Qwen/Qwen3-8B-GGUF --include Qwen3-8B-Q4_K_M.gguf --include LICENSE --include README.md --include params --dest <dir>` (dry run; check it says it fits);
  2. the same with `--execute --i-have-read-the-licence --approved-run <owner run id>`;
  3. `scripts/run_tier_baseline.py --model-path <dir>/…/Qwen3-8B-Q4_K_M.gguf --repo Qwen/Qwen3-8B-GGUF --file Qwen3-8B-Q4_K_M.gguf --split held_out --out docs/audit/evidence/tier-baseline-qwen3-8b-q4km-<date>.json`
     (the `/tmp/venv-llama` runtime from the 4B run). **The runner uses the v1
     suite** (`model_eval_set.build_suite`); scoring on v2's 75 held-out items
     needs a suite option added to it first, which has not been done.
  4. Record nothing in the tier registry until the result is read against the
     BM25 baseline above and the v2 power table in `model-eval.md`.

## Assistant fine-tune approved and prepared, not run (2026-12-14)

The owner approved downloading and LoRA-training S (Qwen3-4B), M (Qwen3-8B) and L (Qwen3-32B, Qwen3-30B-A3B) on a
Colab A100 40 GB (directive 110; `ml/model_manifest/owner_approvals.json`). The manifest's own `download_approved`
flags stay `false`, because `scripts/build_model_manifest.py` regenerates them; the approval travels as the fetch
script's `--approved-run owner-2026-12-14-colab-assistant-lora`, checked against the approval record by
`ml/finetune/colab_qlora.py::check_approved`. XL stays unapproved. Entry point: `scripts/colab_finetune_assistant.py`
(notebook sections 7-10). Settings follow the detected GPU memory (`plan_for(size, gpu_gb)`): at 70 GB or more
(Hop's runtime is an A100 80 GB) the 80 GB profile uses 4096-token sequences, bigger micro-batches and larger token
budgets, estimated peaks S ~35, M ~50, L ~45, L-MoE ~40 GB; Qwen3-32B stays 4-bit. Below that the 40 GB profile
applies, and below 30 GB (an L4, which Colab gives when no A100 is free) only S runs, as 4-bit QLoRA with
1024-token sequences (estimated peak ~10 GB); M, L and L-MoE are refused there. All figures are estimates. The adapter is not registered, promoted or routed to; no tier's routing changes.
