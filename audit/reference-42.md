# R-42 — MediaDevices.getUserMedia

## Required fields

- **id:** R-42
- **title:** MediaDevices.getUserMedia
- **disposition:** partial
- **evidence_level:** component/unit (focused local tests passed; no live-canary)
- **report_path:** `/home/ubuntu/HOPEFX-AI-TRADING/audit/reference-42.md`

## Scope and catalog evidence

The supplied catalog identifies R-42 as `MediaDevices.getUserMedia` and points to the local research record `docs/ai/research/2026-10-17/items/27-mediadevices.md`. That exact record is absent from this checkout. The catalog records no GitHub source URL for this item and directs the audit to use the local record for standards/web references. Accordingly, this audit does not infer upstream rights, SDK integration, or requirements from the title alone.

The completion directions require the chain `reference → capability → route/adapter → authorization → live provider → observable evidence → canary test → UI truth state`, and permit only the dispositions `implemented`, `partial`, `reference-only`, `roadmap`, `blocked`, or `not-applicable`. This report uses `partial` because the browser API is called in multiple product surfaces and is covered by local tests, but end-to-end browser/device evidence and the cataloged research record are missing.

## Static source evidence

### Browser camera capture and visual scan

- `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx:71-183` implements `VisionScanner`.
- `:82` checks for `navigator.mediaDevices?.getUserMedia`, requests `{ video: { facingMode: 'environment' }, audio: false }`, attaches the returned stream to a `<video>`, and reports a denied/unavailable state instead of throwing through the UI.
- `:80-81` stops all tracks, clears `srcObject`, clears the in-memory frame, and resets state on stop/unmount.
- `:98-129` captures a downscaled JPEG into an in-memory ref and explicitly reports when canvas readback fails.
- `:140-181` refuses to scan without a captured frame, performs local triage, posts the actual base64 image only when triage permits, and reports unavailable/error/no-interpretation states without fabricating a result.
- The same component states that the camera is off until explicitly started and that its scan cannot place, modify, or approve trades.

### Browser microphone capture

- `frontend/src/hooks/useVoice.ts:171-180` detects `MediaRecorder` plus `navigator.mediaDevices.getUserMedia` before enabling the optional cloud-STT fallback.
- `:250-330` requests microphone access only from the activated recording path, records through `MediaRecorder`, limits capture size/duration, reports denial/unavailability, and releases tracks.
- `:225-229` provides explicit microphone-track cleanup; the cancellation and error paths also clear recording state and release the stream.
- The browser-native speech-recognition path is separate; this reference audit does not treat Web Speech API support as proof of `getUserMedia` support.

### Opt-in hand-gesture camera

- `frontend/src/hub/useHandGestures.ts:30-83` defines an injected `openCamera` seam and a default `navigator.mediaDevices.getUserMedia({ video: true })` implementation.
- The hook is disabled by default, does not construct the detector while disabled, reports denied/no-device as an operator-visible state, and stops tracks on disable/unmount (`:84` onward; cleanup continues in the remainder of the hook).
- `frontend/src/hub/PresenceStage.tsx:538-547` wires an opt-in hand-camera callback and stops the acquired stream if the local source-selection policy refuses it. The stage initializes `handsOn` to `false`.

### Consent, authorization, and backend boundary

- `ai/privacy/consent.py:27-190` models camera and microphone as explicit sensors, defaults to denied, scopes grants per operator, supports session expiry/revocation, and refuses when the consent store cannot be read.
- `api/safe_agent_platform.py:588-650` exposes `POST /vision/interpret` behind `_admin`, rate limiting, and an operator-scoped camera-consent check performed before decoding the frame. The request has no trading action field; the route is read/interpret only and returns a structured no-frame response rather than inventing an interpretation.
- `ai/departments/vision_ops.py:1-115` explicitly says the department interprets supplied images and has no capture path. It checks camera consent before touching supplied images and exposes configuration/consent status without returning credentials or frame data.
- `frontend/src/components/intelligence/VisualIntelligenceWorkspaces.tsx:163` calls the same `/safe-platform/vision/interpret` route after local capture/triage. This is a native HOPEFX browser implementation; there is no evidence of an upstream R-42 SDK or provider integration, and none is required by the catalog entry itself.

### Policy and route-contract evidence

