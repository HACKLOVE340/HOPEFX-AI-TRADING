/**
 * The presence on screen.
 *
 * The canvas is decorative — it is `aria-hidden`, and everything it expresses is
 * also expressed in text. That is not a concession to accessibility; it is the
 * same rule the rest of this codebase follows, that colour and motion are never
 * the only carrier of meaning (§27), and it is what makes the presence usable
 * with the sound off, with a screen reader, or with reduced motion on.
 *
 * The caption is load-bearing for a second reason: it is the same sentence the
 * AI speaks. One string, three consumers — spoken audio, visible caption,
 * screen-reader announcement — so they cannot drift apart.
 */

import { describe, it, expect, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { PresenceCore } from '../hub/PresenceCore';
import { PRESENCE_STATES, derivePresence, type Presence, type PresenceInputs } from '../hub/presence';

const calm: PresenceInputs = {
  wsStatus: 'connected', feedStale: false, micOpen: false, speaking: false,
  jobsRunning: 0, jobsQueued: 0, riskHeadroom: 0.68, alert: null, providersReachable: 3,
};

describe('everything the canvas says is also said in text', () => {
  it('shows the reason as a caption', () => {
    render(<PresenceCore presence={derivePresence(calm)} />);
    expect(screen.getByText(/Nothing needs you/)).toBeTruthy();
  });

  it('announces state changes politely rather than interrupting', () => {
    render(<PresenceCore presence={derivePresence(calm)} />);
    const live = screen.getByRole('status');
    expect(live.getAttribute('aria-live')).toBe('polite');
  });

  it('hides the canvas from assistive technology', () => {
    // It is decoration. The text beside it is the real content.
    const { container } = render(<PresenceCore presence={derivePresence(calm)} />);
    const canvas = container.querySelector('canvas');
    expect(canvas).toBeTruthy();
    expect(canvas?.getAttribute('aria-hidden')).toBe('true');
  });

  it('names the state in words, never only in colour', () => {
    render(<PresenceCore presence={derivePresence({ ...calm, feedStale: true })} />);
    expect(screen.getByText(/degraded/i)).toBeTruthy();
  });

  it('gives the whole presence an accessible name', () => {
    render(<PresenceCore presence={derivePresence(calm)} />);
    expect(screen.getByLabelText(/presence/i)).toBeTruthy();
  });
});

describe('every state the machine can produce, renders', () => {
  it.each(PRESENCE_STATES)('renders %s without crashing and labels it', (state) => {
    const presence = { state, reason: `reason for ${state}`, tone: 'ok' as const, intensity: 0.5, riskHeadroom: 0.68, headroomKnown: true };
    render(<PresenceCore presence={presence} />);
    expect(screen.getByText(`reason for ${state}`)).toBeTruthy();
  });
});

describe('risk headroom', () => {
  it('shows the headroom when it is known', () => {
    render(<PresenceCore presence={derivePresence(calm)} />);
    expect(screen.getByText('68%')).toBeTruthy();
  });

  it('says unknown rather than drawing a full ring for a number nobody has', () => {
    render(<PresenceCore presence={derivePresence({ ...calm, riskHeadroom: null })} />);
    expect(screen.queryByText('100%')).toBeNull();
    expect(screen.getByText('Not measured')).toBeTruthy();
    expect(screen.getByText('—')).toBeTruthy();
  });

  it('sweeps the risk ring from the numeric measurement, not a percentage in the reason', () => {
    const arcs: number[][] = [];
    const context = new Proxy({}, {
      get: (_target, key) => key === 'arc'
        ? (...args: number[]) => { arcs.push(args); }
        : key === 'createRadialGradient'
          ? () => ({ addColorStop: () => {} })
          : () => {},
      set: () => true,
    }) as unknown as CanvasRenderingContext2D;
    const contextSpy = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context);
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { callback(0); return 1; });
    vi.stubGlobal('cancelAnimationFrame', () => {});

    const { unmount } = render(<PresenceCore presence={{
      state: 'speaking',
      reason: 'Misleading prose says 99% of risk headroom remains.',
      tone: 'info',
      intensity: 0.8,
      riskHeadroom: 0.47,
      headroomKnown: true,
    }} reducedMotion />);

    const ringSweeps = arcs
      .filter(([, , radius]) => radius === 300 * 0.66)
      .map(([, , , start, end]) => end! - start!);
    expect(ringSweeps).toHaveLength(2);
    expect(ringSweeps[0]).toBeCloseTo(Math.PI * 2);
    expect(ringSweeps[1]).toBeCloseTo(Math.PI * 2 * 0.47);

    unmount();
    contextSpy.mockRestore();
    vi.unstubAllGlobals();
  });

  it.each(['speaking', 'listening', 'degraded', 'offline', 'high alert', 'critical alert'] as const)(
    'uses measured headroom for %s even when the reason contains a misleading percentage',
    (state) => {
      const presence: Presence = {
        state: state === 'high alert' || state === 'critical alert' ? 'alerting' : state,
        reason: 'Misleading prose says 99% of risk headroom remains.',
        tone: state === 'offline' ? 'dead' : state === 'high alert' ? 'warn' : state === 'critical alert' ? 'bad' : 'info',
        intensity: 0.5,
        riskHeadroom: 0.47,
        headroomKnown: true,
      };
      render(<PresenceCore presence={presence} />);
      expect(screen.getByText('47%')).toBeTruthy();
      expect(screen.getByText('Within limits')).toBeTruthy();
      cleanup();
    },
  );

  it.each(['speaking', 'listening', 'degraded', 'offline', 'high alert', 'critical alert'] as const)(
    'keeps unknown headroom as a dash for %s rather than fabricating zero',
    (state) => {
      const presence: Presence = {
        state: state === 'high alert' || state === 'critical alert' ? 'alerting' : state,
        reason: 'Misleading prose says 99% of risk headroom remains.',
        tone: state === 'offline' ? 'dead' : state === 'high alert' ? 'warn' : state === 'critical alert' ? 'bad' : 'info',
        intensity: 0.5,
        riskHeadroom: null,
        headroomKnown: false,
      };
      render(<PresenceCore presence={presence} />);
      expect(screen.getByText('—')).toBeTruthy();
      expect(screen.getByText('Not measured')).toBeTruthy();
      expect(screen.queryByText('0%')).toBeNull();
      cleanup();
    },
  );
});

describe('reduced motion', () => {
  it('keeps the numbers when the animation is off', () => {
    // The failure mode to avoid: reduced motion removing the animation AND the
    // information the animation was carrying.
    render(<PresenceCore presence={derivePresence(calm)} reducedMotion />);
    expect(screen.getByText('68%')).toBeTruthy();
    expect(screen.getByText(/Nothing needs you/)).toBeTruthy();
  });
});
