/**
 * The presence world replaces the AI presence page inside AI Core (owner
 * directive 49; PORT_PLAN step 4). A superadmin who opens /ai-core sees the
 * world; the stage and the command center stay one click away under
 * `?layout=stage` / `?layout=command` and in the "Presence layout" group.
 *
 * jsdom has no WebGL, so these tests walk the no-WebGL path, which is also the
 * keyboard and screen-reader path: a text status (directive 44) and the text
 * equivalent of the scene, every value measured or "Unavailable: <why>".
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

import A from './fixtures/ai_core_agents.json';
import D from './fixtures/ai_core_departments.json';
import F from './fixtures/presence_route_fixtures.json';
import { useStore } from '../store';
import { WORLD_QUERY_KEYS } from '../hub/world/worldData';

// jsdom cannot run an R3F canvas; the scene's placement logic is tested in
// presence_world_model.test.ts, and here it is a marked stand-in.
vi.mock('../hub/world/WorldScene', () => ({ default: () => <div data-testid="world-scene-stand-in" /> }));

const asSuperAdmin = () => useStore.setState({
  isAuthenticated: true,
  user: { id: 'u-owner', email: 'owner@example.test', role: 'superadmin', plan: 'enterprise' } as never,
});

function client() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false, staleTime: Infinity } } });
  qc.setQueryData(WORLD_QUERY_KEYS.departments, { status: 200, body: D.ai_core_departments, network: false });
  qc.setQueryData(WORLD_QUERY_KEYS.chatStatus, { status: 200, body: F.chat_status_default_environment, network: false });
  qc.setQueryData(WORLD_QUERY_KEYS.notices, { status: 200, body: F.chat_notices_one_amber, network: false });
  qc.setQueryData(WORLD_QUERY_KEYS.agents, { status: 200, body: A.ai_core_agents, network: false });
  return qc;
}

async function renderCore(entry = '/ai-core') {
  asSuperAdmin();
  const { AICore } = await import('../pages/AICore');
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <QueryClientProvider client={client()}>
        <AICore />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => window.localStorage.clear());
afterEach(() => window.localStorage.clear());

describe('AI Core opens on the presence world', () => {
  it('a superadmin at /ai-core sees the world, with World pressed in the layout group', async () => {
    await renderCore();
    expect(await screen.findByRole('region', { name: 'AI presence world' })).toBeTruthy();
    const group = screen.getByRole('group', { name: 'Presence layout' });
    expect(within(group).getByRole('button', { name: 'World' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('the stage is still reachable by deep link, and the world is not drawn there', async () => {
    await renderCore('/ai-core?layout=stage');
    await screen.findByRole('group', { name: 'Presence layout' });
    expect(screen.queryByRole('region', { name: 'AI presence world' })).toBeNull();
  });
});

describe('the world without WebGL (text status and text equivalent)', () => {
  it('says why there is no 3D scene and still lists every panel and department', async () => {
    await renderCore();
    const world = await screen.findByRole('region', { name: 'AI presence world' });
    expect(within(world).getByRole('status', { name: '3D world status' }).textContent).toMatch(/3D world unavailable: this browser cannot create a WebGL context/);
    const list = within(world).getByRole('list', { name: 'Panels' });
    for (const title of ['Presence', 'Model route', 'Agents', 'Risk headroom', 'Market', 'Alerts']) {
      expect(within(list).getByText(title)).toBeTruthy();
    }
    expect(within(list).getAllByText(/^Unavailable: /).length).toBeGreaterThan(0);
    expect(within(list).getByText('Registered agents').closest('li')?.textContent).toMatch(/1 approved of 1 registered: hopefx\.assistant\.chat/);
    const rooms = within(world).getByRole('list', { name: 'Departments' });
    expect(within(rooms).getByText(/Red Team/)).toBeTruthy();
    expect(within(rooms).getByText(/Legal/).closest('li')?.textContent).toMatch(/1 of 6 actions wired/);
  });

  it('is read-only: no control in the world reaches a financial action (directive 15)', async () => {
    await renderCore();
    const world = await screen.findByRole('region', { name: 'AI presence world' });
    for (const b of within(world).queryAllByRole('button')) {
      const name = b.getAttribute('aria-label') ?? b.textContent ?? '';
      expect(name.trim().length).toBeGreaterThan(0);
      expect(name).not.toMatch(/order|leverage|withdraw|deposit|limit|buy|sell|close all|approve|trade/i);
    }
  });

  it('shows no plugin roster, skill lease or proposal (directive 50)', async () => {
    await renderCore();
    const world = await screen.findByRole('region', { name: 'AI presence world' });
    expect(world.textContent).not.toMatch(/MOCK|roster|skill lease|proposal/i);
  });
});

describe('the world WITH WebGL: what is hidden, what is operable', () => {
  async function renderWorld(props: Record<string, unknown> = {}) {
    asSuperAdmin();
    const { default: PresenceWorld } = await import('../hub/world/PresenceWorld');
    return render(
      <MemoryRouter initialEntries={['/ai-core']}>
        <QueryClientProvider client={client()}>
          <PresenceWorld layout="world" onLayoutChange={() => {}} webgl {...props} />
        </QueryClientProvider>
      </MemoryRouter>,
    );
  }

  it('hides only the scene and the duplicate panel overlay; the face and its reason stay readable', async () => {
    await renderWorld();
    const world = await screen.findByRole('region', { name: 'AI presence world' });
    const scene = await within(world).findByTestId('world-scene-stand-in');
    expect(scene.closest('[aria-hidden="true"]')).not.toBeNull();
    const face = within(world).getByTestId('presence-world-face');
    expect(face.closest('[aria-hidden="true"]')).toBeNull();
    for (const col of within(world).getAllByTestId('presence-world-panel-overlay')) {
      expect(col.getAttribute('aria-hidden')).toBe('true');
    }
  });

  it('every control has a name, and the only ENABLED ones are the layout switch (read-only world)', async () => {
    await renderWorld();
    const world = await screen.findByRole('region', { name: 'AI presence world' });
    await within(world).findByTestId('presence-world-face');
    const enabled = within(world).queryAllByRole('button').filter((b) => !(b as HTMLButtonElement).disabled);
    expect(enabled.map((b) => b.textContent)).toEqual(['World', 'Stage', 'Command center']);
    for (const b of within(world).queryAllByRole('button', { hidden: true })) {
      const name = b.getAttribute('aria-label') ?? b.textContent ?? '';
      expect(name.trim().length).toBeGreaterThan(0);
      expect(name).not.toMatch(/order|leverage|withdraw|deposit|buy|sell|close all|approve|trade/i);
    }
  });

  it('when GET /api/ai-core/presence fails, Market and Agents give that failure as the reason', async () => {
    await renderWorld({ snapshot: null, snapshotOutcome: { status: 503 } });
    const list = await screen.findByRole('list', { name: 'Panels' });
    for (const title of ['Market', 'Agents']) {
      expect(within(list).getByText(title).closest('li')?.textContent).toMatch(/Unavailable: server error/);
    }
  });
});
