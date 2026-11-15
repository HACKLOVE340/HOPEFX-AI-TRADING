/**
 * Two floating controls, one corner.
 *
 * `presenceDock.ts` was built so the presence "never silently covers
 * something": `dockFor` takes an `avoid` list, tries each corner, and reports
 * the overlap when every corner collides. That machinery works. Nothing ever
 * passed it a rect — `PresenceAnywhereMount` never set `avoid` — so it chose
 * `bottom-right` on every page, which is exactly where the support launcher
 * sits. Measured in Chromium at 1440x1000 on /dashboard: the launcher occupies
 * (1358,924)-(1414,980) and the presence panel (1320,880)-(1416,1351). They
 * intersect, and the launcher's z-index of 1200 puts it on top of a control at
 * z-40 — so the presence was not merely ugly there, part of it was unclickable.
 *
 * A guard that can never open is the `hopefx-dead-controls` shape. These tests
 * hold the wiring, not the algorithm: the algorithm already had a test.
 */
import React from 'react';
import { act, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import fs from 'node:fs';
import path from 'node:path';

import {
  LAUNCHER_RIGHT_PX,
  LAUNCHER_SIZE_PX,
  PANEL_ABOVE_LAUNCHER_PX,
  PANEL_HEIGHT_PX,
  PANEL_RIGHT_PX,
  PANEL_WIDTH_PX,
  SLIVER_HEIGHT_PX,
  SLIVER_WIDTH_PX,
  liftToClearLanes,
  launcherRect,
  panelRect,
} from '../components/ai/AISupportWidget';
import AISupportWidget from '../components/ai/AISupportWidget';
import { ASK_DOCK_LANE, SIDEBAR_LANE as SIDEBAR_LANE_FOR_TEST, SUPPORT_PANEL_LANE, LANE_GAP_PX, clearLanes, releaseLane, reserveLane, readLanes } from '../hub/floatingLanes';
import { PresenceAnywhereMount } from '../hub/PresenceAnywhereMount';
import { PresenceStage } from '../hub/PresenceStage';
import { CommandPalette } from '../components/CommandPalette';
import { AiTaskPanel, PILL_MEASURED } from '../hub/AiTaskPanel';
import { PresencePicture } from '../hub/PresencePicture';
import { summonPresence } from '../hub/presenceSummons';
import { useStore } from '../store';

// The presence is the AI Hub, and the AI Hub is the Super Admin's alone (owner
// decision 2026-10-18, AI_HUB_DECISIONS D5). These tests exercise the presence,
// so they act as the Super Admin.
const asSuperAdmin = () => useStore.setState({
  isAuthenticated: true,
  user: { id: 'u-owner', email: 'owner@example.test', role: 'superadmin', plan: 'enterprise' } as never,
});
import { dockFor } from '../hub/presenceDock';

// Opening the chat mounts the shared AIChat core, whose scroll effect needs a
// layout engine jsdom does not have; the chat core is not what these tests
// hold. Same mock support_widget_docks uses.
vi.mock('../components/ai/AIChat', () => ({
  default: () => <div data-testid="chat-core" />,
}));

const VIEWPORT = { x: 0, y: 0, width: 1440, height: 1000 };

/* The suite's global ResizeObserver stub is a no-op, so nothing a component
   measures ever arrives. Capture the callbacks here and fire them by hand. */
const observerCallbacks: Array<() => void> = [];
class RecordingResizeObserver {
  constructor(callback: () => void) {
    observerCallbacks.push(callback);
  }
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal('ResizeObserver', RecordingResizeObserver);

function overlaps(a: DOMRect | typeof VIEWPORT, b: typeof VIEWPORT): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

beforeEach(() => {
  asSuperAdmin();
  observerCallbacks.length = 0;
  clearLanes();
  localStorage.clear();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ capabilities: [] }) }));
  window.innerWidth = VIEWPORT.width;
  window.innerHeight = VIEWPORT.height;
});

