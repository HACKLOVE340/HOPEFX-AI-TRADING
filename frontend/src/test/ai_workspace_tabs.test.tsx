/**
 * The AI workspace: Chart, Strategy and Assistant as tabs on one page.
 *
 * Pinned: the `?tab=` parameter picks the tab; only the active tab is mounted, so an
 * inactive page does not fetch; arrow keys move between tabs.
 */
import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { AIWorkspace } from '../pages/AIWorkspace';
import { useStore } from '../store';

const mountedChart = vi.fn();
const mountedStrategy = vi.fn();

const Chart = () => {
  mountedChart();
  return <div>chart page</div>;
};
const Strategy = () => {
  mountedStrategy();
  return <div>strategy page</div>;
};

const tabs = [
  { id: 'chart', label: 'Chart Bot', element: <Chart /> },
  { id: 'strategy', label: 'Strategy', element: <Strategy /> },
];

function LocationProbe() {
  const location = useLocation();
  return <div data-testid="loc">{location.search}</div>;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/ai-workspace" element={<AIWorkspace tabs={tabs} />} />
      </Routes>
      <LocationProbe />
    </MemoryRouter>,
  );
}

describe('the AI workspace tabs', () => {
  it('shows the tab named in the URL', () => {
    renderAt('/ai-workspace?tab=strategy');
    expect(screen.getByText('strategy page')).toBeTruthy();
    expect(screen.getByRole('tab', { name: 'Strategy' }).getAttribute('aria-selected')).toBe('true');
  });

  it('shows the first tab when the URL names none or an unknown one', () => {
    renderAt('/ai-workspace?tab=nope');
    expect(screen.getByText('chart page')).toBeTruthy();
  });

  it('mounts only the active tab', () => {
    mountedChart.mockClear();
    mountedStrategy.mockClear();
    renderAt('/ai-workspace?tab=chart');
    expect(mountedChart).toHaveBeenCalled();
    expect(mountedStrategy).not.toHaveBeenCalled();
  });

  it('selecting a tab writes it to the URL', () => {
    renderAt('/ai-workspace?tab=chart');
    fireEvent.click(screen.getByRole('tab', { name: 'Strategy' }));
    expect(screen.getByTestId('loc').textContent).toBe('?tab=strategy');
    expect(screen.getByText('strategy page')).toBeTruthy();
  });

  it('the arrow keys move to the next and previous tab', () => {
    renderAt('/ai-workspace?tab=chart');
    fireEvent.keyDown(screen.getByRole('tab', { name: 'Chart Bot' }), { key: 'ArrowRight' });
    expect(screen.getByText('strategy page')).toBeTruthy();
    fireEvent.keyDown(screen.getByRole('tab', { name: 'Strategy' }), { key: 'ArrowLeft' });
    expect(screen.getByText('chart page')).toBeTruthy();
  });
});

describe('the workspace lists only the tabs the plan can open', () => {
  const gatedTabs = [
    { id: 'chart', label: 'Chart Bot', featureKey: 'ai-chart', element: <Chart /> },
    { id: 'strategy', label: 'Strategy', featureKey: 'ai-strategy', element: <Strategy /> },
    { id: 'assistant', label: 'Assistant', element: <div>assistant page</div> },
  ];

  function renderGated(url: string) {
    return render(
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/ai-workspace" element={<AIWorkspace tabs={gatedTabs} />} />
        </Routes>
      </MemoryRouter>,
    );
  }

  const signedInAs = (plan: string) =>
    useStore.setState({ user: { id: 'u', email: 'a@b.c', username: 'x', role: 'user' } as never, plan: plan as never });

  it('a free user sees the Assistant tab only', () => {
    signedInAs('free');
    renderGated('/ai-workspace');
    expect(screen.queryByRole('tab', { name: 'Chart Bot' })).toBeNull();
    expect(screen.queryByRole('tab', { name: 'Strategy' })).toBeNull();
    expect(screen.getByRole('tab', { name: 'Assistant' })).toBeTruthy();
    expect(screen.getByText('assistant page')).toBeTruthy();
  });

  it('a professional user sees every tab', () => {
    signedInAs('professional');
    renderGated('/ai-workspace');
    expect(screen.getByRole('tab', { name: 'Chart Bot' })).toBeTruthy();
    expect(screen.getByRole('tab', { name: 'Strategy' })).toBeTruthy();
    expect(screen.getByRole('tab', { name: 'Assistant' })).toBeTruthy();
  });

  it('a gated tab named in the URL falls back to the first visible tab', () => {
    signedInAs('free');
    renderGated('/ai-workspace?tab=strategy');
    expect(screen.getByText('assistant page')).toBeTruthy();
  });

  it('with no signed-in user, gated tabs are hidden', () => {
    useStore.setState({ user: null, plan: 'free' as never });
    renderGated('/ai-workspace');
    expect(screen.queryByRole('tab', { name: 'Chart Bot' })).toBeNull();
    expect(screen.getByRole('tab', { name: 'Assistant' })).toBeTruthy();
  });
});
