# The HOPEFX assistant as the local model

Owner request, 2026-12-14: when no vendor API key is set, the presence and the
assistant should answer with HOPEFX's own fine-tuned model rather than a generic one.

## What already existed (measured on `main`, 2026-12-14)

* `ai/gateway/chain.py` puts the local Ollama leg first when no hosted leg in the
  chain is credentialed ("Local as primary"), or when `llm_local_first` /
  `llm_local_only` is set.
* `ai/local_model.py` starts Ollama at app startup only when
  `LOCAL_MODEL_AUTOSTART=true` (off by default) and warms the models named in
  `LOCAL_MODEL_NAMES` (default `llama3`).
* `_local_legs` turns every text model in `LOCAL_MODEL_NAMES` into a chain leg, in
  order, so the first one answers and the next is the fallback.

## What this adds

1. `scripts/export_assistant_gguf.py` (notebook cells 13 and 14 on the Colab
   notebook): merges a finished adapter into its hash-verified base in bf16, converts
   it with llama.cpp at a pinned commit (`v1.1.1`, `1579b025…`) to one GGUF
   (`q8_0` by default, `q4_k_m` optional), and writes a `Modelfile` (Qwen3 chat
   format with thinking off, the training system prompt), `export.json` (sha256 of
   each file) and `INSTALL_ON_VPS.md` to Google Drive.
2. `ai/local_model.py`: a name starting with `hopefx-` (`LOCAL_BUILD_PREFIX`) is
   built on the machine and is **never pulled**. If it is not loaded, startup logs
   the `ollama create` step, lists it in `models_failed`, and carries on with the
   rest (for example `llama3`). Nothing new downloads.
3. `ai/chat/policy.py::gate` takes no model argument, so which model answers cannot
   change what runs; and a command a model's reply proposes (`origin="model"`)
   always asks the owner, `pause` included.
4. AI Core's "Local inference" line no longer says the local leg is "never a primary
   leg", which stopped being true on 2026-09-10. It still says capability drops
   against a hosted model.

## Steps on the VPS (the owner's switch)

1. Run the fact test on the adapter first (notebook cells 11 and 12). Lower training
   loss says it writes in the HOPEFX style, not that its answers are right.
2. Export it (notebook cells 13 and 14). Copy the Drive folder to the VPS.
3. `sha256sum` the GGUF against `export.json`, then in that folder:
   `ollama create hopefx-assistant -f Modelfile`.
4. In the VPS `.env`: `LOCAL_MODEL_NAMES=hopefx-assistant,llama3`, then restart the
   API. To go back, set `LOCAL_MODEL_NAMES=llama3`.

The default stays `llama3`. Nothing in the repository switches to the adapter.

## Second route: a private Hugging Face model repo (owner's choice, 2026-12-18)

Instead of copying the Drive folder by hand, the export can go to the owner's own
**private** Hugging Face model repo, `<your-username>/hopefx-assistant` (the name the
owner chose on 2026-12-19; the username part is his and is not recorded in this
repository), and the VPS pulls it from there. Owner rule 63.7 and
directive 71 govern every step: nothing leaves without the owner's approval for that
run, and trading data, user data, credentials, Dukascopy and CANDOR never go to
Hugging Face. So the route takes only a model trained on boundary-clean data, and it
is off by default at every step.

1. **Boundary-clean data.** `scripts/build_assistant_sft_data.py --boundary-clean`
   (notebook `BOUNDARY_CLEAN = True`, passed through
   `scripts/colab_finetune_assistant.py --boundary-clean`, which also implies
   `--no-hf`) leaves out the `trades` source, the Hugging Face rows (two candidate sets
   are finance data) and the folders `scripts/research`, `docs/research`, `artifacts`,
   `examples/results` and `data`, and any path with `research`, `evidence`, `results`,
   `backtests`, `trades` or `market_data` in it, or a data-file suffix. Every remaining
   example is audited (`boundary_findings`): an instrument next to a price (including
   a futures code such as `GC JUN26`), a trading performance figure (Sharpe, drawdown,
   P&L, accuracy and the like next to a number), user data (emails, long digit runs,
   account numbers), credentials, and any mention of Dukascopy or CANDOR. A match is
   dropped and counted. The written files are then rescanned; only a clean rescan gives
   `boundary.boundary_clean: true` in `data_manifest.json`, with the sources used, the
   sha256 of every source file, a hash over that list, the data files' sha256 and an
   attestation hash. A standard build says `boundary_clean: false`. On the tree at
   78cd5e85 the build kept 10,318 examples (code, docs, routing, policy, tool calls)
   and dropped 1,116 by path and 821 by the audit.