describe('the support launcher publishes where it is', () => {
  it('reports a rect in the corner it actually occupies', () => {
    const rect = launcherRect({ bottom: 20, docked: false }, VIEWPORT);
    // Bottom-right, above the fold, and big enough to be the thing you click.
    expect(rect.width).toBeGreaterThanOrEqual(44);
    expect(rect.height).toBeGreaterThanOrEqual(44);
    expect(rect.x + rect.width).toBeLessThanOrEqual(VIEWPORT.width);
    expect(rect.y + rect.height).toBeLessThanOrEqual(VIEWPORT.height);
    expect(rect.y).toBeGreaterThan(VIEWPORT.height / 2);
  });

  it('reports a narrower rect once parked at the edge', () => {
    const out = launcherRect({ bottom: 20, docked: false }, VIEWPORT);
    const parked = launcherRect({ bottom: 20, docked: true }, VIEWPORT);
    expect(parked.width).toBeLessThan(out.width);
  });
});

describe('the presence is told about it', () => {
  it('places itself clear of a reserved lane', async () => {
    reserveLane('support-launcher', launcherRect({ bottom: 20, docked: false }, VIEWPORT));

    // Summoned first: the presence is down by default now, and a null
    // render would make every placement assertion below vacuous.
    summonPresence('test: placement');
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <PresenceAnywhereMount />
        </QueryClientProvider>
      </MemoryRouter>,
    );

    const panel = await screen.findByRole('complementary', { name: /assistant/i });
    // The dock writes its chosen corner into inline left/top, so the position
    // is readable without a layout engine.
    const x = parseFloat(panel.style.left);
    const y = parseFloat(panel.style.top);
    const width = parseFloat(panel.style.width) || 96;
    const height = 96;
    expect(Number.isFinite(x)).toBe(true);

    const lane = readLanes()[0];
    expect(lane).toBeDefined();
    expect(overlaps({ x, y, width, height } as never, lane as typeof VIEWPORT)).toBe(false);
  });
});

describe('the published rect matches the stylesheet', () => {
  it('uses the size and offset index.css actually renders', () => {
    const css = fs.readFileSync(path.resolve(__dirname, '../index.css'), 'utf8');
    const rule = (selector: string) => {
      const at = css.indexOf(selector + ' {');
      return at < 0 ? '' : css.slice(at, css.indexOf('}', at));
    };
    const launcher = rule('.support-launcher');
    expect(launcher).toContain(`right: ${LAUNCHER_RIGHT_PX}px`);
    expect(launcher).toContain(`width: ${LAUNCHER_SIZE_PX}px`);
    expect(launcher).toContain(`height: ${LAUNCHER_SIZE_PX}px`);

    const sliver = rule('.support-sliver');
    expect(sliver).toContain(`width: ${SLIVER_WIDTH_PX}px`);
    expect(sliver).toContain(`height: ${SLIVER_HEIGHT_PX}px`);

    const panel = rule('.support-panel');
    expect(panel).toContain(`right: ${PANEL_RIGHT_PX}px`);
    expect(panel).toContain(`width: min(${PANEL_WIDTH_PX}px`);
    expect(panel).toContain(`height: min(${PANEL_HEIGHT_PX}px`);
  });
});

describe('the bar-mode dock reports what it covers', () => {
  it('does not claim an empty overlap when something is under it', () => {
    // On a narrow viewport the dock becomes a full-width bottom bar, on the
    // stated grounds that a bar "pushes content rather than sitting on it,
    // which is the only arrangement that cannot cover something on a small
    // screen". That is true of page content and false of a fixed control:
    // measured at 400x1000, the bar occupied (0,928)-(400,1178) and the
    // support launcher (318,924)-(374,980), and the launcher's z-index of 1200
    // put it on top. The branch returned `overlapping: []` unconditionally —
    // a measurement that cannot fail, which is the shape this repository has
    // been bitten by before. Where the bar sits is a design question and is
    // not changed here; what it reports about itself is not.
    const viewport = { x: 0, y: 0, width: 400, height: 1000 };
    const launcher = launcherRect({ bottom: 20, docked: false }, viewport);

    const dock = dockFor({ viewport, avoid: [launcher] });

    expect(dock.mode).toBe('bar');
    expect(dock.overlapping).toContainEqual(launcher);
    expect(dock.reason).toMatch(/cover/i);
  });

  it('still reports an empty overlap when nothing is under it', () => {
    const viewport = { x: 0, y: 0, width: 400, height: 1000 };
    const dock = dockFor({ viewport, avoid: [{ x: 0, y: 0, width: 40, height: 40 }] });
    expect(dock.mode).toBe('bar');
    expect(dock.overlapping).toEqual([]);
  });
});

