/**
 * The last thing on a page can always be scrolled clear of the floating chrome.
 *
 * Measured at 390x844 on 2026-12-08 with Playwright: scrolled to the end of
 * /assistant, the composer's Send button (the page's last control, y 751-792)
 * sat under the support launcher (y 768-824), so it could not be scrolled
 * clear. With the spacer it ends at y 700. (The first report blamed the status
 * card's Copy button; a scrolled measurement showed that one was reachable.)
 * /system-status, /portfolio and /settings were clear before and after. The shell now
 * ends its scroller with a spacer as tall as the bottom-anchored floating
 * lanes reach up. It is derived from the lanes the controls actually claim,
 * not a guessed constant, so a moved or parked launcher changes it.
 */
import React from 'react';
import fs from 'node:fs';
import path from 'node:path';
import { act, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { CommandPalette } from '../components/CommandPalette';
import { FloatingClearance } from '../components/system/FloatingClearance';
import { LANE_GAP_PX, PALETTE_HINT_LANE, clearLanes, readFootprints, readLanes, reserveLane, scrollClearance } from '../hub/floatingLanes';

const VH = 844;

beforeEach(() => {
  clearLanes();
  Object.defineProperty(window, 'innerHeight', { configurable: true, value: VH });
});

describe('scrollClearance', () => {
  it('is zero with nothing floating', () => {
    expect(scrollClearance([], VH)).toBe(0);
  });

  it('clears a launcher anchored to the bottom edge, plus the lane gap', () => {
    const launcher = { x: 334, y: VH - 20 - 56, width: 56, height: 56 };
    expect(scrollClearance([launcher], VH)).toBe(20 + 56 + LANE_GAP_PX);
  });

  it('ignores a rail (the sidebar), a tall panel and a lane in the middle of the screen', () => {
    const rail = { x: 0, y: 0, width: 260, height: VH };
    const tall = { x: 0, y: 100, width: 390, height: 700 };
    const middle = { x: 300, y: 300, width: 56, height: 56 };
    expect(scrollClearance([rail, tall, middle], VH)).toBe(0);
  });

  it('takes the highest of several bottom lanes', () => {
    const hint = { x: 24, y: VH - 24 - 34, width: 100, height: 34 };
    const launcher = { x: 334, y: VH - 20 - 56, width: 56, height: 56 };
    expect(scrollClearance([hint, launcher], VH)).toBe(20 + 56 + LANE_GAP_PX);
  });
});

describe('the ⌘K hint records its corner', () => {
  it('records a footprint where it sits, which no floater dodges but the page clears', () => {
    render(
      <MemoryRouter>
        <CommandPalette />
      </MemoryRouter>,
    );
    const hint = screen.getByTitle('Open command palette (Cmd+K)');
    vi.spyOn(hint, 'getBoundingClientRect').mockReturnValue({
      x: 24, y: VH - 24 - 34, width: 100, height: 34, top: VH - 58, left: 24, right: 124, bottom: VH - 24, toJSON: () => ({}),
    } as DOMRect);
    // Any lane change makes the hint settle again; a far-away lane moves nothing.
    act(() => reserveLane('elsewhere', { x: 600, y: 10, width: 10, height: 10 }));
    expect(readLanes().find((l) => l.x === 24 && l.width === 100)).toBeUndefined();
    const own = readFootprints().find((l) => l.x === 24 && l.width === 100);
    expect(own).toBeDefined();
    expect(own!.y + own!.height).toBe(VH - 24);
    expect(PALETTE_HINT_LANE).toBeTruthy();
  });
});

describe('the shell ends its scroller with the clearance', () => {
  it('renders a spacer as tall as the lanes reach, and follows them', () => {
    const { container } = render(<FloatingClearance />);
    const spacer = container.querySelector('[data-floating-clearance]') as HTMLElement;
    expect(spacer).not.toBeNull();
    expect(spacer.getAttribute('aria-hidden')).toBe('true');
    expect(spacer.style.height).toBe('0px');
    act(() => reserveLane('support-launcher-test', { x: 334, y: VH - 76, width: 56, height: 56 }));
    expect(spacer.style.height).toBe(`${76 + LANE_GAP_PX}px`);
  });

  it('is the last child of the app shell scroller', () => {
    const app = fs.readFileSync(path.resolve(__dirname, '../App.tsx'), 'utf8');
    const start = app.indexOf('className="app-shell-scroller"');
    expect(start).toBeGreaterThan(-1);
    const after = app.slice(start);
    const close = after.indexOf('</div>\n      </main>');
    expect(close).toBeGreaterThan(-1);
    expect(after.slice(0, close)).toMatch(/<FloatingClearance \/>\s*$/);
  });
});
