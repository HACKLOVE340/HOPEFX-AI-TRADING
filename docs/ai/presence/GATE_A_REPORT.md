# AI Presence programme — Gate A report (2026-11-29)

Gate A: repository audit, reference research, architecture. **No production code
was changed.** Branch `claude/presence-gate-a` from `origin/claude/brave-hamilton-f9ih9s`
@ `36d87ebb0`. Companion: [`REFERENCE_MATRIX_91.md`](REFERENCE_MATRIX_91.md).

Inputs read: CLAUDE.md, `docs/ai/AI_PRESENCE_ACTUAL.md`, ADR 0061 (superseded by ADR 0066), ADR 0066 (accepted),
the owner's presence specification (DOC3, relayed 2026-11-29),
`docs/ai/research/2026-11-13/AVATAR_ASSET_AND_TOOLING_EVALUATION.md`, the 91
`audit/reference-NN.md`, the 91 original 2026-10-17 research records,
`audit/R44_R91_PROMOTION_DECISIONS_2026-10-31.md`, `audit/R91_VOICE_PLAYBACK_OWNERSHIP.md`,
`docs/ai/research/REFERENCE_REGISTER_91.md`, and the code cited below. Owner
directives and ADRs 0022/0059/0060 were read through CLAUDE.md's summaries and the
records that cite them; anything not quoted from a file here is labelled.

**Pass 2 (2026-11-29):** every one of the 91 references was reviewed on its own
(`research/R01-R23.md` … `research/R70-R91.md`); decisions, ADR status and code facts
below are updated from that pass. The owner's specification (DOC3) and the owner's
91-reference research are the inputs this gate builds on; where a row's decision moved,
the batch gives the evidence, and the original record's recommendation is kept verbatim
in the matrix.

## 0. Settled by the owner (coordinator message, 2026-11-29)

- **Colour:** presence and AI Core keep the **blue-indigo** tokens (`--holo`,
  `--holo-bright`, AI surface palette). The directive's "dark gold" is not used.
  Trading stays gold, chat stays brass.
- **Audience:** **superadmin only** (`PRESENCE_ROLE: Final = "superadmin"`,
  `api/ai_presence_signals.py:34`). Widening it is a separate future owner decision.
  Everything below is designed for one audience.

These are recorded as decided, not as open conflicts.

## 1. Repository audit — presence and what it touches

Evidence levels: *designed* (doc only) · *implemented* (code exists) · *tested*
(a test I ran passed) · *verified* (runtime/browser/device evidence). Nothing here is
*verified*: no browser, GPU, device, screen reader or provider was exercised.

