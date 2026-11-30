/**
 * hub/world/worldPanels.ts — what each panel of the presence world says.
 *
 * Every panel is one measured value with its source, or the reason it has none
 * ("Unavailable: ..." / "Unmeasured: ..."), never a default figure (directive
 * 50). The text is the same for the 3D overlay and the text equivalent, so a
 * screen reader hears exactly what a sighted operator reads.
 *
 * Third-party plugin agents, skill leases and proposals are not panels: they
 * have no HOPEFX runtime and stay hidden until a real registry exists.
 */

import type { Reading, ReadingState, WorldPanels } from '../presenceAdapter';

export interface PanelView {
  id: string;
  title: string;
  text: string;
  state: ReadingState;
  source: string;
  /** Where the operator reads more; a page, never an action. */
  opens: string | null;
}

/** The `agents` block of `GET /api/ai-core/presence`: the job pool, measured. */
export function agentsReading(block: unknown): Reading<{ running: number; queued: number | null }> {
  const source = 'GET /api/ai-core/presence (agents)';
  const base = { source, at: null, ttl_s: 0 };
  if (!block || typeof block !== 'object') return { ...base, state: 'unavailable', value: null, reason: 'Unavailable: no agents block in the presence response' };
  const b = block as { status?: unknown; value?: { running?: unknown; job_pool?: { measured?: unknown; queued?: unknown; reason?: unknown } } | null };
  const pool = b.value?.job_pool;
  const running = b.value?.running;
  if (b.status !== 'measured' || typeof running !== 'number' || pool?.measured === false) {
    const why = typeof pool?.reason === 'string' && pool.reason ? pool.reason : 'the job pool was not observed';
    return { ...base, state: 'unmeasured', value: null, reason: `Unmeasured: ${why}` };
  }
  return { ...base, state: 'live', value: { running, queued: typeof pool?.queued === 'number' ? pool.queued : null }, reason: '' };
}

export interface RegisteredAgents {
  count: number;
  approved: number;
  ids: string[];
}

/**
 * `GET /api/ai-core/agents`: the governed agent registry (ai/agent/registry.py).
 * Only agents with a real runtime are registered (directive 54); third-party
 * plugin agents are not in it and are not shown.
 */
export function registeredAgentsReading(body: unknown): Reading<RegisteredAgents> {
  const source = 'GET /api/ai-core/agents';
  const base = { source, at: null, ttl_s: 0 };
  const b = body as { agents?: unknown; count?: unknown; approved?: unknown } | null | undefined;
  if (!b || !Array.isArray(b.agents) || typeof b.count !== 'number' || typeof b.approved !== 'number') {
    return { ...base, state: 'unavailable', value: null, reason: 'Unavailable: the agent registry did not answer' };
  }
  const ids = (b.agents as Array<{ agent_id?: unknown }>).map((a) => (typeof a.agent_id === 'string' ? a.agent_id : '')).filter(Boolean);
  return { ...base, state: 'live', value: { count: b.count, approved: b.approved, ids }, reason: '' };
}

const pct = (x: number) => `${Math.round(x * 100)}%`;

function textOf(r: Reading, live: (v: never) => string): string {
  if (r.state === 'live' || r.state === 'stale') {
    const t = live(r.value as never);
    return r.state === 'stale' ? `${t} (stale)` : t;
  }
  if (r.state === 'denied') return `Unavailable: ${r.reason}`;
  if (/^(Unavailable|Unmeasured): /.test(r.reason)) return r.reason;
  return `${r.state === 'unmeasured' ? 'Unmeasured' : 'Unavailable'}: ${r.reason || 'no reason given'}`;
}

function view(id: string, title: string, r: Reading, live: (v: never) => string, opens: string | null): PanelView {
  return { id, title, text: textOf(r, live), state: r.state, source: r.source, opens };
}

const NOT_READ: Reading<RegisteredAgents> = {
  state: 'unavailable', value: null, source: 'GET /api/ai-core/agents', at: null, ttl_s: 0, reason: 'Unavailable: waiting for the first reading',
};

export function panelViews(
  p: WorldPanels,
  agents: Reading<{ running: number; queued: number | null }>,
  registered: Reading<RegisteredAgents> = NOT_READ,
): PanelView[] {
  return [
    view('presence', 'Presence', p.presence, (v: { kind?: string; actor?: string }) => `Latest: ${v.kind ?? 'event'} by ${v.actor ?? 'unknown'}`, null),
    view('refusals', 'Refusals', p.refusals, (v: unknown[]) => (v.length ? `${v.length} recorded` : 'None recorded in this process'), null),
    view('route', 'Model route', p.route, (v: { ready: boolean; backend: string | null; model: string | null }) =>
      v.ready ? `Ready: ${[v.backend, v.model].filter(Boolean).join(' / ') || 'model reachable'}` : 'No model reachable: answers come from local retrieval', '/ai-core'),
    view('agents', 'Agents', agents, (v: { running: number; queued: number | null }) =>
      v.queued === null ? `${v.running} running` : `${v.running} running, ${v.queued} queued`, '/ai-core'),
    view('registered', 'Registered agents', registered, (v: RegisteredAgents) =>
      (v.count === 0 ? 'No agent is registered, so every named agent is refused' : `${v.approved} approved of ${v.count} registered: ${v.ids.join(', ')}`), '/ai-core'),
    view('risk', 'Risk headroom', p.risk, (v: { headroom?: number | null }) =>
      typeof v.headroom === 'number' ? `${pct(v.headroom)} headroom` : 'Unmeasured: headroom not reported', null),
    view('market', 'Market', p.market, (v: { symbol: string; freshness: string | null }) =>
      `${v.symbol}${v.freshness ? ` (${v.freshness})` : ''}`, null),
    view('alerts', 'Alerts', p.alerts, (v: Array<{ title: string }>) =>
      (v.length ? `${v.length} unseen: ${v[v.length - 1]?.title ?? ''}` : 'No unseen notice'), null),
    view('learning', 'Learning loop', p.learning, (v: { decisions_captured?: number; resolved?: number | null; pending?: number | null }) =>
      [`captured ${v.decisions_captured ?? 'not reported'}`, `resolved ${v.resolved ?? 'not reported'}`, `pending ${v.pending ?? 'not reported'}`].join(', '), null),
    view('vision', 'Vision', p.vision, (v: { available?: boolean; providers?: string[] }) =>
      (v.available ? `Available: ${(v.providers ?? []).join(', ')}` : 'No perception provider registered'), null),
    view('attacks', 'Attacks', p.attacks, () => '', null),
    view('geopolitical', 'Geopolitical events', p.geopolitical, () => '', null),
    view('geospatial', 'Geospatial', p.geospatial, () => '', null),
  ];
}
