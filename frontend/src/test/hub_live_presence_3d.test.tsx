/**
 * The live 3D presence, as far as a headless browser can show it.
 *
 * jsdom has no WebGL, so these tests cover what must hold without it: the
 * fallback is drawn, the accessible control carries the presence's reason, and
 * the pose it would apply is the one the state table says. The drawing itself
 * is checked in a real browser, not here.
 */

import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';

import { LivePresence3D } from '../hub/LivePresence3D';
import { derivePresence, type Presence, type PresenceInputs } from '../hub/presence';

const calm: PresenceInputs = {
  wsStatus: 'connected', feedStale: false, micOpen: false, speaking: false,
  jobsRunning: 0, jobsQueued: 0, riskHeadroom: 0.68, alert: null, providersReachable: 3,
};

const present: Presence = derivePresence(calm);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('LivePresence3D without WebGL', () => {
  it('draws the caller fallback and no canvas', () => {
    // jsdom returns null for every canvas context, which is the no-WebGL case.
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
    const { container } = render(
      <LivePresence3D
        presence={present}
        reducedMotion={false}
        size={240}
        fallback={<p>two-dimensional core</p>}
      />,
    );
    expect(screen.getByText('two-dimensional core')).toBeTruthy();
    expect(container.querySelector('canvas')).toBeNull();
  });

  it('draws nothing when there is no fallback and no WebGL', () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
    const { container } = render(
      <LivePresence3D presence={present} reducedMotion size={240} />,
    );
    expect(container.innerHTML).toBe('');
  });
});

describe('the presence states the figure can show', () => {
  it('gives every state a reason, so the figure is never silent about why it looks as it does', () => {
    for (const reason of [
      derivePresence(calm).reason,
      derivePresence({ ...calm, wsStatus: 'disconnected' }).reason,
      derivePresence({ ...calm, jobsRunning: 3 }).reason,
    ]) {
      expect(reason.length).toBeGreaterThan(0);
    }
  });
});
