/**
 * hub/presenceLife.ts — the animation engine that makes the presence picture
 * behave like a live interface instead of a poster (ADR 0049).
 *
 * ## The one rule
 *
 * The presence is alive exactly as much as the evidence is alive. Every
 * moving thing this engine draws is driven by a measured input:
 *
 *  - Each panel has an evidence channel (`PresenceChannels`, derived in
 *    `presence.ts` from the same inputs the presence state derives from).
 *    A light filament flows from panel to core only while that channel is
 *    flowing; a still channel draws still; a dead channel draws nothing.
 *  - When a channel's level CHANGES, a pulse travels the filament into the
 *    core and the core flares — the interface visibly *receives* the news.
 *    A recovery arrives bright; a loss arrives in the warn tone. Either way
 *    the picture reacts because the system changed, not on a timer.
 *  - The figure breathes (aura, core, motes) with the presence intensity the
 *    derivation computed — never with a mood the canvas invented.
 *  - While speech synthesis is actually producing sound (`speaking === true`,
 *    measured in useVoice) the core tracks an organic envelope. The envelope
 *    itself is presentation, not measurement — no fake waveform is claimed —
 *    and it stops the instant speaking stops.
 *  - Degraded or alerting washes the frame edge in the tone the derivation
 *    chose. Offline empties the canvas entirely: a dead system is drawn as a
 *    still picture, because a poster that keeps moving is lying.
 *
 * ## Mechanics
 *
 *  - Picture space is the artwork's own 1536 x 864; the hook scales the
 *    context, so every coordinate here is a coordinate on the print.
 *  - Colours come from the theme's CSS variables (resolved by the hook), so
 *    no literal colour lives in this file and the scene follows the theme.
 *  - One fixed pool of motes, no per-frame allocations beyond the pulse list,
 *    a clamped dt, and the hook stops the loop entirely under
 *    `prefers-reduced-motion` and when the tab is hidden.
 */

/** Panel anchors in picture pixels — the centres of the measured hotspots. */
const PANEL_ANCHORS: Record<string, [number, number]> = {
  presence: [389, 238],
  modelRoute: [1134, 200],
  agents: [390, 440],
  risk: [1167, 456],
  market: [768, 620],
};

/** The figure's chest core and halo, measured on the print. */
const CORE: [number, number] = [768, 352];
const HALO: [number, number] = [768, 80];

/**
 * The figure's energy anatomy, measured on the print (ADR 0051). Every path
 * runs extremity → core → mind, so a flowing dash moves *toward the head*:
 * data rising into the mind is the picture's grammar. Each region answers to
 * one evidence channel — the body is the interface:
 *
 *   spine (pelvis→crown)  ← presence    — the nervous system itself
 *   arms  (hands→heart)   ← agents      — the hands are the work
 *   legs  (feet→hips)     ← market      — grounded in the feed
 *   halo (drawn above)    ← model route — the mind, already lit by state
  *   guard (shoulder yoke) ← risk        — the figure carries risk on
 *                                          its shoulders (ADR 0052)
 */
const BODY_PARTS: Record<string, { points: [number, number][]; channel: string }> = {
  spine: { points: [[768, 640], [768, 545], [768, 430], [768, 352], [768, 250], [768, 140]], channel: 'presence' },
  guard: { points: [[700, 208], [768, 186], [836, 208]], channel: 'risk' },
  leftArm: { points: [[585, 368], [628, 290], [700, 208]], channel: 'agents' },
  rightArm: { points: [[951, 368], [908, 290], [836, 208]], channel: 'agents' },
  leftLeg: { points: [[736, 688], [742, 622], [752, 552]], channel: 'market' },
  rightLeg: { points: [[802, 688], [796, 622], [784, 552]], channel: 'market' },
};

/** Picture space — the artwork's own pixel size, as one unit: this is the
 *  print's coordinate system, not a viewport breakpoint, and it is declared
 *  so the §27 guard can tell those apart. */
