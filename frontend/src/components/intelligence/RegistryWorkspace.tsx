/**
 * RegistryWorkspace.tsx — the capability registry as an operational surface.
 *
 * Three panes on one screen, and none of them is prose:
 *   · a 3D scene of the departments, where height is the share of each department's actions that
 *     are actually implemented and radius is the number of agents + actions it holds;
 *   · a record inspector that descends registry → department → agent → capability → verdict;
 *   · a live stat strip whose every figure is a count the registry returned or an em dash.
 *
 * The scene and the inspector are two projections of one payload, so they cannot disagree.
 * Selecting a node opens that record, and opening a record selects its node — either direction,
 * which is what makes the picture part of the work rather than a decoration beside it.
 *
 * Read-only by construction: the only affordance is inspection. The AI Hub executes through the
 * tool bus and its approvals; a registry browser is not an execution surface, and it must not
 * grow one.
 */
import React, { useCallback, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { Boxes, GitBranch, Layers, Network } from 'lucide-react';
import { aiCoreApi } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  buildScene,
  drillFromRegistry,
  type DepartmentsPayload,
  type MatrixPayload,
} from '../../hub/spatial/registryScene';
import { pathKey, resolvePath, type DrillNode } from '../../hub/spatial/drill';

const stat = (value: string | number | null) => (value === null ? '—' : String(value));

