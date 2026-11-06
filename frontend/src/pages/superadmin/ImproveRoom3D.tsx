/**
 * pages/superadmin/ImproveRoom3D.tsx — the self-improvement loop, drawn as a room.
 *
 * Each section of the loop is a block on the floor. Height is the count the
 * server reported, on a log scale so a large walk does not dwarf a small gate.
 * A section with no count (`value: null`) draws as a flat plate, not a block of
 * height zero, so "not run" does not look like "found nothing".
 *
 * The list beside the picture carries the same numbers. The canvas is
 * decoration to a screen reader, so the list is the real information, and the
 * picture is never the only place a fact appears.
 *
 * Without WebGL, the list is shown alone. Loaded lazily, so three.js is not in
 * the superadmin bundle's first paint.
 */

import { Canvas } from '@react-three/fiber';
import { readToken, webglAvailable } from '../../hub/themeTokens';
import type { RoomSection, RoomTone } from './improveRoom';

/** Theme tokens, not literals: three.js reads the palette from index.css at render. */
const TONE_TOKEN: Record<RoomTone, string> = {
  ok: '--ok',
  warn: '--warn',
  stop: '--failed',
  idle: '--text-muted',
};
const NO_DOCUMENT_FALLBACK = 'gray';

function heightFor(value: number | null): number {
  if (value === null) return 0.05;
  return 0.3 + Math.log10(value + 1) * 0.9;
}

function Blocks({ sections }: { sections: RoomSection[] }) {
  const spacing = 1.6;
  const start = -((sections.length - 1) * spacing) / 2;
  return (
    <>
      <ambientLight intensity={0.7} />
      <directionalLight position={[3, 5, 4]} intensity={0.9} />
      {sections.map((s, i) => {
        const h = heightFor(s.value);
        return (
          <mesh key={s.id} position={[start + i * spacing, h / 2, 0]}>
            <boxGeometry args={[1.2, h, 1.2]} />
            <meshStandardMaterial color={readToken(TONE_TOKEN[s.tone], NO_DOCUMENT_FALLBACK)} />
          </mesh>
        );
      })}
    </>
  );
}

export interface ImproveRoom3DProps {
  sections: RoomSection[];
  headline: string;
}

export default function ImproveRoom3D({ sections, headline }: ImproveRoom3DProps) {
  const canDraw = webglAvailable();
  return (
    <section aria-labelledby="improve-room-heading" className="improve-room">
      <h3 id="improve-room-heading">Self-improvement room</h3>
      <p>{headline}</p>
      {canDraw && (
        <div style={{ height: 240, width: '100%' }} aria-hidden="true">
          <Canvas camera={{ position: [0, 3, 8], fov: 40 }}>
            <Blocks sections={sections} />
          </Canvas>
        </div>
      )}
      <ul aria-label="Loop sections">
        {sections.map((s) => (
          <li key={s.id}>
            <strong>{s.label}:</strong> {s.value === null ? 'not run' : s.value} — {s.detail}
          </li>
        ))}
      </ul>
    </section>
  );
}
