/**
 * The World (the Stage layout) matches the owner-approved reference render
 * (docs/ai/prototypes/presence-world/REFERENCE_RENDER_2026-11-30.png, "Exactly
 * this one"): five glass panels on rings around the character (Presence, Model
 * Route, Agents, Risk, Market), departments as houses, a Summon (Ctrl+K) pill, a
 * Super admin only pill, look-around controls and a text equivalent.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { REFERENCE_PANELS, LOOK_VIEWS, cameraForView, panelSlots } from '../hub/world/worldLayout';
import { OPEN_COMMAND_PALETTE_EVENT } from '../components/CommandPalette';

vi.mock('../hub/world/WorldScene', () => ({
  default: (p: { panels: Array<{ id: string; text: string }>; yaw: number }) => (
    <div data-testid="scene" data-yaw={p.yaw}>{p.panels.map((x) => <span key={x.id} data-panel={x.id}>{x.text}</span>)}</div>
  ),
}));
vi.mock('../hub/character/PresenceCharacter', () => ({ default: () => <div>character</div> }));

afterEach(() => vi.restoreAllMocks());

describe('reference panel layout', () => {
  it('names the five reference panels, in the reference order', () => {
    expect(REFERENCE_PANELS).toEqual(['presence', 'route', 'agents', 'risk', 'market']);
  });

  it('places each on its own ring around the character, never over the figure', () => {
    const slots = panelSlots();
    expect(slots.map((s) => s.id)).toEqual([...REFERENCE_PANELS]);
    for (const s of slots) {
      expect(s.ring).toBeGreaterThan(0);
      // The character stands in |x| < 1.2 between y 0 and 3: no upright panel there.
      if (s.id !== 'market') expect(Math.abs(s.position[0])).toBeGreaterThanOrEqual(1.6);
    }
    const [presence, route, agents, risk, market] = slots;
    expect(presence!.position[0]).toBeLessThan(0);
    expect(route!.position[0]).toBeGreaterThan(0);
    expect(agents!.position[0]).toBeLessThan(0);
    expect(risk!.position[0]).toBeGreaterThan(0);
    expect(market!.position[2]).toBeGreaterThan(presence!.position[2]);
    expect(presence!.position[1]).toBeGreaterThan(agents!.position[1]);
  });

  it('look-around views turn the camera a quarter at a time, and reset to front', () => {
    expect(LOOK_VIEWS).toEqual(['front', 'left', 'right', 'back']);
    expect(cameraForView('front')).toBe(0);
    expect(cameraForView('left')).toBeCloseTo(Math.PI / 2);
    expect(cameraForView('right')).toBeCloseTo(-Math.PI / 2);
    expect(cameraForView('back')).toBeCloseTo(Math.PI);
  });
});

async function renderWorld(webgl: boolean) {
  const { default: PresenceWorld } = await import('../hub/world/PresenceWorld');
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <PresenceWorld snapshot={null} layout="stage" onLayoutChange={() => {}} webgl={webgl} />
    </QueryClientProvider>,
  );
}

describe('the World page chrome', () => {
  it('has a Summon (Ctrl+K) pill that opens the command palette, and a Super admin only pill', async () => {
    await renderWorld(false);
    const spy = vi.fn();
    window.addEventListener(OPEN_COMMAND_PALETTE_EVENT, spy);
    fireEvent.click(screen.getByRole('button', { name: 'Summon (Ctrl+K)' }));
    expect(spy).toHaveBeenCalledTimes(1);
    window.removeEventListener(OPEN_COMMAND_PALETTE_EVENT, spy);
    expect(screen.getByText('Super admin only')).toBeTruthy();
  });

  it('draws the five reference panels in the scene, with the same text as the text equivalent', async () => {
    await renderWorld(true);
    const scene = await screen.findByTestId('scene');
    expect([...scene.querySelectorAll('[data-panel]')].map((e) => e.getAttribute('data-panel'))).toEqual([...REFERENCE_PANELS]);
    const list = screen.getByRole('list', { name: 'Panels' });
    for (const el of scene.querySelectorAll('[data-panel]')) {
      expect(within(list).getAllByText(el.textContent ?? '').length).toBeGreaterThan(0);
    }
  });

  it('look-around buttons turn the scene and Reset view returns to front', async () => {
    await renderWorld(true);
    const group = screen.getByRole('group', { name: 'Look around' });
    fireEvent.click(within(group).getByRole('button', { name: 'Left' }));
    expect(Number((await screen.findByTestId('scene')).getAttribute('data-yaw'))).toBeCloseTo(Math.PI / 2);
    expect(within(group).getByRole('button', { name: 'Left' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(within(group).getByRole('button', { name: 'Reset view' }));
    expect(Number(screen.getByTestId('scene').getAttribute('data-yaw'))).toBe(0);
  });

  it('offers no look-around without WebGL (there is no scene to turn)', async () => {
    await renderWorld(false);
    expect(screen.queryByRole('group', { name: 'Look around' })).toBeNull();
  });
});
