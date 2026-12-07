import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import {
  AiOperatingSystemPanel,
  type AiOsAgent,
  type AiOsMission,
  type AiOsStatusData,
} from '../components/ai/AiOperatingSystemPanel';

const AGENTS: AiOsAgent[] = [
  { role: 'orchestrator', name: 'Central Orchestrator', description: 'coordinates', capabilities: [], permitted_tools: [], can_execute: true, status: 'idle', department: null },
  { role: 'research', name: 'Research Agent', description: 'investigates', capabilities: [], permitted_tools: [], can_execute: false, status: 'idle', department: 'research_intelligence' },
  { role: 'verification', name: 'Verification Agent', description: 'challenges', capabilities: [], permitted_tools: [], can_execute: false, status: 'idle', department: null },
];

const STATUS: AiOsStatusData = {
  available: true,
  agents: AGENTS,
  summary: {
    agents: 3,
    tool_bus_attached: false,
    missions_run: 1,
    knowledge: { node_count: 21, edge_count: 14, verified_count: 12, contradiction_count: 0 },
    experience: { outcomes: 1, lessons: 2, playbook_entries: 0, success_rate: 1 },
    world: { beliefs: 2, stale_beliefs: 0, synthetic_markets: 1, unavailable_capabilities: ['live_trading'] },
    capabilities: {
      capabilities: 8,
      by_maturity: { prototyped: 8 },
      available: [],
      gaps: 1,
      open_proposals: 0,
    },
    blue_team: { controls_assessed: 3, coverage_ratio: 0.67, absent_controls: 1 },
    finetune_jobs: 0,
  },
  knowledge: {},
  experience: {},
  world: {},
  world_issues: ['Synthetic market data in use for: BTCUSD'],
  capabilities: {},
  blue_team: {},
  missions_run: 1,
  tool_bus_attached: false,
};

const MISSIONS: AiOsMission[] = [
  {
    mission: 'Assess risk limits for XAUUSD',
    objective: 'produce findings',
    duration_ms: 16,
    findings: ['a', 'b'],
    recommendations: ['r1'],
    verification: { challenges: ['Verification challenged the volatility claim'], status: 'completed', confidence: 0.7 },
    lessons: [],
    gaps_noted: [],
    knowledge_added: ['n1'],
    issues: [],
    approval_required: ['[trading] requires owner approval: enable live trading'],
    agents_used: ['orchestrator', 'research', 'trading'],
  },
];

const renderPanel = (over: Partial<React.ComponentProps<typeof AiOperatingSystemPanel>> = {}) =>
  render(
    <AiOperatingSystemPanel
      status={STATUS}
      missions={MISSIONS}
      isLoading={false}
      isError={false}
      onRetry={() => undefined}
      {...over}
    />,
  );

describe('AI operating system panel', () => {
  it('shows that exactly one agent may authorise, and no specialist executes', () => {
    renderPanel();
    expect(screen.getByText(/One agent may authorise; it may not act/i)).toBeTruthy();
    // The orchestrator is the only row marked as holding authority.
    expect(screen.getAllByText('may authorise')).toHaveLength(1);
  });

  it('flags an authority boundary that is wider than it should be', () => {
    const widened = {
      ...STATUS,
      agents: [...AGENTS, { ...AGENTS[1], role: 'rogue', can_execute: true } as AiOsAgent],
    };
    renderPanel({ status: widened });
    expect(screen.getByText(/Authority boundary is not what it should be/i)).toBeTruthy();
  });

  it('never presents a prototyped capability as available', () => {
    renderPanel();
    // Eight declared, zero available — and the panel says why.
    expect(screen.getByText(/Nothing is established yet/i)).toBeTruthy();
    expect(screen.getByText(/expected to start at zero/i)).toBeTruthy();
  });

  it('hides the "nothing established" notice once something is available', () => {
    const withOne = {
      ...STATUS,
      summary: {
        ...STATUS.summary,
        capabilities: { ...STATUS.summary.capabilities, available: ['mission_planning'] },
      },
    };
    renderPanel({ status: withOne });
    expect(screen.queryByText(/Nothing is established yet/i)).toBeNull();
  });

  it('surfaces world-model issues rather than trusting stale belief silently', () => {
    renderPanel();
    expect(screen.getByText(/Synthetic market data in use for: BTCUSD/i)).toBeTruthy();
  });

  it('lists approval requests and states the panel cannot approve them', () => {
    renderPanel();
    expect(screen.getByText(/requires owner approval: enable live trading/i)).toBeTruthy();
    expect(screen.getByText(/This panel cannot approve any of these/i)).toBeTruthy();
  });

  it('says nothing is waiting when the engine has not overstepped', () => {
    renderPanel({ missions: [{ ...MISSIONS[0]!, approval_required: [] }] });
    expect(screen.getByText(/Nothing is waiting/i)).toBeTruthy();
  });

  it('renders verification challenges for a mission', () => {
    renderPanel();
    expect(screen.getByText(/Verification challenged the volatility claim/i)).toBeTruthy();
  });

  it('shows an empty-mission state instead of an assumed one', () => {
    renderPanel({ missions: [] });
    expect(screen.getByText(/No mission has run in this process yet/i)).toBeTruthy();
  });

  it('degrades one failed section without blanking the rest', () => {
    const degraded = {
      ...STATUS,
      capabilities: { available: false, error: 'evolution subsystem down' },
    };
    renderPanel({ status: degraded });
    // The failure is named…
    expect(screen.getByText(/evolution subsystem down/i)).toBeTruthy();
    // …and the other panels are still there.
    expect(screen.getByText(/Agent network/i)).toBeTruthy();
    expect(screen.getByText(/Knowledge nodes/i)).toBeTruthy();
  });

  it('shows an error banner and no assumed health when the whole read fails', () => {
    renderPanel({ status: undefined, isError: true });
    expect(screen.getByText(/showing no assumed health/i)).toBeTruthy();
  });

  it('offers a retry that calls back', () => {
    const onRetry = vi.fn();
    renderPanel({ status: undefined, isError: true, onRetry });
    screen.getByRole('button', { name: /retry/i }).click();
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('renders an empty state when no status was returned at all', () => {
    renderPanel({ status: undefined, isError: false });
    expect(screen.getByText(/No operating-system state returned/i)).toBeTruthy();
  });

  it('reports the tool bus state honestly', () => {
    renderPanel();
    expect(screen.getByText(/tool bus not attached/i)).toBeTruthy();
  });
});