export const PICTURE_SPACE = { w: 1536, h: 864 } as const;

import type { AttentionState } from './attention';
import { idleMotion } from './attention';

const MOTE_POOL = 96;
const BREATH_PERIOD = 5.2;
const PULSE_TRAVEL = 0.9; // seconds, anchor to core

/** Attention lean bounds, in picture pixels (ADR 0053): a measured panel
 *  attention draws the artwork a few pixels toward the news — a glance, not
 *  a lunge. Bounded by construction: the direction vector is normalised. */
export const ATTENTION_LEAN = { x: 12, y: 9 } as const;
/** Recent evidence dominates the attention: a pulse is news for ~3 s. */
const PULSE_ATTENTION_S = 3;
/** Lean easing rate (1/s): dignified, never snappy. */
const LEAN_EASE = 2.2;

/** The transform string for an attention lean — pure, so tests and the
 *  frame loop read the same arithmetic. */
export function attentionTransform(lean: { x: number; y: number }): string {
  return `translate3d(${lean.x.toFixed(2)}px, ${lean.y.toFixed(2)}px, 0)`;
}

export interface PresenceLifePalette {
  glow: string;
  glowBright: string;
  ok: string;
  info: string;
  warn: string;
  bad: string;
  faint: string;
}

export type PresenceLifeTone = 'ok' | 'info' | 'warn' | 'bad' | 'dead';

export interface PresenceLifeScene {
  state: string;
  tone: PresenceLifeTone;
  intensity: number;
  speaking: boolean;
  /**
   * The measured output level of the voice the operator actually hears
   * (0..1), or null while nobody measures it — the Web Speech path, an
   * unsupported browser, a failed attach. Null is not zero: the engine falls
   * back to its documented envelope rather than pinning the core to silence.
   */
  speechLevel?: number | null;
  channels: Record<string, number>;
  /**
   * The operator's measured attention (hub/attention.ts — no camera):
   * `away` stills the idle breath and rests the lean; `unknown` keeps
   * breathing rather than appearing dead.
   */
  operatorAttention?: AttentionState;
}

/** Tone → palette key, so a tone change re-colours the light, not the data. */
const TONE_KEY: Record<PresenceLifeTone, keyof PresenceLifePalette> = {
  ok: 'ok',
  info: 'info',
  warn: 'warn',
  bad: 'bad',
  dead: 'faint',
};

interface Mote {
  alive: boolean;
  x: number;
  y: number;
  vx: number;
  vy: number;
  age: number;
  life: number;
  size: number;
  seed: number;
}

interface Pulse {
  channel: string;
  t: number;
  color: string;
}

/** Resolve the palette from computed CSS variables; empty entries are skipped
 *  by the renderer, so an unreadable theme degrades to less light, never to a
 *  wrong colour. */
export function resolvePalette(style: CSSStyleDeclaration): PresenceLifePalette {
  const read = (name: string): string => style.getPropertyValue(name).trim();
  return {
    glow: read('--scene-glow'),
    glowBright: read('--scene-glow-bright'),
    ok: read('--ok'),
    info: read('--info'),
    warn: read('--warn'),
    bad: read('--failed'),
    faint: read('--text-faint'),
  };
}

/** Organic speech envelope — sums of incommensurate sines, bounded 0.05..1.
 *  This is the one decorative number in the engine, and it only ever runs
 *  while `speaking` is a measured true. */
export function speechEnvelope(t: number): number {
  const e =
    0.5 +
    0.28 * Math.sin(2 * Math.PI * 2.1 * t) +
    0.14 * Math.sin(2 * Math.PI * 3.7 * t + 1.3) +
    0.08 * Math.sin(2 * Math.PI * 6.3 * t + 0.4);
  return Math.min(1, Math.max(0.05, e));
}

