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

import { PresenceLife, speechEnvelope, resolvePalette } from '../hub/presenceLife';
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
