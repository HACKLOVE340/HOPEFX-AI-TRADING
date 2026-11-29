# Presence reply-timing baseline (2026-11-29)

**Status: UNMEASURED.**

Harness: `ai/evals/turn_timing.py::evaluate_turn_timing`, the evaluation proposed in
`docs/ai/presence/GATE_A_REPORT.md` §5b and modelled on Nuance's 89% overlap metric
(R-92, company-reported and unreplicated).

Why there is no number:

- No presence turn has been recorded. No browser, microphone or device run exists,
  so there is no user-speech-end time or reply-audio-start time to score.
- No human reference distribution is available yet. CANDOR (R-97) needs its terms
  read; the owner's own consented sessions have not been recorded.

What the first measurement needs: recorded push-to-talk turns, with the user's
speech end (recogniser end) and the reply's first audible frame (the voice lease's
`playing` event), plus barge-in outcomes from `voicePlaybackEvents()`. That first
measurement is the baseline any full-duplex mode must beat before it can replace
push-to-talk (owner rule, 2026-11-29). The backchannel window (400–1500 ms) and the
floor-hold threshold (600 ms) are starting values until then.
