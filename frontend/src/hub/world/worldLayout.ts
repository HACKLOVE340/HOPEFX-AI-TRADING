/**
 * hub/world/worldLayout.ts — where the presence world's rooms stand.
 *
 * Rooms come from `GET /api/ai-core/departments` and nowhere else (PORT_PLAN
 * step 7). Only a `drawable` department is drawn (ADR 0037: a department with
 * a handler for every action it declares); every department is still listed
 * for the text equivalent with how much of it is wired, so nine rooms never
 * read as "nine departments". A failed directory draws nothing and says why.
 *
 * Pure: no React, no three.js, so jsdom can test every placement.
 */

/** Radius of the ring the rooms stand on, in scene units. */
export const ROOM_RING_RADIUS = 8;
/**
 * The rooms stand on an arc behind the character, open towards the viewer, so
 * no room is drawn between the camera and the face (measured in the first
 * evidence capture: a full ring put a room in front of the figure). Radius 8 and
 * a 1.1π arc (2026-12-01 capture against the reference render): at 6 and 1.4π
 * the nearest houses wrapped round the camera and filled the frame.
 */
export const ROOM_ARC = Math.PI * 1.1;

export interface WorldDepartment {
  key: string;
  title: string;
  state: string;
  declared: number;
  implemented: number;
  /** Drawn as a room in the 3D scene. */
  drawn: boolean;
}

export interface WorldRoom extends WorldDepartment {
  /** [x, z] on the floor. */
  position: [number, number];
  /** Rotation about the vertical axis so the room faces the centre. */
  facing: number;
}

export interface WorldRooms {
  rooms: WorldRoom[];
  all: WorldDepartment[];
  reason: string | null;
}

const UNAVAILABLE = 'Unavailable: the department directory did not answer';

export function roomsFromDirectory(body: unknown): WorldRooms {
  const b = body as { departments?: unknown; drawable?: unknown; error?: unknown } | null | undefined;
  if (!b || !Array.isArray(b.departments) || !Array.isArray(b.drawable)) return { rooms: [], all: [], reason: UNAVAILABLE };
  if (typeof b.error === 'string' && b.error) return { rooms: [], all: [], reason: `Unavailable: ${b.error.replace(/_/g, ' ')}` };
  const drawable = new Set(b.drawable.filter((k): k is string => typeof k === 'string'));
  const all: WorldDepartment[] = (b.departments as Array<Record<string, unknown>>)
    .filter((d) => typeof d.key === 'string')
    .map((d) => ({
      key: d.key as string,
      title: typeof d.title === 'string' ? d.title : (d.key as string),
      state: typeof d.state === 'string' ? d.state : 'unknown',
      declared: typeof d.actions_declared === 'number' ? d.actions_declared : 0,
      implemented: typeof d.actions_implemented === 'number' ? d.actions_implemented : 0,
      drawn: drawable.has(d.key as string),
    }));
  const drawn = all.filter((d) => d.drawn);
  if (all.length === 0) return { rooms: [], all, reason: 'Unavailable: the directory lists no department' };
  const n = drawn.length;
  const rooms = drawn.map((d, i) => {
    const angle = n === 1 ? 0 : -ROOM_ARC / 2 + (ROOM_ARC * i) / (n - 1);
    const x = Math.sin(angle) * ROOM_RING_RADIUS;
    const z = -Math.cos(angle) * ROOM_RING_RADIUS;
    return { ...d, position: [x, z] as [number, number], facing: -angle };
  });
  return { rooms, all, reason: n === 0 ? 'No department is fully wired yet, so no room is drawn' : null };
}

/**
 * The five glass panels of the approved reference render
 * (`REFERENCE_RENDER_2026-11-30.png`): Presence and Model Route high on the
 * left and right, Agents and Risk lower and nearer, Market lying low in front of
 * the character. Each stands on its own floor ring. No upright panel is placed
 * where the character stands (|x| < 1.2, y 0 to 3).
 */
export const REFERENCE_PANELS = ['presence', 'route', 'agents', 'risk', 'market'] as const;
export type ReferencePanelId = (typeof REFERENCE_PANELS)[number];

export interface PanelSlot {
  id: ReferencePanelId;
  /** [x, y, z] of the panel's centre. */
  position: [number, number, number];
  /** Rotation about the vertical axis so the panel faces the viewer. */
  facing: number;
  /** Radius of the ring drawn under it. */
  ring: number;
  /** Market lies tilted towards the viewer, like the reference. */
  tilt: number;
}

const SLOTS: Record<ReferencePanelId, Omit<PanelSlot, 'id'>> = {
  presence: { position: [-3.4, 2.7, -0.8], facing: 0.45, ring: 3.5, tilt: 0 },
  route: { position: [3.4, 2.7, -0.8], facing: -0.45, ring: 3.5, tilt: 0 },
  agents: { position: [-2.9, 1.25, 1.1], facing: 0.6, ring: 3.1, tilt: 0 },
  risk: { position: [2.9, 1.25, 1.1], facing: -0.6, ring: 3.1, tilt: 0 },
  market: { position: [0, 0.05, 5.2], facing: 0, ring: 5.2, tilt: -1.15 },
};

export function panelSlots(): PanelSlot[] {
  return REFERENCE_PANELS.map((id) => ({ id, ...SLOTS[id] }));
}

/** Look-around views (the reference's Front / Left / Right / Back, plus Reset view). */
export const LOOK_VIEWS = ['front', 'left', 'right', 'back'] as const;
export type LookView = (typeof LOOK_VIEWS)[number];

/** The scene's yaw for a view, in radians; front is 0. */
export function cameraForView(view: LookView): number {
  switch (view) {
    case 'left': return Math.PI / 2;
    case 'right': return -Math.PI / 2;
    case 'back': return Math.PI;
    default: return 0;
  }
}
