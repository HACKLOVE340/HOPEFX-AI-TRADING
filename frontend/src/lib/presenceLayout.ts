/**
 * lib/presenceLayout.ts — which idle layout the AI Core Presence tab wears.
 *
 * Owner decision 2026-11-09: the `CommandCenter` composition (the figure in a
 * chamber ringed by the ambient panel field) becomes a selectable layout beside
 * the approved artwork stage. The stage stays the default (ADR 0045); this only
 * lets the operator choose.
 *
 * Precedence: a deep link (`?layout=command` / `?layout=stage`) wins, then the
 * viewer's own remembered choice, then the stage. The remembered choice lives in
 * localStorage, which can be absent or throw (private window, blocked site
 * data), so every access is guarded and failure falls back to the stage.
 */

export type PresenceLayout = 'stage' | 'command';

export const PRESENCE_LAYOUT_KEY = 'hopefx.presence.layout';
export const DEFAULT_PRESENCE_LAYOUT: PresenceLayout = 'stage';

export function parsePresenceLayout(value: string | null | undefined): PresenceLayout | null {
  return value === 'stage' || value === 'command' ? value : null;
}

export function readStoredPresenceLayout(): PresenceLayout | null {
  try {
    return parsePresenceLayout(window.localStorage.getItem(PRESENCE_LAYOUT_KEY));
  } catch {
    return null;
  }
}

export function storePresenceLayout(layout: PresenceLayout): void {
  try {
    window.localStorage.setItem(PRESENCE_LAYOUT_KEY, layout);
  } catch {
    // Storage unavailable: the choice still applies for this visit.
  }
}

/** The layout to open with, given the page's query string. */
export function initialPresenceLayout(search: string): PresenceLayout {
  return (
    parsePresenceLayout(new URLSearchParams(search).get('layout'))
    ?? readStoredPresenceLayout()
    ?? DEFAULT_PRESENCE_LAYOUT
  );
}

/** The stage's own name for the composition a layout selects. */
export function compositionFor(layout: PresenceLayout): 'stage' | 'command_center' {
  return layout === 'command' ? 'command_center' : 'stage';
}
