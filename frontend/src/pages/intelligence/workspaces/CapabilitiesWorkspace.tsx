/**
 * Capabilities — what this AI is allowed to do, as the SERVER decides it.
 *
 * Blueprint rule: never imply a capability from an import; label measured,
 * staged, planned or unavailable. The registry totals, the per-area catalogue
 * and the readiness probe all come from the server's own capability plane, and
 * this page prints them with the disagreement list intact — a capability whose
 * declaration and implementation disagree is exactly the thing an operator
 * needs to see, not something to smooth over.
 *
 * Quorum is shown the way the server states it: which capability kinds need a
 * superadmin. The page never enables anything; every consequential action still
 * runs through /ai-operations and the approval matrix.
 */
import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, LockKeyhole } from 'lucide-react';
import { aiCoreApi } from '../../../hooks/useApi';
import { EmptyState } from '../../../components/EmptyState';
import { PanelSkeleton } from '../../../components/ui/Skeleton';
import { Metric, StatusBadge, countOf, label, panel, text, tone } from '../console';

type Registry = {
  total?: number; live?: number; staged?: number; planned?: number; verified?: number; checked?: number;
  discrepancies?: Array<{ id?: string; capability?: string; detail?: string; section?: string }> | string[];
  sections?: string[]; readiness_measured?: number; readiness_unknown_reachability?: number;
};
type AppCapability = {
  method?: string; path?: string; mode?: string; area?: string; summary?: string;
  auth?: string; tool?: string; invokable?: boolean;
};
type AppCatalog = {
  visible?: number; invokable?: number; reads?: number; writes?: number; tools_registered?: number;
  /** area NAMES (the server's own list), not a name→count map */
  areas?: string[];
  version?: string;
  capabilities?: AppCapability[];
};
type ReadinessEntry = { declared_state?: string; implementation?: string; production_reachability?: string };
type Readiness = {
  total?: number; production_reachability_measured?: number; production_reachability_unknown?: number;
  /** EMPTY OBJECT when every vector is valid, not a number — see `text()` in console.tsx */
  invalid_vectors?: unknown;
  /** capability id → its three verdicts */
  capabilities?: Record<string, ReadinessEntry>;
};
type CapabilityMap = {
  role?: string; is_superadmin?: boolean; tiers?: Record<string, unknown>; quorum_needs_superadmin_kinds?: string[];
  capabilities?: Record<string, unknown> | Array<Record<string, unknown>>;
};

/**
 * Areas with their capability counts.
 *
 * The server hands back `areas` as a list of NAMES and the counts live on the
 * capability rows themselves, so the count is derived by grouping — a
 * count-from-names shortcut would print "0" beside all 134 areas, which is a
 * worse lie than printing nothing.
 */
const areaRows = (catalog: AppCatalog | undefined): Array<[string, number]> => {
  const rows = new Map<string, number>();
  for (const area of catalog?.areas ?? []) rows.set(area, 0);
  for (const capability of catalog?.capabilities ?? []) {
    const area = capability.area ?? 'unnamed';
    rows.set(area, (rows.get(area) ?? 0) + 1);
  }
  return [...rows.entries()].sort((a, b) => b[1] - a[1]);
};