Commands run in this gate (results are this gate's measurements):

- `npx vitest run` over 13 presence/voice files (`the_head_has_modes`,
  `the_head_everywhere_hears_the_voice`, `useVoice`, `voicePlayback`,
  `presence_signals_reach_the_face`, `presence_core`, `hub_live_presence_3d`,
  `presence_layout_switch`, `presence_state`, `presence_vision_live_reaches_the_face`,
  `presence_silent_stop_releases_the_mic`, `the_presence_is_summoned_not_ambient`,
  `presence_greeting_is_true`) → **13 files, 157 tests passed** (jsdom; canvas
  `getContext` not implemented, so drawing is not tested).
- `pytest --noconftest tests/unit/test_ai_presence_signals.py test_agent_registry.py
  test_chat_agent_is_governed.py test_tool_bus_records_handler_failures.py` (py3.11
  local-CI venv) → **72 passed**.

| Capability | Where | Level | How I know |
|---|---|---|---|
| Presence signals API (refusals, latest event, vision, learning loop, risk; absent ≠ zero) | `api/ai_presence_signals.py` | tested | pytest above |
| Superadmin-only visibility | `PRESENCE_ROLE` `api/ai_presence_signals.py:34,187` | tested (route) | pytest above; frontend gating not browser-checked |
| 11 head modes chosen from measurements | `frontend/src/hub/headModes.ts:64-74,127` | tested | `the_head_has_modes` |
| No `setMode`; `force` exists only for the review surface and says so in its reason | `headModes.ts:120-134`; only caller passing it is `PresenceCore.tsx:800` via `forceMode` prop, and **no non-test caller sets `forceMode=`** (grep) | implemented, traced | grep of `frontend/src` |
| Signals reach the face; vision-live reaches the face | `hub/presenceSignals.ts`, `PresenceCore.tsx` | tested | vitest above |
| Speech bus (one frame: utterance, progress, speaking) | `frontend/src/hub/speechBus.ts` | tested | `the_head_everywhere_hears_the_voice` |
| Playback arbiter (lease) | `frontend/src/hub/voicePlayback.ts`; used by `useVoice.ts:20` and `components/ai/GovernedActionPanel.tsx` | tested (unit) | `voicePlayback.test.ts` |
| Voice in: Web Speech STT + server STT, push-to-talk, mic release | `frontend/src/hooks/useVoice.ts` | tested (mocked) | `useVoice`, `presence_silent_stop_releases_the_mic` |
| Voice out: browser TTS + cloud TTS audio element | `useVoice.ts` | tested (mocked) | `useVoice` |
| 3D figure (primitive Three.js/R3F, WebGL fallback) | `hub/LivePresence3D.tsx`, `AIHubThreeScene.tsx` | tested (fallback only) | `hub_live_presence_3d` (file states drawing is checked "in a real browser", not here) |
| Static illustrated stage + hotspots | `hub/PresencePicture.tsx`, `PresenceStage.tsx` | tested | vitest; AI_PRESENCE_ACTUAL.md |
| Stage / Command-centre layout switch | `lib/presenceLayout.ts` | tested | `presence_layout_switch` |
| Reduced motion | `usePrefersReducedMotion.ts`, `a11yMotion.ts`, `index.css` | implemented | records R-14; not run here |
| Chat agent governed by registry, read-only tools | `ai/agent/specs/chat.py`, `ai/agent/registry.py` | tested | pytest above |
| ToolBus records handler failures | `ai/tools/bus.py` | tested | pytest above |
| **Presence AgentSpec / non-financial actions (directive 15)** | — | **not built** | `ai/agent/specs/` contains only `chat.py` |
| **Full-duplex / realtime voice, barge-in** | — | **not built** | no realtime transport in `useVoice.ts`; R-08/R-09 records |
| **Lip sync driven by audio** | — | **not built** | jaw follows the speech bus character position, not phonemes |
| **Camera consent** | `components/intelligence/VisualIntelligenceWorkspaces.tsx:156-161` | **defect, open** | `consider(summary, { consented: true })` still hard-coded; owner-flagged |
| Rigged character | — | **not built**; decided by ADR 0066 (accepted 2026-11-27): a rigged character replaces the artwork, CC0 VRM first (directive 55), built-in 3D figure as fallback | ADR 0066, OWNER_DIRECTIVES 44/55 |
| Perception providers in this deployment | `ai/perception` registry | empty by default | CLAUDE.md; signals `vision` block |

### R-91 playback ownership — what it guarantees, what is missing

Guarantees (from `hub/voicePlayback.ts` and `useVoice.ts:542-600`, unit-tested):
one page-wide owner; a claim synchronously cancels the previous owner; a lease may
publish or release only while current, so late provider responses and media events
cannot reclaim playback; `stopVoicePlayback` only stops when the caller owns it;
a broken owner's cancel cannot block the next voice.

Missing:
1. **Barge-in** — nothing stops playback when the user starts speaking; opening the
   mic does not claim/stop the lease.
2. **Provider-side cancel** — an issued cloud TTS request is not aborted (the R-91
   record says so); cost is still incurred.
3. **Device change** — no `devicechange` listener anywhere in `frontend/src`; output
   or mic loss mid-utterance is unhandled.
4. **Duplicate prevention** — two claims of the *same* text are two utterances; there
   is no idempotency on (turn id, text).
5. **Cross-tab** — the lease is a module singleton; two tabs can speak at once.
6. **Bypass risk** — pass 2 (R24-R46) grepped `hub/reference.ts`: no `AudioContext`,
   `new Audio` or `speechSynthesis`; `hub/voiceLevel.ts` taps the lease-owned element.
   Media outside speech (`VizMarks` video, `PresenceStage` screen video) does not hold
   the lease (R70-R91 §4). An audio call-site enumeration test is still Gate B.

**Confirmed code facts (read 2026-11-29):**
- `publishSpeech(next: SpeechFrame)` (`frontend/src/hub/speechBus.ts:101`) takes **no
  owner or lease argument**; any module can publish a speaking frame. Bus gating is by
  convention only.
- The TTS request `voiceApi.tts` (`frontend/src/hooks/useApi.ts:2152-2153`) passes **no
  `AbortSignal`**; a lease loss cannot cancel the in-flight request.
- `api/voice.py` checks only authentication and the per-user AI quota
  (`ai_quota(feature="voice")`, lines 115/160): **no role check (`PRESENCE_ROLE`) and no
  egress-policy check** before a hosted TTS/STT call.

**R-91 stays the single voice owner** (pass-2 decision: adopt, keep and extend the
native lease in `frontend/src/hub/voicePlayback.ts`).

**Doc drift found:** `docs/ai/research/2026-10-17/voice-playback-ownership.md` and
`audit/R91_VOICE_PLAYBACK_OWNERSHIP.md` name `frontend/src/hooks/playbackOwnership.ts`
and `src/test/voice_speech_ownership.test.ts`. Neither exists on this branch; the
lease lives at `frontend/src/hub/voicePlayback.ts` with `src/test/voicePlayback.test.ts`
(git: `playbackOwnership.ts` only ever appeared in commit `1a9857191` on another line).

### Register / master-spec search

- `HOPEFX_MASTER_PROJECT_REGISTER.md`: **exists in git, not on this base.** Path
  `docs/HOPEFX_MASTER_PROJECT_REGISTER.md`, last touched `63c0e2aef` (2026-11-28) on the
  arena lineage (`origin/arena/366e09af-hopefx-ai-trading`, worktree `w-arenamerge`).
  Not read in this gate. Here `docs/ai/MASTER_OUTSTANDING.md` is the register.
- `HOPEFX_ARCHITECTURE_MASTER_SPEC_PART_*.md`: **not found** in any branch's history
  (`git log --all` over `*ARCHITECTURE_MASTER_SPEC_PART*` returns nothing).

### Stale documents found (not edited here — the merge is the coordinator's)

- `docs/ai/research/REFERENCE_REGISTER_91.md` says "Local research records present: 0 of 91";
  all 91 exist since `be78f2de1`. It is generated by `scripts/ai_reference_audit.py` —
  regenerate, do not hand-edit.
- `audit/reference-01..43.md` each say their local record is missing; it is present.
- The R-91 path drift above.

## 2. External research beyond the 91 (WebSearch, 2026-11-29)

Each line says what was retrieved. Search-result summaries are secondary; nothing
below was fetched as a primary document except where a primary URL is named.
Anything else in this section is **training knowledge (to June 2026), not retrieved**.

| Topic | Finding | Source / status |
|---|---|---|
| Full-duplex speech model | Kyutai **Moshi**: always-listening full-duplex; 160 ms theoretical, ~200 ms practical on an L4 GPU; code Apache-2.0, weights CC-BY-4.0 (paper text CC BY-NC-SA). Needs a GPU host. | Retrieved (search): arxiv.org/abs/2410.00037, github.com/kyutai-labs/moshi README |
| Turn-taking | **Pipecat Smart Turn** — audio-native end-of-turn classifier, BSD-2, ~65 ms CPU inference; one cited comparison 58.9 % recall / 68.4 % precision. VAD-only end-pointing misjudges pauses. | Retrieved (search): github.com/pipecat-ai/smart-turn; ai.engineer talk page |
| VAD | **Silero VAD** runs in browser via ONNX Runtime Web (`@ricky0123/vad-web`). **Licence conflict**: README says MIT, a badge says CC BY-NC 4.0. Must be resolved before use. | Retrieved (search): pypi silero-vad, github snakers4 mirrors |
| Hosted native-audio | **Gemini Live** native audio: server-side interruption event, barge-in in noise; GA model id reported as `gemini-live-2.5-flash-native-audio`. Same pattern as OpenAI Realtime (R-08). | Retrieved (search): cloud.google.com Vertex Live API docs |
| Browser talking head | **TalkingHead** (met4citizen): Three.js avatar with real-time lip sync. **Licence not confirmed** by search; must read LICENSE. | Retrieved (search) — licence Not retrieved |
| Avatar format | **VRM** (glTF 2.0 humanoid, VRM 1.0 2022, Khronos collaboration 2024); per-model licence metadata in the file (VRM Public License). `@pixiv/three-vrm` for three.js. Fits ADR 0066 (CC0 VRM first): a licence travels with each model. | Retrieved (search): vrm.dev, khronos.org news |
| Real-time transport | LiveKit (R-09/R-30) remains the reference WebRTC substrate; docs.livekit.io blocked by proxy earlier. | Not retrieved — blocked |
| HCI: agent "thinking" displays, mixed-initiative principles (Horvitz 1999), Microsoft HAX guidelines | Show capability and uncertainty; make dismissal cheap; never fake activity. | Training knowledge, not retrieved |
| Accessibility for avatars | WCAG 2.2 SC 2.2.2 (pause/stop/hide), 2.3.3, 1.2.x captions for speech, 4.1.3 status messages; a non-avatar text equivalent is required. | WCAG covered by R-12/R-81 records; specific SC mapping is training knowledge |
| Memory | No new external system needed; AI Core memory (`ai/memory`, governance repair 2026-10-05) is the source of truth. Letta/Zep-style agent memory: training knowledge only. | Not retrieved |

**What the 91 miss:** (1) a turn-taking/end-of-turn model separate from VAD;
(2) an open full-duplex model option (Moshi) as an alternative to hosted realtime;
(3) an avatar *format* that carries its own licence (VRM), which directly answers
the Mixamo-licensing problem ADR 0066 inherits from 0061; (4) browser lip-sync libraries that run on
the existing Three.js stack (TalkingHead-type), instead of the server video models
in R-32..R-34 that the records already reject.

## 3. Capability comparison and gap analysis

Reasons for the matrix decisions, by family:

- **A. Agent platforms / orchestration (R-01–R-05, R-17, R-19, R-53–R-63):** learn-only
  or do-not-adopt. AI Core, `ai/agent/registry.py`, `ai/agent/loop.py`, ToolBus are the
  authority; a second runtime would be a competing core (owner rule 4). R-61 MCP
  and R-64 OTel GenAI are adopt-optional *conventions* already partly native.
- **B. Hosted digital humans (R-07, R-22–R-29):** all **learn-only** after pass 2.
  ADR 0066 makes the face a local rigged VRM character with a local fallback chain, so
  a hosted video human (D-ID R-07/R-22, HeyGen R-24, Tavus R-25) is not on the path, and
  vendor streams would bypass the R-91 lease; directive 43 keeps hosted AI local-only
  until counsel reads vendor terms. MetaHuman (R-27) and NVIDIA ACE (R-26) learn-only
  (Unreal/GPU, royalty above US$1m); Inworld/Convai learn-only (character platforms
  carry their own brain).
- **C. Voice (R-08, R-09, R-30, R-31, R-36–R-45, R-91):** Web Speech, getUserMedia,
  HTMLMediaElement, Web Audio, the R-91 lease: **adopt** (already native). Realtime
  transports (R-08/R-37 OpenAI, R-09/R-30 LiveKit), Whisper, ElevenLabs, Piper:
  adopt-optional. Coqui learn-only (XTTS weights non-commercial); OpenVoice learn-only
  (voice cloning — consent risk); R-44 learn-only.
- **D. Lip sync / talking video (R-32–R-35):** Wav2Lip and SadTalker do-not-adopt (no
  licence; unmaintained since 2023); MuseTalk learn-only (weights' commercial status
  disputed by its own NOTICE); Rhubarb learn-only (batch).
- **E. 3D / spatial (R-11, R-46–R-52, R-84):** Three.js (R-11, R-46) and R3F (R-47)
  adopt (native, pinned); Khronos WebGL practices (R-84) adopt-optional (context-loss
  fallback open); Babylon and Hubs do-not-adopt; WebGPU/WebXR/Theatre learn-only.
- **F. Visualisation / media (R-10, R-20, R-65–R-80):** learn-only or do-not-adopt for
  the presence; no presence need. ManimGX, ComfyUI/InvokeAI, Remotion and Audacity
  do-not-adopt (Python/licence/executable-node reasons in the batches).
- **G. Standards / a11y / platform (R-12–R-15, R-81–R-90):** WCAG 2.2, APG,
  reduced-motion (R-12–R-14, R-81–R-83) adopt as acceptance baseline; Web Vitals R-85
  adopt (installed), its twin R-15 adopt-optional (see matrix note); VoiceOver iPad
  (R-87) adopt-optional as a device test; WebKit status page (R-86) do-not-adopt
  (retired); Safari/HIG and Rive/Lottie learn-only.

**Tally after pass 2:** adopt 15 · adopt-optional 12 · learn-only 46 · do-not-adopt 18
(91). Per-row evidence is in `docs/ai/presence/research/`.

Gaps, ranked by user-visible honesty risk:
1. No barge-in, no provider cancel, no device-change handling (playback).
2. Camera consent hard-coded.
3. No presence AgentSpec, so any "action" UI would have nothing governed behind it.
4. Lip sync is character-position, not audio-driven — acceptable if labelled.
5. No browser/device/screen-reader evidence for anything.
6. Mixamo-derived models are review-only; no licensed character exists.

## 4. Architecture proposal

**Ownership.** AI Core owns intelligence, memory, governance. The presence is a
*view and an input device* for AI Core; it owns no memory, no model choice, no
tool. One state source: the signals API + speech bus + voice hook.

**Data/event flow.**
`AI Core / risk / ledger / perception` → `GET /api/ai/presence/signals` (+ `presence_signals_changed`
push on `alerts` socket) → `hub/presenceSignals.ts` → `derivePresence` → `chooseHeadMode` → renderer
(picture · head · optional character). Voice: mic → `useVoice` (STT) → chat path
(`ai/assistant/service.py`, gateway chain, chat AgentSpec) → reply text → `useVoice` (TTS)
→ **lease** → speech bus → renderer mouth/caption.

**Voice pipeline (target, Gate C).** Keep push-to-talk default. Optional realtime
mode behind a flag: browser VAD → server-mediated realtime session (OpenAI Realtime
or LiveKit; ephemeral client token minted server-side, never a key in the browser)
→ the realtime model is a *transport*; tool calls still go through ToolBus under the
chat/presence AgentSpec. Full-duplex open model (Moshi) only with the owner's GPU VM.

**Playback arbiter (Gate B extension of `hub/voicePlayback.ts`).** Add: `claim` keyed by
`(turnId)` to drop duplicates; `onUserSpeechStart` → `stopVoicePlayback(current)` (barge-in);
AbortController passed to cloud TTS fetch and aborted on lease loss; `devicechange`
listener that stops and reports; BroadcastChannel so a second tab yields. Every path
that makes sound must hold a lease (test enumerates audio call sites).

**State mapping — the owner's 8 states (DOC3 §6.3) onto the 11 measured modes.**

| Owner state | Owner's meaning | Head mode(s) | Driving measurement |
|---|---|---|---|
| Idle | Available | `awareness` / `dormant` | feed present / absent |
| Listening | Microphone capture is active | `listening` | mic open (`micOpen`) |
| Thinking | Response generation is underway | **no new mode yet — a text status while a chat request is in flight** | request pending (a real event; Gate B may add a mode driven by it) |
| Speaking | Audio output is active | `speaking` | speech bus `speaking` |
| Interrupted | Speech or task interrupted | **not built** — needs the barge-in signal (Gate B item 1) | lease preempted / stop by owner |
| Tool running | An authorized operation is executing | `reaction` | a ToolBus outcome event (once directive 15 exists) |
| Error | An actual error occurred | `refusing` / `concerned` | ledger refusal, failed request |
| Disconnected | A required connection is unavailable | `dormant` | signals feed absent / socket closed |

Seeing (`detection` / `mimicking`) and the alert modes (`worried` / `panicking`) are
measured modes beyond the owner's eight and stay driven by `visionLive` and risk headroom.

**ToolBus contract (directive 15, Gate C).** New `AgentSpec` `hopefx.presence.actions`,
owner `platform:presence`, approver ≠ owner, tools: only non-financial ones from
`ai.departments.all_actions()` whose ToolRisk is not financial; each call carries a
digest-bound `ApprovalRef`; the UI shows a "what I am about to do" card with the
digest; outcome audited. Self-approval only per ADR 0060 (superadmin + fresh TOTP,
`self_approved` marker, weekly list) and never at the 13 excluded sites. ADR 0022
unchanged: code improvement is draft-only.

**Security (STRIDE, presence-specific).**
- *Spoofing:* signals route already role-gated; realtime token must be per-session,
  short-lived, server-minted.
- *Tampering:* model output never sets a mode (no `setMode`); tool args through ToolBus
  keyword refusal.
- *Repudiation:* every action and every self-approval audited with digest.
- *Information disclosure:* camera/mic frames only with stored, revocable consent;
  hosted avatar/voice vendors receive text/audio — blocked until egress policy saved;
  transcripts not stored beyond the existing chat history rules.
- *DoS:* TTS spend bounded by the existing per-user gateway ceiling; lease prevents
  stacked audio.
- *Elevation:* presence AgentSpec cannot reach financial tools; spec re-resolved per call.

**Performance budgets (targets, unmeasured).** Head/stage ≤ 4 ms main-thread per frame
at 60 fps on a mid laptop (head blit measured 44.8 FPS in an earlier session per
CLAUDE.md); first audio ≤ 800 ms push-to-talk, ≤ 500 ms realtime; character model
≤ 5 MB glTF/VRM, lazy-loaded; zero WebGL on reduced-motion or no-GPU.

**Device fallbacks.** No WebGL → picture/head canvas; no mic → typed chat; no TTS →
captions only; mobile → push-to-talk (`docs/ai/MOBILE_VOICE.md`); Safari/iPad → gated
until tested (R-86/R-87).

**Accessibility.** WCAG 2.2 AA baseline: every spoken line also as text in a polite
live region; captions; pause/stop for any motion > 5 s (2.2.2); reduced motion stops
animation and WebGL; full keyboard path; target ≥ 24 px (44 px in hub contract);
a **non-avatar mode** (text status panel) that is complete on its own — the avatar is
never the only carrier of state.

## 5. ADR 0061 is decided — ADR 0066 (accepted 2026-11-27)

ADR 0061 (three options) is **superseded by ADR 0066**, which the owner accepted: the
rigged 3D character **replaces** the presence artwork (option (a)), with the existing
built-in 3D figure (`hub/LivePresence3D.tsx`) as the fallback when the asset fails; the
asset route is **CC0 VRM first, custom later** (directive 55). Pass 1 of this gate
recommended option (b); that recommendation is withdrawn. What this gate's evidence
still contributes: VRM carries a per-file licence and has a three.js loader on the
existing stack, so a CC0 VRM answers the Mixamo problem (Michelle/Xbot stay
private-review only); lip sync can be audio-viseme in the browser; the head-mode
contract stays the driver. No VRM loader is in `frontend/package.json` yet (Gate B).

Other ADRs needed, each **PROPOSED** (not written as files here — drafted as headings
for the owner to accept):
1. *Presence playback arbiter extensions* (barge-in, cancel, device, cross-tab).
2. *Optional realtime voice transport* (which provider, server-minted tokens, flag).
3. *Camera consent store* (stored, revocable, per-user, with retention).

## 5b. Full-duplex interaction target (owner brief NL-INVESTIGATION-001, 2026-11-29)

The owner wants the presence to interact the way Nuance Labs' Emma / Nuplex does
(R-92): listen while speaking, react while the user is still talking, take turns
with human timing, keep one persona that may disagree, and always be disclosed as
AI. **Documents only; no presence code until the owner approves Gate A.**

**We build on our own stack, not Nuance's API.** Nigeria is not in Nuance's
availability list; the service is a hosted closed beta whose routes and events can
change; and the user's audio and face would leave our boundary as biometric data,
which §A22 egress and the consent design (P-08) do not permit. What we take is the
interaction model and its evaluation. Nuance's own figures are company-reported
and unreplicated (89% vs 35% on 1,785 questions from Nuance's own recordings; read
from www.nuancelabs.ai/research on 2026-11-30, see R-92).

### Behaviour map

| Nuplex behaviour (R-92) | Our mechanism | State today | Gap to close (Gate B/C) |
|---|---|---|---|
| Listens while it speaks (full duplex) | `useVoice` push-to-talk; R-91 lease in `hub/voicePlayback.ts` | half duplex: the mic and playback are separate turns | a duplex mode needs VAD while speaking (Gate C, R-93/R-95 patterns) |
| Reacts while the user talks (nods, blinks, gaze) | head mode `listening` (`headModes.ts`), driven by `micOpen` | one static listening face | backchannel events timed from the user's pauses (R-96), never more often than measured humans do |
| Barge-in: the user interrupts, the presence stops | R-91 lease: `stopVoicePlayback(owner)`; `publishSpeech` on `hub/speechBus.ts` | **missing**: opening the mic does not stop playback; `voiceApi.tts` has no `AbortSignal`; `publishSpeech` takes no owner | Gate B items 0–2: owner token on `publishSpeech`, mic-start stops the lease, the lease's `AbortController` cancels the TTS fetch |
| "Interrupted" state | owner state list (§4) | not built | set only on a real preemption event from the lease |
| Floor hold (presence keeps the turn through a short user noise) | none | not built | an explicit `floorHold` flag on the lease: while set, a VAD blip below a measured length does not barge in; recorded in the event log |
| End of reply = audio actually finished (`output_audio.done`) | `speechBus` frame `speaking=false` from the playing element's `ended` | partly: the bus follows the media element, not the backend response | name it: the presence leaves `speaking` only on the lease's media end (or stop), never on the chat response completing |
| Persona that may disagree | chat AgentSpec (`ai/agent/specs/chat.py`), platform brief | no persona rule; sycophancy unmeasured | a sycophancy evaluation (R-98) before and after any persona change |
| Always disclosed as AI, watermark | presence is superadmin-only; head is a stylised hologram | no explicit "AI" label on the presence | a permanent visible "AI" label on every presence surface; never a photoreal human (ADR 0066 CC0 VRM) |
| No cloned face or voice | ADR 0066 CC0 VRM; R-31 OpenVoice learn-only | holds | keep: licensed likeness and voice only |
| No financial advice | read-only chat tools; directive 15 non-financial actions | holds | keep |
| Thinking / tool running / error / disconnected | §4 owner-state mapping onto the 11 head modes | as mapped in §4 | unchanged |

Head modes used: `listening`, `speaking`, `reaction`, `refusing`, `concerned`,
`awareness`, `dormant`. No new mode is set by a model; every mode stays chosen by
`chooseHeadMode` from measurements (R-99: no emotion read from the user's face).

### Turn-taking timing evaluation (proposed, measured)

Modelled on Nuance's "89% overlap with human reply timing" metric:

1. **Reference:** human reply-onset gaps (end of a user turn to start of the reply)
   from recorded conversations: the owner's own consented sessions first; CANDOR
   (R-97) once its terms are read.
2. **Measured on us:** for N recorded test turns, gap = first audible frame of the
   presence's reply (lease start) minus end of the user's speech (VAD end). Also
   count false barge-ins (stopped on noise) and missed barge-ins (talked over the
   user), and backchannel timing against R-96.
3. **Score:** overlap = the share of our gaps that fall inside the central 80% band
   of the human gap distribution, with a bootstrap CI; report the early (interrupted
   too soon) and late (waited too long) tails separately, as Nuance's own failure
   list names both.
4. **Baseline: UNMEASURED.** No browser, microphone or device run exists for the
   presence. Push-to-talk today has no automatic turn end, so the first measurement
   is the baseline that any duplex mode must beat.

### Owner standing rule (2026-11-29)

For all AI, ML and RL work: never delete or weaken anything that is weak. Replace
or enhance it with something stronger and measured, and keep the old version until
the new one beats it. Gates stay as they are. Applied here: push-to-talk stays the
default and the fallback until a duplex mode beats it on the evaluation above.

## 6. Gate B / C plan (each step: failing test first)

Gate B — harden what exists (no new providers):
0. Speech owner: test "`publishSpeech` from a non-current lease is refused" (fails today: no owner argument).
1. Lease barge-in: test "opening the mic while speaking stops playback and clears the bus" (fails today).
2. TTS abort: test "losing the lease aborts the in-flight cloud TTS fetch" (fails today).
3. Duplicate turn: test "claiming the same turnId twice yields one utterance".
4. `devicechange`: test "device change during speech stops and reports".
5. Audio call-site enumeration test: every `speechSynthesis.speak` / `play()` site holds a lease.
6. Camera consent: test "scanner refuses without a stored consent record" — **needs owner's privacy/retention design**.
7. Fix the stale R-91 doc paths and regenerate `REFERENCE_REGISTER_91.md`.
8. Browser pass (Playwright Chromium): reduced motion, keyboard, live region, WebGL fallback.

Gate C — new capability (owner inputs required):
9. Presence AgentSpec + action card — test "a financial tool in the spec is refused at registration". Needs: approver identity.
10. Realtime voice behind flag — test "no client receives a provider key". Needs: provider key, egress policy save (§A22).
11. CC0 VRM character (ADR 0066) — test "character asset fails → built-in 3D figure renders; licence field missing or not CC0 → model refused". Needs: a verified CC0 VRM (directive 55).
12. Audio-driven visemes — test "mouth follows viseme timeline, not character index, when audio present".
13. Moshi/self-hosted voice — needs the separate GPU VM (ADR 0060).

## 7. Owner decisions needed

1. ~~ADR 0061~~ — decided by ADR 0066 (option (a), CC0 VRM first).
2. **Realtime voice provider** — OpenAI Realtime / Gemini Live / LiveKit+own pipeline / none. Recommend: none until Gate B done; then LiveKit-agnostic server-minted session with one hosted provider.
3. **Which CC0 VRM** — directive 55 fixes the route; the owner picks the model once its source licence is verified.
4. **Camera consent design** — retention period and revocation UI. Recommend: per-user record, 30-day frames retention 0 (no frames stored), revocation one click.
5. **Presence action approver** — who approves `hopefx.presence.actions`. Recommend a second named superadmin; self-approval only via ADR 0060 flow.
6. **Silero VAD licence** — accept only after reading the official LICENSE; otherwise use Web Audio energy VAD.

## 8. Could not retrieve or verify

- Pass 1 re-fetched none of the 91 upstream sources; pass 2 retrieved primary licence/registry data for most rows (per-batch retrieval tables in `research/`). Vendor docs, terms and pricing sites stayed blocked.
- docs.livekit.io, threejs.org (proxy 403, per coordinator); TalkingHead licence; Silero licence (conflicting).
- `docs/HOPEFX_MASTER_PROJECT_REGISTER.md` not read (other lineage).
- OWNER_DIRECTIVES.md, ADRs 0022/0059/0060 and OWNER_SELF_APPROVAL.md were relied on through CLAUDE.md's summaries, not re-read line by line.
- No browser, GPU, mobile, Safari, VoiceOver or provider run; frontend React gating of superadmin not runtime-checked.
- §4 now uses the owner's 8-state list from DOC3 §6.3.
