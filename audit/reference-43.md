# R-43 — 28 — Web Audio API

## Required fields

- **id:** R-43
- **title:** 28 — Web Audio API
- **disposition:** partial
- **evidence_level:** component/unit (adjacent voice/audio tests passed; no Web Audio API runtime canary)
- **report_path:** `/home/ubuntu/HOPEFX-AI-TRADING/audit/reference-43.md`

## Scope and catalog evidence

The supplied catalog identifies R-43 as `Web Audio API` and points to the local research record `docs/ai/research/2026-10-17/items/28-webaudio.md`. It also records `https://github.com/mdn/webaudio-examples` as the full GitHub source URL. The exact cataloged local record is not present in this checkout. This report therefore does not infer source-specific requirements, license conclusions, or upstream integration from the title or URL.

The completion directions require the chain `reference → capability → route/adapter → authorization → live provider → observable evidence → canary test → UI truth state`, and permit only `implemented`, `partial`, `reference-only`, `roadmap`, `blocked`, or `not-applicable`. `partial` is used because the product has adjacent browser audio capture/playback and passing focused component tests, while no application source uses the Web Audio API itself and no real-browser audio graph/runtime canary was executed.

## Static source evidence

### Adjacent browser audio capability

- `frontend/src/hooks/useVoice.ts:171-181` detects browser speech recognition, `MediaRecorder`, `navigator.mediaDevices.getUserMedia`, and `speechSynthesis`; this is Web Speech/Media Capture/HTML media behavior, not Web Audio API usage.
- `frontend/src/hooks/useVoice.ts:250-359` requests microphone access only after the recording path is activated, records with `MediaRecorder`, caps cloud capture at 10 MB and 30 seconds, releases tracks, and sends the resulting `Blob` to the authenticated STT client. The inspected code does not create an `AudioContext`, source node, gain node, analyser, processor, or worklet.
- `frontend/src/hooks/useVoice.ts:67-69` uses `window.speechSynthesis` for browser TTS. The later playback path uses an `HTMLAudioElement` (`audioRef`) for cloud audio and reports measured playback progress where available. Neither path is a Web Audio API graph.
- `api/voice.py:9-17` documents the server boundary as optional authenticated cloud TTS/STT. It explicitly describes the frontend fallback as browser-native speech and the MediaRecorder/STT path as an I/O convenience layer that does not move money or place orders.
- `api/voice.py:98-109` exposes `GET /api/voice/status` to report configured cloud voice availability; `POST /api/voice/tts` and `POST /api/voice/stt` are authenticated/quota-controlled routes (`:112-207`). These are provider HTTP routes, not Web Audio API adapters or runtime audio graph evidence.
- `frontend/src/components/ai/GovernedActionPanel.tsx:55-57` and its speak/stop controls use `speechSynthesis.cancel()` and `speechSynthesis.speak()`. This is a native speech surface and does not establish Web Audio API implementation.
- `frontend/package.json:28-57` contains no Web Audio helper/library dependency such as Tone.js, Howler, wavesurfer, or a standardized Web Audio context package. The absence of a dependency is not itself a failure because Web Audio is a browser platform API, but it corroborates that no library-based adapter is declared.

### Direct Web Audio API search result

A repository-wide local search excluding `.git`, `.venv`, `node_modules`, Python caches, and source maps found no application or test references to `AudioContext`, `webkitAudioContext`, `OfflineAudioContext`, `AudioWorklet`, `AnalyserNode`, `createOscillator`, `createGain`, `createMediaStreamSource`, `audioContext`, or `Web Audio API`. The only matching generated/vendor content was unrelated package output (for example, Three.js exports audio classes inside generated dependency assets), which is not product integration evidence and is excluded from this assessment.

The source tree therefore supports an adjacent native voice/media capability, but not a claimed R-43 Web Audio API implementation. There is no evidence of an R-43-specific route, adapter, capability registry entry, authorization contract, telemetry record, or UI truth state for a Web Audio processing graph.

### Reference/register evidence