- `tests/unit/test_media_permissions_policy_contract.py` checks that the media permissions policy does not disable microphone access and permits it for the intended origin.
- `tests/unit/test_consent_is_asked_before_the_camera_opens.py` covers default-denied camera/microphone consent, scoped grants, expiry/revocation, and the ordering of consent before camera-frame processing.
- `tests/unit/test_vision_detection_contract.py` covers the vision route path, consent gate, no-frame behavior, and the non-capturing vision contract.
- `frontend/src/test/vision_scanner.test.tsx` covers camera start/capture, no fabricated interpretation, backend-unavailable messaging, payload shape, server-returned interpretation, and tainted-canvas handling.
- `frontend/src/test/useVoice.test.ts` covers activation-only recording, transcription handoff, unmount cleanup, delayed permission cancellation, and recorder-stop failure cleanup.
- `frontend/src/test/hub_useHandGestures.test.tsx` covers disabled-by-default behavior, camera denial, detector suppression after refusal, and track release on disable/unmount.

## Executed local verification

These commands were run against the checked-out branch and did not call external providers, brokers, production services, or accounts:

```text
cd /home/ubuntu/HOPEFX-AI-TRADING/frontend
npm test -- --run src/test/vision_scanner.test.tsx src/test/useVoice.test.ts
# 2 test files passed; 22 tests passed

cd /home/ubuntu/HOPEFX-AI-TRADING
./.venv/bin/pytest -q \
  tests/unit/test_consent_is_asked_before_the_camera_opens.py \
  tests/unit/test_vision_detection_contract.py \
  tests/unit/test_media_permissions_policy_contract.py
# 46 tests passed
```

These results establish component/unit and source-contract evidence only. The tests mock `navigator.mediaDevices`, streams, tracks, canvas, and/or API calls. They do not establish that a real browser can obtain a camera or microphone stream, that an OS/browser permission prompt behaves correctly, that a physical device exists, or that a live vision provider responds.

## What exists

- Native `navigator.mediaDevices.getUserMedia` camera acquisition for the visual scanner and opt-in hand gestures.
- Native `navigator.mediaDevices.getUserMedia` microphone acquisition for the optional `MediaRecorder` cloud-STT fallback.
- Explicit off/idle states, activation controls, denial/unavailable messaging, and stream-track cleanup in the inspected frontend paths.
- Camera frame capture that keeps the JPEG in memory, strips the data-URI prefix, downsizes the image, and avoids upload when local triage refuses it.
- Operator-scoped consent data model with default denial, expiry, revocation, and fail-closed unreadable-store behavior.
- Admin/rate-limit/consent checks around the native vision interpretation route, with no trade execution capability in the frame interpretation contract.
- Focused frontend component tests and backend unit/contract tests, all passing in this sandbox.

## Missing or required

- The cataloged source record `docs/ai/research/2026-10-17/items/27-mediadevices.md` is missing, so the reference-specific standards comparison, caveats, and acceptance criteria cannot be verified from local evidence.
- No real-browser/device canary was run. There is no repository evidence here of a tested permission prompt, secure-origin behavior, camera/microphone hardware availability, device enumeration, browser compatibility matrix, or mobile browser behavior.
- No live runtime verification was performed for `/safe-platform/vision/interpret`; the route/provider chain remains unverified against a configured vision provider. Configuration or route existence must not be treated as provider readiness.
- The inspected tests are mocked and do not prove browser-to-API behavior, actual stream lifecycle under navigation/backgrounding, OS-level permission revocation, or media-track behavior on real devices.
- The exact product requirement for R-42 cannot be compared to the missing local research record; therefore no upstream integration, license conclusion, or broader capture requirement is claimed.
- Full accessibility, privacy review, and cross-browser/mobile acceptance for media controls remain unverified beyond the source/test contracts listed above.

## Bounded next action if product-required

Restore the cataloged local R-42 research record, then add one isolated, paper-safe browser smoke canary for the product surface that is selected as required: run on a supported secure origin with camera and microphone permissions explicitly controlled, verify user-initiated acquisition, visible active/denied/unavailable states, track release on stop/unmount, and verify that a captured frame reaches only the consent/rate-limited read-only vision route. Record browser/device, permission result, route status, latency, and provider-unavailable reason without recording credentials or raw media. Do not enable background/ambient capture, live trading, or provider integration as a shortcut.

## Final assessment

`partial` is the strongest supported disposition. R-42 is materially implemented as a native browser capability in source and has passing focused component/unit evidence, but it is not fully verified: the exact catalog record is absent and no real browser/device or live provider canary was executed. Static implementation evidence must not be upgraded to `implemented` runtime status.