2. **Training** re-verifies the data (`verify_boundary_manifest`: attestation hash,
   each file's sha256, a fresh rescan) before it trains, and refuses otherwise.
   `export_assistant_gguf.py` records which data trained the model in `export.json`
   (`training_data`).
3. **Upload** (`scripts/publish_assistant_hf.py`, notebook cells 15 and 16,
   `RUN_PUBLISH = False` by default). It refuses unless: the export folder is whole
   (GGUF header and sha256, Modelfile `FROM`); the run's data manifest is the one
   recorded at export, built boundary-clean and re-verified, and the run's
   `train.jsonl` and `summary.json` match it; with `--execute`, the approval reads
   exactly `APPROVE UPLOAD <repo> <first 12 hex of the GGUF sha256> <UTC date>`
   (the dry run prints it; one statement, one file, one day, one upload); the write
   token `HOPEFX_HF_ASSISTANT_WRITE_TOKEN` is in the environment or Colab secrets
   (read by the script, never printed, redacted from errors); and the repo already
   exists and is **private** (checked before and after; the script never creates a
   repo or changes visibility). One commit adds the GGUF, the `Modelfile` and
   `hopefx_release.json`; no training data and no adapter. It prints the server pin.
4. **Server pull** (`python scripts/fetch_assistant_gguf.py --private-hf`). The pin
   comes from the VPS `.env`, never from the repository: `HOPEFX_ASSISTANT_HF_REPO`,
   `HOPEFX_ASSISTANT_HF_REVISION` (40-hex commit, never `main`),
   `HOPEFX_ASSISTANT_GGUF_FILE`, `HOPEFX_ASSISTANT_GGUF_SHA256`,
   `HOPEFX_ASSISTANT_GGUF_SIZE`, `HOPEFX_ASSISTANT_MODELFILE_SHA256`; the read token
   `HOPEFX_ASSISTANT_HF_TOKEN` is a server secret. Both files go through
   `ai.hf_models.pins.fetch`: written to a `.part` file, cut off past the pinned size,
   sha256-checked and deleted on any mismatch or error; a Modelfile that does not read
   the pinned GGUF, or a GGUF without its magic header, is deleted. The token goes
   only to `huggingface.co`, as an unredirected header, so the storage host a
   download redirects to never sees it. Then `ollama create hopefx-assistant`, and
   `LOCAL_MODEL_NAMES=hopefx-assistant,llama3` as above.

Owner steps, in order (none of them can be done from this repository):

1. On huggingface.co, **New model**, name `hopefx-assistant`, visibility **Private**.
   The scripts never create a repo or change its visibility.
2. A **fine-grained write token** limited to that one repo
   (Settings, Access Tokens, fine-grained, repository permissions on
   `<your-username>/hopefx-assistant` only). Save it in Colab secrets under the name
   `HOPEFX_HF_ASSISTANT_WRITE_TOKEN` (the name `scripts/publish_assistant_hf.py`
   reads) and grant the notebook access. In the notebook set `HF_USERNAME` (cell 15);
   `HF_REPO_NAME` already reads `hopefx-assistant`, and the cell refuses while
   `HF_USERNAME` is empty. The script also refuses a bare `--repo-id hopefx-assistant`
   and asks for `OWNER/hopefx-assistant`; it never guesses an owner. **This write token
   needs the owner's own approval:** directive 71 approved a token for the backup
   bucket only, not this one.
3. A **fine-grained read-only token** for the same repo, for the VPS. In the VPS `.env`:
   `HOPEFX_ASSISTANT_HF_TOKEN=<that token>`,
   `HOPEFX_ASSISTANT_HF_REPO=<your-username>/hopefx-assistant`, and the pin values the
   upload step prints (`HOPEFX_ASSISTANT_HF_REVISION`, `HOPEFX_ASSISTANT_GGUF_FILE`,
   `HOPEFX_ASSISTANT_GGUF_SHA256`, `HOPEFX_ASSISTANT_GGUF_SIZE`,
   `HOPEFX_ASSISTANT_MODELFILE_SHA256`). Then
   `python scripts/fetch_assistant_gguf.py --private-hf`.

Each upload still needs its own typed approval statement (step 3 above).
Whether any Hugging Face instruction set may join boundary-clean data is also his call;
until then none does. None of it has run on Colab, a GPU or the Hub: the upload and the
pull are tested with a fake Hub API and a fake HTTP layer only.

## Limits

* Size S (Qwen3-4B) is the size that fits the VPS's `1B-4B` tier; `q8_0` is about
  4.3 GB on disk, `q4_k_m` about 2.5 GB. Larger sizes need a larger tier.
* `GET /api/chat/status` lists each local candidate and which one answered.
* A local model can never approve an action: approvals are durable records issued
  in the app (`ai/chat/policy.py`, ADR 0059 directive 15). The assistant's chat tools
  are read-only (`ai/assistant/agentic.py`).
* The export path ran only in tests with fakes here: no GPU, Drive or Ollama was used.

Tests: `pytest --noconftest tests/unit/test_assistant_local_model.py
tests/unit/test_assistant_boundary_clean_data.py tests/unit/test_publish_assistant_hf.py
tests/unit/test_assistant_gguf_private_fetch.py`.
