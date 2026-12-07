/**
 * ui/1.0 — the browser's copy of `ai/generative_ui/schema.py`.
 *
 * The server builds every descriptor from a validated tool result; the model
 * never writes one. The browser checks it AGAIN before rendering: an unknown
 * component, an unknown action, an external drill-down or a provenance URL
 * that is not a platform route makes the whole card fall back to text.
 * `docs/ai/GENERATIVE_UI.md`.
 */

export const COMPONENTS = [
  'metric_card', 'data_table', 'chart_panel', 'interactive_form', 'confirmation_card',
  'status_panel', 'progress_panel', 'architecture_viewer', 'comparison_panel',
  'diagnostic_panel', 'notification_panel', 'fullscreen_workspace', 'floating_workspace',
  'conversation_carousel', 'report_viewer',
] as const;
export type ComponentId = typeof COMPONENTS[number];

export const ACTIONS = [
  'open_drilldown', 'rerun_tool', 'open_fullscreen', 'open_floating',
  'pin_to_workspace', 'copy_values', 'request_operation',
] as const;
export type ActionId = typeof ACTIONS[number];

export type CardState = 'ready' | 'empty' | 'stale' | 'unavailable';
export type ValueFormat = 'number' | 'integer' | 'percent' | 'currency' | 'text' | 'bool' | 'duration_s' | 'datetime';
export type Tone = 'neutral' | 'gain' | 'loss' | 'warn';

export interface Provenance {
  tool: string;
  endpoint?: string | null;
  status?: number | null;
  read_at: string;
  as_of?: string | null;
  stale?: boolean | null;
  note?: string | null;
}

export interface Metric {
  key: string;
  label: string;
  value?: number | null;
  text?: string | null;
  format: ValueFormat;
  unit?: string | null;
  tone: Tone;
  unavailable_reason?: string | null;
}

export interface Drilldown { route: string; label: string; query: Record<string, string> }
export interface Action { id: ActionId; label: string; params: Record<string, unknown>; disabled_reason?: string | null }

export interface UIDescriptor {
  schema_version: '1.0';
  id: string;
  component: ComponentId;
  presentation: 'inline' | 'carousel' | 'fullscreen' | 'floating';
  title: string;
  state: CardState;
  state_reason?: string | null;
  provenance?: Provenance | null;
  props: Record<string, unknown>;
  actions: Action[];
  drilldown?: Drilldown | null;
  permissions: { read_only: boolean; min_role: string };
}

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v);

/** A catalogued page path: one leading slash, lower-case segments, no scheme, no `//`. */
export const isPagePath = (route: unknown): route is string =>
  typeof route === 'string' && /^\/[a-z0-9][a-z0-9/-]*$/.test(route) && !route.includes('//');

const ENVELOPE_KEYS = new Set([
  'schema_version', 'id', 'component', 'presentation', 'title', 'state', 'state_reason',
  'provenance', 'props', 'actions', 'drilldown', 'permissions',
]);

/** The descriptor, or null when any part of it is not ui/1.0. Never throws. */
export function validateDescriptor(raw: unknown): UIDescriptor | null {
  if (!isObj(raw)) return null;
  if (Object.keys(raw).some(k => !ENVELOPE_KEYS.has(k))) return null;
  if (raw.schema_version !== '1.0') return null;
  if (typeof raw.id !== 'string' || typeof raw.title !== 'string') return null;
  if (!(COMPONENTS as readonly string[]).includes(String(raw.component))) return null;
  if (!['ready', 'empty', 'stale', 'unavailable'].includes(String(raw.state))) return null;
  if (!isObj(raw.props)) return null;
  const prov = raw.provenance;
  if (prov != null) {
    if (!isObj(prov) || typeof prov.read_at !== 'string') return null;
    if (prov.endpoint != null && (typeof prov.endpoint !== 'string' || !prov.endpoint.startsWith('/api/'))) return null;
  }
  const actions = Array.isArray(raw.actions) ? raw.actions : [];
  for (const a of actions) {
    if (!isObj(a) || !(ACTIONS as readonly string[]).includes(String(a.id))) return null;
  }
  const dd = raw.drilldown;
  if (dd != null && (!isObj(dd) || !isPagePath(dd.route))) return null;
  if (raw.component === 'conversation_carousel' || String(raw.component).endsWith('_workspace')) {
    const children = (raw.props as { children?: unknown }).children;
    if (!Array.isArray(children) || children.some(c => validateDescriptor(c) === null)) return null;
  }
  return raw as unknown as UIDescriptor;
}