describe('the dock reserves the box that gets drawn', () => {
  it('honours the size the caller says it will render at', () => {
    const viewport = { x: 0, y: 0, width: 1440, height: 1000 };
    const size = { width: 268, height: 124 };
    const dock = dockFor({ viewport, size });
    expect(dock.rect.width).toBe(size.width);
    expect(dock.rect.height).toBe(size.height);
    // And it is inside the viewport, not hanging off the corner it anchored to.
    expect(dock.rect.x + dock.rect.width).toBeLessThanOrEqual(viewport.width);
    expect(dock.rect.y + dock.rect.height).toBeLessThanOrEqual(viewport.height);
  });

  it('checks collisions against that box, not an orb', () => {
    const viewport = { x: 0, y: 0, width: 1440, height: 1000 };
    // A rect that a 96x96 orb in the bottom-right corner clears and a
    // 268x124 panel does not. Reserving the smaller box is how `avoid` came
    // back empty for something the panel was sitting on.
    const wide = { x: 1100, y: 850, width: 200, height: 120 };
    expect(dockFor({ viewport, avoid: [wide] }).corner).toBe('bottom-right');
    expect(dockFor({ viewport, size: { width: 268, height: 124 }, avoid: [wide] }).corner).not.toBe('bottom-right');
  });
});

describe('the closed presence panel is wide enough to read', () => {
  it('renders at a width that holds a sentence, not a column of single words', async () => {
    reserveLane('support-launcher', launcherRect({ bottom: 20, docked: false }, VIEWPORT));
    // Summoned first: the presence is down by default now, and a null
    // render would make every placement assertion below vacuous.
    summonPresence('test: placement');
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <PresenceAnywhereMount />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    const panel = await screen.findByRole('complementary', { name: /assistant/i });
    // Closed, the panel holds a 56px orb beside a status sentence and a
    // dismiss button, then an "Ask about this page" button under them. At the
    // dock's old 96px default that content box was 72px wide and the panel
    // measured 471px tall in Chromium — one word per line. Anything under the
    // orb plus a readable measure is that bug again.
    expect(parseFloat(panel.style.width)).toBeGreaterThanOrEqual(240);
  });
});

describe('the panel is placed by what it measures, not what it guessed', () => {
  it('stays inside the viewport once its real height is known', async () => {
    // Summoned first: the presence is down by default now, and a null
    // render would make every placement assertion below vacuous.
    summonPresence('test: placement');
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <PresenceAnywhereMount />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    const panel = await screen.findByRole('complementary', { name: /assistant/i });

    // jsdom reports every box as 0x0 and its ResizeObserver is a no-op, so
    // feed the component the height Chromium actually measured for the closed
    // panel on /dashboard, through the same path the browser uses.
    const MEASURED = 276;
    Object.defineProperty(panel, 'getBoundingClientRect', {
      value: () => ({ x: 0, y: 0, width: 268, height: MEASURED, top: 0, left: 0, right: 268, bottom: MEASURED }),
    });
    await act(async () => {
      for (const fire of observerCallbacks) fire();
    });

    const top = parseFloat(panel.style.top);
    // A panel anchored by a guessed 124px while 276px renders hangs 152px below
    // the fold, which is how it shipped. Whatever the anchor, the box has to
    // end inside the window.
    expect(top + MEASURED).toBeLessThanOrEqual(window.innerHeight);
  });
});

