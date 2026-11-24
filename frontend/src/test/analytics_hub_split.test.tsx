/**
 * Volume 01, V1-02 (owner, 2026-11-23): "Analytics holds 20 destinations
 * across 5 unrelated jobs... Split into Research, Strategy lab (backtest,
 * walk-forward, A/B, indicators, builder) and Risk tools."
 *
 * The sidebar column has a hard ceiling (nav_hub_reachability.test.ts:
 * topLevelItems + HUBS <= 20), so this is NOT three new top-level hubs —
 * that would push the column from 19 rows to 21. It is the /analytics hub
 * PAGE itself, split into three labelled sections instead of one flat grid
 * of 20 cards. The route, the sidebar entry and every child page are
 * unchanged.
 */
import React from 'react';
import { describe, it, expect } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { itemsInHub, ANALYTICS_SUBGROUPS, analyticsSubgroupOf } from '../components/sidebar/navConfig';

vi.mock('../hub/chatContext', () => ({ hubChatContext: () => ({}) }));

import Hub from '../pages/Hub';
import { useStore } from '../store';

function renderAnalytics(role = 'admin') {
  useStore.setState({ user: { id: 'u', username: role, role, plan: 'enterprise' } as never });
  return render(
    <MemoryRouter initialEntries={['/analytics']}>
      <Hub />
    </MemoryRouter>,
  );
}

describe('every Analytics-hub item is in exactly one subgroup', () => {
  it('covers all 20 items with no overlap and no leftover', () => {
    const items = itemsInHub('analytics');
    const grouped = new Set<string>();
    for (const group of Object.values(ANALYTICS_SUBGROUPS)) {
      for (const path of group) {
        expect(grouped.has(path), `${path} is in two subgroups`).toBe(false);
        grouped.add(path);
      }
    }
    const missing = items.filter((i) => !grouped.has(i.path));
    expect(missing.map((i) => i.path), 'items on the Analytics hub but in no subgroup').toEqual([]);
    const extra = [...grouped].filter((p) => !items.some((i) => i.path === p));
    expect(extra, 'subgroup entries that are not actually Analytics-hub items').toEqual([]);
  });

  it('analyticsSubgroupOf resolves every analytics path', () => {
    for (const item of itemsInHub('analytics')) {
      expect(analyticsSubgroupOf(item.path), item.path).not.toBeNull();
    }
  });
});

describe('the Analytics hub page renders three sections', () => {
  it('shows Research, Strategy lab and Risk tools headings', () => {
    renderAnalytics();
    expect(screen.getByRole('heading', { name: /research/i })).toBeTruthy();
    expect(screen.getByRole('heading', { name: /strategy lab/i })).toBeTruthy();
    expect(screen.getByRole('heading', { name: /risk tools/i })).toBeTruthy();
  });

  it('puts Backtest under Strategy lab and Risk Calculator under Risk tools', () => {
    renderAnalytics();
    const strategyLab = screen.getByRole('heading', { name: /strategy lab/i }).closest('section')
      ?? screen.getByRole('heading', { name: /strategy lab/i }).parentElement!;
    expect(within(strategyLab as HTMLElement).getByText('Backtest')).toBeTruthy();
    const riskTools = screen.getByRole('heading', { name: /risk tools/i }).closest('section')
      ?? screen.getByRole('heading', { name: /risk tools/i }).parentElement!;
    expect(within(riskTools as HTMLElement).getByText('Risk Calculator')).toBeTruthy();
  });

  it('does not render the three-section split for a different hub', () => {
    useStore.setState({ user: { id: 'u', username: 'a', role: 'admin', plan: 'enterprise' } as never });
    render(
      <MemoryRouter initialEntries={['/community']}>
        <Hub />
      </MemoryRouter>,
    );
    expect(screen.queryByRole('heading', { name: /strategy lab/i })).toBeNull();
  });
});
