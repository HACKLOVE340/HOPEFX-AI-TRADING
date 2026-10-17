/**
 * registryScene.ts — the real capability registry, as a scene and as a drill tree.
 *
 * Two projections of the same rows, so the 3D scene and the inspector can never disagree: a node
 * exists because a department exists, its radius is a count the registry returned, and every
 * record in the tree is built from the same payload the node was.
 *
 * Nothing here invents a value. Where the platform has not measured something the field is
 * `null` and the inspector shows an em dash with the reason in its `unmeasured` strip; where a
 * capability is declared but unhandled, the record says so and gives the denial reason the
 * policy gives.
 *
 * The tree is deliberately deep — registry → department → agent → capability → verdict — because
 * the owner's complaint was that a click did not go anywhere. Level five is a real answer (the
 * verification sentence, or the reason no handler exists), not a repeat of level four.
 */
import type { DrillField, DrillNode } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface ApiAction {
  readonly name: string;
  readonly risk: string;
  readonly summary: string;
  readonly requires_approval: boolean;
  readonly implemented: boolean;
}

export interface ApiDepartment {
  readonly key: string;
  readonly title: string;
  readonly status: string;
  readonly agents: readonly string[];
  readonly memory: readonly string[];
  readonly awareness: readonly string[];
  readonly actions: readonly ApiAction[];
}

export interface ApiMatrixRow {
  readonly agent: string;
  readonly department: string;
  readonly capability: string;
  readonly risk: string;
  readonly requires_approval: boolean;
  readonly implemented: boolean;
  readonly read_write_scope: string;
  readonly environment: string;
  readonly denial_reason: string;
  readonly verification: string;
}

export interface DepartmentsPayload {
  readonly departments: readonly ApiDepartment[];
  readonly permissions_version?: string;
  readonly actions_declared?: number;
  readonly actions_implemented?: number;
  readonly error?: string;
}

export interface MatrixPayload {
  readonly rows: readonly ApiMatrixRow[];
  readonly total: number | null;
  readonly actions_version?: string;
  readonly permissions_version?: string;
  readonly measured: boolean;
  readonly error?: string;
}

const riskTone = (risk: string): DrillField['tone'] => {
  const r = risk.toLowerCase();
  if (r.includes('critical') || r.includes('high') || r.includes('irreversible')) return 'bad';
  if (r.includes('medium') || r.includes('moderate')) return 'warn';
  return 'ok';
};

/**
 * Where a department sits in space.
 *
 * The layout is a deterministic spiral by index, not a force simulation: a layout that moves when
 * the data changes makes a screenshot incomparable with the next one, and this scene is meant to
 * be read, not watched. Height encodes the share of the department's actions that are actually
 * implemented — so the geography itself is a measurement.
 */
function place(index: number, count: number, implementedShare: number): { x: number; y: number; z: number } {
  const golden = Math.PI * (3 - Math.sqrt(5));
  const radius = count <= 1 ? 0 : 0.42;
  const angle = index * golden;
  return {
    x: Math.cos(angle) * radius * (0.55 + 0.45 * (index / Math.max(count - 1, 1))),
    y: Math.sin(angle) * radius * (0.55 + 0.45 * (index / Math.max(count - 1, 1))),
    z: (implementedShare - 0.5) * 0.9,
  };
}

export function sceneFromDepartments(
  payload: DepartmentsPayload | undefined,
  matrix: MatrixPayload | undefined,
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  const departments = payload?.departments ?? [];
  if (!departments.length) return { nodes: [], edges: [] };

  const rowsByDept = new Map<string, ApiMatrixRow[]>();
  for (const row of matrix?.rows ?? []) {
    const list = rowsByDept.get(row.department) ?? [];
    list.push(row);
    rowsByDept.set(row.department, list);
  }

  const nodes: SpatialNode[] = departments.map((dept, index) => {
    const implemented = dept.actions.filter((a) => a.implemented).length;
    const share = dept.actions.length ? implemented / dept.actions.length : 0;
    const position = place(index, departments.length, share);
    return {
      id: `dept:${dept.key}`,
      label: dept.title,
      kind: 'dept',
      position,
      // Radius is a count the registry returned, not decoration.
      size: 9 + Math.sqrt(dept.actions.length + dept.agents.length) * 5,
      metric: `${implemented}/${dept.actions.length}`,
      measured: share > 0,
    };
  });

  // Edges only where the registry itself states a relation: an agent belongs to its department,
  // and it inherits that department's capabilities. No decorative links.
  const edges: SpatialEdge[] = [];
  for (const dept of departments) {
    for (const agent of dept.agents) {
      edges.push({ from: `dept:${dept.key}`, to: `agent:${dept.key}:${agent}`, kind: member });
    }
  }

  return { nodes, edges };
}