/* ────────────────────────────────────────────────────────────────────────────
   The ask dock joins the registry.

   Measured in Chromium at 1440x781 with the hub's ask bar up: the support
   launcher parked at its default bottom of 20 covered 58 of the Screen
   button's 92 pixels (z 1200 took the clicks), and the ⌘K hint covered the
   Ask label and the first 70px of the input — the start of the very sentence
   that invites the first command. Three controls, one bottom edge, nobody
   reading the registry the codebase already had.

   The rule that holds now: a strip cannot dodge, so it claims; everything
   that can dodge, avoids.
   ──────────────────────────────────────────────────────────────────────────── */
const DOCK_STRIP = { x: 0, y: 925, width: 1440, height: 75 };
const noopFn = () => {};

describe('the ask dock claims its strip, and the corner floaters yield', () => {
  it('lifts the smallest distance that clears a lane, and none when clear', () => {
    const own = launcherRect({ bottom: 20, docked: false }, VIEWPORT);
    // 1000 - 925 + LANE_GAP: the launcher's bottom edge sits one gap above
    // the strip's top — not a generous-looking round number that overshoots.
    expect(liftToClearLanes(own, [DOCK_STRIP], VIEWPORT)).toBe(VIEWPORT.height - DOCK_STRIP.y + LANE_GAP_PX);
    // A lane on the far side of the screen never moves it.
    expect(liftToClearLanes(own, [{ x: 0, y: 0, width: 310, height: 600 }], VIEWPORT)).toBe(0);
    expect(liftToClearLanes(own, [], VIEWPORT)).toBe(0);
    // A rail (≥ 90% of the viewport height) is chrome under the launcher's
    // z-order: climbing past it would send the launcher off the top.
    expect(liftToClearLanes(own, [{ x: 0, y: 32, width: 310, height: 748 }], VIEWPORT)).toBe(0);
  });

  it('the launcher renders above the ask dock and settles back when it releases', () => {
    reserveLane(ASK_DOCK_LANE, DOCK_STRIP);
    render(<AISupportWidget />);
    const button = screen.getByRole('button', { name: /open support chat/i });

    const lifted = Number.parseInt(button.style.bottom, 10);
    const rect = launcherRect({ bottom: lifted, docked: false }, VIEWPORT);
    expect(rect.y).toBeGreaterThanOrEqual(DOCK_STRIP.y - LAUNCHER_SIZE_PX - LANE_GAP_PX);
    expect(rect.y + rect.height).toBeLessThanOrEqual(DOCK_STRIP.y);

    // The operator's own placement was never written over: once the dock
    // unmounts, the launcher returns to the default corner it started in.
    act(() => releaseLane(ASK_DOCK_LANE));
    expect(button.style.bottom).toBe('20px');
  });

  it('the ⌘K hint climbs above the strip and returns to its corner after', () => {
    render(
      <MemoryRouter>
        <CommandPalette />
      </MemoryRouter>,
    );
    const hint = screen.getByTitle('Open command palette (Cmd+K)');
    // jsdom reports every box as 0x0; feed it the box Chromium measured at
    // 1440x781 (x 24, 100x34), through the same call the browser makes.
    vi.spyOn(hint, 'getBoundingClientRect').mockReturnValue({
      x: 24, y: 723, width: 100, height: 34, top: 723, left: 24, right: 124, bottom: 757, toJSON: () => ({}),
    } as DOMRect);
    expect(hint.style.bottom).toBe('24px');

    // A rail that owns the whole side — the sidebar's lane shape on /ai-core,
    // y 32, height 748 of 781 (≥ 90%) — is chrome under the hint's z-order,
    // not a corner occupant. The first cut of this rule climbed it and put
    // the hint off the top of the screen (bottom 764.5px, rect y −17).
    act(() => reserveLane('app-sidebar', { x: 0, y: 32, width: 310, height: 748 }));
    expect(hint.style.bottom).toBe('24px');

    act(() => reserveLane(ASK_DOCK_LANE, DOCK_STRIP));
    expect(hint.style.bottom).toBe(`${VIEWPORT.height - DOCK_STRIP.y + LANE_GAP_PX}px`);

    // The rail alone never lifts it: with the dock gone the hint is back in
    // its corner even while the sidebar lane is held.
    act(() => releaseLane(ASK_DOCK_LANE));
    expect(hint.style.bottom).toBe('24px');
  });

  it('steps aside while a tall lane covers the corner, and returns after', () => {
    render(
      <MemoryRouter>
        <CommandPalette />
      </MemoryRouter>,
    );
    const hint = screen.getByTitle('Open command palette (Cmd+K)');
    const restY = VIEWPORT.height - 24 - 34;
    vi.spyOn(hint, 'getBoundingClientRect').mockReturnValue({
      x: 24, y: restY, width: 100, height: 34, top: restY, left: 24, right: 124, bottom: restY + 34, toJSON: () => ({}),
    } as DOMRect);

    // The Platform tasks panel opened, bottom-anchored: ~86% of the viewport
    // (670 of 781 measured live), its box covering the hint's rest corner.
    // Climbing past it would put the hint off the top of the screen; the
    // measured answer is to step aside.
    const openPanel = { x: 16, y: VIEWPORT.height - 725, width: 340, height: 670 };
    act(() => reserveLane(ASK_DOCK_LANE, openPanel));
    expect(hint.style.visibility).toBe('hidden');

    // And stacked with the dock strip — the tall lane still wins the decision.
    act(() => reserveLane('second-short', DOCK_STRIP));
    expect(hint.style.visibility).toBe('hidden');

    act(() => releaseLane(ASK_DOCK_LANE));
    act(() => releaseLane('second-short'));
    expect(hint.style.visibility).toBe('visible');
    expect(hint.style.bottom).toBe('24px');
  });

  it('climbs a short lane even while another tall lane sits elsewhere', () => {
    render(
      <MemoryRouter>
        <CommandPalette />
      </MemoryRouter>,
    );
    const hint = screen.getByTitle('Open command palette (Cmd+K)');
    const restY2 = VIEWPORT.height - 24 - 34;
    vi.spyOn(hint, 'getBoundingClientRect').mockReturnValue({
      x: 24, y: restY2, width: 100, height: 34, top: restY2, left: 24, right: 124, bottom: restY2 + 34, toJSON: () => ({}),
    } as DOMRect);

    // A tall lane on the other side of the screen never touches the corner.
    act(() => reserveLane('elsewhere', { x: 1000, y: 95, width: 340, height: 670 }));
    act(() => reserveLane(ASK_DOCK_LANE, DOCK_STRIP));
    expect(hint.style.visibility).toBe('visible');
    expect(hint.style.bottom).toBe(`${VIEWPORT.height - DOCK_STRIP.y + LANE_GAP_PX}px`);
  });

  it('the dock claims the strip it occupies, and releases it on unmount', async () => {
    const noop = () => {};
    const { unmount } = render(
      <PresenceStage
        presence={{ state: 'idle' } as never}
        surfaces={[]}
        focusedId={null}
        listening={false}
        muted={false}
        sttSupported
        transcript={[]}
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
    const form = document.getElementById('hub-ask')?.closest('form');
    expect(form).not.toBeNull();
    // jsdom reports the form as 0x0; the claim must be the strip Chromium
    // measures — full width, the bottom 75px — so feed it through the same
    // ResizeObserver path the browser uses.
    Object.defineProperty(form!, 'getBoundingClientRect', {
      value: () => ({ x: 0, y: 925, width: 1440, height: 75, top: 925, left: 0, right: 1440, bottom: 1000, toJSON: () => ({}) }),
    });
    await act(async () => {
      for (const fire of observerCallbacks) fire();
    });
    expect(readLanes()).toContainEqual(DOCK_STRIP);

    unmount();
    expect(readLanes()).not.toContainEqual(DOCK_STRIP);
  });
});

/* ────────────────────────────────────────────────────────────────────────────
   The Platform tasks pill is the third occupant of the left-bottom corner.

   Found by magnifying the fixed-dock screenshot: the pill (fixed, left 16 /
   bottom 16, z 40) was there all along — the ⌘K hint at z 8000 sat directly
   on top of it, so "fixing" the hint revealed the pile-up underneath. Three
   controls, one corner: the pill now avoids bottom-edge lanes and claims
   where it actually sits, so the hint stacks above it instead of through it.
   ──────────────────────────────────────────────────────────────────────────── */
const PILL_RECT = { x: 16, y: 944, width: PILL_MEASURED.width, height: PILL_MEASURED.height };

/* The pill's box must exist at mount — the claim publishes on mount, and a
   box mocked only after render publishes nothing. A prototype spy answers
   for the section (and, when given one, for the hint) from the first read. */
function installCornerBoxes(hintRect?: DOMRect) {
  return vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    if (this.tagName === 'SECTION') {
      return {
        ...PILL_RECT, top: PILL_RECT.y, left: PILL_RECT.x,
        right: PILL_RECT.x + PILL_RECT.width, bottom: PILL_RECT.y + PILL_RECT.height, toJSON: () => ({}),
      } as DOMRect;
    }
    if (hintRect && this.getAttribute?.('title')?.includes('command palette')) return hintRect;
    return { x: 0, y: 0, width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0, toJSON: () => ({}) } as DOMRect;
  });
}