export const RegistryWorkspace: React.FC = () => {
  const [expanded, setExpanded] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  // The drill position is stored as a KEY, not as node objects: when the matrix arrives the tree is
  // rebuilt, and a stored node would keep the pre-matrix shape (an agent with no capabilities).
  const [recordKey, setRecordKey] = useState<string | null>(null);
  // The record path lives in the URL. A drill-down whose result cannot be linked is a drill-down
  // the reader has to repeat, and this one goes five levels deep.
  const [search, setSearch] = useSearchParams();
  const linked = search.get('record');

  const departments = useQuery<DepartmentsPayload>({
    queryKey: ['ai-core', 'departments'],
    queryFn: async () => (await aiCoreApi.departments()).data,
    staleTime: 60_000,
  });

  const matrix = useQuery<MatrixPayload>({
    queryKey: ['ai-core', 'capability-matrix'],
    queryFn: async () => (await aiCoreApi.capabilityMatrix()).data,
    staleTime: 60_000,
  });

  const payload = departments.data;
  const matrixData = matrix.data;

  const scene = useMemo(() => buildScene(payload, matrixData, expanded), [payload, matrixData, expanded]);
  const tree = useMemo(() => (payload ? drillFromRegistry(payload, matrixData) : null), [payload, matrixData]);

  /**
   * Node → path. A department node opens that department's record; an agent node opens the agent.
   * The lookup is on the tree the inspector will render, so what the reader clicks and what opens
   * are guaranteed to be the same record.
   */
  const pathForNode = useCallback(
    (id: string | null): readonly DrillNode[] | null => {
      if (!id || !tree) return null;
      const [kind, deptKey, agent] = id.split(':');
      const department = tree.children?.find((d) => d.id === `dept:${deptKey}`);
      if (!department) return null;
      if (kind === 'agent' && agent) {
        const agentNode = department.children?.find((c) => c.id === `agent:${deptKey}:${agent}`);
        return agentNode ? [tree, department, agentNode] : [tree, department];
      }
      return [tree, department];
    },
    [tree],
  );

  // Open on the record named by the URL, if one was linked.
  const seeded = useMemo(() => {
    if (!tree || !linked) return null;
    return resolvePath(tree, linked);
  }, [tree, linked]);

  const onSelect = useCallback(
    (id: string | null) => {
      setSelectedId(id);
      const next = pathForNode(id);
      if (next) setRecordKey(pathKey(next));
      else if (id === null && tree) setRecordKey(pathKey([tree]));
    },
    [pathForNode, tree],
  );

  const onPathChange = useCallback((next: readonly DrillNode[]) => {
    const key = pathKey(next);
    setRecordKey(key);
    // Keep the scene in step with the inspector: the deepest record that names a node wins.
    const deepest = [...next].reverse().find((n) => n.id.startsWith('dept:') || n.id.startsWith('agent:'));
    setSelectedId(deepest?.id ?? null);
    // Mirror the path into the URL without stacking history entries per level.
    if (search.get('record') !== key) {
      const params = new URLSearchParams(search);
      if (key === 'registry') params.delete('record');
      else params.set('record', key);
      setSearch(params, { replace: true });
    }
  }, [search, setSearch]);

  // Resolve the stored key against the CURRENT tree, so a rebuilt tree is never bypassed.
  const resolvedPath = useMemo(() => {
    if (!tree) return undefined;
    const key = recordKey ?? linked;
    if (!key) return undefined;
    return resolvePath(tree, key) ?? undefined;
  }, [tree, recordKey, linked]);

  if (departments.isLoading) {
    return <div style={stateBox}>Reading the capability registry…</div>;
  }

  if (departments.isError || !payload) {
    return (
      <div style={{ ...stateBox, borderColor: 'var(--loss)' }}>
        The department directory did not answer. Nothing is shown rather than showing an empty registry —
        an empty registry and an unreachable one mean different things.
      </div>
    );
  }

  const rows = matrixData?.rows?.length ?? null;
  const implemented = payload.actions_implemented ?? null;
  const declared = payload.actions_declared ?? null;

  return (
    <div style={{ display: 'grid', gap: 8 }}>
      {/* ── stat strip ───────────────────────────────────────────────────────── */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 6 }}>
        <Stat icon={<Layers size={12} aria-hidden />} label="departments" value={stat(payload.departments.length)} />
        <Stat icon={<Boxes size={12} aria-hidden />} label="actions declared" value={stat(declared)} />
        <Stat icon={<GitBranch size={12} aria-hidden />} label="actions wired" value={stat(implemented)} tone={implemented === 0 ? 'warn' : 'ok'} />
        <Stat icon={<Network size={12} aria-hidden />} label="matrix rows" value={stat(rows)} tone={rows === null ? 'warn' : undefined} />
        <Stat label="policy" value={payload.permissions_version || '—'} mono />
      </div>

      {/* ── toolbar ─────────────────────────────────────────────────────────── */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          aria-pressed={expanded}
          style={{
            display: 'inline-flex', alignItems: 'center', gap: 6, minHeight: 26, padding: '3px 10px',
            background: expanded ? 'var(--accent-soft)' : 'var(--raised)',
            border: `1px solid ${expanded ? 'var(--accent)' : 'var(--border)'}`,
            borderRadius: 4, color: expanded ? 'var(--accent)' : 'var(--text-dim)',
            fontSize: 'var(--fs-micro)', cursor: 'pointer',
          }}
        >
          <Network size={11} aria-hidden />
          {expanded ? 'departments + agents' : 'departments only'}
        </button>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
          height = share of actions wired · size = agents + actions · dashed ring = declared, unverified
        </span>
      </div>

      {/* ── scene + inspector ───────────────────────────────────────────────── */}
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(300px, 1.05fr) minmax(340px, 1fr)', gap: 8 }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          selectedId={selectedId}
          onSelect={onSelect}
          height={430}
          describe={`Spatial map of ${scene.nodes.length} registry records. Height encodes the share of each department's actions that are implemented; radius encodes agents plus actions.`}
          emptyLabel="The registry returned no departments to draw."
        />
        {tree ? (
          <DrilldownInspector root={tree} initialPath={resolvedPath ?? seeded ?? undefined} onPathChange={onPathChange} height={430} />
        ) : (
          <div style={stateBox}>No records.</div>
        )}
      </div>

      {matrixData && !matrixData.measured && (
        <div style={{ ...stateBox, borderColor: 'var(--warn)', color: 'var(--warn)' }}>
          The agent × capability matrix did not answer, so agent and capability levels are absent.
          The department records above are still the registry&apos;s own.
        </div>
      )}
    </div>
  );
};

const Stat: React.FC<{ icon?: React.ReactNode; label: string; value: string; mono?: boolean; tone?: 'ok' | 'warn' }> = ({
  icon, label, value, mono, tone,
}) => (
  <div style={{ border: '1px solid var(--border)', borderRadius: 4, background: 'var(--surface)', padding: '5px 8px', minWidth: 0 }}>
    <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700 }}>
      {icon}{label}
    </div>
    <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: tone === 'warn' ? 'var(--warn)' : tone === 'ok' ? 'var(--ok)' : 'var(--text-strong)', fontFamily: mono ? 'ui-monospace, monospace' : undefined, fontVariantNumeric: 'tabular-nums', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={value}>
      {value}
    </div>
  </div>
);

const stateBox: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 4,
  padding: '10px 12px',
  fontSize: 'var(--fs-label)',
  color: 'var(--text-dim)',
  background: 'var(--surface)',
};

export default RegistryWorkspace;
