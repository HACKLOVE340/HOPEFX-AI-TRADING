/**
 * hub/world/WorldScene.tsx — the presence world's 3D chamber.
 *
 * A ring floor, a central dais and one room per drawable department, placed by
 * `worldLayout.ts` (which is where the logic is, and where it is tested; jsdom
 * has no WebGL). Colours are read from `index.css` tokens at load, because a
 * canvas is not the cascade. Reduced motion stops the render loop: the scene is
 * drawn once and does not turn.
 *
 * Decoration only: it is `aria-hidden` in its parent, and every fact it draws is
 * in the text equivalent beside it. Loaded lazily so three.js stays out of the
 * main bundle.
 */

import { useMemo, useRef } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { AdditiveBlending, BufferAttribute, BufferGeometry, DoubleSide, type Group } from 'three';

import { readToken } from '../themeTokens';
import type { WorldRoom } from './worldLayout';

// Used only where no document exists (tests, server rendering).
const NO_DOCUMENT_FALLBACK = 'white';

interface Palette {
  holo: string;
  bright: string;
  mid: string;
  deep: string;
  particle: string;
  dim: string;
}

function palette(): Palette {
  return {
    holo: readToken('--holo', NO_DOCUMENT_FALLBACK),
    bright: readToken('--holo-bright', NO_DOCUMENT_FALLBACK),
    mid: readToken('--hologram-mid', NO_DOCUMENT_FALLBACK),
    deep: readToken('--hologram-deep', NO_DOCUMENT_FALLBACK),
    particle: readToken('--hologram-particle', NO_DOCUMENT_FALLBACK),
    dim: readToken('--text-muted', NO_DOCUMENT_FALLBACK),
  };
}

/** A fixed, seeded star field: decoration, not data, so it never changes. */
function starGeometry(count: number): BufferGeometry {
  let seed = 20261130;
  const rand = () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296;
    return seed / 4294967296;
  };
  const pos = new Float32Array(count * 3);
  for (let i = 0; i < count; i += 1) {
    const r = 18 + rand() * 14;
    const t = rand() * Math.PI * 2;
    const y = rand() * 14 - 2;
    pos[i * 3] = Math.cos(t) * r;
    pos[i * 3 + 1] = y;
    pos[i * 3 + 2] = Math.sin(t) * r;
  }
  const g = new BufferGeometry();
  g.setAttribute('position', new BufferAttribute(pos, 3));
  return g;
}

function Floor({ c }: { c: Palette }) {
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]}>
        <circleGeometry args={[11, 96]} />
        <meshStandardMaterial color={c.deep} roughness={0.9} metalness={0.1} />
      </mesh>
      {[1.6, 2.4, 4.2, 6, 8, 10].map((r, i) => (
        <mesh key={r} rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.01 + i * 0.001, 0]}>
          <ringGeometry args={[r - 0.025, r + 0.025, 128]} />
          <meshBasicMaterial color={i === 3 ? c.bright : c.mid} transparent opacity={i === 3 ? 0.8 : 0.45} side={DoubleSide} blending={AdditiveBlending} />
        </mesh>
      ))}
      <mesh position={[0, 0.06, 0]}>
        <cylinderGeometry args={[1.5, 1.6, 0.12, 64]} />
        <meshStandardMaterial color={c.deep} emissive={c.mid} emissiveIntensity={0.35} />
      </mesh>
    </group>
  );
}

function Room({ room, c }: { room: WorldRoom; c: Palette }) {
  const [x, z] = room.position;
  return (
    <group position={[x, 0, z]} rotation={[0, room.facing, 0]}>
      <mesh position={[0, 0.05, 0]}>
        <boxGeometry args={[1.9, 0.1, 1.3]} />
        <meshStandardMaterial color={c.deep} emissive={c.mid} emissiveIntensity={0.25} />
      </mesh>
      <mesh position={[0, 0.75, 0]}>
        <boxGeometry args={[1.6, 1.3, 1.0]} />
        <meshStandardMaterial color={c.mid} transparent opacity={0.18} emissive={c.mid} emissiveIntensity={0.4} />
      </mesh>
      <mesh position={[0, 0.75, 0]}>
        <boxGeometry args={[1.62, 1.32, 1.02]} />
        <meshBasicMaterial color={c.particle} wireframe transparent opacity={0.55} />
      </mesh>
      <mesh position={[0, 1.55, 0.51]}>
        <planeGeometry args={[1.4, 0.18]} />
        <meshBasicMaterial color={c.holo} transparent opacity={0.85} side={DoubleSide} />
      </mesh>
    </group>
  );
}

function World({ rooms, reducedMotion }: { rooms: WorldRoom[]; reducedMotion: boolean }) {
  const c = useMemo(palette, []);
  const stars = useMemo(() => starGeometry(900), []);
  const turn = useRef<Group>(null);
  useFrame((_, dt) => {
    if (reducedMotion || !turn.current) return;
    turn.current.rotation.y += dt * 0.03;
  });
  return (
    <>
      <ambientLight intensity={0.35} />
      <pointLight position={[0, 6, 0]} intensity={30} color={c.particle} />
      <pointLight position={[0, 2, 6]} intensity={12} color={c.holo} />
      <points geometry={stars}>
        <pointsMaterial color={c.particle} size={0.06} sizeAttenuation transparent opacity={0.8} />
      </points>
      <group ref={turn}>
        <Floor c={c} />
        {rooms.map((r) => <Room key={r.key} room={r} c={c} />)}
      </group>
    </>
  );
}

export interface WorldSceneProps {
  rooms: WorldRoom[];
  reducedMotion: boolean;
}

export default function WorldScene({ rooms, reducedMotion }: WorldSceneProps) {
  return (
    <Canvas
      style={{ position: 'absolute', inset: 0 }}
      frameloop={reducedMotion ? 'demand' : 'always'}
      dpr={[1, 1.5]}
      camera={{ position: [0, 3.4, 10.5], fov: 46 }}
      onCreated={({ camera }) => camera.lookAt(0, 0.4, 0)}
      gl={{ alpha: true, antialias: true }}
    >
      <World rooms={rooms} reducedMotion={reducedMotion} />
    </Canvas>
  );
}
