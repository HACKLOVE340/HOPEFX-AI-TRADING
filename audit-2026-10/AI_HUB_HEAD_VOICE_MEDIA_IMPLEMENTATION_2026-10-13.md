# AI Hub head, voice and media implementation — 2026-10-13

This checkpoint implements a usable slice of the expansion specification, not the entire 233-entry inventory or 120 extension requirements. Parent: cae8d95d8cd92ec72ccef4646ed8d3b11e9caa60. Arena's newer incident pages, tests and reconciliation are preserved.

## Delivered behavior
- Presence uses the exact owner-approved gold PNG, preserving pixels, color, transparency and aspect ratio. Existing workspace layout remains. Measured panel attention translates the artwork within bounded offsets; reduced motion disables translation. This is image movement, not facial animation or lip synchronization.
- Final voice transcripts use the existing typed-command/gateway path. Stop and cancellation suppress late submissions and release microphone tracks. Supported Chromium capture requests noise suppression, echo cancellation and automatic gain control; unsupported paths expose their limitations.
- Explicit commands `show image URL`, `show video URL`, and `show public CCTV feed URL` open browser media panels. Supplied media descriptors and measured distribution values reach renderers. Media errors are visible and reset when the source changes.
- URL validation rejects executable/data URLs, protocol-relative sources and embedded username/password credentials. No server fetch, automatic camera capture or authentication bypass is added.
- Shared Surface supports native body attributes and valid header-action nesting. The current Arena incident-page implementation is retained.

## Executed verification
- Final frontend suite: 241 files, 3,364 tests passed; npm test -- --run, exit 0.
- Production build: npm run build, TypeScript/Vite/PWA exit 0.
- Changed-code ESLint passed in the earlier focused pass.
- Browser traversal of real Presence components at 1440, 834 and 390 pixels: supplied video loaded and played (2 seconds, 320-pixel source, native controls), supplied image loaded, exact head natural dimensions 1672×941, attention translation measured, reduced motion returned translation to zero; no page errors. API responses were controlled fixtures, not a live backend.
- Initial fail-first media/head tests reproduced 13 missing behaviors. Negative URL cases and cancellation/permission/cleanup cases execute in the included tests.

## Reference preservation
The original complete prototype is archived at prototypes/HOPEFX_AI_CORE_REFERENCE.html. Only its head artwork is used in production. Canonical asset: frontend/src/assets/ai-core/library-gold-head.png, SHA256 fb5a247d003d5b51d87f592d2492494cee7d4558b9297bb6b18f140cdb049eeb. These two exact reference files have narrow large-file-hook exclusions; other large-file controls remain.

## Remaining limits and next work
Physical microphone clarity and actual provider response latency need device/deployment testing. The browser traversal does not prove the trading engine or live backend. Browser-native media formats only: arbitrary public CCTV discovery, RTSP conversion, NVR integration, playback archives, PTZ, detection and alerts remain to build. A supplied URL does not prove a stream is live. Signed URLs can contain query credentials; avoid recording such URLs in shared artifacts. No real-money trading, model promotion or deployment was performed.

Continue from audit-2026-10/AI-HUB-RECONCILIATION.md and the expansion capability contracts. Implement and prove remaining workflows; do not mark the entire capability catalog complete based on this checkpoint.
