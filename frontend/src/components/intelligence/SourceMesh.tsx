/**
 * SourceMesh.tsx — the Command Center's opening diagram.
 *
 * Nine authoritative slices, drawn as records rather than a row of badges. Click any source and its
 * record opens in place: the endpoint, when it was read, what came back, and — when nothing did —
 * the reason. Nothing on this board is inferred; the console's own poll results are the only input.
 */
import React, { useCallback, useMemo, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { useConsole } from '../../pages/intelligence/console';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import { drillFromConsole, sceneFromConsole, type ConsoleActions } from '../../hub/spatial/consoleScene';
import type { DrillNode } from '../../hub/spatial/drill';

export const SourceMesh: React.FC<{ height?: number }> = ({ height = 360 }) => {
  const { commandCenter, now } = useConsole();
  const [recordKey, setRecordKey] = useState<string | null>(null);
  const sources = commandCenter.sources;

  const scene = useMemo(() => sceneFromConsole(sources, now), [sources, now]);
  const actions: ConsoleActions = useMemo(() => ({ refresh: () => commandCenter.refresh() }), [commandCenter]);
  const tree = useMemo(() => drillFromConsole(sources, now, actions), [sources, now, actions]);

  const resolved = useMemo(() => {
    if (!recordKey) return undefined;
    const walk = (node: DrillNode, key: string): DrillNode[] | null => {
      if (node.id === key) return [node];
      for (const child of node.children ?? []) {
        const found = walk(child, key);
        if (found) return [node, ...found];
      }
      return null;
    };
    return walk(tree, recordKey) ?? undefined;
  }, [tree, recordKey]);

  const onPathChange = useCallback((path: readonly DrillNode[]) => {
    setRecordKey(path[path.length - 1]?.id ?? null);
  }, []);

  const ready = Object.values(sources).filter((slice) => slice.status === 'ready').length;
  const degraded = Object.values(sources).filter((slice) => slice.status === 'degraded').length;
  const freshest = Math.max(0, ...Object.values(sources).map((slice) => slice.updatedAt ?? 0));

  return (
    <div data-testid="source-mesh" style={{ display: 'grid', gap: 8 }}>
      {/* Full width: nine named sources need the room, and the record sits under the diagram rather
          than beside it so a plate is never squeezed out by the panel next door. */}
      <SpatialScene
        nodes={scene.nodes}
        edges={scene.edges}
        height={height}
        describe={`Source mesh: ${scene.nodes.length} sources polled, ${ready} ready, ${degraded} degraded. Size is the payload each returned; no relation is drawn between sources.`}
        emptyLabel="The console has not polled a source yet."
        onSelect={(id) => setRecordKey(id)}
      />
      <DrilldownInspector root={tree} initialPath={resolved} focusPath={resolved} height={280} onPathChange={onPathChange} />
      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
        <span>{scene.nodes.length} sources</span>
        <span>{ready} ready</span>
        <span>{degraded} degraded</span>
        <span>{freshest ? `read ${new Date(freshest).toLocaleTimeString('en-GB', { hour12: false })}` : 'never read'}</span>
        <span>no relation is drawn between sources — the console records no delegation between them</span>
        <button
          type="button"
          onClick={() => commandCenter.refresh()}
          style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 5, border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', background: 'transparent', color: 'var(--text-strong)', fontSize: 'var(--fs-body)', padding: '4px 10px', cursor: 'pointer' }}
        >
          <RefreshCw size={12} aria-hidden /> Re-read all
        </button>
      </div>
    </div>
  );
};

export default SourceMesh;
