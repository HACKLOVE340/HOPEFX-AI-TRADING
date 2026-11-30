# Hugging Face enhancements to the owner's presence page, by part

Status: RESEARCH RECORD, 2026-12-01. **Nothing is adopted.** Owner instruction 2026-12-01: improve each part of
the owner's page with Hugging Face models, datasets or Spaces, **as additions on top of the page, never replacing or
downgrading it**, each optional and off by default, pinned by sha256, fetched rather than committed, and adopted only
if it measurably improves that part. The page itself is staged unchanged (`STAGING_THE_OWNER_PAGE.md`).

## The deciding fact: almost no part of the page can be reached from outside

The staged page is byte-for-byte the owner's file (sha256 `e8a5b386…57b91`). On 2026-12-01 its module script was
read for every way an addition could reach it without editing it:

| Input surface | Present? | What it does |
|---|---|---|
| Query string, `URLSearchParams` | no | — |
| `location.hash` | one use | `q=auto` turns the frame-rate governor on under automation; a test hook, carries no content |
| `postMessage` / `message` listener | no | — |
| `localStorage` | write only | records the reviewer's decision text; never read back |
| `window.__*` | test hooks | `__DELAY_GLB` (delay a model load) and `__protoTestCardExpireS` (card expiry); no content |
| Data blocks | inline | `land-data`, `roster-data`, `skills-data`, `pages-data` and the `b64-*` models are `<script type="text/plain">` inside the page |
| DOM, same origin | **yes** | the frame is `allow-same-origin`, so the parent can read the page's DOM, e.g. the character's `figcaption` caption |

The globe, the houses, the residents, the cards and the character are three.js objects held in module scope. No
outside code can reach them. **Changing what any of them renders means editing the page, or injecting code into it,
and either one changes the owner's bytes.** That is the owner's call, not this record's. The one surface reachable
from outside is the DOM (captions, text). It can carry an addition that sits on top (voice), but not one that
changes a rendered 3D part.

## How candidates were checked

- Found on 2026-12-01 through the Hub API with generic queries ("earth texture", "image to 3d", "text-to-speech",
  "turn detection", "lip sync", …), then narrowed to established upstream repositories. Re-uploads, one-file forks and
  installers that the search also returned were not considered.
- **Licence**: read from each repository's own card metadata on the Hub. Only `onnx-community/silero-vad` ships a
  LICENSE file; its head reads "MIT License, Copyright (c) 2020-present Silero Team". Where the Hub repository
  re-hosts someone else's data, the original publisher's licence was **not** fetched and is marked UNVERIFIED.
- **Pin**: the sha256 is the Hub's LFS object id of the repository's largest weight or data file, at the commit
  given. Nothing was downloaded (5.3 GB free on the host), and nothing is committed or fetched by default.
- **Outcome**: *adopted* or *lost* would need a comparison that was actually run. None could be run, because no part
  has an attachment point (above) and voice has no baseline in the page. Every row is **unmeasured**, with its reason.

## One row per part

