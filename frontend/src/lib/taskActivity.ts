/**
 * taskActivity — the AI hub's authority map, derived and nothing else.
 *
 * What this replaces. `BoundedAgentTrace` drew five fixed stages
 * (`Perception → World model → Planner → Executor → Memory`) from a literal array, each with a
 * hand-written sub-label ("read-only", "review task only", "audit context"). Nothing in it came from the
 * running system: it asserts how the platform behaves from a constant. The same shape as the reference
 * composition's constellation — an 18-row table hardcoded in the component, fixed x/y, no trace — which is
 * why the reference is the floor here and not the target (R-24).
 *
 * What this does instead. Every node is a row the **server** returned from
 * `GET /api/ai-core/tools`, keeping the server's own classification, its own risk, its own
 * `requires_approval`, and its own reason string verbatim. Every edge comes from a **job record the runner
 * itself returned**. Three rules follow, and each is pinned by a test:
 *
 *   1. no registry read → no nodes (`registry-not-read`, never a placeholder map);
 *   2. no record of a run → no edge, and "the record cannot be read" is a different fact from "nothing has
 *      run" (the app already says this at the route: *nothing has ever run here* and *I cannot ask* are
 *      different facts and only one of them is true);
 *   3. positions are a deterministic function of the payload. A hardcoded coordinate table is the defect
 *      this module exists to not repeat.
 *
 * Pure by construction: no fetch, no clock, no React. `now` and every payload arrive as arguments.
 */

export interface RegistryTool {
  tool: string;
  /** Registered on the assembled read-only ToolBus. */
  registered_in_bus?: boolean;
  declared?: boolean;
  risk?: string | null;
  summary?: string;
  requires_approval?: boolean;
  callable_now?: boolean;
  /** The server's reason, when it gives one. Kept verbatim, never paraphrased. */
  reason?: string | null;
}

export interface WithheldTool {
  tool: string;
  risk?: string | null;
  requires_approval?: boolean;
  offered_here?: boolean;
  reason?: string | null;
}

export interface ToolsPayload {
  offered?: RegistryTool[];
  offered_count?: number;
  withheld?: WithheldTool[];
  withheld_count?: number;
  disagreements?: Array<{ tool: string; kind: string }>;
  boundary?: string;
  live_mode?: boolean;
  checked_at?: string;
}

/** The runner's listing, or the server saying it cannot be read. */
export type JobsResult =
  | { kind: 'records'; jobs: Array<Record<string, unknown>> }
  | { kind: 'unavailable'; detail: string }
  | { kind: 'not-asked' };

export type NodeClass = 'callable' | 'configuration-fault' | 'refused-here';

export interface AuthorityNode {
  id: string;
  label: string;
  nodeClass: NodeClass;
  risk: string | null;
  requiresApproval: boolean;
  /** The server's words. Empty only when the server gave none. */
  reason: string;
  /** Rings are assigned by class, not tabulated. */
  ring: number;
}

export interface LaidOutNode extends AuthorityNode {
  x: number;
  y: number;
  angleDeg: number;
}

export type Activity =
  | { kind: 'records'; count: number; edges: Array<{ id: string; label: string; status: string }> }
  | { kind: 'unavailable'; detail: string }
  | { kind: 'not-asked' };

export interface SceneProvenance {
  /** "Registry read 12s ago" — the age of the read the map is drawn from. */
  readLine: string;
  /** How the map classifies what it drew, in the server's terms. */
  countsLine: string;
  /** What is known about runs. Never conflates "cannot read" with "none". */
  activityLine: string;
  /** False when the registry has not been read; the scene then draws nothing. */
  hasMap: boolean;
}

/** Ring radii as a fraction of the half-extent. Class → ring, deliberately not per-node. */
const RING: Record<NodeClass, number> = {
  callable: 0.34,
  'configuration-fault': 0.58,
  'refused-here': 0.84,
};

const CLASS_OFFSET_DEG: Record<NodeClass, number> = {
  callable: -90,
  'configuration-fault': 0,
  'refused-here': 90,
};

/**
 * Nodes from the registry alone.
 *
 * `disagreements` is the server naming a tool it offers that the deployed bus cannot run. It is not a
 * permission decision and must not be drawn as one, so it gets its own class and stays out of `callable`
 * even though it appears under `offered`.
 */
export function buildAuthorityNodes(registry: ToolsPayload | undefined): AuthorityNode[] {
  if (!registry) return [];
  const faulted = new Set((registry.disagreements ?? []).map(d => d.tool));
  const nodes: AuthorityNode[] = [];

  for (const t of registry.offered ?? []) {
    const fault = faulted.has(t.tool) || t.registered_in_bus === false || t.callable_now === false;
    nodes.push({
      id: t.tool,
      label: t.tool,
      nodeClass: fault ? 'configuration-fault' : 'callable',
      risk: t.risk ?? null,
      requiresApproval: Boolean(t.requires_approval),
      reason: fault
        ? (t.reason ?? 'offered here but not registered on the assembled bus')
        : (t.summary ?? ''),
      ring: RING[fault ? 'configuration-fault' : 'callable'],
    });
  }

  for (const w of registry.withheld ?? []) {
    nodes.push({
      id: w.tool,
      label: w.tool,
      nodeClass: 'refused-here',
      risk: w.risk ?? null,
      requiresApproval: Boolean(w.requires_approval),
      reason: w.reason ?? 'withheld without a reason from the server',
      ring: RING['refused-here'],
    });
  }

  // Sorted by id so the layout cannot depend on the order the JSON happened to arrive in.
  return nodes.sort((a, b) => a.id.localeCompare(b.id));
}

