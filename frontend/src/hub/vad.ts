/**
 * Voice-activity barge-in for the presence, behind a flag (off by default).
 *
 * Push-to-talk stays the default until a full-duplex mode measurably beats it
 * on the reply-timing evaluation (owner rule, 2026-11-29). With the flag on,
 * while the presence is speaking, the microphone is opened and its energy is
 * measured; sustained speech is handed to `interruptVoicePlayback` with its
 * measured length, so the floor-hold rule decides whether it interrupts.
 * The detector is a plain energy threshold over Web Audio RMS: no model, no
 * third-party weights (the Silero licence question stays open, GATE_A §7).
 */
import { useEffect } from 'react';

import { interruptVoicePlayback } from './voicePlayback';

const FLAG_KEY = 'hopefx.presence.vad';

/** The flag: on only when explicitly set. Unreadable storage means off. */
export function presenceVadEnabled(): boolean {
  try {
    return localStorage.getItem(FLAG_KEY) === 'on';
  } catch {
    return false;
  }
}

/**
 * A speech detector over audio frames. `push` returns how long speech has been
 * continuous, in ms (0 when silent). Implementations: `EnergyVad` (no model,
 * always available, the fallback) and a model-backed one when its weights load.
 */
export interface SpeechDetector {
  readonly name: string;
  push(frame: Float32Array, at: number): number;
  close?(): void;
}

/** Energy detector over frame RMS. */
export class EnergyVad implements SpeechDetector {
  readonly name = 'energy';
  private readonly threshold: number;
  private startedAt: number | null = null;

  constructor(opts: { threshold?: number } = {}) {
    this.threshold = opts.threshold ?? 0.04;
  }

  push(frame: Float32Array, at: number): number {
    return this.pushRms(rmsOf(frame), at);
  }

  pushRms(rms: number, at: number): number {
    if (!Number.isFinite(rms) || rms < this.threshold) {
      this.startedAt = null;
      return 0;
    }
    if (this.startedAt === null) {
      this.startedAt = at;
      return 0;
    }
    return Math.max(0, at - this.startedAt);
  }
}

function rmsOf(buffer: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < buffer.length; i += 1) sum += buffer[i]! * buffer[i]!;
  return buffer.length ? Math.sqrt(sum / buffer.length) : 0;
}

/**
 * While `speaking` and the flag is on, listen for the user talking over the
 * presence. Everything it opens is released when speech stops or on unmount.
 */
export function useVadBargeIn(speaking: boolean): void {
  useEffect(() => {
    if (!speaking || !presenceVadEnabled()) return undefined;
    const md = typeof navigator !== 'undefined' ? navigator.mediaDevices : undefined;
    if (!md?.getUserMedia || typeof AudioContext === 'undefined') return undefined;
    let stopped = false;
    let stream: MediaStream | null = null;
    let ctx: AudioContext | null = null;
    let raf = 0;
    const vad: SpeechDetector = new EnergyVad();
    void md
      .getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
      .then((s) => {
        if (stopped) {
          s.getTracks().forEach((t) => t.stop());
          return;
        }
        stream = s;
        ctx = new AudioContext();
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        ctx.createMediaStreamSource(s).connect(analyser);
        const buf = new Float32Array(analyser.fftSize);
        const tick = () => {
          if (stopped) return;
          analyser.getFloatTimeDomainData(buf);
          const speechMs = vad.push(buf, performance.now());
          if (speechMs > 0 && interruptVoicePlayback({ cause: 'vad', speechMs })) return;
          raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
      })
      .catch(() => {
        /* no microphone: push-to-talk still works */
      });
    return () => {
      stopped = true;
      vad.close?.();
      cancelAnimationFrame(raf);
      stream?.getTracks().forEach((t) => t.stop());
      void ctx?.close().catch(() => {});
    };
  }, [speaking]);
}