describe('the Platform tasks pill joins the registry', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('lifts above the ask dock and settles back, and claims where it actually is', () => {
    installCornerBoxes();
    render(<AiTaskPanel />);
    const section = screen.getByRole('button', { name: /platform tasks/i }).closest('section')!;
    // Resting claim, from the mount publish.
    expect(readLanes()).toContainEqual(PILL_RECT);

    act(() => reserveLane(ASK_DOCK_LANE, DOCK_STRIP));
    // Style bottom 91 = base 16 + floor 75: the pill's bottom edge lands one
    // LANE_GAP above the strip — derived, not a round number that overshoots.
    expect(section.style.bottom).toBe(`${VIEWPORT.height - DOCK_STRIP.y + LANE_GAP_PX}px`);
    // The claim followed the lift: same box, y recomputed for the new bottom.
    const liftedClaim = readLanes().find((l) => l.x === PILL_RECT.x);
    expect(liftedClaim).toBeDefined();
    expect(liftedClaim!.y).toBe(VIEWPORT.height - (VIEWPORT.height - DOCK_STRIP.y + LANE_GAP_PX) - PILL_RECT.height);

    act(() => releaseLane(ASK_DOCK_LANE));
    expect(section.style.bottom).toBe('16px');
    expect(readLanes()).toContainEqual(PILL_RECT);
  });

  it('a side rail never lifts it', () => {
    installCornerBoxes();
    render(<AiTaskPanel />);
    const section = screen.getByRole('button', { name: /platform tasks/i }).closest('section')!;
    act(() => reserveLane('app-sidebar', { x: 0, y: 32, width: 310, height: 748 }));
    expect(section.style.bottom).toBe('16px');
  });

  it('the hint stacks above the lifted pill instead of rendering through it', () => {
    installCornerBoxes({
      x: 24, y: 723, width: 100, height: 34, top: 723, left: 24, right: 124, bottom: 757, toJSON: () => ({}),
    } as DOMRect);
    render(
      <MemoryRouter>
        <CommandPalette />
      </MemoryRouter>,
    );
    render(<AiTaskPanel />);
    const hint = screen.getByTitle('Open command palette (Cmd+K)');
    const section = screen.getByRole('button', { name: /platform tasks/i }).closest('section')!;

    // With the dock up, both floaters lift; the pill claims its lifted lane
    // and the hint reads it, so the corner stacks: dock, pill, hint.
    act(() => reserveLane(ASK_DOCK_LANE, DOCK_STRIP));
    const pillBottom = Number.parseInt(section.style.bottom, 10);
    const pillLaneY = VIEWPORT.height - pillBottom - PILL_RECT.height;
    expect(Number.parseInt(hint.style.bottom, 10)).toBe(VIEWPORT.height - pillLaneY + LANE_GAP_PX);
  });
});

