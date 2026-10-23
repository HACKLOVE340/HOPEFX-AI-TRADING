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
