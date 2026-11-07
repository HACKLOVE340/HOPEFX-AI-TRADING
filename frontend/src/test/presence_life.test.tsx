/**
 * The presence life engine (ADR 0049) — the picture is alive exactly as much
 * as the evidence is alive.
 *
 * What these tests pin down:
 *  - channel levels are a derivation from the real inputs, with a three-valued
 *    vocabulary: flowing / present-but-still / dark;
 *  - a channel CHANGE sends a pulse to the core; the first scene does not;
 *  - a dead presence draws nothing — the canvas clears and stays empty;
 *  - motes are pooled, never unbounded;
 *  - the speech envelope is bounded, and only exists while speaking is true;
 *  - the picture mounts the life layer as presentation (aria-hidden), and the
 *    layer reports itself inactive where there is no canvas to draw on.
 */

import { describe, expect, it, vi } from 'vitest';
import { render } from '@testing-library/react';

import { PresenceLife, speechEnvelope, resolvePalette, attentionTransform } from '../hub/presenceLife';
import { channelLevels, type PresenceInputs } from '../hub/presence';
import { PresencePicture } from '../hub/PresencePicture';
import type { Presence } from '../hub/presence';

function inputs(over: Partial<PresenceInputs> = {}): PresenceInputs {
  return {
    wsStatus: 'connected',
    feedStale: false,
    micOpen: false,
    speaking: false,
    jobsRunning: 0,
    jobsQueued: 0,
    riskHeadroom: 1,
    alert: null,
    providersReachable: 2,
    ...over,
  };
}

function mockCtx() {
  const gradient = { addColorStop: vi.fn() };
  return {
    clearRect: vi.fn(),
    save: vi.fn(),
    restore: vi.fn(),
    beginPath: vi.fn(),
    moveTo: vi.fn(),
    lineTo: vi.fn(),
    quadraticCurveTo: vi.fn(),
    arc: vi.fn(),
    ellipse: vi.fn(),
    fill: vi.fn(),
    stroke: vi.fn(),
    fillRect: vi.fn(),
    setLineDash: vi.fn(),
    lineDashOffset: 0,
    createRadialGradient: vi.fn(() => gradient),
    globalAlpha: 1,
    strokeStyle: '' as string | CanvasGradient,
    fillStyle: '' as string | CanvasGradient,
  };
}

function presence(over: Partial<Presence> = {}): Presence {
  return {
    state: 'idle',
    reason: 'Nothing needs you right now.',
    tone: 'ok',
    intensity: 0.4,
    riskHeadroom: 1,
    headroomKnown: true,
    ...over,
  };
}

describe('channelLevels — the same inputs, read per panel', () => {
  it('reads everything flowing when the system is healthy', () => {
    const c = channelLevels(inputs());
    expect(c.presence).toBe(1);
    expect(c.modelRoute).toBe(1);
    expect(c.risk).toBe(1);
    expect(c.market).toBe(1);
  });

  it('goes dark where there is no data, and still where nothing moved', () => {
    const c = channelLevels(inputs({ feedStale: true, wsStatus: 'error', providersReachable: 0 }));
    expect(c.presence).toBe(0);
    expect(c.modelRoute).toBe(0);
    expect(c.market).toBe(0);
  });

  it('never draws a live channel for a value nobody measured', () => {
    const c = channelLevels(inputs({ riskHeadroom: null, providersReachable: null }));
    expect(c.risk).toBe(0.5);
    expect(c.modelRoute).toBe(0.5);
  });

  it('shows agent work running, not just existing', () => {
    expect(channelLevels(inputs({ jobsRunning: 2 })).agents).toBe(1);
    expect(channelLevels(inputs({ jobsQueued: 3 })).agents).toBe(0.5);
  });
});


function engineScene(channels: Record<string, number>) {
  return {
    state: 'idle' as const, tone: 'ok' as const, intensity: 0.4, speaking: false,
    channels,
  };
}

