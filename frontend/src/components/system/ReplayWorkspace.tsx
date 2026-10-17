/**
 * ReplayWorkspace.tsx — sessions as records that can be advanced in place.
 *
 * The page below already owns creation, the player and the practice ticket. This board answers what
 * a card list cannot: how many bars a session holds, what the engine reports about it right now, the
 * exact payload, the bars and trades behind it — and the step / run / play / pause / delete actions on
 * the record itself. Every action calls the page's own mutation, so the banner and the session list
 * stay the single source of feedback.
 */
import React, { useCallback, useMemo, useState } from 'react';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromReplay,
  sceneFromReplay,
  type ApiReplaySession,
  type ReplayActions,
} from '../../hub/spatial/replayScene';
import type { DrillNode } from '../../hub/spatial/drill';

export interface ReplayWorkspaceProps {
  readonly sessions: readonly ApiReplaySession[];
  readonly selectedId: string | null;
  readonly onSelect: (id: string) => void;
  readonly actions: ReplayActions;
  readonly height?: number;
}

export const ReplayWorkspace: React.FC<ReplayWorkspaceProps> = ({
  sessions,
  selectedId,
  onSelect,
  actions,
  height = 330,
}) => {
  const [recordKey, setRecordKey] = useState<string | null>(null);

  const scene = useMemo(() => sceneFromReplay(sessions), [sessions]);
  const tree = useMemo(() => drillFromReplay(sessions, actions), [sessions, actions]);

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

  // `replay:<session_id>` (exactly two segments) is a session record; deeper ids are its children.
  const sessionIdOf = (id: string | null): string | null => {
    if (!id) return null;
    const parts = id.split(':');
    return parts.length === 2 && parts[0] === 'replay' ? parts[1] ?? null : null;
  };

  const onPathChange = useCallback((path: readonly DrillNode[]) => {
    const id = path[path.length - 1]?.id ?? null;
    setRecordKey(id);
    const sessionId = sessionIdOf(id);
    if (sessionId) onSelect(sessionId);
  }, [onSelect]);

  const trades = sessions.reduce((total, session) => total + (session.trades?.length ?? 0), 0);
  const playing = sessions.filter((session) => session.status === 'playing').length;
  const bars = sessions.reduce((total, session) => total + (session.bars?.length ?? 0), 0);

  return (
    <div data-testid="replay-workspace" style={{ display: 'grid', gap: 8 }}>
      <SpatialScene
        nodes={scene.nodes}
        edges={scene.edges}
        height={height}
        describe={`Replay board: ${sessions.length} sessions, ${playing} playing, ${bars} bars, ${trades} practice trades. Practice only — no order reaches a broker.`}
        emptyLabel="No replay session exists yet — create one below."
        selectedId={selectedId ? `replay:${selectedId}` : null}
        onSelect={(id) => {
          setRecordKey(id);
          const sessionId = sessionIdOf(id);
          if (sessionId) onSelect(sessionId);
        }}
      />
      <DrilldownInspector
        root={tree}
        initialPath={resolved}
        focusPath={resolved}
        height={300}
        onPathChange={onPathChange}
      />
      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
        <span>{sessions.length} sessions</span>
        <span>{playing} playing</span>
        <span>{bars} bars</span>
        <span>{trades} practice trades</span>
        <span>practice only — no order reaches a broker</span>
      </div>
    </div>
  );
};

export default ReplayWorkspace;
