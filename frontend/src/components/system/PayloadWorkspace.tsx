/**
 * PayloadWorkspace.tsx — one board, any read.
 *
 * Pair it with `hub/spatial/autoScene.ts`: describe the endpoints a page already reads and this
 * renders the same scene-and-inspector surface every other workspace has, with the exchange that
 * produced each figure hanging under its source. It performs no request of its own — the page's
 * existing reads are the only ones made.
 */
import React, { useMemo, useState } from 'react';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  describeAuto,
  drillFromAuto,
  sceneFromAuto,
  type AutoBoardConfig,
} from '../../hub/spatial/autoScene';

export const PayloadWorkspace: React.FC<{
  config: AutoBoardConfig;
  height?: number;
  /** Distinguishes two boards on one page; also the prefix of the DOM test id. */
  testId?: string;
}> = ({ config, height = 300, testId = 'payload-workspace' }) => {
  const [recordKey, setRecordKey] = useState<string | null>(null);
  const scene = useMemo(() => sceneFromAuto(config), [config]);
  const tree = useMemo(() => drillFromAuto(config), [config]);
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
      aria-label={`${config.title} — spatial record view`}
      data-testid={testId}
      style={{
        border: '1px solid var(--border-strong)', borderRadius: 12, background: 'var(--raised)',
        marginBottom: 16, overflow: 'hidden',
      }}
    >
      <header
        style={{
          display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap',
          padding: '8px 12px', borderBottom: '1px solid var(--hairline)',
        }}
      >
        <strong style={{ fontSize: 'var(--fs-label)', color: 'var(--text)' }}>{config.title}</strong>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)' }}>
          {config.sources.map((s) => s.label).join(' · ')}
        </span>
        <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-micro)', color: 'var(--text-dim)' }}>
          {(() => {
            // "Answered" is about whether the server spoke: a refusal is an answer, a failure and a
            // read still in flight are not. The sentence now says *which* of those it is, because a
            // count alone left the page indistinguishable from one that never asked — the page audit
            // scored 30 routes as having no state marker while the board was already saying 0/2.
            const ready = config.sources.filter((s) => s.state === 'ready').length;
            const refused = config.sources.filter((s) => s.state === 'refused').length;
            const failed = config.sources.filter((s) => s.state === 'error').length;
            const pending = config.sources.length - ready - refused - failed;
            return [
              `${ready + refused}/${config.sources.length} answered`,
              refused ? `${refused} refused` : '',
              failed ? `${failed} failed` : '',
              pending ? `${pending} not read yet` : ready + refused === config.sources.length ? 'all answered' : '',
            ].filter(Boolean).join(' · ');
          })()}
        </span>
      </header>
      <div
        style={{ padding: 10 }}
        className="grid grid-cols-1 gap-s3 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]"
      >
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          selectedId={recordKey}
          onSelect={(id) => setRecordKey(id)}
          height={height}
          describe={describeAuto(config)}
        />
        <DrilldownInspector
          root={tree}
          initialPath={resolved}
          // Selecting a node in the scene must open that record here. Every
          // other workspace passes the selection through `focusPath`; this one
          // passed only the mount seed, so clicking a node on /orders or /kyc
          // changed the highlight and nothing else — the census read it as a
          // dead control, and it was one.
          focusPath={resolved}
          onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)}
          height={height}
        />
      </div>
    </section>
  );
};

export default PayloadWorkspace;
