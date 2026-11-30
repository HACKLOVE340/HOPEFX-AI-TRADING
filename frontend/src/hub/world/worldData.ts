/**
 * hub/world/worldData.ts — the routes the presence world reads, as outcomes.
 *
 * Each query resolves to `{status, body, network}` instead of throwing, so the
 * adapter can say what happened: 401/403 denied, 404/429/5xx unavailable, a
 * network failure unavailable. Read-only GETs only; the world sends nothing.
 *
 * The signals route is not here: it is the shared poll in `presenceSignals.ts`.
 * `GET /api/ai-core/presence` is not here either: AI Core already reads it and
 * passes its blocks down, so the world does not poll it a second time.
 */

import { useQuery } from '@tanstack/react-query';

import { aiAssistantApi, aiCoreApi } from '../../hooks/useApi';
import type { HttpOutcome } from '../presenceAdapter';

export interface RouteOutcome {
  status: number | null;
  body: unknown;
  network: boolean;
}

export const WORLD_QUERY_KEYS = {
  departments: ['presence-world', 'departments'] as const,
  chatStatus: ['presence-world', 'chat-status'] as const,
  notices: ['presence-world', 'notices'] as const,
  agents: ['presence-world', 'agents'] as const,
};

/** Re-read cadence for the world's own routes. */
export const WORLD_REFETCH_MS = 30_000;

async function outcome(call: () => Promise<{ status: number; data: unknown }>): Promise<RouteOutcome> {
  try {
    const res = await call();
    return { status: res.status, body: res.data, network: false };
  } catch (err) {
    const status = (err as { response?: { status?: unknown } }).response?.status;
    return typeof status === 'number' ? { status, body: null, network: false } : { status: null, body: null, network: true };
  }
}

/** The adapter's view of an outcome: `null` means "map the body". */
export function asHttpOutcome(o: RouteOutcome | undefined): HttpOutcome | null {
  if (!o) return null;
  if (o.network) return { network: true };
  if (o.status !== null && (o.status < 200 || o.status >= 300)) return { status: o.status };
  return null;
}

export function useWorldRoutes(enabled: boolean) {
  const opts = { enabled, refetchInterval: WORLD_REFETCH_MS } as const;
  const departments = useQuery({ queryKey: WORLD_QUERY_KEYS.departments, queryFn: () => outcome(() => aiCoreApi.departments()), ...opts });
  const chatStatus = useQuery({ queryKey: WORLD_QUERY_KEYS.chatStatus, queryFn: () => outcome(() => aiAssistantApi.status()), ...opts });
  const notices = useQuery({ queryKey: WORLD_QUERY_KEYS.notices, queryFn: () => outcome(() => aiAssistantApi.notices()), ...opts });
  const agents = useQuery({ queryKey: WORLD_QUERY_KEYS.agents, queryFn: () => outcome(() => aiCoreApi.governedAgents()), ...opts });
  return { departments: departments.data, chatStatus: chatStatus.data, notices: notices.data, agents: agents.data };
}
