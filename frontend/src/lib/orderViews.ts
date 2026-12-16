/**
 * lib/orderViews.ts — the one mapping between the /orders URL and a saved view.
 * HOPEFX-AI-TRADING — Copyright (c) 2025-2026 — AGPL-3.0, share all modifications.
 *
 * /orders keeps its filters in the URL (camelCase, deep-linkable). A saved
 * view stores them under the keys GET /api/trading/orders applies (snake_case;
 * persistence/saved_view_store.py RESOURCE_TYPED_FILTERS), because the route
 * merges a view's filters into its own. Columns differ the same way: the page
 * says `time` and `limit`, the store says `created_at` and `price`, and
 * `actions` is a page control, never data.
 *
 * Pure functions, so the round trip — URL → view → URL — is testable without
 * a page.
 */

/** URL parameter → saved-view filter key. `status` is the page's tab. */
export const ORDER_FILTER_KEYS: ReadonlyArray<readonly [string, string]> = [
  ['status', 'status'],
  ['symbol', 'symbol'],
  ['side', 'side'],
  ['type', 'type'],
  ['quantity', 'quantity'],
  ['price', 'price'],
  ['filled', 'filled'],
  ['created', 'created'],
  ['quantityMin', 'quantity_min'],
  ['quantityMax', 'quantity_max'],
  ['priceMin', 'price_min'],
  ['priceMax', 'price_max'],
  ['filledMin', 'filled_min'],
  ['filledMax', 'filled_max'],
  ['createdFrom', 'created_from'],
  ['createdTo', 'created_to'],
];

/** Page column → saved-view column. `actions` is absent on purpose. */
const COLUMN_TO_VIEW: Readonly<Record<string, string>> = {
  time: 'created_at',
  symbol: 'symbol',
  side: 'side',
  type: 'type',
  quantity: 'quantity',
  limit: 'price',
  filled: 'filled',
  status: 'status',
};
const VIEW_TO_COLUMN: Readonly<Record<string, string>> = Object.fromEntries(
  Object.entries(COLUMN_TO_VIEW).map(([page, view]) => [view, page]),
);

/** The URL parameter that names the saved view the page is showing. */
export const VIEW_PARAM = 'view';

/** The filters a save would store: every non-empty URL filter, under the route's key. */
export function filtersFromParams(params: URLSearchParams): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [urlKey, viewKey] of ORDER_FILTER_KEYS) {
    const value = params.get(urlKey)?.trim();
    if (value) out[viewKey] = value;
  }
  return out;
}

/** True when the URL carries any filter of its own — then a default view must not override it. */
export function hasExplicitFilters(params: URLSearchParams): boolean {
  return Object.keys(filtersFromParams(params)).length > 0;
}

/**
 * The URL after applying `view`: every filter parameter replaced by the view's,
 * the page reset, and `view=<id>` recorded. Unknown keys in a stored view are
 * dropped rather than guessed at. `null` removes only the marker; the filters
 * on screen stay, because they are still what the table shows.
 */
export function paramsWithView(
  current: URLSearchParams,
  view: { view_id: string; filters: Record<string, string> } | null,
): URLSearchParams {
  const next = new URLSearchParams(current);
  next.delete('page');
  if (view === null) {
    next.delete(VIEW_PARAM);
    return next;
  }
  for (const [urlKey] of ORDER_FILTER_KEYS) next.delete(urlKey);
  for (const [urlKey, viewKey] of ORDER_FILTER_KEYS) {
    const value = view.filters?.[viewKey];
    if (value !== undefined && value !== null && String(value) !== '') next.set(urlKey, String(value));
  }
  next.set(VIEW_PARAM, view.view_id);
  return next;
}

/** The selection a save would store, in the page's order, without `actions`. */
export function viewColumnsFromPage(pageColumns: readonly string[]): string[] {
  return pageColumns.map((c) => COLUMN_TO_VIEW[c]).filter((c): c is string => Boolean(c));
}

/**
 * The page columns a stored selection shows, in the page's own order, with
 * `actions` always kept. An empty or unrecognised selection is the defaults.
 */
export function pageColumnsFromView(viewColumns: readonly string[] | null | undefined, defaults: readonly string[]): string[] {
  const wanted = new Set((viewColumns ?? []).map((c) => VIEW_TO_COLUMN[c]).filter(Boolean));
  if (wanted.size === 0) return [...defaults];
  return defaults.filter((c) => c === 'actions' || wanted.has(c));
}
