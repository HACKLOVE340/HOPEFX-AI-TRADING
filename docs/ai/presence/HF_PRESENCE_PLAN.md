# Hugging Face plan for the presence (rebuilt 2026-12-01)

What the presence still lacks, and which open models could supply it. Rules for
every row: read the licence at the original source (URL, date, sha256 of the
text), commercially clean licences only (a custom licence is recorded and left
off), record the model through `ai/discovery` and
`docs/audit/evidence/hf-adoption/licence-intake-*.toml`, pin it by sha256, fetch
it and never commit it, keep it optional, off by default and with no network at
import time, and adopt it only if it measures better than the incumbent on a
stated held-out set. "Lost" and "UNMEASURED" are valid outcomes, and no figure
in this file is invented.

## Landed already (evidence in `docs/audit/evidence/hf-adoption/`)

| Item | Model | Outcome |
|---|---|---|
| 3 | protectai/deberta-v3-base-prompt-injection-v2 | extra warning beside `scan()`; `injection-eval-2026-11-30.json` |
| 4 | Qwen/Qwen3Guard-Gen-0.6B | optional chat-safety classifier; `chat-safety-eval-2026-11-30.json` |
| 5 | unitary/toxic-bert | **lost** to the Davidson TF-IDF provider; off (`toxicity-eval-2026-11-30.json`) |
| 8 | mrm8488 distilroberta financial sentiment | `market_mood` at weight 0 (`fin-sentiment-eval-2026-11-30.json`) |
| 9 | Qwen/Qwen3-4B-GGUF | pinned fetch plus Ollama import, stub-tested only |
| 12 | nvidia/Audio2Face-3D-v3.0 | licence needs review; off (`audio2face-licence-2026-11-30.toml`) |
| 13–15 | eval packs, smolagents bridge, Hub licence metadata | landed |
| turn-taking | pipecat-ai smart-turn v3.2 | measured, in the browser plus a server fallback (commits de1eccc2c, b5f2a2ce0, 2f23c61a4) |

2026-12-07, `claude/hf-adoption-3` (from main, tests rerun with the model cache
empty and nothing downloaded): the GLiNER2-PII filter (lost on false positives,
off), RT-DETR r18 detection ahead of yolox_nano (registered only when its pinned
files are cached; skipped with a reason otherwise), market_mood scored off the
event loop and only for returned articles, the market_mood label on the news page,
and Florence-2 OCR (lost on latency, off) are landed from `claude/hf-adoption-2`.

Still not landed: the xLAM eval. `claude/hf-adoption-2` (2f00d568f) records the
owner accepting xLAM's gated terms on 2026-11-30, but the intake on main
(`licence-intake-2026-11-30.toml`) says `needs-review` / `unsuitable` and nothing
on main records the acceptance, so it waits for the owner. The Qwen3Guard chat
warning and the TimesFM vol peer were not on `claude/hf-adoption-2`'s unmerged
commits either. TimesFM was last blocked by the coverage-gate timeout. The fix for
that, a479a28b0, is on `claude/totp-single-use` and not on brave-hamilton.

## Remaining gaps: all UNMEASURED as of 2026-12-01

No licence below has been read at source in this session, and nothing has been
fetched or measured. Each row is the next thing to do, not a result.

| Gap | Incumbent | Candidate family to evaluate | Measure on (held out) |
|---|---|---|---|
| STT | browser Web Speech (no local model) | Whisper-family small/turbo ONNX; Moonshine | word error rate on a recorded owner-consented set, plus latency on CPU |
| TTS | browser speech synthesis / cloud voice under the voice lease (R-45, R-91) | Kokoro-82M; Piper voices | blind preference (ai/evals/human.py), real-time factor |
| Tone / prosody / emotion | none (head mode from measurements only) | speech-emotion classifiers (wav2vec2/emotion2vec family) | macro-F1 on a public held-out set. Output may only label, never drive a mood (no settable mood) |
| Visemes / lip-sync | speech-bus amplitude → 5 VRM visemes | phoneme-level aligners (wav2vec2 phoneme CTC) | viseme-timing error vs hand-labelled frames |
| Face / landmarks / gaze | mediapipe face_mesh (accuracy UNMEASURED) | same or a newer landmark model | NME on a held-out landmark set; consent design first |
| Reactions / VRM expressions | `chooseHeadMode` (measured inputs) | none needed: driven by measurements | — |
| Small local LLM | Qwen3-4B GGUF (stub-tested) | Qwen3-1.7B, SmolLM3-3B | retrieval-QA eval (`ai/evals/memory_eval.py`) vs the BM25 fallback |
