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

---

## Expansion — media depth (2026-10-13, after this checkpoint)

This section extends the checkpoint above; nothing in it was removed. The report's
own "remaining limits" named the media panel's thinness as next work, and the
owner's instruction was to deepen rather than restate: *if what was committed is
not enough, expand it, add depth, drill down on how it displays things.*

**What the panel shows now** (`frontend/src/hub/VizMarks.tsx::Media`):

* **Measured facts, or `not measured`.** Natural dimensions, video frame size,
  duration, and milliseconds from mount to the load/metadata event — read off the
  element that actually loaded. A stream's `Infinity` duration renders as
  `not measured`, never `0:00`; jsdom reporting nothing renders as `not measured`,
  never as a zero. The image path states `still image` rather than pretending a
  duration was measured.
* **Failures are diagnosed by code.** `MEDIA_ERR_ABORTED`, `MEDIA_ERR_NETWORK`,
  `MEDIA_ERR_DECODE` and `MEDIA_ERR_SRC_NOT_SUPPORTED` each get their own
  sentence, because "wrong URL", "server hung up" and "codec unsupported" are
  three different operator actions. When the browser reports no code the panel
  says so instead of inventing a cause.
* **Real transport.** Play/pause, ±5 s (clamped to the measured duration), mute,
  and playback rate — each calling the element's own method, with the readout
  driven by the element's own clock (`timeupdate`). Arrow-free, keyboard-reachable
  buttons with `aria-label`s.
* **Provenance without credentials.** Origin and file name, plus `query string:
  present, not displayed` when one exists. The media element's `src` attribute
  necessarily carries the query — the browser cannot fetch without it — so the
  guarantee is that nothing the panel *displays* contains it, including tooltips.

**Kind inference, named rather than silent** (`mediaSource.ts::mediaKindFromSource`,
`intent.ts`): `show /assets/gold.mp4` now opens a video panel labelled
`Supplied video (inferred from .mp4)`. An extension the workspace cannot state a
kind for is a refusal listing the extensions it accepts; a bare source with no
extension is a refusal too. The operator's explicit word still wins over the
extension, and a value that is not a path or HTTP(S) URL never enters this branch
— `show me gold` still reaches the subject table.

**Verification (executed).**
* `frontend/src/test/hub_media_depth.test.tsx` — 27 tests; with the pre-existing
  `hub_media_workflow.test.tsx`: **43/43 passing**.
* **Injection control (7 defects, restored and hash-verified):**
  `python3 /home/user/media_injection_control.py` re-injects a guessing
  `mediaKindFromSource`, a fabricated `0:00` stream duration, a code-less failure
  message, a hardcoded `0` load time, and a tooltip carrying the raw signed URL.
  The injected run fails **11 tests**; the untouched run passes 27/27. Run it with
  `python3 audit-2026-10/browser/media-injection-control.py`. Recorded as
  the `hub_media_panel_depth` row in `docs/GATE_EVIDENCE.toml`.
* Full frontend suite, `tsc --noEmit` and the production build re-run on the same
  commit (results in the commit message).

**Still not claimed.** Browser-native formats only; no RTSP/NVR/PTZ/detection or
archive integration; a supplied URL still proves nothing about liveness, and the
panel says so on its face. Physical microphone quality remains unverified from the
checkpoint above.


## What the second look at the real render changed

The render is a check the tests cannot be. Three things moved after reading the screenshot rather than the assertions:

1. **The fact strip read as a jumble.** Every cell used `justify-content: space-between`, so on a wide panel a label sat at the far left of its cell and its value at the far right — the eye paired each label with the *next* row's value, and a file name truncated to `library-gold-he…`. The unit tests were immune to this: they query `data-fact`, which survives any layout. Now a fixed label column with the value immediately left of it, and a wider minimum track.
2. **A `blob:` recording was labelled "app asset".** A MediaRecorder clip rendered in this tab was reported with the same provenance as a shipped PNG. That is false, and provenance is the fact this strip exists to state. `blob:`, relative and unparseable sources now each have their own honest name (`in-memory object URL (this session)`, `app asset`, `unrecognised source`), and the real-browser probe asserts it on a real recording.
3. **The comparison had no negative control.** A probe that only ever passes is not evidence. Two deliberate defects were injected into a copy of the probe — a wrong PNG width and an inverted duration assertion — and it failed exactly those two checks and no others (`13/15`); the copy was restored by hash and re-run clean. The media-defect injector itself now lives in the repository (`audit-2026-10/browser/media-injection-control.py`) rather than in a home directory, so it survives a reset.
