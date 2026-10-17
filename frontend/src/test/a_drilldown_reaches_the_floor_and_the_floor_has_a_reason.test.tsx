/**
 * The drill-down contract.
 *
 * The owner's complaint was that clicking did not go anywhere. These tests hold the two halves of
 * the answer: the traversal is unbounded and correct (`drill.ts`), and the panel that renders it
 * actually descends — department → agent → capability → verdict — showing an em dash and a reason
 * wherever the platform did not measure something, and never a zero.
 */
import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, fireEvent, cleanup } from '@testing-library/react';
import {
  ascend,
  descend,
  gapsIn,
  hasDeeper,
  measure,
  pathKey,
  resolvePath,
  type DrillNode,
} from '../hub/spatial/drill';
import { DrilldownInspector } from '../hub/spatial/DrilldownInspector';
import { drillFromRegistry } from '../hub/spatial/registryScene';

afterEach(cleanup);

const leaf = (id: string, title = id): DrillNode => ({
  id,
  title,
  measured: true,
  fields: [{ key: 'v', label: 'value', value: 1 }],
  leafReason: 'the record stops here because the platform records nothing deeper',
});

const tree: DrillNode = {
  id: 'root',
  title: 'Root',
  measured: true,
  fields: [{ key: 'n', label: 'count', value: 2 }],
  children: [
    {
      id: 'a',
      title: 'Alpha',
      fields: [{ key: 'missing', label: 'latitude', value: null }],
      children: [
        { id: 'a1', title: 'Alpha one', children: [leaf('a1x')] },
      ],
    },
    leaf('b', 'Bravo'),
  ],
};

describe('drill traversal', () => {
  it('descends without any depth cap', () => {
    // Walk ten levels of a synthetic chain: nothing in the contract may stop us.
    let node: DrillNode = leaf('l0');
    for (let i = 1; i < 10; i += 1) node = { id: `l${i}`, title: `L${i}`, children: [node] };
    let path: readonly DrillNode[] = [node];
    for (let i = 0; i < 9; i += 1) path = descend(path, path[path.length - 1]!.children![0]!);
    expect(path).toHaveLength(10);
    expect(path[9]!.id).toBe('l0');
  });

  it('ascends but never past the root', () => {
    expect(ascend([tree, tree.children![0]!], 5).map((n) => n.id)).toEqual(['root']);
  });

  it('measures depth and record count from the tree, not a constant', () => {
    // root + Alpha + Alpha one + a1x + Bravo
expect(measure(tree)).toEqual({ depth: 4, records: 5 });
  });

  it('collects unmeasured fields once, at the level where they first appear', () => {
    const gaps = gapsIn([tree, tree.children![0]!]);
    expect(gaps).toEqual([{ key: 'missing', label: 'latitude', level: 1 }]);
  });

  it('prints every leaf with a reason, so an end is never an empty box', () => {
    expect(hasDeeper(leaf('x'))).toBe(false);
    expect(leaf('x').leafReason).toBeTruthy();
  });

  it('round-trips a path through a URL-safe key', () => {
    const path = [tree, tree.children![0]!, tree.children![0]!.children![0]!];
    const key = pathKey(path);
    expect(key).toBe('root/a/a1');
    expect(resolvePath(tree, key)?.map((n) => n.id)).toEqual(['root', 'a', 'a1']);
    expect(resolvePath(tree, 'root/nope')).toBeNull();
  });
});

describe('the inspector descends visually', () => {
  it('opens the root, then a child, then a grandchild, showing a breadcrumb each time', () => {
    render(<DrilldownInspector root={tree} height={300} />);
    // "Root" is both the record title and the first breadcrumb — two placements is correct.
    expect(screen.getAllByText('Root').length).toBeGreaterThan(0);

    fireEvent.click(screen.getByText('Alpha'));
    expect(screen.getByText('Alpha one')).toBeTruthy();

    fireEvent.click(screen.getByText('Alpha one'));
    fireEvent.click(screen.getByText('a1x'));
    // Leaf record reached: the reason is on screen rather than a blank panel.
    expect(screen.getByText(/the record stops here/)).toBeTruthy();
    // Breadcrumb shows every level descended.
    expect(screen.getAllByText('Root').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Alpha').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Alpha one').length).toBeGreaterThan(0);
    expect(screen.getAllByText('a1x').length).toBeGreaterThan(0);
  });

  it('stacks below 560px instead of clipping its own values', () => {
    // A 330px ticket column showed "b" where "buy" should be. The panel measures its own width
    // and stacks; jsdom has no ResizeObserver, so this stub reports a narrow panel once.
    const RealRO = globalThis.ResizeObserver;
    class NarrowRO {
      constructor(private cb: ResizeObserverCallback) {}
      observe() {
        this.cb([{ contentRect: { width: 320 } }] as ResizeObserverEntry[], this as unknown as ResizeObserver);
      }
      unobserve() {}
      disconnect() {}
    }
    globalThis.ResizeObserver = NarrowRO as unknown as typeof ResizeObserver;
    try {
      render(<DrilldownInspector root={tree} height={300} />);
      expect(document.querySelector('[data-layout="stacked"]')).toBeTruthy();
      // The record is still readable in the stacked shape: its title and fields are on screen.
      expect(screen.getAllByText('Root').length).toBeGreaterThan(0);
    } finally {
      globalThis.ResizeObserver = RealRO;
    }
  });

  it('renders a missing value as an em dash, never as zero', () => {
    render(<DrilldownInspector root={tree} initialPath={[tree, tree.children![0]!]} height={300} />);
    expect(screen.getByText('—')).toBeTruthy();
    expect(screen.queryByText('0')).toBeNull();
    expect(screen.getByText(/unmeasured/)).toBeTruthy();
  });
});