/** Quadratic anchor→core midpoint control, bowed outward from the centre. */
function controlPoint(anchor: [number, number]): [number, number] {
  const mx = (anchor[0] + CORE[0]) / 2;
  const my = (anchor[1] + CORE[1]) / 2;
  // Bow away from the picture centre so filaments frame the figure.
  const bow = 46;
  const dx = mx - PICTURE_SPACE.w / 2;
  const dy = my - PICTURE_SPACE.h / 2;
  const len = Math.hypot(dx, dy) || 1;
  return [mx + (dx / len) * bow, my + (dy / len) * bow];
}

function bezierAt(ax: number, ay: number, cx: number, cy: number, t: number): [number, number] {
  const u = 1 - t;
  return [
    u * u * ax + 2 * u * t * cx + t * t * CORE[0],
    u * u * ay + 2 * u * t * cy + t * t * CORE[1],
  ];
}

export interface PresenceLifeCtx {
  clearRect(x: number, y: number, w: number, h: number): void;
  save(): void;
  restore(): void;
  beginPath(): void;
  moveTo(x: number, y: number): void;
  lineTo(x: number, y: number): void;
  quadraticCurveTo(cx: number, cy: number, x: number, y: number): void;
  arc(x: number, y: number, r: number, a0: number, a1: number): void;
  ellipse(x: number, y: number, rx: number, ry: number, rot: number, a0: number, a1: number): void;
  fill(): void;
  stroke(): void;
  fillRect(x: number, y: number, w: number, h: number): void;
  setLineDash(d: number[]): void;
  lineDashOffset: number;
  lineCap: string;
  lineJoin: string;
  createRadialGradient(
    x0: number,
    y0: number,
    r0: number,
    x1: number,
    y1: number,
    r1: number,
  ): { addColorStop(o: number, c: string): void };
  globalAlpha: number;
  strokeStyle: string | CanvasGradient;
  fillStyle: string | CanvasGradient;
  lineWidth: number;
}

export class PresenceLife {
  private scene: PresenceLifeScene = {
    state: 'idle',
    tone: 'ok',
    intensity: 0.2,
    speaking: false,
    channels: {},
  };
  private palette: PresenceLifePalette = {
    glow: '', glowBright: '', ok: '', info: '', warn: '', bad: '', faint: '',
  };
  private motes: Mote[] = Array.from({ length: MOTE_POOL }, () => ({
    alive: false, x: 0, y: 0, vx: 0, vy: 0, age: 0, life: 1, size: 1, seed: 0,
  }));
  private pulses: Pulse[] = [];
  private previous: Record<string, number> = {};
  private time = 0;
  private spawnCarry = 0;
  /** Monotonic spawn counter — motes are placed by the golden angle, so the
   *  field is organic without a single call to Math.random (F149: randomness
   *  never touches rendered output). */
  private spawned = 0;
  private flare = 0;
  /** The voice energy this frame displays: measured when measured exists. */
  private voice = 0;
  /** Frames the renderer actually drew — visible to tests and the hook. */
  framesDrawn = 0;
  /** The body regions the last frame drew — visible to tests. A region whose
   *  channel is dark is absent: the body visibly loses the limb. */
  lastFrameParts: string[] = [];
  /** The frame the barge-in was measured at (-Infinity = never). */
  private interruptAt = -Infinity;
  private wasSpeaking = false;
  /** When each channel last made news (engine time) — the attention input. */
  private lastPulse: Record<string, number> = {};
  /** The eased artwork lean, in picture pixels. */
  private lean = { x: 0, y: 0 };

  /** 0..1 - the interruption envelope this frame: 1 the moment the operator
   *  cuts the presence off, decaying with a 0.4 s time constant. */
  get interruptGlow(): number {
    const age = this.time - this.interruptAt;
    if (!(age >= 0) || age > 1.6) return 0;
    return Math.exp(-age / 0.4);
  }

  /** The artwork's current attention lean, in picture pixels (ADR 0053):
   *  eased toward the most recently newsworthy panel, zero when the
   *  operator is away or nothing is newsworthy. */
  get attentionLean(): { x: number; y: number } {
    return { x: this.lean.x, y: this.lean.y };
  }

