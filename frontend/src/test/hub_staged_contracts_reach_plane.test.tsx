/**
 * Final staged AI Hub contracts, driven through the real PresenceStage.
 *
 * The helpers already had isolated tests. These assertions exist because a
 * correct helper with no production caller is still a staged capability.
 */

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ComponentProps } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { PresenceStage } from '../hub/PresenceStage';
import type { Surface } from '../hub/workspace';

const noop = () => {};

const chart: Surface = {
  id: 'gold',
  kind: 'chart',
  meaning: 'Gold this session',
  priority: 'primary',
  span: 6,
  pinned: false,
  key: 'gold',
  openedAt: 1,
  order: 0,
  data: { points: [3300, 3310, 3320] },
};

function stage(overrides: Partial<ComponentProps<typeof PresenceStage>> = {}) {
  return render(
    <PresenceStage
      presence={{ state: 'idle' } as never}
      surfaces={[chart]}
      focusedId={null}
      listening={false}
      muted={false}
      sttSupported={false}
      transcript={[{ who: 'ai', text: 'Reading the gold chart.', at: 1 }]}
      layout="auto"
      onCommand={noop}
      onTalk={noop}
      onStop={noop}
      onToggleMute={noop}
      onCloseSurface={noop}
      onPinSurface={noop}
      onExit={noop}
      {...overrides}
    />,
  );
}

beforeEach(() => {
  localStorage.clear();
  Object.defineProperty(window, 'innerWidth', { value: 420, configurable: true, writable: true });
});

describe('staged AI Hub contracts reach the production plane', () => {
  it('uses generated panel schema, accessibility metadata and narrow stack geometry', () => {
    stage();
    const panel = screen.getByLabelText('Gold this session');
    expect(panel).toHaveAttribute('data-panel-schema', 'generated');
    expect(panel).toHaveAttribute('data-panel-role', 'img');
    expect(panel).toHaveAttribute('data-layout-strategy', 'stack');
    expect(panel).toHaveStyle({ gridColumn: 'span 12' });

    const describedBy = panel.getAttribute('aria-describedby');
    expect(describedBy).toBeTruthy();
    expect(document.getElementById(describedBy!)).toHaveTextContent(/chart showing gold this session/i);
  });

  it('renders AI conversation through the operator cognitive stream, not an internal trace', () => {
    stage({
      transcript: [
        { who: 'user', text: 'What is gold doing?', at: 1 },
        { who: 'ai', text: 'Reading the gold chart.', at: 2 },
      ],
    });
    const line = screen.getByText('Reading the gold chart.').closest('li');
    expect(line).toHaveAttribute('data-cognitive-stream', 'operator');
    expect(screen.queryByText(/tool=|prompt=/i)).toBeNull();
  });
});

describe('camera and screen are separate browser consents', () => {
  it('opens neither source on page load', () => {
    const getUserMedia = vi.fn();
    const getDisplayMedia = vi.fn();
    Object.defineProperty(navigator, 'mediaDevices', {
      value: { getUserMedia, getDisplayMedia },
      configurable: true,
    });
    stage({ surfaces: [] });
    expect(getUserMedia).not.toHaveBeenCalled();
    expect(getDisplayMedia).not.toHaveBeenCalled();
  });

  it('camera selection asks only for camera permission', async () => {
    const getUserMedia = vi.fn().mockRejectedValue(new Error('fixture denied'));
    const getDisplayMedia = vi.fn();
    Object.defineProperty(navigator, 'mediaDevices', {
      value: { getUserMedia, getDisplayMedia },
      configurable: true,
    });
    stage({ surfaces: [] });
    fireEvent.click(screen.getByRole('button', { name: /hands/i }));
    await waitFor(() => expect(getUserMedia).toHaveBeenCalledTimes(1));
    expect(getDisplayMedia).not.toHaveBeenCalled();
  });

  it('screen selection asks only for display permission and can be turned off', async () => {
    // jsdom's HTMLMediaElement.play() is an unimplemented stub that returns
    // undefined; browsers return a Promise, which the preview code chains on.
    // Without this the stage crashes the moment the screen stream is committed.
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    const stop = vi.fn();
    const track = { stop, addEventListener: vi.fn() };
    const getUserMedia = vi.fn();
    const getDisplayMedia = vi.fn().mockResolvedValue({ getTracks: () => [track] });
    Object.defineProperty(navigator, 'mediaDevices', {
      value: { getUserMedia, getDisplayMedia },
      configurable: true,
    });
    stage({ surfaces: [] });

    const button = screen.getByRole('button', { name: /screen/i });
    fireEvent.click(button);
    await waitFor(() => expect(getDisplayMedia).toHaveBeenCalledTimes(1));
    expect(getUserMedia).not.toHaveBeenCalled();
    // getDisplayMedia is called synchronously on click, but the button only
    // reports pressed after the stream promise resolves and React commits the
    // state. Wait for that observable condition rather than the call.
    await waitFor(() => expect(button).toHaveAttribute('aria-pressed', 'true'));

    fireEvent.click(button);
    await waitFor(() => expect(stop).toHaveBeenCalled());
    await waitFor(() => expect(button).toHaveAttribute('aria-pressed', 'false'));
    play.mockRestore();
  });
});
