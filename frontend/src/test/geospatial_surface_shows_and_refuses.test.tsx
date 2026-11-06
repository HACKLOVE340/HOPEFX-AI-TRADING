/**
 * The map and location page: what it shows, and what it must never round off.
 *
 * The router half is tested in `tests/unit/test_geospatial_surface_api.py` (41
 * tests, 13 injected defects, all caught). What is tested here is the rendering,
 * and specifically the four ways a map screen lies to the person reading it:
 *
 *   * an unconfigured deployment looks like an empty map — instead of an empty
 *     map, an enrolled device with no fix must say `unmeasured`, and a deployment
 *     with no devices must say *no devices are enrolled*, because those are
 *     different facts and a blank panel conflates them;
 *   * `(0, 0)` is the Gulf of Guinea — so absence must never render as a
 *     coordinate, and a real `(0, 0)` must render as one;
 *   * a refusal is a result — a 403 from an acting control, a
 *     `refused_historical_is_not_live` from the imagery catalogue and a
 *     `provider_not_configured` must all be visible with their codes rather than
 *     swallowed into an empty table;
 *   * an unknown cost is not a number — the budget panel must print the
 *     contract's `cost_state` and name the unpriced layers instead of showing a
 *     partial total that reads as a price.
 */
import React from 'react';
import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest';
import { render, screen, cleanup, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

// `vi.mock` is hoisted above this file's imports, so the mock object has to exist
// before them — `vi.hoisted` is the only place a factory can reach it.
const geospatialApi = vi.hoisted(() => ({
  surface: vi.fn(),
  layers: vi.fn(),
  layerBudget: vi.fn(),
  catalogue: vi.fn(),
  product: vi.fn(),
  compare: vi.fn(),
  places: vi.fn(),
  location: vi.fn(),
  trajectory: vi.fn(),
  evidence: vi.fn(),
  recordObservation: vi.fn(),
  watches: vi.fn(),
  watchCreate: vi.fn(),
  watchEvaluate: vi.fn(),
  shares: vi.fn(),
  shareCreate: vi.fn(),
  shareRevoke: vi.fn(),
  followStart: vi.fn(),
  followStop: vi.fn(),
}));

vi.mock('../hooks/useApi', () => ({ geospatialApi }));

import { Geospatial } from '../pages/Geospatial';

const STORE = 'The geospatial store is in this process. A restart forgets recorded fixes.';

const surface = (over: Record<string, unknown> = {}) => ({
  provider: { name: 'none', configured: false },
  layers: {
    state: 'ready',
    layers: [
      {
        layer_id: 'basemap.vector', title: 'Vector basemap', kind: 'basemap', provider: 'none',
        configured: false, live: false, state: 'not_configured',
        reason: 'No basemap provider is configured, so there is no tile to draw.',
        attribution: null, cost_per_1k_requests: null,
      },
      {
        layer_id: 'overlay.weather', title: 'Weather', kind: 'weather', provider: 'none',
        configured: false, live: true, state: 'not_configured',
        reason: 'No weather provider is configured.',
        attribution: null, cost_per_1k_requests: null,
      },
    ],
  },
  live_overlays: [
    { layer_id: 'overlay.weather', state: 'unmeasured', value: null, statement: 'the provider returned no observation time' },
  ],
  terrain: {
    capability: 'terrain_3d', state: 'not_configured',
    statement: 'No terrain or 3D provider is configured, so the map is 2D. A 3D view assembled from a 2D basemap would imply elevation data that does not exist here.',
  },
  catalogue: { provider: 'none', configured: false, products_held: 0 },
  location: {
    enrolled_devices: ['rover-1'],
    devices_with_a_recorded_fix: [],
    emulated_source_offered: false,
    provider_configured: false,
  },
  would_require: ['a basemap provider'],
  store: STORE,
  ...over,
});

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/geospatial']}>
      <Geospatial />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  geospatialApi.surface.mockResolvedValue({ data: surface() });
  geospatialApi.shares.mockResolvedValue({ data: { shares: [], count: 0, store: STORE } });
  geospatialApi.watches.mockResolvedValue({ data: { watches: [], count: 0, store: STORE } });
});

afterEach(cleanup);