| Part (page source) | What the page has now | Candidates (repo @ commit · licence · pinned file · sha256) | Outcome |
|---|---|---|---|
| **Geospatial globe**, behind the scene (`m26_geo.js`, `m27_map.js`) | Natural Earth 1:110m land outlines (public domain, via world-atlas 2.0.2, ISC), simplified to ~0.8°, drawn onto a 1024×512 canvas texture, plus coastline and graticule lines. Events are MOCK fixtures. No elevation, no imagery. | 1. `datasets/sislaboratory/owm-earth-textures` @ `4d4fbffe5bd0` · `other`, "unrecorded" on its card, so the licence is **unknown** · `sources/EarthColorMap-80k.tif` (1,595,425,696 B) · `e1e7454b159f8668f144ded97a360ee1d14a094fdd3eda11795bd1fcafeba546`<br>2. `datasets/Major-TOM/Core-DEM` @ `4786b8bf0fd9` · `cc-by-sa-4.0` on the card (the Copernicus DEM's own licence at its publisher is UNVERIFIED; share-alike would bind derived textures) · `images/part_00989.parquet` (338,858,370 B) · `841592f6c1a32bb069626110916e417bad9e1719231d6663df1b9f0a72aa47a9`<br>3. `ibm-nasa-geospatial/Prithvi-EO-2.0-300M` @ `9eb1b1102806` · `apache-2.0` · `Prithvi_EO_V2_300M.pt` (1,326,658,396 B) · `faab2c8b776f0723f93431747603a7ec586a54fc45473613b4322c29752486e7`. An Earth-observation encoder: it would add analysis of real imagery (floods, burn scars), not a better-looking globe. | **Unmeasured.** The texture and line geometry are built inside the module, so a higher-detail texture or elevation would mean editing the page. Candidate 1 has an unknown licence and cannot be used as it stands. |
| **Houses and rooms** (`m6_houses.js`, `m6_rooms.js`, `m11_*`) | Procedural three.js houses (walls, roof, lit door) and room interiors. | 1. `microsoft/TRELLIS-image-large` @ `25e0d31ffbeb` · `mit` · `ckpts/slat_flow_img_dit_L_64l8p2_fp16.safetensors` (1,203,755,136 B) · `693fb2a58ad497bd222007301eeec49d14d60f8c12d2f2f00c221fa747b4c66c`. Image to GLB; needs a CUDA GPU, which this host does not have.<br>2. `stabilityai/stable-fast-3d`: the API answered 403 (gated). Licence and pin UNVERIFIED. | **Unmeasured.** No GPU to generate assets, and the houses are module objects, so a generated GLB could not be placed without editing the page. |
| **Residents and agents** (`m20_residents.js`, `m11_roster*.js`) | Articulated procedural figures; roster and skills from the embedded `roster-data` / `skills-data`. Activity is mock (REMAINING J-4). | None kept. "text to motion" returned only personal re-uploads with no licence. The upstream datasets these models train on (HumanML3D and AMASS) carry their own restrictive terms, which were not verified. | **Unmeasured**: no verified candidate; the residents are module objects. |
| **Cards** (`m28_cards.js`) | Glass panels whose text is in the page (mock or "Unavailable"). | None. The cards draw text the page already holds, and a model would only generate text, which directive 50 forbids presenting as measured. | **Not applicable.** No model can make a mock card truer; real cards need real routes (PORT_PLAN step 6). |
| **Character, expressions, lip-sync** (`p4_face.js`, `new_char.js`, the `b64-*` models) | Mixamo-derived Michelle / Xbot (private review only) and a procedural head. The page has **no morph targets** (`morphTarget` 0 hits) and **no visemes**; the mouth is a fixed line. There is no audio, so nothing to lip-sync to. | 1. `nvidia/Audio2Face-3D-v3.0` @ `b74132732fd9` · `nvidia-open-model-license` (an NVIDIA licence, terms not read in full here) · `network.onnx` (724,844,664 B) · `db47c2701ca849de443c9e9f25657210f829a74fc458ee6fed603a8a501253a8`. Audio to blendshape weights; needs a face with ARKit-style blendshapes, which these models do not have.<br>2. `CreativeHub008/FlashHead-LipSync-Lite` @ `872ad0720e34` · `mit` on the card, from a single-author repository · `flash_head_dit.gguf` (3,053,785,696 B) · `d399158438c6bec9d0edc497160d00e662e7ac15159bcb055746b53665c3a7b7`. Talking-head video, not 3D. | **Unmeasured.** No baseline, because the page has no speech audio and no blendshapes. Adding either means editing the page and a ship-licensed character (directive 19). |
| **Voice and turn-taking** (`speak()` in the page) | `speak()` shows a caption and waits; no audio, no microphone, no turn detection. | 1. TTS: `hexgrad/Kokoro-82M` @ `f3ff3571791e` · `apache-2.0` · `kokoro-v1_0.pth` (327,212,226 B) · `496dba118d1a58f5f3db2efc88dbdc216e0483fc89fe6e47ee1f2c53f18ad1e4`<br>2. STT: `openai/whisper-tiny` @ `169d4a4341b3` · `apache-2.0` (card) · `tf_model.h5` (151,253,960 B) · `4144af98f9f31730fd565591248e046f56a6adbe1461d7306339769e09ec8ed0`<br>3. VAD: `onnx-community/silero-vad` @ `e71cae966052` · MIT (LICENSE file read) · `onnx/model_bnb4.onnx` (2,243,039 B) · `e39b192962685cf99bfda19c272fd99837f1326fb8daa36a4be4ee0ac11ec50c`<br>4. Turn end: `pipecat-ai/smart-turn-v3` @ `f766f81d3cfd` · `bsd-2-clause` · `smart-turn-v3.1-gpu.onnx` (32,411,198 B) · `a32f7445d5076029472b6c9f7a71005df576ea19d5f929021200f535b962af84`<br>5. Turn end: `TEN-framework/TEN_Turn_Detection` @ `41845390a898` · `apache-2.0` on the card · 4 safetensors shards, e.g. `model-00002-of-00004.safetensors` (4,932,751,008 B) · `bddfa438eb53fbd10a57ce87bb040600168e114ea8639842e0426aaaf3e34c72`; an LLM-sized turn detector, too large for a browser | **Unmeasured. This is the one part with a real attachment point.** The parent can read the page's `figcaption` and speak it with a local TTS (1), off by default, without changing a byte. Turn-taking (3 with 4) needs the microphone, which is a consent and privacy decision (directive 23 and the camera consent work), and the page has no input that a recognised utterance could drive. Neither was built: speaking captions is new behaviour on a page the owner approved as silent, so it needs the owner's yes first. |

## For the owner to decide

1. **Any change to a rendered part (globe, houses, residents, character) needs an edit to the page.** Options:
   - (a) keep the page frozen and make no HF change to those parts;
   - (b) approve a new build of the page from `source/proto/` with an optional, off-by-default asset slot (for
     example a pinned globe texture). It gets a new sha256 pin and the old one is kept;
   - (c) approve script injection into the framed page, which changes what runs without changing the file. Not
     recommended: it defeats the byte pin as the control.
2. **Voice on top of captions** (Kokoro-82M, Apache-2.0): yes or no, and whether it may be on by default for the
   superadmin.
3. **Microphone turn-taking** (silero-vad + smart-turn-v3): only after the consent and retention design, like the
   camera.

Not done: no weights were downloaded, no Space was evaluated, no measurement was taken, and the original-publisher
licences for re-hosted data were not fetched.