/**
 * Positions as a pure function of the node list.
 *
 * Angle comes from the node's index within its class — an arc, evenly divided — plus a fixed per-class
 * offset. Nothing here is a coordinate table: change the payload and the map changes with it, and the same
 * payload always produces the same map.
 */
export function layoutAuthority(nodes: AuthorityNode[]): LaidOutNode[] {
  const byClass = new Map<NodeClass, AuthorityNode[]>();
  for (const n of nodes) {
    const list = byClass.get(n.nodeClass) ?? [];
    list.push(n);
    byClass.set(n.nodeClass, list);
  }

  const out: LaidOutNode[] = [];
  for (const n of nodes) {
    const siblings = byClass.get(n.nodeClass) ?? [n];
    const index = siblings.findIndex(s => s.id === n.id);
    const span = n.nodeClass === 'refused-here' ? 300 : 200;
    const step = siblings.length > 1 ? span / (siblings.length - 1) : 0;
    const angleDeg = CLASS_OFFSET_DEG[n.nodeClass] + (siblings.length > 1 ? -span / 2 + index * step : 0);
    const rad = (angleDeg * Math.PI) / 180;
    out.push({
      ...n,
      angleDeg,
      x: Number((n.ring * Math.cos(rad)).toFixed(6)),
      y: Number((n.ring * Math.sin(rad)).toFixed(6)),
    });
  }
  return out;
}

/** What is known about runs — the distinction the job route already makes, kept. */
export function activityFrom(result: JobsResult): Activity {
  switch (result.kind) {
    case 'not-asked':
      return { kind: 'not-asked' };
    case 'unavailable':
      return { kind: 'unavailable', detail: result.detail };
    case 'records': {
      const jobs = result.jobs ?? [];
      return {
        kind: 'records',
        count: jobs.length,
        edges: jobs.map((job, i) => {
          const id = typeof job.job_id === 'string' ? job.job_id : `record-${i + 1}`;
          const status = typeof job.status === 'string' ? job.status : 'status not reported';
          const type = typeof job.job_type === 'string' ? job.job_type : 'type not reported';
          return { id, label: `${type} · ${id.slice(0, 8)}`, status };
        }),
      };
    }
  }
}

const age = (ms: number): string => {
  if (ms < 5_000) return 'just now';
  if (ms < 60_000) return `${Math.round(ms / 1000)}s ago`;
  if (ms < 3_600_000) return `${Math.floor(ms / 60_000)}m ago`;
  return `${Math.floor(ms / 3_600_000)}h ago`;
};

export function sceneProvenance(input: {
  registry: ToolsPayload | undefined;
  nodes: AuthorityNode[];
  activity: Activity;
  /** When the registry read landed (ms epoch), 0 if it never has. */
  readAt: number;
  now: number;
}): SceneProvenance {
  const { registry, nodes, activity, readAt, now } = input;
  if (!registry || readAt <= 0) {
    return {
      readLine: 'Registry not read yet',
      countsLine: 'Nothing is drawn until the server answers: this map has no fallback table.',
      activityLine:
        activity.kind === 'unavailable'
          ? `Activity record unavailable — ${activity.detail}`
          : 'Activity record: reading…',
      hasMap: false,
    };
  }

  const callable = nodes.filter(n => n.nodeClass === 'callable').length;
  const faults = nodes.filter(n => n.nodeClass === 'configuration-fault').length;
  const refused = nodes.filter(n => n.nodeClass === 'refused-here').length;

  return {
    readLine: `Registry read ${age(Math.max(0, now - readAt))} · read-only boundary` + (registry.live_mode ? '' : ' · not live mode'),
    countsLine:
      `${callable} callable here · ${faults} offered but not runnable · ${refused} withheld from this surface`,
    activityLine:
      activity.kind === 'records'
        ? `Runner record: ${activity.count} executed ${activity.count === 1 ? 'job' : 'jobs'}, newest first`
        : activity.kind === 'unavailable'
          ? `Activity record unavailable — ${activity.detail}`
          : 'Activity record: not requested',
    hasMap: true,
  };
}

/** Grouped for the accessible list: one entry per reason, with the tools it covers. */
export function groupRefusals(nodes: AuthorityNode[]): Array<{ reason: string; risk: string | null; tools: string[] }> {
  const groups = new Map<string, { reason: string; risk: string | null; tools: string[] }>();
  for (const n of nodes.filter(x => x.nodeClass === 'refused-here')) {
    const key = `${n.reason}::${n.risk ?? ''}`;
    const g = groups.get(key) ?? { reason: n.reason, risk: n.risk, tools: [] };
    g.tools.push(n.label);
    groups.set(key, g);
  }
  return [...groups.values()].sort((a, b) => b.tools.length - a.tools.length);
}