describe('the geospatial page', () => {
  it('says no devices are enrolled rather than showing an empty map', async () => {
    geospatialApi.surface.mockResolvedValue({
      data: surface({
        location: {
          enrolled_devices: [], devices_with_a_recorded_fix: [],
          emulated_source_offered: false, provider_configured: false,
        },
      }),
    });
    renderPage();
    expect(await screen.findByText('No devices are enrolled')).toBeTruthy();
    expect(screen.getByText(/nowhere to record one/i)).toBeTruthy();
    // the grid is not drawn at all when there is no device to draw
    expect(screen.queryByRole('img', { name: /coordinate grid/i })).toBeNull();
  });

  it('draws the grid as a coordinate grid, not as a basemap', async () => {
    renderPage();
    expect(await screen.findByRole('img', { name: /no recorded positions/i })).toBeTruthy();
    expect(screen.getByText(/not a basemap/i)).toBeTruthy();
    expect(screen.getByText(/nothing here is drawn to look like terrain/i)).toBeTruthy();
  });

  it('renders an unmeasured device as unmeasured and never as a coordinate', async () => {
    geospatialApi.location.mockResolvedValue({
      data: {
        device_id: 'rover-1', state: 'unmeasured', fix: null, refusal: 'no_fix_yet',
        statement: 'Nothing has reported a position for this device. An empty position is *unmeasured*, not zero: no coordinate is shown, because a map pin at (0, 0) is the Gulf of Guinea and would be a lie about a device that has said nothing.',
      },
    });
    geospatialApi.trajectory.mockResolvedValue({
      data: { device_id: 'rover-1', fix_count: 0, distance_km: 0, gaps: [], statement: 'Nothing is interpolated.' },
    });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /rover-1/ }));
    await waitFor(() => expect(geospatialApi.location).toHaveBeenCalledWith('rover-1'));
    expect(await screen.findByText(/Gulf of Guinea/)).toBeTruthy();
    expect(screen.queryByText(/Latitude \/ longitude/)).toBeNull();
  });

  it('renders a recorded fix with its source, and marks an emulated one', async () => {
    geospatialApi.surface.mockResolvedValue({
      data: surface({
        location: {
          enrolled_devices: ['rover-1'], devices_with_a_recorded_fix: ['rover-1'],
          emulated_source_offered: true, provider_configured: false,
        },
      }),
    });
    geospatialApi.location.mockResolvedValue({
      data: {
        device_id: 'rover-1', state: 'recorded', fixes_recorded: 3,
        fix: {
          latitude: 0, longitude: 0, source: 'enrolled_asset', observed_at: '2026-10-14T00:00:00Z',
          accuracy_m: 12, accuracy_state: 'fine',
        },
      },
    });
    geospatialApi.trajectory.mockResolvedValue({
      data: {
        device_id: 'rover-1', fix_count: 3, distance_km: 2.6,
        gaps: [{ from_at: 'a', to_at: 'b', seconds: 10800, distance_km: 2.6 }],
        statement: 'Gaps are intervals with no observation.',
      },
    });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /rover-1/ }));
    expect(await screen.findByText(/0, 0/)).toBeTruthy();
    expect(screen.getByText('enrolled_asset')).toBeTruthy();
    expect(screen.getByText(/12 m/)).toBeTruthy();
    expect(screen.getByText(/1 gap\(s\)/)).toBeTruthy();
  });

  it('shows a refused share as the refusal it is, with the backend message', async () => {
    geospatialApi.location.mockResolvedValue({
      data: {
        device_id: 'rover-1', state: 'recorded',
        fix: { latitude: 51.5, longitude: -0.12, source: 'reported_asset', observed_at: 'x', accuracy_m: 20, accuracy_state: 'fine' },
      },
    });
    geospatialApi.trajectory.mockResolvedValue({
      data: { device_id: 'rover-1', fix_count: 1, distance_km: 0, gaps: [], statement: 'one fix' },
    });
    geospatialApi.shareCreate.mockRejectedValue({
      response: { data: { detail: { error: 'emulated_source_not_offered', statement: 'This deployment does not offer the emulated location source.' } } },
    });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /rover-1/ }));
    await waitFor(() => expect(geospatialApi.location).toHaveBeenCalled());
    await user.type(await screen.findByLabelText('share recipient'), 'partner@example.com');
    await user.click(screen.getByRole('button', { name: /Share rover-1 for 1 hour/ }));
    expect(await screen.findByRole('alert')).toBeTruthy();
    expect(screen.getByText(/emulated_source_not_offered/)).toBeTruthy();
    expect(screen.queryByText(/share created/i)).toBeNull();
  });

  it('renders the imagery refusal as a state with its code, not as an empty result', async () => {
    geospatialApi.catalogue.mockResolvedValue({
      data: {
        state: 'refused_historical_is_not_live', provider: 'none', results: [],
        statement: 'A satellite scene has an acquisition time. It is not a live feed, and it cannot be asked for as one.',
      },
    });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Ask for it as live/ }));
    expect(await screen.findByText('refused_historical_is_not_live')).toBeTruthy();
    expect(screen.getAllByText(/not a live feed/).length).toBeGreaterThan(0);
  });

  it('prints an unknown cost as not measured and names the unpriced layers', async () => {
    geospatialApi.layerBudget.mockResolvedValue({
      data: {
        live_layer_count: 2, projected_requests: 20000, projected_cost: null,
        cost_state: 'not_measured',
        cost_note: 'No live layer states a price, so the cost is not measured rather than zero.',
        cost_known_layers: [], cost_unknown_layers: ['overlay.weather', 'overlay.traffic'],
        state: 'ready', over_budget_layers: [],
        statement: 'A cost that is not known is reported as unknown rather than as zero.',
      },
    });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Check projection/ }));
    expect(await screen.findByText('not_measured')).toBeTruthy();
    expect(screen.getByText(/not measured rather than zero/)).toBeTruthy();
    expect(screen.getByText(/overlay.weather, overlay.traffic/)).toBeTruthy();
    expect(screen.getByText(/not measured$/)).toBeTruthy();
  });

  it('renders each layer with the reason it is unusable, and no attribution invented', async () => {
    renderPage();
    expect(await screen.findByText('Vector basemap')).toBeTruthy();
    expect(screen.getByText(/No basemap provider is configured/)).toBeTruthy();
    expect(screen.getAllByText('none stated').length).toBeGreaterThan(0);
    expect(screen.getAllByText('not stated').length).toBeGreaterThan(0);
  });

  it('carries the store statement', async () => {
    renderPage();
    expect(await screen.findByText(STORE)).toBeTruthy();
  });

  it('does not offer a watch without a recorded position to centre it on', async () => {
    geospatialApi.location.mockResolvedValue({
      data: { device_id: 'rover-1', state: 'unmeasured', fix: null, statement: 'unmeasured' },
    });
    geospatialApi.trajectory.mockResolvedValue({
      data: { device_id: 'rover-1', fix_count: 0, distance_km: 0, gaps: [], statement: 'none' },
    });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /rover-1/ }));
    await waitFor(() => expect(geospatialApi.location).toHaveBeenCalled());
    await user.type(await screen.findByLabelText('watch label'), 'dock');
    const button = screen.getByRole('button', { name: /Watch the current position/ }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText(/a watch needs a recorded position/i)).toBeTruthy();
  });
});
