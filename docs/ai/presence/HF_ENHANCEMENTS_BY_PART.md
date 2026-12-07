# Hugging Face enhancements to the owner's presence page, by part

Status: MEASURED RECORD, 2026-12-01. It supersedes the morning's research-only record, which said nothing could be
adopted while the page was frozen. Owner decisions 2026-12-01 ("Yes, do it" and "go ahead with the Hugging Face
improvements"):

- edits go into new pinned versions built from the owner's source; the original (`e8a5b386…`) stays the fallback;
- for each part, search the Hub and give two or three candidates, each with its licence read at its source, pinned by
  sha256, fetched and never committed, and off by default;
- adopt a candidate only on a measured win, and record everything else as lost or unmeasured, honestly.

**Adopted: 2.**

- **Globe land data:** adopted into page **v3**, sha256
  `6103da015c614bb144da9bd28b105d0d3e37d805c1692f0d3a8b714a9d8ab8c9`, AI Core's default.
- **Kokoro-82M voice:** adopted in step 3 (`OWNER_PAGE_VOICE.md`), as an addition in the loader, off by default.

**Already in the app before today: 1.** smart-turn v3.2 turn detection.

Everything else is lost (failed the licence or a measurement) or unmeasured, each with its reason.

## Method

- Candidates were found through the Hub API with generic queries ("natural earth", "elevation", "nighttime lights",
  "land cover", "gdelt", "pbr materials", "image to 3d", "motion capture", "gaze estimation", "speech emotion
  recognition", "turn detection", "lip sync"…). The list was narrowed to upstream repositories; re-uploads with no
  licence were dropped.
- **Licence** comes from each repository's card. Where a repository re-hosts someone else's data, the licence was
  read from the original publisher as quoted in the repository's LICENSE (Natural Earth). Where it could not be read,
  the row says UNVERIFIED.
- **Pin** is the Hub's LFS sha256 of the file that would be used, at the commit named.
- **Metric** was fixed for each part before anything was fetched. Nothing was measured on a GPU: there is none here.
  A candidate that needs a GPU is unmeasured, not lost.

## One row per part

| Part (page source) | Metric fixed first | Candidates (repo @ commit · licence · pinned file · sha256) | Outcome and numbers |
|---|---|---|---|
| **Globe and world map: land** (`m26_geo.js` `landTexture`, `m27_map.js`) | IoU of the land mask against Natural Earth **1:10m** on a 2048×1024 equirectangular grid (whole globe, and \|lat\| ≤ 60), rendered **the way the page renders it** (each ring its own even-odd canvas path, unioned; `proto.script.js:927-928`), plus the size of the embedded block | 1. `datasets/yuiseki/natural-earth` @ `efdd0668c57c` · **public domain** (Natural Earth terms of use, quoted from naturalearthdata.com in the dataset's LICENSE) · `ne_110m_land.parquet` (62,563 B) · `193cbb273ab2b3c4e21d2de66e669bc45f0f753fdb02553cec2bcc02f6bbac0b`<br>2. same repo · `ne_50m_land.parquet` (423,963 B) · `53cc63aab1a6f6cb5c66cc5a688e3733d0ee94f9689b894f973a6cf6a2480395`<br>3. reference only: same repo · `ne_10m_land.parquet` (3,499,282 B) · `f3efd1407623919e2594f8f37e21a6b9c59232791956ed5b32871a97176b5a35` | **ADOPTED (1), in v3.** The page as built scores IoU **0.8185** (globe) / **0.9442** (\|lat\| ≤ 60), 31,235 B. Its data has 7 rings that jump across the antimeridian, which the page's fill paints as a stripe near 72°N and a false line near the equator, and it stops at −85.5°, leaving a hole at the south pole. Candidate 1, unsimplified in the page's own half-degree format: **0.9511 / 0.9554**, 38,744 B (+7.5 KB), with no code change and no stripes (its one remaining "jump" is Antarctica's closing edge along −90°, harmless). v3 is built at build time from the pinned file, which is not committed (`overlay-v3/seams.json`).<br>Candidate 2 at 0.1° on a tenth-degree grid scores **0.9682 / 0.9680** but is 136,001 B (4.4× the original) and needs one decode seam in the script: **measured better, not adopted** (size and code cost; the owner's call). At 0.25° and 0.5° on the half-degree grid it scores 0.9534 and 0.9442, no better than candidate 1 for more bytes: **lost**.<br>Both the page and the candidates fill the Caspian, because the page draws no holes; not changed.<br>Evidence: `owner-page-hf-2026-12-01/globe-land-iou.json`, `globe-land-vs-10m.png`; script `docs/ai/presence/hf/globe_land_eval.py` |
| **Globe: elevation, night lights, land cover** | none could be fixed: the page's globe has no relief, night or land-cover layer to compare | 1. `datasets/faviolc/hku-viirs-nighttime-lights-global` @ `1b75d3c86fb1` · cc-by-4.0 (card) · yearly archives of 1.7 to 2.8 GB each (89.9 GB total), e.g. `raw/1992/1992.zip` · `a824ee47064b…`<br>2. `datasets/Upabjojr/elevation-data-ASTER-compressed-retiled` @ `953a63f13d29` · apache-2.0 on the card (ASTER GDEM's own terms at NASA/METI: UNVERIFIED) · the listing returned no files<br>3. land cover: `datasets/ivarvdspoel/ez_landcover` · apache-2.0 (card); the alternatives are cc-by-nc-sa (LandCover.ai, DeepGlobe re-uploads) and are refused for a commercial platform | **UNMEASURED.** Each would be a new layer, not a better version of an existing one. Night lights alone exceed the disk budget here (1.2 GB above the 4 GB floor). Adding a layer needs the owner's design, so none was added. |
| **Globe: geo events** | events from a live source vs none | 1. `datasets/openalphalab/gdelt-news` · no licence on the card · GDELT's own terms UNVERIFIED<br>2. `datasets/alerterra/geopolitical_risk_events` · "other" | **LOST on licence** (no readable licence on the Hub). The platform's own route `/api/news/geopolitical/events` is the right source. v2 reads it, and on 2026-12-01 it returned only its static fallback, so the globe says so. A dataset snapshot would be a mock with a date, not a feed. |
| **Houses, rooms and environment** (`m6_houses.js`, `m6_rooms.js`, `m11_*`) | an image or texture metric needs a generated asset; none could be generated here | 1. `microsoft/TRELLIS-image-large` @ `25e0d31ffbeb` · MIT · `ckpts/slat_flow_img_dit_L_64l8p2_fp16.safetensors` (1,203,755,136 B) · `693fb2a58ad497bd222007301eeec49d14d60f8c12d2f2f00c221fa747b4c66c`: image to 3D, CUDA only<br>2. `stabilityai/stable-fast-3d`: the API answered **403 (gated)**; licence and pin UNVERIFIED<br>3. PBR materials: `datasets/CGAxis/cgaxis-pbr-materials-sample` @ `d60d99a35693` · `cgaxis-ai-data-eval-license` (evaluation only) | 1: **UNMEASURED** (no GPU). 2: **UNVERIFIED** (gated). 3: **LOST on licence** (evaluation-only terms cannot ship). No CC0 PBR set was found on the Hub in this pass. |
| **Residents and agents** (`m20_residents.js`) | gait and idle naturalness need motion clips to retarget; none could be fetched with a usable licence | 1. `datasets/human-motion-capture/OmniHuMo` @ `733452904b5c` · **gated**, no licence on the card<br>2. `datasets/nekomata-project/motion-capture-data` · "other"<br>3. text-to-motion: the search returned only re-uploads with no licence (HumanML3D and AMASS carry their own restrictive terms, not verified here) | **LOST on licence / UNMEASURED.** In v2 the residents are the one registered HOPEFX agent anyway (plugin agents hidden), so there is little to animate. |
| **Cards** (`m28_cards.js`) | none: a card shows a measured value or "Unavailable: <why>" | 1. `sshleifer/distilbart-cnn-6-6` @ `d2fde4ca965b` · apache-2.0 · `rust_model.ot` (665,911,930 B) · `fd1513a7c450cd27838c1d383f1223e73d496ca15180a8dd07bada39da46d1a1` (summarisation)<br>2. small chart models: none found that draw from data rather than describe images | **NOT APPLICABLE.** A summary is generated text, and directive 50 forbids presenting generated text as a measurement. The cards' honest content is the reading itself, which v2 already shows. |
| **Character: expressions, blendshapes, lip-sync, gaze** (`p4_face.js`, `new_char.js`, the `b64-*` models) | lip-sync error and expression accuracy need a face with morph targets; the page's models have **none** (`morphTarget`: 0 occurrences) | 1. `nvidia/Audio2Face-3D-v3.0` @ `b74132732fd9` · `nvidia-open-model-license` (not read in full) · `network.onnx` (724,844,664 B) · `db47c2701ca849de443c9e9f25657210f829a74fc458ee6fed603a8a501253a8`: audio to ARKit blendshape weights<br>2. `CreativeHub008/FlashHead-LipSync-Lite` @ `872ad0720e34` · MIT (card, single author) · `flash_head_dit.gguf` (3,053,785,696 B) · `d399158438c6…`: 2D talking-head video, not 3D<br>3. gaze: `akgulburak/gaze-estimation-diversity` · cc-by-nc-sa-4.0 | 1: **UNMEASURED.** There is no blendshape target, and the character models are Mixamo-derived (private review only, directive 19); a ship-licensed model with ARKit blendshapes comes first. 2: **NOT APPLICABLE** (2D video, not a 3D face). 3: **LOST on licence** (non-commercial). |
| **Voice: TTS, STT, prosody and emotion** (`speak()`, captions) | TTS: synthesis speed on this CPU and correct playback in the app. STT: none, because the page takes no spoken input | 1. TTS `hexgrad/Kokoro-82M` via `onnx-community/Kokoro-82M-v1.0-ONNX` @ `1939ad2a8e41` · Apache-2.0 · `onnx/model_quantized.onnx` (92,361,116 B) · `fbae9257e1e05ffc727e951ef9b9c98418e6d79f1c9b6b13bd59f5c9028a1478`<br>2. STT `openai/whisper-tiny` @ `169d4a4341b3` · apache-2.0 (card) · `tf_model.h5` · `4144af98f9f3…`<br>3. emotion `speechbrain/emotion-recognition-wav2vec2-IEMOCAP` @ `117a9c3dff08` · apache-2.0 · `wav2vec2.ckpt` (377,575,130 B) · `b6db170a487b2912cfe10359fad40dbb7563120656f26f47c521b1c7e578bdd0` | 1: **ADOPTED** (step 3, `OWNER_PAGE_VOICE.md`): load 1.07 s, real-time factor 0.33 to 0.47 on CPU; in the app, 4 captions led to 4 speak requests and 2 played (2 were superseded). Off by default. Its phonemizer, espeak-ng, is GPL-3.0, recorded for the owner. 2: **NOT APPLICABLE** to the page, which has no microphone input. 3: **UNMEASURED.** It recognises emotion; it does not produce it, and Kokoro exposes no emotion control to drive. |
| **Turn-taking** (app side: `hub/smartTurn.ts`, `hub/vad.ts`) | end-of-turn accuracy on labelled clips | 1. `pipecat-ai/smart-turn-v3` @ `f766f81d3cfd` · BSD-2-Clause · `smart-turn-v3.2-cpu.onnx` (8,679,182 B) · `2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f`<br>2. `onnx-community/silero-vad` @ `e71cae966052` · MIT (LICENSE file read) · `onnx/model_bnb4.onnx` · `e39b192962685cf99bfda19c272fd99837f1326fb8daa36a4be4ee0ac11ec50c`<br>3. `TEN-framework/TEN_Turn_Detection` @ `41845390a898` · apache-2.0 (card) · four safetensors shards of about 4.9 GB | 1: **ALREADY ADOPTED in the app before today:** 92.4% against the silence rule's 50.4% on 3,153 labelled clips (`docs/audit/evidence/smart-turn-v3.2-test-shard-2026-11-30.json`). The Kokoro voice uses the same voice lease, so the existing barge-in applies to it. 2: **NOT ADOPTED.** The app's barge-in is an energy detector because the Silero licence question is still open (GATE_A §7); not re-decided here. 3: **UNMEASURED** (an LLM-sized model, over the disk budget). |

## For the owner

1. **Globe at 1:50m.** It measured better again (IoU 0.968 against 0.951), but costs 136 KB in the page and one decode
   seam. Yes or no?
2. **The phonemizer's licence.** espeak-ng (GPL-3.0) is in the voice path; decide before any distribution.
3. **Facial expressions and lip-sync** wait on a ship-licensed character with blendshapes (directive 19).
4. **New globe layers** (relief, night lights, land cover) are additions to the design, so they need your design call.

Not done: nothing was measured on a GPU, no Space was evaluated, and STT round-trip accuracy was not run because the
page has no spoken input.
