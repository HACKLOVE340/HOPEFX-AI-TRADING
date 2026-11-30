# Turn-taking: open references, corpora and models (2026-11-30)

Research only; nothing installed or measured. [P] = primary source read. [S] = read via the review in [S4], not the cited work itself. UNVERIFIED = not read.

Owner decisions (2026-11-30): adopt smart-turn and Silero, measured first. The reference is published papers plus the owner's consented sessions. CANDOR is optional. Audio retention is an owner setting.

## 1. Published human timing (figures in published-turn-timing.json)

**Levinson & Torreira 2015** [S4] (CC BY, read): ADOPT.
- Gaps are about 200 ms; production latency is over 600 ms.
- The bulk of transitions fall between -100 and 500 ms.
- Switchboard re-analysis (348 conversations, about 38 h):
  - Between-overlaps make up 30.1% of floor transfers.
  - Between-overlap duration: median 205 ms, p75 374 ms.
  - In Table 2, 73% of overlaps are backchannels or agreement.
- Perception threshold of 120 ms (citing Heldner 2011) [S].
- Gaps of 600 ms or more invite "unwelcome" inferences [S].

**Stivers et al. 2009** [S]: means 7–468 ms, modes 0–200 ms, across 10 languages. ADOPT as secondary; the primary is unread (PNAS 403).

**Heldner & Edlund 2010** [S]: ADOPT as secondary.
- 51–55% of transitions are under 200 ms.
- 70–82% are under 500 ms.
- About 60% are gaps and 40% overlaps.

**Poppe et al. 2011**: UNVERIFIED. Use as a principle only: badly timed backchannels are worse than none.

**Suggested evaluation band:**
- Reply gaps between -100 and 500 ms.
- Flag replies over 600 ms.
- Overlap share compared against 30.1% and about 40%.

## 2. Corpora

| Corpus | Licence | Decision |
|---|---|---|
| AMI, ICSI, SBC | UNVERIFIED (hosts unreachable / 404) | learn-only |
| Switchboard/Fisher | LDC, paid | do-not-adopt unless licensed |
| DailyTalk | contradictory (CC-BY-SA academic vs MIT) | do-not-adopt; scripted |
| Common Voice | — | do-not-adopt; read speech |
| smart-turn data v3.2 | CC BY 4.0 | learn-only; test split |
| otoSpeech full-duplex (HF, gated) | CC BY 4.0 tag | learn-only; request access |
| CANDOR | v2.2; evaluation allowed | optional |

## 3. Models

| Model | Licence | Decision |
|---|---|---|
| Silero VAD | MIT (LICENSE file) | ADOPT, measure first |
| pipecat smart-turn v3.2 | BSD-2; vendor reports 92.63% accuracy, n=31,527 | ADOPT, measure first |
| TEN VAD / TEN Turn Detection | Apache plus non-compete / no end-user devices | do-not-adopt |
| LiveKit turn-detector | framework-locked model licence | do-not-adopt (updates R-95) |
| VAP | MIT code; trained on restricted corpora | learn-only |
| Moshi | MIT/Apache code, CC-BY weights; 7B, GPU | learn-only |

## 4. Own consented reference

- Timing segments are recorded by default. Raw audio is opt-in.
- Consent is per purpose, stored and revocable.
- Storage stays outside git.
- Only aggregates are exported, with minimum cell sizes.
- Results are reported as "our sessions, n=…", never as a human norm.

## 5. Architecture

- `SpeechDetector` interface: Silero first, with the energy detector as fallback.
- Barge-in only through the R-91 lease plus TTS abort.
- A burst that smart-turn marks incomplete counts as a backchannel, not an interrupt.
- The reply starts on "complete", with a max-silence fallback.
- Presence backchannels are rate-capped.
- The recorder records a `kind` for each turn.
- Metrics:
  - gap quantiles and in-band share;
  - overlap share;
  - false and missed barge-ins;
  - stop latency;
  - smart-turn precision and recall on our labelled clips;
  - an A/B against push-to-talk.

## 6. Hugging Face (cards and licence fields read)

- **Turn-taking:** smart-turn-v3 and silero-vad: adopt. livekit/turn-detector: do-not-adopt. otoSpeech: request access. candor-turntaking-annotations: do-not-adopt (derived from CANDOR, which forbids redistribution).
- **TTS / ASR:** Kokoro-82M (apache-2.0) and Moonshine (mit) are candidates. Piper voices are licensed per voice.
- **Face:** NVIDIA Audio2Face-3D is learn-only until its licence is read. Wav2Lip: do-not-adopt.
- **Trading:** the HF mirrors are unofficial broker data. Prefer licensed feeds plus FRED/ALFRED vintages. The owner nonetheless chose "use everywhere" on 2026-11-30, accepting the risk.

## Still unread

- Stivers and Heldner & Edlund primary texts.
- Poppe 2011.
- AMI, ICSI and SBC licences.
- ricky0123/vad licence.
- NVIDIA Open Model License text.

## Sources

S4 is https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2015.00731/full. The full source list is in the research report of 2026-11-30: pnas.org S1; GitHub repos for smart-turn, silero-vad, TEN, LiveKit, VAP and Moshi; HF cards.
