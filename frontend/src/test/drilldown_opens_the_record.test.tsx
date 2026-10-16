/**
 * A ROW THAT RENDERS A LIST MUST OPEN SOMETHING — proven by clicking it.
 *
 * The 2026-10-09 audit found the owner's core complaint was systemic: data is
 * displayed but cannot be extended. `scripts/frontend_drilldown_ratchet.py`
 * measures that shape statically and now has a hook, but a static gate can only
 * see that an `onClick` exists — `<DetailRow onClick={() => {}}>` would satisfy
 * it. This file renders the page against a seeded cache, clicks the rows, and
 * asserts the detail a user is supposed to get actually appears.
 *
 * The atoms are shared (`useSelection` / `DetailRow` / `DetailPanel` in
 * console.tsx), so what is asserted here is the contract every workspace now
 * uses: a real `<button>` carrying `aria-expanded`, opening a `role="region"`
 * with a headline, a definition list of measured facts, and a Close control
 * that puts the row back the way it was.
 *
 * Capabilities is the page under test because it has the most to open: a
 * discrepancy, a proven-reachable capability, an area, a quorum kind and a
 * tier. No backend is needed — every query is seeded through the cache, so a
 * network call in this file is a bug in the file.
 */
import React from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import CapabilitiesWorkspace from '../pages/intelligence/workspaces/CapabilitiesWorkspace';

const REGISTRY = {
  total: 240, live: 231, staged: 8, planned: 1, verified: 240, checked: 240,
  discrepancies: [
    { id: 'kits.identity_tuple', detail: 'declared in section K and registered by no route', section: 'K' },
  ],
  sections: ['A', 'K'],
};

const APP = {
  visible: 2555, invokable: 0, reads: 2400, writes: 155, tools_registered: 6, version: '2026.10.16',
  areas: ['positions', 'signals'],
  capabilities: [
    { method: 'GET', path: '/api/positions', mode: 'read', area: 'positions', summary: 'Open positions for the account', auth: 'trader', invokable: true },
    { method: 'POST', path: '/api/positions/close', mode: 'write', area: 'positions', summary: '', auth: 'admin', invokable: true },
    { method: 'GET', path: '/api/signals', mode: 'read', area: 'signals', summary: 'Signal feed', auth: 'trader', invokable: false },
  ],
};

const READINESS = {
  total: 240, production_reachability_measured: 1, production_reachability_unknown: 239, invalid_vectors: {},
  capabilities: {
    'positions.list': { declared_state: 'live', implementation: 'present', production_reachability: 'pass' },
    'signals.feed': { declared_state: 'live', implementation: 'present', production_reachability: 'unknown' },
  },
};

const MINE = {
  role: 'superadmin', is_superadmin: true,
  tiers: { read: { positions: true, orders: true }, write: { close: true } },
  quorum_needs_superadmin_kinds: ['live_enablement', 'settlement_exception'],
};