/* ────────────────────────────────────────────────────────────────────────────
   The mobile nav claims its box.

   Measured at 390x844 with the dock open: the nav grid — the phone
   operator's primary navigation — runs y 452-590, and the pill, the
   launcher and the ⌘K hint each parked partially on top of its buttons.
   Nobody claimed the nav, so nobody dodged it. Its claim publishes only
   while the grid renders (display:none on desktop measures 0x0), so the
   breakpoint and a fold or rotation re-decide the stack on every resize.
   ──────────────────────────────────────────────────────────────────────────── */
const NAV_BOX = { x: 0, y: 452, width: 390, height: 138 };

function installNavBoxes() {
  return vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    // Mirrors the CSS: .ppic-mobile-nav is display:none above 720px, so a
    // hidden nav measures 0x0 and must publish nothing.
    if (this.tagName === 'NAV' && window.innerWidth <= 720) {
      return { ...NAV_BOX, top: NAV_BOX.y, left: NAV_BOX.x, right: NAV_BOX.x + NAV_BOX.width, bottom: NAV_BOX.y + NAV_BOX.height, toJSON: () => ({}) } as DOMRect;
    }
    return { x: 0, y: 0, width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0, toJSON: () => ({}) } as DOMRect;
  });
}

describe('the mobile nav joins the registry', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('claims its box on a phone viewport', () => {
    window.innerWidth = 390;
    window.innerHeight = 844;
    installNavBoxes();
    render(<PresencePicture presence={{ state: 'idle' } as never} onOpen={noopFn} onSummon={noopFn} />);
    expect(readLanes()).toContainEqual(NAV_BOX);
  });

  it('publishes nothing while the nav is display:none on desktop', () => {
    window.innerWidth = 1440;
    window.innerHeight = 1000;
    installNavBoxes();
    render(<PresencePicture presence={{ state: 'idle' } as never} onOpen={noopFn} onSummon={noopFn} />);
    expect(readLanes()).not.toContainEqual(NAV_BOX);
  });

  it('releases on resize, so a fold or rotation re-decides the stack', () => {
    window.innerWidth = 390;
    window.innerHeight = 844;
    installNavBoxes();
    const { unmount } = render(<PresencePicture presence={{ state: 'idle' } as never} onOpen={noopFn} onSummon={noopFn} />);
    expect(readLanes()).toContainEqual(NAV_BOX);

    window.innerWidth = 1440;
    window.dispatchEvent(new Event('resize'));
    expect(readLanes()).not.toContainEqual(NAV_BOX);
    unmount();
  });
});

