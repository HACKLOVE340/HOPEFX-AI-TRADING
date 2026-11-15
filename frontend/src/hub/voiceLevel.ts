/**
 * hub/voiceLevel.ts — how loud the platform's voice actually is, measured.
 *
 * ADR 0049 allowed exactly one synthetic number: the speech envelope, used
 * because nothing measured the audio. This module removes the excuse. The
 * cloud TTS path owns a real `<audio>` element (useVoice), so the output can
 * be analysed while it plays: an AnalyserNode on the element reports the time
 * domain, and the RMS of that window — scaled into a usable range, clamped —
 * is the level the presence core displays.
 *
 * ## Why a polled module and not the speech bus
 *
 * The bus publishes React frames, and a level changes sixty times a second.
 * Publishing it there would re-render every subscriber — panels, mounts,
 * heads — at frame rate to feed canvases that never asked for React's help.
 * So the level lives here: `publishVoiceLevel` writes it, canvases poll
 * `currentVoiceLevel()` inside the rAF loop they already run. No component
 * re-renders for a measurement only pixels consume.
 *
 * ## The honesty rules
 *
 *  - **null is not zero.** No analyser (Web Speech path, unsupported browser,
 *    failed attach) publishes null, and null means "speaking, unmeasured" —
 *    the engine falls back to its documented envelope rather than pinning the
 *    core to silence.
 *  - **One AudioContext, for the app's lifetime.** Each utterance gets a fresh
 *    element and a fresh source node on the shared context; contexts are never
 *    closed, because an element routed to a closed context is silent, and a
 *    presence that eats the platform's voice is worse than one that guesses.
 *  - **Failure measures nothing; it never breaks playback.** Every step is
 *    guarded — no AudioContext, a rejected resume, a double-sourced element —
 *    and the fallback is always "unmeasured", never a quieter utterance.
 */

let level: number | null = null;

/** Publish a measured output level (0..1). Anything unmeasurable becomes null. */
export function publishVoiceLevel(measured: number | null): void {
  if (measured === null || typeof measured !== 'number' || !Number.isFinite(measured)) {
    level = null;
    return;
  }
  level = Math.max(0, Math.min(1, measured));
}

/** The measured level right now — null while nobody is measuring. */
export function currentVoiceLevel(): number | null {
  return level;
}

interface VoiceLevelAttachment {
  raf: number;
  el: HTMLMediaElement;
}

let attachment: VoiceLevelAttachment | null = null;
let sharedCtx: AudioContext | null = null;

/** Speech RMS sits roughly 0.04–0.4; scale into the 0..1 range the scene uses.
 *  Still clamped on publish, so a hot microphone-style spike cannot lie. */
const LEVEL_SCALE = 2.5;

/**
 * Start measuring an `<audio>` element the caller owns and is about to play.
 * Safe to call with nothing to measure: every failure leaves the level null
 * and the element audible.
 */
export function attachVoiceLevel(el: HTMLMediaElement): void {
  detachVoiceLevel();
  try {
    const Ctx =
      window.AudioContext ??
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    sharedCtx ??= new Ctx();
    const ctx = sharedCtx;
    const source = ctx.createMediaElementSource(el);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 256;
    source.connect(analyser);
    analyser.connect(ctx.destination);
    const buf = new Float32Array(analyser.fftSize);
    const step = () => {
      if (attachment === null || attachment.el !== el) return; // replaced mid-flight
      analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i += 1) {
        const sample = buf[i] ?? 0;
        sum += sample * sample;
      }
      const rms = Math.sqrt(sum / buf.length);
      publishVoiceLevel(rms * LEVEL_SCALE);
      attachment.raf = window.requestAnimationFrame(step);
    };
    attachment = { raf: window.requestAnimationFrame(step), el };
    void ctx.resume().catch(() => {
      // Suspended context: the element still sounds through it once a user
      // gesture resumes it; until then the loop simply reports ~zero.
    });
  } catch {
    // An element can only ever be sourced once; a second attach (or a browser
    // without the API) measures nothing and must not disturb playback.
    detachVoiceLevel();
  }
}

/** Stop measuring. Never closes the shared context and never disconnects the
 *  graph — the element is finished either way, and a closed context would
 *  mute any element still routed through it. */
export function detachVoiceLevel(): void {
  const a = attachment;
  attachment = null;
  publishVoiceLevel(null);
  if (a) window.cancelAnimationFrame(a.raf);
}
