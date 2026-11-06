import type { PageContext } from './pageContext';
import type { Surface } from './workspace';

/** The display-only context accepted by the Assistant chat request. */
export interface HubChatSurface {
  id: string;
  kind: string;
  meaning: string;
  priority: string;
}

export interface HubChatContext {
  page?: {
    label: string;
    area: string;
    known: boolean;
    inspected: boolean;
    reason: string;
  };
  workspace?: { surfaces: HubChatSurface[] };
  focused_surface?: HubChatSurface;
}

const MAX_SURFACES = 8;
const MAX_TEXT = 480;

function bounded(value: string, limit = MAX_TEXT): string {
  // Control characters are replaced on purpose: this text goes into a model prompt.
  // eslint-disable-next-line no-control-regex
  return value.replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, limit);
}

function displaySurface(surface: Pick<Surface, 'id' | 'kind' | 'meaning' | 'priority'>): HubChatSurface {
  return {
    id: bounded(surface.id, 96),
    kind: bounded(surface.kind, 80),
    meaning: bounded(surface.meaning, 240),
    priority: bounded(surface.priority, 32),
  };
}

/**
 * Convert live Hub state into one-turn Assistant reference data.
 *
 * `Surface.data` is intentionally not copied. The server independently
 * sanitizes this shape; this adapter is only a payload-minimizing convenience,
 * not an authorization boundary.
 */
export function hubChatContext(
  page: PageContext,
  surfaces: readonly Surface[] = [],
  focusedId: string | null = null,
): HubChatContext {
  const visible = surfaces.slice(0, MAX_SURFACES).map(displaySurface);
  const focused = surfaces.find((surface) => surface.id === focusedId);
  return {
    page: {
      label: bounded(page.label, 160),
      area: bounded(page.area, 120),
      known: page.known,
      inspected: page.inspected,
      reason: bounded(page.reason, 320),
    },
    workspace: { surfaces: visible },
    ...(focused ? { focused_surface: displaySurface(focused) } : {}),
  };
}
