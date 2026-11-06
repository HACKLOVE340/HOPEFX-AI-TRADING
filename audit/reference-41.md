# R-41 audit — Coqui TTS

## Required structured fields

| Field | Value |
|---|---|
| `id` | `R-41` |
| `title` | `Coqui TTS` |
| `disposition` | `partial` |
| `evidence_level` | `static` |
| `report_path` | `/home/ubuntu/HOPEFX-AI-TRADING/audit/reference-41.md` |

## Scope and catalog evidence

The supplied catalog identifies R-41 as **“Coqui TTS”** and names the expected local research record `docs/ai/research/2026-10-17/items/26-coqui-tts.md` (`/home/ubuntu/upload/Pasted_content_07.txt:887-890`). The catalog records one upstream source URL, `https://github.com/coqui-ai/TTS` (`Pasted_content_07.txt:890`). No upstream source was fetched or executed in this local-only audit; the URL is recorded here only as catalog metadata.

The completion directions require the evidence chain `reference → capability → route/adapter → authorization → live provider → observable evidence → canary test → UI truth state`, and prohibit treating a configured provider, source file, mock, visual surface, or skipped test as runtime proof (`/home/ubuntu/upload/Pasted_content_08.txt:7-17,29-57,93-117`). The live register also warns that native voice/STT/TTS and browser speech are not named upstream runtime integrations, and that provider configuration is not provider readiness (`audit/AI_PLATFORM_DISCOVERY_AND_GAP_REGISTER.md:55-74`).

The indexed local record is absent from the checkout. A direct check for `docs/ai/research/2026-10-17/items/26-coqui-tts.md` returned `absent`; no Coqui-named research file was found under `docs`. Therefore the report cannot recover the reference’s source-specific license interpretation, pinned model/runtime assumptions, or acceptance criteria from local evidence.

## Disposition

**Partial, static evidence.** The repository has a concrete, bounded voice capability adjacent to Coqui: browser-native speech synthesis and an authenticated cloud TTS route selecting OpenAI or ElevenLabs. That is useful TTS implementation evidence, but it is not Coqui TTS integration. No Coqui package, import, model/checkpoint, executable, adapter branch, configuration key, route, or Coqui-specific test was found. `implemented` would incorrectly equate generic/browser/cloud speech with Coqui. `reference-only` would understate the adjacent product TTS implementation. `partial` is the narrowest official disposition allowed by the completion directions.

The evidence level is **static**. The report is based on repository files, route registration, dependency manifests, configuration references, and test definitions. No Coqui runtime, model inference, external provider, production service, account, or live canary was exercised.

## What exists — static source evidence

- `api/voice.py:7-30,47` defines an optional cloud voice API with `GET /api/voice/status`, `POST /api/voice/tts`, and `POST /api/voice/stt`. The module explicitly names ElevenLabs and OpenAI for TTS and OpenAI Whisper for STT; it does not name Coqui or expose a local Coqui engine.
- `api/voice.py:64-95` defines a bounded TTS request and selects the provider from `ELEVENLABS_API_KEY` or `OPENAI_API_KEY`. This is environment-key inspection and provider selection logic, not proof that either provider is reachable, and it contains no `COQUI_*` configuration or model selection.
- `api/voice.py:98-154` implements an authenticated/quota-gated request/response TTS path. Text is limited to 2,000 characters; the route returns `503` when no cloud provider is configured, maps outbound HTTP failures/provider non-200 responses to `502`, and returns the response as `audio/mpeg` on success. The route has no Coqui branch, local inference call, model-loading lifecycle, or Coqui-specific output contract.
- `api/voice.py:15-17,25-30` establishes an adjacent safety boundary: voice is an I/O convenience layer that moves no money and places no orders, and provider keys are required behind authenticated routes. This does not provide Coqui authorization or runtime evidence.
- `core/router_registry.py:311-317,373-387` conditionally imports and registers the generic voice router under `Voice (cloud TTS/STT)`. Registration proves only that the generic voice router can be mounted in source; it does not prove Coqui route exposure or provider readiness.
- `frontend/src/hooks/useVoice.ts:1-8,20-33,58-69` prefers browser-native Web Speech APIs and probes the generic cloud TTS status for fallback behavior. It does not identify Coqui, load a Coqui model, or call a Coqui-specific route.
- `frontend/src/hooks/useApi.ts:1859-1875` exposes `voiceApi.status`, `voiceApi.tts`, and `voiceApi.stt` for the generic `/voice/*` API. The TTS method expects an `audio/mpeg` blob and has no Coqui provider/model parameter or truth-state label.
- `ai/departments/voice_interface.py:4-23,35-79` reports provider configuration as booleans and a read-only turn policy. It deliberately does not synthesize autonomously or expose credentials. Its provider keys are imported from `api.voice` and are therefore OpenAI/ElevenLabs, not Coqui.
- `tests/unit/test_voice_api.py:5-16,38-147` defines focused tests for generic voice behavior: provider status, no-provider `503`, mocked TTS audio success/error, validation, mocked STT success, and upload limits. The test file explicitly says there are no real network calls because `httpx.AsyncClient.post` is patched. No test imports Coqui, loads a Coqui model, verifies a Coqui checkpoint, or validates Coqui audio output.
- `requirements.txt:93,112,116-125` declares generic `openai`, `httpx`, and general machine-learning dependencies. No `TTS`, `coqui-tts`, Coqui repository revision, model package, audio runtime, or Coqui-specific dependency is declared. Generic ML dependencies cannot be treated as Coqui integration.
- The repository-wide source search found no `coqui`, `coqui-tts`, `xtts`, `tacotron`, or `vits` implementation/configuration reference outside the supplied audit context. No Coqui model/checkpoint or Coqui-specific audio asset was found.
- `tutorials/generator.py:266-293` contains a separate tutorial-render dependency check for `pyttsx3`, `gTTS`, or `TUTORIAL_TTS_API_KEY`. This is a media/tutorial rendering hint, not a Coqui adapter, product voice route, Coqui model, or evidence of Coqui capability. The generated tutorial registry repeats the same generic “TTS engine” wording and does not identify Coqui.
- The current audit matrix lists R-41 as not audited/unverified (`audit/REFERENCE_EVIDENCE_MATRIX.md:62`), and no existing R-41 report or live-register claim was found before this report was written.

