# Piper TTS — HOPEFX AI Hub research

**Inspection date:** 2026-10-17\
**Reference:** [rhasspy/piper](https://github.com/rhasspy/piper)\
**Successor:** [OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl)

## Relevance and capability

Piper is an open-source, local neural text-to-speech engine. It converts supplied text into spoken audio using a selected voice model; it is not a voice-cloning, avatar, image-generation, or video-generation product. The original repository now explicitly says development moved to OHF-Voice/piper1-gpl and that the original repo was archived on 2025-10-06. The successor describes itself as a fast, local TTS engine embedding espeak-ng phonemization. [1] [2]

For HOPEFX AI Hub, Piper is relevant as an optional speech-output layer: e.g., read selected AI Hub text aloud, produce audio narration, or provide a local/private TTS option. It does not itself understand trading data or generate text; an upstream application supplies text and handles UI/context. Voice availability, intelligibility, prosody, and language coverage depend on the chosen voice model.

## Interaction pattern and verified rendering method

Three paths are documented by the successor: command-line text-to-WAV; Python API using `PiperVoice.synthesize_wav`; and an HTTP server with a `/synthesize` POST returning WAV, plus `/info` and `/voices`. The HTTP server’s local browser UI accepts text, a Speak action, and plays the result; it exposes voice details and recent synthesis timing/phoneme alignment. Python also documents chunk iteration for streaming audio. CLI reloads the model each run and is documented as slower for repeated requests; server use is recommended for repeated synthesis. [3] [4] [5]

A separate browser demo is present in the Piper samples site. Its HTML asks the user to select an ONNX voice model (and possibly JSON config), enter text, choose speaker/synthesis parameters, and click Speak. Its JavaScript loads the voice using `setVoice`, calls `textToWavAudio`, creates an object URL for the resulting WAV, then assigns it to an HTML audio control. The page imports ONNX Runtime Web. This is direct source evidence of browser-side inference/generation, not merely a hosted playback of pre-rendered samples. I did not execute the demo in a live browser or verify model compatibility across browsers/devices. [6] [7] The samples site itself presents prerecorded samples in many languages and four model quality levels; that sample gallery should not be mistaken for proof that every listed model runs in-browser. [8]

**Rendering category:** not applicable to character visuals. Piper renders/generated **audio waveforms** from text. It creates no static image, articulated 2D/2.5D character, or rigged 3D model. For the requested categories: static image — none; articulated 2D/2.5D — none; rigged 3D — none. No lip-sync/viseme or facial animation output is documented in the inspected sources. Distinguish: model inference synthesizes audio; the browser audio element plays the generated WAV; there is no visual rendering pipeline. [4] [6] [7]

## Evidence level

- **Docs/source verified:** archived status and project move; CLI, Python, and HTTP documented interfaces; sample demo page’s controls; JavaScript model-loading and WAV playback flow; ONNX Runtime Web import. [1]–[7]
- **Runtime:** no local installation, inference, HTTP call, or interactive demo execution was performed in this inspection. Runtime speed, output quality, and device/browser behavior remain unverified.
- **Demo availability:** sample/demo source was readable; this is not a claim that a functioning demo was tested at inspection time.

## Recommendation

**Adapt; do not adopt as a visual asset/rendering system.** Consider Piper as a pluggable TTS backend when locally generated speech, offline/privacy-sensitive operation, or voice output is a product requirement. Keep it optional and behind an interface so the app can use another backend or disable speech. Prefer successor maintenance/source over integrating the archived rhasspy repository, and evaluate its GPL-3.0-or-later obligations before distributing/integrating it. The browser sample offers a useful interaction pattern (text field → voice selection → speak → accessible audio controls/status), but production integration needs deliberate model delivery, security, accessibility, and licensing review. Reject Piper for image/avatar/lip-sync/animation needs: it provides no such capability in the inspected documentation.

## Licence and attribution

The **original rhasspy/piper repository** reports MIT in GitHub metadata, and its `LICENSE.md` states: “MIT License Copyright (c) 2022 Michael Hansen”. MIT requires retaining the copyright notice and permission notice in copies or substantial portions; it includes an “AS IS” warranty/liability disclaimer. This is exact repository attribution, not a statement about model weights or all dependent assets. [1] [9]

The **successor OHF-Voice/piper1-gpl**, the actively pointed-to development location, includes GNU General Public License version 3 (GPL-3.0; inspect its `COPYING`). Its redistribution obligations differ materially from MIT, including GPL terms/source availability for conveyed covered software. Do not treat the old repository’s MIT license as applying to the successor. The voice sample page links voice models hosted separately on Hugging Face; the inspected source does not establish one blanket licence for all voice models or generated audio. Check each selected voice’s model card and any bundled/runtime dependencies before use. The README identifies espeak-ng as embedded; review its separate license/notices as part of a distributed build. [2] [10] [11]

**Attribution to preserve for original MIT code:** `Copyright (c) 2022 Michael Hansen` plus the full MIT permission notice and disclaimer from the original `LICENSE.md`. For successor software, retain applicable GPL copyright/license notices and provide GPL text and Corresponding Source as required for the distribution scenario; confirm exact contributor notices from the files shipped. No blanket attribution/license for synthesized speech or model weights can be inferred from the engine license.

## Mobile, accessibility, and performance

The source shows semantic labels for text, model/config inputs, speaker and synthesis controls; a Speak button; native `<audio controls>`; and a `role="status" aria-live="polite"` status. These are positive accessibility hooks, but do not establish full screen-reader, keyboard, contrast, or mobile usability. No mobile test or responsive/assistive-tech audit was performed. Browser inference implies model download/loading and device compute; the demo expects user-provided local `.onnx` and configuration where not bundled. Smaller x_low/low models trade sample rate/model parameters for lower model size class; site lists x_low as 16 kHz, 5–7M parameters; low 16 kHz, 15–20M; medium 22.05 kHz, 15–20M; high 22.05 kHz, 28–32M. These are published model specifications, not measured latency or memory use. [6] [8]

The project calls Piper fast/local, but no benchmark or device profile was verified here. Server/desktop deployment avoids requiring in-browser inference, at the cost of operating a service and transmitting user text to that service. Model load time, memory, latency, GPU support, voice quality, and browser/mobile compatibility require target-device testing. Successor docs state GPU acceleration requires `onnxruntime-gpu`; the browser demo imports ONNX Runtime Web. [2] [3] [5] [6]

## Integration cost and limitations

**Moderate to high, depending on architecture.** For Python/server integration, install `piper-tts`, obtain compatible voice model/config files, provision a persistent service, expose and secure the HTTP API, and map product text/settings to voice/speaker/speed parameters. For browser-local inference, bundle or let users select large voice-model assets, load ONNX Runtime Web and model config, handle browser memory/compute limits, and test device support. The actual model sizes/download sizes were not established in this inspection.

The project is primarily a TTS engine, not a hosted SaaS endpoint. The successor README says maintainers are sought; original repository is archived. That creates maintenance/integration risk and favors pinning versions and isolating the adapter. The model and engine licences are distinct; GPL terms can be significant for distributing an integrated successor build. The service/API does not by itself provide authentication, privacy policy, queueing, rate limits, or product-specific safeguards. It outputs audio, not synchronized animation. [1] [2] [3] [5]

## References

[1]: https://github.com/rhasspy/piper "Archived Piper repository"\
[2]: https://github.com/OHF-Voice/piper1-gpl "Piper successor repository"\
[3]: https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/CLI.md "Piper CLI documentation"\
[4]: https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md "Piper Python API documentation"\
[5]: https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_HTTP.md "Piper HTTP API documentation"\
[6]: https://github.com/rhasspy/piper-samples/blob/master/demo.html "Piper browser demo HTML source"\
[7]: https://raw.githubusercontent.com/rhasspy/piper-samples/master/resources/demo.js "Piper browser demo JavaScript source"\
[8]: https://rhasspy.github.io/piper-samples/ "Piper voice samples and quality levels"\
[9]: https://raw.githubusercontent.com/rhasspy/piper/master/LICENSE.md "Original Piper MIT license"\
[10]: https://github.com/OHF-Voice/piper1-gpl/blob/main/COPYING "Piper successor GPL license"\
[11]: https://huggingface.co/rhasspy/piper-voices/tree/main "Piper voice models repository"