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
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';

import D from './fixtures/ai_core_departments.json';
import F from './fixtures/presence_route_fixtures.json';
import { useStore } from '../store';
import { WORLD_QUERY_KEYS } from '../hub/world/worldData';

const asSuperAdmin = () => useStore.setState({
  isAuthenticated: true,
  user: { id: 'u-owner', email: 'owner@example.test', role: 'superadmin', plan: 'enterprise' } as never,
});

function client() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false, staleTime: Infinity } } });
  qc.setQueryData(WORLD_QUERY_KEYS.departments, { status: 200, body: D.ai_core_departments, network: false });
  qc.setQueryData(WORLD_QUERY_KEYS.chatStatus, { status: 200, body: F.chat_status_default_environment, network: false });
  qc.setQueryData(WORLD_QUERY_KEYS.notices, { status: 200, body: F.chat_notices_one_amber, network: false });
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
  // Owner correction 2026-12-01: two layouts; the world IS Stage. These two
  // cases previously encoded the overruled three-layout build.
  it('a superadmin at /ai-core sees the world, with Stage pressed in the layout group', async () => {
    await renderCore();
    expect(await screen.findByRole('region', { name: 'AI presence world' })).toBeTruthy();
    const group = screen.getByRole('group', { name: 'Presence layout' });
    expect(within(group).getByRole('button', { name: 'Stage' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(group).queryByRole('button', { name: 'World' })).toBeNull();
  });

  it('Command center is reachable by deep link, and the world is not drawn there', async () => {
    await renderCore('/ai-core?layout=command');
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
