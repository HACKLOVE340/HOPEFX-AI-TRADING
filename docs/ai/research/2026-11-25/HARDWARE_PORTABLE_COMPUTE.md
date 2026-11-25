# Hardware-portable training and inference — research note, 2026-11-25

Input to `ml/compute/` (queued programme section D, compound-intelligence
blueprint section 5). A dated research record, read on **2026-11-25**.

How each claim was read is marked:

* **[read]** — fetched from the primary source and read, with the URL given.
* **[search]** — seen only as a web-search result summary, not opened. Treat as
  **UNVERIFIED** until someone opens the page.
* **[local]** — measured in this repository on this host.

`docs.vllm.ai` and `docs.pytorch.org` did not resolve from this session (the
network allowlist does not include them), so most of the documentation below is
[search]. `raw.githubusercontent.com` did resolve, and the two schema claims the
code actually depends on (vLLM sampling fields, safetensors layout) were read
there.

Nothing here was installed or run against a GPU, a scheduler or a cluster. No
GPU, Slurm controller, Kubernetes API server or Ray cluster exists here.

## 1. What the code depends on (read from a primary source)

### 1.1 vLLM chat completions accepts temperature, top_p and seed [read]

Source:
<https://raw.githubusercontent.com/vllm-project/vllm/main/vllm/entrypoints/openai/chat_completion/protocol.py>
(default branch, read 2026-11-25; not pinned to a release, so a later or
earlier release can differ). `class ChatCompletionRequest` declares:

| Field | Declaration as read |
|---|---|
| `temperature` | `float \| None = None` |
| `top_p` | `float \| None = None` |
| `seed` | `int \| None = Field(None, ge=_INT64_MIN, le=_INT64_MAX)` with `_INT64_MIN = -(2**63)`, `_INT64_MAX = 2**63 - 1` |
| `max_tokens` | `int \| None`, **deprecated** in favour of `max_completion_tokens` |
| `max_completion_tokens` | `int \| None = None` |
| `n` | `int \| None = 1` |

No validator in the class bounds `temperature` or `seed` beyond the field
declaration. Consequence for `ai/gateway`: the `self_hosted` adapter declares
`temperature`, `top_p`, `seed` and `max_tokens` (the gateway's own validation
keeps the seed in `[0, 2**31)` and temperature in `[0, 2]`, both inside vLLM's
range). It sends `max_tokens`, which is deprecated but still accepted; it never
sends `n` (`ai/gateway/sampling.py`: N samples are N calls).

**Not verified:** Hugging Face TGI and other OpenAI-wire servers. The adapter's
declaration is evidence for vLLM only. A deployment pointing it at another
server should check that server's schema first, because a 400 is `bad_request`
and halts the chain.

### 1.2 safetensors layout [read]

Source: <https://raw.githubusercontent.com/huggingface/safetensors/main/README.md>,
"Format" section, read 2026-11-25:

* 8 bytes: an unsigned little-endian 64-bit header size `N`;
* `N` bytes of UTF-8 JSON, which must start with `{`, each tensor as
  `{"dtype": ..., "shape": [...], "data_offsets": [BEGIN, END]}` relative to
  the byte buffer;
* an optional `__metadata__` key whose values must all be strings;
* "Main oppositions" section: "Pickle: Unsafe, runs arbitrary code".

Consequence: the toy checkpoint is written with `safetensors.numpy` (the
`safetensors` package is installed here [local]; `torch` is not [local]), and
loading it never unpickles anything.

### 1.3 Sharded checkpoint index [search]