const member = 'member of department (registry)';

/** Node ids for agents are only drawn when a caller asks for the expanded scene. */
export function agentNodes(
  payload: DepartmentsPayload | undefined,
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  const departments = payload?.departments ?? [];
  const nodes: SpatialNode[] = [];
  const edges: SpatialEdge[] = [];
  const deptPositions = new Map<string, { x: number; y: number; z: number }>();

  departments.forEach((dept, index) => {
    const implemented = dept.actions.filter((a) => a.implemented).length;
    const share = dept.actions.length ? implemented / dept.actions.length : 0;
    deptPositions.set(dept.key, place(index, departments.length, share));
  });

  for (const dept of departments) {
    const origin = deptPositions.get(dept.key) ?? { x: 0, y: 0, z: 0 };
    dept.agents.forEach((agent, ai) => {
      const ring = 0.16;
      const angle = (ai / Math.max(dept.agents.length, 1)) * Math.PI * 2;
      nodes.push({
        id: `agent:${dept.key}:${agent}`,
        label: agent,
        kind: 'agent',
        position: {
          x: origin.x + Math.cos(angle) * ring,
          y: origin.y + Math.sin(angle) * ring,
          z: origin.z - 0.06,
        },
        size: 5.5,
        measured: true,
      });
      edges.push({ from: `dept:${dept.key}`, to: `agent:${dept.key}:${agent}`, kind: member });
    });
  }
  return { nodes, edges };
}

/**
 * The drill tree.
 *
 * Five levels, each answering a question the level above raised:
 *   1 registry  — how much of this is real
 *   2 department — what it holds, and what fraction is wired
 *   3 agent     — the identity that inherits the policy
 *   4 capability — risk, approval rule, handler presence
 *   5 verdict   — the verification sentence, or the exact reason no handler exists
 */
