# R-40 audit — Piper TTS — HOPEFX AI Hub research

## Required structured fields

| Field | Value |
|---|---|
| `id` | `R-40` |
| `title` | `Piper TTS — HOPEFX AI Hub research` |
| `disposition` | `partial` |
| `evidence_level` | `static` |
| `report_path` | `/home/ubuntu/HOPEFX-AI-TRADING/audit/reference-40.md` |

## Scope and catalog evidence

The supplied catalog identifies R-40 as **“Piper TTS — HOPEFX AI Hub research”** and names the expected local research record `docs/ai/research/2026-10-17/items/25-piper.md` (`/home/ubuntu/upload/Pasted_content_07.txt:875-878`). The named local record is absent from this checkout. The catalog lists upstream Piper repositories and API/CLI/license pages, but those URLs are reference metadata, not evidence that Piper is installed or integrated.

The completion directions require the chain `reference → capability → route/adapter → authorization → live provider → observable evidence → canary test → UI truth state`, and explicitly state that configuration, source presence, documentation, mocks, or a passing unit test alone do not establish completion (`/home/ubuntu/upload/Pasted_content_08.txt:7-17,29-57,93-117`). This audit therefore distinguishes repository source evidence from runtime/provider evidence and does not call any provider.

## Disposition

**Partial, static evidence.** The repository contains a real, bounded voice capability adjacent to Piper: browser-native speech synthesis and an authenticated cloud TTS route using OpenAI or ElevenLabs. That implementation is not Piper TTS. No Piper-specific dependency, import, model/checkpoint, executable, adapter, configuration key, route, test, or runtime canary was found. `implemented` would overstate the evidence because the named Piper capability is not present; `reference-only` would understate the concrete adjacent TTS implementation. No live provider, broker, production service, external account, or credential was used.

## What exists (static source evidence)

- `api/voice.py:7-30` defines an optional **cloud** voice layer with `GET /api/voice/status`, `POST /api/voice/tts`, and `POST /api/voice/stt`. Its stated TTS providers are ElevenLabs and OpenAI; Piper is not named.
- `api/voice.py:47,98-109` defines an authenticated status route that reports boolean/provider-name availability based on `ELEVENLABS_API_KEY` and `OPENAI_API_KEY`. This is configuration inspection, not provider readiness.
- `api/voice.py:112-154` implements bounded request/response TTS. It enforces a 2,000-character input limit, applies `ai_quota(feature="voice")`, selects ElevenLabs before OpenAI when keys are present, calls the corresponding cloud HTTP endpoint, maps provider failures to `502`, and returns `audio/mpeg` on a mocked/real successful response. There is no Piper branch or local synthesis path.
- `api/voice.py:15-17,29-30` establishes a useful safety boundary: the voice layer moves no money and places no orders, and every route requires authentication so anonymous callers cannot incur provider charges. This is adjacent safety evidence, not Piper authorization or runtime evidence.
- `core/router_registry.py:311-317` conditionally imports the generic `api.voice` router. Registration of this router does not establish a Piper route or Piper provider.
- `frontend/src/hooks/useVoice.ts:1-8,20-34,67-69,171-181,200-211` prefers browser Web Speech for speech recognition/synthesis and probes the generic cloud voice status for fallback behavior. It falls back to browser speech when cloud TTS is unavailable; it does not select or identify Piper.
- `docs/ai/MOBILE_VOICE.md:3-12,19-25` documents browser speech plus an authenticated short-clip cloud fallback, explicitly says accepted audio is forwarded to OpenAI Whisper for STT, and states that this is not streaming/full-duplex calling. The document says no new provider, client library, broker adapter, or model is added. It does not describe Piper.
- `tests/unit/test_voice_api.py:5-16,55-147` defines focused tests for the generic voice routes: no-provider `503`, OpenAI/ElevenLabs provider selection, mocked TTS audio success/error, input validation, mocked STT success, and upload bounds. The test file explicitly says `httpx.AsyncClient.post` is patched and no real network calls are made. These tests do not load Piper, synthesize with a Piper model, verify a Piper model revision, or perform a provider canary.
- `requirements.txt:93,112` declares the generic `openai` and `httpx` dependencies. No Piper package, Piper executable, Piper-specific ONNX runtime/model asset, or Piper adapter dependency is declared. Generic dependencies elsewhere in the repository must not be treated as Piper evidence.
- Repository-wide source search excluding audit artifacts and dependency/vendor directories found no `piper`, `piper1-gpl`, `rhasspy/piper`, Piper import, Piper model, Piper CLI invocation, or Piper-specific test.

## Missing or required

- The indexed local research record `docs/ai/research/2026-10-17/items/25-piper.md` is missing. Consequently, the repository lacks the pinned comparison, rights/license interpretation, model/runtime assumptions, and source-specific acceptance criteria that the catalog intended to supply.
- No Piper implementation exists: no dependency or pinned build, Python/API/CLI adapter, local service process, model/checkpoint management, voice catalog, synthesis request/response contract, audio artifact handling, health/readiness route, or provider-specific error state.
- No Piper-specific authorization, tenant/account scope, quota/cost policy, cancellation/timeout policy, correlation/audit event, freshness/status signal, or UI truth state exists. The generic `/api/voice/*` controls cannot be assumed to cover a future local Piper service without an explicit contract.
- No executable Piper model inference or audio-output evidence exists. No local model files or Piper runtime were found, and no live or local canary was run for this audit.
- Existing voice tests are provider fakes for OpenAI/ElevenLabs and browser behavior. They do not establish Piper compatibility, model loading, synthesis quality/latency, resource limits, concurrency, failure recovery, or artifact cleanup.
- The repository contains uncommitted work from the broader audit process (`git status` showed pre-existing modified/untracked files); this report does not modify application source, dependencies, credentials, or the live register.

## Runtime evidence boundary

**Runtime evidence obtained:** none for R-40. No provider, broker, production service, external account, Piper process, model download, or network canary was called. Test execution was not claimed in this report; the cited tests are source definitions only. The status booleans and provider-selection code are static behavior that would inspect environment variables if the application were run, not proof that a provider is reachable or that audio was generated.

## Bounded next action if product-required

First restore or explicitly disposition the missing Piper research record and approve one narrow product decision: either keep R-40 as an informative reference, or implement a local, read-only Piper TTS adapter. If required, define and review a pinned Piper version/model and license/rights treatment, then add only the smallest authenticated status-and-synthesis contract with bounded text, timeout/cancellation, resource limits, tenant/operator scope, correlation/audit metadata, explicit unavailable/error states, and a non-trading local canary that verifies model loading and an audio artifact. Add focused tests using a controlled Piper fixture before considering any runtime or UI readiness. Until that bounded adapter and canary exist, keep the existing UI/API labeled as browser/OpenAI/ElevenLabs voice and do not claim Piper support.

## Evidence summary

The strongest defensible claim is: **HOPEFX has statically evidenced, authenticated generic/browser/cloud TTS behavior, but R-40 Piper TTS itself is not integrated or runtime-verified.** Therefore the official disposition is `partial` and the evidence level is `static`.