  setPalette(palette: PresenceLifePalette): void {
    this.palette = palette;
  }

  setScene(scene: PresenceLifeScene): void {
    // Barge-in, read off the documented precedence (presence.ts): listening
    // beats speaking "because if both are true the user has interrupted and
    // the presence follows the user". The engine measures the cut itself -
    // speech sounding one frame, the microphone owning the next - so the
    // body answers the operator, not a synthetic event.
    if (this.wasSpeaking && !scene.speaking && scene.state === 'listening' && this.scene.state !== 'listening') {
      this.interruptAt = this.time;
    }
    this.wasSpeaking = scene.speaking;
    this.scene = scene;
    // A channel that changed level sends a pulse to the core: bright on a
    // recovery, tone-coloured on a loss. The first scene is arrival, not
    // change — no pulse for it.
    for (const [channel, level] of Object.entries(scene.channels)) {
      const before = this.previous[channel];
      if (before !== undefined && before !== level && this.pulses.length < 12) {
        this.lastPulse[channel] = this.time;
        this.pulses.push({
          channel,
          t: 0,
          color: level > before ? this.palette.glowBright : this.palette[TONE_KEY[scene.tone]],
        });
      }
      this.previous[channel] = level;
    }
  }

  /** Seconds of simulated time; call once per frame with the clamped dt. */
  tick(dt: number): void {
    this.time += dt;
    // Attention lean (ADR 0053): the artwork drifts a few pixels toward the
    // panel whose evidence last changed — measured inputs only (channel
    // levels + the engine's own pulse log). Away rests the artwork; nothing
    // newsworthy returns it to centre.
    let tx = 0;
    let ty = 0;
    if (this.scene.operatorAttention !== 'away') {
      let best = 0;
      for (const [channel, level] of Object.entries(this.scene.channels)) {
        if (level <= 0) continue;
        const anchor = PANEL_ANCHORS[channel];
        if (!anchor) continue;
        const since = this.time - (this.lastPulse[channel] ?? -Infinity);
        const news = since <= PULSE_ATTENTION_S ? 1 - since / PULSE_ATTENTION_S : 0;
        const weight = 0.5 * level + news;
        if (weight > best) {
          best = weight;
          const dx = anchor[0] - CORE[0];
          const dy = anchor[1] - CORE[1];
          const len = Math.hypot(dx, dy) || 1;
          tx = (dx / len) * ATTENTION_LEAN.x;
          ty = (dy / len) * ATTENTION_LEAN.y;
        }
      }
    }
    const ease = Math.min(1, dt * LEAN_EASE);
    this.lean.x += (tx - this.lean.x) * ease;
    this.lean.y += (ty - this.lean.y) * ease;
    this.flare = Math.max(0, this.flare - dt * 1.4);
    // The honesty hierarchy for the voice the core displays:
    //   measured level  >  documented envelope  >  silence.
    // A measured level replaces the synthetic one the moment it exists;
    // null never masquerades as a silent room.
    this.voice = this.scene.speaking
      ? this.scene.speechLevel !== null && this.scene.speechLevel !== undefined
        ? Math.min(1, Math.max(0.05, this.scene.speechLevel))
        : speechEnvelope(this.time)
      : 0;
    if (this.scene.speaking) {
      // Speech keeps the core eager: a flare floor the voice energy lifts.
      this.flare = Math.max(this.flare, 0.10 + 0.30 * this.voice);
    }

    // Spawn motes along the base ring. Rate follows intensity — an idle
    // system breathes thinly, a working one sheds light.
    const rate = this.scene.state === 'offline' ? 0 : 3 + 30 * this.scene.intensity;
    this.spawnCarry += rate * dt;
    while (this.spawnCarry >= 1) {
      this.spawnCarry -= 1;
      const mote = this.motes.find((m) => !m.alive);
      if (!mote) break;
      this.spawned += 1;
      // Golden-angle placement: successive motes land ~137.5° apart, which
      // spreads the field evenly with no randomness to audit (F149).
      const a = this.spawned * GOLDEN_ANGLE;
      const frac = (n: number) => n - Math.floor(n);
      mote.alive = true;
      mote.x = 770 + Math.cos(a) * 640 * (0.35 + 0.65 * frac(this.spawned * 0.618034));
      mote.y = 700 + (frac(this.spawned * 0.7548777) - 0.5) * 24;
      mote.vy = -(20 + 55 * this.scene.intensity) * (this.scene.speaking ? 1.4 : 1);
      mote.vx = 0;
      mote.age = 0;
      mote.life = 3 + 3 * frac(this.spawned * 0.9698);
      mote.size = 0.8 + 1.1 * frac(this.spawned * 0.290285);
      mote.seed = frac(this.spawned * 0.424242) * Math.PI * 2;
    }

    for (const mote of this.motes) {
      if (!mote.alive) continue;
      mote.age += dt;
      if (mote.age >= mote.life || mote.y < 120) {
        mote.alive = false;
        continue;
      }
      mote.y += mote.vy * dt;
      mote.x += Math.sin(this.time * 1.3 + mote.seed) * 6 * dt + mote.vx * dt;
    }

    for (const pulse of this.pulses) pulse.t += dt / PULSE_TRAVEL;
    const arrived = this.pulses.filter((p) => p.t >= 1);
    if (arrived.length > 0) {
      this.flare = Math.min(1, this.flare + 0.45 * arrived.length);
      this.pulses = this.pulses.filter((p) => p.t < 1);
    }
  }