export function drillFromRegistry(
  payload: DepartmentsPayload | undefined,
  matrix: MatrixPayload | undefined,
): DrillNode {
  const departments = payload?.departments ?? [];
  const rows = matrix?.rows ?? [];
  const declared = payload?.actions_declared ?? null;
  const implemented = payload?.actions_implemented ?? null;

  const departmentNodes = departments.map((dept) => {
    const deptRows = rows.filter((r) => r.department === dept.key);
    const implementedActions = dept.actions.filter((a) => a.implemented).length;

    const agentNodes: DrillNode[] = dept.agents.map((agent) => {
      const agentRows = deptRows.filter((r) => r.agent === agent);
      const capabilityNodes: DrillNode[] = agentRows.map((row) => {
        const verdictTitle = row.implemented
          ? 'Implementation verdict'
          : row.denial_reason
            ? 'Refusal — no handler'
            : 'Verdict not stated';
        return {
          id: `cap:${dept.key}:${agent}:${row.capability}`,
          title: row.capability.split('.').slice(-1)[0] ?? row.capability,
          subtitle: row.capability,
          kind: 'action',
          measured: row.implemented,
          fields: [
            { key: 'capability', label: 'capability', value: row.capability, mono: true },
            { key: 'risk', label: 'risk', value: row.risk, tone: riskTone(row.risk) },
            { key: 'approval', label: 'approval', value: row.requires_approval ? 'human required' : 'not required' },
            { key: 'implemented', label: 'implemented', value: row.implemented, tone: row.implemented ? 'ok' : 'bad' },
            { key: 'scope', label: 'read/write scope', value: row.read_write_scope === 'unstated' ? null : row.read_write_scope },
            { key: 'environment', label: 'environment', value: row.environment },
          ],
          children: [
            {
              id: `verdict:${dept.key}:${agent}:${row.capability}`,
              title: verdictTitle,
              subtitle: row.implemented ? row.verification : row.denial_reason,
              kind: 'verdict',
              measured: row.implemented,
              fields: [
                { key: 'implemented', label: 'handler present', value: row.implemented, tone: row.implemented ? 'ok' : 'bad' },
                { key: 'denial_reason', label: 'denial reason', value: row.denial_reason || null, tone: row.denial_reason ? 'warn' : undefined },
                { key: 'verification', label: 'verification', value: row.verification || null },
                { key: 'capability', label: 'capability', value: row.capability, mono: true },
              ],
              // This is the floor, and it says why it is the floor rather than showing an empty list.
              leafReason: row.implemented
                ? 'The registry stops here: the handler that implements this action is reached through the tool bus, and the bus records the invocation, not a per-action implementation note.'
                : 'The registry stops here: a declared action with no handler is refused by the tool bus with `tool_not_implemented`. There is no implementation detail to show because there is no implementation.',
              actions: row.implemented
                ? undefined
                : [
                    {
                      id: 'why',
                      label: 'why refused',
                      run: () => undefined,
                      disabledReason: 'Read-only surface: the refusal is recorded, not acted on.',
                    },
                  ],
            },
          ],
        };
      });

      return {
        id: `agent:${dept.key}:${agent}`,
        title: agent,
        subtitle: `${dept.title} · ${agentRows.length} capabilit${agentRows.length === 1 ? 'y' : 'ies'}`,
        kind: 'agent',
        measured: agentRows.length > 0,
        fields: [
          { key: 'department', label: 'department', value: dept.key, mono: true },
          { key: 'capabilities', label: 'capabilities', value: agentRows.length },
          { key: 'implemented', label: 'implemented', value: agentRows.filter((r) => r.implemented).length },
          { key: 'environment', label: 'environment', value: agentRows[0]?.environment ?? null },
          { key: 'policy', label: 'policy version', value: payload?.permissions_version || null, mono: true },
        ],
        children: capabilityNodes,
        leafReason: capabilityNodes.length
          ? undefined
          : 'This agent has no capability rows in the matrix. That is a gap in the policy table, not a permission grant.',
      };
    });

    const actionNodes: DrillNode[] = dept.actions.map((action) => ({
      id: `action:${dept.key}:${action.name}`,
      title: action.name.split('.').slice(-1)[0] ?? action.name,
      subtitle: action.summary,
      kind: 'action',
      measured: action.implemented,
      fields: [
        { key: 'action', label: 'action', value: action.name, mono: true },
        { key: 'risk', label: 'risk', value: action.risk, tone: riskTone(action.risk) },
        { key: 'approval', label: 'approval', value: action.requires_approval ? 'human required' : 'not required' },
        { key: 'implemented', label: 'implemented', value: action.implemented, tone: action.implemented ? 'ok' : 'bad' },
        { key: 'summary', label: 'summary', value: action.summary },
      ],
      leafReason: action.implemented
        ? 'Handled — the tool bus executes this action and records the invocation.'
        : 'Declared with no handler. `ToolBus.invoke` refuses it with `tool_not_implemented` rather than returning a no-op.',
    }));

    return {
      id: `dept:${dept.key}`,
      title: dept.title,
      subtitle: dept.key,
      kind: 'dept',
      measured: implementedActions > 0,
      fields: [
        { key: 'key', label: 'key', value: dept.key, mono: true },
        { key: 'status', label: 'status', value: dept.status },
        { key: 'agents', label: 'agents', value: dept.agents.length },
        { key: 'actions', label: 'actions', value: dept.actions.length },
        { key: 'implemented', label: 'implemented', value: `${implementedActions}/${dept.actions.length}` },
        { key: 'memory', label: 'memory stores', value: dept.memory.length ? dept.memory.join(', ') : null },
        { key: 'awareness', label: 'awareness feeds', value: dept.awareness.length ? dept.awareness.join(', ') : null },
      ],
      children: [
        ...agentNodes.sort((a, b) => a.title.localeCompare(b.title)),
        ...actionNodes.sort((a, b) => a.title.localeCompare(b.title)),
      ],
      leafReason: agentNodes.length + actionNodes.length ? undefined : 'The registry returned no agents or actions for this department.',
    };
  });

  return {
    id: 'registry',
    title: 'Capability registry',
    subtitle: 'AI core · departments, agents and what is actually wired',
    kind: 'registry',
    measured: departments.length > 0,
    fields: [
      { key: 'departments', label: 'departments', value: departments.length },
      { key: 'actions_declared', label: 'actions declared', value: declared },
      { key: 'actions_implemented', label: 'actions implemented', value: implemented },
      { key: 'agents', label: 'agents', value: departments.reduce((n, d) => n + d.agents.length, 0) },
      { key: 'matrix_rows', label: 'matrix rows', value: matrix?.total ?? null },
      { key: 'permissions_version', label: 'permissions version', value: payload?.permissions_version || null, mono: true },
      { key: 'actions_version', label: 'actions version', value: matrix?.actions_version || null, mono: true },
    ],
    children: departmentNodes,
    leafReason: departments.length ? undefined : 'The department directory did not answer this request.',
  };
}

/** The scene can show departments only, or departments with their agents. */
export function buildScene(
  payload: DepartmentsPayload | undefined,
  matrix: MatrixPayload | undefined,
  expanded: boolean,
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  if (!expanded) return sceneFromDepartments(payload, matrix);
  const base = sceneFromDepartments(payload, matrix);
  const agents = agentNodes(payload);
  return { nodes: [...base.nodes, ...agents.nodes], edges: [...base.edges, ...agents.edges] };
}
