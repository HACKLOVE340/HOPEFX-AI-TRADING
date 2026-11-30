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
export const ROOM_RING_RADIUS = 6;
/**
 * The rooms stand on an arc behind the character, open towards the viewer, so
 * no room is drawn between the camera and the face (measured in the first
 * evidence capture: a full ring put a room in front of the figure).
 */
export const ROOM_ARC = Math.PI * 1.4;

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
