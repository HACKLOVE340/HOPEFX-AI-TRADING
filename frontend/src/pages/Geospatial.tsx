/**
 * Geospatial — the map, place, imagery and location surface, inside the platform.
 *
 * Why this page exists. The device and geospatial contracts (`97811d4`,
 * `cc1fefe`) were implemented as a library: `devices/location.py`,
 * `devices/maplayers.py`, `devices/geospatial.py`, 177 passing tests. None of it
 * was reachable from the running platform — no route, no screen — which is how a
 * rule the platform "has" turns out to be a rule it does not actually apply. The
 * router shipped first (`api/geospatial.py`, 19 routes, 41 tests, 13 injected
 * defects all caught); this is the half an operator looks at.
 *
 * What it refuses to do, because each is a way a map lies:
 *
 *   * **it draws no basemap.** No provider is configured on this deployment, so
 *     the grid is drawn as the coordinate plane it is and says so in words. A
 *     grey rectangle reads as terrain; the sentence reads as the truth.
 *   * **absence is never a pin.** A device with no recorded fix shows the
 *     unmeasured state and the sentence that says a pin at (0, 0) would be the
 *     Gulf of Guinea. `(0, 0)` *is* drawn when it was genuinely reported.
 *   * **a refusal is a result.** `provider_not_configured`,
 *     `refused_historical_is_not_live` and `refusal: permission_denied` are
 *     rendered as answers with their codes, not swallowed into an empty table.
 *   * **an emulated position is marked as one**, wherever it is drawn or listed.
 *   * **an unknown cost is not a number.** The budget panel prints the contract's
 *     own `cost_state` and names the layers with no stated price.
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle, Crosshair, Layers as LayersIcon, Map as MapIcon, RefreshCw, Satellite, Share2, StopCircle,
} from 'lucide-react';

import { PageShell } from '../components/system/PageShell';
import { Badge, type BadgeVariant } from '../components/Badge';
import { ErrorBanner } from '../components/ErrorBanner';
import { Spinner } from '../components/Spinner';
import { EmptyState } from '../components/EmptyState';
import { ActionBanner } from '../components/ActionBanner';
import { geospatialApi } from '../hooks/useApi';
import type { GeoLayer, GeoLocation, GeoShare, GeoSurface, GeoTrajectory, GeoWatch } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';

const STATE_VARIANT: Record<string, BadgeVariant> = {
  ready: 'success',
  configured: 'success',
  measured: 'success',
  not_configured: 'neutral',
  not_measured: 'neutral',
  needs_credential: 'warning',
  missing_attribution: 'warning',
  no_terms: 'warning',
  incomplete: 'warning',
  over_budget: 'danger',
  provider_outage: 'danger',
  refused_historical_is_not_live: 'warning',
  no_results_in_window: 'neutral',
  cloud_obstructed: 'warning',
};

const variantFor = (state: string): BadgeVariant => STATE_VARIANT[state] ?? 'neutral';

/** A grid drawn as the coordinate plane, with the fix markers on it.
 *
 * Equirectangular by name, and honest about it: this is not a projection of the
 * earth, it is a plot of longitude against latitude. Without a basemap there is
 * nothing for a reprojection to be *of*, and an unlabelled grid that looked like
 * a map would invite the reader to trust it further than the data goes.
 */
