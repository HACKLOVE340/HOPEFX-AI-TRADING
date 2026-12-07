# 27 — MediaDevices.getUserMedia

**Inspected:** 2026-10-17\
**Reference:** [MediaDevices: getUserMedia() method](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) [1]

## Relevance and capability

`getUserMedia()` is a browser API for requesting access to audio/video input devices. With video enabled, it obtains a `MediaStream` track from a physical or virtual camera source after the user grants permission. It does not itself create a trading visualization, image, avatar, or 3D model. For HOPEFX AI Hub, it is relevant only if a feature needs a live user-facing camera or microphone input—for example, a camera preview or capture workflow. It is not a rendering engine and does not provide AI generation, editing, or execution.

## Interaction and rendering

The documented interaction is permission-driven: the application requests media with `navigator.mediaDevices.getUserMedia(constraints)`, the browser prompts the user where appropriate, and the returned promise resolves with a `MediaStream` or rejects with an error. The user may leave the prompt unanswered, in which case the promise can remain pending. The page illustrates supplying constraints, requesting preferred resolutions and frame rates, preferring front/rear cameras on mobile, and assigning the returned stream to a video element. For a camera switch, it advises stopping the existing track before requesting a different facing mode. [1]

**Verified rendering classification:** live camera imagery is delivered as a media stream; the MDN reference shows assigning it to a `<video>` element. This is not a static image, articulated 2D/2.5D asset, or rigged 3D asset. A still image could be captured/produced by a separate application pipeline, but that is not the core `getUserMedia()` rendering output. No AI generation, image editing, or model execution is performed by this API. The reference links a separate webcam-photo tutorial, but no working demo was launched or runtime-tested for this inspection; runtime behavior in HOPEFX therefore remains unverified.

## Evidence level

**Documentation:** verified directly from the MDN API reference, including method behavior, constraints, security requirements, examples, and stated browser support. MDN labels it Baseline Widely available and notes availability across browsers since September 2017, with some feature parts varying in support. [1]

**Source/runtime:** No repository source integration was inspected and no camera runtime demo was tested. The reference examples document an integration pattern but do not establish compatibility with a particular HOPEFX environment or device.

## Recommendation: adapt, conditionally

**Adapt only if** HOPEFX needs an explicit camera/microphone feature. Use the browser-native permission flow and request only the necessary media (e.g., `video: true`, `audio: false` for camera-only use); expose clear start/stop controls and meaningful permission/error states. Do not adopt it as a graphics, avatar, chart, or AI-generation solution. A trading hub without a camera feature should reject it as unnecessary surface area.

## Licence and attribution

MDN documentation is available under **Creative Commons Attribution-ShareAlike (CC-BY-SA) v2.5 or any later version**, unless a page indicates otherwise. Reused documentation must retain the same license and attribute the material and “Mozilla Contributors”; recommended attribution includes the document title, a link to its specific page, and a brief description of modifications. MDN says code samples added on or after 2010-08-20 are **CC0**, while earlier samples are MIT; because the current Yari platform does not expose enough revision information to identify which applies to a particular sample, do not assume an individual sample's date/license from the page alone. [2]

Suggested attribution for copied documentation: “MediaDevices: getUserMedia() method” by Mozilla Contributors, licensed CC-BY-SA 2.5 or later; [source](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia). Note modifications if text is adapted. The API itself is a web platform capability; this attribution applies to reused MDN content, not ownership of the API. [2]

## Mobile, accessibility, and performance

The reference explicitly documents mobile front/rear camera selection and advises stopping the current track before switching cameras when needed. Camera access is limited to secure contexts (HTTPS, with localhost/file exceptions noted by MDN) and requires user permission. Embedded frames require permission via Permissions Policy; a page can fail when policy or origin conditions disallow access. [1]

Permission prompts and browser/device camera indicators are user-consent and privacy affordances, not a substitute for accessible app controls. The reference does not prescribe an accessibility UI pattern. HOPEFX should provide keyboard-operable start/stop and camera-switch controls, accessible names/status announcements, visible permission/error messaging, and a non-camera alternative; these are integration recommendations, not verified features supplied by the API. [1]

The API exposes resolution and frame-rate constraints, and MDN notes browsers may crop/downscale to satisfy requested values. Lower frame rates may be desirable for bandwidth-constrained cases. Actual CPU, battery, thermal, bandwidth, and device-specific performance were not measured. Avoid unnecessarily high capture settings and release tracks when capture ends or before switching cameras. [1]

## Integration cost and limitations

Moderate browser integration cost for a simple preview, higher if adding polished permission UX, device selection, capture/upload, lifecycle handling, and cross-device QA. Requires a secure origin and explicit user permission; availability can be blocked by browser/OS settings, missing or busy hardware, document inactivity, iframe policy, constraints, or insecure context. Errors include `NotAllowedError`, `NotFoundError`, `NotReadableError`, `OverconstrainedError`, `AbortError`, `InvalidStateError`, and `TypeError`; handle rejection and the possibility that the user never responds. Constraints express preferences unless mandatory keys such as `min`, `max`, or `exact` are used; strict constraints can fail before a permission prompt. Browser/device support is broad but not absolute and MDN warns some parts vary. [1]

## References

[1]: https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia "MediaDevices: getUserMedia method"
[2]: https://developer.mozilla.org/en-US/docs/MDN/Writing_guidelines/Attrib_copyright_license "MDN attribution and copyright licensing"
