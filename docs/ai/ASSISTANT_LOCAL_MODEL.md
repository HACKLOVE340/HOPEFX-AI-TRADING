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
4. Pick it. Either in the app (added 2026-12-16): Platform Configuration -> LLM ->
   Local inference -> **Presence model**, choose "HOPEFX assistant", Save. No restart;
   Llama 3 stays behind it as the fallback while `LOCAL_MODEL_NAMES` still lists it.
   Or in the VPS `.env`: `LOCAL_MODEL_NAMES=hopefx-assistant,llama3`, then restart the
   API. To go back, choose "Llama 3" in the app or set `LOCAL_MODEL_NAMES=llama3`.

## The in-app switch (2026-12-16)

* The value is `llm_local_model` (superadmin + 2FA, saved with the platform config).
  A value that is not an Ollama model name is refused 422 before anything is saved;
  each change is written to the superadmin audit chain as `local_model_changed` with
  the old and new name.
* `GET /api/superadmin/platform/local-models` (superadmin + 2FA, read-only) asks the
  Ollama server for its model list and reports the local legs in order, which are
  installed, which one answers first now, and a warning when the chosen model is
  missing (it is then tried, fails with a 404 and the next leg answers).
* Choosing a model does not install it; step 3 still runs on the VPS.
* Known quirk, unchanged: the saved default `llama3` cannot be told apart from an
  untouched default, so if `LOCAL_MODEL_NAMES` on the VPS starts with another model,
  that model leads even when "Llama 3" is picked. The report shows the real order.
* Logic: `ai/gateway/local_model_choice.py`. UI: `frontend/src/pages/settings/LocalModelPicker.tsx`.
  Tests: `pytest --noconftest tests/unit/test_presence_local_model_switch.py` and
  `npx vitest run src/test/presence_local_model_picker.test.tsx`.

The default stays `llama3`. Nothing in the repository switches to the adapter.

## Limits

* Size S (Qwen3-4B) is the size that fits the VPS's `1B-4B` tier; `q8_0` is about
  4.3 GB on disk, `q4_k_m` about 2.5 GB. Larger sizes need a larger tier.
* `GET /api/chat/status` lists each local candidate and which one answered.
* A local model can never approve an action: approvals are durable records issued
  in the app (`ai/chat/policy.py`, ADR 0059 directive 15). The assistant's chat tools
  are read-only (`ai/assistant/agentic.py`).
* The export path ran only in tests with fakes here: no GPU, Drive or Ollama was used.

Tests: `pytest --noconftest tests/unit/test_assistant_local_model.py`.

## Installing from the app (2026-12-16)

Owner request: no `ollama create` on the VPS. Next to the picker, **Install** creates
the model through Ollama's HTTP API (`ai/local_model_install.py`, superadmin + 2FA,
`POST`/`GET /api/superadmin/platform/local-models/install`, audited as
`local_model_install_started` / `_finished`):

* `hopefx-assistant`: reads the export folder (`HOPEFX_ASSISTANT_EXPORT_DIR`, default
  `/app/state/models/hopefx-assistant`), checks the GGUF and `Modelfile` against the
  sha256 in `export.json`, uploads the GGUF as a blob, then `POST /api/create`. Needs
  Ollama 0.5.5 or later.
* `llama3`: `POST /api/pull`.

Any other name is refused; one install runs at a time; installing never switches the
model. **Still needed:** the export folder (about 4.3 GB at `q8_0`) has to be on the
API server's disk; this does not download it from Drive. Tests use a fake Ollama only:
`pytest --noconftest tests/unit/test_local_model_install_in_app.py`.
