/**
 * lib/presenceLayout.ts — which idle layout the AI Core Presence tab wears.
 *
 * Owner correction 2026-12-01: there are exactly TWO layouts, Stage and
 * Command center. The 3D presence world (directive 49) IS the Stage layout; an
 * interim build wrongly offered "World" as a third control. A stored or
 * deep-linked `world` from that build is read as `stage`. The artwork stage
 * component (PresenceStage) is kept: CommandCenter still renders through it.
 *
 * Precedence: a deep link (`?layout=stage|command`) wins, then the
 * viewer's own remembered choice, then Stage. The remembered choice lives in
 * localStorage, which can be absent or throw (private window, blocked site
 * data), so every access is guarded and failure falls back to Stage.
 */

export type PresenceLayout = 'stage' | 'command';

export const PRESENCE_LAYOUT_KEY = 'hopefx.presence.layout';
export const DEFAULT_PRESENCE_LAYOUT: PresenceLayout = 'stage';

export function parsePresenceLayout(value: string | null | undefined): PresenceLayout | null {
  if (value === 'world') return 'stage'; // legacy interim value: the world is Stage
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

/** The stage's own name for the composition a layout selects . */
export function compositionFor(layout: PresenceLayout): 'stage' | 'command_center' {
  return layout === 'command' ? 'command_center' : 'stage';
}