describe('PresenceLife — the engine', () => {
  it('clears the frame and draws nothing for a dead presence', () => {
    const engine = new PresenceLife();
    engine.setPalette({ glow: 'white', glowBright: 'white', ok: 'white', info: 'white', warn: 'white', bad: 'white', faint: 'white' });
    engine.setScene({ state: 'offline', tone: 'dead', intensity: 1, speaking: false, channels: {} });
    engine.tick(0.5);
    const ctx = mockCtx();
    engine.render(ctx as never);
    expect(engine.framesDrawn).toBe(1);
    // cleared once by render; nothing else painted
    expect(ctx.clearRect).toHaveBeenCalledTimes(1);
    expect(ctx.beginPath).not.toHaveBeenCalled();
  });

  it('sends a pulse when a channel changes, and not on arrival', () => {
    const engine = new PresenceLife();
    const channels = { presence: 1, modelRoute: 1, agents: 0.5, risk: 0.5, market: 1 };
    engine.setScene({ state: 'idle', tone: 'ok', intensity: 0.4, speaking: false, channels });
    expect(engine.pendingPulses).toBe(0);

    engine.setScene({ state: 'idle', tone: 'ok', intensity: 0.4, speaking: false, channels: { ...channels, market: 0 } });
    expect(engine.pendingPulses).toBe(1);

    engine.setScene({ state: 'idle', tone: 'ok', intensity: 0.4, speaking: false, channels: { ...channels, market: 0 } });
    expect(engine.pendingPulses).toBe(1); // same level twice — no new news

    engine.tick(1); // the pulse travels the full 0.9s and arrives
    expect(engine.pendingPulses).toBe(0);
    expect(engine.coreFlare).toBeGreaterThan(0);
    engine.tick(2); // then the flare decays away
    expect(engine.coreFlare).toBe(0);
  });

  it('bounds motes to the pool however long the system works', () => {
    const engine = new PresenceLife();
    engine.setScene({ state: 'explaining', tone: 'ok', intensity: 1, speaking: false, channels: {} });
    for (let i = 0; i < 400; i += 1) engine.tick(0.1);
    expect(engine.activeMotes).toBeLessThanOrEqual(96);
    expect(engine.activeMotes).toBeGreaterThan(10);
  });

  it('bounds the speech envelope and keeps the core eager while speaking', () => {
    for (let i = 0; i < 200; i += 1) {
      const e = speechEnvelope(i * 0.037);
      expect(e).toBeGreaterThanOrEqual(0.05);
      expect(e).toBeLessThanOrEqual(1);
    }
    const engine = new PresenceLife();
    engine.setScene({ state: 'speaking', tone: 'ok', intensity: 0.4, speaking: true, channels: {} });
    engine.tick(0.2);
    expect(engine.coreFlare).toBeGreaterThan(0);
    engine.setScene({ state: 'speaking', tone: 'ok', intensity: 0.4, speaking: false, channels: {} });
    engine.tick(2);
    expect(engine.coreFlare).toBe(0); // speech stops, the eagerness decays away
  });

  it('paints with the palette it was given, and skips layers it has no colour for', () => {
    const engine = new PresenceLife();
    engine.setPalette(resolvePalette({ getPropertyValue: (n: string) => (n === '--scene-glow' ? 'aliceblue' : '') } as CSSStyleDeclaration));
    engine.setScene({ state: 'idle', tone: 'ok', intensity: 0.4, speaking: false, channels: { presence: 1, market: 1 } });
    engine.tick(0.1);
    const ctx = mockCtx();
    engine.render(ctx as never);
    expect(ctx.strokeStyle).toBe('aliceblue');
  });
});

describe('PresencePicture — the life layer mounts as presentation', () => {
  it('renders the canvas layer aria-hidden and reports the engine state', () => {
    const { container } = render(
      <PresencePicture presence={presence()} onOpen={() => {}} />,
    );
    const canvas = container.querySelector('canvas.ppic-life');
    expect(canvas).not.toBeNull();
    expect(canvas?.getAttribute('aria-hidden')).toBe('true');
    // jsdom has no 2D context: the engine is honestly "still" there.
    expect(container.querySelector('figure.ppic')?.getAttribute('data-life')).toBe('still');
  });
});

// ── ADR 0050: the voice the core shows is the voice the operator hears ──────

