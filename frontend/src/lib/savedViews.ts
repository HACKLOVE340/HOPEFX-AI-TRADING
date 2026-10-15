/**
 * lib/savedViews.ts — the /api/saved-views client (WP-10, UI half).
 * HOPEFX-AI-TRADING — Copyright (c) 2025-2026 — AGPL-3.0, share all modifications.
 *
 * The backend contract this mirrors (api/saved_views.py, landed 2026-10-13):
 *
 * - a view is a record OWNED BY ONE USER; another account's id is 404, never
 *   403 — the UI must not turn that 404 into "the view does not exist";
 * - every write carries a REVISION; a stale write is a named 409
 *   (`revision_conflict: …`), not a lost edit;
 * - the store being down is a named 503 (`saved_view_store_unavailable: …;
 *   this is not a claim that you have no views`) — absence must be printed as
 *   absence, never as an empty list or a zero;
 * - filters and columns are validated against the resource before storage, so
 *   a refused save is a 400 (`invalid_saved_view: …`) with a message worth
 *   showing verbatim.
 *
 * The counts rule lives on the orders endpoint, not here: a scoped response
 * carries `count`, `total` and `total_unfiltered` from ONE collection, and the
 * blotter prints exactly those three numbers (see pages/Orders.tsx).
 */
import { api } from '../hooks/useApi';

/** One stored view, shaped like persistence/saved_view_store.py's record. */
export interface SavedView {
  view_id: string;
  resource: string;
  name: string;
  filters: Record<string, string>;
  /** Selection of the resource's canonical columns, in canonical order. */
  columns: string[];
  sort: string | null;
  is_default: boolean;
  revision: number;
  created_at: string | null;
  updated_at: string | null;
}

/** GET /api/saved-views — the caller's own views plus the resource contract. */
export interface SavedViewListResponse {
  views: SavedView[];
  total: number;
  owner: string;
  scope: string;
  resources: Record<string, { filters: string[]; columns: string[] }>;
}

export interface SavedViewCreateBody {
  resource: string;
  name: string;
  filters: Record<string, string>;
  columns?: string[] | null;
  sort?: string | null;
  is_default?: boolean;
}

/** PATCH carries the revision the writer read — optimistic concurrency. */
export interface SavedViewUpdateBody {
  revision: number;
  name?: string;
  filters?: Record<string, string>;
  columns?: string[] | null;
  sort?: string | null;
  is_default?: boolean;
}

export type SavedViewErrorKind =
  | 'conflict'      // 409 — stale revision; the message is named, show it
  | 'invalid'       // 400 — the resource refuses these filters/columns
  | 'unavailable'   // 503 — the store could not be read; NOT an empty list
  | 'not_found'     // 404 — no such view ON THIS ACCOUNT (not "does not exist")
  | 'unknown';

/**
 * Read an error the way the API documents itself: by status, with the server's
 * own detail string. The kinds map 1:1 to the four named refusals above, so a
 * caller can print the right absence/conflict/invalid copy without parsing
 * prose.
 */
export function classifySavedViewError(err: unknown): { kind: SavedViewErrorKind; message: string } {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  const detail = typeof response?.data?.detail === 'string' ? response.data.detail : '';
  switch (response?.status) {
    case 409:
      return { kind: 'conflict', message: detail || 'revision_conflict: this view changed since it was read' };
    case 400:
      return { kind: 'invalid', message: detail || 'invalid_saved_view: the resource refuses these filters or columns' };
    case 404:
      return { kind: 'not_found', message: detail || 'no saved view with that id belongs to this account' };
    case 503:
      return { kind: 'unavailable', message: detail || 'saved_view_store_unavailable: the store could not be read' };
    default:
      return { kind: 'unknown', message: detail };
  }
}

export const savedViewsApi = {
  list: (resource?: string) =>
    api.get<SavedViewListResponse>('/saved-views', { params: resource ? { resource } : {} }),
  create: (body: SavedViewCreateBody) => api.post<{ view: SavedView; created: boolean }>('/saved-views', body),
  update: (viewId: string, body: SavedViewUpdateBody) =>
    api.patch<{ view: SavedView; updated: boolean }>(`/saved-views/${encodeURIComponent(viewId)}`, body),
  remove: (viewId: string) => api.delete(`/saved-views/${encodeURIComponent(viewId)}`),
};
