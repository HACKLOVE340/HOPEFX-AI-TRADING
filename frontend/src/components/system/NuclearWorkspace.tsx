/**
 * NuclearWorkspace.tsx — the board `/nuclear` opens on.
 *
 * Above the chart it states the two risk figures the page carries, names each feed under its own
 * record, and says that nothing compares them. Every record opens in place; the only actions are
 * the page's own (open the explain panel, choose a timeframe). Nothing here arms or releases.
 */
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNuclearStore } from '../../features/chart-bot/store/nuclear-store';
import { feedLine, transportLabel, type FeedState } from '../../features/chart-bot/lib/nuclearProtocol';
import {
  fetchGeopoliticalAssessment,
  queryKeys,
  type GeopoliticalAssessment,
} from '../../features/chart-bot/services/chart-api';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import { describeNuclear, drillFromNuclear, sceneFromNuclear, type NuclearInput } from '../../hub/spatial/nuclearScene';

export const NuclearWorkspace: React.FC<{ height?: number }> = ({ height = 420 }) => {
  const wsStatus = useNuclearStore((s) => s.wsStatus);
  const received = useNuclearStore((s) => s.feedReceived);
  const applied = useNuclearStore((s) => s.feedApplied);
  const dropped = useNuclearStore((s) => s.feedDropped);
  const lastDiagnosis = useNuclearStore((s) => s.feedLastDiagnosis);
  const connectedSince = useNuclearStore((s) => s.feedConnectedSince);
  const lastMessageAt = useNuclearStore((s) => s.feedLastAt);
  const nuclear = useNuclearStore((s) => s.nuclear);
  const gauge = useNuclearStore((s) => s.gauge);
  const risk = useNuclearStore((s) => s.risk);
  const price = useNuclearStore((s) => s.price);
  const bars1m = useNuclearStore((s) => s.bars1m.length);
  const bars5m = useNuclearStore((s) => s.bars5m.length);
  const bars1h = useNuclearStore((s) => s.bars1h.length);
  const activeTimeframe = useNuclearStore((s) => s.activeTimeframe);
  const protectedView = useNuclearStore((s) => s.protectedView);
  const setShowExplainPanel = useNuclearStore((s) => s.setShowExplainPanel);
  const setActiveTimeframe = useNuclearStore((s) => s.setActiveTimeframe);

  // The same query the panel uses: one request, one cache entry, two readers.
  const assessment = useQuery<GeopoliticalAssessment>({
    queryKey: queryKeys.geoAssessment(),
    queryFn: fetchGeopoliticalAssessment,
    staleTime: 5 * 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  });

  const [recordKey, setRecordKey] = useState<string | null>(null);

  const input = useMemo<NuclearInput>(() => {
    const feed: FeedState = {
      wsStatus,
      received,
      applied,
      dropped,
      lastDiagnosis,
      chartReady: price !== null || bars1m + bars5m + bars1h > 0,
      connectedSince,
      lastMessageAt,
      now: Date.now(),
    };
    const { label } = transportLabel(feed);
    return {
      snapshot: {
        severity: nuclear?.severity ?? null,
        level: nuclear?.nuclear_level === undefined ? null : `L${nuclear.nuclear_level}`,
        action: nuclear?.rl_action_label ?? nuclear?.action ?? null,
        confidence: nuclear?.confidence ?? null,
        matchedTerms: nuclear?.matched_terms?.length ?? null,
        tradingPaused: nuclear?.trading_paused ?? null,
        explanation: nuclear?.explanation ?? null,
      },
      feed: {
        transport: label,
        wsStatus,
        received,
        applied,
        dropped,
        lastDiagnosis: lastDiagnosis ?? feedLine(feed),
        connectedSince,
      },
      gauge: { score: gauge?.score ?? null, label: gauge?.label ?? null, flashing: gauge?.flashing ?? null },
      monitor: {
        state: assessment.isError ? 'error' : assessment.data ? 'ready' : 'loading',
        score: assessment.data?.global_risk_score ?? null,
        outlook: assessment.data?.gold_outlook ?? null,
        conflicts: assessment.data?.active_conflicts ?? null,
        sanctions: assessment.data?.sanctions_count ?? null,
        hotspots: assessment.data?.hotspots ?? null,
        events: (assessment.data?.key_events ?? []).map((e) => ({
          title: e.title,
          region: e.region,
          severity: e.severity,
          risk: e.risk_score,
          status: null,
          source: e.source,
        })),
        recommendations: assessment.data?.trading_recommendations ?? [],
        raw: assessment.data ?? null,
      },
      chart: {
        activeTimeframe,
        bars1m,
        bars5m,
        bars1h,
        price: price ? { bid: price.bid, ask: price.ask, mid: price.mid, spread: price.spread, source: price.source } : null,
      },
      protection: {
        protectedView,
        tradingPaused: nuclear?.trading_paused ?? null,
        killSwitch: risk?.kill_switch_active ?? null,
        killSwitchReason: risk?.kill_switch_reason ?? null,
      },
      rawSnapshot: nuclear,
      openExplain: () => {
        setShowExplainPanel(true);
        const el = document.querySelector('[aria-label="AI explain panel"]');
        if (el instanceof HTMLElement) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      },
      setTimeframe: (tf) => setActiveTimeframe(tf),
    };
  }, [
    wsStatus, received, applied, dropped, lastDiagnosis, connectedSince, lastMessageAt,
    nuclear, gauge, risk, price, bars1m, bars5m, bars1h, activeTimeframe, protectedView,
    setShowExplainPanel, setActiveTimeframe, assessment.isError, assessment.data,
  ]);

  const scene = useMemo(() => sceneFromNuclear(input), [input]);
  const tree = useMemo(() => drillFromNuclear(input), [input]);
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

  const fedLine =
    received === 0
      ? 'The socket has sent nothing yet. No figure here is a zero.'
      : `${received} received · ${applied} applied · ${dropped} dropped`;

  return (
    <section
      aria-label="Nuclear risk — spatial record view"
      data-testid="nuclear-workspace"
      style={{ border: '1px solid var(--border)', borderRadius: 'var(--r-md)', background: 'var(--surface)', marginBottom: 12 }}
    >
      <header
        style={{
          display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap',
          padding: '8px 12px', borderBottom: '1px solid var(--hairline)',
        }}
      >
        <strong style={{ fontSize: 'var(--fs-label)', color: 'var(--text)' }}>Risk board</strong>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-dim)' }}>
          supervisor · world monitor · gauge · socket · chart
        </span>
        <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-micro)', color: 'var(--text-muted)' }}>{fedLine}</span>
      </header>
      <div style={{ padding: 10 }} className="grid grid-cols-1 gap-s3 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          selectedId={recordKey}
          onSelect={(id) => setRecordKey(id)}
          height={height}
          describe={describeNuclear(input)}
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

export default NuclearWorkspace;
