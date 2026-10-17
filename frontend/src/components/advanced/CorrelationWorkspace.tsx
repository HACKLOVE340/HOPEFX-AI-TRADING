/**
 * CorrelationWorkspace.tsx — the board `/correlation` opens on.
 *
 * The page's honest state is an empty matrix: the endpoint names the five symbols it was asked
 * about, the one it found history for, and the remedies. The board draws that request and universe
 * as records, plus the COT report from its own endpoint — which today is marked unavailable and
 * sends zeros. Those zeros are shown as placeholders, never as positions.
 *
 * Read-only: the only controls re-read or re-window the same page.
 */
import React, { useMemo, useState } from 'react';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  describeCorrelation,
  drillFromCorrelation,
  sceneFromCorrelation,
  type CorrelationInput,
} from '../../hub/spatial/correlationScene';

export const CorrelationWorkspace: React.FC<{ input: CorrelationInput; height?: number }> = ({
  input,
  height = 340,
}) => {
  const [recordKey, setRecordKey] = useState<string | null>(null);
  const scene = useMemo(() => sceneFromCorrelation(input), [input]);
  const tree = useMemo(() => drillFromCorrelation(input), [input]);
  const resolved = useMemo(() => {
    if (!recordKey) return undefined;
    const walk = (node: typeof tree, key: string): typeof tree[] | null => {
      if (node.id === key) return [node];
      for (const child of node.children ?? []) {
        const found = walk(child, key);
        if (found) return [node, ...found];
      }
      return null;
    };
    return walk(tree, recordKey) ?? undefined;
  }, [tree, recordKey]);

  return (
    <section
      aria-label="Correlation — spatial record view"
      data-testid="correlation-workspace"
      style={{
        border: '1px solid var(--border-strong)', borderRadius: 12, background: 'var(--raised)',
        marginBottom: 20, overflow: 'hidden',
      }}
    >
      <header
        style={{
          display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap',
          padding: '8px 12px', borderBottom: '1px solid var(--hairline)',
        }}
      >
        <strong style={{ fontSize: 'var(--fs-label)', color: 'var(--text)' }}>Correlation board</strong>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)' }}>
          request · universe · COT · insights
        </span>
        <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-micro)', color: 'var(--text-dim)' }}>
          window {input.window}d · {input.symbols.length} measured · {input.missing.length} without history
        </span>
      </header>
      <div
        style={{ padding: 10 }}
        className="grid grid-cols-1 gap-s3 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]"
      >
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          selectedId={recordKey}
          onSelect={(id) => setRecordKey(id)}
          height={height}
          describe={describeCorrelation(input)}
        />
        <DrilldownInspector
          root={tree}
          initialPath={resolved}
          onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)}
          height={height}
        />
      </div>
    </section>
  );
};

export default CorrelationWorkspace;