const CapabilitiesWorkspace: React.FC = () => {
  const registry = useQuery<Registry>({ queryKey: ['ai-core', 'capability-registry'], queryFn: async () => (await aiCoreApi.capabilityRegistry()).data, retry: 1 });
  const app = useQuery<AppCatalog>({ queryKey: ['ai-core', 'capability-app'], queryFn: async () => (await aiCoreApi.capabilityApp()).data, retry: 1, staleTime: 300_000 });
  const readiness = useQuery<Readiness>({ queryKey: ['ai-core', 'capability-readiness'], queryFn: async () => (await aiCoreApi.capabilityReadiness()).data, retry: 1, staleTime: 300_000 });
  const mine = useQuery<CapabilityMap>({ queryKey: ['ai-core', 'capabilities'], queryFn: async () => (await aiCoreApi.capabilities()).data, retry: 1, staleTime: 300_000 });

  const reg = registry.data;
  const discrepancies = Array.isArray(reg?.discrepancies) ? reg.discrepancies : [];
  const areas = areaRows(app.data);
  const quorum = mine.data?.quorum_needs_superadmin_kinds ?? [];
  const unknownReach = readiness.data?.production_reachability_unknown ?? reg?.readiness_unknown_reachability ?? null;
  const measuredReach = readiness.data?.production_reachability_measured ?? reg?.readiness_measured ?? null;
  const invalidVectors = countOf(readiness.data?.invalid_vectors);
  const readinessEntries = Object.entries(readiness.data?.capabilities ?? {});
  const reachableNames = readinessEntries.filter(([, entry]) => entry?.production_reachability === 'pass').map(([id]) => id);
  const withSummary = (app.data?.capabilities ?? []).filter((capability) => (capability.summary ?? '').trim() !== '').length;
  const invokable = (app.data?.capabilities ?? []).filter((capability) => capability.invokable === true);

  return <div style={{ display: 'grid', gap: 12 }}>
    <section style={{ ...panel, padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div style={label}>Capability plane</div>
          <h2 style={{ margin: '5px 0 0', color: 'var(--text)', fontSize: 'var(--fs-head)' }}>What this AI may do — as the server states it</h2>
        </div>
        <StatusBadge status={registry.isError ? 'red' : reg ? (discrepancies.length ? 'amber' : 'green') : 'blue'}>
          {registry.isError ? 'REGISTRY UNAVAILABLE' : reg ? (discrepancies.length ? `${discrepancies.length} DISCREPANCIES` : 'DECLARATION MATCHES IMPLEMENTATION') : 'LOADING'}
        </StatusBadge>
      </div>
      <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', lineHeight: 1.6, maxWidth: 780, marginBottom: 0 }}>
        Every figure on this page is the server’s answer, not a client-side list: a capability that is declared but not
        implemented, or implemented but not declared, appears in the discrepancy list below. Readiness is deliberately split —
        “reachable in production” is a stronger claim than “registered”, and the server keeps the two apart.
      </p>
    </section>

    <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
      <Metric name="Capabilities registered" value={reg ? String(reg.total ?? 'unmeasured') : 'Unavailable'} sub="capability registry total" status={reg ? 'green' : 'muted'} />
      <Metric name="Live / staged / planned" value={reg ? `${reg.live ?? 0} / ${reg.staged ?? 0} / ${reg.planned ?? 0}` : 'Unavailable'} sub="status as declared" status={reg ? 'blue' : 'muted'} />
      <Metric name="Verified" value={reg ? `${reg.verified ?? 0} of ${reg.checked ?? 0} checked` : 'Unavailable'} sub="verification sweep" status={reg && (reg.verified ?? 0) === (reg.checked ?? 0) ? 'green' : 'amber'} />
      <Metric name="Reachability measured" value={measuredReach != null ? String(measuredReach) : 'Unavailable'} sub={unknownReach != null ? `${unknownReach} unknown in production` : 'no readiness probe'} status={unknownReach ? 'amber' : measuredReach ? 'green' : 'muted'} />
      <Metric name="Routed capabilities" value={app.data ? String(app.data.visible ?? 'unmeasured') : 'Unavailable'} sub={app.data ? `${app.data.reads ?? 0} read · ${app.data.writes ?? 0} write · ${areas.length} areas` : 'app catalogue'} status={app.data ? 'blue' : 'muted'} />
    </div>

    <section style={{ ...panel, padding: 16 }}>
      <div style={label}>Discrepancies — declaration against implementation</div>
      {registry.isError
        ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The registry did not answer; nothing here can be asserted about what is implemented.</p>
        : !reg ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>
        : discrepancies.length
          ? <div style={{ marginTop: 10, display: 'grid', gap: 8 }}>
            {discrepancies.slice(0, 12).map((entry, index) => {
              const record = typeof entry === 'string' ? { id: entry } : entry;
              return <div key={record.id ?? record.capability ?? index} style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 7, color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}><AlertTriangle size={13} /> <strong>{record.id ?? record.capability ?? 'unnamed'}</strong></div>
                {record.detail && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)', marginTop: 4 }}>{record.detail}</div>}
                {record.section && <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 2 }}>section {record.section}</div>}
              </div>;
            })}
          </div>
          : <p style={{ display: 'flex', alignItems: 'center', gap: 7, color: 'var(--ok)', fontSize: 'var(--fs-label)', marginBottom: 0 }}><CheckCircle2 size={14} /> No discrepancies: every declared capability is registered, and nothing registered is undeclared.</p>}
      {reg && invalidVectors ? <p style={{ color: 'var(--failed)', fontSize: 'var(--fs-micro)', marginTop: 8, marginBottom: 0 }}>{text(invalidVectors)} capability vector(s) failed validation.</p> : null}
    </section>

    <section style={{ ...panel, padding: 16 }}>
      <div style={label}>Readiness — registered is not the same claim as reachable</div>
      {!readiness.data && !readiness.isError
        ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>
        : readiness.isError
          ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The readiness probe did not answer, so nothing is claimed about production reachability.</p>
          : <>
            <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.6, maxWidth: 780 }}>
              {text(readiness.data?.total, 'an unstated number of')} capabilities were probed. {measuredReach ?? 0} are proven reachable in production and{' '}
              {unknownReach ?? 0} are UNKNOWN — declared, implemented, and never exercised on a live path. The names below are the only
              capabilities this deployment can currently prove; everything past them is a claim, not a measurement.
            </p>
            {reachableNames.length
              ? <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 4 }}>{reachableNames.map((name) => <StatusBadge key={name} status="green">{name}</StatusBadge>)}</div>
              : <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>No capability has a proven production path yet.</p>}
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 12 }}>
              <Metric name="Vectors in the probe" value={String(readinessEntries.length)} sub="capability id → three verdicts" status="blue" />
              <Metric name="Invalid vectors" value={text(invalidVectors, 'none reported')} sub="failed declaration validation" status={invalidVectors ? 'red' : 'green'} />
              <Metric name="With a written summary" value={app.data ? `${withSummary} of ${(app.data.capabilities ?? []).length}` : 'Unavailable'} sub="self-documenting rows" status={app.data ? 'blue' : 'muted'} />
              <Metric name="Invokable by this caller" value={app.data ? String(app.data.invokable ?? 0) : 'Unavailable'} sub={invokable.length ? `${invokable.length} rows marked invokable` : 'the catalogue is read-only for every role'} status={app.data && (app.data.invokable ?? 0) > 0 ? 'amber' : 'green'} />
            </div>
          </>}
    </section>

    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 12 }}>
      <section style={{ ...panel, padding: 16 }}>
        <div style={label}>Application catalogue (this caller)</div>
        {!app.data && !app.isError ? <div style={{ marginTop: 10 }}><PanelSkeleton rows={4} /></div>
          : app.isError ? <p role="alert" style={{ color: 'var(--degraded)', fontSize: 'var(--fs-label)' }}>The application catalogue did not answer.</p>
          : <>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 10 }}>
              <Metric name="Visible" value={String(app.data?.visible ?? 'unmeasured')} sub="capabilities this role can see" />
              <Metric name="Invokable" value={String(app.data?.invokable ?? 'unmeasured')} sub="and may actually run" />
              <Metric name="Reads / writes" value={`${app.data?.reads ?? '—'} / ${app.data?.writes ?? '—'}`} sub="tier split" />
            </div>
            {areas.length > 0 && <>
              <div style={{ marginTop: 12, display: 'grid', gap: 6 }}>
                {areas.slice(0, 10).map(([area, count]) => <div key={area} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 'var(--fs-label)', padding: '6px 0', borderBottom: '1px solid var(--border)' }}>
                  <span style={{ color: 'var(--text-muted)' }}>{area}</span><strong style={{ color: 'var(--text)' }}>{count}</strong>
                </div>)}
              </div>
              {areas.length > 10 && <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 8, marginBottom: 0 }}>
                + {areas.length - 10} further areas, {areas.slice(10).reduce((sum, [, count]) => sum + count, 0)} capabilities (the rest are not listed here, not absent).
              </p>}
            </>}
            {app.data?.version && <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', marginTop: 8, marginBottom: 0 }}>catalogue version {app.data.version}{typeof app.data.tools_registered === 'number' ? ` · ${app.data.tools_registered} tools registered` : ''}</p>}
          </>}
      </section>

      <section style={{ ...panel, padding: 16 }}>
        <div style={label}>Quorum and boundaries</div>
        <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', lineHeight: 1.6 }}>
          Role <strong style={{ color: 'var(--text)' }}>{mine.data?.role ?? 'unmeasured'}</strong>
          {typeof mine.data?.is_superadmin === 'boolean' ? ` · superadmin ${mine.data.is_superadmin ? 'yes' : 'no'}` : ''}.
          Human review is required for promotion, live enablement, repair, rollback and settlement exceptions.
        </p>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7, color: 'var(--text)', fontSize: 'var(--fs-label)', fontWeight: 800, marginTop: 6 }}><LockKeyhole size={13} /> Needs a superadmin as one of its approvers</div>
        {quorum.length
          ? <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>{quorum.map((kind) => <StatusBadge key={kind} status="amber">{kind}</StatusBadge>)}</div>
          : <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-micro)' }}>No capability kinds currently require superadmin approval on this deployment.</p>}
        {mine.data?.tiers && <div style={{ marginTop: 12 }}>
          <div style={{ ...label, marginBottom: 6 }}>Tiers</div>
          {Object.entries(mine.data.tiers).slice(0, 8).map(([tier, value]) => <div key={tier} style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontSize: 'var(--fs-label)', padding: '5px 0', borderBottom: '1px solid var(--border)' }}>
            <span style={{ color: 'var(--text-muted)' }}>{tier}</span>
            <strong style={{ color: 'var(--text)' }}>{typeof value === 'number' ? value : Array.isArray(value) ? `${value.length} listed` : typeof value === 'object' && value ? `${Object.keys(value).length} entries` : text(value)}</strong>
          </div>)}
        </div>}
        {!mine.data && !mine.isError && <div style={{ marginTop: 10 }}><PanelSkeleton rows={3} /></div>}
        {mine.isError && <EmptyState icon="·" title="Capability map unavailable" description="The per-role capability map did not answer, so no tier or quorum claim is made here." links={[]} />}
      </section>
    </div>

    <p style={{ color: tone('muted').color as string, fontSize: 'var(--fs-micro)', margin: 0 }}>
      Registry sections present: {(reg?.sections ?? []).join(', ') || 'unreported'}. A capability listed as staged or planned is
      not available to this deployment — the label is the status, and the status is the server’s.
    </p>
  </div>;
};

export default CapabilitiesWorkspace;