describe('the registry adapter produces real depth', () => {
  const departments = {
    departments: [
      {
        key: 'research',
        title: 'Research & Intelligence',
        status: 'live',
        agents: ['scout'],
        memory: ['market_facts'],
        awareness: ['news'],
        actions: [
          { name: 'research.summarise', risk: 'low', summary: 'Summarise a feed', requires_approval: false, implemented: true },
          { name: 'research.escalate', risk: 'medium', summary: 'Open a review', requires_approval: true, implemented: false },
        ],
      },
    ],
    actions_declared: 2,
    actions_implemented: 1,
    permissions_version: '1.0.0',
  };
  const matrix = {
    total: 2,
    measured: true,
    actions_version: '1.0.0',
    rows: [
      { agent: 'scout', department: 'research', capability: 'research.summarise', risk: 'low', requires_approval: false, implemented: true, read_write_scope: 'unstated', environment: 'paper', denial_reason: '', verification: 'declared; see the policy test' },
      { agent: 'scout', department: 'research', capability: 'research.escalate', risk: 'medium', requires_approval: true, implemented: false, read_write_scope: 'unstated', environment: 'paper', denial_reason: 'no handler is implemented for this action', verification: 'declared; see the policy test' },
    ],
  };

  it('reaches five levels and stops with a stated reason', () => {
    const root = drillFromRegistry(departments, matrix);
    expect(measure(root).depth).toBeGreaterThanOrEqual(5);
    const dept = root.children![0]!;
    const agent = dept.children!.find((c) => c.id.startsWith('agent:'))!;
    expect(agent).toBeTruthy();
    const capability = agent.children!.find((c) => c.title === 'escalate')!;
    expect(capability).toBeTruthy();
    const verdict = capability.children![0]!;
    expect(verdict.title).toBe('Refusal — no handler');
    expect(verdict.leafReason).toMatch(/tool bus|no implementation/i);
  });

  it('never fills a scope the policy does not declare', () => {
    const root = drillFromRegistry(departments, matrix);
    const dept = root.children![0]!;
    const agent = dept.children!.find((c) => c.id.startsWith('agent:'))!;
    const capability = agent.children![0]!;
    const scope = capability.fields!.find((f) => f.key === 'scope')!;
    // `unstated` in the matrix must arrive as null, which the inspector renders as an em dash.
    expect(scope.value).toBeNull();
  });

  it('renders an unreachable registry as absent counts, not as an empty registry', () => {
    const root = drillFromRegistry({ departments: [] }, { rows: [], total: null, measured: false });
    expect(root.fields!.find((f) => f.key === 'matrix_rows')!.value).toBeNull();
    expect(root.leafReason).toMatch(/did not answer/);
  });
});

describe('the scene is not a picture of nothing', () => {
  it('draws one node per department and an edge only where the registry states one', async () => {
    const { buildScene } = await import('../hub/spatial/registryScene');
    const payload = {
      departments: [
        { key: 'a', title: 'A', status: 'live', agents: ['x', 'y'], memory: [], awareness: [], actions: [{ name: 'a.go', risk: 'low', summary: 's', requires_approval: false, implemented: true }] },
        { key: 'b', title: 'B', status: 'staged', agents: [], memory: [], awareness: [], actions: [] },
      ],
    };
    const collapsed = buildScene(payload, undefined, false);
    expect(collapsed.nodes).toHaveLength(2);
    expect(collapsed.edges).toHaveLength(2); // two agents, two membership edges
    const expanded = buildScene(payload, undefined, true);
    expect(expanded.nodes).toHaveLength(4); // two departments + two agents
  });
});

// Silence the canvas warning jsdom emits for the scene tests above; the inspector is DOM-only.
vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);

describe('a rebuilt tree replaces a stored path', () => {
  it('reseeds a stale path instead of restoring nodes the new tree no longer has', () => {
    // The registry page builds its tree twice: the directory arrives first, the capability matrix
    // second. A path stored against the first tree names agents with no children; restoring it
    // against the second would show a record whose capabilities exist but are not rendered.
    const thin: DrillNode = { id: 'root', title: 'Root', children: [{ id: 'a', title: 'Alpha' }] };
    const thick: DrillNode = {
      id: 'root',
      title: 'Root',
      children: [{ id: 'a', title: 'Alpha', children: [{ id: 'a1', title: 'Capability' }] }],
    };
    const stalePath = [thin, thin.children![0]!];
    const { rerender } = render(<DrilldownInspector root={thin} initialPath={stalePath} height={260} />);
    expect(screen.queryByText('Capability')).toBeNull();

    rerender(<DrilldownInspector root={thick} initialPath={stalePath} height={260} />);
    // The seed belongs to another tree, so the inspector opens on the new root — where the
    // capability IS reachable — rather than on a stale copy of "Alpha".
    // The row in the level list (the breadcrumb also carries the text once open).
    fireEvent.click(screen.getAllByText('Alpha')[0]!);
    expect(screen.getByText('Capability')).toBeTruthy();
  });
});