  /** Draw the current frame. A dead presence clears and draws nothing. */
  render(ctx: PresenceLifeCtx): void {
    ctx.clearRect(0, 0, PICTURE_SPACE.w, PICTURE_SPACE.h);
    this.framesDrawn += 1;
    const { state, tone, intensity, channels } = this.scene;
    if (state === 'offline' || tone === 'dead') return;

    const idleAmplitude = idleMotion({ state: this.scene.operatorAttention ?? 'unknown', reason: '', usedCamera: false }).amplitude;
    const breath = (0.5 - 0.5 * Math.cos((2 * Math.PI * this.time) / BREATH_PERIOD)) * idleAmplitude;
    const envelope = this.voice;
    const toneColor = this.palette[TONE_KEY[tone]];

    // 1. Aura — the figure's breathing field.
    if (toneColor) {
      const r = 300 * (1 + 0.05 * breath) * (1 + 0.10 * envelope);
      const g = ctx.createRadialGradient(CORE[0], CORE[1], 20, CORE[0], CORE[1], r);
      g.addColorStop(0, toneColor);
      g.addColorStop(1, 'transparent');
      ctx.globalAlpha = 0.10 + 0.12 * intensity * (0.6 + 0.4 * breath) + 0.16 * envelope;
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(CORE[0], CORE[1], r, 0, Math.PI * 2);
      ctx.fill();
    }

    // 2. Filaments — panel to core, flowing only while evidence flows.
    for (const [channel, level] of Object.entries(channels)) {
      const anchor = PANEL_ANCHORS[channel];
      if (!anchor || level <= 0) continue;
      const color = this.palette.glow;
      if (!color) continue;
      const [cx, cy] = controlPoint(anchor);
      ctx.globalAlpha = level >= 1 ? 0.16 + 0.10 * breath : 0.07;
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.2;
      ctx.setLineDash(level >= 1 ? DASH_FLOW : DASH_STILL);
      if (level >= 1) ctx.lineDashOffset = -this.time * 26;
      ctx.beginPath();
      ctx.moveTo(anchor[0], anchor[1]);
      ctx.quadraticCurveTo(cx, cy, CORE[0], CORE[1]);
      ctx.stroke();
      ctx.setLineDash(EMPTY_DASH);
    }

    // 2b. The body itself — evidence light in the figure's anatomy (ADR 0051).
    // The whole figure answers, and each region says where its evidence
    // lives: a dark channel visibly dims its part of the body.
    this.lastFrameParts = [];
    const spineColor = this.palette.glow;
    if (spineColor) {
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      // State reactions (ADR 0052) - each read off a measured input, never
      // invented: the presence store owns the words, the engine measures the
      // transitions.
      //   listening - the body stills and leans in: steadier breath, the
      //               arms attune to the operator;
      //   thinking  - a crest climbs the spine, pelvis to crown: data
      //               rising into the mind, visible segment by segment;
      //   barge-in  - the operator cut the presence off mid-word: the whole
      //               body flares once and settles.
      const listening = this.scene.state === 'listening' && !this.scene.speaking;
      const thinking = this.scene.state === 'thinking';
      const glow = this.interruptGlow;
      const breathGain = listening ? 0.7 + 0.3 * breath : 0.55 + 0.45 * breath;
      const crest = thinking ? (this.time * 0.45) % 1.2 : -1;
      const bump = (s: number) =>
        thinking ? Math.exp(-((s - crest) * (s - crest)) / 0.0162) : 0;
      for (const [part, spec] of Object.entries(BODY_PARTS)) {
        const level = channels[spec.channel] ?? 0;
        if (level <= 0) continue;
        this.lastFrameParts.push(part);
        const voiceGain = part === 'spine' ? this.voice : 0;
        const attune = listening && part !== 'spine' ? 0.05 : 0;
        const alpha =
          ((0.05 + 0.16 * level) * breathGain + 0.28 * voiceGain + attune) *
          (1 + 0.55 * glow);
        const width = (1.4 + 1.2 * level + 2.2 * voiceGain) * (1 + 0.2 * glow);
        const dash = level >= 1 ? DASH_FLOW : DASH_STILL;
        const offset = this.time * (part === 'spine' ? 34 : 22);
        ctx.strokeStyle = spineColor;
        if (thinking && part === 'spine') {
          // Per-segment stroke so the crest is visible travelling the
          // meridian: brightness the operator can point at.
          const segments = spec.points.length - 1;
          for (let i = 0; i < segments; i++) {
            const s = (i + 0.5) / segments;
            const w = width * (1 + 0.5 * bump(s));
            const a = spec.points[i];
            const b = spec.points[i + 1];
            if (!a || !b) continue;
            const seg: [number, number][] = [a, b];
            ctx.globalAlpha = Math.min(1, alpha * (1 + 0.9 * bump(s))) * 0.4;
            ctx.lineWidth = w * 3.2;
            this.strokePolyline(ctx, seg, dash, offset);
            ctx.globalAlpha = Math.min(1, alpha * (1 + 0.9 * bump(s)));
            ctx.lineWidth = w;
            this.strokePolyline(ctx, seg, dash, offset);
          }
        } else {
          ctx.globalAlpha = Math.min(1, alpha) * 0.4; // soft sheath
          ctx.lineWidth = width * 3.2;
          this.strokePolyline(ctx, spec.points, dash, offset);
          ctx.globalAlpha = Math.min(1, alpha); // bright core line
          ctx.lineWidth = width;
          this.strokePolyline(ctx, spec.points, dash, offset);
        }
      }
    }

    // 3. Pulses — news travelling the filament.
    for (const pulse of this.pulses) {
      const anchor = PANEL_ANCHORS[pulse.channel];
      if (!anchor || !pulse.color) continue;
      const [cx, cy] = controlPoint(anchor);
      for (let k = 0; k < 3; k += 1) {
        const tt = Math.max(0, pulse.t - k * 0.03);
        const [x, y] = bezierAt(anchor[0], anchor[1], cx, cy, tt);
        ctx.globalAlpha = (1 - k / 3) * 0.8;
        ctx.fillStyle = pulse.color;
        ctx.beginPath();
        ctx.arc(x, y, 3.2 - k, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 4. Core — the chest light the whole scene hangs from.
    if (this.palette.glowBright) {
      const r = 26 + 10 * intensity + 8 * envelope + 20 * this.flare;
      const g = ctx.createRadialGradient(CORE[0], CORE[1], 2, CORE[0], CORE[1], r);
      g.addColorStop(0, this.palette.glowBright);
      g.addColorStop(1, 'transparent');
      ctx.globalAlpha = 0.35 + 0.25 * breath + 0.45 * this.flare + 0.2 * envelope;
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(CORE[0], CORE[1], r, 0, Math.PI * 2);
      ctx.fill();
    }

    // 5. Motes — the system shedding light as it works.
    if (this.palette.glow) {
      ctx.fillStyle = this.palette.glow;
      for (const mote of this.motes) {
        if (!mote.alive) continue;
        const phase = mote.age / mote.life;
        ctx.globalAlpha = 0.30 * intensity * Math.sin(Math.PI * phase) + 0.03;
        ctx.beginPath();
        ctx.arc(mote.x, mote.y, mote.size, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 6. Thinking sparks — small orbiters around the halo while it works a
    //    thought (or listens). Visible thought, still evidence-driven: the
    //    derivation put the presence in this state.
    if (state === 'thinking' || state === 'listening') {
      const color = this.palette.glowBright;
      if (color) {
        ctx.fillStyle = color;
        for (let k = 0; k < 3; k += 1) {
          const a = this.time * 1.1 + (k * 2 * Math.PI) / 3;
          const x = HALO[0] + Math.cos(a) * 100;
          const y = HALO[1] + Math.sin(a) * 58;
          ctx.globalAlpha = 0.4 + 0.25 * Math.sin(a * 2);
          ctx.beginPath();
          ctx.arc(x, y, 2.2, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    // 7. Tone wash — the frame edge says the tone out loud.
    if (tone === 'bad' || state === 'alerting') {
      const color = this.palette.bad;
      if (color) this.wash(ctx, color, 0.10 * (0.6 + 0.4 * Math.sin((2 * Math.PI * this.time) / 2.4)));
    } else if (tone === 'warn' || state === 'degraded') {
      const color = this.palette.warn;
      if (color) this.wash(ctx, color, 0.05);
    }

    ctx.globalAlpha = 1;
  }

  private strokePolyline(ctx: PresenceLifeCtx, points: [number, number][], dash: number[], offset: number): void {
    ctx.setLineDash(dash);
    ctx.lineDashOffset = -offset;
    ctx.beginPath();
    ctx.moveTo(points[0]![0], points[0]![1]);
    for (let i = 1; i < points.length; i += 1) ctx.lineTo(points[i]![0], points[i]![1]);
    ctx.stroke();
    ctx.setLineDash(EMPTY_DASH);
  }

  private wash(ctx: PresenceLifeCtx, color: string, alpha: number): void {
    const g = ctx.createRadialGradient(
      PICTURE_SPACE.w / 2, PICTURE_SPACE.h / 2, PICTURE_SPACE.h * 0.35,
      PICTURE_SPACE.w / 2, PICTURE_SPACE.h / 2, PICTURE_SPACE.w * 0.62,
    );
    g.addColorStop(0, 'transparent');
    g.addColorStop(1, color);
    ctx.globalAlpha = alpha;
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, PICTURE_SPACE.w, PICTURE_SPACE.h);
  }

  get activeMotes(): number {
    return this.motes.reduce((n, m) => n + (m.alive ? 1 : 0), 0);
  }

  get pendingPulses(): number {
    return this.pulses.length;
  }

  get coreFlare(): number {
    return this.flare;
  }
}

const EMPTY_DASH: number[] = [];
/** 2π / φ² ≈ 2.39996 rad — the golden angle, for mote placement. */
const GOLDEN_ANGLE = 2.399963;
const DASH_FLOW = [5, 9];
const DASH_STILL = [1.5, 7];