## Missing or required

- The indexed local research record `docs/ai/research/2026-10-17/items/26-coqui-tts.md` is missing. The checkout therefore lacks the reference-specific comparison, rights/license treatment, model/runtime assumptions, and acceptance criteria intended by the catalog.
- No Coqui implementation exists: there is no pinned Coqui dependency or upstream revision, Python import/API wrapper, local service or process, model/checkpoint acquisition path, voice/model catalog, synthesis adapter, audio artifact contract, readiness probe, or Coqui-specific provider status.
- No Coqui configuration or deployment contract exists. There is no Coqui model identifier, model directory, cache policy, CPU/GPU resource limit, storage requirement, runtime timeout, queue/cancellation behavior, or explicit unavailable state for a missing local model.
- No Coqui route or frontend truth state exists. The generic `/api/voice/*` routes report and use OpenAI/ElevenLabs or browser-native speech; they cannot be relabeled as Coqui without a provider-specific adapter and observable source/model metadata.
- No Coqui-specific authorization, tenant/account scope, quota policy, correlation/audit envelope, retention/deletion rule, or audio provenance state is evidenced. The generic authenticated/quota-gated cloud voice boundaries are not sufficient proof for a future local Coqui runtime.
- Existing tests do not establish Coqui compatibility, model loading, synthesis correctness, latency, concurrency/resource behavior, cancellation, output format, model licensing, or failure recovery. Their mocked provider responses are not runtime evidence.
- No executable runtime evidence exists for R-41. No Coqui model was loaded, no local synthesis was performed, no audio artifact was generated by Coqui, no browser canary connected to a Coqui route, and no provider/model health observation was recorded.
- No application source, dependency manifest, credential, or live register was changed by this audit. The worktree had pre-existing modified and untracked audit files; those were left untouched.

## Runtime evidence boundary

**Runtime evidence obtained: none for R-41.** The repository contains source-level route and test definitions only. Environment-key checks in `api/voice.py` would report configuration if the application were run, but they do not demonstrate reachability or generated audio. The unit tests use dependency overrides and patched HTTP calls; they do not contact OpenAI/ElevenLabs, load Coqui, or exercise a real browser/OS speech engine. No dependency was installed, no model was downloaded, no external source was fetched, and no provider, production service, external account, broker, or trade was contacted.

## Bounded next action if product-required

First restore or explicitly disposition the missing local research record and approve one narrow product decision: keep R-41 as an informative reference, or implement a local, read-only Coqui TTS capability. If product-required, define and review a pinned Coqui package/model and license/rights treatment, then add the smallest authenticated status-and-synthesis adapter with bounded text, model loading/readiness, timeout/cancellation and resource limits, tenant/operator scope, correlation/audit metadata, explicit unavailable/error states, and a non-trading local canary that proves model loading and produces a labeled audio artifact. Add focused tests with a controlled model/runtime fixture before wiring UI claims. Until that adapter and canary exist, keep the current UI/API labeled browser/OpenAI/ElevenLabs voice and do not claim Coqui support.

## Evidence summary

The strongest defensible claim is: **HOPEFX has statically evidenced, authenticated generic/browser/cloud TTS behavior, but Coqui TTS itself is not integrated or runtime-verified.** The catalog supplies R-41 and the upstream URL, but its exact local research record is missing. The repository supplies adjacent voice routes, frontend fallback behavior, and mocked unit-test definitions, while source and manifest inspection finds no Coqui identifier, dependency, model, route, or canary. Accordingly, the official disposition is `partial` and the evidence level is `static`.

## Audit method and constraints

This was a read-only audit of exactly R-41 on branch `arena/eeb9ce1b-hopefx-ai-trading` at `/home/ubuntu/HOPEFX-AI-TRADING`. The supplied catalog, completion directions, and current live register were read. Inspection was limited to local repository evidence, including the indexed record path, source modules, route registration, frontend client/hook, dependency manifests, configuration references, tests, and existing audit matrix. No live provider, broker, production service, external account, or external source was called. No credentials were read or copied into this report. No application source, dependency, credential, or live-register file was edited; only this requested report was written.
