/**
 * The AI hub's authority map: every node derived, every edge earned.
 *
 * `/ai-core` drew five stages — `Perception → World model → Planner → Executor → Memory` — from a literal
 * array, each with a hand-written sub-label ("read-only", "review task only", "audit context"). Nothing in
 * that strip came from the running system. It is the same defect as the reference composition's
 * constellation (18 rows hardcoded in the component, fixed coordinates, no trace), which is why the
 * reference is the floor here rather than the target (R-24) and why this test family exists.
 *
 * The rules (`lib/taskActivity.ts` + `components/ai/TaskActivityScene.tsx`):
 *
 *   1. no registry answer → no nodes. There is no fallback table to draw from.
 *   2. the server's classification is kept: a tool the server *offered* but the deployed bus cannot run is a
 *      configuration fault, not a permission decision, and it must not be drawn among the runnable ones;
 *   3. the server's reason string is reproduced verbatim, never paraphrased into something friendlier;
 *   4. an edge exists only for a run record that exists — and "the record cannot be read" is a different
 *      fact from "nothing has run", so the two must never render as the same thing;
 *   5. positions are a function of the payload, so a hardcoded coordinate table cannot creep back in.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  activityFrom,
  buildAuthorityNodes,
  groupRefusals,
  layoutAuthority,
  sceneProvenance,
  type ToolsPayload,
} from '../lib/taskActivity';
import TaskActivityScene from '../components/ai/TaskActivityScene';
import { aiCoreApi } from '../hooks/useApi';

const read = (relative: string): string =>
  readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', relative), 'utf8');

const T0 = 1_700_000_000_000;

const registry: ToolsPayload = {
  offered: [
    { tool: 'assistant.platform_status', registered_in_bus: true, declared: true, risk: 'read_only', summary: 'Current platform health from GET /api/status.', requires_approval: false, callable_now: true, reason: null },
    { tool: 'assistant.list_agents', registered_in_bus: true, declared: true, risk: 'read_only', summary: 'Declared agents.', requires_approval: false, callable_now: true, reason: null },
    { tool: 'assistant.offered_but_unbuilt', registered_in_bus: false, declared: true, risk: 'read_only', requires_approval: false, callable_now: false, reason: 'offered by the read-only allowlist but implemented nowhere on the bus; this is a configuration disagreement, not a permission decision' },
  ],
  offered_count: 3,
  withheld: [
    { tool: 'assistant.account_balance', risk: 'read_only', requires_approval: false, offered_here: false, reason: 'not in the read-only AI Core allowlist for this surface' },
    { tool: 'markets_execution.place_order', risk: 'live_trading', requires_approval: true, offered_here: false, reason: 'not in the read-only AI Core allowlist; invoking it needs a durable human approval bound to the exact invocation, which this surface does not collect' },
  ],
  withheld_count: 2,
  disagreements: [{ tool: 'assistant.offered_but_unbuilt', kind: 'allowlisted_but_not_implemented' }],
  boundary: 'read-only ToolBus; every call runs with no caller-supplied arguments',
  live_mode: false,
  checked_at: new Date(T0).toISOString(),
};

const renderScene = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TaskActivityScene />
    </QueryClientProvider>,
  );

beforeEach(() => {
  vi.restoreAllMocks();
});

describe('authority comes from the server or does not exist', () => {
  it('draws nothing at all before the registry has answered', () => {
    expect(buildAuthorityNodes(undefined)).toEqual([]);
    const p = sceneProvenance({ registry: undefined, nodes: [], activity: { kind: 'not-asked' }, readAt: 0, now: T0 });
    expect(p.hasMap).toBe(false);
    expect(p.countsLine).toMatch(/no fallback table/);
  });

  it('keeps the server classification, including the fault it names', () => {
    const nodes = buildAuthorityNodes(registry);
    expect(nodes).toHaveLength(5);
    const byId = Object.fromEntries(nodes.map(n => [n.id, n.nodeClass]));
    expect(byId['assistant.platform_status']).toBe('callable');
    expect(byId['assistant.offered_but_unbuilt']).toBe('configuration-fault');
    expect(byId['markets_execution.place_order']).toBe('refused-here');
  });

  it('reproduces the server reason verbatim, and never invents one', () => {
    const nodes = buildAuthorityNodes(registry);
    const fault = nodes.find(n => n.id === 'assistant.offered_but_unbuilt');
    expect(fault?.reason).toBe(
      'offered by the read-only allowlist but implemented nowhere on the bus; this is a configuration disagreement, not a permission decision',
    );
    const invented = buildAuthorityNodes({
      offered: [{ tool: 'x', registered_in_bus: false, callable_now: false }],
      withheld: [{ tool: 'y' }],
    });
    expect(invented.find(n => n.id === 'x')?.reason).toMatch(/not registered on the assembled bus/);
    expect(invented.find(n => n.id === 'y')?.reason).toMatch(/withheld without a reason from the server/);
  });

  it('lays out from the payload alone — same payload, same map, whatever order it arrives in', () => {
    const nodes = buildAuthorityNodes(registry);
    const a = layoutAuthority(nodes);
    const reversed = buildAuthorityNodes({
      ...registry,
      offered: [...(registry.offered ?? [])].reverse(),
      withheld: [...(registry.withheld ?? [])].reverse(),
    });
    const b = layoutAuthority(reversed);
    expect(a.map(n => [n.id, n.x, n.y])).toEqual(b.map(n => [n.id, n.x, n.y]));
    // and every point is on its class ring, not at a hand-written coordinate
    for (const n of a) expect(Math.hypot(n.x, n.y)).toBeCloseTo(n.ring, 3);
  });
});

describe('a run record is the only thing that draws an edge', () => {
  it('draws no edge and claims nothing when the record cannot be read', () => {
    const activity = activityFrom({ kind: 'unavailable', detail: 'the AI job runner has no endpoint' });
    expect(activity.kind).toBe('unavailable');
    const nodes = buildAuthorityNodes(registry);
    const p = sceneProvenance({ registry, nodes, activity, readAt: T0, now: T0 + 5_000 });
    expect(p.activityLine).toContain('the AI job runner has no endpoint');
    expect(p.activityLine).toMatch(/unavailable/i);
    expect(p.activityLine).not.toMatch(/\b0\b|\bnone\b/i); // "0 executed" would be the lie this exists to prevent
  });

  it('separates an empty history from an unreadable one', () => {
    const empty = activityFrom({ kind: 'records', jobs: [] });
    expect(empty.kind === 'records' && empty.edges).toEqual([]);
    const emptyLine = sceneProvenance({ registry, nodes: buildAuthorityNodes(registry), activity: empty, readAt: T0, now: T0 }).activityLine;
    const unreadableLine = sceneProvenance({ registry, nodes: buildAuthorityNodes(registry), activity: activityFrom({ kind: 'unavailable', detail: 'x' }), readAt: T0, now: T0 }).activityLine;
    expect(emptyLine).not.toBe(unreadableLine);
    expect(emptyLine).toMatch(/0 executed jobs/);
  });

  it('turns each record into exactly one edge, keeping the record id and its own status', () => {
    const activity = activityFrom({
      kind: 'records',
      jobs: [{ job_id: '9a1f2b3c-0000-4000-8000-000000000001', job_type: 'backtest', status: 'completed' }],
    });
    expect(activity.kind === 'records' && activity.edges).toEqual([
      { id: '9a1f2b3c-0000-4000-8000-000000000001', label: 'backtest · 9a1f2b3c', status: 'completed' },
    ]);
    // A record missing the fields the runner normally sends is reported as missing them, not guessed at.
    const partial = activityFrom({ kind: 'records', jobs: [{}] });
    expect(partial.kind === 'records' && partial.edges[0]).toEqual({ id: 'record-1', label: 'type not reported · record-1', status: 'status not reported' });
  });
});

describe('the scene the AI Core page mounts', () => {
  it('states the registry provenance, the class counts and the boundary', async () => {
    vi.spyOn(aiCoreApi, 'tools').mockResolvedValue({ data: registry } as never);
    vi.spyOn(aiCoreApi, 'listJobs').mockRejectedValue({ response: { data: { detail: 'the AI job runner has no endpoint: set AI_JOB_RUNNER_URL' } } } as never);
    renderScene();
    expect(await screen.findByText(/Registry read/)).toBeTruthy();
    expect(screen.getByText(/2 callable here · 1 offered but not runnable · 2 withheld from this surface/)).toBeTruthy();
    expect(screen.getByText(/Boundary: read-only ToolBus/)).toBeTruthy();
    // the refusal is quoted, and grouped by the server's reason rather than restated
    expect(screen.getByText(/not in the read-only AI Core allowlist for this surface/)).toBeTruthy();
    expect(screen.getByText(/needs a durable human approval bound to the exact invocation/)).toBeTruthy();
    // and the unreadable record is labelled as unreadable, with the server's own sentence
    expect(screen.getByText(/Activity record unavailable — the AI job runner has no endpoint/)).toBeTruthy();
    expect(screen.queryByText(/0 executed jobs/)).toBeNull();
  });

  it('draws an edge only when the runner returned a record', async () => {
    vi.spyOn(aiCoreApi, 'tools').mockResolvedValue({ data: registry } as never);
    vi.spyOn(aiCoreApi, 'listJobs').mockResolvedValue({ data: { jobs: [{ job_id: 'job-1', job_type: 'report', status: 'completed' }] } } as never);
    renderScene();
    expect(await screen.findByText(/Runner record: 1 executed job/)).toBeTruthy();
    expect(screen.getByText(/1 run record/)).toBeTruthy();
  });

  it('never renders the old fixed stages, and keeps no coordinate table in the scene', () => {
    // Strip comments first: the repair's own docblock quotes the defect it replaces.
    const strip = (src: string) =>
      src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
    const scene = strip(read('components/ai/TaskActivityScene.tsx'));
    const lib = strip(read('lib/taskActivity.ts'));
    for (const stage of ['Perception', 'World model', 'Planner', 'Executor', 'Memory']) {
      expect(scene).not.toContain(stage);
      expect(lib).not.toContain(stage);
    }
    // A coordinate table is the reference's defect; the layout must be arithmetic.
    expect(lib).not.toMatch(/\[\s*\{\s*id:.*x:\s*\d/);
    const angleFrom = /const angleDeg = CLASS_OFFSET_DEG\[n\.nodeClass\] \+ /;
    expect(lib).toMatch(angleFrom);
  });

  it('does not let a decoration fail the information: the list carries the map', async () => {
    vi.spyOn(aiCoreApi, 'tools').mockResolvedValue({ data: registry } as never);
    vi.spyOn(aiCoreApi, 'listJobs').mockResolvedValue({ data: { jobs: [] } } as never);
    renderScene();
    const svg = await screen.findByRole('img', { hidden: true }).catch(() => null);
    expect(svg).toBeNull(); // the SVG is aria-hidden: it is decoration, not the representation
    expect(screen.getByText('assistant.platform_status')).toBeTruthy();
    expect(screen.getByText(/Withheld from this surface \(2\)/)).toBeTruthy();
  });

  it('groups refusals by the server\u2019s own reason, largest group first', () => {
    const groups = groupRefusals(buildAuthorityNodes(registry));
    expect(groups.map(g => g.tools.length)).toEqual([1, 1]);
    expect(groups[0]?.reason).toBeTruthy();
    const many = buildAuthorityNodes({
      withheld: [
        { tool: 'a', reason: 'r1' }, { tool: 'b', reason: 'r1' }, { tool: 'c', reason: 'r2' },
      ],
    });
    expect(groupRefusals(many).map(g => g.tools.length)).toEqual([2, 1]);
  });
});