describe('voiceLevel — measured, never estimated', () => {
  it('clamps measurements into 0..1 and turns nothing-measurable into null', async () => {
    vi.resetModules();
    const mod = await import('../hub/voiceLevel');
    expect(mod.currentVoiceLevel()).toBeNull();
    mod.publishVoiceLevel(0.42);
    expect(mod.currentVoiceLevel()).toBe(0.42);
    mod.publishVoiceLevel(5);
    expect(mod.currentVoiceLevel()).toBe(1);
    mod.publishVoiceLevel(Number.NaN);
    expect(mod.currentVoiceLevel()).toBeNull();
    mod.publishVoiceLevel(null);
    expect(mod.currentVoiceLevel()).toBeNull();
  });

  it('measures the owned audio element while it plays, and detaches cleanly', async () => {
    vi.resetModules();
    // jsdom's native rAF exists but never fires; force a timer-backed one so
    // the measurement loop actually steps.
    const win = window as unknown as { requestAnimationFrame?: (cb: (t: number) => void) => number; cancelAnimationFrame?: (id: number) => void; AudioContext?: unknown };
    win.requestAnimationFrame = (cb) => window.setTimeout(() => cb(performance.now()), 0) as unknown as number;
    win.cancelAnimationFrame = (id) => window.clearTimeout(id as unknown as ReturnType<typeof setTimeout>);
    class FakeAnalyser {
      fftSize = 256;
      buf = new Float32Array(256);
      connect() { /* wired */ }
      disconnect() { /* torn down */ }
      getFloatTimeDomainData(target: Float32Array) { target.set(this.buf); }
    }
    const analyser = new FakeAnalyser();
    for (let i = 0; i < analyser.buf.length; i += 1) analyser.buf[i] = 0.2 * Math.sin((i / analyser.buf.length) * Math.PI * 6);
    class FakeSource { connect() { /* wired */ } disconnect() { /* torn down */ } }
    class FakeCtx {
      destination = {};
      analyserInstance = analyser;
      resume() { return Promise.resolve(); }
      createMediaElementSource() { return new FakeSource(); }
      createAnalyser() { return this.analyserInstance; }
    }
    win.AudioContext = FakeCtx;

    const mod = await import('../hub/voiceLevel');
    const el = document.createElement('audio');
    mod.attachVoiceLevel(el);
    await new Promise((r) => setTimeout(r, 20));
    const measured = mod.currentVoiceLevel();
    expect(measured).not.toBeNull();
    expect(measured!).toBeGreaterThan(0.3); // rms of a 0.2 sine ≈ 0.141 → ×2.5 ≈ 0.35
    expect(measured!).toBeLessThanOrEqual(1);

    mod.detachVoiceLevel();
    expect(mod.currentVoiceLevel()).toBeNull();
    delete win.AudioContext;
  });

  it('attaches nothing and reports null when the browser has no audio API', async () => {
    vi.resetModules();
    const mod = await import('../hub/voiceLevel');
    const el = document.createElement('audio');
    mod.attachVoiceLevel(el); // jsdom: no AudioContext — must not throw
    expect(mod.currentVoiceLevel()).toBeNull();
  });
});

describe('PresenceLife — the voice hierarchy: measured > documented > silence', () => {
  const PALETTE = { glow: 'white', glowBright: 'white', ok: 'white', info: 'white', warn: 'white', bad: 'white', faint: 'white' };

  it('a measured level drives the core in place of the synthetic envelope', () => {
    const loud = new PresenceLife();
    loud.setPalette(PALETTE);
    loud.setScene({ state: 'speaking', tone: 'ok', intensity: 0.4, speaking: true, speechLevel: 0.9, channels: {} });
    loud.tick(0.1);
    const loudFlare = loud.coreFlare;
    const quiet = new PresenceLife();
    quiet.setPalette(PALETTE);
    quiet.setScene({ state: 'speaking', tone: 'ok', intensity: 0.4, speaking: true, speechLevel: 0.1, channels: {} });
    quiet.tick(0.1);
    // The floor is 0.10 + 0.30·level; decay has not touched a fresh flare.
    expect(loudFlare).toBeCloseTo(0.10 + 0.30 * 0.9, 5);
    expect(quiet.coreFlare).toBeCloseTo(0.10 + 0.30 * 0.1, 5);
    expect(loudFlare).toBeGreaterThan(quiet.coreFlare);
  });

  it('null level never masquerades as a silent room — the envelope carries it', () => {
    const engine = new PresenceLife();
    engine.setPalette(PALETTE);
    engine.setScene({ state: 'speaking', tone: 'ok', intensity: 0.4, speaking: true, speechLevel: null, channels: {} });
    engine.tick(0.1);
    // Envelope floor is bounded in [0.10+0.30·0.05, 0.10+0.30·1]; a pinned-zero
    // lie would read 0.
    expect(engine.coreFlare).toBeGreaterThanOrEqual(0.10);
    expect(engine.coreFlare).toBeLessThanOrEqual(0.40);
  });

  it('silence when nothing is speaking, whatever was measured before', () => {
    const engine = new PresenceLife();
    engine.setPalette(PALETTE);
    engine.setScene({ state: 'speaking', tone: 'ok', intensity: 0.4, speaking: true, speechLevel: 1, channels: {} });
    engine.tick(0.1);
    engine.setScene({ state: 'speaking', tone: 'ok', intensity: 0.4, speaking: false, speechLevel: 1, channels: {} });
    engine.tick(2);
    expect(engine.coreFlare).toBe(0);
  });
});

