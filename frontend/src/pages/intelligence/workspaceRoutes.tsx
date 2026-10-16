/**
 * The workspace route table — one route name, one real workspace.
 *
 * App.tsx declares a literal child route per console workspace so the live page
 * sweep can enumerate every one of them; this module maps the route's
 * `workspace` name onto the component that renders it, handing each workspace
 * the measured slices it needs from the console context.
 *
 * Keeping the prop shapes the workspaces already had is deliberate: the split
 * moved code into route modules without rewriting behaviour, so a defect fixed
 * in a workspace before the split cannot silently regress here.
 */
import React from 'react';
import { useConsole } from './console';
import type { Workspace } from './console';
import OverviewWorkspace from './workspaces/OverviewWorkspace';
import AskAIWorkspace from './workspaces/AskAIWorkspace';
import SignalsWorkspace from './workspaces/SignalsWorkspace';
import ModelHealthWorkspace from './workspaces/ModelHealthWorkspace';
import AgentsWorkspace from './workspaces/AgentsWorkspace';
import StrategyLabWorkspace from './workspaces/StrategyLabWorkspace';
import MarketsWorkspace from './workspaces/MarketsWorkspace';
import GovernanceWorkspace, { ReplayWorkspace } from './workspaces/GovernanceWorkspace';
import ApprovalsWorkspace from './workspaces/ApprovalsWorkspace';
import OperationsWorkspace from './workspaces/OperationsWorkspace';
import HologramWorkspace from './workspaces/HologramWorkspace';
import VisionWorkspace from './workspaces/VisionWorkspace';
import VisualizationsWorkspace from './workspaces/VisualizationsWorkspace';
import CapabilitiesWorkspace from './workspaces/CapabilitiesWorkspace';
import ToolsWorkspace from './workspaces/ToolsWorkspace';
import JobsWorkspace from './workspaces/JobsWorkspace';
import MemoryWorkspace from './workspaces/MemoryWorkspace';
import UsageWorkspace from './workspaces/UsageWorkspace';
import ActionsWorkspace from './workspaces/ActionsWorkspace';
import EvalsWorkspace from './workspaces/EvalsWorkspace';

const IntelligenceWorkspace: React.FC<{ workspace: Workspace }> = ({ workspace }) => {
  const c = useConsole();
  const { commandCenter } = c;

  switch (workspace) {
    case 'Overview':
      return <OverviewWorkspace
        signals={c.signals}
        analytics={c.analytics}
        sourceState={c.sourceState}
        onConfigureControls={c.openRequiredControls}
        mlHealth={commandCenter.sources.mlHealth}
        brain={commandCenter.sources.brain}
        safe={c.safe}
        prices={commandCenter.sources.prices}
        symbol={c.symbol}
        chartPoints={c.chartPoints}
        lastTickAt={c.lastTickAt}
        requiredControls={c.requiredControls}
        now={c.now}
      />;
    case 'Ask AI':
      return <AskAIWorkspace />;
    case 'Signals':
      return <SignalsWorkspace
        filteredSignals={c.filteredSignals}
        totalSignals={c.signals.length}
        direction={c.direction}
        setDirection={c.setDirection}
        timeframe={c.timeframe}
        setTimeframe={c.setTimeframe}
        onInspect={c.inspectSignal}
      />;
    case 'Model Health':
      return <ModelHealthWorkspace />;
    case 'Agents & Teams':
      return <AgentsWorkspace teams={commandCenter.sources.teams} />;
    case 'Strategy Lab':
      return <StrategyLabWorkspace
        backtests={commandCenter.sources.backtests}
        walkForward={commandCenter.sources.walkForward}
        mlHealth={commandCenter.sources.mlHealth}
        symbols={commandCenter.sources.symbols}
        selectedSymbol={c.symbol}
        setSelectedSymbol={c.setSymbol}
      />;
    case 'Futures & Markets':
      return <MarketsWorkspace market={commandCenter.sources.prices} symbols={commandCenter.sources.symbols} now={c.now} />;
    case 'Risk & Governance':
      return <GovernanceWorkspace degraded={commandCenter.hasDegradedSources} safe={c.safe} />;
    case 'Replay & Backtest':
      return <ReplayWorkspace degraded={commandCenter.hasDegradedSources} safe={c.safe} />;
    case 'Approvals':
      return <ApprovalsWorkspace safe={c.safe} />;
    case 'Operations':
      return <OperationsWorkspace />;
    case 'AI Hologram':
      return <HologramWorkspace />;
    case 'Vision Scanner':
      return <VisionWorkspace />;
    case 'Visualizations':
      return <VisualizationsWorkspace />;
    case 'Capabilities':
      return <CapabilitiesWorkspace />;
    case 'Tools':
      return <ToolsWorkspace />;
    case 'Jobs':
      return <JobsWorkspace />;
    case 'Memory':
      return <MemoryWorkspace />;
    case 'Usage':
      return <UsageWorkspace />;
    case 'Action lifecycle':
      return <ActionsWorkspace />;
    case 'Evals & trust':
      return <EvalsWorkspace />;
    default:
      return null;
  }
};

export default IntelligenceWorkspace;
