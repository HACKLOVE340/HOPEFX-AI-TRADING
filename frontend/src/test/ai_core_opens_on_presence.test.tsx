/**
 * What the AI Core page opens on — Super Admin Presence startup.
 *
 * The owner's instruction was to use the existing page rather than build a
 * second AI screen beside it. So the presence is a tab here, and it is the tab
 * that opens first when the flag is on.
 *
 * The AI Core Presence is now the Super Admin's first view regardless of the
 * deployment feature flag. This file protects the startup contract while the
 * remaining observability and governance tabs stay available.
 */

import { describe, it, expect, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { useStore } from '../store';

// The presence is the AI Hub, and the AI Hub is the Super Admin's alone (owner
// decision 2026-10-18, AI_HUB_DECISIONS D5). These tests exercise the presence,
// so they act as the Super Admin.
const asSuperAdmin = () => useStore.setState({
  isAuthenticated: true,
  user: { id: 'u-owner', email: 'owner@example.test', role: 'superadmin', plan: 'enterprise' } as never,
});

const SUMMARY = {
  role: 'superadmin', is_superadmin: true,
  reasoning_primary: 'claude-opus-5', reasoning_primary_reachable: true,
  fallback_available: true,
  providers_reachable: ['anthropic'], providers_unreachable: [],
  local_inference_enabled: false,
  calls_recorded: 0, calls_unserved: 0, spent_usd: 0, cache_enabled: true,
};

async function renderCore() {
  asSuperAdmin();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false } } });
  qc.setQueryData(['ai-core', 'summary'], SUMMARY);
  const { AICore } = await import('../pages/AICore');
  return render(
    // AICore is on `PageShell` as of 2026-09-15, and the shell reads
    // `useLocation()` to derive its onward links. Rendering a page outside a
    // Router only worked while this one used no router hook; every other page's
    // test has always wrapped, and this is the harness catching up rather than
    // a behaviour change — in the app it is always inside the router.
    <MemoryRouter initialEntries={['/ai-core']}>
      <QueryClientProvider client={qc}>
        <AICore />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  delete (import.meta.env as Record<string, unknown>).VITE_HUB_ENABLED;
  // The page reads the flag at mount, so the module must be re-evaluated.
  (globalThis as any).__vitest_resetModules?.();
});

describe('Super Admin startup', () => {
  it('opens on the AI Core Presence command room', async () => {
    delete (import.meta.env as Record<string, unknown>).VITE_HUB_ENABLED;
    await renderCore();
    expect(await screen.findByRole('tab', { name: 'Presence' })).toHaveAttribute('aria-selected', 'true');
  });

  it('keeps the rest of the AI Core tabs reachable', async () => {
    delete (import.meta.env as Record<string, unknown>).VITE_HUB_ENABLED;
    await renderCore();
    expect(screen.getByRole('tab', { name: 'Overview' })).toBeTruthy();
  });
});

describe('the presence tab is the AI Hub, so it is the Super Admin\'s alone', () => {
  it('an admin who is not Super Admin never sees the Presence tab, even with the flag on', async () => {
    (import.meta.env as Record<string, unknown>).VITE_HUB_ENABLED = 'true';
    (globalThis as any).__vitest_resetModules?.();
    useStore.setState({
      isAuthenticated: true,
      user: { id: 'u-admin', email: 'admin@example.test', role: 'admin', plan: 'enterprise' } as never,
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchInterval: false } } });
    qc.setQueryData(['ai-core', 'summary'], { ...SUMMARY, role: 'admin', is_superadmin: false });
    const { AICore } = await import('../pages/AICore');
    render(
      <MemoryRouter initialEntries={['/ai-core']}>
        <QueryClientProvider client={qc}>
          <AICore />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    expect(screen.queryByRole('tab', { name: 'Presence' })).toBeNull();
    expect(screen.getByRole('tab', { name: 'Overview' })).toBeTruthy();
    expect(await screen.findByText(/Control plane at a glance/i)).toBeTruthy();
  });
});

describe('every existing tab survived', () => {
  it('offers all six of the tabs that were there before, plus the new one', async () => {
    // The instruction was to use the existing page, not to replace it. If a tab
    // vanished, this is where that shows up.
    await renderCore();
    for (const label of ['Presence', 'Workbench', 'Overview', 'Model chain', 'Spend', 'Calls', 'Governance']) {
      expect(screen.getByRole('tab', { name: label })).toBeTruthy();
    }
  });
});