- `audit/REFERENCE_EVIDENCE_MATRIX.md:64` currently records `R-43 | 28 — Web Audio API | not-audited | — | unverified | — | —`; this audit fills the missing per-reference report without changing the live register.
- The live register states that 37 per-reference reports existed and that runtime provider/browser/paper canaries had not been executed (`audit/AI_PLATFORM_DISCOVERY_AND_GAP_REGISTER.md:23-36`). Its cross-cutting guidance also says native analogues are not upstream integrations and that source/test definitions are not runtime proof (`:55-74`). Those rules are applied here.

## Executed local verification

The following command was run against the checked-out branch and did not call external providers, brokers, production services, or accounts:

```text
cd /home/ubuntu/HOPEFX-AI-TRADING/frontend
npm test -- --run src/test/useVoice.test.ts src/test/the_head_everywhere_hears_the_voice.test.ts src/test/the_voice_does_not_read_markdown_aloud.test.ts
# 3 test files passed; 37 tests passed
```

These tests establish component/unit evidence for the adjacent voice behavior only. They mock browser speech, MediaRecorder, microphone streams, and/or audio playback. They do not prove that a real browser creates or resumes an `AudioContext`, that an audio graph renders or analyzes samples, that autoplay/user-gesture policies are handled, or that any Web Audio route works in production. No provider, broker, production service, external account, or live browser/device canary was used.

## What exists

- Native browser speech recognition and speech synthesis paths in `frontend/src/hooks/useVoice.ts`.
- Opt-in microphone capture using `getUserMedia` plus `MediaRecorder`, with size/duration limits, denial/unavailable messaging, cancellation, and track cleanup.
- Browser/cloud TTS playback and measured progress handling through speech synthesis and an HTML audio element.
- Authenticated/quota-controlled cloud TTS/STT API routes with explicit unavailable/provider-error responses and no trading execution in the voice module.
- Focused local voice tests: 37 tests passed across three frontend test files.
- Catalog metadata and an upstream MDN Web Audio examples URL, but no restored cataloged local research record and no upstream code imported into the application.

## Missing or required

- The cataloged local record `docs/ai/research/2026-10-17/items/28-webaudio.md` is missing, so its standards comparison, caveats, rights notes, and reference-specific acceptance criteria cannot be verified.
- No tracked application implementation invokes the Web Audio API. There is no `AudioContext` lifecycle, node graph, analyser/visualizer pipeline, oscillator/effect path, `AudioWorklet`, or Web Audio-based microphone processing.
- No R-43-specific route/adapter, capability registry declaration, authorization policy, telemetry/audit event, or UI evidence state exists in the inspected repository evidence.
- No real-browser/device evidence was collected for secure-origin behavior, user-gesture context resume, autoplay policy, sample-rate/channel handling, resource cleanup, background-tab behavior, mobile browser support, accessibility, or reduced-motion/audio preference behavior.
- The passing tests are adjacent voice tests and do not establish Web Audio API execution; source presence and mocked browser objects must not be upgraded to runtime verification.
- No upstream MDN example or SDK integration is claimed. The catalog URL is a reference pointer only.

## Bounded next action if product-required

Restore the cataloged R-43 research record, then implement one narrowly scoped, read-only browser audio proof for the product surface that actually requires it: a user-initiated `AudioContext` with explicit suspended/running/unavailable states, a minimal source-to-destination graph (or analyser only if visualization is the requirement), deterministic cleanup on stop/unmount, and no microphone upload or trading action. Add focused unit/component tests for blocked/resume/cleanup/error states, followed by one isolated browser smoke canary that records browser/device, context state, latency, and failure reason without recording raw audio or credentials. Do not add an upstream dependency or provider integration unless the restored record and product decision specifically require it.

## Final assessment

`partial` is the strongest supported disposition. HOPEFX has adjacent native browser voice/audio I/O with passing focused component tests, but the inspected repository has no direct Web Audio API implementation, no R-43-specific adapter or route, no restored local research record, and no real-browser/runtime canary. The evidence is therefore static plus component/unit for neighboring voice behavior, not verified Web Audio capability.
