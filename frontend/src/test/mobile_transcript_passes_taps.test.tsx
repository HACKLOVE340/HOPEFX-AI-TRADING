/**
 * The recent-conversation hull must not swallow the artwork's taps on touch.
 *
 * Found by driving the hub at 390x844: the "Recent conversation" hull sits
 * exactly over the artwork's summon band, and its hull intercepted every
 * tap — Playwright's actionability check refused the click because
 * `li[data-cognitive-stream]` "intercepts pointer events". A phone operator
 * could not open the workspace from the artwork at all; the desktop hover
 * title the hull offers does not exist on touch, so the interception bought
 * nothing there. Display-only means the pointer passes through on narrow
 * viewports; desktop hover is untouched.
 */

import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { PresenceStage } from '../hub/PresenceStage';

const noop = () => {};

const TRANSCRIPT = [
  { who: 'user' as const, text: 'show me everything affecting gold', at: 1 },
  { who: 'ai' as const, text: 'No model vendor is reachable. The offline platform reference may still answer.', at: 2 },
];

function renderStage() {
  return render(
    <PresenceStage
      presence={{ state: 'idle' } as never}
      surfaces={[]}
      focusedId={null}
      listening={false}
      muted={false}
      sttSupported
      transcript={TRANSCRIPT}
      layout={'focus' as never}
      onCommand={noop}
      onTalk={noop}
      onStop={noop}
      onToggleMute={noop}
      onCloseSurface={noop}
      onPinSurface={noop}
      onExit={noop}
    />,
  );
}

const hull = () => screen.getByRole('list', { name: /recent conversation/i });

describe('the recent-conversation hull on a touch viewport', () => {
  it('lets taps pass through at phone width', () => {
    window.innerWidth = 390;
    window.dispatchEvent(new Event('resize'));
    renderStage();
    expect(hull().style.pointerEvents).toBe('none');
  });

  it('keeps desktop hover behaviour untouched', () => {
    window.innerWidth = 1440;
    window.dispatchEvent(new Event('resize'));
    renderStage();
    expect(hull().style.pointerEvents).toBe('');
  });
});
