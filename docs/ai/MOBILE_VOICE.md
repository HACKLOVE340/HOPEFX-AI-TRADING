# Mobile voice input: current scope and safety boundaries

## What is implemented

The AI Chat composer supports two input modes:

1. **Browser speech recognition** (`SpeechRecognition`/`webkitSpeechRecognition`) remains preferred where available and preserves the existing dictation behavior.
2. **Cloud push-to-talk fallback** appears only when browser recognition is absent, `MediaRecorder`/`getUserMedia` are available, and authenticated `GET /api/voice/status` reports configured STT. The user must activate the microphone button to request permission and start capture.

For cloud transcription, the user stops recording (or the 30-second cap stops it). The frontend stores audio chunks only in the live hook, caps capture at 10 MiB, chooses a browser-supported media type, and posts through the existing authenticated `/api/voice/stt` client. The route applies `ai_quota(feature="voice")`, reads at most 10 MiB plus one byte before rejecting an oversized upload, and currently forwards accepted audio to OpenAI Whisper. No new provider, client library, broker adapter, or model is added.

The UI discloses that audio leaves the device for the configured speech-to-text provider, shows a transcription progress state and accessible errors, and returns the recognized text to the composer as a draft. The user must review and explicitly send it. Existing typed content is preserved when a transcript is appended. No model/tool/PPO output or transcript is order authorization.

## Capture, cancellation, and data handling

- Microphone access is requested only after the visible button action. The browser may require a secure context (HTTPS) and microphone permission.
- A pending permission response is generation-guarded. Stopping, restarting, or unmounting cannot resurrect a canceled capture; late-granted streams have their tracks stopped.
- User stop, 30-second timeout, capture errors, a stop failure, and component unmount release microphone tracks. Unmount cancels an unfinished recording instead of uploading it.
- Audio is not placed in local storage, conversation history, or the AI text prompt. The browser keeps the clip in memory until the request. The FastAPI multipart `UploadFile` may spool request data to temporary storage; the route does not create an application audio-history record. Provider processing/retention is governed by the configured provider's terms and deployment settings, not this UI.
- The service currently reports OpenAI as the STT provider when `OPENAI_API_KEY` is configured. Keep the disclosure truthful if the backend gains another provider, and review data residency/retention policy before enabling cloud transcription in a new deployment.
- This is short-clip dictation, not streaming transcription or full-duplex AI calling. It does not place phone calls, stream audio live to an agent, prove a speaker's identity, or create permission to trade.

## Future full-duplex or offline work

A later calling project should establish target mobile platforms, transport/session authentication, tenant context, provider and egress allowlists, consent and retention, interruption/handoff behavior, operations ownership, and real device/network benchmarks before choosing a transport. LiveKit Agents is a candidate for server-side WebRTC sessions; sherpa-onnx is a candidate for local/offline ASR. Neither is installed here. Any new path starts read-only/intake, with visible state, transcript confirmation and the same identity, policy, authorization, risk and kill-switch boundaries as typed input.

## Verification

The mobile voice behavior is covered by `frontend/src/test/useVoice.test.ts`; backend upload handling is covered by `tests/unit/test_voice_api.py`. The frontend typecheck, production build and full test suite are used for the change gate.