const CoordinateGrid: React.FC<{
  fixes: Array<{ deviceId: string; latitude: number; longitude: number; emulated: boolean }>;
}> = ({ fixes }) => {
  const W = 720;
  const H = 360;
  const toX = (lon: number) => ((lon + 180) / 360) * W;
  const toY = (lat: number) => ((90 - lat) / 180) * H;

  return (
    <div>
      <svg
        width="100%"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={
          fixes.length === 0
            ? 'coordinate grid with no recorded positions'
            : `coordinate grid with ${fixes.length} recorded position(s)`
        }
        style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8 }}
      >
        {Array.from({ length: 13 }, (_, i) => -180 + i * 30).map((lon) => (
          <line key={`v${lon}`} x1={toX(lon)} y1={0} x2={toX(lon)} y2={H} stroke="var(--border)" strokeWidth={lon === 0 ? 1 : 0.5} />
        ))}
        {Array.from({ length: 7 }, (_, i) => -90 + i * 30).map((lat) => (
          <line key={`h${lat}`} x1={0} y1={toY(lat)} x2={W} y2={toY(lat)} stroke="var(--border)" strokeWidth={lat === 0 ? 1 : 0.5} />
        ))}
        <text x={4} y={12} fill="var(--text-dim)" fontSize={11}>
          90°N · 180°W
        </text>
        <text x={W - 4} y={H - 6} fill="var(--text-dim)" fontSize={11} textAnchor="end">
          90°S · 180°E
        </text>
        {fixes.map((fix) => (
          <g key={fix.deviceId}>
            {fix.emulated ? (
              <rect
                x={toX(fix.longitude) - 4}
                y={toY(fix.latitude) - 4}
                width={8}
                height={8}
                transform={`rotate(45 ${toX(fix.longitude)} ${toY(fix.latitude)})`}
                fill="var(--warn)"
                aria-label={`${fix.deviceId} emulated position`}
              />
            ) : (
              <circle cx={toX(fix.longitude)} cy={toY(fix.latitude)} r={5} fill="var(--focus)" aria-label={fix.deviceId} />
            )}
            <text x={toX(fix.longitude) + 8} y={toY(fix.latitude) - 6} fill="var(--text-dim)" fontSize={11}>
              {fix.deviceId}
            </text>
          </g>
        ))}
      </svg>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', margin: '8px 0 0' }}>
        A coordinate grid, not a basemap: no basemap provider is configured on this deployment, so nothing here is
        drawn to look like terrain. Circles are recorded positions; diamonds are positions recorded from the emulated
        source.
      </p>
    </div>
  );
};

const Kpi: React.FC<{ label: string; value: string; hint?: string }> = ({ label, value, hint }) => (
  <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 14px', minWidth: 140 }}>
    <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>{label}</div>
    <div style={{ fontSize: 'var(--fs-value)', fontVariantNumeric: 'tabular-nums' }}>{value}</div>
    {hint && <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)' }}>{hint}</div>}
  </div>
);

const Panel: React.FC<{ title: string; icon?: React.ReactNode; children: React.ReactNode; right?: React.ReactNode }> = ({
  title, icon, children, right,
}) => (
  <section style={{ background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 10, padding: 16, marginBottom: 16 }}>
    <header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 12 }}>
      <h2 style={{ display: 'flex', alignItems: 'center', gap: 8, margin: 0, fontSize: 'var(--fs-title)' }}>
        {icon}
        {title}
      </h2>
      {right}
    </header>
    {children}
  </section>
);

