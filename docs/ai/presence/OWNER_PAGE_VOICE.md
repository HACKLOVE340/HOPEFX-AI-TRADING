# Owner's presence page: local Kokoro-82M voice for the captions (2026-12-01)

Status: BUILT AND RUN 2026-12-01. Owner decision 2026-12-01: the page's captions are spoken by a local Kokoro-82M
(Apache-2.0), with the licence read at its source and the model pinned by sha256, fetched and never committed,
optional and off by default behind a toggle. It uses the existing voice lease and barge-in (R-45, R-91), and shows
"speaking" only while audio actually plays.

## Licence and pin

| Item | Value |
|---|---|
| Model | `hexgrad/Kokoro-82M`, licence **Apache-2.0** (the model card at its source, read 2026-12-01) |
| Weights used | the ONNX export `onnx-community/Kokoro-82M-v1.0-ONNX` at commit `1939ad2a8e416c0acfeecc08a694d14ef25f2231` (card: Apache-2.0) |
| `onnx/model_quantized.onnx` | 92,361,116 B, sha256 `fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478` |
| `voices/af_heart.bin` | 522,240 B, sha256 `d583ccff3cdca2f7fae535cb998ac07e9fcb90f09737b9a41fa2734ec44a8f0b` |
| Runtime | `kokoro-onnx==0.6.1` (`requirements-voice.txt`; not in `requirements.txt`, the lock or the Dockerfile) on onnxruntime, CPU only |
| Phonemes | espeak-ng through `espeakng-loader`: **GPL-3.0**. This AGPL-3.0 platform may be combined with GPL-3.0 code (GPL-3.0 section 13 / AGPL-3.0 section 13); recorded here so the owner can decide whether to ship it |
| Where it lives | `python scripts/fetch_presence_voice.py` downloads into `<repo>/.cache/hopefx-models/kokoro-82m/` (gitignored; `HOPEFX_MODEL_CACHE` overrides) and refuses any file whose sha256 is not the pin |

## How it works

- **Server.**
  - `ai/presence_voice.py::synthesise` turns one caption (≤ 400 characters) into 16-bit mono WAV at 24 kHz, locally,
    with no network.
  - `api/presence_voice.py` exposes it: `GET /api/presence/voice/status` and `GET /api/presence/voice/speak?text=`,
    both superadmin only (`PRESENCE_ROLE`).
  - When the files or `kokoro-onnx` are missing, the route answers 503 with the reason.
- **App** (`frontend/src/hub/stage/ownerPageVoice.ts`, wired in `OwnerPageStage.tsx`):
  - A **Voice: off / Voice: on** toggle sits beside "Back to AI Core". It is off by default and remembered per
    viewer.
  - Turning it on is a click, which is the user gesture Web Audio needs. It checks the status route and, if the voice
    is not ready, says why and stays off.
  - When on, the loader watches the page's own `#caption` element. Each new caption claims the one page-wide voice
    lease (`hub/voicePlayback.ts`), fetches its WAV and plays it through Web Audio. Web Audio is used because the app
    policy sends `media-src 'none'`.
  - The speech bus is told `speaking: true` only once the audio source has started, and `SILENT` when it ends or is
    stopped.
  - A barge-in, another speaker or another tab stops it. A caption whose audio arrives after a newer caption has
    claimed the voice is dropped, not queued.
  - The page itself is not edited.

## Measured

On this host's CPU, with no GPU (`docs/audit/evidence/owner-page-voice-2026-12-01/`):

- **Synthesis speed.** Model load took 1.07 s. Three captions of 1.32 s, 3.07 s and 3.33 s of audio took 0.61 s,
  1.02 s and 1.12 s to synthesise: a real-time factor of 0.33 to 0.47.
- **In the app, run 2026-12-01** (`voice.json`). AI Core with v2 framed and the real API:
  - The toggle was off by default, with 0 speak requests while off, and one click turned it on.
  - The page's own "explain" behaviour wrote 4 captions, and each produced exactly one speak request: HTTP 200,
    `audio/wav`, carrying exactly that caption's text.
  - The app started audio twice: 1.32 s ("You asked why this route.") and 5.40 s (the last caption). The other two
    were superseded by the next caption before their audio arrived. The page was rendering with software GL on the
    same CPU, so synthesis lagged the captions.
- **"Speaking" only while audio plays.** Proven by unit tests (`frontend/src/test/owner_page_voice.test.ts`): not
  speaking during the fetch, speaking after `start()`, silent after the end or a barge-in, and nothing played when
  another speaker claimed the voice first. In the browser run, the speech bus itself was not observed.

## Not done or not verified

- **Mock words in captions.** The captions are the page's own scripted words, and some still carry the prototype's
  mock content (the explain script says "The route is BALANCED" while the measured route is unavailable). v2 replaced
  the panels and sheets, not the scripted lines (`OWNER_PAGE_V2_REAL_DATA.md`).
- **Lip-sync.** The page's mouth does not move with the audio; it has no morph targets (see
  `HF_ENHANCEMENTS_BY_PART.md`).
- **Speed.** Speech lags captions when the machine is busy, and a superseded caption is skipped. A GPU, or synthesis
  ahead of the caption, would change that; neither was measured.
- **Browsers and devices.** Safari, Firefox, a real audio device and microphone barge-in in a real browser were not
  run.
- **Licence decision.** The GPL-3.0 phonemizer is a licence decision for the owner before any distribution.
