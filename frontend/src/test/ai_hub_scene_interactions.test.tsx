import { createElement } from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useStore } from '../store';
import AIHubScene from '../pages/AIHubScene';

vi.mock('../hub/AIHubThreeScene', () => ({
  default: ({ mode }: { mode: 'world' | 'chamber' }) => createElement('div', {
    'data-testid': 'mock-3d-scene',
    'data-mode': mode,
  }),
}));

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="current-path">{location.pathname}</output>;
}

function renderHub() {
  return render(
    <MemoryRouter initialEntries={['/ai']}>
      <AIHubScene />
      <LocationProbe />
    </MemoryRouter>,
  );
}

describe('the spatial AI Hub', () => {
  beforeEach(() => {
    useStore.setState({
      wsStatus: 'disconnected',
      feedStale: false,
      lastDataAt: null,
      prices: {},
      aiJobs: {},
    } as never);
  });

  it('shows unavailable or unverified data honestly instead of implying the feed is live', () => {
    renderHub();
    expect(screen.getByTestId('aihub-data-status')).toHaveTextContent('FEED NOT VERIFIED');
    expect(screen.getByTestId('aihub-data-status')).toHaveTextContent('WS DISCONNECTED');
    expect(screen.getByTestId('aihub-job-status')).toHaveTextContent('0 RUNNING · 0 QUEUED');
  });

  it('marks a market feed live only when the shared application selector confirms it', () => {
    useStore.setState({
      wsStatus: 'connected',
      feedStale: false,
      lastDataAt: Date.now(),
      prices: { 'XAU/USD': { paper_only: false } },
    } as never);
    renderHub();
    expect(screen.getByTestId('aihub-data-status')).toHaveTextContent('FEED LIVE');
    expect(screen.getByTestId('aihub-data-status')).toHaveTextContent('WS CONNECTED');
  });

  it('does not label a paper-only price feed as live', () => {
    useStore.setState({
      wsStatus: 'connected',
      feedStale: false,
      lastDataAt: Date.now(),
      prices: { 'XAU/USD': { paper_only: true } },
    } as never);
    renderHub();
    expect(screen.getByTestId('aihub-data-status')).toHaveTextContent('FEED NOT VERIFIED');
  });

  it('enters the citadel and returns to the outer observatory through direct scene controls', async () => {
    const user = userEvent.setup();
    renderHub();
    const scene = await screen.findByTestId('mock-3d-scene');
    expect(scene).toHaveAttribute('data-mode', 'world');

    await user.click(screen.getByTestId('aihub-citadel-node'));
    await waitFor(() => expect(screen.getByTestId('mock-3d-scene')).toHaveAttribute('data-mode', 'chamber'));
    expect(screen.getByRole('heading', { name: 'Citadel Observatory' })).toBeInTheDocument();
    expect(screen.getByTestId('aihub-portal-market')).toBeInTheDocument();
    await user.click(screen.getByTestId('aihub-portal-market'));
    expect(screen.getByRole('heading', { name: 'MARKET' })).toBeInTheDocument();

    await user.click(screen.getByTestId('aihub-citadel-node'));
    await waitFor(() => expect(screen.getByTestId('mock-3d-scene')).toHaveAttribute('data-mode', 'world'));
  });

  it('opens the existing Assistant from the central Presence figure', async () => {
    const user = userEvent.setup();
    renderHub();
    await user.click(screen.getByTestId('aihub-central-presence'));
    expect(screen.getByTestId('current-path')).toHaveTextContent('/ai-assistant');
  });

  it('makes every named architecture waypoint open its existing route', async () => {
    const user = userEvent.setup();
    renderHub();
    const mobileRail = screen.getByRole('navigation', { name: 'Mobile architectural waypoints' });
    expect(screen.getByText(/HOPEFX AI HUB/)).toBeInTheDocument();
    expect(screen.getByTestId('aihub-portal-presence')).toHaveAccessibleName(/REAL-TIME STATE.*LISTEN.*THINK.*ROUTE.*ACT/);
    expect(screen.getByTestId('aihub-portal-model-route')).toHaveAccessibleName(/FAST.*BALANCED.*DEEP.*CUSTOM/);
    expect(screen.getByTestId('aihub-portal-agents')).toHaveAccessibleName(/SPECIALIZED.*COLLABORATIVE.*AUTONOMOUS.*SCALABLE/);
    expect(screen.getByTestId('aihub-portal-risk')).toHaveAccessibleName(/LOW.*MEDIUM.*HIGH.*CRITICAL/);
    expect(screen.getByTestId('aihub-portal-market')).toHaveAccessibleName(/TRENDS.*SIGNALS.*OPPORTUNITIES.*IMPACT/);
    const destinations = [
      ['research', 'RESEARCH', 'RESEARCH', '/research'],
      ['strategy', 'STRATEGY', 'STRATEGY', '/strategy-builder'],
      ['operations', 'OPERATIONS', 'OPERATIONS', '/operations'],
      ['simulation', 'SIMULATION', 'SIMULATION', '/walk-forward'],
      ['model-governance', 'MODEL GOVERNANCE', 'AI Core', '/ai-core'],
      ['transparency', 'TRANSPARENCY', 'TRANSPARENCY', '/transparency'],
      ['audit', 'AUDIT', 'AUDIT', '/audit'],
    ] as const;

    for (const [id, title, openLabel, path] of destinations) {
      const mobileWaypoint = within(mobileRail).getByTestId(`aihub-mobile-landmark-${id}`);
      expect(mobileWaypoint).toHaveAccessibleName(`Inspect ${title} workspace`);
      await user.click(screen.getByTestId(`aihub-landmark-${id}`));
      await user.click(screen.getByRole('button', { name: `Open ${openLabel}` }));
      expect(screen.getByTestId('current-path')).toHaveTextContent(path);
      await user.click(mobileWaypoint);
      await user.click(screen.getByRole('button', { name: `Open ${openLabel}` }));
      expect(screen.getByTestId('current-path')).toHaveTextContent(path);
    }
  });

  it('drills into portal evidence and offers the real AI Core destination from search', async () => {
    const user = userEvent.setup();
    renderHub();

    await user.click(screen.getByTestId('aihub-portal-presence'));
    await user.click(screen.getByTestId('aihub-tab-evidence'));
    expect(screen.getByRole('tabpanel')).toHaveTextContent('WebSocket');
    expect(screen.getByRole('tabpanel')).toHaveTextContent('NOT VERIFIED');
    expect(screen.getByRole('tabpanel')).toHaveTextContent('does not request quotes');

    await user.click(screen.getByTestId('aihub-open-summon'));
    const dialog = screen.getByRole('dialog', { name: 'Summon Any Workspace' });
    const search = within(dialog).getByRole('searchbox', { name: 'Search all workspaces' });
    await user.type(search, 'AI Core');
    await user.click(within(dialog).getByRole('option', { name: /AI Core/i }));
    expect(screen.getByTestId('current-path')).toHaveTextContent('/ai-core');
  });

  it('supports direct zoom with the visible camera control', async () => {
    const user = userEvent.setup();
    renderHub();
    const camera = document.querySelector('.aihub-camera');
    expect(camera).toHaveStyle({ transform: 'translate(0px, 0px) scale(1)' });
    await user.click(screen.getByRole('button', { name: 'Zoom in' }));
    expect(camera).toHaveStyle({ transform: 'translate(0px, 0px) scale(1.06)' });
    fireEvent.wheel(screen.getByRole('group', { name: /outer observatory spatial navigation scene/i }), { deltaY: -100 });
    expect(camera).toHaveStyle({ transform: 'translate(0px, 0px) scale(1.11)' });
  });
});