/* ────────────────────────────────────────────────────────────────────────────
   The open chat panel is part of the control.

   Measured at 1440x800 on /dashboard with the chat open: the presence
   docked top-right against a launcher-sized lane and silently covered
   ~200px of the 380x560 panel. The dock's contract ("it reports the
   overlap and says why") can only fire for controls someone claimed.
   ──────────────────────────────────────────────────────────────────────────── */
describe('the open chat panel claims its own box', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('computes the rect the stylesheet renders, before the browser lays it out', () => {
    const rect = panelRect({ bottom: 20, docked: false }, { x: 0, y: 0, width: 1440, height: 1000 });
    // Right edge 20px in, bottom 68px above the launcher's bottom.
    expect(rect.x + rect.width).toBe(1440 - PANEL_RIGHT_PX);
    expect(rect.y + rect.height).toBe(1000 - (20 + PANEL_ABOVE_LAUNCHER_PX));
    expect(rect.width).toBe(PANEL_WIDTH_PX);
    expect(rect.height).toBe(PANEL_HEIGHT_PX);
    // The min() side: a small viewport shrinks the panel, like the CSS does.
    const small = panelRect({ bottom: 20, docked: false }, { x: 0, y: 0, width: 360, height: 600 });
    expect(small.width).toBe(360 - 2 * PANEL_RIGHT_PX);
    expect(small.height).toBe(600 - 130);
  });

  it('claims the panel rect while open and releases it the moment it closes', () => {
    // The chat opens on a no-movement pointerup, not a click — the launcher
    // is a drag handle first (support_widget_docks holds this shape too).
    Element.prototype.setPointerCapture = vi.fn();
    Element.prototype.releasePointerCapture = vi.fn();
    Element.prototype.hasPointerCapture = vi.fn(() => false);
    const tap = (name: RegExp) => {
      const el = screen.getByRole('button', { name });
      act(() => {
        el.dispatchEvent(new PointerEvent('pointerdown', { pointerId: 1, bubbles: true, clientX: 1400, clientY: 960 }));
        el.dispatchEvent(new PointerEvent('pointerup', { pointerId: 1, bubbles: true, clientX: 1400, clientY: 960 }));
      });
    };

    render(<AISupportWidget />);
    expect(readLanes().find((l) => l.width === PANEL_WIDTH_PX)).toBeUndefined();

    tap(/open support chat/i);
    const lane = readLanes().find((l) => l.width === PANEL_WIDTH_PX);
    expect(lane).toEqual(panelRect({ bottom: 20, docked: false }, { x: 0, y: 0, width: VIEWPORT.width, height: VIEWPORT.height }));

    tap(/close support chat/i);
    expect(readLanes().find((l) => l.width === PANEL_WIDTH_PX)).toBeUndefined();
  });

  it('the presence is told about the open panel, not just the launcher', async () => {
    reserveLane(SUPPORT_PANEL_LANE, panelRect({ bottom: 20, docked: false }, VIEWPORT));

    summonPresence('test: open panel');
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <PresenceAnywhereMount />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    const panel = await screen.findByRole('complementary', { name: /assistant/i });
    const x = parseFloat(panel.style.left);
    const y = parseFloat(panel.style.top);
    const width = parseFloat(panel.style.width) || 96;
    const height = 96;
    const lane = readLanes().find((l) => l.width === PANEL_WIDTH_PX)!;
    // The panel lane was the only reservation, so a corner exists that is
    // clear of it — the dock must take it rather than sit on the chat.
    expect(overlaps({ x, y, width, height } as never, lane as typeof VIEWPORT)).toBe(false);
  });
});