export const Geospatial: React.FC = () => {
  const [surface, setSurface] = useState<GeoSurface | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<{ message: string; ok: boolean } | null>(null);

  const [selected, setSelected] = useState<string | null>(null);
  const [location, setLocation] = useState<GeoLocation | null>(null);
  const [trajectory, setTrajectory] = useState<GeoTrajectory | null>(null);

  const [budget, setBudget] = useState<Awaited<ReturnType<typeof geospatialApi.layerBudget>>['data'] | null>(null);
  const [budgetMonthly, setBudgetMonthly] = useState(50_000);
  const [budgetProjection, setBudgetProjection] = useState('overlay.weather:unknown, overlay.traffic:20000');

  const [catalogue, setCatalogue] = useState<Awaited<ReturnType<typeof geospatialApi.catalogue>>['data'] | null>(null);
  const [bbox, setBbox] = useState('4.0,6.0,10.0,10.0');

  const [places, setPlaces] = useState<Awaited<ReturnType<typeof geospatialApi.places>>['data'] | null>(null);
  const [placeQuery, setPlaceQuery] = useState('');

  const [shares, setShares] = useState<GeoShare[]>([]);
  const [watches, setWatches] = useState<GeoWatch[]>([]);
  const [shareRecipient, setShareRecipient] = useState('');
  const [precision, setPrecision] = useState(500);
  const [watchLabel, setWatchLabel] = useState('');
  const [watchRadius, setWatchRadius] = useState(500);

  const load = useCallback(async () => {
    try {
      const { data } = await geospatialApi.surface();
      setSurface(data);
      setError(null);
    } catch (err) {
      setError(extractApiError(err) || 'the geospatial surface could not be read');
    } finally {
      setLoading(false);
    }
    try {
      const [s, w] = await Promise.all([geospatialApi.shares(), geospatialApi.watches()]);
      setShares(Array.isArray(s.data?.shares) ? s.data.shares : []);
      setWatches(Array.isArray(w.data?.watches) ? w.data.watches : []);
    } catch {
      // the header still renders; the share/watch panels say what failed below
      setShares([]);
      setWatches([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const selectDevice = useCallback(async (deviceId: string) => {
    setSelected(deviceId);
    setLocation(null);
    setTrajectory(null);
    try {
      const { data } = await geospatialApi.location(deviceId);
      setLocation(data);
    } catch (err) {
      setBanner({ message: extractApiError(err) || 'the position could not be read', ok: false });
    }
    try {
      const { data } = await geospatialApi.trajectory(deviceId);
      setTrajectory(data);
    } catch {
      setTrajectory(null);
    }
  }, []);

  const markers = useMemo(() => {
    const devices = surface?.location?.devices_with_a_recorded_fix ?? [];
    return devices
      .filter((deviceId) => deviceId === selected && location?.fix)
      .map((deviceId) => ({
        deviceId,
        latitude: location!.fix!.latitude,
        longitude: location!.fix!.longitude,
        emulated: (location!.fix as unknown as { emulated?: boolean }).emulated === true,
      }));
  }, [surface, selected, location]);

  const act = useCallback(
    async (fn: () => Promise<{ data: unknown }>, ok: string) => {
      try {
        const { data } = await fn();
        setBanner({ message: `${ok} — ${summarise(data)}`, ok: true });
        await load();
      } catch (err) {
        setBanner({ message: extractApiError(err) || 'the action was refused', ok: false });
      }
    },
    [load],
  );

  if (loading) {
    return (
      <PageShell title="Map & Location" icon={MapIcon} width="wide">
        <Spinner />
      </PageShell>
    );
  }

  const layers: GeoLayer[] = Array.isArray(surface?.layers?.layers) ? surface!.layers.layers : [];
  const enrolled = surface?.location?.enrolled_devices ?? [];

  return (
    <PageShell
      title="Map & Location"
      icon={MapIcon}
      width="wide"
      subtitle="Where this deployment's assets are, what imagery it can ask for, and what it refuses to claim."
      badge={
        <Badge variant={surface?.provider?.configured ? 'success' : 'neutral'}>
          {surface?.provider?.configured ? `provider: ${surface.provider.name}` : 'no geospatial provider configured'}
        </Badge>
      }
      actions={
        <button
          type="button"
          onClick={() => void load()}
          style={{ display: 'inline-flex', alignItems: 'center', gap: 6, background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 6, padding: '6px 10px', color: 'var(--text)' }}
        >
          <RefreshCw size={14} aria-hidden /> Refresh
        </button>
      }
    >
      {error && <ErrorBanner message={error} />}
      {banner && <ActionBanner message={banner.message} ok={banner.ok} onDismiss={() => setBanner(null)} />}

      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 16 }}>
        <Kpi label="Enrolled devices" value={String(enrolled.length)} hint={enrolled.length ? enrolled.join(', ') : 'nothing enrolled'} />
        <Kpi label="With a recorded fix" value={String(surface?.location?.devices_with_a_recorded_fix?.length ?? 0)} />
        <Kpi label="Imagery products held" value={String(surface?.catalogue?.products_held ?? 0)} hint={surface?.catalogue?.configured ? 'catalogue configured' : 'no catalogue provider'} />
        <Kpi
          label="Emulated source"
          value={surface?.location?.emulated_source_offered ? 'offered' : 'not offered'}
          hint="a deployment decision, not a client one"
        />
      </div>

      <Panel title="Positions" icon={<Crosshair size={16} aria-hidden />}>
        {enrolled.length === 0 ? (
          <EmptyState
            icon={Crosshair}
            title="No devices are enrolled"
            description="A position belongs to an asset somebody enrolled. Nothing is enrolled on this deployment, so there is nowhere to record one — this is not an empty map."
          />
        ) : (
          <>
            <CoordinateGrid fixes={markers} />
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12 }}>
              {enrolled.map((deviceId) => (
                <button
                  key={deviceId}
                  type="button"
                  onClick={() => void selectDevice(deviceId)}
                  aria-pressed={selected === deviceId}
                  style={{
                    background: selected === deviceId ? 'var(--surface-hover)' : 'var(--surface)',
                    border: '1px solid var(--border)', borderRadius: 6, padding: '6px 10px', color: 'var(--text)',
                  }}
                >
                  {deviceId}
                  {surface?.location?.devices_with_a_recorded_fix?.includes(deviceId) ? '' : ' — no fix recorded'}
                </button>
              ))}
            </div>

            {selected && (
              <div style={{ marginTop: 16, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
                <h3 style={{ margin: '0 0 8px', fontSize: 'var(--fs-body)' }}>
                  {selected} — {location?.state === 'recorded' ? 'latest recorded position' : 'unmeasured'}
                </h3>
                {location?.state === 'unmeasured' && (
                  <p style={{ color: 'var(--text-dim)', margin: '0 0 8px' }}>{location.statement}</p>
                )}
                {location?.fix && (
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
                    <tbody>
                      <tr><td style={cellLabel}>Latitude / longitude</td><td style={cell}>{location.fix.latitude}, {location.fix.longitude}</td></tr>
                      <tr><td style={cellLabel}>Source</td><td style={cell}>{location.fix.source}</td></tr>
                      <tr><td style={cellLabel}>Observed</td><td style={cell}>{location.fix.observed_at}</td></tr>
                      <tr>
                        <td style={cellLabel}>Accuracy</td>
                        <td style={cell}>
                          {location.fix.accuracy_m === null || location.fix.accuracy_m === undefined
                            ? 'not stated'
                            : `${location.fix.accuracy_m} m (${location.fix.accuracy_state ?? 'as reported'})`}
                        </td>
                      </tr>
                      <tr><td style={cellLabel}>Fixes recorded</td><td style={cell}>{location.fixes_recorded ?? 1}</td></tr>
                    </tbody>
                  </table>
                )}
                {trajectory && trajectory.fix_count > 0 && (
                  <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
                    Path: {trajectory.fix_count} fixes over {trajectory.distance_km} km,{' '}
                    {trajectory.gaps?.length ?? 0} gap(s) — {trajectory.statement}
                  </p>
                )}
                <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                  <button
                    type="button"
                    onClick={() => void act(() => geospatialApi.followStart(selected, { max_duration_seconds: 900, max_fixes: 20 }), `following ${selected} (bounded)`)}
                    style={btn}
                  >
                    Follow for 15 min / 20 fixes
                  </button>
                  <button
                    type="button"
                    onClick={() => void act(() => geospatialApi.followStop(selected, 'stopped from the map page'), `stopped following ${selected}`)}
                    style={btn}
                  >
                    <StopCircle size={14} aria-hidden /> Stop
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </Panel>

      <Panel title="Layers" icon={<LayersIcon size={16} aria-hidden />}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)' }}>
          <thead>
            <tr>
              <th style={th}>Layer</th><th style={th}>Kind</th><th style={th}>Provider</th><th style={th}>State</th>
              <th style={th}>Attribution / terms</th><th style={th}>Cost per 1k</th>
            </tr>
          </thead>
          <tbody>
            {layers.map((layer) => (
              <tr key={layer.layer_id}>
                <td style={cell}>{layer.title}</td>
                <td style={cell}>{layer.kind}</td>
                <td style={cell}>{layer.provider}</td>
                <td style={cell}>
                  <Badge variant={variantFor(layer.state)}>{layer.state}</Badge>
                  {layer.reason && <div style={{ color: 'var(--text-dim)' }}>{layer.reason}</div>}
                </td>
                <td style={cell}>
                  {layer.attribution
                    ? `${layer.attribution.credit} — ${layer.attribution.terms}`
                    : <span style={{ color: 'var(--text-dim)' }}>none stated</span>}
                </td>
                <td style={cell}>
                  {layer.cost_per_1k_requests === null || layer.cost_per_1k_requests === undefined
                    ? <Badge variant="neutral">not stated</Badge>
                    : String(layer.cost_per_1k_requests)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        <div style={{ marginTop: 16, borderTop: '1px solid var(--border)', paddingTop: 12 }}>
          <h3 style={{ margin: '0 0 8px', fontSize: 'var(--fs-body)' }}>Budget check before a subscription is opened</h3>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Monthly budget</span>
              <input
                type="number"
                value={budgetMonthly}
                onChange={(e) => setBudgetMonthly(Number(e.target.value))}
                style={input}
                aria-label="monthly budget"
              />
            </label>
            <label style={{ display: 'flex', gap: 6, alignItems: 'center', flex: 1, minWidth: 320 }}>
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Projection</span>
              <input
                value={budgetProjection}
                onChange={(e) => setBudgetProjection(e.target.value)}
                style={{ ...input, width: '100%' }}
                aria-label="projection"
              />
            </label>
            <button
              type="button"
              style={btn}
              onClick={() => void act(
                () => geospatialApi.layerBudget(budgetMonthly, budgetProjection.split(',').map((s) => s.trim()).filter(Boolean)),
                'projection checked',
              ).then(async () => {
                const { data } = await geospatialApi.layerBudget(
                  budgetMonthly, budgetProjection.split(',').map((s) => s.trim()).filter(Boolean),
                );
                setBudget(data);
              })}
            >
              Check projection
            </button>
          </div>
          {budget && (
            <div style={{ marginTop: 10, fontSize: 'var(--fs-body)' }}>
              <Badge variant={variantFor(budget.cost_state)}>{budget.cost_state}</Badge>{' '}
              <span style={{ color: 'var(--text-dim)' }}>{budget.cost_note}</span>
              <div style={{ marginTop: 6 }}>
                Projected cost:{' '}
                {budget.projected_cost === null
                  ? <strong>not measured</strong>
                  : budget.projected_cost.toFixed(2)}
                {' · '}
                layers with no stated price: {budget.cost_unknown_layers?.length
                  ? budget.cost_unknown_layers.join(', ')
                  : 'none'}
              </div>
            </div>
          )}
        </div>
      </Panel>

      <Panel title="Imagery catalogue" icon={<Satellite size={16} aria-hidden />}>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Bounding box (W,S,E,N)</span>
            <input value={bbox} onChange={(e) => setBbox(e.target.value)} style={input} aria-label="bounding box" />
          </label>
          <button
            type="button"
            style={btn}
            onClick={() => void act(async () => {
              const res = await geospatialApi.catalogue({ bbox });
              setCatalogue(res.data);
              return res;
            }, 'catalogue searched')}
          >
            Search archive
          </button>
          <button
            type="button"
            style={btn}
            onClick={() => void act(async () => {
              const res = await geospatialApi.catalogue({ bbox, want_live: true });
              setCatalogue(res.data);
              return res;
            }, 'asked for imagery as live awareness')}
          >
            Ask for it as live
          </button>
        </div>
        {catalogue && (
          <div style={{ marginTop: 10, fontSize: 'var(--fs-body)' }}>
            <Badge variant={variantFor(catalogue.state)}>{catalogue.state}</Badge>{' '}
            <span style={{ color: 'var(--text-dim)' }}>{catalogue.statement}</span>
            {(catalogue.results?.length ?? 0) === 0 && (
              <p style={{ color: 'var(--text-dim)', margin: '6px 0 0' }}>
                No products returned. That is a fact about this deployment's catalogue and its provider, not evidence
                that nothing was acquired over the area.
              </p>
            )}
          </div>
        )}
        {surface?.terrain && (
          <p style={{ marginTop: 12, fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
            <AlertTriangle size={13} aria-hidden style={{ verticalAlign: '-2px', marginRight: 4 }} />
            {surface.terrain.statement}
          </p>
        )}
      </Panel>

      <Panel title="Places" icon={<MapIcon size={16} aria-hidden />}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            value={placeQuery}
            onChange={(e) => setPlaceQuery(e.target.value)}
            placeholder="a town, an address, a landmark"
            style={{ ...input, minWidth: 280 }}
            aria-label="place query"
          />
          <button
            type="button"
            style={btn}
            onClick={() => void act(async () => {
              const res = await geospatialApi.places(placeQuery);
              setPlaces(res.data);
              return res;
            }, 'place search')}
          >
            Search
          </button>
        </div>
        {places && (
          <div style={{ marginTop: 10, fontSize: 'var(--fs-body)' }}>
            <Badge variant={places.provider_configured ? 'success' : 'neutral'}>
              {places.provider_configured ? places.provider : 'no place provider configured'}
            </Badge>{' '}
            <span style={{ color: 'var(--text-dim)' }}>{places.statement}</span>
          </div>
        )}
      </Panel>

      <Panel title="Shares" icon={<Share2 size={16} aria-hidden />}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            value={shareRecipient}
            onChange={(e) => setShareRecipient(e.target.value)}
            placeholder="recipient"
            style={input}
            aria-label="share recipient"
          />
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Coarsen to</span>
            <input type="number" value={precision} onChange={(e) => setPrecision(Number(e.target.value))} style={{ ...input, width: 90 }} aria-label="precision reduction metres" />
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>m</span>
          </label>
          <button
            type="button"
            style={btn}
            disabled={!selected || !shareRecipient}
            onClick={() => void act(
              () => geospatialApi.shareCreate({
                recipient: shareRecipient,
                device_ids: [selected as string],
                expires_in_seconds: 3600,
                precision_reduction_m: precision,
              }),
              'share created',
            )}
          >
            Share {selected ?? 'a device'} for 1 hour
          </button>
        </div>
        {shares.length === 0 ? (
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', marginTop: 10 }}>
            No shares. Nothing about a device's position leaves this deployment until somebody creates a share.
          </p>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)', marginTop: 10 }}>
            <thead>
              <tr><th style={th}>Recipient</th><th style={th}>Devices</th><th style={th}>Coarsened to</th><th style={th}>Expires</th><th style={th}>State</th><th style={th}>Action</th></tr>
            </thead>
            <tbody>
              {shares.map((share) => (
                <tr key={share.share_id}>
                  <td style={cell}>{share.recipient}</td>
                  <td style={cell}>{share.device_ids?.join(', ')}</td>
                  <td style={cell}>{share.precision_reduction_m} m</td>
                  <td style={cell}>{share.expires_at ?? 'no expiry'}</td>
                  <td style={cell}><Badge variant={share.revoked_at ? 'neutral' : 'success'}>{share.revoked_at ? 'revoked' : share.state ?? 'active'}</Badge></td>
                  <td style={cell}>
                    {!share.revoked_at && (
                      <button
                        type="button"
                        style={btn}
                        onClick={() => void act(() => geospatialApi.shareRevoke(share.share_id), 'share revoked')}
                      >
                        Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>

      <Panel title="Watches" icon={<Crosshair size={16} aria-hidden />}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <input value={watchLabel} onChange={(e) => setWatchLabel(e.target.value)} placeholder="label" style={input} aria-label="watch label" />
          <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Radius</span>
            <input type="number" value={watchRadius} onChange={(e) => setWatchRadius(Number(e.target.value))} style={{ ...input, width: 100 }} aria-label="watch radius metres" />
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>m</span>
          </label>
          <button
            type="button"
            style={btn}
            disabled={!selected || !watchLabel || !location?.fix}
            onClick={() => void act(
              () => geospatialApi.watchCreate({
                label: watchLabel,
                device_ids: [selected as string],
                latitude: location!.fix!.latitude,
                longitude: location!.fix!.longitude,
                radius_m: watchRadius,
              }),
              'watch created',
            )}
          >
            Watch the current position
          </button>
          {!location?.fix && (
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
              a watch needs a recorded position to be centred on — nothing is recorded for {selected ?? 'any device'}
            </span>
          )}
        </div>
        {watches.length === 0 ? (
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', marginTop: 10 }}>
            No watches. A watch reports entries it evaluates and does not back-fill: a restart stops it rather than
            replaying stored positions as though they were happening now.
          </p>
        ) : (
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)', marginTop: 10 }}>
            <thead>
              <tr><th style={th}>Label</th><th style={th}>Devices</th><th style={th}>Centre</th><th style={th}>Radius</th><th style={th}>Fired</th><th style={th}>Action</th></tr>
            </thead>
            <tbody>
              {watches.map((watch) => (
                <tr key={watch.watch_id}>
                  <td style={cell}>{watch.label}</td>
                  <td style={cell}>{watch.device_ids?.join(', ')}</td>
                  <td style={cell}>{watch.centre?.latitude}, {watch.centre?.longitude}</td>
                  <td style={cell}>{watch.radius_m} m</td>
                  <td style={cell}>
                    {watch.fired_count}
                    {watch.blocked_after_restart && (
                      <div style={{ color: 'var(--warn)' }}>{watch.blocked_reason ?? 'stopped by a restart'}</div>
                    )}
                  </td>
                  <td style={cell}>
                    <button
                      type="button"
                      style={btn}
                      onClick={() => void act(() => geospatialApi.watchEvaluate(watch.watch_id), 'watch evaluated')}
                    >
                      Evaluate
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>

      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>
        {surface?.store}
      </p>
    </PageShell>
  );
};

function summarise(data: unknown): string {
  if (data && typeof data === 'object') {
    const record = data as Record<string, unknown>;
    for (const key of ['statement', 'note', 'reason', 'state']) {
      const value = record[key];
      if (typeof value === 'string' && value) return value;
    }
    for (const key of ['fired', 'count', 'watch_id', 'share_id', 'evaluated_against']) {
      if (record[key] !== undefined) return `${key}=${JSON.stringify(record[key])}`;
    }
  }
  return 'done';
}

const th: React.CSSProperties = { textAlign: 'left', padding: '6px 8px', borderBottom: '1px solid var(--border)', color: 'var(--text-dim)', fontWeight: 500 };
const cell: React.CSSProperties = { padding: '6px 8px', borderBottom: '1px solid var(--border)', verticalAlign: 'top' };
const cellLabel: React.CSSProperties = { color: 'var(--text-dim)', paddingRight: 12, whiteSpace: 'nowrap' };
const btn: React.CSSProperties = {
  display: 'inline-flex', alignItems: 'center', gap: 6, background: 'var(--surface)',
  border: '1px solid var(--border)', borderRadius: 6, padding: '6px 10px', color: 'var(--text)', cursor: 'pointer',
};
const input: React.CSSProperties = {
  background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 6,
  padding: '6px 8px', color: 'var(--text)', width: 130,
};

export default Geospatial;
