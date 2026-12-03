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
| `ml/model_manifest/manifest.json` | Eight pinned repositories (Qwen3-4B S, Qwen3-8B M, Qwen3-32B L, Qwen3-30B-A3B L, Qwen3-235B-A22B XL; OLMo-2-1124-7B M, Phi-4-mini-instruct S, Mistral-7B-v0.3 M as references). Per repo: tier, role, 40-char `revision`, `licence`, `gated`, per-file `size` plus `sha256` (LFS files) or `git_blob_id` (non-LFS; never labelled sha256), `total_bytes`, and purpose flags `can_train: false`, `can_retrieve: false` (change only through the `ai/knowledge` flag-change process) and `distillation_eligible` derived only from licence in {apache-2.0, mit}. A few tens of KB. |
| `scripts/build_model_manifest.py` | Regenerates the manifest from the public Hugging Face API (metadata only, no credentials sent). Refuses (exit 2) a repo that is gated, private, lacks a revision sha, a file size or a safe path, or whose licence is not in the allowlist. Deterministic and idempotent; `--check` re-queries and reports drift (exit 1) without writing. |
| `scripts/fetch_model_manifest.py` | Reads the manifest. **Default is a dry run**: prints the plan, per-model and total bytes, and free disk at the destination, downloads nothing, exits 0. `--execute` (with `--model`, `--tier` or `--all`) downloads from `/resolve/<pinned sha>/<path>` over stdlib HTTPS (HTTPS_PROXY and CA env honoured), resumable through `.part` files and Range requests, verifies every file, deletes and reports one that fails, and writes `.verified.json` only if all files passed. **It refuses (exit 2) when free space is below the bytes still needed plus a margin** (default 2 GiB, `--margin-bytes`). No token is read, sent or stored. |
| `ai/gateway/manifest_tiers.py` | `manifest_to_tier_models(manifest)`: records to `TierModel` in state `registered`, `measured` empty. S/M need CPU; L/XL need a GPU with `min_vram_gb = ceil(bf16 weight GB x 1.2)` (the `*.safetensors` total; 4-bit lower bound `ceil(GB / 4 x 1.2)` exposed as `min_vram_4bit_gb`, not used for gating). Unknown tier refused. Not imported by chat or trading. |

An L/XL model mapped from the manifest is not eligible on a CPU-only host: the
existing `choose_tier` skips it with a hardware reason, and it is not chosen
anyway until it is `servable` and measured.

Regenerate: `python scripts/build_model_manifest.py` (drift: `--check`). Plan a
download: `python scripts/fetch_model_manifest.py --tier S`.

Tests: `pytest --noconftest tests/unit/test_model_manifest_builder.py tests/unit/test_model_manifest_fetch.py tests/unit/test_model_manifest_tiers.py`