describe('the presence discloses when every corner is taken', () => {
  it('says it may be covering something, collapsed or expanded', async () => {
    // The measured 1440x1000 /dashboard set: sidebar, launcher, pill, and the
    // open chat panel. Every corner collides, so the dock places least-bad
    // and reports — and the report must reach the collapsed panel too.
    reserveLane(SIDEBAR_LANE_FOR_TEST, { x: 0, y: 0, width: 224, height: VIEWPORT.height });
    // The chat panel's box as a shorter viewport renders it (1440x800
    // measured: y 152, 560 tall) — a collision the collapsed panel cannot
    // squeeze past, so the test does not hinge on a 2px margin.
    reserveLane(SUPPORT_PANEL_LANE, { x: 1040, y: 300, width: 380, height: 560 });
    reserveLane('support-launcher', { x: 1364, y: 924, width: 56, height: 56 });

    summonPresence('test: disclosure');
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <PresenceAnywhereMount />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    await screen.findByRole('complementary', { name: /assistant/i });
    expect(await screen.findByText(/could not find a clear corner/i)).toBeTruthy();
  });

  it('keeps the expander inside the strip that survives the coverer', async () => {
    // Measured live at 1440x800 with the support chat open: the collapsed
    // panel's only expander ("Ask about this page") rendered at the panel's
    // bottom, underneath the chat (z 1200 vs 40) — an operator could dismiss
    // the assistant but not expand it.
    reserveLane(SIDEBAR_LANE_FOR_TEST, { x: 0, y: 0, width: 224, height: VIEWPORT.height });
    reserveLane(SUPPORT_PANEL_LANE, { x: 1040, y: 300, width: 380, height: 560 });
    reserveLane('support-launcher', { x: 1364, y: 924, width: 56, height: 56 });

    summonPresence('test: reachable expander');
    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <PresenceAnywhereMount />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    await screen.findByRole('complementary', { name: /assistant/i });

    // The covered bottom button is not rendered at all; the expander lives
    // in the header, beside the dismiss control, above the coverer's edge.
    expect(screen.queryByText(/ask about this page/i)).toBeNull();
    const expander = screen.getByRole('button', { name: /open assistant/i });

    // And it works: the assistant expands from the reachable affordance.
    await act(async () => {
      expander.click();
    });
    expect(await screen.findByText(/what I can read here/i)).toBeTruthy();
  });
});
