/**
 * The five reference cards around the presence (AI Hub reference picture).
 *
 * Each card either shows a value it measured, or says it is unknown. Clicking
 * a card sends the same phrase the command bar would, so the surface opens
 * through the normal path, not a second one.
 */
import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { PresenceReferenceCards } from '../hub/PresenceReferenceCards';

const healthyFeed = { ok: true, status: 200, json: async () => ({ state: 'healthy', is_live: true, age_s: 3, sources_up: 2 }) };
const riskUnpublished = {
  ok: true,
  status: 200,
  json: async () => ({ available: false, reason: 'No risk snapshot is published yet.' }),
};

const fetcherWith = (feed: unknown, risk: unknown) =>
  vi.fn(async (url: string) => (String(url).includes('feed-status') ? feed : risk)) as unknown as typeof fetch;

const mountWith = async (fetcher: typeof fetch, onCommand = vi.fn()) => {
  await act(async () => {
    render(<PresenceReferenceCards onCommand={onCommand} fetcher={fetcher} />);
  });
  return onCommand;
};

describe('the five reference cards', () => {
  it('shows Presence, Model route, Agents, Risk and Market', async () => {
    await mountWith(fetcherWith(healthyFeed, riskUnpublished));
    for (const title of ['Presence', 'Model route', 'Agents', 'Risk', 'Market']) {
      expect(screen.getByText(title, { selector: 'div' })).toBeTruthy();
    }
  });

  it.each([
    ['Open Risk limits and headroom', 'risk'],
    ['Open What the agents are doing', 'agents'],
    ['Open Market headlines', 'news'],
    ['Open Recent model calls', 'model calls'],
  ])('clicking %s opens a dialog, and Open full view sends the command-bar phrase', async (name, phrase) => {
    const onCommand = await mountWith(fetcherWith(healthyFeed, riskUnpublished));
    fireEvent.click(screen.getByRole('button', { name }));
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(onCommand).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Open full view' }));
    expect(onCommand).toHaveBeenCalledWith(phrase);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('Escape closes the dialog and returns focus to the card that opened it', async () => {
    await mountWith(fetcherWith(healthyFeed, riskUnpublished));
    const card = screen.getByRole('button', { name: 'Open Risk limits and headroom' });
    card.focus();
    fireEvent.click(card);
    expect(document.activeElement?.textContent).toContain('Close');
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(card);
  });

  it('tells the figure where to look while a card is open, and clears it on close', async () => {
    const onTurn = vi.fn();
    await act(async () => {
      render(<PresenceReferenceCards onCommand={vi.fn()} fetcher={fetcherWith(healthyFeed, riskUnpublished)} onTurn={onTurn} />);
    });
    fireEvent.click(screen.getByRole('button', { name: 'Open Risk limits and headroom' }));
    expect(onTurn).toHaveBeenLastCalledWith(expect.objectContaining({ x: expect.any(Number), y: expect.any(Number) }));
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(onTurn).toHaveBeenLastCalledWith(null);
  });

  it('shows the expired state from a 401 and replaces the readings', async () => {
    const expired = { ok: false, status: 401, json: async () => ({}) };
    await mountWith(fetcherWith(expired, riskUnpublished));
    expect(await screen.findAllByText('Session expired. Sign in again to read live state.')).not.toHaveLength(0);
  });

  it('shows the denied state from a 403', async () => {
    const denied = { ok: false, status: 403, json: async () => ({}) };
    await mountWith(fetcherWith(healthyFeed, denied));
    expect(await screen.findAllByText('Read-only denied. This role cannot read this status.')).not.toHaveLength(0);
  });

  it('says offline when the browser is offline, and does not show Online', async () => {
    const spy = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false);
    try {
      await mountWith(fetcherWith(healthyFeed, riskUnpublished));
      expect(await screen.findAllByText('Offline. Values may be stale.')).not.toHaveLength(0);
      expect(screen.queryByText('Online')).toBeNull();
    } finally {
      spy.mockRestore();
    }
  });

  it('shows the empty state when no provider is configured', async () => {
    const models = { ok: true, status: 200, json: async () => ({ providers: [{ name: 'a', configured: false, models: [] }] }) };
    const f = vi.fn(async (url: string) => (String(url).includes('/api/ai-core/models') ? models : String(url).includes('feed-status') ? healthyFeed : riskUnpublished)) as unknown as typeof fetch;
    await mountWith(f);
    expect(await screen.findByText(/No providers set yet/)).toBeTruthy();
  });

  it('the Presence card is a status readout, not a button', async () => {
    await mountWith(fetcherWith(healthyFeed, riskUnpublished));
    expect(screen.queryByRole('button', { name: /presence/i })).toBeNull();
  });
});

describe('readings are measured or unknown, never invented', () => {
  it('reports Online only from a fresh, live feed', async () => {
    await mountWith(fetcherWith(healthyFeed, riskUnpublished));
    expect(await screen.findByText('Online')).toBeTruthy();
  });

  it('reports unknown when the feed is unavailable', async () => {
    const failing = { ok: false, status: 503, json: async () => ({}) };
    await mountWith(fetcherWith(failing, riskUnpublished));
    expect(await screen.findByText('unknown')).toBeTruthy();
    expect(screen.queryByText('Online')).toBeNull();
  });

  it('shows headroom as unknown and gives the reason the snapshot gave', async () => {
    await mountWith(fetcherWith(healthyFeed, riskUnpublished));
    expect(await screen.findByText('Headroom unknown')).toBeTruthy();
    expect(screen.getByText('No risk snapshot is published yet.', { exact: false })).toBeTruthy();
  });

  it('shows model route and agents from the real status endpoints', async () => {
    const models = { ok: true, status: 200, json: async () => ({ providers: [
      { name: 'a', configured: true, models: ['m1', 'm2'] },
      { name: 'b', configured: false, models: ['m3'] },
    ] }) };
    const dept = { ok: true, status: 200, json: async () => ({ actions_declared: 20, actions_implemented: 17 }) };
    const f = vi.fn(async (url: string) => {
      const u = String(url);
      if (u.includes('feed-status')) return healthyFeed;
      if (u.includes('/api/ai-core/models')) return models;
      if (u.includes('/api/ai-core/departments')) return dept;
      return riskUnpublished;
    }) as unknown as typeof fetch;
    await mountWith(f);
    expect(await screen.findByText('1 of 2 providers set · 3 models')).toBeTruthy();
    expect(await screen.findByText('17 of 20 actions wired')).toBeTruthy();
  });

  it('says unknown when the model and department endpoints fail', async () => {
    const failing = { ok: false, status: 500, json: async () => ({}) };
    const f = vi.fn(async (url: string) => {
      const u = String(url);
      if (u.includes('feed-status')) return healthyFeed;
      if (u.includes('/api/ai-core/')) return failing;
      return riskUnpublished;
    }) as unknown as typeof fetch;
    await mountWith(f);
    expect(await screen.findByText(/Route unknown/)).toBeTruthy();
    expect(await screen.findByText(/Activity unknown/)).toBeTruthy();
  });
});

describe('colour and wiring', () => {
  const source = readFileSync(resolve(__dirname, '../hub/PresenceReferenceCards.tsx'), 'utf8');

  it('uses presence tokens, not literal colours', () => {
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(source).toContain('var(--presence-');
  });

  it('is mounted by the stage only on the empty plane', () => {
    const stage = readFileSync(resolve(__dirname, '../hub/PresenceStage.tsx'), 'utf8');
    // The empty plane now has a second possible occupant: the approved command
    // center composition. The cards keep their rule — mounted only when nothing
    // was summoned and no reference artwork is up — and gain the clause that
    // says so, because two idles at once is not a composition.
    expect(stage).toMatch(
      /\{!hasSurfaces && !referenceArtwork && !commandCenterShown && \(\s*<PresenceReferenceCards/,
    );
    expect(stage).toMatch(/\{commandCenterShown && \(/);
  });
});

describe('provider down is shown only when the breaker says so', () => {
  const routeWith = (rows: unknown[]) => {
    const models = { ok: true, status: 200, json: async () => ({ providers: rows }) };
    return vi.fn(async (url: string) => {
      const u = String(url);
      if (u.includes('/api/ai-core/models')) return models;
      if (u.includes('feed-status')) return healthyFeed;
      return riskUnpublished;
    }) as unknown as typeof fetch;
  };

  it('says a configured vendor is down when its circuit is open', async () => {
    await mountWith(routeWith([
      { provider: 'openai', configured: true, models: ['m1'], circuit: 'open' },
      { provider: 'groq', configured: true, models: ['m2'], circuit: 'closed' },
    ]));
    expect(await screen.findByText(/Provider down: 1 of 2 set/)).toBeTruthy();
  });

  it('does not call a vendor down when its circuit state is unknown', async () => {
    await mountWith(routeWith([
      { provider: 'openai', configured: true, models: ['m1'], circuit: 'unknown' },
    ]));
    expect(await screen.findByText('1 of 1 providers set · 1 models')).toBeTruthy();
    expect(screen.queryByText(/Provider down/)).toBeNull();
  });

  it('ignores an open circuit on a vendor with no key set', async () => {
    await mountWith(routeWith([
      { provider: 'openai', configured: false, models: [], circuit: 'open' },
      { provider: 'groq', configured: true, models: ['m2'], circuit: 'closed' },
    ]));
    expect(await screen.findByText('1 of 2 providers set · 1 models')).toBeTruthy();
  });
});