function renderPage() {
  const qc = new QueryClient({
    defaultOptions: {
      queries: { retry: false, refetchInterval: false, refetchOnMount: false, refetchOnWindowFocus: false, refetchOnReconnect: false },
    },
  });
  qc.setQueryData(['ai-core', 'capability-registry'], REGISTRY);
  qc.setQueryData(['ai-core', 'capability-app'], APP);
  qc.setQueryData(['ai-core', 'capability-readiness'], READINESS);
  qc.setQueryData(['ai-core', 'capabilities'], MINE);
  return render(
    <MemoryRouter initialEntries={['/intelligence/capabilities']}>
      <QueryClientProvider client={qc}>
        <CapabilitiesWorkspace />
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

afterEach(cleanup);

describe('Capabilities — what a row does when you press it', () => {
  it('offers the page without opening anything', () => {
    renderPage();
    expect(screen.queryByRole('region')).toBeNull();
  });

  it('opens a disagreement with the section that declares it', () => {
    renderPage();
    const row = screen.getByRole('button', { name: /kits\.identity_tuple/ });
    expect(row.getAttribute('aria-expanded')).toBe('false');

    fireEvent.click(row);

    expect(row.getAttribute('aria-expanded')).toBe('true');
    const panel = screen.getByRole('region', { name: 'Discrepancy — kits.identity_tuple' });
    expect(within(panel).getByText(/registered by no route/)).toBeTruthy();
    expect(within(panel).getByText('K')).toBeTruthy();
  });

  it('opens an area into the capability rows its count is made of', () => {
    renderPage();
    const row = screen.getByTitle('Open the positions capabilities');

    fireEvent.click(row);

    const panel = screen.getByRole('region', { name: 'Area — positions' });
    // the two facts a count cannot carry: the tier split and how many rows are
    // genuinely documented
    expect(within(panel).getByText('1 read · 1 write')).toBeTruthy();
    expect(within(panel).getByText('1 of 2')).toBeTruthy();
    expect(within(panel).getByText(/GET \/api\/positions/)).toBeTruthy();
    expect(within(panel).getByText(/POST \/api\/positions\/close/)).toBeTruthy();
  });

  it('closes the area and leaves the row as it was', () => {
    renderPage();
    const row = screen.getByTitle('Open the positions capabilities');
    fireEvent.click(row);

    fireEvent.click(screen.getByRole('button', { name: 'Close Area — positions' }));

    expect(screen.queryByRole('region')).toBeNull();
    expect(row.getAttribute('aria-expanded')).toBe('false');
  });

  it('opens a proven-reachable capability into its three verdicts', () => {
    renderPage();
    fireEvent.click(screen.getByRole('button', { name: 'positions.list' }));

    const panel = screen.getByRole('region', { name: 'Reachability — positions.list' });
    expect(within(panel).getByText('pass')).toBeTruthy();
    expect(within(panel).getByText('present')).toBeTruthy();
    // the whole point of the split: registered is not the same claim as reachable
    expect(within(panel).getByText(/only the third is a claim about production/)).toBeTruthy();
  });

  it('opens the quorum a kind needs, and says what this caller is', () => {
    renderPage();
    fireEvent.click(screen.getByRole('button', { name: 'settlement_exception' }));

    const panel = screen.getByRole('region', { name: 'Quorum — settlement_exception' });
    expect(within(panel).getByText(/a superadmin must be one of them/)).toBeTruthy();
    expect(within(panel).getByText(/superadmin \u00b7 superadmin yes/)).toBeTruthy();
  });

  it('opens a tier into the map the caller can reach', () => {
    renderPage();
    fireEvent.click(screen.getByTitle('Open the read tier'));

    const panel = screen.getByRole('region', { name: 'Tier — read' });
    expect(within(panel).getByText('a keyed map')).toBeTruthy();
    expect(within(panel).getByText('2 entries')).toBeTruthy();
    // the map itself is printed verbatim rather than summarised away
    expect(within(panel).getByText(/"positions":true/)).toBeTruthy();
  });

  it('replaces the open row inside one list rather than stacking it', () => {
    renderPage();
    fireEvent.click(screen.getByTitle('Open the positions capabilities'));
    fireEvent.click(screen.getByTitle('Open the signals capabilities'));

    expect(screen.getAllByRole('region')).toHaveLength(1);
    expect(screen.getByRole('region', { name: 'Area — signals' })).toBeTruthy();
    expect(screen.queryByRole('region', { name: 'Area — positions' })).toBeNull();
  });

  it('lets two different lists be open at once, each on its own row', () => {
    renderPage();
    fireEvent.click(screen.getByTitle('Open the positions capabilities'));
    fireEvent.click(screen.getByRole('button', { name: 'settlement_exception' }));

    expect(screen.getAllByRole('region')).toHaveLength(2);
    expect(screen.getByRole('region', { name: 'Area — positions' })).toBeTruthy();
    expect(screen.getByRole('region', { name: 'Quorum — settlement_exception' })).toBeTruthy();
  });
});