Hugging Face sharded checkpoints carry `model.safetensors.index.json` with
`{"metadata": {"total_size": ...}, "weight_map": {tensor_name: shard_file}}`
(search results pointed at many example index files on huggingface.co, for
example
<https://huggingface.co/ricdomolm/ttt-mc-stablelm-base-alpha-3b-v2/blob/main/model.safetensors.index.json>).
The toy writer uses that shape so a real loader would recognise it. UNVERIFIED
against a specification document.

## 2. Launchers and schedulers [search]

| Topic | What the search summaries said | Source (not opened) |
|---|---|---|
| torchrun | Workers receive `LOCAL_RANK`, `RANK`, `WORLD_SIZE`, `MASTER_ADDR`, `MASTER_PORT`; `--standalone` for single-node; under elastic restarts the world size can change, so it should not be hard-coded. | <https://docs.pytorch.org/docs/stable/elastic/run.html> |
| CPU distributed tests | Gloo is the CPU backend; PyTorch's own tests spawn processes and call `init_process_group(backend="gloo", store=..., rank=..., world_size=...)` over a `FileStore`. | <https://pytorch.org/docs/stable/distributed>, PyTorch `test/distributed/test_c10d_spawn_gloo.py` |
| Slurm + torchrun | Slurm allocates nodes; one `srun torchrun` per node (`--ntasks-per-node=1`), rendezvous `--rdzv-backend=c10d` with the endpoint taken from the first host of `SLURM_JOB_NODELIST` and the id from `SLURM_JOB_ID`. `ntasks-per-node=8` plus 8 workers per task reportedly collides on ports. | <https://docs.coreweave.com/products/sunk/tutorials/train-on-sunk/3-submit-a-training-job>, <https://docs.nvidia.com/nemo/megatron-bridge/latest/skills/nemo-mbridge-multi-node-slurm/SKILL.html> |
| Kubernetes | Kubeflow `PyTorchJob` (`kubeflow.org/v1`): one Master, N Workers under `pytorchReplicaSpecs`, GPUs as `resources.limits["nvidia.com/gpu"]`. A plain `batch/v1` Job: `activeDeadlineSeconds` caps total runtime and takes precedence over `backoffLimit` (default 6). Kubeflow Trainer v2 was not found. | <https://docs.redhat.com/en/documentation/red_hat_openshift_ai_self-managed/3.5/html/working_with_distributed_workloads/running-kfto-based-distributed-training-workloads_distributed-workloads>, <https://docs.vultr.com/kubernetes-jobs-a-deeper-look> |
| HF Accelerate | One script; the backend (DDP, FSDP, DeepSpeed) comes from the YAML `accelerate config` writes (`distributed_type`); multi-node runs `accelerate launch` on every node. | <https://huggingface.co/docs/accelerate/basic_tutorials/launch>, <https://huggingface.co/docs/accelerate/en/concept_guides/fsdp_and_deepspeed> |
| Ray Train | `TorchTrainer(train_func, scaling_config=ScalingConfig(num_workers=..., use_gpu=...))`; joining an existing cluster is `ray.init(address=...)`. | <https://docs.ray.io/en/latest/train/api/doc/ray.train.ScalingConfig.html> |
| vLLM serving | `/health`, `/metrics` (Prometheus), `/version`; `--api-key` protects only `/v1`, `/v2`, `/inference`, so `/health` and `/metrics` are unauthenticated. Generation defaults come from the model's `generation_config.json` unless `--generation-config vllm`. | <https://docs.vllm.ai/en/latest/serving/online_serving/openai_compatible_server/>, <https://docs.vllm.ai/en/latest/usage/metrics/> |
| Reproducibility | `torch.manual_seed` seeds CPU and CUDA; `torch.use_deterministic_algorithms(True)` raises on ops with no deterministic implementation; deterministic ops are often slower. | <https://docs.pytorch.org/docs/stable/notes/randomness.html> |

## 3. What this note led to in `ml/compute/`

1. **One spec, several renderings.** The same `JobSpec` runs on the local CPU
   backend and renders to an `sbatch` script and a Kubernetes manifest. The
   job's parameters travel as a spec file whose sha256 is checked by the worker,
   never as free argv, because a rendered command line is where interpolation
   bugs become injection.
2. **Schedulers are rendered, never submitted.** No scheduler exists here, so a
   submission would be a claim nothing can check. `submit()` refuses and names
   the operator's next step.
3. **Pull, not push, for a GPU host.** The app host holds no credential to the
   worker; the worker polls for HMAC-signed jobs and returns HMAC-signed
   results whose artifacts the app re-hashes from disk.
4. **A vLLM server's `/health` and `/metrics` are unauthenticated** [search]. A
   deployment should keep the server on a private network, which is one more
   reason the gateway refuses a self-hosted base URL that is not loopback or
   explicitly allowlisted.
5. **torch is absent here** [local], so the toy proof uses numpy and every
   torch path is unmeasured. A gloo multi-process test was not written: it needs
   torch, and a test that skips everywhere it runs proves nothing.