// ── ADR 0051: the whole figure answers, and each region says where its
//    evidence lives ──────────────────────────────────────────────────────────

describe('PresenceLife — the body is the interface', () => {
  const PALETTE = { glow: 'white', glowBright: 'white', ok: 'white', info: 'white', warn: 'white', bad: 'white', faint: 'white' };

  it('draws every body region whose channel flows', () => {
    const engine = new PresenceLife();
    engine.setPalette(PALETTE);
    engine.setScene({
      state: 'idle', tone: 'ok', intensity: 0.4, speaking: false,
      channels: { presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 },
    });
    engine.tick(0.1);
    engine.render(mockCtx() as never);
    // Paint order: spine, then the risk yoke, then limbs (arms keep their
    // precedence at the shoulder junction).
    expect(engine.lastFrameParts).toEqual(['spine', 'guard', 'leftArm', 'rightArm', 'leftLeg', 'rightLeg']);
  });

  it('a dark channel visibly dims its part of the body', () => {
    const engine = new PresenceLife();
    engine.setPalette(PALETTE);
    engine.setScene({
      state: 'idle', tone: 'ok', intensity: 0.4, speaking: false,
      channels: { presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 0 },
    });
    engine.tick(0.1);
    engine.render(mockCtx() as never);
    expect(engine.lastFrameParts).not.toContain('leftLeg');
    expect(engine.lastFrameParts).not.toContain('rightLeg');
    expect(engine.lastFrameParts).toContain('spine');
  });

  it('a dead presence draws no body at all', () => {
    const engine = new PresenceLife();
    engine.setPalette(PALETTE);
    engine.setScene({
      state: 'offline', tone: 'dead', intensity: 1, speaking: false,
      channels: { presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 },
    });
    engine.tick(0.1);
    engine.render(mockCtx() as never);
    expect(engine.lastFrameParts).toEqual([]);
  });

  it('the voice loudens the spine, not the limbs', () => {
    const widthsAt = (speechLevel: number | null) => {
      const engine = new PresenceLife();
      engine.setPalette(PALETTE);
      engine.setScene({
        state: 'speaking', tone: 'ok', intensity: 0.5, speaking: true, speechLevel,
        channels: { presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 },
      });
      engine.tick(0.1);
      const ctx = mockCtx();
      const widths: number[] = [];
      (ctx as unknown as { stroke: () => void }).stroke = vi.fn(() => widths.push((ctx as unknown as { lineWidth: number }).lineWidth));
      engine.render(ctx as never);
      return widths;
    };
    const loud = widthsAt(1);
    const quiet = widthsAt(null);
    // The spine's bright core line (full voice: 1.4+1.2+2.2 = 4.8; fallback
    // envelope: narrower). Both frames draw the same limb count — the gain is
    // in the spine's width, not in which parts exist.
    expect(loud.length).toBe(quiet.length);
    expect(Math.max(...loud)).toBeGreaterThan(Math.max(...quiet));
  });
  it('risk rides the shoulders, and only there', () => {
    const engine = new PresenceLife();
    engine.setPalette(PALETTE);
    engine.setScene({
      state: 'idle', tone: 'ok', intensity: 0.4, speaking: false,
      channels: { presence: 0, modelRoute: 0, agents: 0, risk: 1, market: 0 },
    });
    engine.tick(0.1);
    engine.render(mockCtx() as never);
    expect(engine.lastFrameParts).toEqual(['guard']);
  });

  it('a barge-in flares the body, then it settles', () => {
    const engine = new PresenceLife();
    engine.setPalette(PALETTE);
    engine.setScene({
      state: 'speaking', tone: 'ok', intensity: 0.5, speaking: true,
      channels: { presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 },
    });
    engine.tick(0.1);
    // The cut, exactly as presence.ts documents it: speech sounding one
    // frame, the microphone owning the next.
    engine.setScene({
      state: 'listening', tone: 'ok', intensity: 0.5, speaking: false,
      channels: { presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 },
    });
    engine.tick(0.05);
    const atCut = engine.interruptGlow;
    expect(atCut).toBeGreaterThan(0.5);
    engine.tick(1.2);
    expect(engine.interruptGlow).toBeLessThan(atCut / 3);
    // Listening that was never speaking is attention, not interruption.
    const calm = new PresenceLife();
    calm.setPalette(PALETTE);
    calm.setScene({
      state: 'listening', tone: 'ok', intensity: 0.5, speaking: false,
      channels: { presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 },
    });
    calm.tick(0.05);
    expect(calm.interruptGlow).toBe(0);
  });

  it('thinking sends a visible crest up the spine', () => {
    const widthsAt = (elapsed: number) => {
      const engine = new PresenceLife();
      engine.setPalette(PALETTE);
      engine.setScene({
        state: 'thinking', tone: 'ok', intensity: 0.5, speaking: false,
        channels: { presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 },
      });
      engine.tick(elapsed);
      const ctx = mockCtx();
      const widths: number[] = [];
      (ctx as unknown as { stroke: () => void }).stroke = vi.fn(() => widths.push((ctx as unknown as { lineWidth: number }).lineWidth));
      engine.render(ctx as never);
      return widths;
    };
    const early = widthsAt(0.01);
    const later = widthsAt(1.6);
    // Same strokes drawn, different crest position: the wave climbs.
    expect(early.length).toBe(later.length);
    expect(early.length).toBeGreaterThan(0);
    const crestIndex = (ws: number[]) => ws.indexOf(Math.max(...ws));
    expect(crestIndex(later)).not.toBe(crestIndex(early));
  });
  it('the artwork leans toward the panel that last made news', () => {
    const leanAfter = (channels: Record<string, number>, pulses: string[], steps = 40) => {
      const engine = new PresenceLife();
      engine.setPalette(PALETTE);
      // The scene carries the levels; the pulse log is fed by changes.
      engine.setScene({
        state: 'idle', tone: 'ok', intensity: 0.4, speaking: false,
        channels: Object.fromEntries(Object.keys(channels).map((k) => [k, 0])),
      });
      engine.tick(0.1);
      engine.setScene({ ...engineScene(channels), channels });
      void pulses;
      engine.tick(0.1);
      for (let i = 0; i < steps; i++) engine.tick(0.1);
      return engine.attentionLean;
    };
    // Presence alone: the panel sits left of the core, so the lean is left.
    const left = leanAfter({ presence: 1, modelRoute: 0, agents: 0, risk: 0, market: 0 }, ['presence']);
    expect(left.x).toBeLessThan(0);
    // Market alone: the panel sits below the core, so the lean is down.
    const down = leanAfter({ presence: 0, modelRoute: 0, agents: 0, risk: 0, market: 1 }, ['market']);
    expect(down.y).toBeGreaterThan(0);
    // No channels: the artwork rests at centre.
    const still = leanAfter({ presence: 0, modelRoute: 0, agents: 0, risk: 0, market: 0 }, []);
    expect(still.x).toBe(0);
    expect(still.y).toBe(0);
    // Bounded by construction.
    expect(Math.abs(left.x)).toBeLessThanOrEqual(12.01);
    expect(Math.abs(down.y)).toBeLessThanOrEqual(9.01);
  });

  it('away rests the artwork; the transform is a bounded translate3d', () => {
    const engine = new PresenceLife();
    engine.setPalette(PALETTE);
    engine.setScene({
      state: 'idle', tone: 'ok', intensity: 0.4, speaking: false, operatorAttention: 'away',
      channels: { presence: 1, modelRoute: 0, agents: 0, risk: 0, market: 0 },
    });
    for (let i = 0; i < 40; i++) engine.tick(0.1);
    // Away: the artwork rests — animating to an empty room is wasted frames.
    expect(engine.attentionLean.x).toBe(0);
    expect(engine.attentionLean.y).toBe(0);
    engine.setScene({
      state: 'idle', tone: 'ok', intensity: 0.4, speaking: false,
      channels: { presence: 1, modelRoute: 0, agents: 0, risk: 0, market: 0 },
    });
    for (let i = 0; i < 40; i++) engine.tick(0.1);
    expect(engine.attentionLean.x).toBeLessThan(0); // presence panel is left
    // And the transform string reads the same arithmetic.
    expect(attentionTransform({ x: -3.005, y: 2 })).toBe('translate3d(-3.00px, 2.00px, 0)');
  });
});
