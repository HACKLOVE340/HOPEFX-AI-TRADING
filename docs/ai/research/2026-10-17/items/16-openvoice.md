# OpenVoice — research note

**Inspection date:** 2026-10-17\
**Reference:** [myshell-ai/OpenVoice](https://github.com/myshell-ai/OpenVoice)\
**Category:** Speech/voice generation and voice conversion. This is not a visual avatar or rendering library.

## Capability and relevance to HOPEFX AI Hub

OpenVoice is relevant only if the Hub needs user-facing synthetic speech, voice cloning, or voice-style conversion—for example, optional audio narration of trading explanations. It is not itself a trading assistant, financial model, conversational orchestration layer, image generator, or visual avatar system. The repository describes short-reference-audio tone-color cloning, controllable styles (including emotion, accent, rhythm, pauses, and intonation), and cross-lingual speech. V2 documents native support for English, Spanish, French, Chinese, Japanese, and Korean. These are vendor/repository capability statements, not independent quality or safety benchmarks. [1] [2]

## Interaction and execution pattern

The documented usage pattern is an audio reference plus speech content and language/style settings, followed by generated speech audio. The Python API has `BaseSpeakerTTS.tts(text, output_path, speaker, language='English', speed=1.0)` and returns a NumPy audio array when `output_path` is `None`, otherwise writes a sound file. `ToneColorConverter.extract_se(...)` derives a speaker embedding from reference audio; `convert(audio_src_path, src_se, tgt_se, output_path=None, ...)` converts source audio toward a target voice embedding and can add a watermark. The API loads model weights and runs Torch inference under `torch.no_grad()`. [3]

The official usage guide links hosted MyShell voice widgets as quick-use demos and documents a local Gradio demo (`python -m openvoice_app --share`) for V1 plus notebook examples for V1/V2. This confirms a documented demo path, but I did not verify a live interactive widget or run inference in this inspection; hosted demo availability, current account/consent requirements, and current output quality are unverified. [2]

## Rendering classification

| Class | Finding |
|---|---|
| Static image | Not applicable; no image output is described in the inspected source. |
| Articulated 2D/2.5D | Not applicable; no character, face, rig, or animation renderer is present in the inspected API. |
| Rigged 3D | Not applicable; no 3D asset or rendering pipeline is present in the inspected API. |
| Actual mechanism | Audio generation / voice conversion by learned speech models. API writes or returns audio samples; it does not render visual content. |

Distinction: text-to-speech synthesis and voice conversion are model **generation/editing/execution**, not visual rendering. The optional MyShell widget or local Gradio page is an interaction surface around the audio model, not evidence of visual rendering. [2] [3]

## Evidence level

**Docs + source; runtime unverified.** Repository README and usage guide document capabilities, languages, checkpoint installation, demo/notebook entry points, and model setup. The primary Python API source verifies callable interfaces, Torch model execution, audio loading/writing and optional watermark code. The exact MIT licence was read from the repository's LICENSE file. The hosted widget was not interactively tested and no local model was installed or executed. [1] [2] [3] [4]

## Recommendation: adapt selectively; do not adopt as a visual system

**Adapt** as an optional, isolated audio narration/voice-conversion backend only if synthetic speech is a confirmed Hub requirement. The documented Python API provides clear separation between TTS and voice conversion, and can return audio samples or write audio files. Before production use, evaluate intelligibility, latency, GPU/CPU cost, supported language/style behavior, watermark behavior, user consent and provenance policy, and current dependency/model compatibility. Do not make voice cloning a default for a financial product; require clear permission for reference voices and label generated speech. This policy advice is an integration recommendation, not a feature claimed by the repository.

**Reject** for visual avatars, 2D/2.5D articulation, 3D rigging, chart animation, or browser-native rendering: no such capabilities were found in the inspected repository interface. Do not treat the linked online widget as a self-hosting or embeddable SDK; the guide only links hosted widgets and describes a local Gradio demo. [2] [3]

## Licence and attribution

The repository states V1 and V2 are under the **MIT License** and free for commercial and research use. The exact LICENSE file begins: “Copyright 2024 MyShell.ai” and grants permission to use, copy, modify, merge, publish, distribute, sublicense, and/or sell subject to including the copyright notice and permission notice in copies or substantial portions. It disclaims warranties and liability. Preserve the full copyright and permission notice wherever required by the MIT terms. [1] [4]

This describes the repository software licence. It does not establish the licence, consent, publicity rights, or permitted use for any particular speaker's reference recording or generated voice. Verify licences for bundled/third-party components and model/checkpoint assets separately before redistribution; this inspection does not establish all such terms. [2] [5]

## Mobile, accessibility, and performance

**Mobile:** no first-party mobile SDK or browser-native deployment guidance was verified. The documented path is Python/Linux with PyTorch and downloadable checkpoints; treat mobile-native feasibility as unverified and likely a separate model-porting/serving project rather than a drop-in app component. [2] [5]

**Accessibility:** speech can be an additional modality, but the inspected repository does not document accessibility conformance, captions, transcripts, playback controls, keyboard accessibility, or screen-reader behavior for the hosted widget/local demo. Provide equivalent text and user-controlled playback in a product integration; validate the actual UI independently. [2]

**Performance:** the project calls itself computationally efficient on its research site, but no reproducible latency, throughput, memory, device benchmark, or mobile measurement was verified here. The API defaults to `cuda:0` and explicitly asserts CUDA availability when a CUDA device is selected, so hardware/runtime configuration matters; its Python inference stack and model checkpoints also imply nontrivial deployment weight. Do not infer production latency from the efficiency claim. [3] [5]

## Integration cost and limitations

A local V1 setup is documented for developers familiar with Linux, Python, and PyTorch: create a Python 3.9 environment, install the repository editable, download/extract checkpoints, and optionally launch the Gradio demo. V2 additionally requires MeloTTS and a `unidic` download step. The requirements list includes audio and NLP packages such as librosa, wavmark, pydub, Whisper-related packages, Gradio, and language-specific text processing dependencies. Expect model-weight storage, environment pinning, GPU provisioning or CPU performance tests, audio input/output handling, and operational monitoring; this is not a minimal browser-only integration. [2] [5]

The inspected `BaseSpeakerTTS` API's explicit language map contains English and Chinese, while V2 documentation describes six natively supported languages and directs V2 users to a separate notebook/MeloTTS-based flow. Do not assume that the V1 API shown supports all V2 languages or that language/style claims map identically to a chosen checkpoint. The repository documentation also notes its implementation builds on other projects (TTS, VITS, VITS2); evaluate their separate terms and the exact distributed assets. [1] [2] [3]

## References

[1]: https://github.com/myshell-ai/OpenVoice "OpenVoice repository README"
[2]: https://github.com/myshell-ai/OpenVoice/blob/main/docs/USAGE.md "OpenVoice usage guide"
[3]: https://github.com/myshell-ai/OpenVoice/blob/main/openvoice/api.py "OpenVoice Python API"
[4]: https://github.com/myshell-ai/OpenVoice/blob/main/LICENSE "OpenVoice MIT License"
[5]: https://github.com/myshell-ai/OpenVoice/blob/main/requirements.txt "OpenVoice Python requirements"
[6]: https://research.myshell.ai/open-voice "OpenVoice research site"
