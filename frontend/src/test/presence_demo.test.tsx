import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { cleanup } from '@testing-library/react';
import { demoSceneAt } from '../hub/presenceDemo';
import { PresencePicture } from '../hub/PresencePicture';

afterEach(cleanup);

describe('the demo harness — labelled evidence, or nothing', () => {
  it('cycles states in the declared order, never offline', () => {
    const seen: string[] = [];
    for (let ms = 0; ms < 16_000; ms += 500) {
      const scene = demoSceneAt(ms);
      if (seen[seen.length - 1] !== scene.presence.state) seen.push(scene.presence.state);
      expect(scene.presence.state).not.toBe('offline');
      expect(scene.presence.reason).toContain('not live');
    }
    expect(seen).toEqual(['idle', 'listening', 'thinking', 'speaking']);
  });

  it('every channel stays within the bounded band', () => {
    for (let ms = 0; ms < 20_000; ms += 137) {
      const { channels } = demoSceneAt(ms);
      for (const level of Object.values(channels)) {
        expect(level).toBeGreaterThanOrEqual(0.05);
        expect(level).toBeLessThanOrEqual(1);
      }
    }
  });

  it('speaking only in the speaking phase', () => {
    expect(demoSceneAt(13_000).speaking).toBe(true);
    expect(demoSceneAt(1_000).speaking).toBe(false);
  });

  it('without the parameter the picture is untouched; with it, badged', () => {
    window.history.replaceState(null, '', '/');
    const { container } = render(<PresencePicture presence={{
      state: 'idle', reason: '', tone: 'ok', intensity: 0.4, riskHeadroom: null, headroomKnown: false,
    }} channels={{ presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 }} onOpen={() => {}} />);
    expect(container.querySelector('.ppic-demo-chip')).toBeNull();
    window.history.replaceState(null, '', '/?presenceDemo=1');
    const demoed = render(<PresencePicture presence={{
      state: 'idle', reason: '', tone: 'ok', intensity: 0.4, riskHeadroom: null, headroomKnown: false,
    }} channels={{ presence: 1, modelRoute: 1, agents: 1, risk: 1, market: 1 }} onOpen={() => {}} />);
    expect(demoed.getByRole('status').textContent).toContain('demo evidence');
    expect(screen.getByRole('status').textContent).toContain('not live');
  });
});
